// Entirely synthetic sources. Neither these tests nor the checker run the reducer.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {checkBook} from './helmet-book-core.mjs'

const path=fileURLToPath(new URL('./helmet-book-core.mjs',import.meta.url))
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const request=(source,entry='advance')=>({source,entry,sha256:sha(source)})
const simple='export function advance(p,i,n){return {progress:p,status:"ok"}}'
const wrap=s=>'export function advance(p,i,n){'+s+'}'
function accept(source){
  assert.deepEqual(checkBook(JSON.stringify(request(source))),{ok:true})
}
function reject(source){
  const out=checkBook(JSON.stringify(request(source)))
  assert.equal(out.ok,false,source)
  assert.match(out.code,/^BOOK_[A-Z_]+$/)
}
function cli(input,expected){
  const child=spawnSync(process.execPath,[path],{cwd:'/',input,encoding:'utf8',
    env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'},timeout:20000,maxBuffer:8192})
  assert.ifError(child.error)
  assert.equal(child.status,expected.ok?0:2)
  assert.equal(child.stderr,'')
  assert.deepEqual(JSON.parse(child.stdout),expected)
}

test('the CLI binds UTF-8 bytes and emits only a decision',()=>{
  const req=request('// 测试\r\n'+simple)
  cli(JSON.stringify(req),{ok:true})
  cli(JSON.stringify({...req,source:req.source.replace('\r','')}),{ok:false,code:'BOOK_PIN'})
  cli(Buffer.from([0xff]),{ok:false,code:'BOOK_INPUT'})
  for(const text of [
    '', 'null','[]',JSON.stringify({...req,extra:true}),JSON.stringify({...req,entry:'constructor'}),
    '{"\\u0065ntry":"surprise",'+JSON.stringify(req).slice(1),
    JSON.stringify(request('\ud800'+simple)),JSON.stringify(request(simple+'\0')),
  ])assert.deepEqual(checkBook(text),{ok:false,code:'BOOK_INPUT'})
  assert.equal(checkBook(JSON.stringify(request(simple,'other'))).ok,false)
})

test('no imports, secondary exports, executable initializers or disguised function shapes',()=>{
  for(const prefix of [
    'import type {Note} from "./inert";','type Alias=import("./x").T;',
    'import "./side";','export {x} from "./side";','export * from "./side";',
    '/// <reference path="./x.ts" />\n','declare const state:unknown;',
    'throw Error("must stay inert");','const start=advance(0,0,4);',
    'const x=1;','export function other(a,b){}','namespace A {}','enum S{A}',
  ])reject(prefix+simple)
  for(const invalid of [
    'export const advance=(p,i,n)=>p','export default function advance(p,i,n){}',
    'export async function advance(p,i,n){}','export function* advance(p,i,n){}',
    'export function advance(p,i){}','export function advance(p,i,n=4){}',
    'export function advance({x},i,n){}','export function advance(p,i,...n){}',
    'export function advance(p,i,n?){}','export function advance(this:any,i,n){}',
    'export function advance(p,i,n){','export function advance(p,i,i){}',
  ])reject(invalid)
})

test('unknown globals, host effects and indirect invocations fail closed',()=>{
  for(const expr of [
    'absent','document.title','globalThis','globalThis.fetch("x")','new Date()','Math.random()',
    'this','arguments','eval("1")','Function("return 1")()','import("./x")','require("x")',
    'p.constructor','p["constructor"]','p.__proto__','p[i]()','p.callback()',
    'p.x.pop()','p.x.sort()','Object.assign(p,{x:true})','advance(p,i,n)',
    '{get x(){return 1}}','{[i]:true}','{__proto__:null}','(p.x=true)',
  ])reject(wrap('return '+expr))
  for(const statement of [
    'p.x[i]=true;','const q=p.x;q[i]=true;','p.x=1;','i++;','delete p.x;',
    'const Array=p;return Array.isArray(p);','const f=p.x;return f();',
    'const q={slice:p.callback};return q.slice();','const q=p.x.slice();q[i]=false;',
    'const q=p.x.slice();q[n]=true;','const q=p.x.slice();const a=p.x;a[i]=true;',
    'const v=p.x.slice();if(true){const v=p.x;v[i]=true;}',
    'while(true){}','if(false){return navigator.userAgent}',
  ])reject(wrap(statement+'return p'))
})

test('a private validator and a fresh array copy in a synchronous TS reducer',()=>{
  accept(simple)
  accept(`
    export interface S { flags:boolean[], index:number, opened:boolean }
    type Result = {status:string,progress:S}
    function check(state:S,count:number):boolean{
      return Number.isSafeInteger(count)&&count%1===0&&Array.isArray(state.flags)&&state.flags.length===count
    }
    export function advance(state:S,index:number,count:number):Result{
      if(!check(state,count)||!Number.isInteger(index)||index<0||index>=count)
        return {status:"invalid",progress:state}
      const flags=state.flags.slice()
      if(flags[index])return {status:"unchanged",progress:{...state,flags}}
      flags[index]=true
      return {status:"advanced",progress:{flags,index:index+1,opened:index+1===count}}
    }
  `)
})

test('only the complete own-property check can use prototype and call',()=>{
  accept(`
    type Bits = { complete:boolean[] }
    type Report = {status:'advanced',progress:Bits}|{status:'invalid'}
    function valid(state:Bits,n:number):boolean{
      return n===4 && Object.prototype.hasOwnProperty.call(state.complete,0)
    }
    export function advance(state:Bits,i:number,n:number):Report{
      if(!valid(state,n))return {status:'invalid'}
      const complete=[...state.complete]
      complete[i]=true
      return {status:'advanced',progress:{complete}}
    }
  `)
  for(const expr of [
    'Object.prototype.hasOwnProperty','Object.prototype.hasOwnProperty.call',
    'Object.prototype.hasOwnProperty.apply(p,i)','Object.prototype.hasOwnProperty.call(p)',
    'Object.prototype.hasOwnProperty.call(p,window.x)',
    'p.prototype.hasOwnProperty.call(p,i)','Object.prototype.hasOwnProperty?.call(p,i)',
    'Object.prototype.x.call(p,i)','Object.prototype.hasOwnProperty.call(...p)',
  ])reject(wrap('return '+expr))
  reject(wrap('const Object=p;return Object.prototype.hasOwnProperty.call(p,i)'))
})

const bounded=`
  type Steps = { bits: boolean[], cursor: number, full: boolean }
  type Report = { kind: "invalid" } | { kind: "later"|"read"|"changed", result: Steps }
  function valid(value:unknown,total:number):boolean {
    if(!Array.isArray(value)||value.length!==total)return false
    const list=value as unknown[]
    for(let slot=0;slot<total;slot++){
      if(!Object.prototype.hasOwnProperty.call(list,slot)||typeof list[slot]!=="boolean") return false
    }
    return true
  }
  export function advance(state:Steps,ordinal:number,total:number):Report {
    if(!Number.isInteger(total)||total<=0||!Number.isInteger(ordinal)||ordinal<0||ordinal>=total||
      state===null||typeof state!=="object"||!valid(state.bits,total))return {kind:"invalid"}
    const old=state.bits
    let cursor=0
    while(cursor<total&&old[cursor]) cursor++
    for(let k=cursor+1;k<total;k++)if(old[k]){return {kind:"invalid"}}
    const full=cursor===total
    if(state.cursor!==cursor||state.full!==full){return {kind:"invalid"}}
    const bits=old.slice()
    if(ordinal>cursor){return {kind:"later",result:{bits,cursor,full}}}
    if(ordinal<cursor){return {kind:"read",result:{bits,cursor,full}}}
    bits[ordinal]=true
    cursor++
    return {kind:"changed",result:{bits,cursor,full:cursor===total}}
  }
`
test('two counted scans, a bounded prefix and one write on an independent copy',()=>{
  accept(bounded)
  accept(wrap('const flags=p.flags.slice();if(!valid(i,n)||flags.length!==n)return p;'+
    'if(flags[i])return p;flags[i]=true;return {flags}')+
    ' function valid(i,n){return n===4&&i>=0&&i<n&&i%1===0}')
  accept(bounded.replace('slot<total','slot<list.length')
    .replace('cursor<total&&old[cursor]) cursor++','cursor<old.length&&old[cursor]===true){cursor++}'))
})
test('loop bounds, exact steps, ownership and array indices are binding-sensitive',()=>{
  for(const [before,after] of [
    ['slot=0','slot=-1'],['slot<total','slot<=total'],['slot<total','slot<total+1'],
    ['slot++','slot--'],['slot++','++slot'],['slot++','total++'],['slot++',''],
    ['list[slot]','list[total]'],['valid(state.bits,total)','valid(state.bits,total+1)'],
    ['valid(state.bits,total)','valid({length:9007199254740991},total)'],
    ['cursor<total&&',''],['cursor<total&&','cursor<total||'],['cursor<total','cursor<cursor+1'],
    ['cursor++','cursor--'],['cursor++','{cursor++;cursor++}'],
    ['cursor+1','cursor-1'],['k<total','k<ordinal'],['k++','cursor++'],
    ['if(old[k])','if(old[ordinal+1])'],['if(old[k])','if(old[k])continue;else '],
    ['const bits=old.slice()','const bits=old'],['bits[ordinal]=true','old[ordinal]=true'],
    ['bits[ordinal]=true','bits[ordinal]=true;bits[ordinal]=true'],
    ['bits[ordinal]=true','bits[cursor]=true'],['cursor++\n    return','total++\n    return'],
  ]){
    const changed=bounded.replace(before,after)
    assert.notEqual(changed,bounded,before)
    reject(changed)
  }
})
