// Synthetic sibling of the three-root proof tests. Imported by the separate
// observation tests. Neither the generated host nor its workers run here.
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {readFileSync,lstatSync} from 'node:fs'
import {join,isAbsolute} from 'node:path'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
import {loadSealed} from './helmet-modules.mjs'

const here=s=>fileURLToPath(new URL(s,import.meta.url))
const node=here('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node')
const compiler=here('./helmet-modules.mjs'),dual=here('./helmet-dual.mjs')
const env={HOME:'/dev/null',PATH:'/usr/bin:/bin'}
const sha=s=>createHash('sha256').update(s).digest('hex')
const hashes=files=>Object.fromEntries(Object.entries(files).map(([k,s])=>[k,sha(s)]))
const directory=process.env.MAOE_PINNED_LIBRARY
const paths=['LICENSE','package.json','build/three.core.js','build/three.tsl.js','build/three.webgpu.js']

function receipt(tool,args,data,status=0){
  const child=spawnSync(node,['--max-old-space-size=512',tool,...args],{
    input:JSON.stringify(data),encoding:'utf8',timeout:180000,maxBuffer:2048,env,
  })
  assert.ok(!child.error&&!child.signal&&child.stderr==='',
    'unexpected proof process status')
  let out
  try{out=JSON.parse(child.stdout)}catch{assert.fail('missing static receipt')}
  assert.ok(child.stdout===JSON.stringify(out)+'\n'&&!/script|PRIVATE|LinkTable|new Worker|\.ts"/.test(child.stdout))
  assert.equal(child.status,status,/^[A-Z_]{1,48}$/.test(out?.code)?out.code:'proof rejected')
  return out
}

const entry='scene.ts',mesh='mesh.ts',detail='detail.ts'
const ns='import * as V from "three/webgpu";'
const shared={
  'axes.ts':'export const a=1,b=2,c=3,d=4,e=5,f=6;',
  'units.ts':'import {a} from "./axes";export const g=a,h=8,i=9,j=10,k=11,l=12;',
}
const left={...shared,[mesh]:'import {g} from "./units";self.onmessage=e=>self.postMessage(e.data+g);'}
const right={...shared,
  [detail]:'import {offset} from "./one";self.onmessage=e=>self.postMessage(offset(e.data));',
  'one.ts':ns+'import {value} from "./two";export const offset=(n:number)=>new V.Vector3(n,value,1).x;',
  'two.ts':ns+'import {tone} from "./three";export const value=new V.Color(tone).r;',
  'three.ts':'import {g} from "./units";export const tone=g;',
}
// Different source order than the returned role order. No top-level factory call.
const host=ns+`
  import {a,b,c,d,e,f} from "./axes";
  import {g,h,i,j,k,l} from "./units";
  export class World {}
  export function init(input: number){
    const group=new V.Group(),material=new V.MeshBasicNodeMaterial()
    const start=new V.Vector3(),end=new V.Vector3(),image=new V.Data3DTexture()
    const first=new V.BufferGeometry(),second=new V.BufferGeometry()
    const attrs=[${Array(8).fill('new V.BufferAttribute(new Float32Array(3),3)').join(',')}]
    const pair=[new V.Mesh(first,material),new V.Mesh(second,material)]
    const bounds=[new V.Sphere(start),new V.Box3(start,end)]
    image.format=V.RedFormat
    image.magFilter=V.NearestFilter
    image.wrapS=V.RepeatWrapping
    const jobs=[new Worker(new URL("./mesh.ts",import.meta.url)),
      new Worker(new URL("./detail.ts",import.meta.url))]
    return [input,group,attrs,pair,bounds,image,jobs,navigator.hardwareConcurrency,performance.now()]
  }
  export const size={x:a,y:b,z:c}
`

export function example(){
  assert.ok(directory&&isAbsolute(directory),'pinned library required')
  for(const path of [directory,join(directory,'build')])assert.ok(lstatSync(path).isDirectory())
  const library=Object.fromEntries(paths.map(k=>{
    const path=join(directory,k)
    assert.ok(lstatSync(path).isFile())
    return [k,readFileSync(path,'utf8')]
  }))
  function record(entry,files,library){
    const sha256=hashes(files)
    const r=receipt(compiler,library?['--worker-library-proof']:[],
      {workerProof:true,entry,files,sha256,library})
    assert.ok(r.status==='static'&&r.executed===false&&r.accepted===false)
    return {entry,sha256,digest:r.sha256,bytes:r.bytes}
  }
  const files={[entry]:host,...left,...right}
  const history={mesh:record(mesh,left),detail:record(detail,right,library),
    librarySha256:sha(JSON.stringify([...paths].sort().map(k=>[k,sha(library[k])])))}
  const prior={entry,mesh,detail,files,sha256:hashes(files),history,library}
  const workers=receipt(dual,['--scene-workers-proof'],prior)
  assert.ok(workers.status==='static'&&workers.compiledHost===false&&workers.files===8)
  const original={...prior,binding:workers.binding}
  const proof=receipt(compiler,['--scene-host-proof'],original)
  const {binding,hostSha256,bytes}=proof
  assert.deepEqual(proof,{status:'static',binding,hostSha256,bytes,workersBinding:workers.binding,
    librarySha256:history.librarySha256,sites:2,files:8,host:3,restored:true,
    compiledHost:true,executed:false,accepted:false})
  return {original,binding,hostSha256,bytes}
}

// Importing this file from the private harness must not start tests or print TAP.
if(import.meta.main){
  const {default:test}=await import('node:test')
  const reject=text=>assert.rejects(loadSealed(text),/^Error: HOST_[A-Z_]+$/)
  const pin='0'.repeat(64)

  test('import does not consume stdin or expose a command line script mode',()=>{
    const check=spawnSync(node,['--input-type=module','-e',
      'import {loadSealed} from "./tools/helmet-modules.mjs";'+
      'import {example} from "./tools/helmet-host-load.test.mjs";'+
      'if(typeof loadSealed!=="function"||typeof example!=="function")process.exitCode=1'],{
      cwd:here('../'),input:'not a proof',encoding:'utf8',env,timeout:15000,maxBuffer:2048,
    })
    assert.ok(check.status===0&&check.stdout===''&&check.stderr==='')
    for(const mode of ['--scene-host-pipe','--scene-host-load']){
      assert.deepEqual(receipt(compiler,[mode],{},2),{code:'HOST_MODE'})
    }
    assert.deepEqual(receipt(compiler,['--scene-host-proof'],{},2),{code:'HOST_INPUT'})
  })

  test('only a well-formed, bounded, exact JSON envelope reaches verification',async()=>{
    const req={original:{},binding:pin,hostSha256:pin,bytes:1}
    await assert.rejects(loadSealed('汉'.repeat(2_667_009)),/^Error: HOST_LIMIT$/)
    for(const text of [null,req,Buffer.from('{}'),'','\ufeff{}','\ud800','{}',
      JSON.stringify({...req,script:'PRIVATE'}),
      JSON.stringify({...req,original:[]}),JSON.stringify({...req,bytes:0}),
      JSON.stringify({...req,bytes:1.5}),JSON.stringify({...req,bytes:16_000_001}),
      JSON.stringify({...req,binding:'A'.repeat(64)}),JSON.stringify({...req,hostSha256:1})]){
      await reject(text)
    }
  })

  test('the exact old receipt releases only the recompiled host and role names',
    {skip:!directory},async()=>{
      const req=example(),raw=JSON.stringify(req)
      const result=await loadSealed(raw)
      assert.deepEqual(Object.keys(result).sort(),['roles','script'])
      assert.deepEqual(result.roles,['size','World','init'])
      assert.equal(sha(result.script),req.hostSha256)
      assert.equal(Buffer.byteLength(result.script),req.bytes)
      for(const key of ['mesh','detail']){
        assert.ok(result.script.includes('./'+key+'-'+req.original.history[key].digest+'.js'))
      }
      // A second spelling of the same key must be rejected even if the
      // retained value would otherwise form the original pinned request.
      await reject('{"b\\u0079tes":'+req.bytes+','+raw.slice(1))
      await reject(raw.replace('"entry":','"entry":"PRIVATE","entry":'))
      await reject(raw.replace('"mesh.ts":','"mesh.ts":"PRIVATE","mesh.ts":'))
      await reject(JSON.stringify({...req,script:result.script}))
      await reject(JSON.stringify({...req,original:{...req.original,binding:pin}}))
      const changed=structuredClone(req)
      changed.original.files[entry]+='\n// PRIVATE'
      changed.original.sha256[entry]=sha(changed.original.files[entry])
      await reject(JSON.stringify(changed))
      for(const field of [{binding:pin},{hostSha256:pin},{bytes:req.bytes+1}]){
        await assert.rejects(loadSealed(JSON.stringify({...req,...field})),/^Error: HOST_SEAL$/)
      }
    })
}
