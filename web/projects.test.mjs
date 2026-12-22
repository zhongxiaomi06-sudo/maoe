// Synthetic model calls, checks and public search. Source commits, snapshots,
// file capabilities and the approval protocol are real. No user data or network.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtemp,mkdir,rm,readFile,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {setImmediate as tick} from 'node:timers/promises'
import test from 'node:test'
import {createProjects} from './projects.mjs'
import {instructions} from './project-tools.mjs'
import {manifest} from './project-files.mjs'

const ids=['codex','deepseek','kimi']
const path='src/Café.mjs'
const contributions={
  codex:{path,content:'export const minutes = 42\n'},
  deepseek:{path:'views/卡片.html',content:'<p>42 minutes</p>\n'},
  kimi:{path:'tests/time.test.mjs',content:'import test from "node:test"\ntest("time",()=>{})\n'},
}
const proposal={
  goal:'编辑时长并显示结果',
  acceptance:['时长应为 42 分钟','页面展示结果'],
  assignments:ids.map(owner=>({owner,path:contributions[owner].path})),
}
function git(cwd,...args){
  return execFileSync('/usr/bin/git',[
    '-c','core.hooksPath=/dev/null','-c','user.name=Example','-c','user.email=test@example.invalid',
    '-c','commit.gpgSign=false','-c','core.precomposeunicode=false',...args,
  ],{cwd,encoding:'utf8',env:{PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1'}})
}
async function repository(parent,name,n){
  const dir=join(parent,name)
  await mkdir(join(dir,'src'),{recursive:true})
  git(dir,'init','-q')
  // Store a decomposed spelling in the source, always address the snapshot by NFC.
  await writeFile(join(dir,path.normalize('NFD')),'export const minutes = '+n+'\n')
  await writeFile(join(dir,'README.md'),'# '+name+'\n')
  await writeFile(join(dir,'.env.json'),'not shared')
  git(dir,'add','.')
  git(dir,'commit','-qm','fixture')
  await writeFile(join(dir,'README.md'),'uncommitted change')
  return dir
}

async function fixture(t,second=false,{realChecks=false}={}){
  const base=await mkdtemp(join(tmpdir(),'maoe-projects-test-'))
  const dir=join(base,'copies')
  const roots=[await repository(base,'甲项目',1)]
  if(second)roots.push(await repository(base,'乙项目',2))
  const rows=new Map(),jobs=[],log=[],checks=[],topics=[]
  const f={base,dir,roots,rows,jobs,log,checks,topics}
  const store={
    async keys(){return [...rows.keys()]},
    async read(id){return structuredClone(rows.get(id))},
    async write(id,value){rows.set(id,structuredClone(value))},
    start(title,worker){
      const controller=new AbortController()
      const job={id:'job-'+jobs.length,title,controller,done:Promise.resolve().then(()=>worker(controller.signal))}
      jobs.push(job)
      return job
    },
    stop(id){jobs.find(j=>j.id===id)?.controller.abort()},
  }
  const engine={
    profiles:ids.map(id=>({id,model:'fixture-'+id,ready:true})),
    async project(id,options){
      const {tools,invoke,prompt}=options
      const names=tools.map(x=>x.name)
      const phase=names.includes('write_file')?'edit':names.includes('vote')?'vote':'study'
      const entry={id,phase,names,prompt,deep:options.deep}
      log.push(entry)
      const answer={model:'fixture-'+id,input:110,output:12,text:phase+'-'+id}
      if(await f.intercept?.(entry,options,answer))return answer
      if(phase==='study'){
        entry.list=await invoke('list_files',{})
        entry.hits=await invoke('search_code',{query:'minutes'})
        entry.source=await invoke('read_file',{path})
        entry.web=await invoke('research',{topic:'时间管理'})
        if(names.includes('read_history'))entry.history=await invoke('read_history',{round:1})
        if(id==='codex')await invoke('propose',structuredClone(proposal))
      }else if(phase==='vote'){
        await invoke('vote',{agree:f.dissent!==id,reason:'已评估需求与接口。'})
      }else{
        await invoke('write_file',{...contributions[id]})
        entry.test=await invoke('test_project',{})
      }
      return answer
    },
  }
  const config={dir,roots,store,engine,occupied:()=>!!f.occupied,
    async web(topic){
      topics.push(topic)
      return {sources:[{title:'Example',locator:'https://example.invalid/research',excerpt:'定量摘要'}],notices:[]}
    },
    async checks(folder,files,signal){
      signal.throwIfAborted()
      checks.push({folder,files:[...files]})
      return {ok:checks.length!==f.failCheck,output:'fixture-check-'+checks.length}
    },
  }
  if(realChecks)delete config.checks
  f.reopen=async()=>{
    await f.api?.close()
    f.api=await createProjects(config)
    f.ask=f.api.request
  }
  t.after(async()=>{await f.api?.close();await rm(base,{recursive:true,force:true})})
  await f.reopen()
  f.catalog=(await f.ask({action:'list'})).projects
  f.start=(p=f.catalog[0],text='请研究这个项目')=>f.ask({action:'start',project:p.id,head:p.head,text})
  f.get=id=>f.ask({action:'get',id})
  f.change=(run,action,payload={})=>f.ask({action,id:run.id,revision:run.revision,...payload})
  f.approve=(run,hash=run.plan.hash)=>f.change(run,'approve',{hash})
  f.wait=async({id})=>{
    await jobs.at(-1).done.catch(()=>{})
    await tick()
    assert.equal(f.api.busy(),false)
    return f.get(id)
  }
  return f
}

test('committed project copy, NFC paths, isolated study, unanimous vote and explicit sequential edits',async t=>{
  const f=await fixture(t)
  assert.equal(f.catalog.length,1)
  assert.equal(f.catalog[0].files,2)
  assert.ok(!('root' in f.catalog[0]))
  const before=git(f.roots[0],'status','--porcelain')
  const ready=await f.wait(await f.start())
  assert.equal(ready.status,'ready',ready.code)
  assert.equal(ready.approved,null)
  assert.equal(ready.head,f.catalog[0].head)
  assert.equal(f.log.length,6)
  assert.equal(f.checks.length,0)
  assert.deepEqual(f.topics,['时间管理','时间管理','时间管理'])
  for(const entry of f.log.slice(0,3)){
    assert.equal(entry.deep,true)
    assert.ok(entry.list.includes(path))
    assert.ok(entry.hits.includes(path+':1'))
    assert.ok(entry.source.includes('minutes = 1'))
    assert.ok(entry.web.includes('example.invalid/research'))
    assert.ok(!entry.names.includes('write_file')&&!entry.names.includes('vote'))
    assert.equal(entry.names.includes('propose'),entry.id==='codex')
    assert.doesNotMatch(entry.prompt,/study-(codex|kimi|deepseek)/)
    assert.ok(!entry.prompt.includes(f.base))
  }
  for(const entry of f.log.slice(3)){
    assert.ok(entry.prompt.includes(ready.plan.hash))
    for(const id of ids)assert.ok(entry.prompt.includes('study-'+id))
    assert.ok(!entry.names.includes('write_file')&&!entry.names.includes('propose'))
  }
  const votes=ready.rounds[0].rows.filter(r=>r.phase==='vote')
  assert.equal(votes.length,3)
  assert.ok(votes.every(r=>r.hash===ready.plan.hash&&r.agree===true))
  assert.deepEqual(Object.keys(await manifest(ready.folder)).sort(),['README.md',path])
  assert.equal(await readFile(join(ready.folder,'README.md'),'utf8'),'# 甲项目\n')
  await assert.rejects(f.approve(ready,'wrong-hash'),{code:'STALE'})
  await assert.rejects(f.change(ready,'approve',{hash:ready.plan.hash,revision:0}),{code:'STALE'})
  assert.equal(f.jobs.length,1)
  const first=f.approve(ready)
  await assert.rejects(f.approve(ready),{code:'BUSY'})
  const result=await f.wait(await first)
  assert.equal(result.status,'complete')
  assert.deepEqual(result.test,{ok:true,output:'fixture-check-4'})
  assert.equal(result.approved.hash,ready.plan.hash)
  assert.deepEqual(f.log.slice(6).map(x=>x.id),ids)
  assert.deepEqual(f.checks.map(x=>x.files.length),[1,2,3,3])
  assert.equal(result.changes.length,3)
  for(const file of Object.values(contributions)){
    assert.equal(await readFile(join(result.folder,file.path),'utf8'),file.content)
  }
  assert.deepEqual(await manifest(result.folder),f.rows.get(result.id).manifest)
  assert.equal(git(f.roots[0],'status','--porcelain'),before)
  assert.equal(await readFile(join(f.roots[0],path.normalize('NFD')),'utf8'),'export const minutes = 1\n')
  await assert.rejects(f.approve(ready),{code:'STALE'})
  await assert.rejects(f.approve(result),{code:'STALE'})
  assert.equal(f.jobs.length,2)
})

test('an acceptance failure routes to the approved owner, retests and retains the original approval',async t=>{
  const f=await fixture(t)
  const done=await f.wait(await f.approve(await f.wait(await f.start())))
  const payload={owner:'deepseek',hash:done.plan.hash,text:'修复界面排版',patches:[
    {path:contributions.deepseek.path,find:'42 minutes',content:'42 分钟'}]}
  await assert.rejects(f.change(done,'repair',{...payload,hash:'bad'}),{code:'STALE'})
  await assert.rejects(f.change(done,'repair',{...payload,owner:'kimi'}),{code:'INPUT'})
  f.intercept=async({id,phase,prompt},{invoke})=>{
    assert.equal(phase,'edit')
    assert.equal(id,'deepseek')
    assert.ok(prompt.includes('修复界面排版'))
    assert.deepEqual(f.log.at(-1).names,['read_file','write_file','test_project'])
    assert.doesNotMatch(prompt,/用 read_history 找回/)
    assert.match(await invoke('read_file',{path}),/只开放补丁/)
    assert.match(await invoke('read_file',{path:contributions.deepseek.path}),/42 minutes/)
    await invoke('write_file',{path:contributions.deepseek.path})
    await invoke('test_project',{})
    return true
  }
  const fixed=await f.wait(await f.change(done,'repair',payload))
  assert.equal(fixed.status,'complete')
  assert.equal(f.log.length,10)
  assert.equal(fixed.rounds.length,1)
  assert.equal(fixed.rounds[0].checks.length,2)
  assert.equal(fixed.rounds[0].rows.at(-1).feedback,payload.text)
  assert.deepEqual(fixed.approved,done.approved)
  assert.equal(await readFile(join(fixed.folder,contributions.deepseek.path),'utf8'),'<p>42 分钟</p>\n')
  assert.equal(f.checks.at(-1).files.length,3)
})


async function failSuite(f){
  f.failCheck=3
  const failed=await f.wait(await f.approve(await f.wait(await f.start())))
  assert.equal(failed.code,'TEST_FAILED')
  assert.equal(failed.rounds[0].rows.at(-1).id,'kimi')
  assert.deepEqual(failed.failureRepair,{owners:['codex','deepseek'],evidence:'fixture-check-3',remaining:2})
  return failed
}

test('an authored failing suite returns to the selected implementer with frozen tests and a host recheck',async t=>{
  const f=await fixture(t)
  const failed=await failSuite(f)
  const before=await manifest(failed.folder)
  const payload={hash:failed.plan.hash,owner:'codex',text:'修正计算'}
  await f.reopen()
  assert.deepEqual(await f.get(failed.id),failed)
  await assert.rejects(f.change(failed,'retry'),{code:'STALE'})
  await assert.rejects(f.change(failed,'repair',{...payload,owner:'kimi'}),{code:'INPUT'})
  await assert.rejects(f.change(failed,'repair',{...payload,hash:'stale'}),{code:'STALE'})
  await assert.rejects(f.change(failed,'repair',{...payload,revision:0}),{code:'STALE'})
  await assert.rejects(f.change(failed,'repair',{...payload,patches:[{path,find:'42',content:'24'}]}),{code:'INPUT'})
  assert.equal(f.log.length,9)
  f.intercept=async({id,phase,prompt},{invoke})=>{
    assert.equal(id,'codex')
    assert.equal(phase,'edit')
    assert.match(prompt,/fixture-check-3/)
    assert.match(prompt,/修正计算/)
    await invoke('write_file',{path,content:'export const minutes = 40 + 2\n'})
    await invoke('test_project',{})
    return true
  }
  const fixed=await f.wait(await f.change(failed,'repair',payload))
  assert.equal(fixed.status,'complete',fixed.code)
  assert.equal(fixed.test.output,'fixture-check-5')
  assert.equal(f.log.length,10)
  assert.deepEqual(f.checks.slice(-2).map(c=>c.files),[failed.plan.files,failed.plan.files])
  assert.deepEqual(fixed.rounds[0].rows.slice(0,-1),failed.rounds[0].rows)
  assert.equal(fixed.rounds[0].rows.at(-1).failureEvidence,'fixture-check-3')
  assert.deepEqual(fixed.approved,failed.approved)
  assert.equal(fixed.failureRepair,undefined)
  const after=await manifest(failed.folder)
  assert.deepEqual(Object.keys(after).filter(k=>after[k]!==before[k]),[path])
})

test('host recheck failure retains the last diagnostic and only two directed attempts are allowed',async t=>{
  const f=await fixture(t)
  const failed=await failSuite(f)
  const payload={hash:failed.plan.hash,owner:'deepseek',text:'核对视图'}
  f.failCheck=5
  const first=await f.wait(await f.change(failed,'repair',payload))
  assert.equal(first.status,'failed')
  assert.equal(first.test.ok,false)
  assert.deepEqual(first.failureRepair,{owners:['codex','deepseek'],remaining:1,evidence:'fixture-check-5'})
  await f.reopen()
  await assert.rejects(f.change(first,'retry'),{code:'STALE'})
  f.failCheck=6
  const second=await f.wait(await f.change(first,'repair',{...payload,owner:'codex'}))
  assert.equal(second.status,'failed')
  assert.equal(second.failureRepair,null)
  assert.equal(second.failureRepairExhausted,true)
  assert.equal(second.failureRepairLocked,true)
  assert.deepEqual(second.rounds[0].rows.slice(-2).map(r=>[r.id,r.failureAttempt,r.failureEvidence]),
    [['deepseek',1,'fixture-check-3'],['codex',2,'fixture-check-5']])
  await f.reopen()
  await assert.rejects(f.change(second,'retry'),{code:'STALE'})
  await assert.rejects(f.change(second,'repair',payload),{code:'STALE'})
  assert.equal(f.jobs.length,4)
  assert.equal(f.log.length,11)
  assert.equal(f.checks.length,6)
})

test('directed repair requires the original vote, approval, writes, actual failure output and unchanged copy',async t=>{
  const f=await fixture(t)
  const failed=await failSuite(f)
  const payload={hash:failed.plan.hash,owner:'codex',text:'检查实现'}
  const intact=structuredClone(f.rows.get(failed.id))
  for(const invalidate of [
    r=>{r.approved=null},
    r=>{r.rounds[0].rows.find(x=>x.phase==='vote').agree=false},
    r=>{r.rounds[0].rows.find(x=>x.phase==='edit').state='failed'},
    r=>{r.rounds[0].rows.at(-1).tools[0].sha='wrong'},
    r=>{r.rounds[0].rows.at(-1).tools.at(-1).output=''},
    r=>{r.rounds[0].rows.at(-1).tools.pop()},
  ]){
    const record=structuredClone(intact)
    invalidate(record)
    f.rows.set(failed.id,record)
    await f.reopen()
    assert.ok(!(await f.get(failed.id)).failureRepair)
    await assert.rejects(f.change(failed,'repair',payload),{code:'STALE'})
  }
  f.rows.set(failed.id,intact)
  await f.reopen()
  await writeFile(join(failed.folder,contributions.kimi.path),'weakened')
  await assert.rejects(f.change(failed,'repair',payload),{code:'CHANGED'})
  assert.equal(f.jobs.length,2)
})

test('the selected author cannot rewrite failing tests, including after restart',async t=>{
  const f=await fixture(t)
  const failed=await failSuite(f)
  const before=await manifest(failed.folder)
  f.intercept=async(_, {invoke})=>{
    await invoke('write_file',{path:contributions.kimi.path,content:'weakened'}).catch(()=>{})
    return true
  }
  const stopped=await f.wait(await f.change(failed,'repair',{owner:'codex',hash:failed.plan.hash,text:'检查失败'}))
  assert.equal(stopped.code,'TOOL_DENIED')
  assert.deepEqual(await manifest(failed.folder),before)
  await f.reopen()
  await assert.rejects(f.change(stopped,'retry'),{code:'STALE'})
  assert.equal(f.log.length,10)
})

test('routing hints require one exact approved implementation owner and ignore embedded filenames',async t=>{
  const f=await fixture(t)
  const failed=await failSuite(f)
  for(const [output,expected] of [
    ['not ok 1 - '+path,'codex'],
    ['error: ./'+path+':42:9','codex'],
    [contributions.deepseek.path+' '+contributions.kimi.path,'deepseek'],
    ['other-'+path,undefined],
    ['src/'+path,undefined],
    [path+'.map',undefined],
    [contributions.kimi.path,undefined],
    [path+' '+contributions.deepseek.path,undefined],
  ]){
    f.rows.get(failed.id).rounds[0].rows.at(-1).tools.at(-1).output=output
    await f.reopen()
    assert.equal((await f.get(failed.id)).failureRepair.suggestedOwner,expected,output)
  }
})

test('real sandbox rejects a wrong implementation, then verifies the unchanged suite after directed repair',{
  skip:process.platform!=='darwin'||process.arch!=='arm64',
},async t=>{
  const f=await fixture(t,false,{realChecks:true})
  const ready=await f.wait(await f.start())
  f.intercept=async({id},{invoke})=>{
    if(id==='codex'){
      await invoke('write_file',{path,content:'export const minutes = 41\n'})
    }else if(id==='kimi'){
      const content='import test from "node:test"\nimport assert from "node:assert/strict"\n'+
        'import {minutes} from "../'+path+'"\ntest("'+path+'",()=>assert.equal(minutes,42))\n'
      await invoke('write_file',{path:contributions.kimi.path,content})
    }else return
    await invoke('test_project',{})
    return true
  }
  const failed=await f.wait(await f.approve(ready))
  assert.equal(failed.code,'TEST_FAILED')
  assert.match(failed.failureRepair.evidence,/not ok 1/)
  assert.equal(failed.failureRepair.suggestedOwner,'codex')
  const previous=await manifest(failed.folder)
  f.intercept=null
  const repaired=await f.wait(await f.change(failed,'repair',{
    owner:failed.failureRepair.suggestedOwner,hash:failed.plan.hash,text:'核对约定时长'}))
  assert.equal(repaired.status,'complete',repaired.code)
  assert.match(repaired.test.output,/node:test 共 1 项通过/)
  const now=await manifest(failed.folder)
  assert.deepEqual(Object.keys(now).filter(file=>now[file]!==previous[file]),[path])
})

test('a recorded veto survives the same voter disconnecting before the final answer',async t=>{
  const f=await fixture(t)
  f.intercept=async({phase,id},{invoke})=>{
    if(phase==='vote'&&id==='kimi'){
      await invoke('vote',{agree:false,reason:'scope needs revision'})
      throw Object.assign(Error(),{code:'NETWORK'})
    }
  }
  const result=await f.wait(await f.start())
  assert.equal(result.status,'disputed')
  await assert.rejects(f.approve(result),{code:'STALE'})
  await assert.rejects(f.change(result,'retry'),{code:'STALE'})
  assert.equal(f.log.length,6)
})

const objection='用户可能把未标单位的值理解为秒。'
const clarification='在结果后展示分钟单位。'
async function dispute(f,p){
  f.intercept=async({phase,id},{invoke})=>{
    if(phase!=='vote'||id!=='deepseek')return
    await invoke('vote',{agree:false,reason:objection})
    return true
  }
  const run=await f.wait(await f.start(p))
  f.intercept=null
  assert.equal(run.status,'disputed')
  assert.equal(run.canAmend,true)
  return run
}
function amend(f,run,payload={}){
  return f.change(run,'amend',{hash:run.plan.hash,text:clarification,...payload})
}

test('amend reuses all three original studies, appends only acceptance, then requires new votes and approval',async t=>{
  const f=await fixture(t)
  const original=await dispute(f)
  const before=await manifest(original.folder)
  await f.reopen()
  const renewed=await f.wait(await amend(f,original))
  assert.equal(renewed.status,'ready',renewed.code)
  assert.notEqual(renewed.canAmend,true)
  assert.equal(renewed.approved,null)
  assert.equal(renewed.rounds.length,2)
  assert.deepEqual(renewed.rounds[0],original.rounds[0])
  const round=renewed.rounds[1]
  assert.equal(round.studyRound,1)
  assert.notEqual(renewed.plan.hash,original.plan.hash)
  assert.deepEqual(renewed.plan,{...original.plan,hash:renewed.plan.hash,
    acceptance:[...original.plan.acceptance,clarification]})
  assert.deepEqual(round.plan,renewed.plan)
  const votes=round.rows.filter(r=>r.phase==='vote')
  assert.deepEqual(votes.map(r=>r.id),ids)
  assert.ok(votes.every(r=>r.state==='returned'&&r.hash===renewed.plan.hash&&r.agree===true))
  assert.deepEqual(f.log.slice(6).map(r=>[r.phase,r.id]),ids.map(id=>['vote',id]))
  for(const entry of f.log.slice(6)){
    for(const id of ids)assert.ok(entry.prompt.includes('study-'+id))
    assert.ok(entry.prompt.includes(objection))
    assert.ok(entry.prompt.includes(clarification))
    assert.ok(entry.prompt.includes(renewed.plan.hash))
    assert.ok(!entry.names.includes('write_file')&&!entry.names.includes('propose'))
  }
  assert.equal(f.topics.length,3)
  assert.deepEqual(await manifest(renewed.folder),before)
  await assert.rejects(f.approve(renewed,original.plan.hash),{code:'STALE'})
  await assert.rejects(amend(f,renewed),{code:'STALE'})
  assert.equal(f.log.length,9)
  await f.reopen()
  const done=await f.wait(await f.approve(renewed))
  assert.equal(done.status,'complete',done.code)
  assert.equal(done.approved.hash,renewed.plan.hash)
  assert.deepEqual(f.log.slice(9).map(r=>[r.phase,r.id]),ids.map(id=>['edit',id]))
  assert.deepEqual(done.rounds[0],original.rounds[0])
})

test('amend shortens three vote prompts while retaining vetoes and paged access to omitted evidence',async t=>{
  const f=await fixture(t)
  const initial='原始目标'.repeat(330)+'，仍需离线使用。'
  const request='补充时长展示'
  const first=await f.wait(await f.start(undefined,initial))
  const reason='逐项核对。'.repeat(60)+objection
  const counterexample='反例：切换单位后零值消失'
  f.intercept=async({phase,id},{invoke},answer)=>{
    if(phase==='study')answer.text=id+'调查。'+'数据'.repeat(1800)+counterexample+id+'结果'.repeat(400)
    if(phase==='vote'&&id!=='codex'){
      await invoke('vote',{agree:false,reason:id+reason})
      return true
    }
  }
  const disputed=await f.wait(await f.change(first,'continue',{text:request}))
  const again=await f.wait(await amend(f,disputed))
  f.intercept=async(entry,{invoke})=>{
    const data=JSON.parse(entry.prompt.slice(entry.prompt.indexOf('\n')+1))
    entry.data=data
    const ref=data.studies.find(s=>s.ref?.member==='kimi')?.ref
    if(entry.id==='codex'&&ref){
      const page=await invoke('read_history',ref)
      const offset=Number(/续读 offset=(\d+)/.exec(page)?.[1])
      entry.evidence=await invoke('read_history',{...ref,offset})
    }
  }
  const renewed=await f.wait(await amend(f,again,{text:'零值仍需展示'}))
  assert.equal(renewed.status,'ready',renewed.code)
  assert.equal(renewed.approved,null)
  const votes=f.log.slice(-3)
  const bytes=votes.reduce((sum,x)=>sum+Buffer.byteLength(x.prompt),0)
  // Measured with the same fixture before compacting amended vote prompts.
  // Only count the three initial prompt strings, excluding tool traffic.
  const before=59219
  t.diagnostic('Three amended vote prompts, UTF-8 bytes = '+before+' → '+bytes)
  assert.ok(bytes<before)
  for(const {data,prompt,phase} of votes){
    assert.equal(phase,'vote')
    assert.equal(data.initial,initial)
    assert.equal(data.request,request)
    assert.deepEqual(data.plan,renewed.plan)
    assert.deepEqual(data.lastReview,['deepseek','kimi'].map(id=>[id,false,id+reason]))
    assert.deepEqual(data.studies.map(x=>x.ref),ids.map(member=>({round:2,member})))
    for(const {ref,excerpt} of data.studies)assert.ok(excerpt.startsWith(ref.member+'调查。'))
    assert.ok(!prompt.includes(counterexample))
    assert.doesNotMatch(prompt,/有旧轮次时用 read_history/)
  }
  assert.ok(votes[0].evidence.includes(counterexample+'kimi'))
})

test('amend drops optional excerpts before overflowing, never silently truncates the contract',()=>{
  const initial='原'.repeat(3800),goal='"'.repeat(11000)
  const reason='疑'.repeat(1000)
  const rows=ids.flatMap(id=>[
    {id,phase:'study',state:'returned',text:'证'.repeat(500)},
    {id,phase:'vote',state:'returned',agree:false,reason},
  ])
  const plan={goal:'展示时长',acceptance:ids.map(id=>id+'项'.repeat(500))}
  const run={goal,plan,rounds:[{goal:initial},{goal,rows},{goal,studyRound:2}]}
  const row={id:'codex',phase:'vote'}
  const prompt=instructions(run,row)
  const data=JSON.parse(prompt.slice(prompt.indexOf('\n')+1))
  assert.ok(Buffer.byteLength(prompt)<=49152)
  assert.deepEqual(data.studies,ids.map(member=>({ref:{round:2,member}})))
  assert.deepEqual(data.lastReview,ids.map(id=>[id,false,reason]))
  assert.equal(data.initial,initial)
  assert.equal(data.request,goal)
  assert.deepEqual(data.plan,plan)
  run.rounds[0].goal='"'.repeat(11000)
  assert.throws(()=>instructions(run,row),{code:'LIMIT'})
})

test('amend rejects stale references and unsafe or oversized acceptance before dispatch',async t=>{
  const f=await fixture(t)
  const disputed=await dispute(f)
  await assert.rejects(amend(f,disputed,{hash:'stale'}),{code:'STALE'})
  await assert.rejects(amend(f,disputed,{revision:0}),{code:'STALE'})
  for(const text of [null,{},'', '   ','字'.repeat(651)])
    await assert.rejects(amend(f,disputed,{text}),{code:'INPUT'})
  await assert.rejects(amend(f,disputed,{text:'token: synthetic-demo'}),{code:'SENSITIVE'})
  await assert.rejects(amend(f,disputed,{text:'  '+disputed.plan.acceptance[0]+'  '}),{code:'INPUT'})
  await assert.rejects(amend(f,disputed,{files:['new.mjs']}),{code:'INPUT'})
  await assert.rejects(amend(f,disputed,{owners:{[path]:'kimi'}}),{code:'INPUT'})
  assert.deepEqual(await f.get(disputed.id),disputed)
  assert.equal(f.log.length,6)
  const limit='验'.repeat(650)
  const revised=await f.wait(await amend(f,disputed,{text:limit}))
  assert.equal(revised.status,'ready')
  assert.equal(revised.plan.acceptance.at(-1),limit)
  assert.equal(f.log.length,9)
})

test('amend refuses incomplete votes or a changed plan, copy, or Git HEAD',async t=>{
  const f=await fixture(t,true)
  const first=await dispute(f,f.catalog[0])
  const other=await dispute(f,f.catalog[1])
  const saved=structuredClone(f.rows.get(first.id))
  for(const invalidate of [
    r=>{r.rounds[0].rows=r.rounds[0].rows.filter(row=>row.phase!=='vote'||row.id!=='kimi')},
    r=>{r.rounds[0].rows.find(row=>row.phase==='vote'&&row.id==='codex').hash='different'},
    r=>{delete r.rounds[0].rows.find(row=>row.phase==='vote'&&row.id==='kimi').agree},
    r=>{r.rounds[0].rows.find(row=>row.phase==='study'&&row.id==='codex').text=''},
    r=>{r.plan.owners[path]='deepseek'},
  ]){
    const stale=structuredClone(saved)
    invalidate(stale)
    f.rows.set(first.id,stale)
    await f.reopen()
    assert.notEqual((await f.get(first.id)).canAmend,true)
    await assert.rejects(amend(f,first),{code:'STALE'})
  }
  f.rows.set(first.id,saved)
  await f.reopen()
  git(f.roots[0],'add','README.md')
  git(f.roots[0],'commit','-qm','newer')
  await assert.rejects(amend(f,first),{code:'CHANGED'})
  await writeFile(join(other.folder,path),'changed')
  await assert.rejects(amend(f,other),{code:'CHANGED'})
  assert.equal(f.jobs.length,2)
  assert.equal(f.log.length,12)
})

test('amend never borrows a prior yes vote when a new voter is missing, including after restart',async t=>{
  const f=await fixture(t)
  const first=await dispute(f)
  f.intercept=async({id,phase})=>phase==='vote'&&id==='kimi'
  const blocked=await f.wait(await amend(f,first))
  assert.equal(blocked.status,'failed')
  assert.equal(blocked.code,'NO_VOTE')
  assert.notEqual(blocked.canAmend,true)
  await assert.rejects(f.approve(blocked),{code:'STALE'})
  await assert.rejects(amend(f,blocked),{code:'STALE'})
  await f.reopen()
  f.intercept=null
  f.dissent='kimi'
  const retried=await f.wait(await f.change(blocked,'retry'))
  assert.equal(retried.status,'disputed')
  assert.deepEqual(f.log.slice(9).map(r=>[r.phase,r.id]),[['vote','kimi']])
  assert.equal(retried.rounds[1].studyRound,1)
  assert.equal(retried.rounds[1].rows.at(-1).agree,false)
  assert.equal(retried.plan.hash,blocked.plan.hash)
  await assert.rejects(f.approve(retried),{code:'STALE'})
  assert.equal(f.checks.length,0)
})

test('new paths cannot collide with a differently cased existing directory',async t=>{
  const f=await fixture(t)
  f.intercept=async({phase,id},{invoke})=>{
    if(phase!=='study'||id!=='codex')return
    await invoke('read_file',{path})
    const draft=structuredClone(proposal)
    draft.assignments[0].path='SRC/new.mjs'
    await invoke('propose',draft)
    return true
  }
  const result=await f.wait(await f.start())
  assert.equal(result.code,'NO_PLAN')
  assert.equal(result.plan,null)
})

test('new round reuses previous work without running old test files before the test author',async t=>{
  const f=await fixture(t)
  const first=await f.wait(await f.start())
  const done=await f.wait(await f.approve(first))
  const second=await f.wait(await f.change(done,'continue',{text:'迭代原逻辑'}))
  const final=await f.wait(await f.approve(second))
  assert.equal(final.status,'complete')
  assert.deepEqual(f.checks.map(x=>x.files.length),[1,2,3,3,1,2,3,3])
})


test('restart leaves retired project records untouched and inaccessible to general project actions',async t=>{
  const f=await fixture(t)
  const current=await f.wait(await f.start())
  const retired={
    schema:1,id:'8946346b-5113-4e13-bcda-672997be88c3',status:'editing',revision:7,
    mode:'studio',strategy:'ensemble',title:'archived job',
    rounds:[{rows:[{state:'waiting'}]}],ensemble:{stage:'working'}
  }
  const before=structuredClone(retired)
  f.rows.set(retired.id,retired)
  await f.reopen()
  assert.deepEqual((await f.ask({action:'list'})).runs.map(x=>x.id),[current.id])
  for(const action of ['get','stop','continue','retry','approve','repair']){
    await assert.rejects(f.change(retired,action),{code:'MISSING'})
  }
  for(const action of ['studio','studioRound','playStudio','continueEnsemble','polish']){
    await assert.rejects(f.change(current,action),{code:'INPUT'})
  }
  const {id:project,head}=f.catalog[0]
  for(const extra of [{mode:'studio'},{id:retired.id}]){
    await assert.rejects(f.ask({action:'start',project,head,text:'test',...extra}),{code:'INPUT'})
  }
  assert.deepEqual(f.rows.get(retired.id),before)
  assert.equal(f.jobs.length,1)
  assert.equal((await f.wait(await f.approve(current))).status,'complete')
})

test('project switching and restart keep histories independent, continuation needs a fresh approval',async t=>{
  const f=await fixture(t,true)
  const [one,two]=f.catalog
  const a=await f.wait(await f.start(one,'项目甲的需求'))
  const b=await f.wait(await f.start(two,'项目乙的需求'))
  assert.notEqual(a.folder,b.folder)
  assert.notEqual(a.plan.hash,b.plan.hash)
  assert.equal((await f.ask({action:'list'})).runs.length,2)
  assert.equal(await readFile(join(a.folder,path),'utf8'),'export const minutes = 1\n')
  assert.equal(await readFile(join(b.folder,path),'utf8'),'export const minutes = 2\n')
  await f.reopen()
  assert.equal(f.jobs.length,2)
  await assert.rejects(f.approve(b,a.plan.hash),{code:'STALE'})
  const done=await f.wait(await f.approve(a))
  const count=f.log.length
  const next=await f.wait(await f.change(done,'continue',{text:'项目甲改成 43 分钟'}))
  assert.equal(next.rounds.length,2)
  assert.deepEqual(next.rounds[0],done.rounds[0])
  assert.equal(next.approved,null)
  assert.notEqual(next.plan.hash,done.plan.hash)
  assert.equal(next.status,'ready')
  for(const entry of f.log.slice(count,count+3)){
    assert.match(entry.history,/项目甲的需求/)
    assert.ok(entry.history.includes(done.plan.hash))
    assert.match(entry.source,/minutes = 42/)
    assert.doesNotMatch(entry.history+entry.prompt,/项目乙的需求/)
  }
  await assert.rejects(f.approve(next,done.plan.hash),{code:'STALE'})
  assert.deepEqual(await f.get(b.id),b)
})

test('source HEAD and staged file changes block stale approvals before any paid execution',async t=>{
  const f=await fixture(t,true)
  const [one,two]=f.catalog
  const ready=await f.wait(await f.start(one))
  git(f.roots[0],'add','README.md')
  git(f.roots[0],'commit','-qm','newer')
  await assert.rejects(f.start(one),{code:'CHANGED'})
  await assert.rejects(f.approve(ready),{code:'CHANGED'})
  const copy=await f.wait(await f.start(two))
  await writeFile(join(copy.folder,path),'different')
  await assert.rejects(f.approve(copy),{code:'CHANGED'})
  await assert.rejects(f.change(copy,'continue',{text:'追加需求'}),{code:'CHANGED'})
  assert.equal(f.jobs.length,2)
  assert.equal(f.checks.length,0)
})

test('withdrawing a root or changing a stored owner invalidates an otherwise unanimous approval',async t=>{
  const f=await fixture(t,true)
  const ready=await f.wait(await f.start())
  const [root]=f.roots.splice(0,1)
  await assert.rejects(f.approve(ready),{code:'CHANGED'})
  f.roots.unshift(root)
  const record=f.rows.get(ready.id)
  record.plan.owners[path]='deepseek'
  await f.reopen()
  await assert.rejects(f.approve(ready),{code:'STALE'})
  assert.equal(f.jobs.length,1)
  assert.equal(f.checks.length,0)
})

test('rejection, missing evidence, missing vote or missing proposal cannot grant edit authority',async t=>{
  const f=await fixture(t)
  f.dissent='kimi'
  const disputed=await f.wait(await f.start())
  assert.equal(disputed.status,'disputed')
  await assert.rejects(f.approve(disputed),{code:'STALE'})
  await assert.rejects(f.change(disputed,'retry'),{code:'STALE'})
  f.dissent=null
  for(const [which,code] of [['study','NO_EVIDENCE'],['vote','NO_VOTE'],['proposal','NO_PLAN']]){
    f.intercept=async({id,phase},{invoke})=>{
      if(which==='proposal'&&phase==='study'&&id==='codex'){
        await invoke('read_file',{path})
        await invoke('research',{topic:'时间管理'})
        return true
      }
      return phase===which&&id==='kimi'
    }
    const failed=await f.wait(await f.start())
    assert.equal(failed.status,'failed')
    assert.equal(failed.code,code)
    assert.equal(failed.approved,null)
  }
  assert.equal(f.checks.length,0)
  assert.equal(f.log.filter(x=>x.phase==='edit').length,0)
})

test('a failed voter cannot turn another reviewer’s objection into approval on retry',async t=>{
  const f=await fixture(t)
  f.dissent='kimi'
  f.intercept=async({phase,id})=>phase==='vote'&&id==='deepseek'
  const failed=await f.wait(await f.start())
  assert.equal(failed.code,'NO_VOTE')
  f.dissent=null
  f.intercept=null
  const resumed=await f.wait(await f.change(failed,'retry'))
  assert.equal(resumed.status,'disputed')
  assert.deepEqual(f.log.slice(6).map(r=>[r.phase,r.id]),[['vote','deepseek']])
  assert.ok(resumed.rounds[0].rows.some(r=>r.code==='NO_VOTE'))
  assert.ok(resumed.rounds[0].rows.some(r=>r.id==='kimi'&&r.agree===false&&r.hash===resumed.plan.hash))
  await assert.rejects(f.approve(resumed),{code:'STALE'})
  assert.equal(f.checks.length,0)
})

test('repeated amendments keep their own study round and cannot grow past twelve criteria',async t=>{
  const f=await fixture(t)
  const original=await f.wait(await f.start())
  f.dissent='deepseek'
  f.intercept=async({phase,id},{invoke})=>{
    if(phase!=='study'||id!=='codex')return
    await invoke('read_file',{path})
    const draft=structuredClone(proposal)
    draft.acceptance=Array.from({length:10},(_,i)=>'验收要求 '+i)
    await invoke('propose',draft)
    return true
  }
  const next=await f.wait(await f.change(original,'continue',{text:'补全首页要显示的内容'}))
  f.intercept=null
  assert.equal(next.canAmend,true)
  const revised=await f.wait(await amend(f,next))
  assert.equal(revised.status,'disputed')
  assert.equal(revised.rounds.at(-1).studyRound,2)
  assert.equal(revised.canAmend,true)
  await f.reopen()
  await assert.rejects(amend(f,revised,{hash:next.plan.hash}),{code:'STALE'})
  const full=await f.wait(await amend(f,revised,{text:'分'}))
  assert.equal(full.status,'disputed')
  assert.equal(full.rounds.at(-1).studyRound,2)
  assert.deepEqual(full.plan.acceptance,[...next.plan.acceptance,clarification,'分'])
  assert.notEqual(full.canAmend,true)
  await assert.rejects(amend(f,full,{text:'第十三项'}),{code:'STALE'})
  assert.equal(f.log.filter(r=>r.phase==='study').length,6)
  assert.equal(f.log.filter(r=>r.phase==='vote').length,12)
  assert.equal(f.jobs.length,4)
})

test('forbidden study and wrong-owner writes fail closed even when the model suppresses the error',async t=>{
  const f=await fixture(t)
  f.intercept=async({phase,id},{invoke})=>{
    if(id==='codex' && (phase==='study'||phase==='edit')){
      await invoke('write_file',{...contributions.kimi}).catch(()=>{})
      return true
    }
  }
  const blocked=await f.wait(await f.start())
  assert.equal(blocked.status,'failed')
  assert.equal(blocked.code,'TOOL_DENIED')
  f.intercept=null
  const ready=await f.wait(await f.start())
  const before=await manifest(ready.folder)
  f.intercept=async({id,phase},{invoke})=>{
    if(phase==='edit'&&id==='codex'){
      await invoke('write_file',{...contributions.deepseek}).catch(()=>{})
      return true
    }
  }
  const wrong=await f.wait(await f.approve(ready))
  assert.equal(wrong.code,'TOOL_DENIED')
  assert.deepEqual(await manifest(wrong.folder),before)
  assert.equal(f.checks.length,0)
  assert.deepEqual(wrong.changes,[])
})

test('failed second author and failed final check retry only incomplete work and keep the previous attempt',async t=>{
  const f=await fixture(t)
  const ready=await f.wait(await f.start())
  f.failCheck=2
  const failed=await f.wait(await f.approve(ready))
  assert.equal(failed.status,'failed')
  assert.equal(failed.code,'TEST_FAILED')
  await f.reopen()
  assert.equal(f.jobs.length,2)
  assert.equal(f.log.length,8)
  f.failCheck=5
  const blocked=await f.wait(await f.change(failed,'retry'))
  assert.equal(blocked.code,'TEST_FAILED')
  assert.deepEqual(f.log.filter(r=>r.phase==='edit').map(r=>r.id),['codex','deepseek','deepseek','kimi'])
  const done=await f.wait(await f.change(blocked,'retry'))
  assert.equal(done.status,'complete')
  assert.equal(done.test.output,'fixture-check-6')
  assert.equal(f.log.length,10)
  assert.match(JSON.stringify(done.rounds[0]),/fixture-check-2/)
  assert.equal(done.changes.length,3)
  assert.ok(done.rounds[0].rows.some(r=>r.id==='deepseek'&&r.state==='failed'&&r.code==='TEST_FAILED'))
})

test('restart marks unfinished work uncertain, then a manual retry keeps already returned studies',async t=>{
  const f=await fixture(t)
  const ready=await f.wait(await f.start())
  const saved=f.rows.get(ready.id)
  saved.status='studying'
  saved.plan=null
  saved.rounds[0]={goal:saved.goal,started:0,rows:saved.rounds[0].rows.slice(0,3)}
  saved.rounds[0].rows[2]={phase:'study',id:'kimi',state:'waiting',tools:[]}
  await f.reopen()
  const interrupted=await f.get(ready.id)
  assert.equal(interrupted.status,'interrupted')
  assert.equal(interrupted.rounds[0].rows[2].code,'UNCERTAIN')
  assert.equal(f.jobs.length,1)
  const resumed=await f.wait(await f.change(interrupted,'retry'))
  assert.equal(resumed.status,'ready')
  assert.deepEqual(f.log.slice(6).map(r=>[r.phase,r.id]),[['study','kimi'],...ids.map(id=>['vote',id])])
  assert.match(JSON.stringify(resumed.rounds[0]),/UNCERTAIN/)
  await assert.rejects(f.change(interrupted,'retry'),{code:'STALE'})
})

test('only the active project may be stopped, cancellation never dispatches a vote',async t=>{
  const f=await fixture(t)
  f.occupied=true
  await assert.rejects(f.start(),{code:'BUSY'})
  f.occupied=false
  await assert.rejects(f.start({...f.catalog[0],id:'unknown'}),{code:'MISSING'})
  await assert.rejects(f.start(f.catalog[0],'token: synthetic-demo'),{code:'SENSITIVE'})
  const entered=Promise.withResolvers()
  f.intercept=async(_, {signal})=>{
    entered.resolve()
    await new Promise(resolve=>signal.addEventListener('abort',resolve,{once:true}))
    return true
  }
  const current=await f.start()
  await entered.promise
  await assert.rejects(f.start(),{code:'BUSY'})
  await f.ask({action:'stop',id:current.id})
  const stopped=await f.wait(current)
  assert.equal(stopped.status,'stopped')
  assert.equal(stopped.code,'CANCELLED')
  assert.ok(stopped.rounds[0].rows.every(x=>x.state==='failed'))
  assert.ok(f.log.every(x=>x.phase==='study'))
  f.intercept=null
  const done=await f.wait(await f.change(stopped,'retry'))
  assert.equal(done.status,'ready')
})
