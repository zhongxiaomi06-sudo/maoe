// Synthetic ESM only. No worker, renderer or input module is launched.
import test from 'node:test'
import assert from 'node:assert/strict'
import {hostMembers,checkHostProfile} from './helmet-host-profile.mjs'

const workers={mesh:'a'.repeat(64),detail:'b'.repeat(64)}
const members=['Group','MeshBasicNodeMaterial','Vector3','Data3DTexture','BufferGeometry',
  'BufferAttribute','Mesh','Sphere','Box3','RedFormat','NearestFilter','RepeatWrapping']
const counts=[1,1,2,1,2,8,2,1,1]
const make=i=>'new GPU.'+members[i]+'();'
const mesh='./mesh-'+workers.mesh+'.js',detail='./detail-'+workers.detail+'.js'
const esm=[
  'import * as GPU from "three/webgpu";',
  'import {a,b,c,d,e,f} from "./one";',
  'import {g,h,i,j,k,l as last} from "../two.js";',
  'export const origin=1;',
  'export class Layer{}',
  'export function create(){',
  'new Worker("'+mesh+'");',
  'new Worker("'+detail+'");',
  'const t=performance.now(),n=navigator.hardwareConcurrency;',
  ...counts.map((n,i)=>make(i).repeat(n)),
  'const fmt=GPU.RedFormat, filter=GPU.NearestFilter, wrap=GPU.RepeatWrapping;',
  'return {fmt,filter,wrap,t,n};}',
].join('\n')
function deny(text,entry=true,pins=workers){
  assert.throws(()=>checkHostProfile(text,entry,pins),/^Error: HOST_[A-Z_]+$/)
}
function swap(before,...variants){
  assert.ok(esm.includes(before),before)
  for(const after of variants){
    const text=esm.replace(before,()=>after)
    assert.notEqual(text,esm)
    deny(text)
  }
}

test('frozen ordered profile and an inert single ESM',()=>{
  assert.deepEqual(hostMembers,members)
  assert.ok(Object.isFrozen(hostMembers))
  assert.equal(checkHostProfile(esm,true,workers),true)
  assert.equal(checkHostProfile(esm.replaceAll('GPU','Other'),true,workers),true)
  assert.equal(checkHostProfile(esm+'throw Error("not invoked");',true,workers),true)
  deny('not valid module text {')
  deny(esm,1)
})
test('the main module has exactly one namespace, twelve local imports and three exports',()=>{
  swap('import * as GPU','import GPU','import {Group as GPU}','import lib,* as GPU')
  swap('three/webgpu','three','three/other','three/\\x77ebgpu')
  swap('a,b,c','a,b','a,b,c,w','a,b,c,c as other')
  swap('./one','external','/one','./o\\x6ee')
  swap('export const origin=1;','const origin=1;','export let origin=1;',
    'export const origin=1,more=2;','export const {a:z}={};')
  swap('export class Layer{}','export default class Layer{}','class Layer{}; export {Layer}')
  swap('export function','function','export default function')
  for(const suffix of [
    'import * as Other from "three/webgpu";','import "./side";','export {a};',
    'export * from "./one";','export function other(){}','export class Other{}',
    'import("./extra");','import.meta.url;',
  ])deny(esm+suffix)
})
test('every library occurrence is bound, direct and counted',()=>{
  for(const [i,key] of members.entries()){
    const expr=i<9?make(i):'GPU.'+key
    swap(expr,i<9?'':'1')
    deny(esm+expr)
  }
  swap(make(0),'GPU.Group();','new GPU["Group"]();','const g=GPU.Group;new g();',
    'new (GPU?.Group)();','function test(GPU){new GPU.Group()}')
  swap('GPU.RedFormat','new GPU.RedFormat()','GPU?.RedFormat','GPU.RedFormat()',
    '(GPU.RedFormat=0)','(GPU.RedFormat)++','(delete GPU.RedFormat)',
    '([GPU.RedFormat]=[])','({x:GPU.RedFormat}={})','GPU.RedFormat.x')
  for(const text of [
    'use(GPU);','const leaked={GPU};','const {Group}=GPU;','GPU.extra;',
    'function f(GPU){return GPU}','const tmp=()=>GPU;','Object.assign(GPU,{});',
  ])deny(esm+text)
})
test('literal dispatches cannot be shadowed, aliased, swapped, duplicated or redirected',()=>{
  const site='new Worker("'+mesh+'");'
  swap(site,'',site+site,'Worker("'+mesh+'");','new Worker("'+detail+'");',
    'new Worker("./mesh-'+workers.detail+'.js");','new Worker("'+mesh+'",{});',
    'const x="'+mesh+'";new Worker(x);','new Worker("\\x2e'+mesh.slice(1)+'");',
    'new Worker("'+mesh+'"+"");','new Worker(\x60'+mesh+'\x60);',
    'const W=Worker;new W("'+mesh+'");','function nested(Worker){'+site+'}',
    'new globalThis.Worker("'+mesh+'");')
  for(const extra of ['let Worker;','new SharedWorker("x");','const x=Worker;',
    'new window["Worker"]("x");','function f(){const Worker=other;}'])deny(esm+extra)
  for(const pins of [{...workers,unused:0},{...workers,detail:workers.mesh},
    {...workers,mesh:'A'.repeat(64)},null,{},[]])deny(esm,true,pins)
})
test('restricted environment accesses and shared dependencies',()=>{
  swap('performance.now()','performance.now(1)','performance["now"]()',
    'performance.now?.()','performance.now','performance?.now()','performance.timeOrigin')
  swap('navigator.hardwareConcurrency','navigator','navigator.platform',
    'navigator["hardwareConcurrency"]','navigator?.hardwareConcurrency',
    'navigator.hardwareConcurrency++','(navigator.hardwareConcurrency=2)')
  for(const extra of ['function f(navigator){}','const performance={now(){}};'])deny(esm+extra)
  const shared='import {v} from "./dep"; export const item=v;'
  assert.equal(checkHostProfile(shared,false,workers),true)
  assert.equal(checkHostProfile('export function local(){}',false,workers),true)
  for(const text of [esm,'import * as T from "three/webgpu";',
    'export * from "three/webgpu";','import "external";','new Worker("'+mesh+'")',
    'import("./lazy");','performance.now(0);','navigator.userAgent;'])deny(text,false)
})
