import test from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,readFile,readdir,realpath,rm,mkdir,stat,symlink,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {delegate,digest,routes} from './studio-delegate.mjs'
import {auditReceipts} from './engineering-receipts.mjs'
import {engineer} from './engineering-loop.mjs'

const json=JSON.stringify
const write=(path,value)=>writeFile(path,typeof value==='string'?value:json(value),{mode:0o600})
async function scratch(t){
  const dir=await mkdtemp(join(await realpath(tmpdir()),'maoe-audit-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  return dir
}
async function evidence(dir,{phase='test',index=1,id='codex',value={content:'PRIVATE'},failure,pending=false}={}){
  const node=phase+'-'+index,prefix=join(dir,node),prompt=phase.toUpperCase()+' PRIVATE'
  const director=id==='codex',role=director?'director':'builder',model=routes[role]
  const key=digest(json({model,prompt,deep:true})),text=json(value)
  const request={node,model,role,provider:director?'codex-cli':'kimi-code-cli',key,deep:true}
  const meter={input:23,output:15,ms:40,model,hash:digest(text)}
  const receipt={node,key,...meter,actual:model,harness:director?'native-v1':'kimi-code'}
  const step={node,phase,id,ok:false}
  await write(prefix+'.request.json',request)
  await write(prefix+'.task.md',prompt)
  if(failure){
    await write(prefix+'.failure.json',failure)
    for(const k of ['input','output'])if(k in failure)step[k]=failure[k]
  }else{
    await write(prefix+'.txt',text)
    await write(prefix+'.receipt.json',receipt)
    if(!pending)Object.assign(step,meter)
  }
  const state={steps:[step],phase,status:failure?'check_usage':'interrupted',pending:failure||pending?step:undefined}
  const audit=async(expected=prompt)=>(await auditReceipts(dir,state,async()=>expected)).codexCalls[0]
  return {request,receipt,prompt,prefix,step,state,audit}
}

test('Codex failure markers never imply zero usage, a delivered result, or a provider-side decision',async t=>{
  const dir=await scratch(t)
  const {prefix,audit,step}=await evidence(dir,{failure:{code:'UNAVAILABLE',at:'PRIVATE'}})
  const missing={step:1,phase:'test',result:'MISSING_RECEIPT',meter:'UNKNOWN',failureCode:'UNAVAILABLE'}
  assert.deepEqual(await audit(),missing)
  await write(prefix+'.failure.json',{code:'PRIVATE',stage:'PRIVATE',message:'PRIVATE',input:0})
  assert.deepEqual(await audit(),{step:1,phase:'test',result:'MISSING_RECEIPT',meter:'UNKNOWN'})
  await write(prefix+'.failure.json',{code:'TIMEOUT',stage:'STREAM',elapsedMs:23234,input:31,output:3})
  Object.assign(step,{input:31,output:3})
  assert.deepEqual(await audit(),{...missing,meter:'PARTIAL',failureCode:'TIMEOUT',stage:'STREAM'})
  step.input++
  assert.equal((await audit()).result,'CONFLICT')
  step.input--
  await write(prefix+'.txt','PRIVATE')
  assert.equal((await audit()).result,'OUTPUT_ONLY')
  await write(prefix+'.receipt.json',{})
  assert.equal((await audit()).result,'CONFLICT')
})

test('A simulated native failure keeps its stage and meter but no private transport data',async t=>{
  const dir=await scratch(t),node='test-1',prompt='TEST PRIVATE'
  const driver=async()=>{throw Object.assign(Error('PRIVATE'),{code:'UNAVAILABLE',stage:'PRIVATE',
    observed:{partialInput:17,failureStage:'EXIT'},journal:'PRESENT',journalHint:'FAILED'})}
  await assert.rejects(delegate({dir,node,role:'director',prompt,driver}),{code:'UNAVAILABLE'})
  const step={node,id:'codex',phase:'test',input:17,ok:false,failureStage:'EXIT'}
  const state={steps:[step],status:'check_usage',phase:'test',pending:{...step},code:'UNAVAILABLE'}
  const prior=structuredClone(state)
  const report=await auditReceipts(dir,state,()=>prompt)
  assert.deepEqual(report,{status:'checked',readOnly:true,calls:[],codexCalls:[
    {step:1,phase:'test',result:'MISSING_RECEIPT',meter:'PARTIAL',failureCode:'UNAVAILABLE',stage:'EXIT'}]})
  assert.deepEqual(state,prior)
  state.pending.input++
  assert.equal((await auditReceipts(dir,state,()=>prompt)).codexCalls[0].result,'CONFLICT')
  state.pending.input--
  await write(join(dir,node+'.failure.json'),{code:'UNAVAILABLE',input:17,stage:'SPAWN'})
  assert.equal((await auditReceipts(dir,state,()=>prompt)).codexCalls[0].result,'CONFLICT')
})

test('Pending Codex evidence must be tied to the current frozen prompt, including failures',async t=>{
  const dir=await scratch(t)
  const {prefix,audit,step,state,request}=await evidence(dir,{pending:true})
  assert.deepEqual(await audit(),{step:1,phase:'test',result:'VERIFIED_PENDING',meter:'VERIFIED'})
  assert.equal((await audit('TEST other')).result,'INVALID_RECEIPT')
  await unlink(prefix+'.receipt.json')
  await unlink(prefix+'.txt')
  assert.equal((await audit()).result,'MISSING_RECEIPT')
  assert.equal((await audit('TEST other')).result,'INVALID_RECEIPT')
  await write(prefix+'.failure.json',{code:'UNAVAILABLE'})
  for(const change of [{node:'test-2'},{role:'builder'},{provider:'other'},{model:'other'},
    {deep:false},{effort:'low'},{key:'0'.repeat(64)}]){
    await write(prefix+'.request.json',{...request,...change})
    assert.equal((await audit()).result,'INVALID_RECEIPT')
  }
  await write(prefix+'.request.json',request)
  await unlink(prefix+'.task.md')
  await symlink(prefix+'.request.json',prefix+'.task.md')
  assert.equal((await audit()).result,'INVALID_RECEIPT')
  state.status='running'
  await assert.rejects(audit(),{code:'BUSY'})
  state.status='interrupted'
  step.node='../test-1'
  await assert.rejects(audit(),{code:'STORAGE'})
})

test('Recorded Codex usage requires matching state, request, receipt and output bytes',async t=>{
  const dir=await scratch(t)
  const {prefix,receipt,step,audit}=await evidence(dir,{phase:'implement',value:{files:{'app.js':'PRIVATE'}}})
  assert.deepEqual(await audit(),{step:1,phase:'implement',result:'RECORDED',meter:'VERIFIED'})
  for(const change of [{input:4},{input:0},{output:0.2},{ms:-1},{actual:'other'},{harness:'other'},
    {model:'other'},{key:'1'.repeat(64)},{node:'test-1'},{hash:'2'.repeat(64)}]){
    await write(prefix+'.receipt.json',{...receipt,...change})
    assert.equal((await audit()).result,'INVALID_RECEIPT')
  }
  await write(prefix+'.receipt.json',receipt)
  for(const field of ['hash','input','output','ms','model']){
    delete step[field]
    assert.equal((await audit()).result,'INVALID_RECEIPT')
    step[field]=receipt[field]
  }
  await write(prefix+'.txt','PRIVATE altered')
  assert.equal((await audit()).result,'INVALID_RECEIPT')
  const malformed=await evidence(dir,{phase:'review',value:{approved:'PRIVATE'}})
  assert.deepEqual(await malformed.audit(),{step:1,phase:'review',result:'INVALID_RESULT',meter:'VERIFIED'})
})

test('Owner audit returns separate ordered calls, skips local steps and never dispatches or writes',async t=>{
  const home=await scratch(t),base=join(home,'.maoe-independent'),id='synthetic'
  const root=join(home,'project'),registry=join(base,'intake','projects',id)
  await mkdir(root,{mode:0o700})
  const s=await stat(root),identity=s.dev+'-'+s.ino
  const stamp={project:id,root:identity,include:['src']},spec={project:id},approval=digest(json({stamp,spec}))
  const dir=join(base,'engineering',approval)
  for(const path of [dir,registry])await mkdir(path,{recursive:true,mode:0o700})
  await write(join(registry,'project.json'),{id,root,identity,parked:false,include:stamp.include})
  await write(join(dir,'preview.json'),{stamp,spec,approval})
  const a=await evidence(dir)
  const b=await evidence(dir,{phase:'implement',id:'kimi',index:2,value:{files:{'app.js':'PRIVATE'}}})
  const c=await evidence(dir,{phase:'review',index:4,value:{approved:false,reason:'PRIVATE'}})
  const state={steps:[a.step,b.step,{phase:'tests',ok:true},c.step],status:'failed',phase:'review'}
  await write(join(dir,'state.json'),state)
  const snapshot=async()=>Promise.all((await readdir(dir)).sort().map(async name=>{
    const path=join(dir,name)
    return [name,digest(await readFile(path)),(await stat(path)).mtimeMs]
  }))
  const before=await snapshot()
  const deny=async()=>assert.fail('unexpected dispatch or remote check')
  const report=await engineer({action:'auditReceipts',approval},{
    context:async()=>({home,id,linked:true}),remote:deny,driver:deny})
  const recorded=(step,phase)=>({step,phase,result:'RECORDED',meter:'VERIFIED'})
  assert.deepEqual(report,{status:'checked',readOnly:true,calls:[recorded(2,'implement')],
    codexCalls:[recorded(1,'test'),recorded(4,'review')]})
  assert.deepEqual(await snapshot(),before)
  assert.deepEqual(await auditReceipts(dir,{steps:[],status:'failed'}),
    {status:'checked',readOnly:true,calls:[],codexCalls:[]})
})
