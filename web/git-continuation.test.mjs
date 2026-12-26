// 026: real temporary Git and owner storage, local model and remote doubles.
import assert from 'node:assert/strict'
import test,{before,after} from 'node:test'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {lstat,mkdir,mkdtemp,readFile,readdir,realpath,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createHash} from 'node:crypto'

const mac={skip:!(process.platform==='darwin'&&process.arch==='arm64'&&existsSync('/usr/bin/sandbox-exec')&&
  existsSync(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node',import.meta.url)))}
const old=process.env.HOME
const app='src/number.mjs',doc='src/DESIGN.md'
const approved={project:'example',sourceMode:'contract',goal:'Export the named function inc(n) to add one.',
  files:[app],subscriptions:{kimi:2,codex:2},maxRepairs:1,timeoutMs:600000}
const checks="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
  "import {inc} from './number.mjs'\ntest('increments',()=>assert.equal(inc(2),3))\n"
let scratch,engineer
before(async()=>{
  if(mac.skip)return
  process.env.HOME=scratch=await realpath(await mkdtemp(join(tmpdir(),'continuation-')))
  ;({engineer}=await import('./engineering-loop.mjs'))
})
after(async()=>{
  if(!scratch)return
  if(old===undefined)delete process.env.HOME
  else process.env.HOME=old
  await rm(scratch,{recursive:true,force:true})
})

async function setup(legacy=false){
  const home=await mkdtemp(join(scratch,'tmp-')),root=join(home,'example'),id=approved.project
  const base=join(home,'.maoe-independent'),registry=join(base,'intake','projects',id)
  const profile=join(registry,'project.json')
  for(const path of [join(root,'src'),registry])await mkdir(path,{mode:0o700,recursive:true})
  const git=(...args)=>execFileSync('/usr/bin/git',['--no-optional-locks','-c','core.hooksPath=/dev/null',
    '-c','user.name=Test','-c','user.email=test@example.invalid',...args],{cwd:root,encoding:'utf8',
    env:{HOME:home,PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_ALLOW_PROTOCOL:''}}).trim()
  git('init','-q','--template=','-b','main')
  const put=(path,text)=>writeFile(join(root,path),text)
  await put(doc,'initial documentation')
  await put('src/other.mjs','export const x=0\n')
  await put('outside.txt','untouched')
  git('add','--','src','outside.txt')
  git('commit','-qm','start')
  const st=await lstat(root),p={id,root,include:['src'],identity:st.dev+'-'+st.ino,parked:false,version:'a'.repeat(64)}
  await writeFile(profile,JSON.stringify(p),{mode:0o600})
  const calls=[]
  const fixture={context:async()=>({home,id,owner:home,linked:true}),
    remote:async()=>({full:'example/demo',repository:77,verified:true,private:true}),
    driver:async({model,prompt})=>{
      const phase=prompt.split(' ')[0].split('\n')[0]
      calls.push(phase)
      if(calls.length===2)throw Object.assign(Error(),{code:'LIMIT',stage:'RECEIPT',journal:'PRESENT',
        journalHint:'TRUNCATED',observed:{partialInput:74,partialOutput:16384}})
      const text=JSON.stringify(phase==='TEST'?{content:checks}:phase==='IMPLEMENT'?
        {files:{[app]:'export const inc=n=>n+1\n'}}:{approved:true,reason:'Meets requirements'})
      return {model,threadModel:model,input:55,output:18,rerouted:false,text,
        harness:model.startsWith('kimi-code/')?'kimi-code':'native-v1'}
    }}
  let {approval}=await engineer({action:'preview',input:approved},fixture)
  const store=join(base,'engineering')
  if(legacy){
    const path=join(store,approval)
    const record=JSON.parse(await readFile(join(path,'preview.json')))
    delete record.stamp.gitBoundary
    const {stamp,spec}=record
    record.approval=approval=createHash('sha256').update(JSON.stringify({stamp,spec})).digest('hex')
    await mkdir(join(store,approval),{mode:0o700})
    await writeFile(join(store,approval,'preview.json'),JSON.stringify(record),{mode:0o600})
    await rm(path,{recursive:true})
  }
  const dir=join(store,approval)
  const send=(action,input)=>engineer({action,input,approval},fixture)
  const prior=await send('run')
  assert.equal(prior.code,'LIMIT')
  const snapshot=async()=>Promise.all((await readdir(dir)).sort().map(async f=>[f,await readFile(join(dir,f),'utf8')]))
  const confirm=({seal:confirm,operation,reapproveGit})=>send('continueOnce',
    {confirm,operation,...(reapproveGit?{reapproveGit}:{})})
  const update=async()=>{await put(doc,'revised documentation');git('commit','-qam','documentation')}
  return {git,put,send,prior,snapshot,calls,confirm,approval,fixture,update,dir,store,p,profile}
}

test('026 explicit Git reapproval binds both exact document commits, ledger and old usage',mac,async()=>{
  const a=await setup(),before=await a.snapshot()
  await a.update()
  const plan=await a.send('planContinuation')
  assert.equal(plan.status,'confirm_required')
  assert.equal(plan.gitProof,'DOCUMENT_COMMIT')
  assert.equal(plan.authorized,false)
  assert.match(plan.reapproveGit,/^[a-f0-9]{64}$/)
  assert.doesNotMatch(JSON.stringify(plan),/DESIGN.md|documentation|src\/|example|refs\//)
  assert.deepEqual(await a.snapshot(),before)
  await assert.rejects(a.confirm({...plan,reapproveGit:undefined}),{code:'APPROVAL'})
  await assert.rejects(a.confirm({...plan,reapproveGit:'0'.repeat(64)}),{code:'APPROVAL'})
  assert.equal(a.calls.length,2)
  const done=await a.confirm(plan)
  assert.equal(done.status,'needs_review')
  assert.equal(done.approval,a.approval)
  assert.equal(done.steps[0].hash,a.prior.steps[0].hash)
  assert.equal(done.steps[1].output,16384)
  assert.equal(done.incompleteCalls,1)
  assert.equal(done.head,a.git('rev-parse','HEAD'))
  assert.equal((await a.send('auditBaseline')).continuedMatch,true)
  assert.equal((await a.send('accept')).status,'accepted')
  await assert.rejects(a.confirm(plan))
  const next=await engineer({action:'preview',input:approved},a.fixture)
  assert.equal(next.approval,plan.reapproveGit)
  await assert.rejects(engineer({action:'run',approval:next.approval},a.fixture),{code:'LINKED_ORDER'})
  assert.equal(a.calls.length,4)
})

test('026 remote tracking refresh can be explicitly rebound but neither checkout nor staging may drift',mac,async()=>{
  const a=await setup()
  a.git('update-ref','refs/remotes/origin/main','HEAD')
  const plan=await a.send('planContinuation')
  assert.equal(plan.gitProof,'METADATA')
  a.git('switch','-qc','different')
  assert.equal((await a.send('planContinuation')).reason,'REPLAN')
  await assert.rejects(a.confirm(plan))
  a.git('switch','-q','main')
  await a.put('outside.txt','new outside text')
  a.git('add','--','outside.txt')
  assert.equal((await a.send('planContinuation')).reason,'REPLAN')
  await assert.rejects(a.confirm(plan))
  await a.update()
  assert.equal((await a.send('planContinuation')).reason,'REPLAN')
  assert.equal(a.calls.length,2)
})

test('026 no implementation or review route cannot consume a continuation, grant, charge or frozen test',mac,async()=>{
  const a=await setup()
  a.git('update-ref','refs/remotes/origin/main','HEAD')
  const plan=await a.send('planContinuation'),before=await a.snapshot()
  for(const profiles of [{kimi:{busy:true}},{codex:{remainingCalls:0}}]){
    a.fixture.profiles=profiles
    await assert.rejects(a.confirm(plan),{code:'NO_ROUTE'})
    assert.deepEqual(await a.snapshot(),before)
    assert.equal(existsSync(join(a.store,'linked-'+plan.reapproveGit+'.json')),false)
  }
  delete a.fixture.profiles
  assert.equal((await a.confirm(plan)).status,'needs_review')
  assert.equal(a.calls.length,4)
})

test('026 old key stays unique and cannot gain Git evidence retroactively',mac,async()=>{
  const a=await setup(true)
  assert.equal((await engineer({action:'preview',input:approved},a.fixture)).approval,a.approval)
  await a.update()
  const blocked=await a.send('planContinuation')
  assert.equal(blocked.reason,'REPLAN')
  assert.equal(blocked.gitProof,'UNPROVEN')
  assert.equal(a.calls.length,2)
})

test('026 legacy proposal cannot shadow a newer approval or continue while Git is busy',mac,async()=>{
  const a=await setup(true)
  await a.put(doc,'local documentation')
  assert.equal((await a.send('planContinuation')).status,'confirm_required')
  const newer=await engineer({action:'preview',input:approved},a.fixture)
  assert.notEqual(newer.approval,a.approval)
  assert.equal((await a.send('planContinuation')).reason,'LINKED_ORDER')
  await a.put('.git/index.lock','')
  await assert.rejects(engineer({action:'run',approval:newer.approval},a.fixture),{code:'BUSY'})
  assert.equal(a.calls.length,2)
})

test('026 historical receipt audit survives scope expansion without inheriting the new registration',mac,async()=>{
  const a=await setup(),before=await a.snapshot()
  await writeFile(a.profile,JSON.stringify({...a.p,include:['src','config','docs'],documentIndex:{version:1,references:[]}}))
  assert.equal((await a.send('auditReceipts')).readOnly,true)
  for(const action of ['auditBaseline','auditDrift','planContinuation']){
    const result=await a.send(action)
    assert.equal(result.status,action==='planContinuation'?'blocked':'checked')
    assert.equal(result.authorized,false)
    assert.equal(result.parts.scope,false)
    assert.equal(result.reason,'REPLAN')
  }
  await assert.rejects(engineer({action:'retryReserved',approval:a.approval,shortRepair:true},a.fixture),{code:'SCOPE'})
  assert.deepEqual(await a.snapshot(),before)
  assert.equal(a.calls.length,2)
})
