// Synthetic model responses and local in-memory jobs. Red/green checks use
// the real host sandbox against a disposable Git repository, without network.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdir,mkdtemp,readFile,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {setImmediate as tick} from 'node:timers/promises'
import test from 'node:test'
import {createProjects} from './projects.mjs'
import {runChecks} from './project-tests.mjs'

const broken='export const add=(a,b)=>a-b\nexport const twice=n=>n\n'
const fixed=['export const add=(a,b)=>a+b','export const twice=n=>n*2']
const goals=['修复 add 的加法','修复 twice 的翻倍']
const suite=(name,call,value)=>'import test from "node:test"\nimport assert from "node:assert/strict"\n'+
  'import {'+name+'} from "./lib.js"\ntest("'+name+'",()=>assert.equal('+call+','+value+'))\n'
const tests={kimi:suite('add','add(4,3)',7),codex:suite('twice','twice(4)',8)}
const first='maoe-1.test.mjs',second='maoe-2.test.mjs'
const edit=(line,path='lib.js')=>({path,start:line,end:line,content:fixed[line-1]})
const source=(folder,file)=>readFile(join(folder,file),'utf8')
const isolated={skip:process.platform!=='darwin'||process.arch!=='arm64'}

function git(cwd,...args){
  return execFileSync('/usr/bin/git',[
    '-c','core.hooksPath=/dev/null','-c','user.name=Example','-c','user.email=test@example.invalid',
    '-c','commit.gpgSign=false',...args,
  ],{cwd,encoding:'utf8',env:{PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1'}})
}

async function fixture(t){
  const base=await mkdtemp(join(tmpdir(),'maoe-maintenance-'))
  const repo=join(base,'example')
  const records=new Map(),jobs=[],calls=[],checks=[]
  const f={repo,records,jobs,calls,checks}
  t.after(async()=>{await f.api?.close();await rm(base,{recursive:true,force:true})})
  await mkdir(repo)
  git(repo,'init','-q')
  await writeFile(join(repo,'lib.js'),broken)
  await writeFile(join(repo,'other.mjs'),'export const untouched=456\n')
  await writeFile(join(repo,'README.md'),'Sample\n')
  git(repo,'add','.')
  git(repo,'commit','-qm','original')
  await writeFile(join(repo,'lib.js'),'// unsaved local changes\n')
  await writeFile(join(repo,'new.js'),'// untracked\n')
  const store={
    async keys(){return [...records.keys()]},
    async read(id){return structuredClone(records.get(id))},
    async write(id,value){records.set(id,structuredClone(value))},
    start(title,work){
      const controller=new AbortController()
      const job={id:String(jobs.length),controller,done:Promise.resolve().then(()=>work(controller.signal))}
      jobs.push(job)
      return job
    },
    stop(id){jobs.find(job=>job.id===id)?.controller.abort()},
  }
  const engine={
    profiles:['codex','deepseek','kimi'].map(id=>({id,model:'offline-'+id,ready:true})),
    async project(id,options){
      const {prompt,tools,invoke}=options
      calls.push({id,prompt,tools:tools.map(t=>t.name)})
      const reply={text:'已提交',model:'offline-'+id,input:30,output:12}
      if(await f.intercept?.(id,options))return reply
      const line=calls.filter(c=>c.id==='deepseek').length
      await invoke('write_file',id==='deepseek'?{edits:[edit(line)]}:{content:tests[id]})
      return reply
    },
  }
  f.reopen=async()=>{
    await f.api?.close()
    f.api=await createProjects({store,engine,dir:join(base,'copies'),roots:[repo],
      async checks(dir,paths,signal,options){
        checks.push([...paths])
        return runChecks(dir,paths,signal,options)
      }})
    f.ask=f.api.request
  }
  await f.reopen()
  const [p]=(await f.ask({action:'list'})).projects
  f.start=overrides=>f.ask({action:'maintain',project:p.id,head:p.head,files:['lib.js'],goals,confirm:true,...overrides})
  f.get=id=>f.ask({action:'get',id})
  f.wait=async({id})=>{
    await jobs.at(-1).done.catch(()=>{})
    await tick()
    assert.equal(f.api.busy(),false)
    return f.get(id)
  }
  return f
}

test('maintenance requires explicit consent, a known revision, two goals and committed JS paths',async t=>{
  const f=await fixture(t)
  for(const overrides of [
    {confirm:false},{confirm:undefined},{confirm:'yes'},{project:'unknown'},{head:'0'.repeat(40)},
    {maxDispatch:1},{maxDispatch:6},{maxDispatch:'4'},{goals:['同一项','同一项']},
    {goals:goals.slice(0,1)},{goals:[...goals,'三']},{goals:[' ',goals[1]]},
    {files:[]},{files:['../lib.js']},{files:['README.md']},{files:['lib.js','lib.js']},
    {files:['a.js','b.js','c.js','d.js','e.js']},{files:['new.js']},
  ])await assert.rejects(f.start(overrides),JSON.stringify(overrides))
  assert.equal(f.jobs.length,0)
  assert.equal(f.calls.length,0)
})

test('maintenance checks the approved commit again before accepting a test submission',async t=>{
  const f=await fixture(t)
  f.intercept=async id=>{
    if(id==='kimi')git(f.repo,'commit','--allow-empty','-qm','changed after authorization')
  }
  const run=await f.wait(await f.start())
  assert.equal(run.status,'failed')
  assert.equal(run.code,'CHANGED')
  assert.equal(f.checks.length,0)
  assert.equal(f.calls.some(c=>c.id==='deepseek'),false)
  await assert.rejects(source(run.folder,first),{code:'ENOENT'})
  assert.equal(await source(run.folder,'lib.js'),broken)
})

test('maintenance demonstrates both failures and fixes under isolation, persists the result and leaves Git alone',isolated,async t=>{
  const f=await fixture(t)
  const before=git(f.repo,'status','--porcelain')
  const run=await f.wait(await f.start())
  assert.equal(run.status,'complete',JSON.stringify({code:run.code,checks:run.checks}))
  assert.equal(run.mode,'maintenance')
  assert.deepEqual(f.calls.map(c=>c.id).sort(),['codex','deepseek','deepseek','kimi'])
  for(const {id,prompt,tools} of f.calls){
    assert.deepEqual(tools,['write_file'])
    assert.doesNotMatch(prompt,/unsaved local changes|untouched=456/)
    if(id==='deepseek')assert.match(prompt,/1\|export const add/)
    else {
      const own=id==='kimi'?0:1
      assert.ok(prompt.includes(goals[own])&&!prompt.includes(goals[1-own]))
      assert.ok(prompt.includes(broken))
      assert.ok(!prompt.includes(tests[id==='kimi'?'codex':'kimi']))
    }
  }
  assert.deepEqual(run.checks.map(c=>[c.ticket,c.stage,c.ok]),[
    [1,'before',false],[2,'before',false],[1,'after',true],
    [2,'replay',false],[2,'after',true],[2,'final',true],
  ])
  assert.ok(run.checks.filter(c=>!c.ok).every(c=>c.classification==='assertion'))
  assert.match(run.checks[0].output,/not ok 1 - add/)
  assert.match(run.checks[1].output,/not ok 1 - twice/)
  assert.match(run.checks.at(-1).output,/node:test 共 2 项通过/)
  const suites=f.checks.map(files=>files.filter(s=>s.endsWith('.test.mjs')).sort())
  assert.deepEqual(suites,[[first],[second],[first],[first,second],[first,second],[first,second]])
  for(const file of [first,second]){
    const hashes=run.checks.flatMap(c=>c.hashes[file]?[c.hashes[file]]:[])
    assert.equal(new Set(hashes).size,1)
  }
  assert.deepEqual((await source(run.folder,'lib.js')).trim().split('\n'),fixed)
  assert.equal((await source(run.folder,first)).trim(),tests.kimi.trim())
  assert.equal((await source(run.folder,second)).trim(),tests.codex.trim())
  assert.ok(run.changes.some(c=>c.file==='lib.js'))
  assert.equal(await source(f.repo,'lib.js'),'// unsaved local changes\n')
  assert.equal(git(f.repo,'status','--porcelain'),before)
  assert.equal(git(f.repo,'show','HEAD:lib.js'),broken)
  await f.reopen()
  const restored=await f.get(run.id)
  assert.equal(restored.status,'complete')
  assert.deepEqual(restored.checks,run.checks)
  assert.equal((await f.ask({action:'list'})).runs.find(x=>x.id===run.id).status,'complete')
  for(const action of ['approve','continue','amend','repair','retry']){
    await assert.rejects(f.ask({action,id:run.id,revision:restored.revision,text:'继续'}))
  }
  assert.equal(f.jobs.length,1)
})

test('the implementation model cannot rewrite a frozen test or an unselected source',isolated,async t=>{
  const f=await fixture(t)
  for(const path of [first,'other.mjs']){
    let attempted=false
    f.intercept=async(id,{invoke})=>{
      if(id!=='deepseek')return
      attempted=true
      await invoke('write_file',{edits:[edit(1,path)]}).catch(()=>{})
      return true
    }
    const run=await f.wait(await f.start())
    assert.equal(attempted,true)
    assert.equal(run.status,'failed')
    assert.equal(run.code,'TOOL_DENIED')
    assert.equal((await source(run.folder,first)).trim(),tests.kimi.trim())
    assert.equal(await source(f.repo,'other.mjs'),'export const untouched=456\n')
    await assert.rejects(source(run.folder,'other.mjs'),{code:'ENOENT'})
    assert.equal(await source(run.folder,'lib.js'),broken)
  }
})

test('a broken test setup is not evidence for paying the implementation model',isolated,async t=>{
  const f=await fixture(t)
  f.intercept=async(id,{invoke})=>{
    if(id!=='kimi')return
    const content=tests.kimi.replace('assert.equal(add(4,3),7)','{throw Error("setup failed")}')
    await invoke('write_file',{content})
    return true
  }
  const run=await f.wait(await f.start())
  assert.equal(run.status,'failed')
  assert.equal(run.code,'TEST_FAILED')
  assert.match(run.checks[0].output,/setup failed/)
  assert.equal(run.checks[0].classification,null)
  assert.equal(f.calls.some(c=>c.id==='deepseek'),false)
  assert.equal(await source(run.folder,'lib.js'),broken)
})

test('green baseline examples require no implementation dispatch or source changes',isolated,async t=>{
  const f=await fixture(t)
  f.intercept=async(id,{invoke})=>{
    const content=id==='kimi'?suite('add','add(4,0)',4):suite('twice','twice(0)',0)
    await invoke('write_file',{content})
    return true
  }
  const run=await f.wait(await f.start({goals:['加零保持原值','零的两倍为零']}))
  assert.equal(run.status,'complete')
  assert.equal(f.calls.length,2)
  assert.ok(run.checks.every(c=>c.ok))
  assert.equal(run.checks.at(-1).stage,'final')
  assert.deepEqual(run.changes.map(c=>c.file).sort(),[first,second])
  assert.equal(await source(run.folder,'lib.js'),broken)
})

test('a second change regressing the first issue never completes or exceeds the repair budget',isolated,async t=>{
  const f=await fixture(t)
  let attempts=0
  f.intercept=async(id,{invoke})=>{
    if(id!=='deepseek'||++attempts===1)return
    const regression={...edit(1),content:'export const add=(a,b)=>a-b-'+attempts}
    await invoke('write_file',{edits:attempts===2?[regression,edit(2)]:[regression]})
    return true
  }
  const run=await f.wait(await f.start())
  assert.equal(run.status,'failed')
  assert.equal(run.code,'LIMIT')
  assert.equal(attempts,3)
  assert.equal(f.calls.length,5)
  assert.match(run.checks.at(-1).output,/not ok 1 - add/)
  assert.equal(run.checks.at(-1).ok,false)
  assert.ok(f.checks.at(-1).includes(first)&&f.checks.at(-1).includes(second))
})

test('an explicit lower ceiling stops before paying for any implementation',isolated,async t=>{
  const f=await fixture(t)
  const run=await f.wait(await f.start({maxDispatch:2}))
  assert.equal(run.authorization.maxDispatch,2)
  assert.equal(run.status,'failed')
  assert.equal(run.code,'LIMIT')
  assert.equal(f.calls.length,2)
  assert.equal((await source(run.folder,'lib.js')),broken)
})

test('rejected contents are never saved or sent to a different model',isolated,async t=>{
  const f=await fixture(t)
  f.intercept=async(id,{invoke})=>{
    if(id!=='kimi')return
    const bad=tests.kimi+'\nconst password="example-only"'
    assert.match(await invoke('write_file',{content:bad}),/未接受/)
    await invoke('write_file',{content:tests.kimi})
    return true
  }
  const run=await f.wait(await f.start({maxDispatch:2}))
  assert.equal(run.rounds[0].rows[0].tools[0].code,'SENSITIVE')
  assert.equal((await source(run.folder,first)).trim(),tests.kimi.trim())
  assert.ok(!JSON.stringify(run).includes('example-only'))
  assert.ok(!f.calls[1].prompt.includes('example-only'))
})

test('a successful message without a submitted test cannot count as a completed maintenance job',async t=>{
  const f=await fixture(t)
  let pending
  f.intercept=async id=>{
    if(id!=='kimi')return
    pending=structuredClone([...f.records.values()][0])
    return true
  }
  const run=await f.wait(await f.start())
  assert.equal(run.status,'failed')
  assert.equal(run.code,'NO_EDIT')
  assert.equal(f.calls.some(c=>c.id==='deepseek'),false)
  assert.equal(await source(run.folder,'lib.js'),broken)
  // Restore the actual persisted state from just before the interrupted reply.
  f.records.set(run.id,pending)
  await f.reopen()
  const recovered=await f.get(run.id)
  assert.equal(recovered.status,'interrupted')
  assert.equal(recovered.rounds[0].rows.find(r=>r.id==='kimi').code,'UNCERTAIN')
  await assert.rejects(f.ask({action:'retry',id:run.id,revision:recovered.revision}),{code:'STALE'})
  assert.equal(f.jobs.length,1)
})

test('maintenance cancellation aborts outstanding work and stays stopped after reopening',{timeout:5000},async t=>{
  const f=await fixture(t)
  const started=Promise.withResolvers()
  f.intercept=async(_,{signal})=>{
    started.resolve()
    if(!signal.aborted)await new Promise(resolve=>signal.addEventListener('abort',resolve,{once:true}))
    signal.throwIfAborted()
  }
  const req=await f.start()
  await started.promise
  assert.equal((await f.get(req.id)).status,'editing')
  await f.ask({action:'stop',id:req.id})
  const run=await f.wait(req)
  assert.equal(run.status,'stopped')
  assert.equal(await source(run.folder,'lib.js'),broken)
  await f.reopen()
  assert.equal((await f.get(req.id)).status,'stopped')
  assert.equal(f.calls.some(c=>c.id==='deepseek'),false)
})
