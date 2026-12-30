// Synthetic fixtures only. One known, self-contained data binding is also run.
import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {runInNewContext} from 'node:vm'
import {fileURLToPath} from 'node:url'
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'

const compiler=fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))
const call=(input,expected)=>{
  const child=spawnSync(process.execPath,[compiler],{
    input:typeof input==='string'?input:JSON.stringify(input),cwd:'/',encoding:'utf8',
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:30000,maxBuffer:16_000_000,
  })
  assert.ifError(child.error)
  assert.equal(child.stderr,'')
  const result=JSON.parse(child.stdout)
  assert.equal(child.status,expected?2:0,JSON.stringify({code:result.code}))
  if(expected){
    assert.deepEqual(result,{code:expected})
    return
  }
  assert.deepEqual(Object.keys(result),['script'])
  assert.ok(result.script.includes('Object.defineProperties(globalThis,{MAOECore:{value:'))
  assert.doesNotMatch(result.script,/\brequire\s*\(|\bimport\s*\(|\bsourceMappingURL\b/)
  parse(result.script,{ecmaVersion:'latest',sourceType:'script'})
  return result.script
}
const core=(text,files={},aliases={})=>({files:{'core.ts':text,...files},entry:'core.ts',aliases})
const fromJson='import data from "./data/map.json";'
const jsonInput=(text=fromJson+'export const x=data.x',raw='{"x":1}')=>({
  ...core(text),json:{'data/map.json':raw},
})

test('a typed entry and a JS dependency share one inert default JSON object',()=>{
  const label='</script><script>globalThis.intrusion=true</script>\u2028"\`'
  const input=jsonInput(fromJson+'import {same} from "./lib/leaf.js";'+
    'export function score(n:number){return data.points[0]*n};'+
    'export const label=data.label;export const shared=same(data)',
    JSON.stringify({points:[3],label,notes:'one\ttwo\r\nthree'}))
  input.files['lib/leaf.js']='import other from "../data/map.json";export const same=x=>x===other'
  const script=call(input)
  assert.equal(script.match(/JSON\.parse\(/g)?.length,1)
  assert.doesNotMatch(script,/<\/script|[\u2028\u2029]|map\.json/)
  const sandbox={}
  runInNewContext(script,sandbox,{timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  assert.equal(sandbox.MAOECore.score(4),12)
  assert.equal(sandbox.MAOECore.label,label)
  assert.equal(sandbox.MAOECore.shared,true)
  assert.equal(sandbox.intrusion,undefined)
  assert.match(call(jsonInput(fromJson+'throw Error("NEVER_RUN");export const x=data.x')),/NEVER_RUN/)
})

test('JSON is opt-in, relative, fully spelled and cannot occupy a script slot',()=>{
  const input=jsonInput()
  const ref=(name)=>jsonInput('import data from "'+name+'";export const x=data.x')
  call({...input,json:undefined},'MISSING')
  call({...input,json:{}},'JSON_DATA')
  call({...input,json:[]},'JSON_DATA')
  call({...input,json:{'core.ts':'{}'}},'PATH')
  call({...input,entry:'data/map.json'},'INPUT')
  call({...input,scene:'data/map.json'},'SCENE')
  call({...input,json:{...input.json,'DATA/MAP.json':'{}'}},'PATH')
  call({...input,json:{...input.json,'unused.json':'{}'}},'UNUSED')
  call({...input,json:{...input.json,'../data/extra.json':'{}'}},'PATH')
  call({...ref('payload'),aliases:{payload:'data/map.json'}},'ALIAS')
  call(ref('data/map.json'),'JSON_IMPORT')
  call(ref('../data/map.json'),'PATH')
  call(ref('./data//map.json'),'PATH')
  call(ref('./data/../data/map.json'),'PATH')
  call(ref('./data/map'),'MISSING')
  call(ref('./other.json'),'MISSING')
  call({...input,json:Object.fromEntries(Array.from({length:128},(_,i)=>[i+'.json','{}']))},'LIMIT')
})

test('JSON imports are default-only before type erasure and may not be re-exported or idle',()=>{
  for(const stmt of [
    'import "./data/map.json"', 'import * as data from "./data/map.json"',
    'import {default as data} from "./data/map.json"', 'import {x} from "./data/map.json"',
    'import data,{type Foo} from "./data/map.json"', 'import data,{} from "./data/map.json"',
    'import type data from "./data/map.json"', 'export * from "./data/map.json"',
    'export {default as value} from "./data/map.json"',fromJson+'export {data as value}',
    fromJson+'export default data',fromJson+'export const copy=data',
    fromJson+'const temp=data;export const copy=temp',
    fromJson+'const temp=data,other=temp;export {other}',
    fromJson+'const temp=data;export default temp',
  ])call(jsonInput(stmt+';export const ok=true'),'JSON_IMPORT')
  call(jsonInput(fromJson+'export const ok=true'),'UNUSED')
  call(jsonInput(fromJson+'export const ok=data=>data.x'),'UNUSED')
  call(jsonInput('export const lazy=()=>import("./data/map.json")'),'DYNAMIC')
})

test('projected data needs an exact approved owner, name and single const declaration',()=>{
  const input=(stmt,rule={owner:'core.ts',name:'TABLE'})=>({
    ...jsonInput(fromJson+stmt),constants:{'data/map.json':rule}
  })
  const body='export const TABLE=data'
  const sandbox={}
  runInNewContext(call(input(body)),sandbox,{timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  assert.equal(sandbox.MAOECore.TABLE.x,1)
  for(const stmt of ['export let TABLE=data','const copy=data;export const TABLE=copy',
    'export const TABLE=data,extra=1','export const OTHER=data','export default data',
    'export {data as TABLE}'])call(input(stmt),'JSON_IMPORT')
  call(input('export const TABLE=data.x'),'JSON_BINDING')
  call(input(body,{owner:'other.ts',name:'TABLE'}),'JSON_BINDING')
  call(input(body,{owner:'core.ts',name:'default'}),'JSON_BINDING')
  const dep=input(body)
  dep.entry='consumer.ts'
  dep.files[dep.entry]='import {TABLE} from "./core";export const count=TABLE.x'
  call(dep)
  for(const list of ['*','{TABLE as extra}']){
    dep.files[dep.entry]='export '+list+' from "./core"'
    call(dep,'JSON_BINDING')
  }
})

test('JSON data refuses malformed, ambiguous, polluted and control-bearing objects',()=>{
  for(const raw of [
    null, {}, '', '1','[]','null','{"x":globalThis}', '{"x":1e999}',
    '{"x":{"__proto__":1}}','{"x":[{"prototype":0}]}','{"constructor":1}',
    '{"x":1,"\\u0078":2}','{"x":{"X":1,"x":2}}','{"a\\u0000":1}',
    '{"x":"\\u007f"}','{"x":"\\u0001"}','{"x":"\\ud800"}','{"x\\t":1}',
  ])call(jsonInput(undefined,raw),'JSON_DATA')
})

test('the static closure binds the alias, relative imports, ESM exports and a shared dependency once',()=>{
  const input=core(
    'import {step} from "./sim"; import * as G from "graphics";'+
    'export function run(t:number){return step(t)+G.increment};export {value} from "./sim"',
    {
      'sim/index.ts':'import plus from "./math.js";export let value=0;'+
        'export function step(t:number){return value=plus(t)}',
      'sim/math.ts':'import {increment} from "graphics";export default (v:number)=>v+increment',
      'vendor/vector.mjs':'export const increment = 7; //# sourceMappingURL=not-used.map',
    },{graphics:'vendor/vector.mjs'})
  const script=call(input)
  assert.match(script,/MAOECore:\{value:__maoeLinkTable\[3\]\}/)
  assert.equal(script.match(/exports\.increment = 7;/g)?.length,1)
  assert.equal(script.match(/__maoeLinkTable\[0\]/g)?.length,2)
  assert.doesNotMatch(script,/:\s*number|vendor\/vector|\.\/sim/)
  assert.match(script,/Object\.defineProperty\(exports, "value"/)
  const reordered={...input,files:Object.fromEntries(Object.entries(input.files).reverse())}
  assert.equal(call(reordered),script)
})

test('two entry points share one module and an explicit single named factory only',()=>{
  const scene='render.ts',factory={package:'@sample/renderer',export:'createViewer'}
  const source='import {createViewer as make} from "@sample/renderer";'+
    'import {count} from "./core";export function mount(c:object){return make(c,count)}'
  const input={...core('export const count=31',{[scene]:source}),scene,factory}
  const script=call(input)
  assert.equal(script.match(/exports\.count = 31;/g)?.length,1)
  assert.match(script,/MAOEScene:\{value:__maoeLinkTable\[1\]\}/)
  assert.match(script,/MAOECore:\{value:__maoeLinkTable\[0\]\}/)
  assert.equal(script.match(/"MAOECore" in globalThis\|\|"MAOEScene" in globalThis/g)?.length,2)
  assert.ok(script.indexOf('ENTRY_COLLISION')<script.indexOf('exports.count'))
  assert.doesNotMatch(script,/@sample|node_modules/)
  assert.ok(script.indexOf('const __maoeLinkApi')<script.indexOf('exports.count'))
  call({...input,scene:'other.ts'},'SCENE')
  call({...input,scene:input.entry},'SCENE')
  call({...input,factory:undefined},'ALIAS')
  call({...input,factory:{...factory,package:'node:fs'}},'FACTORY_BINDING')
  call({...input,aliases:{[factory.package]:scene}},'FACTORY_BINDING')
  call({...input,factory:{...factory,export:'wrong'}},'FACTORY_BINDING')
  for(const use of ['import make','import * as make','export {createViewer}']){
    const content=use+' from "@sample/renderer";export const x=1'
    call({...input,files:{...input.files,[scene]:content}},'FACTORY_BINDING')
  }
  call({...input,files:{...input.files,[scene]:'export const unused=1'}},'UNUSED')
  for(const stmt of ['export {make as render}','export default make']){
    const content='import {createViewer as make} from "@sample/renderer";'+stmt
    call({...input,files:{...input.files,[scene]:content}},'FACTORY_BINDING')
  }
})

test('side effects remain source, with no evaluation or host file selection',()=>{
  const script=call(core(
    'import "./init";export * from "./folder/pass.mjs";',
    {
      'init.ts':'throw new Error("SYNTHETIC_NOT_EXECUTED")',
      'folder/pass.mjs':'export {state} from "../state.mts"',
      'state.mts':'export const state: number = 42',
    }))
  assert.match(script,/SYNTHETIC_NOT_EXECUTED/)
  assert.match(script,/exports\.state = 42/)
  assert.ok(script.indexOf('SYNTHETIC_NOT_EXECUTED')<script.indexOf('exports.state = 42'))
})

test('missing helpers and undeclared reads are refused by enum only, including inside a dependency',()=>{
  const missing='export function generate(input){return normalizeVector(input)+weightSamples(input)}'
  call({entry:'core.mjs',files:{'core.mjs':missing}},'UNBOUND')
  call(core('export {generate} from "./leaf"',{'leaf.js':missing}),'UNBOUND')
  call(core('import "./leaf";export const f=()=>adjust(3)',{'leaf.js':'export const adjust=x=>x'}),'UNBOUND')
  for(const text of [
    'export default missing',
    'export function f(x=hidden){function hidden(){}return x}',
    'declare function adjust(x:number):number; export const f=()=>adjust(3)',
    'import type {adjust} from "./types"; export const f=()=>adjust(3)',
    'export function f(){if(true){const block=1}return block}',
    'export function f(x){try{x()}catch(caught){}return caught}',
    'export const f=()=>({missing})',
    'export const f=obj=>obj[missing]',
    'export const f=({nested:x=missing})=>x',
    'export const f=()=>typeof missing',
    'export const f=()=>new Missing()',
    'export class A extends Missing {}',
  ])call(core(text),'UNBOUND')
})

test('type-only references vanish and lexical bindings, property names and browser globals survive',()=>{
  const script=call(core(`
    import type {Unresolved} from "./only-types";
    type Shape = MissingShape & Unresolved;
    interface Data { entry: OtherUnknown }
    export function fold({entry: x=1}: Data, offset: Unresolved=2): MissingResult {
      const view=document.querySelector("canvas");
      const values=new Float32Array([x,offset]);
      const model={key:x, nested: {x}, get score(){return this.key}};
      const handler=({key}: Shape)=>Math.max(key, Number(values[0]));
      function later(){return handler(model)+arguments.length}
      outer: for(let i=0;i<2;i++) {
        try{if(i===1) break outer; view?.focus()}catch(err){console.warn(err)}
      }
      window.requestAnimationFrame(()=>console.log(later(), performance.now()));
      return Promise.resolve(new Map([['q',model.nested.x]]));
    }
    export class A { constructor(){console.info(new.target)} method(x){return this.other?.(x)} }
    export const b=(function named(x){return x?named(x-1):0})(2);
    const outerHelper=1;
    export function shadow(x=outerHelper){function outerHelper(){}return x}
    export default fold;
  `))
  assert.doesNotMatch(script,/Unresolved|MissingShape|OtherUnknown|MissingResult|only-types/)
})

test('missing or ambiguous targets, unused data, invalid exports and cycles fail closed',()=>{
  const leaf='export const ok=1'
  for(const [input,code] of [
    [core('export {ok} from "./absent"'),'MISSING'],
    [core('export {ok} from "./leaf"',{'leaf.ts':leaf,'leaf.js':leaf}),'AMBIGUOUS'],
    [core(leaf,{'more.ts':leaf}),'UNUSED'],
    [core(leaf,{}, {spare:'core.ts'}),'UNUSED'],
    [core('export {missing} from "./leaf"',{'leaf.ts':leaf}),'EXPORT'],
    [core('const internal=42'),'EXPORT'],
    [core('export * from "./a";export * from "./b"',{'a.js':leaf,'b.js':leaf}),'EXPORT'],
    [core('export * from "./a"',{'a.ts':'export * from "./core"'}),'CYCLE'],
    [core('export const oops: number = ;'),'SYNTAX'],
    [core(leaf,{'../a.ts':leaf}),'PATH'],
    [core('export * from "../private"'),'PATH'],
    [core('export * from "third-party"'),'ALIAS'],
  ])call(input,code)
})

test('no module fallback, runtime loader, code generation or Node dependencies',()=>{
  for(const [source,code] of [
    ['import fs from "node:fs";export default fs','NODE'],
    ['export * from "fs/promises"','NODE'],
    ['export * from "https://missing.invalid/module.js"','MODULE'],
    ['export * from "file:///private/test.js"','MODULE'],
    ['export default require("./a")','DYNAMIC'],
    ['export default globalThis["require"]("a")','DYNAMIC'],
    ['export default import("./other.js")','DYNAMIC'],
    ['export default import.meta.url','DYNAMIC'],
    ['export default process.env','NODE'],
    ['export default Function("return 1")','DYNAMIC'],
    ['export const __maoeLinkTable = []','RESERVED'],
    ['/// <reference path="./bad.ts"/>\nexport const n=1','UNSUPPORTED'],
  ])call(core(source),code)
})

test('invalid envelopes and resource limits expose only an enum',()=>{
  call('bad','INPUT')
  call({...core('export const a=1'),command:'not-an-option'},'INPUT')
  call(core('export const a=1',Object.fromEntries(
    Array.from({length:128},(_,i)=>[i+'.ts','export const b=2']))),'LIMIT')
  call(' '.repeat(8_000_001),'LIMIT')
})
