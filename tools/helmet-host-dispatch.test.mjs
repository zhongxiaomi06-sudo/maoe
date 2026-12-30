// Synthetic TypeScript only. No emitted host, vendor module or Worker is executed.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {prepareHost} from './helmet-host-dispatch.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const workers=Object.freeze({mesh:sha('first compiled worker'),detail:sha('second compiled worker')})
const entry='src/entry.ts',mesh='src/right.ts',detail='src/left.ts'
const lib='import * as V from "three/webgpu";'
const grid={
  'src/shared.ts':'import {scale} from "./unit";export const v=scale+1;',
  'src/unit.ts':'export const scale=3;',
}
const right="new Worker(new URL('./right.ts',import.meta.url))"
const left='new /* 保留 */ Worker(\r\n  new URL("./left.ts", import.meta.url)\r\n)'
function host(first,second){
  return '\uFEFF// 画面 🔎 '+right+'\r\n'+lib+'import {v} from "./shared";\r\n'+
    'const label="'+right+'";const pool:Worker[]=[];\r\n'+
    'export function open(){const create=()=>'+first+';pool.push('+second+');'+
    'return [create,new V.Group(),label,v]}\r\n'
}
function sample(main=host(left,right),extra={}){
  const files={
    [entry]:main,...grid,
    [mesh]:'import {v} from "./shared";self.onmessage=e=>self.postMessage(e.data+v)',
    [detail]:'import {f} from "./first";self.onmessage=e=>self.postMessage(f(e.data))',
    'src/first.ts':lib+'import {b} from "./next";export const f=(x:number)=>new V.Vector3(b,x,1)',
    'src/next.ts':lib+'import {a} from "./third";export const b=new V.Color(a).r;',
    'src/third.ts':'import {v} from "./shared";export const a=v;',
    ...extra,
  }
  const sha256=Object.fromEntries(Object.entries(files).map(([key,text])=>[key,sha(text)]))
  return {entry,mesh,detail,files,sha256}
}
function deny(...args){
  assert.throws(()=>prepareHost(...args),e=>e instanceof Error&&/^HOST_[A-Z_]+$/.test(e.message))
}

test('two sibling URLs bind by their resolved targets in either order, with exact byte recovery',()=>{
  for(const reverse of [false,true]){
    const ordered=(a,b)=>reverse?host(b,a):host(a,b)
    const text=ordered(left,right)
    const input=sample(text),before=JSON.stringify(input)
    Object.freeze(input.files)
    Object.freeze(input.sha256)
    Object.freeze(input)
    const first='new Worker("./detail-'+workers.detail+'.js")'
    const second='new Worker("./mesh-'+workers.mesh+'.js")'
    const expected=ordered(first,second)
    const result=prepareHost(input,workers)
    assert.deepEqual(result,{entry,files:{[entry]:expected,...grid},restored:true,sites:2})
    assert.equal(JSON.stringify(input),before)
    const original=result.files[entry].replace(first,left).replace(second,right)
    assert.ok(Buffer.from(text).equals(Buffer.from(original)))
    const shuffled=Object.fromEntries(Object.entries(input.files).reverse())
    assert.deepEqual(prepareHost({...input,files:shuffled},
      {detail:workers.detail,mesh:workers.mesh}),result)
  }
})

test('reject changed roots, missing or stale pins and unexpected inputs',()=>{
  const input=sample()
  for(const patch of [{mesh:detail,detail:mesh},{detail:mesh},{entry:mesh},{extra:false},
    {files:{...input.files,'unused.ts':'export {}'}},
    {sha256:{...input.sha256,[entry]:sha('other')}}])deny({...input,...patch},workers)
  for(const invalid of [null,{},[workers.mesh,workers.detail],{...workers,other:1},
    {...workers,[Symbol()]:false},{...workers,detail:workers.mesh},
    {...workers,mesh:workers.mesh.toUpperCase()},{...workers,mesh:workers.mesh.slice(1)},
    {...workers,detail:workers.detail+'\n'},{...workers,detail:0}])deny(input,invalid)
  let read=false
  deny(input,{mesh:workers.mesh,get detail(){read=true;return workers.detail}})
  assert.equal(read,false)
  deny(input,workers,true)
})

test('reject duplicate, shadowed or dynamically selected dispatches and top-level sites',()=>{
  for(const other of [
    left,right.replace('./right.ts','./missing.ts'),right.replace('./right.ts','./entry.ts'),
    right.replace('./right.ts','../src/right.ts'),right.replace("'./right.ts'",'name'),
    right.replace('import.meta.url','base'),right.slice(0,-1)+',{type:"module"})',
    'new Worker("./right.js")','new window.Worker("other")',
    '((Worker)=>'+right+')(other)','((URL)=>'+right+')(other)',
  ])deny(sample(host(left,other)),workers)
  deny(sample(host(left,'null')+';'+right),workers)
  for(const tail of [
    right,'const another=Worker','import("./other")','new SharedWorker("other")',
    'new document.defaultView["Worker"]("other")','const W=self.window["Worker"]',
    'new self.window[name]("other")','const shadow=URL','const url=import.meta.url',
  ])deny(sample(host(left,right)+';'+tail),workers)
  deny(sample(undefined,{'src/unit.ts':grid['src/unit.ts']+right}),workers)
})
