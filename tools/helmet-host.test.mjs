// End-to-end stdin proof tests. Source programs are synthetic and never run.
// Only the explicitly supplied, already pinned library enables the success path.
import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {readFileSync,lstatSync} from 'node:fs'
import {join,isAbsolute} from 'node:path'
import {fileURLToPath} from 'node:url'

const here=path=>fileURLToPath(new URL(path,import.meta.url))
const node=here('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node')
const compiler=here('./helmet-modules.mjs'),dual=here('./helmet-dual.mjs')
const hostFlag='--scene-host-proof',proofFlag='--scene-workers-proof'
const directory=process.env.MAOE_PINNED_LIBRARY
const paths=['LICENSE','package.json','build/three.webgpu.js','build/three.core.js','build/three.tsl.js']
const sha=s=>createHash('sha256').update(s).digest('hex')
const hashes=files=>Object.fromEntries(Object.entries(files).map(([name,s])=>[name,sha(s)]))
const digest=/^[0-9a-f]{64}$/
const libraryHash=lib=>sha(JSON.stringify([...paths].sort().map(k=>[k,sha(lib[k])])))

function invoke(tool,flags,input,status=0){
  const r=spawnSync(node,['--max-old-space-size=512',tool,...flags],{
    input:typeof input==='string'?input:JSON.stringify(input),encoding:'utf8',
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:90000,maxBuffer:2048,
  })
  // Never echo the child's output in a test failure, even for malformed JSON.
  assert.ok(!r.error&&r.signal===null&&r.stderr==='','unexpected child diagnostics')
  assert.ok(!/PRIVATE|src\/|three|\.ts"|\.js"|LinkTable|new Worker|import\.meta/i.test(r.stdout),
    'source or path in proof output')
  let result
  try{result=JSON.parse(r.stdout)}catch{assert.fail('missing JSON receipt')}
  assert.ok(r.stdout.trim()===JSON.stringify(result),'extra data or duplicate output fields')
  assert.equal(r.status,status,/^[A-Z_]{1,50}$/.test(result?.code)?result.code:'unexpected exit')
  return result
}
function refuse(req,flags=[hostFlag]){
  const r=invoke(compiler,flags,req,2)
  assert.deepEqual(Object.keys(r),['code'])
  assert.ok(typeof r.code==='string'&&/^HOST_[A-Z_]+$/.test(r.code))
}

const entry='src/entry.ts',mesh='src/mesh.ts',detail='src/details.ts'
const ns='import * as V from "three/webgpu";'
const shared={
  'src/constants.ts':'export const a=1,b=2,c=3,d=4,e=5,f=6;',
  'src/calc.ts':'import {a} from "./constants";export const g=a+1,h=8,i=9,j=10,k=11,l=12;',
}
const meshFiles={
  [mesh]:'import {g} from "./calc";self.onmessage=e=>self.postMessage(g+e.data);',
  ...shared,
}
const detailFiles={
  [detail]:'import {get} from "./one";self.onmessage=e=>self.postMessage(get(e.data));',
  'src/one.ts':ns+'import {tone} from "./two";export const get=(x:number)=>new V.Vector3(x,tone,1).x;',
  'src/two.ts':ns+'import {value} from "./three";export const tone=new V.Color(value).r;',
  'src/three.ts':'import {g} from "./calc";export type Flag=number;export const value=g;',
  ...shared,
}
const host=ns+
  'import type {Flag} from "./three";\n'+
  'import {a,b,c,d,e,f} from "./constants";import {g,h,i,j,k,l} from "./calc";\n'+
  'export const size:Flag=a+b+c+d+e+f+g+h+i+j+k+l;\n'+
  'export class World { label="PRIVATE_HOST"; }\n'+
  'export function init(){\n'+
  'const group=new V.Group(),material=new V.MeshBasicNodeMaterial();\n'+
  'const start=new V.Vector3(),end=new V.Vector3(),texture=new V.Data3DTexture();\n'+
  'const left=new V.BufferGeometry(),right=new V.BufferGeometry();\n'+
  'const attrs=['+Array(8).fill('new V.BufferAttribute(new Float32Array(3),3)').join(',')+'];\n'+
  'const m=new V.Mesh(left,material),n=new V.Mesh(right,material);\n'+
  'const shell=new V.Sphere(start),box=new V.Box3(start,end);\n'+
  'texture.format=V.RedFormat;texture.magFilter=V.NearestFilter;texture.wrapS=V.RepeatWrapping;\n'+
  'const count=navigator.hardwareConcurrency,at=performance.now();\n'+
  'const first=Array.from({length:2},()=>new Worker(new URL("./mesh.ts",import.meta.url)));\n'+
  'const second=new Worker(new URL("./details.ts",import.meta.url));\n'+
  'return [group,texture,attrs,m,n,shell,box,count,at,first,second]}'

function request(library,measure=false){
  function record(name,map,strip,lib){
    const entry=name.slice(strip)
    const files=Object.fromEntries(Object.entries(map).map(([n,s])=>[n.slice(strip),s]))
    const sha256=hashes(files)
    const r=measure?invoke(compiler,lib?['--worker-library-proof']:[],
      {workerProof:true,entry,files,sha256,library:lib}):{bytes:1,sha256:sha('unmeasured')}
    return {entry,sha256,digest:r.sha256,bytes:r.bytes}
  }
  const files={[entry]:host,...meshFiles,...detailFiles}
  const history={mesh:record(mesh,meshFiles,4),detail:record(detail,detailFiles,0,library),
    librarySha256:libraryHash(library)}
  return {entry,mesh,detail,files,sha256:hashes(files),library,history}
}
function seal(req){
  const r=invoke(dual,[proofFlag],req)
  assert.equal(r.compiledHost,false)
  assert.equal(r.executed,false)
  assert.equal(r.accepted,false)
  assert.match(r.binding,digest)
  return {...req,binding:r.binding}
}
function verify(req){
  const r=invoke(compiler,[hostFlag],req)
  assert.match(r.binding,digest)
  assert.match(r.hostSha256,digest)
  assert.notEqual(r.binding,req.binding)
  assert.ok(Number.isSafeInteger(r.bytes)&&r.bytes>0&&r.bytes<=16_000_000)
  // Recompute from the original worker records, independent of host code.
  const members=['Group','MeshBasicNodeMaterial','Vector3','Data3DTexture','BufferGeometry',
    'BufferAttribute','Mesh','Sphere','Box3','RedFormat','NearestFilter','RepeatWrapping']
  const binding=sha(JSON.stringify(['scene-host',1,req.binding,libraryHash(req.library),
    req.history.mesh.digest,req.history.detail.digest,members,r.hostSha256,r.bytes]))
  assert.deepEqual(r,{status:'static',binding,hostSha256:r.hostSha256,bytes:r.bytes,
    workersBinding:req.binding,librarySha256:req.history.librarySha256,sites:2,files:8,host:3,
    restored:true,compiledHost:true,executed:false,accepted:false})
  return r
}

test('host mode rejects malformed envelopes and never prints source or paths',()=>{
  const seven=request(Object.fromEntries(paths.map(k=>[k,'PRIVATE_LIBRARY'])))
  const req={...seven,binding:sha('unmeasured')}
  refuse(seven)
  refuse('\ufeff'+JSON.stringify(req))
  refuse({entry:'a.ts',files:{'a.ts':'export const privateTest=1'}},['--scene-host-pipe'])
  refuse(req,[hostFlag,'--worker-library-pipe'])
  refuse(req,[hostFlag,hostFlag])
  refuse({...req,binding:true})
  refuse({...req,workerPipe:true})
  refuse({...req,history:{...req.history,private:'PRIVATE_FIELD'}})
  refuse(JSON.stringify(req).replace('"bytes":','"bytes":1,"bytes":'))
  refuse({...req,sha256:{...req.sha256,[mesh]:sha('wrong')}})
  refuse(req)
})

function reverseKeys(v){
  if(!v||typeof v!=='object')return v
  return Object.fromEntries(Object.entries(v).reverse().map(([k,item])=>[k,reverseKeys(item)]))
}

test('host proof is order independent and binds the exact two prior worker proofs',
  {skip:!directory},()=>{
    assert.ok(isAbsolute(directory))
    for(const d of [directory,join(directory,'build')])assert.ok(lstatSync(d).isDirectory())
    const library=Object.fromEntries(paths.map(k=>{
      assert.ok(lstatSync(join(directory,k)).isFile())
      return [k,readFileSync(join(directory,k),'utf8')]
    }))
    const seven=request(library,true),req=seal(seven)
    const result=verify(req)
    assert.deepEqual(verify(reverseKeys(req)),result)

    // Rejections below start from a valid proof. Even repeated identical
    // values must not be lost to JSON.parse's last-key-wins behavior.
    const raw=JSON.stringify(req)
    refuse(raw.replace('"binding":','"binding":"'+req.binding+'","binding":'))
    refuse(raw.replace('"bytes":','"bytes":'+req.history.mesh.bytes+',"bytes":'))
    refuse({...req,launch:false})
    refuse({...req,binding:result.binding})
    refuse({...req,sha256:{...req.sha256,[entry]:sha('wrong')}})
    const aligned=structuredClone(req)
    aligned.history.detail.sha256['src/constants.ts']=sha('wrong')
    refuse(aligned)
    const changed=structuredClone(req)
    changed.history.mesh.digest=sha('different output')
    refuse(changed)
    refuse({...req,library:{...library,LICENSE:'PRIVATE_NOTICE'}})
    const update=source=>{
      const files={...req.files,[entry]:source}
      return {...seven,files,sha256:hashes(files)}
    }
    // A source-only change preserves both worker programs but invalidates
    // the old binding, even if it only changes a stripped comment.
    refuse({...update(host+'\n// PRIVATE_CHANGE'),binding:req.binding})
    // Re-seal the edited entry via the genuine dual CLI so a stale binding
    // cannot mask a missing main-thread namespace or member restriction.
    refuse(seal(update(host.replace('new V.Group()','new V.Color()'))))
    refuse(seal(update(host.replace('V.RedFormat','V.NearestFilter'))))
    refuse(seal(update(host+'\nfetch("PRIVATE")')))
    refuse(seal(update(host+'\nsetTimeout(()=>{},1)')))
    refuse({...update(host.replace('./details.ts','./mesh.ts')),binding:req.binding})
  })
