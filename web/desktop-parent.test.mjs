// Only synthetic private records. Neither the candidate nor its test is run.
import assert from 'node:assert/strict'
import {mkdir,mkdtemp,readFile,readdir,realpath,rm,symlink,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test,{before,after} from 'node:test'
import {registration} from './lab-entry.mjs'

const home=process.env.HOME
let scratch,verifiedParent,digest,routes
before(async()=>{
  scratch=await realpath(await mkdtemp(join(tmpdir(),'maoe-parent-')))
  process.env.HOME=scratch
  ;({verifiedParent}=await import('./desktop-parent.mjs'))
  ;({digest,routes}=await import('./studio-delegate.mjs'))
})
after(async()=>{
  if(home===undefined)delete process.env.HOME
  else process.env.HOME=home
  if(scratch)await rm(scratch,{recursive:true,force:true})
})
const json=JSON.stringify
const game='src/desktop/game.js',suite='src/desktop/maoe.test.mjs'
const reason='Missing reset boundary.'
const content="import test from 'node:test'; import assert from 'node:assert/strict';\n"+
  "import game from './game.js'; test('increment',()=>assert.equal(game.step(0),1))"
const pass='隔离测试通过 1 项'
const requestText=(phase,spec,files,feedback)=>phase.toUpperCase()+' '+json({goal:spec.goal,files,feedback})
const record=async dir=>({meta:await registration(join(dir,'preview.json')),state:await registration(join(dir,'state.json'))})
const restore=(dir,frame)=>registration(join(dir,frame+'.files.json'),72000)
const write=(dir,file,data)=>writeFile(join(dir,file),typeof data==='string'?data:json(data),{mode:0o600})

async function fixture(repair=false,options={}){
  const root=await mkdtemp(join(scratch,'case-')),id='demo'
  const spec={project:id,sourceMode:'contract',goal:'Increment and reset.',files:[game],context:[],local:[],
    acceptance:'patch',subscriptions:{kimi:2,codex:2},timeoutMs:300000,maxRepairs:1,implementationEffort:'low',
    desktop:true,testProtocol:'utf8-8000-v1',tests:[suite],...options.spec}
  const binding={version:digest('baseline'),count:1,skipped:0,adapter:null}
  const stamp={version:3,binding,project:id,root:'2-3',include:['src'],git:{head:null},hashes:{},ticket:null,
    repository:5678,remote:'demo/sample',models:routes}
  const approval=digest(json({stamp,spec})),dir=join(root,approval)
  const meta={stamp,spec,approval,at:1000}
  await mkdir(dir,{mode:0o700})
  await write(dir,'preview.json',meta)
  const steps=[],frames=[]
  let files={}
  async function checkpoint(){
    const key=digest(json(files))
    await write(dir,key+'.files.json',files)
    frames.push(key)
    return key
  }
  async function call(phase,result,ok,feedback){
    const node=phase+'-'+(steps.length+1),low=phase==='implement'
    const role=low?'builder':'director',model=routes[role],effort=low?'low':undefined
    const prompt=requestText(phase,spec,files,feedback)+(options.alter===node?'\nextra':'')
    const key=digest(json({model,prompt,deep:true,effort}))
    const text=json(result),hash=digest(text),actual=low?'k3.1-pro':model
    const meter={input:20,output:10,ms:45}
    await write(dir,node+'.task.md',prompt)
    await write(dir,node+'.request.json',{node,role,model,provider:low?'kimi-code-cli':'codex-cli',deep:true,
      effort,key,at:new Date(1001),maxTokens:low?undefined:24000})
    await write(dir,node+'.txt',text)
    await write(dir,node+'.receipt.json',{node,key,model,effort,actual,hash,...meter,
      finished:new Date(1100),harness:low?'kimi-code':'native-v1'})
    steps.push({phase,id:low?'kimi':'codex',node,reasons:[],ok,effort,...meter,model:actual,hash})
  }
  await checkpoint()
  await call('test',{content},true)
  files={[suite]:content}
  await checkpoint()
  let feedback
  if(repair){
    const first={[game]:'module.exports={step:n=>n-1}'}
    await call('implement',{files:first},false)
    files={...files,...first}
    await checkpoint()
    const report='断言未通过',detail='失败用例序号（共 1 项） #1。expected 1'
    steps.push({phase:'tests',ok:false,diagnostic:{kind:'ASSERTION',stderr:false,loaded:true,tests:1,
      failures:[{index:1,line:2,type:'strictEqual'}]},report})
    await write(dir,'failure-0.json',{diagnostic:detail})
    feedback=[report,detail]
  }
  const last={[game]:'module.exports={step:n=>n+1}\n'}
  await call('implement',{files:last},true,feedback)
  files={...files,...last}
  const frame=await checkpoint()
  steps.push({phase:'tests',ok:true,report:pass})
  await call('review',{approved:options.approved??false,reason},false,[pass])
  steps.at(-1).report=reason
  const evidence={base:binding.version,adapter:null,count:1,scope:'patch',canAccept:true,
    levels:[{id:'L1',status:'passed'},{id:'L2',status:'passed'}],staticOnly:[]}
  const state={status:'failed',phase:repair?'review':'implement',code:repair?'REPAIR_LIMIT':'NO_ROUTE',
    tester:'codex',author:'kimi',steps,frame,evidence,repairs:1,feedback:[repair?pass:reason],
    deadline:301000,pid:123,updated:2000}
  await write(dir,'state.json',state)
  const args={root,id,approval,record,restore,requestText}
  return {dir,args,meta,files,state,frames,read:()=>verifiedParent(args)}
}
async function snapshot(dir){
  return Promise.all((await readdir(dir)).sort().map(async name=>[name,digest(await readFile(join(dir,name)))]))
}
for(const repaired of [false,true])test('restore only the final vetoed response, read-only '+(repaired?'after repair':'without repair'),async()=>{
  const f=await fixture(repaired)
  const before=await snapshot(f.dir)
  const result=await f.read()
  assert.match(result.proof,/^[0-9a-f]{64}$/)
  assert.deepEqual(result,{meta:f.meta,files:f.files,reason,proof:result.proof})
  assert.deepEqual(await f.read(),result)
  assert.deepEqual(await snapshot(f.dir),before)
  f.state.updated++
  await write(f.dir,'state.json',f.state)
  assert.notEqual((await f.read()).proof,result.proof)
})

test('scope cannot expand by rehashing a broader proposal or referencing an earlier revision',async()=>{
  for(const spec of [{desktop:false},{files:[game,'src/desktop/index.html']},{sourceMode:'scoped'},
    {context:['src/doc.md']},{local:['src/doc.md']},{feedbackId:'x'},{acceptance:'project'},{implementationEffort:undefined},
    {subscriptions:{kimi:3,codex:2}},{maxRepairs:2},{tests:['src/fake.test.mjs']},{priorRevision:{}}])
    await assert.rejects((await fixture(false,{spec})).read)
  const f=await fixture()
  await assert.rejects(verifiedParent({...f.args,id:'other'}))
  await assert.rejects(verifiedParent({...f.args,approval:'../other'}))
})

test('reject any other state, budget, actor, sequence, or mismatched veto and test summary',async()=>{
  const f=await fixture()
  for(const change of [
    s=>s.status='check_usage',s=>s.phase='review',s=>s.code='REPAIR_LIMIT',s=>s.repairs=0,
    s=>s.pending=s.steps[1],s=>s.reservedRetry={},s=>s.continuation={},s=>s.steps[1].unconfirmed=true,
    s=>delete s.steps[0].input,s=>s.steps[1].output++,s=>delete s.steps[3].model,s=>delete s.steps[1].ms,
    s=>s.steps[1].effort='high',s=>s.steps[3].id='kimi',s=>s.steps[1].node='implement-3',
    s=>s.steps[2].ok=false,s=>s.steps.splice(2,1),s=>s.steps[2].report='隔离测试通过 2 项',
    s=>s.steps[3].ok=true,s=>s.feedback=['fabricated'],s=>s.steps[3].report=s.feedback[0]='fabricated',
    s=>s.evidence.base=digest('different'),s=>s.frame=f.frames[1]
  ]){
    const state=structuredClone(f.state)
    change(state)
    await write(f.dir,'state.json',state)
    await assert.rejects(f.read,String(change))
  }
  await assert.rejects((await fixture(false,{approved:true})).read)
})

test('rebuild all prompts independently even when the modified request and its receipt agree',async()=>{
  for(const alter of ['test-1','implement-2','implement-4','review-6'])
    await assert.rejects((await fixture(true,{alter})).read)
  const f=await fixture(true)
  await write(f.dir,'failure-0.json',{diagnostic:'different'})
  await assert.rejects(f.read)
})

test('refuse changed first, frozen or last checkpoint, extra requests, stop and incomplete usage',async()=>{
  const f=await fixture(true)
  for(const key of f.frames){
    const path=key+'.files.json',saved=await readFile(join(f.dir,path),'utf8')
    await write(f.dir,path,{...f.files,[game]:'other'})
    await assert.rejects(f.read)
    await write(f.dir,path,saved)
  }
  for(const name of ['stop.json','reserved-retry.json','review-6.failure.json','implement-7.request.json']){
    await write(f.dir,name,{})
    await assert.rejects(f.read)
    await unlink(join(f.dir,name))
  }
  await unlink(join(f.dir,'implement-2.receipt.json'))
  await assert.rejects(f.read)
  await symlink('implement-4.receipt.json',join(f.dir,'implement-2.receipt.json'))
  await assert.rejects(f.read)
})
test('reject record drift across reads',async()=>{
  const f=await fixture()
  let n=0
  await assert.rejects(verifiedParent({...f.args,record:async dir=>{
    const pair=await record(dir)
    pair.state.updated+=n++
    return pair
  }}))
})
test('bind the full request envelope and refuse a stop during the last frame read',async()=>{
  const f=await fixture()
  const result=await f.read()
  const name='review-4.request.json',request=await registration(join(f.dir,name))
  await write(f.dir,name,{...request,at:new Date(1002)})
  assert.notEqual((await f.read()).proof,result.proof)
  await write(f.dir,name,{...request,pictures:[digest('other')]})
  await assert.rejects(f.read)
  await write(f.dir,name,request)
  let n=0
  await assert.rejects(verifiedParent({...f.args,restore:async(dir,frame)=>{
    if(frame===f.state.frame&&++n===2)await write(dir,'stop.json',{})
    return restore(dir,frame)
  }}),{code:'CANCELLED'})
})
test('malformed private records do not escape to the caller',async()=>{
  const f=await fixture()
  await write(f.dir,'review-4.receipt.json','private invalid bytes')
  await assert.rejects(f.read,{code:'RECHECK',message:'RECHECK'})
})
