// In-memory synthetic inputs only. Resulting modules never run.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {partition} from './helmet-dual-graph.mjs'

const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
const entry='src/main.ts',mesh='src/left.ts',detail='src/right.ts'
const spawn=name=>'new Worker(new URL("./'+name+'.ts", import.meta.url))'
const lib='import * as G from "three/webgpu";'
const host=lib+'import {v} from "./common";import type {P} from "./nested/other";'+
  'const pool:Worker[]=[]; export function open(){'+
  'const data=new G.Vector3(v);pool.push('+spawn('left')+');return '+spawn('right')+'}'
const worker='self.onmessage=e=>self.postMessage(e.data)'
function sample(){
  return {
    [entry]:host,[mesh]:'import "./common.ts";'+worker,
    [detail]:'import "./nested/one";'+worker,
    'src/common.ts':'import {n} from "./small.js";export const v=n;',
    'src/small.ts':'// UTF-8 原值保留\r\nexport const n=3;',
    'src/nested/one.ts':lib+'import "./two";import "../common";export const c=new G.Color();',
    'src/nested/two.ts':lib+'import type {Color} from "three/webgpu";'+
      'import {type P} from "./other";export const f=(p:G.Vector3):Color=>new G.Color(p.x);',
    'src/nested/other.ts':'export type P=number;throw Error("NEVER_EVALUATE");',
  }
}
function prove(files=sample()){
  return {entry,mesh,detail,files,sha256:Object.fromEntries(
    Object.entries(files).map(([name,text])=>[name,hash(text)]))}
}
function deny(value){
  assert.throws(()=>partition(value),e=>/^DUAL_[A-Z_]+$/.test(e.message))
}
const change=(name,source)=>deny(prove({...sample(),[name]:source}))

test('share exactly two units, retaining the uniform paths, hashes and original bytes',()=>{
  const request=prove(),before=JSON.stringify(request)
  const groups=partition(request)
  assert.deepEqual(Object.keys(groups).sort(),['detail','host','mesh'])
  const shared=['src/common.ts','src/small.ts']
  for(const [role,start,extra] of [['host',entry,[]],['mesh',mesh,[]],
    ['detail',detail,['src/nested/one.ts','src/nested/two.ts','src/nested/other.ts']]]){
    const names=[start,...shared,...extra]
    const select=map=>Object.fromEntries(names.map(name=>[name,map[name]]))
    assert.deepEqual(groups[role],{entry:start,files:select(request.files),sha256:select(request.sha256)})
  }
  assert.equal(JSON.stringify(request),before)
  const reversed=Object.fromEntries(Object.entries(request.files).reverse())
  assert.deepEqual(partition(prove(reversed)),groups)
  groups.host.files[shared[0]]='changed'
  assert.equal(groups.mesh.files[shared[0]],request.files[shared[0]])
})

test('reject drift even in erased code, extra inputs and incomplete pins',()=>{
  for(const patch of [{aliases:{}},{entry:mesh},{detail:entry},{mesh:detail},{mesh:entry},
      {mesh:detail,detail:mesh},{files:{}},{sha256:{}},{entry:'other/main.ts'}])
    deny({...prove(),...patch})
  const value=prove()
  value.files[entry]+='// never executed'
  deny(value)
  deny({...prove(),sha256:{...prove().sha256,extra:hash('x')}})
  deny(prove({...sample(),'extra.ts':'export {}'}))
  const accessor=prove()
  Object.defineProperty(accessor.files,entry,{get(){throw Error('NOT_DATA')}})
  deny(accessor)
})

test('only two bare, unshadowed constructors with single literal sibling URLs',()=>{
  const original=spawn('left')
  for(const expression of [
    spawn('right'),spawn('absent'),spawn('main'),spawn('../src/left'),spawn('nested/../left'),
    'new Worker(new URL("./left.ts",import.meta.url),{type:"module"})',
    'new Worker(new URL(path,import.meta.url))','new Worker(new URL("./left.ts",base))',
    'new Worker(new URL("./left.ts",import.meta?.url))',
    'new Worker(new URL("./left\\u002ets",import.meta.url))',
    'new Worker(new URL("./left.ts?x",import.meta.url))',
    'new Worker(new URL(\u0060./left.ts\u0060,import.meta.url))',
    'new Worker<string>(new URL("./left.ts",import.meta.url))',
    'new (Worker)(new URL("./left.ts",import.meta.url))',
    'new SharedWorker("./left.ts")','new window.Worker("./left.ts")',
    '((Worker)=>'+original+')(x)','((URL)=>'+original+')(x)',
  ])change(entry,host.replace(original,expression))
  for(const extra of [
    'declare const Worker:any;', 'const W=Worker;', 'const U=URL;',
    'const W=globalThis["Worker"];','type W=Worker;const a=import.meta.url;',
    'const f=()=>new URL("./left.ts", import.meta.url);',spawn('left'),
  ])change(entry,extra+host)
})

test('reject nested workers, escapes, dynamic loading, unknown type imports and declared aliases',()=>{
  for(const bad of [
    spawn('left'), 'import "../outside";', 'import "@/base";', 'import "node:fs";',
    'import type {T} from "other";', 'import type {T} from "./missing";',
    'const a=import("./common");', 'require("./common");','importScripts("secret");',
    'import Foo = require("./common");','/// <reference path="other.ts" />\n',
  ])change(mesh,bad+';'+sample()[mesh])
  change('src/small.ts','import "./common";export const n=3')
  change('src/common.ts','import "./left";export const v=3')
  change('src/nested/one.ts',sample()['src/nested/one.ts']+'import "../main";')
  change('src/nested/two.ts',sample()['src/nested/two.ts'].replace('{type P}','type {P}'))
  change(entry,host.replace('import type','import'))
})

test('three correctly sized closures cannot swap shared units for pairwise overlap',()=>{
  const files=sample()
  files['src/common.ts']='export const v=1'
  files[entry]+=';import "./small"'
  files[mesh]+=';import "./nested/other"'
  files['src/nested/one.ts']+=';import "../small"'
  assert.throws(()=>partition(prove(files)),/DUAL_SHARED/)
})

test('reject an ambiguous local target and type edges hidden in an ambient module',()=>{
  const files=sample()
  files['src/common/index.ts']=files['src/small.ts']
  delete files['src/small.ts']
  files['src/common.ts']=files['src/common.ts'].replace('./small.js','./common/index')
  assert.throws(()=>partition(prove(files)),/DUAL_IMPORT/)
  change(entry,host+';declare module "example" {export type {A} from "unknown"}')
})

test('vendor binding is a direct runtime namespace and never a shared dependency',()=>{
  for(const replacement of [
    '', 'import G from "three/webgpu";','import * as G from "three";',
    'import {Vector3 as G} from "three/webgpu";','export * from "three/webgpu";',
    'import type * as G from "three/webgpu";',lib+'import * as H from "three/webgpu";new H.Color();',
    lib+'const other=G;',lib+'function hidden(G){return new G.Vector3()}',
    lib+'G["Color"]',lib+'G?.Color',lib+'G.Color=null',lib+'delete G.Color',
    lib+'G.Color.offset=1',lib+'export {G}',lib+'export {G as API}',lib+'const copy={G}',
  ])change(entry,host.replace(lib,replacement+';'))
  change(mesh,lib+'new G.Color();'+sample()[mesh])
  change('src/small.ts',lib+'export const n=new G.Color();')
  change('src/nested/one.ts',sample()['src/nested/one.ts'].replace(lib,''))
})
