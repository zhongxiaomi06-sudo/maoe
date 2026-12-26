// Run the real intake, dispatch loop, test sandbox, Git, packaging and
// final acceptance in a disposable controller. Only transport is synthetic.
import assert from 'node:assert/strict'
import test from 'node:test'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdir,mkdtemp,realpath,rm,writeFile,unlink,readFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createIntake} from './intake.mjs'
import {engineer} from './engineering-loop.mjs'

const options={skip:!(process.platform==='darwin'&&process.arch==='arm64'&&existsSync('/usr/bin/sandbox-exec'))}
const mod='src/counter.mjs'
async function setup(t,driver){
  const home=await realpath(await mkdtemp(join(tmpdir(),'maoe-feedback-')))
  t.after(()=>rm(home,{recursive:true,force:true}))
  const base=join(home,'.maoe-independent','intake'),root=join(home,'maoe')
  const intake=createIntake(base,root)
  async function enroll(id){
    const dir=join(home,id)
    await mkdir(join(dir,'src'),{recursive:true})
    await writeFile(join(dir,'src/example.mjs'),'export const n=1')
    return intake.register({id,root:dir,name:id,group:'fixture',origin:'synthetic',
      focus:'fixture',rules:'offline',references:[],include:['src']})
  }
  await enroll('maoe')
  const {version}=await enroll('alpha')
  const {key}=await intake.request({action:'report',id:'alpha',topic:'tool',to:'engine',version,note:'PRIVATE_FIXTURE_BODY'})
  const fixture={context:async()=>({id:'maoe',owner:home,home,linked:true}),
    remote:async()=>({full:'fixture/controller',repository:123,verified:true}),driver}
  const input={project:'maoe',goal:'对整数加一。必须导出 increment 并测试负数。',
    files:[mod],context:[],sourceMode:'contract',subscriptions:{codex:4,kimi:4},
    timeoutMs:120000,maxRepairs:2,feedbackId:key}
  const preview=(extra={})=>engineer({action:'preview',input:{...input,...extra}},fixture)
  const send=(action,approval)=>engineer({action,approval},fixture)
  const receipt=async(id='maoe')=>(await intake.request({action:'open',id})).receipts[key]
  return {preview,send,receipt,key,home,base}
}
test('anonymous ticket → scoped approval → red test → repair → veto → repair → acceptance and source receipt',options,async t=>{
  const calls=[]
  let n=0,reviews=0
  const a=await setup(t,async({model,prompt})=>{
    const phase=prompt.split(' ')[0]
    const data=JSON.parse(prompt.split('\n').at(-1))
    calls.push({phase,model,data})
    const reply=phase==='TEST'?{content:"import test from 'node:test';import assert from 'node:assert/strict';"+
      "import {increment} from './counter.mjs';test('negative',()=>assert.equal(increment(-1),0))"}:
      phase==='IMPLEMENT'?{files:{[mod]:++n===1?'export const increment=x=>x-1':
        'export const increment=x=>x+1'+(n===3?' // checked':'')}}:
      {approved:++reviews>1,reason:reviews===1?'补充代码说明':'已复核'}
    return {model,threadModel:model,rerouted:false,harness:'native-v1',input:33,output:17,text:JSON.stringify(reply)}
  })
  await assert.rejects(a.preview({feedbackId:randomUUID()}),{code:'FEEDBACK'})
  const {approval}=await a.preview()
  const changed=await a.preview({goal:'补充目标'})
  assert.equal((await a.preview()).approval,approval)
  assert.equal(await a.receipt(),undefined)
  assert.equal(calls.length,0)
  const active=join(a.home,'.maoe-independent','engineering','active.json')
  const crashed=action=>writeFile(active,JSON.stringify({approval,action,pid:2147483647,nonce:randomUUID()}),{mode:0o600})
  await crashed('run')
  const run=await a.send('run',approval)
  assert.equal(run.status,'needs_review',JSON.stringify(run))
  assert.equal(run.repairs,2)
  assert.deepEqual(calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW','IMPLEMENT','REVIEW'])
  assert.ok(calls[2].data.feedback.join('').includes('断言未通过'))
  assert.deepEqual(calls[4].data.feedback,['补充代码说明'])
  assert.notEqual(calls[4].model,calls[5].model)
  assert.ok(!JSON.stringify(calls).includes(a.key))
  assert.doesNotMatch(JSON.stringify(calls),/PRIVATE_FIXTURE_BODY|alpha/)
  const link=await a.receipt()
  assert.equal(link.approval,approval)
  assert.equal(link.tests,3)
  assert.equal(link.reviews,2)
  assert.equal(link.status,'needs_review')
  await assert.rejects(a.send('run',changed.approval),{code:'FEEDBACK_BUSY'})
  await unlink(join(a.home,'.maoe-independent','feedback-receipts',a.key+'.json'))
  await assert.rejects(a.send('run',changed.approval),{code:'FEEDBACK_BUSY'})
  await crashed('accept')
  assert.equal((await a.send('accept',approval)).status,'accepted')
  const receipt=await a.receipt('alpha')
  assert.equal(receipt.status,'accepted')
  assert.equal(receipt.repairs,2)
  assert.equal(receipt.calls,6)
  assert.equal(receipt.incompleteCalls,undefined)
  assert.doesNotMatch(JSON.stringify(receipt),/PRIVATE|controller|counter|approval|补充/)
  assert.equal((await a.send('run',approval)).status,'accepted')
  await assert.rejects(a.send('run',changed.approval),{code:'FEEDBACK_BUSY'})
  assert.equal(calls.length,6)
  await rm(join(a.home,'.maoe-independent','engineering',approval),{recursive:true})
  assert.equal((await a.preview()).approval,approval)
  await assert.rejects(a.send('run',approval),{code:'FEEDBACK_BUSY'})
  assert.equal(calls.length,6)
})

test('withdrawn anonymous ticket blocks the next call and preserves observed usage',options,async t=>{
  let calls=0
  const a=await setup(t,async({model})=>{
    calls++
    await unlink(join(a.base,'projects','alpha','referrals',a.key+'.json'))
    return {model,threadModel:model,rerouted:false,harness:'native-v1',input:11,output:6,
      text:JSON.stringify({content:"import 'node:test';import 'node:assert/strict'"})}
  })
  const {approval}=await a.preview()
  const result=await a.send('run',approval)
  assert.equal(result.code,'FEEDBACK')
  assert.equal(result.steps[0].input,11)
  assert.equal(calls,1)
})

test('an uncertain charge blocks a second approval for the same ticket',options,async t=>{
  let calls=0
  const a=await setup(t,async()=>{
    calls++
    throw Object.assign(Error(),{code:'UNAVAILABLE',observed:{partialInput:77}})
  })
  const {approval}=await a.preview()
  const failed=await a.send('run',approval)
  assert.equal(failed.status,'check_usage')
  await assert.rejects(a.send('withdraw',approval),{code:'STALE'})
  assert.equal(failed.steps[0].input,77)
  assert.equal(failed.incompleteCalls,1)
  const first=await a.receipt('alpha')
  assert.equal(first.status,'check_usage')
  assert.equal(first.incompleteCalls,1)
  const next=await a.preview({timeoutMs:180000})
  await assert.rejects(a.send('run',next.approval),{code:'FEEDBACK_BUSY'})
  await unlink(join(a.home,'.maoe-independent','feedback-receipts',a.key+'.json'))
  await assert.rejects(a.send('run',next.approval),{code:'FEEDBACK_BUSY'})
  assert.equal(calls,1)
})

test('024 unresolved calls count retained and newly missing receipts without counting live work',options,async t=>{
  let calls=0,live
  const a=await setup(t,async({model})=>{
    calls++
    if(calls===1)return {model,threadModel:model,rerouted:false,harness:'native-v1',input:33,output:12,
      text:JSON.stringify({content:"import 'node:test';import 'node:assert/strict'"})}
    if(calls===3)live=await a.receipt('alpha')
    throw Object.assign(Error('PRIVATE'),{code:'UNAVAILABLE',stage:'EXIT',journal:'PRESENT',journalHint:'FAILED'})
  })
  const {approval}=await a.preview({maxRepairs:1})
  assert.equal((await a.send('run',approval)).status,'check_usage')
  const result=await a.send('retryReserved',approval)
  assert.equal(result.status,'check_usage')
  assert.equal(live.status,'running')
  assert.equal(live.incompleteCalls,1)
  assert.equal(result.incompleteCalls,2)
  const row=await a.receipt('alpha')
  assert.equal(row.incompleteCalls,2)
  assert.equal(row.usageIncomplete,true)
  assert.equal(row.calls,3)
  assert.doesNotMatch(JSON.stringify(row),/PRIVATE|FAILED|EXIT|implement-|approval|counter|kimi/)
  const file=join(a.home,'.maoe-independent','feedback-receipts',a.key+'.json')
  const base=JSON.parse(await readFile(file,'utf8'))
  const change=async patch=>{
    await writeFile(file,JSON.stringify({...base,...patch}))
    return a.receipt('alpha')
  }
  const old=await change({incompleteCalls:undefined})
  assert.equal(old.usageIncomplete,true)
  assert.equal(old.incompleteCalls,undefined)
  const crash=await change({status:'running',incompleteCalls:1,pid:2147483647,pending:true})
  assert.equal(crash.status,'check_usage')
  assert.equal(crash.incompleteCalls,2)
  for(const incompleteCalls of [-1,0,1.5,4,'PRIVATE']){
    assert.deepEqual(await change({incompleteCalls}),{status:'unavailable'})
  }
  assert.equal(calls,3)
})

test('024 a failed reserved retry keeps the prior unknown call on the originating ticket',options,async t=>{
  let calls=0
  const a=await setup(t,async({model})=>{
    calls++
    if(calls===2)throw Object.assign(Error(),{code:'UNAVAILABLE',observed:{partialInput:42}})
    const data=calls===1?{content:"import test from 'node:test';import assert from 'node:assert/strict';"+
      "import {increment} from './counter.mjs';test('negative',()=>assert.equal(increment(-1),0))"}:
      {files:{[mod]:'export const increment=x=>x-1'}}
    return {model,threadModel:model,rerouted:false,harness:'native-v1',input:45,output:13,text:JSON.stringify(data)}
  })
  const {approval}=await a.preview({maxRepairs:1})
  assert.equal((await a.send('run',approval)).status,'check_usage')
  const result=await a.send('retryReserved',approval)
  assert.equal(result.status,'failed')
  assert.equal(result.steps[1].input,42)
  const row=await a.receipt('alpha')
  assert.equal(row.usageIncomplete,true)
  assert.equal(row.incompleteCalls,1)
  assert.equal(row.calls,3)
  const next=await a.preview({timeoutMs:180000})
  await assert.rejects(a.send('run',next.approval),{code:'FEEDBACK_BUSY'})
  await unlink(join(a.home,'.maoe-independent','feedback-receipts',a.key+'.json'))
  await assert.rejects(a.send('run',next.approval),{code:'FEEDBACK_BUSY'})
  assert.equal(calls,3)
})

test('023 explicit withdrawal retains the old receipt and permits a separately approved replacement',options,async t=>{
  let calls=0
  const a=await setup(t,async({model,prompt})=>{
    calls++
    const reply=prompt.startsWith('TEST ')?{content:"import test from 'node:test';import assert from 'node:assert/strict';"+
      "import {increment} from './counter.mjs';test('one',()=>assert.equal(increment(0),1))"}:
      prompt.startsWith('IMPLEMENT ')?{files:{[mod]:'export const increment=n=>n+1'}}:{approved:true,reason:'审核通过'}
    return {model,threadModel:model,rerouted:false,harness:'native-v1',input:33,output:17,text:JSON.stringify(reply)}
  })
  const {approval}=await a.preview({acceptance:'project'})
  assert.equal((await a.send('run',approval)).evidence.canAccept,false)
  const next=await a.preview({goal:'单独验证函数'})
  await assert.rejects(a.send('run',next.approval),{code:'FEEDBACK_BUSY'})
  const stopped=await a.send('withdraw',approval)
  assert.equal(stopped.status,'stopped')
  assert.equal(stopped.code,'WITHDRAWN')
  assert.equal((await a.receipt('alpha')).calls,3)
  assert.equal((await a.receipt('alpha')).status,'stopped')
  assert.equal(calls,3)
  assert.equal((await a.send('run',next.approval)).status,'needs_review')
  assert.equal((await a.send('accept',next.approval)).status,'accepted')
  await assert.rejects(a.send('withdraw',next.approval),{code:'STALE'})
  assert.equal((await a.send('status',approval)).status,'stopped')
  assert.equal(calls,6)
})
