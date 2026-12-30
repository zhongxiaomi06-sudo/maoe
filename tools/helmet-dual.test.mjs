// Reconstruct synthetic historical measurement records with the original
// command modes. Only their hashes, not their scripts, can cross the pipe.
import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {readFileSync,lstatSync} from 'node:fs'
import {join,isAbsolute} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
const sha=s=>createHash('sha256').update(s).digest('hex')
const hashes=files=>Object.fromEntries(Object.entries(files).map(([n,s])=>[n,sha(s)]))
const paths=['LICENSE','package.json','build/three.webgpu.js','build/three.core.js','build/three.tsl.js']
const cli=fileURLToPath(new URL('./helmet-dual.mjs',import.meta.url))
const compiler=fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))
const arg='--scene-workers-proof'
const dir=process.env.MAOE_PINNED_LIBRARY
const invoke=(tool,flags,req,ok)=>{
  const child=spawnSync(process.execPath,['--max-old-space-size=512',tool,...flags],{
    encoding:'utf8',env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'},timeout:90000,maxBuffer:2048,
    input:typeof req==='string'?req:JSON.stringify(req)
  })
  assert.ifError(child.error)
  assert.equal(child.stderr,'')
  assert.doesNotMatch(child.stdout,/PRIVATE|src\/|three|.ts"|\.js"|LinkTable|Worker\(/i)
  const result=JSON.parse(child.stdout)
  assert.equal(child.status,ok?0:2,result.code)
  if(!ok){
    assert.deepEqual(Object.keys(result),['code'])
    assert.match(result.code,/^DUAL_[A-Z_]+$/)
  }
  return result
}
const entry='src/entry.ts',mesh='src/mesh.ts',detail='src/details.ts'
const vector='import * as V from "three/webgpu";'
const grid={
  'src/constants.ts':'export const unit=2;',
  'src/calc.ts':'import {unit} from "./constants";export const n=unit+1;',
}
const base={
  [entry]:vector+'import {n} from "./calc";export function init(){'+
    'const v=new V.Group();throw Error("PRIVATE");'+
    'return [new Worker(new URL("./mesh.ts",import.meta.url)),'+
    'new Worker(new URL("./details.ts",import.meta.url)),v,n]}',
  ...grid,
}
const primary={
  [mesh]:'import {n} from "./calc";self.onmessage=e=>self.postMessage(n+e.data);',
  ...grid,
}
const secondary={
  [detail]:'import {get} from "./one"; self.onmessage=e=>self.postMessage(get(e.data))',
  'src/one.ts':vector+'import {c} from "./two";export const get=(x:number)=>new V.Vector3(x,c,1).x;',
  'src/two.ts':vector+'import {val} from "./three"; export const c=new V.Color(val).r;',
  'src/three.ts':'import {n} from "./calc";export const val=n;',
  ...grid,
}
const files={...base,...primary,...secondary}
function sample(library,positive=false){
  const worker=(name,map,prefix,lib)=>{
    const entry=name.slice(prefix)
    const input=Object.fromEntries(Object.entries(map).map(([k,v])=>[k.slice(prefix),v]))
    const pins=hashes(input)
    const result=positive?invoke(compiler,lib?['--worker-library-proof']:[],
      {workerProof:true,entry,files:input,sha256:pins,library:lib},true):{sha256:sha('x'),bytes:1}
    return {entry,sha256:pins,digest:result.sha256,bytes:result.bytes}
  }
  const history={mesh:worker(mesh,primary,4),detail:worker(detail,secondary,0,library),
    librarySha256:sha(JSON.stringify([...paths].sort().map(k=>[k,sha(library[k])])))}
  return {files,sha256:hashes(files),entry,mesh,detail,library,history}
}
test('proof needs an exact envelope and matching source identities in both roots',()=>{
  const req=sample(Object.fromEntries(paths.map(k=>[k,'PRIVATE'])))
  for(const flags of [[],[arg,arg],[arg,'--worker-pipe']])invoke(cli,flags,req,false)
  const deny=r=>invoke(cli,[arg],r,false).code
  const raw=JSON.stringify(req)
  assert.equal(deny(raw.replace('"bytes":','"bytes":3,"bytes":')),'DUAL_INPUT')
  assert.equal(deny({...req,launch:false}),'DUAL_INPUT')
  assert.equal(deny({...req,library:{...req.library,LICENSE:'other'}}),'DUAL_LIBRARY')
  const changed=structuredClone(req)
  changed.history.detail.sha256['src/constants.ts']=sha('drift')
  assert.equal(deny(changed),'DUAL_ALIGN')
  const wrong=structuredClone(req)
  wrong.history.mesh.entry=mesh
  assert.equal(deny(wrong),'DUAL_ALIGN')
  assert.equal(deny(req),'DUAL_OUTPUT')
})
test('pinned modules reproduce both historical roots exactly, report no host launch',
    {skip:!dir},()=>{
  assert.ok(isAbsolute(dir))
  for(const d of [dir,join(dir,'build')])assert.ok(lstatSync(d).isDirectory())
  const lib=Object.fromEntries(paths.map(k=>{
    assert.ok(lstatSync(join(dir,k)).isFile())
    return [k,readFileSync(join(dir,k),'utf8')]
  }))
  const req=sample(lib,true)
  const r=invoke(cli,[arg],req,true)
  assert.deepEqual([r.status,r.files,r.host,r.shared,r.executed,r.accepted,r.compiledHost],
    ['static',8,3,2,false,false,false])
  assert.match(r.binding,/^[0-9a-f]{64}$/)
  for(const k of ['mesh','detail'])assert.deepEqual(r[k],{
    bytes:req.history[k].bytes,count:k==='mesh'?3:6,sha256:req.history[k].digest})
  const bad=structuredClone(req)
  bad.history.detail.bytes++
  assert.equal(invoke(cli,[arg],bad,false).code,'DUAL_OUTPUT')
  const fake=sample({...lib,LICENSE:'PRIVATE'})
  fake.history.mesh=req.history.mesh
  assert.equal(invoke(cli,[arg],fake,false).code,'DUAL_DETAIL_COMPILER')
})
