// Stdin-only synthetic Worker graphs. Never evaluate or persist a compiled bundle.
import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync,rmdirSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'

const compiler=fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))
const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')
const proof=files=>({
  workerProof:true,entry:'mesh.ts',files,
  sha256:Object.fromEntries(Object.entries(files).map(([name,text])=>[name,digest(text)])),
})
const graph=()=>({
  'mesh.ts':`import {sample} from "./math";
    self.onmessage = (e: MessageEvent<number>) => {
      const b = new Float32Array([sample(e.data)])
      self.postMessage({values:b}, {transfer:[b.buffer]})
    }`,
  'math.ts':`import {scale} from "./scale";
    export function sample(x:number):number { return scale(x)+1 }`,
  'scale.ts':'// 原样校验 UTF-8\nexport const scale = (x:number) => x*2',
})
const single=body=>proof({'mesh.ts':'self.onmessage = (e) => {'+body+'}'})

function check(input,refuse=false,args=[],script=args.length>0){
  const home=mkdtempSync(join(tmpdir(),'helmet-worker-'))
  try{
    const child=spawnSync(process.execPath,[compiler,...args],{
      cwd:home,env:{HOME:home,TMPDIR:home,PATH:'/usr/bin:/bin'},
      input:typeof input==='string'?input:JSON.stringify(input),encoding:'utf8',timeout:30_000,maxBuffer:4096,
    })
    assert.ifError(child.error)
    assert.equal(child.status,refuse?2:0)
    assert.equal(child.stderr,'')
    if(script&&!refuse){
      const reply=JSON.parse(child.stdout)
      assert.deepEqual(Object.keys(reply),['script'])
      assert.equal(typeof reply.script,'string')
      return reply
    }
    assert.doesNotMatch(child.stdout,/mesh\.ts|scale\.ts|neverRun|SYNTHETIC_PRIVATE|__maoeLink/i)
    const reply=JSON.parse(child.stdout)
    if(refuse){
      assert.deepEqual(Object.keys(reply),['code'])
      assert.equal(typeof reply.code,'string')
      assert.match(reply.code,/^[A-Z][A-Z0-9_]{0,63}$/)
    }else{
      assert.deepEqual(reply,{
        status:'static',count:Object.keys(input.files).length,
        sha256:reply.sha256,bytes:reply.bytes,executed:false,accepted:false,
      })
      assert.equal(typeof reply.sha256,'string')
      assert.match(reply.sha256,/^[a-f0-9]{64}$/)
      assert.ok(Number.isSafeInteger(reply.bytes)&&reply.bytes>0)
    }
    return reply
  }finally{
    rmdirSync(home)
  }
}
const deny=input=>check(input,true)

test('three typed files close over transferable buffers with a stable, code-sensitive digest',()=>{
  const files=graph()
  const first=check(proof(files))
  assert.deepEqual(check(proof(Object.fromEntries(Object.entries(files).reverse()))),first)
  files['scale.ts']=files['scale.ts'].replace('x*2','x*3')
  assert.notEqual(check(proof(files)).sha256,first.sha256)
  check(single('postMessage(e.data)'))
})

test('a top-level throwing initializer in a dependency is never evaluated',()=>{
  const files=graph()
  files['scale.ts']+='; export const neverRun = (()=>{throw new Error("SYNTHETIC_PRIVATE")})()'
  check(proof(files))
})

test('pins cover each exact UTF-8 source and nothing else',()=>{
  const missing=proof(graph())
  delete missing.sha256['math.ts']
  deny(missing)
  const extra=proof(graph())
  extra.sha256['unused.ts']=digest('unused')
  deny(extra)
  const drift=proof(graph())
  drift.files['scale.ts']+=' '
  deny(drift)
  const incomplete=graph()
  delete incomplete['scale.ts']
  deny(proof(incomplete))
  deny(proof({...graph(),'unused.ts':'export const other=0'}))
})

test('no opt-in by extra switches, partial flags or a normal module envelope',()=>{
  const input=proof(graph())
  for(const extra of [{aliases:{}},{execute:true},{workerProof:1},{sha256:undefined}]){
    deny({...input,...extra})
  }
  deny({entry:input.entry,files:input.files})
})

test('only the entry can register a single top-level handler and it cannot export',()=>{
  const entry=graph()['mesh.ts']
  for(const source of [
    entry+'; export const value=0',
    entry+'; self.onmessage=(e)=>{postMessage(e.data)}',
    'const f=(e)=>{postMessage(e.data)}',
    'if(true){self.onmessage=(e)=>{postMessage(e.data)}}',
    entry.replace('sample(e.data)','missingBinding(e.data)'),
  ]){
    const files=source.includes('import ')?graph():{}
    deny(proof({...files,'mesh.ts':source}))
  }
  const files=graph()
  files['scale.ts']+='; self.postMessage(0)'
  deny(proof(files))
})

test('only relative static TS edges with matching exports are allowed',()=>{
  const files=graph()
  for(const ref of ['synthetic-package','node:fs','../outside','/absolute']){
    deny(proof({'mesh.ts':files['mesh.ts'].replace('./math',ref)}))
  }
  deny(proof({...files,'scale.ts':'export const other=1'}))
  deny(proof({...files,'scale.ts':'export const scale=(x:number)=>missing(x)'}))
  deny(proof({'mesh.ts':files['mesh.ts'],'math.js':'export const sample=x=>x'}))
  deny(single('import("./SYNTHETIC_PRIVATE.ts");postMessage(e.data)'))
  deny(single('importScripts("./SYNTHETIC_PRIVATE.js");postMessage(e.data)'))
})

test('worker scope rejects nested workers, network, shared memory and page-only globals',()=>{
  for(const operation of [
    'new Worker("./SYNTHETIC_PRIVATE.js")',
    'fetch("./SYNTHETIC_PRIVATE")',
    'new SharedArrayBuffer(32)',
    'Atomics.load(e.data,0)',
    'document.body',
  ])deny(single(operation+';postMessage(e.data)'))
  deny(single('const SYNTHETIC_PRIVATE = ;postMessage(e.data)'))
  const a=deny(single('postMessage(SYNTHETIC_PRIVATE_A)'))
  const b=deny(single('postMessage(SYNTHETIC_PRIVATE_B)'))
  assert.deepEqual(a,b)
})

const pipeFlag=['--worker-pipe']
const pipe=({entry,files,sha256},expected)=>({workerPipe:true,entry,files,sha256,expected})

test('private pipe returns the exact previously measured classic bytes without execution',()=>{
  const files=graph()
  files['scale.ts']+='; export const neverRun=(()=>{throw new Error("SYNTHETIC_PRIVATE:未执行")})()'
  const request=proof(files), before=check(request)
  const output=check(pipe(request,before.sha256),false,pipeFlag)
  assert.equal(Buffer.byteLength(output.script),before.bytes)
  assert.equal(digest(output.script),before.sha256)
  assert.ok(output.script.includes('self.onmessage')&&output.script.includes('SYNTHETIC_PRIVATE'))
  assert.ok(!output.script.includes('MAOECore'))
  assert.deepEqual(check(request),before)
  const normal=check({entry:'main.ts',files:{'main.ts':'export const n=1'}},false,[],true)
  assert.ok(normal.script.includes('MAOECore'))
})

test('pipe flag is unique and mandatory and cannot convert other envelopes',()=>{
  const request=proof(graph()), expected=check(request).sha256
  const input=pipe(request,expected)
  for(const flags of [[],['--worker-pipe=true'],[...pipeFlag,'--other'],[...pipeFlag,...pipeFlag]]){
    check(input,true,flags)
  }
  for(const bad of [
    request,{entry:'main.ts',files:{'main.ts':'export const value=1'}},
    {...input,workerProof:true},{...input,aliases:{}},{...input,workerPipe:1},
    {...input,workerPipe:false},{...input,expected:undefined},{...input,expected:expected.toUpperCase()},
    {...input,expected:expected+' '},{...input,expected:[expected]},
    JSON.stringify(input).replace('{','{"expected":"SYNTHETIC_PRIVATE",'),
    JSON.stringify(input).replace('"files":{','"files":{"mesh.ts":"SYNTHETIC_PRIVATE",'),
  ])check(bad,true,pipeFlag)
})

test('pipe reruns source pins and Worker checks and refuses a changed compiled digest',()=>{
  const request=proof(graph()), expected=check(request).sha256
  const input=pipe(request,expected)
  const changed=graph()
  changed['scale.ts']=changed['scale.ts'].replace('x*2','x*3')
  assert.equal(check(pipe(proof(changed),expected),true,pipeFlag).code,'WORKER_OUTPUT_HASH')
  // A comment does not change the emitted program. Its source pin must still match.
  const drift=graph()
  drift['scale.ts']+='\n// SYNTHETIC_PRIVATE'
  assert.equal(check({...input,files:drift},true,pipeFlag).code,'WORKER_HASH')
  const network=single('fetch("./SYNTHETIC_PRIVATE"); postMessage(e.data)')
  assert.equal(check(pipe(network,expected),true,pipeFlag).code,'WORKER_API')
})
