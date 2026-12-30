// Synthetic hosts, isolated HOME and local Git only. No model or account calls.
import test,{before,after} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {writeFileSync} from 'node:fs'
import {mkdir,mkdtemp,readdir,readFile,realpath,rm,stat,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'

const oldHome=process.env.HOME
let scratch,assignment,planStep,reserveRoute,recordOutcome,engineer
before(async()=>{
  scratch=await realpath(await mkdtemp(join(tmpdir(),'routes-')))
  process.env.HOME=scratch
  ;({assignment,planStep,reserveRoute,recordOutcome}=await import('./engineering-routing.mjs'))
  ;({engineer}=await import('./engineering-loop.mjs'))
})
after(async()=>{
  if(oldHome)process.env.HOME=oldHome
  else delete process.env.HOME
  if(scratch)await rm(scratch,{recursive:true,force:true})
})
const spec={project:'fixture',sourceMode:'contract',files:['src/app.mjs'],context:[],
  goal:'Increment n by one',subscriptions:{codex:3,kimi:3},timeoutMs:90000,maxRepairs:0}
const profile=id=>({id,remainingCalls:3,busy:false,ready:true,authorized:true,subscription:true,
  capabilities:['code','review','long']})
const sample=(id,phase='implement',ok=true,ms=25)=>({id,phase,ok,ms})
const route=(overrides={})=>assignment({state:{phase:'test'},history:[],remainingMs:900,
  profiles:['kimi','codex'].map(profile),spec,...overrides})
const no=overrides=>assert.throws(()=>route(overrides),{code:'NO_ROUTE'})

test('rank whole pair before dispatching tester, preserve low effort and independent review',()=>{
  const history=Array(6).fill(sample('kimi','implement',false))
  assert.deepEqual(route().sequence,[['test','codex'],['implement','kimi'],['review','codex']])
  assert.deepEqual(route({history}).sequence,[['test','kimi'],['implement','codex'],['review','kimi']])
  assert.equal(route({history,spec:{...spec,implementationEffort:'low'}}).id,'codex')
  assert.equal(route({history,state:{phase:'implement',tester:'codex'}}).id,'kimi')
  assert.equal(route({state:{phase:'review',author:'codex'}}).id,'kimi')
  no({state:{phase:'implement',tester:'kimi',reservedRetry:{id:'kimi'}}})
})
test('require review capacity, capabilities, health, independent provider and combined p75',()=>{
  const kimi=profile('kimi'),codex=profile('codex')
  assert.equal(route({profiles:[{...kimi,health:'degraded'},codex]}).id,'kimi')
  assert.equal(route({profiles:[{...kimi,capabilities:['review']},codex]}).id,'kimi')
  assert.equal(route({profiles:[kimi,{...codex,remainingCalls:1}]}).id,'kimi')
  for(const bad of [{busy:true},{ready:false},{remainingCalls:0},{health:'down'},{authorized:false}]){
    no({profiles:[{...kimi,...bad},codex]})
  }
  no({profiles:[{...kimi,remainingCalls:1},{...codex,remainingCalls:1}]})
  const history=[sample('kimi','implement',true,610),sample('codex','review',true,300)]
  no({history,state:{phase:'implement',tester:'codex'}})
  assert.equal(route({history,remainingMs:910,state:{phase:'implement',tester:'codex'}}).id,'kimi')
})

const read=async path=>JSON.parse(await readFile(path,'utf8'))
const write=(path,value)=>writeFile(path,JSON.stringify(value),{mode:0o600})
async function host(){
  const owner=await mkdtemp(join(scratch,'owner-')),base=join(owner,'.maoe-independent')
  await mkdir(base,{mode:0o700})
  async function lab(id){
    const home=join(owner,'isolated',id)
    const root=join(home,'.maoe-independent','engineering')
    await mkdir(join(root,'history'),{mode:0o700,recursive:true})
    const run={owner,spec:{...spec,project:id},approval:'a'.repeat(64)}
    const state={phase:'test',steps:[],deadline:Date.now()+90000}
    const next=()=>planStep({run,root,state,fixture:{}})
    return {run,home,root,next}
  }
  return {lab,base,owner,policy:data=>write(join(base,'routing-policy.json'),{version:1,...data}),
    pool:join(base,'routing-outcomes.json')}
}
const limits=()=>({enabled:true,remainingCalls:2,health:'ok',busy:false,
  asOf:Date.now(),expiresAt:Date.now()+60000,capabilities:['code','review','long']})
test('restrictive host quota survives new labs, blocks stale retries and counts no receipt replays',async()=>{
  const h=await host(),a=await h.lab('a1'),b=await h.lab('b2')
  const kimi={...limits(),remainingCalls:1}
  await h.policy({providers:{kimi}})
  const x=await a.next(),y=await b.next()
  assert.equal(x.sequence[1][1],'kimi')
  await reserveRoute(a.run,x)
  const chosen={...x,id:'kimi',sequence:x.sequence.slice(1)}
  await reserveRoute(a.run,chosen)
  await assert.rejects(reserveRoute(b.run,y),{code:'NO_ROUTE'})
  await assert.rejects(b.next(),{code:'NO_ROUTE'})
  assert.deepEqual(await read(join(h.base,'routing-allocation.json')),
    {kimi:{asOf:kimi.asOf,used:1,limit:1,expiresAt:kimi.expiresAt}})
  await rm(join(h.base,'routing-policy.json'))
  await assert.rejects(b.next(),{code:'ROUTING_POLICY'})
  for(const providers of [{},{kimi:{...kimi,remainingCalls:4}},{kimi:{...kimi,asOf:kimi.asOf-1}}]){
    await h.policy({providers})
    await assert.rejects(b.next(),{code:'ROUTING_POLICY'})
  }
  await h.policy({providers:{kimi:limits()}})
  assert.equal((await b.next()).id,'codex')
})
test('host policy accepts no credentials or permission extensions, host changes invalidate prepared route',async()=>{
  const h=await host(),a=await h.lab('a1'),x=await a.next()
  const kimi=limits()
  await h.policy({providers:{kimi}})
  await assert.rejects(reserveRoute(a.run,x),{code:'NO_ROUTE'})
  for(const data of [{providers:{unknown:kimi}},{providers:{kimi:{...kimi,cost:0}}},{learn:true}]){
    await h.policy(data)
    await assert.rejects(a.next(),{code:'ROUTING_POLICY'})
  }
  await h.policy({providers:{kimi:{...kimi,asOf:Date.now()-10000,expiresAt:Date.now()-1}}})
  await assert.rejects(a.next(),{code:'NO_ROUTE'})
})
test('legacy local green is not a positive quality signal, but historical elapsed time still constrains a route',async()=>{
  const h=await host(),a=await h.lab('legacy')
  const path=join(a.root,'history','1234567890123-'+'d'.repeat(64)+'-1.json')
  await write(path,{...sample('codex'),project:'legacy'})
  assert.equal((await a.next()).id,'codex')
  await write(path,{...sample('kimi','implement',true,180000),project:'legacy'})
  assert.equal((await a.next()).id,'kimi')
})
test('two labs cannot spend the same quota or lose each other’s anonymous samples',async()=>{
  const h=await host(),a=await h.lab('alpha'),b=await h.lab('beta')
  await h.policy({providers:{codex:limits(),kimi:{...limits(),remainingCalls:1}},learn:['alpha','beta']})
  const [x,y]=await Promise.all([a.next(),b.next()])
  const reservations=await Promise.allSettled([reserveRoute(a.run,x),reserveRoute(b.run,y)])
  assert.deepEqual(reservations.map(r=>r.reason?.code??'held').sort(),['NO_ROUTE','held'])
  assert.equal((await read(join(h.base,'routing-allocation.json'))).codex.used,1)
  const writer={id:'kimi',phase:'implement',ms:25,node:'implement-2'}
  await Promise.all([a,b].map(l=>recordOutcome(l.root,l.run,writer,'tests')))
  assert.equal((await read(h.pool))[0].count,2)
})
test('anonymous opt-in statistics affect another lab without project or approval data; local history wins',async()=>{
  const h=await host(),a=await h.lab('alpha'),b=await h.lab('beta'),out=await h.lab('private')
  const writer={id:'kimi',phase:'implement',ms:711,report:'DO_NOT_LEAK',node:'implement-2'}
  await recordOutcome(out.root,out.run,writer,'unavailable')
  await assert.rejects(read(h.pool),{code:'ENOENT'})
  await h.policy({learn:['alpha','beta']})
  for(const outcome of ['truncated','timeout','veto','unavailable']){
    const step={...writer,node:'implement-'+(2+['truncated','timeout','veto','unavailable'].indexOf(outcome))}
    await recordOutcome(a.root,a.run,step,outcome)
    await recordOutcome(a.root,a.run,step,outcome)
  }
  const pool=await read(h.pool)
  assert.equal(pool.length,4)
  assert.ok(pool.every(r=>r.ms===1000&&r.count===1))
  assert.doesNotMatch(JSON.stringify(pool),/alpha|beta|711|DO_NOT_LEAK|private|implement-2|a{64}/)
  assert.equal((await b.next()).id,'kimi')
  assert.match((await b.next()).reasons.join(''),/匿名/)
  assert.doesNotMatch((await out.next()).reasons.join(''),/匿名/)
  await recordOutcome(b.root,b.run,writer,'accepted')
  assert.equal((await b.next()).id,'codex')
  b.run.spec.acceptance='project'
  assert.doesNotMatch((await b.next()).reasons.join(''),/匿名/)
})

async function fullLab(h,id,execute,overrides={}){
  const {home,root,run}=await h.lab(id)
  const app=join(home,'app')
  await mkdir(join(app,'src'),{mode:0o700,recursive:true})
  execFileSync('/usr/bin/git',['init','--quiet','--template=','--initial-branch=main'],{
    cwd:app,env:{HOME:home,PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:'',GIT_CONFIG_NOSYSTEM:'1'}})
  await writeFile(join(app,'src','other.mjs'),'export const marker=0\n')
  const s=await stat(app),record=join(home,'.maoe-independent','intake','projects',id)
  await mkdir(record,{mode:0o700,recursive:true})
  await write(join(record,'project.json'),{id,root:app,include:['src'],parked:false,
    identity:s.dev+'-'+s.ino,version:'c'.repeat(64)})
  const calls=[]
  const fixture={context:async()=>({id,home,owner:h.owner,linked:true}),
    remote:async()=>({full:'fixture/demo',repository:42,private:true,verified:true}),
    driver:async({prompt,model})=>{
      const phase=prompt.split(' ')[0]
      calls.push([phase,model])
      const text=JSON.stringify(await execute(phase))
      return {text,model,threadModel:model,harness:model.startsWith('kimi-code/')?'kimi-code':'native-v1',
        rerouted:false,input:57,output:13}
    }}
  const {approval}=await engineer({action:'preview',input:{...run.spec,...overrides}},fixture)
  const send=(action,onStart)=>engineer({action,approval,onStart},fixture)
  const rows=async()=>Promise.all((await readdir(join(root,'history'))).map(n=>read(join(root,'history',n))))
  return {calls,rows,send}
}
const respond=phase=>phase==='TEST'?{content:"import test from 'node:test'\n"+
  "import assert from 'node:assert/strict'\nimport {increment} from './app.mjs'\n"+
  "test('increments',()=>assert.equal(increment(0),1))\n"}:
  phase==='IMPLEMENT'?{files:{'src/app.mjs':'export const increment=n=>n+1\n'}}:
    {approved:true,reason:'OK'}
const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'}
const desktop={desktop:true,sourceMode:'contract',acceptance:'patch',files:['src/desktop/game.js'],
  subscriptions:{kimi:2,codex:2},maxRepairs:1}
test('desktop audit distinguishes a test repair from a veto needing another review without reserving calls',sandbox,async()=>{
  const h=await host()
  const a=await fullLab(h,'desktop',()=>assert.fail('audit dispatched'),desktop)
  const before=await readdir(h.base)
  const result=await a.send('auditRoute')
  assert.equal(result.readOnly,true)
  assert.equal(result.authorized,false)
  assert.equal(result.route.possible,true)
  assert.deepEqual(result.route.sequence,[['test','codex'],['implement','kimi'],['review','codex']])
  assert.deepEqual(result.route.repairBudget,{
    unit:'calls',maxRepairs:1,availableCalls:{kimi:2,codex:2},initialCalls:{kimi:1,codex:2},
    testFailure:{capacity:1,requiredCalls:{kimi:2,codex:2},missingCalls:{kimi:0,codex:0}},
    reviewVeto:{capacity:0,requiredCalls:{kimi:2,codex:3},missingCalls:{kimi:0,codex:1}}
  })
  assert.deepEqual((await a.send('auditRoute')).route,result.route)
  assert.deepEqual(await readdir(h.base),before)
  assert.deepEqual(await a.rows(),[])
  assert.deepEqual(a.calls,[])
})
test('desktop coverage follows reversed roles, the host ledger and the order ceiling',async()=>{
  const h=await host(),{run,root}=await h.lab('reversed')
  Object.assign(run.spec,desktop,{subscriptions:{kimi:6,codex:4},maxRepairs:3})
  const kimi={...limits(),health:'degraded',remainingCalls:4}
  await h.policy({providers:{kimi,codex:{...limits(),remainingCalls:6}}})
  const path=join(h.base,'routing-allocation.json')
  const ledger={kimi:{asOf:kimi.asOf,used:2,limit:4,expiresAt:kimi.expiresAt}}
  await write(path,ledger)
  const state={phase:'test',steps:[],deadline:Date.now()+90000}
  const result=await planStep({run,root,state,audit:true,fixture:{}})
  assert.deepEqual(result.sequence,[['test','kimi'],['implement','codex'],['review','kimi']])
  assert.deepEqual(result.repairBudget,{
    unit:'calls',maxRepairs:3,availableCalls:{kimi:2,codex:4},initialCalls:{kimi:2,codex:1},
    testFailure:{capacity:3,requiredCalls:{kimi:2,codex:4},missingCalls:{kimi:0,codex:0}},
    reviewVeto:{capacity:0,requiredCalls:{kimi:5,codex:4},missingCalls:{kimi:3,codex:0}}
  })
  assert.deepEqual(await read(path),ledger)
  assert.deepEqual(state.steps,[])
})
test('desktop repair coverage caps both scenarios and leaves dispatch, legacy audits and no-route unchanged',async()=>{
  const h=await host(),{run,root,next}=await h.lab('limits')
  const audit=(fixture={})=>planStep({run,root,fixture,audit:true,
    state:{phase:'test',steps:[],deadline:Date.now()+90000}})
  const legacy=await audit()
  assert.deepEqual(Object.keys(legacy).sort(),['available','possible','sequence'])
  Object.assign(run.spec,desktop,{subscriptions:{kimi:2,codex:4},maxRepairs:3})
  const {repairBudget}=await audit()
  assert.deepEqual(repairBudget.testFailure,{capacity:1,requiredCalls:{kimi:4,codex:2},missingCalls:{kimi:2,codex:0}})
  assert.deepEqual(repairBudget.reviewVeto,{capacity:1,requiredCalls:{kimi:4,codex:5},missingCalls:{kimi:2,codex:1}})
  run.spec.subscriptions={kimi:6,codex:6}
  for(const max of [0,1,3]){
    run.spec.maxRepairs=max
    const result=await audit()
    assert.equal(result.repairBudget.testFailure.capacity,max)
    assert.equal(result.repairBudget.reviewVeto.capacity,max)
    const actual=await next()
    assert.deepEqual(result.sequence,actual.sequence)
    assert.ok(!Object.hasOwn(actual,'repairBudget'))
  }
  assert.deepEqual(await audit({profiles:{kimi:{ready:false}}}),
    {available:{kimi:false,codex:true},possible:false,reason:'NO_ROUTE'})
})

test('engineer records no green on local pass or reviewer veto, shares the veto, then requires actual acceptance',sandbox,async()=>{
  const h=await host()
  await h.policy({learn:['rejected','reassigned']})
  const a=await fullLab(h,'rejected',p=>p==='REVIEW'?{approved:false,reason:'DO_NOT_LEAK'}:respond(p))
  const first=await a.send('run')
  assert.equal(first.code,'REPAIR_LIMIT')
  assert.deepEqual((await a.rows()).map(r=>[r.id,r.outcome,r.ok]),[['kimi','veto',false]])
  assert.doesNotMatch(JSON.stringify(await read(h.pool)),/DO_NOT_LEAK|rejected/)
  const b=await fullLab(h,'reassigned',respond)
  const second=await b.send('run')
  assert.equal(second.status,'needs_review')
  assert.deepEqual(second.steps.filter(s=>s.id).map(s=>s.id),['kimi','codex','kimi'])
  assert.deepEqual(await b.rows(),[])
  assert.equal((await b.send('accept')).status,'accepted')
  assert.equal((await b.rows()).filter(r=>r.outcome==='accepted').length,3)
  assert.equal(b.calls.length,3)
})
test('missing implementation receipt is a transport failure, never a successful or refunded request',sandbox,async()=>{
  const h=await host()
  const a=await fullLab(h,'failure',p=>{
    if(p==='IMPLEMENT')throw Object.assign(Error('transport'),{code:'LIMIT',stage:'RECEIPT',journal:'PRESENT',
      journalHint:'TRUNCATED',observed:{partialInput:11,partialOutput:16384}})
    return respond(p)
  })
  const out=await a.send('run')
  assert.equal(out.status,'check_usage')
  assert.equal(out.steps.at(-1).output,16384)
  assert.deepEqual((await a.rows()).map(r=>[r.id,r.outcome,r.ok]),[['kimi','truncated',false]])
  assert.equal(a.calls.length,2)
})
test('policy changed after preflight pauses the grant, resume uses the same grant and preserves unknown usage',sandbox,async()=>{
  const h=await host(),kimi=limits()
  await h.policy({providers:{kimi}})
  let attempt=0
  const a=await fullLab(h,'recover',p=>{
    if(p==='IMPLEMENT'&&++attempt===1)
      throw Object.assign(Error(),{code:'UNAVAILABLE',stage:'EXIT',journal:'ABSENT'})
    return respond(p)
  },{maxRepairs:1})
  const failed=await a.send('run')
  assert.equal(failed.status,'check_usage')
  const paused=await a.send('retryReserved',()=>{
    writeFileSync(join(h.base,'routing-policy.json'),JSON.stringify({version:1,providers:{kimi:{...kimi,busy:true}}}))
  })
  assert.equal(paused.status,'interrupted')
  assert.equal(paused.code,'NO_ROUTE')
  assert.equal(a.calls.length,2)
  const allocation=join(h.base,'routing-allocation.json')
  assert.equal((await read(allocation)).kimi.used,1)
  await h.policy({providers:{kimi}})
  const result=await a.send('resume')
  assert.equal(result.status,'needs_review')
  assert.equal(result.incompleteCalls,1)
  assert.equal(result.steps[0].hash,failed.steps[0].hash)
  assert.deepEqual(result.reservedRetry,paused.reservedRetry)
  assert.equal((await read(allocation)).kimi.used,2)
  assert.equal(a.calls.length,4)
})
