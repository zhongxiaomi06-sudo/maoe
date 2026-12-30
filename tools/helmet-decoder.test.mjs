// Fixed examples only: the subject source is always JSON data on stdin.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

const file=fileURLToPath(new URL('./helmet-decoder.mjs',import.meta.url))
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const pin=source=>({source,sha256:sha(source)})
function invoke(req,error,args=[]){
  const input=typeof req==='string'||Buffer.isBuffer(req)?req:JSON.stringify(req)
  const proc=spawnSync(process.execPath,['--max-old-space-size=384',file,...args],{
    input,encoding:'utf8',timeout:12000,maxBuffer:65536,
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
  })
  assert.ifError(proc.error)
  assert.equal(proc.stderr,'')
  assert.doesNotMatch(proc.stdout,/PRIVATE|MUST_NOT_RUN|https?:|secret\.mjs|AGFzbQ|"source"|stack/)
  assert.equal(proc.status,error?2:0,proc.stdout)
  const value=JSON.parse(proc.stdout)
  if(error){assert.deepEqual(value,{code:'DECODER_'+error});return}
  const {status,sha256,executed,decoded,accepted,runnable,...facts}=value
  assert.equal(status,'static')
  assert.deepEqual([executed,decoded,accepted,runnable],[false,false,false,false])
  assert.match(sha256,/^[0-9a-f]{64}$/)
  function counts(obj){
    if(typeof obj==='boolean')return
    if(obj&&typeof obj==='object')return Object.values(obj).forEach(counts)
    assert.ok(Number.isSafeInteger(obj)&&obj>=0)
  }
  if(args[0]==='--shape'){
    assert.match(facts.parent,/^[a-f0-9]{64}$/)
    counts(facts.scopes)
  }else counts(facts)
  return value
}

test('scope evidence links the previous receipt and never approves Worker creation',()=>{
  const source=pin('const launch=()=>new Worker("x");throw "MUST_NOT_RUN"')
  const report=invoke(source,null,['--shape'])
  assert.equal(report.parent,invoke(source).sha256)
  assert.equal(report.scopes.workerPolicy.keepBlocked,true)
  assert.equal(report.scopes.workerPolicy.loadWithoutWorkerProven,false)
})

test('UMD with a custom payload and a header-looking payload, no execution or decoding',()=>{
  const a='AGFzbQ'+'!'.repeat(4090),b='咖'.repeat(9123)
  const source=syntheticUMD(a,b)
  const proof=invoke(pin(source))
  assert.equal(proof.bytes,Buffer.byteLength(source))
  assert.deepEqual([proof.entry.umd,proof.entry.commonjs,proof.entry.amd,proof.entry.esm],
    [true,true,true,false])
  assert.deepEqual([proof.entry.topCalls,proof.entry.topNew,proof.entry.topIife],[1,0,1])
  assert.deepEqual([proof.strings.threshold,proof.strings.longCount,proof.strings.wasmPrefixes],
    [4096,2,1])
  assert.deepEqual(proof.strings.long,[
    {length:4096,prefix:true,chunk:false},{length:9123,prefix:false,chunk:false},
  ])
  assert.equal(proof.wasm.refs,3)
  assert.equal(proof.wasm.properties,3)
  assert.equal(proof.wasm.constructs,2)
  assert.equal(proof.wasm.calls,1)
  assert.deepEqual([proof.wasm.module,proof.wasm.instance,proof.wasm.instantiate],[1,1,1])
  const stable=invoke({sha256:sha(source),source})
  assert.deepEqual(stable,proof)
  const other=invoke(pin(syntheticUMD(a,'吗'.repeat(b.length))))
  assert.notEqual(other.sha256,proof.sha256)
  assert.deepEqual({...other,sha256:proof.sha256},proof)
})

function syntheticUMD(a,b){
  return '(function(root,factory){'+
    'if(typeof module==="object")module["exports"]=factory();'+
    'else if(typeof define==="function"&&define.amd)define([],factory);'+
    'else root.PRIVATE=factory();'+
    '})(this,function(){'+
    'throw Error("MUST_NOT_RUN");'+
    'const PRIVATE='+JSON.stringify(a)+',second='+JSON.stringify(b)+';'+
    'const m=new WebAssembly.Module(PRIVATE);'+
    'return [new globalThis.WebAssembly["Instance"](m),WebAssembly.instantiate(second)]});'
}

test('ES module, globals, bracket literals and computed expressions remain distinct',()=>{
  const source=[
    'import PRIVATE from "./secret.mjs";export const hidden=import.meta.url;',
    'import(PRIVATE);new Worker(new URL("./secret.mjs",hidden));',
    'new globalThis["SharedWorker"](hidden);',
    'self["importScripts"](hidden);URL.createObjectURL(new Blob([]));',
    'const key=PRIVATE, obj={ [key]: 1, ["fixed"]: 2, eval: false };',
    'fetch("https://PRIVATE.invalid");document.createElement("script");',
    'new XMLHttpRequest();new self.WebSocket(hidden);',
    'WebAssembly["compile"](null);WebAssembly[`validate`](PRIVATE);',
    'new self.WebAssembly.Memory({initial:1});WebAssembly[key](null);',
    'obj[key]();obj[1]();obj[`x${key}`]();',
    'new Function("throw 0");(0,eval)("throw 0");globalThis.eval("throw 0");',
    'obj.constructor("PRIVATE");setTimeout("throw 0");setInterval(()=>{},1)',
  ].join('\n')
  const {entry,sites,wasm,dynamic}=invoke(pin(source))
  assert.deepEqual([entry.imports,entry.exports,entry.meta,entry.esm],[1,1,1,true])
  assert.equal(entry.umd,false)
  assert.deepEqual(dynamic,{imports:1,computedAccess:3,computedKeys:1,
    constructorCalls:1,stringTimers:1,objectUrls:1})
  for(const name of ['worker','sharedWorker','url','blob','xhr','socket','function'])
    assert.equal(sites[name].constructs,1,name)
  for(const name of ['importScripts','fetch'])assert.equal(sites[name].calls,1)
  assert.equal(sites.document.methodCalls,1)
  assert.equal(sites.eval.calls,2)
  assert.equal(sites.eval.refs,2)
  assert.deepEqual([wasm.compile,wasm.validate,wasm.memory,wasm.computed,wasm.other],[1,1,1,1,0])
  assert.equal(wasm.calls,3)
})

test('static tokens, comments, templates and no branch assumptions',()=>{
  const source=[
    '/* module.exports=fetch(); define.amd; eval() */',
    'const t="eval() new Worker() WebAssembly.Module()";',
    'const a=`'+'z'.repeat(4095)+'`;',
    'const b=`'+'x'.repeat(4096)+'${PRIVATE}`;',
    'const c="data:application/wasm;base64,AGFzbQ'+'x'.repeat(4096)+'";',
    'if(false) exports["PRIVATE"]=require("secret.mjs");',
    'new URL("secret.mjs");',
  ].join('\n')
  const {entry,sites,wasm,strings}=invoke(pin(source))
  assert.deepEqual([entry.commonjs,entry.amd,entry.umd,entry.topNew],[true,false,false,1])
  assert.equal(entry.exportsWrites,1)
  assert.equal(entry.requires,1)
  assert.equal(entry.moduleWrites,0)
  assert.equal(wasm.refs,0)
  for(const name of ['worker','eval','fetch'])assert.equal(sites[name].refs,0)
  assert.equal(strings.longCount,2)
  assert.deepEqual(strings.long.map(x=>[x.chunk,x.prefix]),[[true,false],[false,true]])
})

test('strict stdin and digest verification, including escaped duplicate keys',()=>{
  const req=pin('throw Error("MUST_NOT_RUN");')
  for(const bad of [
    {},[],true,{...req,path:'/PRIVATE'},pin(''),pin('   '),pin('/PRIVATE/secret.mjs'),
    pin('folder/secret.mjs'),pin('C:\\PRIVATE\\secret.mjs'),pin('\ud800'),
    {...req,sha256:'A'.repeat(64)},JSON.stringify(req)+'{}',
    '{"source":false,"source":'+JSON.stringify(req.source)+',"sha256":"'+req.sha256+'"}',
    '{"sha256":0,"sha\\u0032\\u0035\\u0036":"'+req.sha256+'","source":'+
      JSON.stringify(req.source)+'}',
    Buffer.from([0xc3,0x28]),
  ])invoke(bad,'INPUT')
  invoke(req,'INPUT',['/PRIVATE/secret.mjs'])
  invoke({...req,sha256:'0'.repeat(64)},'HASH')
  for(const bad of ['function PRIVATE( {','let PRIVATE: number;', 'return 7;',
    '/* PRIVATE */','let x;let x;'])invoke(pin(bad),'SYNTAX')
})

test('two million byte ceiling is for the decoded UTF-8 source, not the JSON wire length',()=>{
  const exact='const a="'+'a'.repeat(1_999_990)+'"'
  assert.equal(Buffer.byteLength(exact),2_000_000)
  assert.equal(invoke(pin(exact)).bytes,2_000_000)
  invoke(pin(exact+';'),'LIMIT')
  invoke(pin('const a="'+'咖'.repeat(666664)+'"'),'LIMIT')
})
