import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {nextScope} from './native-replan.mjs'
import {possibleEvidenceName} from './project-proof.mjs'

const profile={id:'card_123_ext',include:['src','opencard','feed']}
const hash=b=>createHash('sha256').update(b).digest('hex')
const steps=['VERIFY_BOTH_SURFACES','VERIFY_PLATFORM_REVISION','VERIFY_SIGNED_DEVICE']
async function fixture({before='export const unchanged=true',after=before,ext='ts',extra={},opts={}}={}){
  const path='opencard/src/hidden.'+ext
  const files=new Map([[path,Buffer.from(after)]])
  const original=new Map([[path,Buffer.from(before)]])
  const imports=[]
  for(const [name,bytes] of Object.entries(extra)){
    files.set(name,Buffer.from(bytes))
    imports.push({path:name,sha256:hash(bytes)})
  }
  const proof={files:[{path,hash:hash(original.get(path))}]}
  const blocks=[{fragment:'body',targets:[path]},{fragment:'body',targets:[path]}]
  const result=await nextScope({profile,candidate:{files},receipt:{},inspection:{ok:true},
    source:{original,blocks,proof,imports},...opts})
  assert.equal(result.advisory,true)
  assert.equal(result.canDispatch,false)
  assert.equal(result.requiresNewApproval,true)
  assert.doesNotMatch(JSON.stringify(result),/SECRET|hidden|src|[a-fA-F0-9]{32}|https?:/)
  return result
}

test('one framework host, two bodies, runtime, re-exports and erased imports are counted independently',async()=>{
  const source=[
    "import type {T} from './SECRET'",
    "import {type A, type B} from 'SECRET'",
    "import './SECRET.css'",
    "import {tree, type X} from '@/SECRET'",
    "export {v} from '../SECRET'",
    "import React from 'SECRET'",
    "export type {Y} from './SECRET'",
    "import K = require('SECRET')",
    "// import from 'SECRET'",
    "export const F=()=> <div>SECRET</div>"
  ].join('\n')
  const result=await fixture({ext:'tsx',before:source,after:source.replace('>SECRET<','>b<'),
    extra:{'src/config/SECRET.json':'{}','src/vendor/SECRET.js':'export const n=1'}})
  assert.deepEqual(result.host,{targets:1,tsx:1,local:3,other:2,types:3,indirect:false,changed:false,unparsed:0})
  assert.deepEqual(result.inputs,{count:2,outsideEvidenceNames:2,scripts:1,data:1,other:0})
  assert.deepEqual(result.stages,['REPLAN_INPUT_SCOPE','TEST_FRAMEWORK_HOST',...steps])
})

test('a changed import, dynamic loader or malformed module must not suggest a standalone replay',async()=>{
  const r=await fixture({before:"export * from 'SECRET1'",after:"export * from 'SECRET2'"})
  assert.deepEqual(r.stages,['REVIEW_HOST_IMPORTS','TEST_MODULE_WITH_DEPENDENCIES',...steps])
  assert.equal(r.host.changed,true)
  for(const text of ["export const f=k=>import(k)","const n=require('SECRET')",
    "module.require('SECRET')","module['require']('SECRET')"]){
    const v=await fixture({before:text})
    assert.equal(v.host.indirect,true)
    assert.deepEqual(v.stages,r.stages)
  }
  for(const before of ['export {',Buffer.from([255]),' '.repeat(160*1024+1)]){
    const v=await fixture({before})
    assert.equal(v.host.unparsed,1)
    assert.deepEqual(v.stages,r.stages)
  }
  assert.deepEqual((await fixture()).stages,['TEST_WHOLE_MODULE',...steps])
  const typed=await fixture({before:'/// <reference path="./SECRET.d.ts" />\ntype X=import("./SECRET").X'})
  assert.equal(typed.host.types,2)
  assert.deepEqual(typed.stages,['TEST_MODULE_WITH_DEPENDENCIES',...steps])
})

test('a path matching an evidence name still requires a new approval and byte validation',async()=>{
  assert.equal(possibleEvidenceName(profile,'config/index.ts'),true)
  assert.equal(possibleEvidenceName(profile,'src/config/SECRET.json'),false)
  assert.equal(possibleEvidenceName(profile,'../package.json'),false)
  assert.equal(possibleEvidenceName(profile,'pnpm-lock.yaml'),true)
  const r=await fixture({extra:{'src/styles/tokens.css':'SECRET'}})
  assert.equal(r.inputs.outsideEvidenceNames,0)
  assert.equal(r.stages[0],'VERIFY_EVIDENCE_INPUTS')
})

test('engineering-only plan puts incomplete index first and excludes platform and device',async()=>{
  const r=await fixture({opts:{engineeringOnly:true,receipt:{partial:true}}})
  assert.deepEqual(r.stages,['VERIFY_INDEX_COVERAGE','TEST_WHOLE_MODULE','VERIFY_BOTH_SURFACES'])
  const full=await fixture({opts:{engineeringOnly:true,receipt:{partial:false}}})
  assert.deepEqual(full.stages,['TEST_WHOLE_MODULE','VERIFY_BOTH_SURFACES'])
})

test('unresolved assets stay unresolved absent a matching offline proof and positive catalog evidence',async()=>{
  const extra={'src/config/SECRET.json':'{}'},inspection={ok:false,code:'ASSET_UNRESOLVED'}
  let calls=0
  const service={auditAssets:async()=>{calls++;return {catalogs:1,references:0,uniqueAssets:0}}}
  for(const receipt of [{},{structure:{ok:true}},{offlineProof:true,structure:{ok:false}},
    {offlineProof:true,structure:{ok:true}}]){
    const r=await fixture({extra,opts:{service,receipt,inspection}})
    assert.equal(r.assets,undefined)
    assert.equal(r.stages[1],'REVIEW_NATIVE_STRUCTURE')
  }
  assert.equal(calls,1)
})

test('drift or a second claim to an indexed file stops planning before inspecting any assets',async()=>{
  const path='src/config/SECRET.json',files=new Map([[path,Buffer.from('{}')]])
  const query={profile,candidate:{files},receipt:{offlineProof:true,structure:{ok:true}},
    service:{auditAssets:()=>assert.fail()},inspection:{ok:false,code:'ASSET_UNRESOLVED'}}
  for(const indexed of [true,false]){
    const row={path,sha256:hash(files.get(path))}
    const source={proof:{files:indexed?[{path}]:[]},blocks:[],imports:[{...row,sha256:indexed?row.sha256:hash('bad')}]}
    await assert.rejects(nextScope({...query,source}),{code:'CHANGED'})
  }
})
