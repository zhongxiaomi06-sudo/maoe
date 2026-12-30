import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdtemp,readdir,realpath,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {face} from './offline-face.mjs'
import {nextScope} from '../../web/native-replan.mjs'
import {nativeReadiness} from '../../web/native-readiness.mjs'

const path='opencard/src/pages/SECRET.tsx'
const fixture=(body,extra={})=>{
  const sdk='@open-dy/vibecoding-sdk-opencard',compiler='@open-dy/opencard-taro'
  const roots={[sdk]:'0.1.29',react:'18.3.1'}
  const snapshots={
    [sdk+'@0.1.29']:{dependencies:{[compiler]:'0.1.25'}},
    [compiler+'@0.1.25']:{dependencies:{nested:'1.0.0'}},
    'nested@1.0.0':{},'react@18.3.1':{}
  }
  const dependencies=Object.fromEntries(Object.entries(roots).map(([n,v])=>[n,{specifier:v,version:v}]))
  const packages=Object.fromEntries(Object.keys(snapshots).map(n=>[n,{
    resolution:{integrity:'sha512-'+createHash('sha512').update(n).digest('base64')}
  }]))
  return new Map(Object.entries({
    'opencard/package.json':JSON.stringify({dependencies:roots}),
    'opencard/pnpm-lock.yaml':JSON.stringify({lockfileVersion:'9.0',importers:{'.':{dependencies}},packages,snapshots}),
    [path]:body,...extra
  }).map(([k,v])=>[k,Buffer.from(v)]))
}
async function audit(files){
  const r=await nextScope({candidate:{files},receipt:{},inspection:{ok:false},service:{face},
    source:{original:files,blocks:[{fragment:'body',targets:[path]}],proof:{files:[]}}})
  assert.equal(r.canDispatch,false)
  assert.equal(r.requiresNewApproval,true)
  assert.deepEqual(r.stages.slice(-4),['TEST_FRAMEWORK_HOST','VERIFY_BOTH_SURFACES',
    'VERIFY_PLATFORM_REVISION','VERIFY_SIGNED_DEVICE'])
  assert.doesNotMatch(JSON.stringify(r),/SECRET|pages|react|opencard|@taro|1\.0\.0|\.ts|sha512|nested/)
  const d=r.dependencies
  assert.equal(d.resolved,false)
  assert.equal(r.stages.at(-5),d.next)
  return d
}
const python={skip:!existsSync('/opt/homebrew/bin/python3')}
test('isolated SDK candidates are hints only, with cycle, type and shared image boundaries',python,async()=>{
  const files=fixture([
    "import React from 'react'",
    "import '@open-dy/vibecoding-sdk-opencard/ui'",
    "import type { A } from '../../shared/meta'",
    "import '@/child'",
    "import img from '../../../src/assets/SECRET.png'",
    "export const View=()=> <div/>"
  ].join('\n'),{
    'opencard/src/child.ts':"import './pages/SECRET';import '@tarojs/components';import '@tarojs/taro'",
    'opencard/shared/meta.ts':"import type {B} from '@tarojs/taro';export type A=B",
    'src/assets/SECRET.png':'image',
    'opencard/src/orphan.ts':"import 'SECRET'"
  })
  const out=await audit(files)
  assert.equal(out.next,'CHECK_COMPILER_RESOLUTION')
  assert.equal(out.scripts,3)
  assert.equal(out.open,0)
  assert.deepEqual(out.packages,{compiler:'SDK_EDGE',total:4,direct:2,npmAlias:0,
    compilerCandidate:2,transitiveOnly:0,unknown:0,typeOnly:0,subpaths:1})
})
test('type-only propagation, package subpaths and transitive references do not prove resolution',python,async()=>{
  const files=fixture("import type {A} from './meta';import 'nested/SECRET';import 'react'",{
    'opencard/src/pages/meta.ts':"import '@tarojs/components';export type A=number"
  })
  const r=await audit(files)
  assert.equal(r.packages.transitiveOnly,1)
  assert.equal(r.packages.compilerCandidate,0)
  assert.equal(r.packages.typeOnly,1)
  assert.equal(r.packages.unknown,1)
  assert.equal(r.next,'CHECK_HOST_PACKAGES')
})
test('ambiguous, out of scope, computed or incomplete edges never resolve through host files',async()=>{
  for(const [body,extra] of [
    ["import './m'",{'opencard/src/pages/m.ts':'export {}','opencard/src/pages/m.jsx':'export {}'}],
    ["import './m'",{'opencard/src/pages/m.ts':'export {}','opencard/src/pages/m/package.json':'{}'}],
    ["import './m'",{'opencard/src/pages/m.ts':'export {}','opencard/src/pages/M.ts':'export {}'}],
    ["import './m'",{'opencard/src/pages/M.ts':'export {}'}],
    ["import '../../../src/SECRET.ts'",{'src/SECRET.ts':'export {}'}],
    ["import '../../../opencard/src/app.ts'",{'opencard/src/app.ts':'export {}'}],
    ["import '@/../../index'"],["import 'node:fs'"],["import 'a/../b'"],
    ["import './bad'",{'opencard/src/pages/bad.ts':'export {'}],
    ["import(m)"],['const mod=require(m)'],["import './missing'"]
  ]){
    const out=await audit(fixture(body,extra))
    assert.ok(out.open>0,body)
    assert.equal(out.next,'REVIEW_IMPORT_SCOPE')
  }
})
test('absent or damaged metadata gives no alias inference, even if names look familiar',async()=>{
  for(const data of [undefined,'[]','bad: !!invalid SECRET']){
    const f=fixture("import '@tarojs/taro'")
    if(data)f.set('opencard/pnpm-lock.yaml',Buffer.from(data))
    else f.delete('opencard/pnpm-lock.yaml')
    const r=await audit(f)
    assert.equal(r.next,'CHECK_HOST_PACKAGES')
    assert.equal(r.packages,undefined)
  }
})
test('unrelated landing targets and missing adapters do not trigger the package reader',async()=>{
  const files=fixture("import 'react'")
  assert.equal(await face.auditImports({files,targets:['src/other.tsx']}),undefined)
})

test('wrapped require and unresolved ambient references cannot produce a closed graph',async()=>{
  for(const src of ["(require)('x')","(require as any)('x')","(module.require!)('x')",
    "const load=require;load('x')","require.resolve('x')",
    '/// <reference lib="dom" />','/// <reference types="node" />']){
    const r=await audit(fixture(src))
    assert.equal(r.next,'REVIEW_IMPORT_SCOPE',src)
    assert.equal(r.packages,undefined,src)
    assert.ok(r.open>0)
  }
})

test('reference path resolves a same-directory declaration without inventing a package',python,async()=>{
  const f=fixture('/// <reference path="types.d.ts" />\nexport const n=1',{
    'opencard/src/pages/types.d.ts':"export type {A} from 'react'"
  })
  const r=await audit(f)
  assert.equal(r.scripts,2)
  assert.equal(r.open,0)
  assert.equal(r.packages.total,1)
  assert.equal(r.packages.direct,1)
  assert.equal(r.packages.typeOnly,1)
  f.delete('opencard/src/pages/types.d.ts')
  const missing=await audit(f)
  assert.equal(missing.open,1)
  assert.equal(missing.packages,undefined)
})

test('owner audit keeps partial coverage and device blockers even with an SDK edge',python,async t=>{
  const owner=await mkdtemp(join(await realpath(tmpdir()),'maoe-lock-origin-'))
  t.after(()=>rm(owner,{force:true,recursive:true}))
  const files=fixture("import '@tarojs/components';import 'react'")
  const profile={id:'card_123_ext',root:join(owner,'example')}
  const version='1'.repeat(64)
  const receipt={candidate:version,count:files.size,adapter:'douyin',partialReplay:true,partial:true,seal:'2'.repeat(64)}
  const source={original:files,proof:{files:[]},blocks:[{fragment:'body',targets:[path]}]}
  const options={owner,profile,source,approval:'3'.repeat(64),candidate:{files,version},receipt}
  const expected=await nativeReadiness({...options,source:undefined})
  const {replan,...state}=await nativeReadiness(options)
  assert.deepEqual(state,expected)
  assert.equal(state.status,'blocked')
  assert.ok(state.blockers.includes('PARTIAL_REPLAY'))
  assert.ok(state.blockers.includes('VERIFIER_REQUIRED'))
  assert.equal(state.authorized,false)
  assert.equal(state.accepted,false)
  assert.equal(state.platform,false)
  assert.equal(state.modelCalls,0)
  assert.equal(replan.dependencies.packages.compilerCandidate,1)
  assert.equal(replan.canDispatch,false)
  assert.deepEqual(await readdir(owner),[])
})
