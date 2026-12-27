// Synthetic bytes only. Nothing named by a table is opened or evaluated.
import test from 'node:test'
import assert from 'node:assert/strict'
import {localImportIssue,validateLocalImport} from './local-imports.mjs'

const index='src/config/layout/index.ts'
const table='src/config/layout/rows.json'
const offline={offlineBuild:true}
const bytes=x=>Buffer.from(typeof x==='string'?x:JSON.stringify(x))
const issue=(data,context=offline)=>localImportIssue(table,bytes(data),[],context)

test('only explicitly offline tables allow an exact short user role or phase',async()=>{
  for(let i=0;i<8;i++){
    const path='src/config/layout/rows'+i+'.json'
    const data=bytes({items:[{title:'示意',steps:[{phase:'demo_user_ready',...(i?{}:{userMode:'manual'})}]}]})
    const original=Buffer.from(data)
    assert.equal(await localImportIssue(path,data,[]),'DATA_SENSITIVE')
    assert.equal(await validateLocalImport(path,data,[],offline),true)
    assert.deepEqual(data,original)
  }
  assert.equal(await issue({userMode:'manual',userRole:'player',state:'demo_user_ready'}),null)
  for(const context of [{},null,{offlineBuild:'true'},{offlineBuild:1},{offlineBuild:false}]){
    assert.equal(await issue({phase:'demo_user_ready'},context),'DATA_SENSITIVE')
    assert.equal(await issue({userMode:'manual'},context),'DATA_SENSITIVE')
  }
  for(const text of ['export default {phase:"demo_user_ready"}','export default {userMode:"manual"}'])
    assert.equal(await localImportIssue(index,bytes(text),[],offline),'DATA_SENSITIVE')
})

test('the exception cannot authorize account data, other literals, free text or hidden spellings',async()=>{
  for(const key of ['user','users','userId','userid_user','userData','userInfo','userName','userAvatar',
    'userAccount','userToken','userRoleName','user_mode','UserMode','userSecret','demo_user_ready'])
    assert.equal(await issue({[key]:'manual'}),'DATA_SENSITIVE')
  for(const value of ['user','users','demo_user','user_ready','demo_USER_ready','demo_user_user',
    'demo_user_id','demo_user_phone','demo_user_password','demo_user_email','demo_user_name',
    'demo_user_alice','alice_user_ready','demo_user_age','demo_user_profile','demo_user_input','demo_user_143','demo_user_姓名',
    'demo_user_ready ','demo_user_ready\n','demo_user_ready.now','demo_user_ready/contact',
    'demo_user_ready@sample.invalid','demo_user_ready extra','demo_ｕser_ready','demo_user_abcdefghijklmn'])
    assert.equal(await issue({phase:value}),'DATA_SENSITIVE')
  for(const data of [
    {userMode:'ordinary free text'},{userMode:'Alice'},{userMode:'alice'},{userMode:'姓名'},
    {userMode:'manual '},{userMode:['manual']},{userMode:{}},{userMode:true},{userMode:1},
    {name:'demo_user_ready'},{title:'demo_user_ready'},{phase:['demo_user_ready']},['demo_user_ready'],
    {phase:'demo_user_ready',nested:{unsafe:'user'}},{userMode:'manual',sub:{userId:'demo'}},
    {phase:'demo_user_ready',a:'sample@example.invalid'},{phase:'demo_user_ready',a:'13800000000'},
    '{"\\u0075serMode":"manual"}','{"userMode":"man\\u0075al"}',
    '{"phase":"demo_\\u0075ser_ready"}','{"\\u0070hase":"demo_user_ready"}',
  ])assert.equal(await issue(data),'DATA_SENSITIVE')
  assert.equal(await issue({phase:'demo_user_ready',headers:{}}),'DATA_RESERVED')
  assert.equal(await issue({phase:'demo_user_ready',url:'https://example.invalid/file.png?k=v'}),'DATA_URL_QUERY')
  assert.equal(await issue({phase:'demo_user_ready',text:'<script>'}),'DATA_EXECUTABLE')
  assert.equal(await issue('{"userMode":"manual","userMode":"auto"}'),'DATA_DUPLICATE')
})

const source=specifier=>'import type { Row } from "'+specifier+'"\n'+
  'import rows from "./rows.json"\nexport const list = rows as Row[]'
const edge=base=>[{from:base+index,path:base+table,sha256:'a'.repeat(64)}]
test('one erased type may address an existing same-surface shared TS module only on host proof',async()=>{
  for(const base of ['','opencard/']){
    const wanted=base+'shared/rows.ts',seen=[]
    const context={...offline,provenType:path=>{seen.push(path);return path===wanted}}
    for(const path of ['../../../shared/rows','../../../shared/rows.ts']){
      const file=bytes(source(path)),entries=edge(base)
      assert.equal(await localImportIssue(base+index,file,entries),'TYPE_SCOPE')
      assert.equal(await localImportIssue(base+index,file,entries,offline),'TYPE_SCOPE')
      assert.equal(await localImportIssue(base+index,file,entries,context),null)
      assert.equal(await localImportIssue(base+index,file,[],context),'IMPORT_SET')
    }
    assert.deepEqual(seen,Array(4).fill(wanted))
  }
})
test('offline does not permit surface changes, aliases, protected names or value imports',async()=>{
  const check=(text,context)=>localImportIssue(index,bytes(text),edge(''),context)
  const valid=source('../../../shared/rows')
  for(const context of [{provenType:()=>true},{offlineBuild:1,provenType:()=>true},
    {...offline,provenType:()=>false},{...offline,provenType:()=>1},{...offline,provenType:async()=>true}])
    assert.equal(await check(valid,context),'TYPE_SCOPE')
  let calls=0
  const context={...offline,provenType:()=>{calls++;return true}}
  for(const text of ['../../../../shared/rows','../../../src/types','../../../shared/src/types',
    '../../../opencard/types','../../../server/types','../../../feed/types','../../../shared/../types',
    '../../../shared//types','../../../shared/env','../../../config/rows','../../../.hidden/types',
    '../../../shared/dev-run','../../../shared/verifyAssets','../../../shared/opencardMeta',
    '../../../shared/private','../../../node_modules/x','../../../shared/deviceId','../../../shared/types.d.ts',
    '../../../shared/rows.mts','../../../shared/rows.tsx','../../../shared/rows.js','../../../shared/rows?raw',
    '../../../../src/shared/types','../../../shared/rows#x','../../../shared/ro%77s','../../../shared/ro\\u0077s'])
    assert.notEqual(await check(source(text),context),null)
  assert.equal(calls,0)
  assert.notEqual(await check(valid.replace('import type','import'),context),null)
  assert.equal(calls,0)
  assert.notEqual(await check(valid.replace('rows as Row[]','Row'),context),null)
  assert.notEqual(await check(valid.replace('rows as Row[]','Row.item'),context),null)
  assert.equal(await check(valid,{...offline,provenType(){throw Error('PRIVATE')}}),'TABLE_POLICY')
})

test('fixed root approval state and previously proven shared type never grant executable or personal data',async()=>{
  for(const status of ['user_satisfied_first_layer','user_confirmed_all_passed']){
    assert.equal(await issue({status,userNod:'passed'}),null)
    assert.equal(await issue({nested:{status}}),'DATA_SENSITIVE')
    assert.equal(await issue({status,userNod:'name'}),'DATA_SENSITIVE')
    assert.equal(await issue({status:status+'_me'}),'DATA_SENSITIVE')
    assert.equal(await issue({status},{}),'DATA_SENSITIVE')
  }
  const typed=source('../../../opencard/shared/rows')
  const valid={offlineBuild:true,provenType:x=>x==='opencard/shared/rows.ts'}
  const verify=(text,ctx)=>localImportIssue(index,bytes(text),edge(''),ctx)
  assert.equal(await verify(typed,valid),null)
  assert.notEqual(await verify(typed,offline),null)
  assert.notEqual(await verify(typed.replace('import type','import'),valid),null)
  assert.notEqual(await verify(typed.replace('shared','src'),{offlineBuild:true,provenType:()=>true}),null)
})
