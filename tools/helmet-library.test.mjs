// Proof and private output only. The optional public distribution is read as opaque UTF-8
// text. No part of the library, Worker source or compiler output is evaluated.
import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {lstatSync,readFileSync} from 'node:fs'
import {isAbsolute,join} from 'node:path'
import {fileURLToPath} from 'node:url'

const compiler=fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))
const flag='--worker-library-proof'
const pipe='--worker-library-pipe'
const names=[
  'package.json','LICENSE','build/three.core.js','build/three.tsl.js','build/three.webgpu.js',
]
const entry='synthetic.ts'
const source=`import * as M from 'three/webgpu';
self.onmessage=e=>{ const p=new M.Vector3(1,2,3);self.postMessage(p.x) }`
const bare='self.onmessage=e=>{self.postMessage(e.data)}'
const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')
const hex=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
const request=(library,text=source)=>({
  workerProof:true,entry,files:{[entry]:text},sha256:{[entry]:digest(text)},library,
})
function imitation(){
  return {
    'package.json':JSON.stringify({name:'three',version:'0.187.0',license:'MIT'}),
    LICENSE:'SYNTHETIC_NOTICE',
    'build/three.core.js':'export class Vector3 {}',
    'build/three.tsl.js':'export const mock = 1',
    'build/three.webgpu.js':'throw Error("MUST_NOT_RUN");export class Vector3 {}',
  }
}

function pipeRequest(library,expected,text=source){
  return {workerPipe:true,entry,files:{[entry]:text},sha256:{[entry]:digest(text)},library,expected}
}

function run(input,flags,expected){
  const script=expected===0&&flags.length===1&&flags[0]===pipe
  const child=spawnSync(process.execPath,[compiler,...flags],{
    input:typeof input==='string'?input:JSON.stringify(input),
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
    encoding:'utf8',timeout:45_000,maxBuffer:script?16_000_000:4096,
  })
  // Deliberately avoid echoing stdin, output strings, paths or the library on a failure.
  assert.ok(!child.error,'static proof subprocess failed or returned excess output')
  assert.equal(child.status,expected)
  assert.ok(child.stderr===''&&(script||child.stdout.length<1024))
  let result
  try{result=JSON.parse(child.stdout)}catch{assert.fail('non-JSON proof response')}
  assert.ok(result&&typeof result==='object'&&!Array.isArray(result))
  if(script){
    assert.ok(Object.keys(result).length===1&&typeof result.script==='string')
    return result
  }
  assert.ok(!/synthetic\.ts|MUST_NOT_RUN|SYNTHETIC_NOTICE|__maoeLink|self\.onmessage/i
    .test(child.stdout))
  return result
}
function deny(input,flags=[flag]){
  const result=run(input,flags,2)
  assert.deepEqual(Object.keys(result),['code'])
  assert.ok(typeof result.code==='string'&&/^[A-Z][A-Z0-9_]{0,63}$/.test(result.code))
  return result.code
}
function prove(input){
  const result=run(input,[flag],0)
  assert.deepEqual(Object.keys(result).sort(),[
    'accepted','bytes','count','executed','libraryModules','librarySha256','sha256','status',
  ])
  assert.equal(result.status,'static')
  assert.equal(result.executed,false)
  assert.equal(result.accepted,false)
  assert.equal(result.count,Object.keys(input.files).length)
  assert.equal(result.libraryModules,3)
  assert.ok(hex(result.librarySha256)&&hex(result.sha256))
  const pins=Object.keys(input.library).sort().map(name=>[name,digest(input.library[name])])
  assert.equal(result.librarySha256,digest(JSON.stringify(pins)))
  assert.ok(Number.isSafeInteger(result.bytes)&&result.bytes>0)
  return result
}

test('matching version text and caller-supplied hashes cannot authorize synthetic bytes',()=>{
  const library=imitation(),input=request(library)
  deny(input)
  deny({...input,sha256:{[entry]:'0'.repeat(64)}})
  deny({...input,librarySha256:digest(JSON.stringify(library))})
  deny({...input,library:{...library,'build/extra.js':'export const unused=0'}})
  const missing={...library}
  delete missing.LICENSE
  deny(request(missing))
  deny(request({...library,LICENSE:{text:library.LICENSE}}))
  deny(request({...library,'package.json':'{"name":"three","version":"0.160.1"}'}))
})

test('one explicit switch and one exact envelope are required, without a script pipe',()=>{
  const input=request(imitation())
  for(const flags of [[],[flag+'=true'],[flag,flag],[flag,'--extra'],['--worker-pipe'],
    [flag,'--worker-pipe'],['--worker-pipe',flag]])deny(input,flags)
  for(const extra of [
    {workerProof:1},{execute:true},{aliases:{}},{script:true},{expected:'a'.repeat(64)},
    {workerPipe:true},{sha256:undefined},{files:[]},
  ])deny({...input,...extra})
  // Both of these would be well-formed input to an older, less specific entrypoint.
  const ordinary=request(undefined,bare)
  deny(ordinary)
  const page={entry,files:{[entry]:'export const value=1'}}
  deny(page,[flag+'=true'])
  deny(page,['--worker-pipe',flag])
  deny({entry,files:{[entry]:'export const value=1'}})
  deny({workerPipe:true,entry,files:ordinary.files,sha256:ordinary.sha256,expected:'a'.repeat(64)})
})

test('private library output needs one exact flag, a distinct request and pinned bytes',()=>{
  const input=pipeRequest(imitation(),'a'.repeat(64))
  for(const flags of [[],[flag],[pipe+'=true'],[pipe,pipe],[pipe,'--extra'],['--worker-pipe'],
    [flag,pipe],[pipe,flag],[pipe,'--worker-pipe'],['--worker-pipe',pipe]])
    assert.equal(deny(input,flags),'WORKER_INPUT')
  for(const extra of [
    {expected:undefined},{expected:null},{expected:'A'.repeat(64)},{expected:'a'.repeat(63)},
    {workerPipe:false},{workerPipe:1},{workerProof:true},{library:undefined},{aliases:{}},
    {files:[]},{sha256:undefined},{execute:true},{script:true},
  ])assert.equal(deny({...input,...extra},[pipe]),'WORKER_INPUT')
  assert.equal(deny(input,[pipe]),'LIBRARY_PIN')
  deny(request(imitation()),[pipe])
  deny(request(undefined,bare),[pipe])
  const page={entry,files:{[entry]:'export const value=1'}}
  deny(page,[pipe])
  deny(page,[pipe+'=true'])
  deny(page,['--worker-pipe',pipe])
})

const approved=process.env.MAOE_PINNED_LIBRARY
const optional={skip:approved?false:'requires an explicitly supplied verified public distribution'}
let cache
function readPinned(){
  if(cache)return cache
  assert.ok(approved&&isAbsolute(approved),'expected an absolute distribution directory')
  try{
    for(const dir of [approved,join(approved,'build')]){
      if(!lstatSync(dir).isDirectory())throw Error()
    }
    cache=Object.freeze(Object.fromEntries(names.map(name=>{
      const path=join(approved,name),stat=lstatSync(path)
      if(!stat.isFile()||!stat.size||stat.size>8_000_000)throw Error()
      const bytes=readFileSync(path),text=bytes.toString('utf8')
      if(bytes.length!==stat.size||!bytes.equals(Buffer.from(text,'utf8')))throw Error()
      return [name,text]
    })))
    return cache
  }catch{
    assert.fail('expected five regular UTF-8 distribution files')
  }
}

test('a fixed namespace constructor yields a deterministic, static-only receipt',optional,()=>{
  const library=readPinned(),input=request(library)
  const result=prove(input)
  assert.equal(result.count,1)
  const reordered=Object.fromEntries(Object.entries(library).reverse())
  assert.deepEqual(prove(request(reordered)),result)
  const changed=prove(request(library,source.replace('1,2,3','2,3,4')))
  assert.notEqual(changed.sha256,result.sha256)
  assert.equal(changed.librarySha256,result.librarySha256)
  prove(request(library,source.replace('const p=', 'const o={M:1};const p=').replace('1,2,3','o.M,2,3')))
})

test('every original byte including the notice and manifest is independently pinned',optional,()=>{
  const library=readPinned()
  for(const name of names)deny(request({...library,[name]:library[name]+' '}))
  for(const name of names){
    const incomplete={...library}
    delete incomplete[name]
    deny(request(incomplete))
  }
  deny(request({...library,'build/three.js':'export const extra=1'}))
  const drift=request(library)
  drift.files[entry]+='\n// inert change'
  deny(drift)
  const extra=request(library)
  extra.sha256['unused.ts']=digest('unused')
  deny(extra)
  const input=request(library)
  deny({...input,execute:true})
  const raw=JSON.stringify(input)
  deny(raw.replace('{"workerProof":','{"workerProof":false,"workerProof":'))
  deny(raw.replace('"library":{','"library":{"LICENSE":"SYNTHETIC_NOTICE",'))
  deny(raw.replace('"files":{','"files":{"synthetic.ts":"MUST_NOT_RUN",'))
  deny(input,['--worker-pipe'])
  deny(input,[])
})

test('a pinned library cannot authorize computed, detached or unapproved operations',optional,()=>{
  const library=readPinned()
  const use=body=>`import * as M from 'three/webgpu';self.onmessage=e=>{ ${body} }`
  for(const text of [
    source.replace('M.Vector3','M["Vector3"]'),
    source.replace('M.Vector3','M[e.data]'),
    source.replace('M.Vector3','M.WebGPURenderer'),
    source.replace('three/webgpu','three'),
    use('const ns=M;self.postMessage(new ns.Vector3(1,2,3).x)'),
    use('const {Vector3}=M;self.postMessage(new Vector3(1,2,3).x)'),
    use('self.postMessage(M)'),
    use('M.Vector3=e.data;self.postMessage(1)'),
    use('M.Vector3++;self.postMessage(1)'),
    use('({key:M.Vector3}=e.data);self.postMessage(1)'),
    use('self.postMessage({M})'),
    use('self.postMessage(e.data)'),
    bare,
    'self.onmessage=e=>{import("three/webgpu");self.postMessage(e.data)}',
    source.replace('self.postMessage(p.x)','fetch(e.data);self.postMessage(p.x)'),
  ])deny(request(library,text))
})

test('only a matching proof releases the same bytes to the private pipe',optional,()=>{
  const library=readPinned()
  const receipt=prove(request(library))
  const input=pipeRequest(library,receipt.sha256)
  const {script}=run(input,[pipe],0)
  assert.equal(Buffer.byteLength(script),receipt.bytes)
  assert.equal(digest(script),receipt.sha256)
  assert.ok(script.includes(library.LICENSE))
  const wrong=(receipt.sha256[0]==='a'?'b':'a')+receipt.sha256.slice(1)
  assert.equal(deny({...input,expected:wrong},[pipe]),'WORKER_OUTPUT_HASH')
  for(const flags of [[],[flag],['--worker-pipe'],[pipe,flag],[pipe,pipe]])deny(input,flags)
  deny(request(library),[pipe])
  deny({...input,workerProof:true},[pipe])
  deny({...input,library:{...library,LICENSE:library.LICENSE+' '}},[pipe])
  deny({...input,files:{[entry]:source+' '}},[pipe])
  const raw=JSON.stringify(input)
  for(const duplicate of [
    raw.replace('{"workerPipe":','{"workerPipe":false,"workerPipe":'),
    raw.replace('{"workerPipe":','{"expected":false,"workerPipe":'),
    raw.replace('"files":{','"files":{"synthetic.ts":"MUST_NOT_RUN",'),
    raw.replace('"sha256":{','"sha256":{"synthetic.ts":"",'),
    raw.replace('"library":{','"library":{"LICENSE":"",'),
  ])assert.equal(deny(duplicate,[pipe]),'WORKER_INPUT')
  for(const text of [source.replace('M.Vector3','M.WebGPURenderer'),
    source.replace('M.Vector3','M["Vector3"]')])
    assert.equal(deny(pipeRequest(library,receipt.sha256,text),[pipe]),'LIBRARY_MEMBER')
})
