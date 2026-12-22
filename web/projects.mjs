import {randomUUID} from 'node:crypto'
import {mkdir} from 'node:fs/promises'
import {join} from 'node:path'
import {inventory,snapshot,manifest,maintenanceSource} from './project-files.mjs'
import {maintenanceScope,maintain} from './project-maintenance.mjs'
import {members,fail,capabilities,instructions,planHash,fingerprint} from './project-tools.mjs'
import {searchPublic} from './research-web.mjs'
import {sanitizeText} from './research-sources.mjs'

const active=x=>['studying','voting','editing'].includes(x.status)
const latest=r=>r.rounds.at(-1)
const passed=(r,phase,id)=>latest(r).rows.find(x=>x.id===id&&x.phase===phase&&x.state==='returned')
const veto=(r,id)=>latest(r).rows.some(x=>x.phase==='vote'&&(!id||x.id===id)&&x.hash===r.plan?.hash&&x.agree===false)
const unanimous=r=>!veto(r)&&r.plan?.hash&&r.plan.hash===planHash(r,r.plan)&&members.every(id=>{
  const vote=passed(r,'vote',id)
  return vote?.agree===true&&vote.hash===r.plan.hash
})
const cleanError=e=>['NETWORK','TIMEOUT','UNAVAILABLE','MISSING_KEY','AUTH','RATE_LIMIT','QUOTA','ROUTES','PROTOCOL',
  'REPEATED','USAGE_UNKNOWN',
  'TOOL_DENIED','CHANGED','LIMIT','DEPENDENCY','TEST_FAILED','NO_EVIDENCE','NO_VOTE','NO_PLAN','NO_EDIT','STORAGE'].includes(e?.code)?e.code:'PROTOCOL'
const cleanText=s=>{
  if(typeof s!=='string'||!s.trim()||Buffer.byteLength(s)>11500)fail('INPUT')
  const cleaned=sanitizeText(s.trim())
  if(cleaned!==s.trim())fail('SENSITIVE')
  return cleaned
}
const defaultChecks=async(...args)=>(await import('./project-tests.mjs')).runChecks(...args)
const clone=o=>JSON.parse(JSON.stringify(o))
// A rejected plan may gain acceptance criteria, but no new authority. A fresh
// round binds the new text to its own votes, without duplicating study receipts.
function canAmend(run){
  const r=latest(run), p=run.plan
  if(run.status!=='disputed'||run.approved||!p||p.acceptance.length>=12||
    p.hash!==planHash(run,p)||p.base!==fingerprint(run.manifest)||!veto(run))return false
  const source=run.rounds[(r.studyRound??run.rounds.length)-1]
  return members.every(id=>passed(run,'vote',id)?.hash===p.hash&&typeof passed(run,'vote',id).agree==='boolean'&&
    source?.rows.some(x=>x.id===id&&x.phase==='study'&&x.state==='returned'&&x.text))
}
const implementers=members.filter(id=>id!=='kimi')
const maxFailureRepairs=2
const lastCheck=row=>row?.tools.findLast(t=>t.name==='write_file'||t.name==='test_project')
function suggestOwner(plan,evidence){
  // Require a complete approved path token, not an embedded basename.
  const pathChars=String.raw`[\p{L}\p{M}\p{N}_./\\-]`
  const matches=new Set()
  for(const file of plan.files){
    const owner=plan.owners[file]
    if(!implementers.includes(owner))continue
    const pattern='(?<!'+pathChars+')(?:\\./)?'+RegExp.escape(file)+'(?!'+pathChars+')'
    if(new RegExp(pattern,'u').test(evidence))matches.add(owner)
  }
  return matches.size===1?[...matches][0]:undefined
}

// A completed test author's failing suite is evidence, not unfinished test
// writing. Keep that suite fixed for this round, including across restarts.
function failureState(run){
  const round=latest(run)
  const edits=round.rows.filter(row=>row.phase==='edit')
  const author=edits.findLast(row=>row.id==='kimi'&&!row.repairId)
  const check=lastCheck(author)
  const initial=author?.state==='failed'&&author.code==='TEST_FAILED'&&
    check?.name==='test_project'&&check.ok===false
  const attempt=run.repair?.attempt??0
  if(run.status==='complete'||(run.repair&&!attempt)||(!initial&&!attempt))return {}
  const locked={failureRepairLocked:true,failureRepairExhausted:attempt>=maxFailureRepairs,failureRepair:null}
  if(locked.failureRepairExhausted||run.status!=='failed'||run.code!=='TEST_FAILED'||
    !initial||!check.output?.trim()||!unanimous(run)||run.approved?.hash!==run.plan.hash||
    round.approved?.hash!==run.plan.hash||!implementers.every(id=>passed(run,'edit',id)))return locked
  if(!run.plan.files.every(file=>Object.hasOwn(run.manifest,file)&&edits.some(row=>
    row.id===run.plan.owners[file]&&row.tools.some(t=>t.name==='write_file'&&t.ok&&
      t.file===file&&t.sha===run.manifest[file]))))return locked
  const last=edits.at(-1)
  if(attempt&&last.repairId!==run.repair.id)return locked
  const failed=last.state==='returned'?run.test:lastCheck(last)
  if(failed?.ok!==false||!failed.output?.trim()||
    (last.state!=='returned'&&failed.name!=='test_project'))return locked
  const evidence=sanitizeText(failed.output).slice(0,2000)
  const suggestedOwner=suggestOwner(run.plan,evidence)
  return {...locked,failureRepair:{owners:[...implementers],remaining:maxFailureRepairs-attempt,
    evidence,...(suggestedOwner?{suggestedOwner}:{})}}
}
export async function createProjects({store,engine,dir,roots=[],picker,authorize,occupied=()=>false,web=searchPublic,checks=defaultChecks}){
  await mkdir(dir,{mode:0o700,recursive:true})
  const projectRoots=async()=>[...roots,...(picker?await picker.roots():[])]
  const records=new Map()
  let live=null,closed=false,queue=Promise.resolve()
  function save(run){
    run.updated=Date.now()
    run.revision++
    const snap=clone(run)
    const writing=queue.then(async()=>{
      await store.write(run.id,snap)
      records.set(run.id,snap)
    })
    queue=writing.catch(()=>{})
    return writing
  }
  for(const key of await store.keys()){
    const run=await store.read(key)
    if(run?.schema!==1||run.id!==key||!/^[a-f0-9-]{36}$/.test(key))fail('STORAGE')
    // This store may also hold records from external project modes. Leave
    // their state and pending calls untouched, including during recovery.
    if(run.mode!==undefined&&run.mode!=='maintenance')continue
    records.set(key,run)
    if(active(run)){
      run.status='interrupted'
      for(const row of latest(run).rows)if(row.state==='waiting')Object.assign(row,{state:'failed',code:'UNCERTAIN'})
      await save(run)
    }
  }
  const workspace=r=>join(dir,r.id)
  async function authorizeRun(run){
    if(!authorize)return
    const binding=await authorize({project:run.project,head:run.head},await projectRoots(),lease=>{live.lease=lease})
    if(!binding||run.binding&&run.binding!==binding)fail('UNBOUND')
    run.binding=binding
  }
  async function checkVersion(r){
    await live?.lease?.verify()
    const p=(await inventory(await projectRoots())).find(p=>p.id===r.project)
    if(!p||p.head!==r.head)fail('CHANGED')
  }
  async function checkCopy(r){
    if(fingerprint(await manifest(workspace(r)))!==fingerprint(r.manifest))fail('CHANGED')
  }
  async function checkWrite(r){
    if(!unanimous(r)||r.approved?.hash!==r.plan.hash||r.status!=='editing')fail('TOOL_DENIED')
    await checkVersion(r)
    await checkCopy(r)
  }
  function gate(required=members){
    if(closed)fail('OFFLINE')
    if(live||occupied())fail('BUSY')
    if(!required.every(id=>engine.profiles.some(x=>x.id===id&&x.ready)))fail('ROUTES')
  }
  async function dispatch(run,row,signal){
    const start=Date.now()
    const cap=capabilities({run,row,signal,web,checks,dir:workspace(run),save:()=>save(run),verify:()=>checkWrite(run)})
    try{
      signal.throwIfAborted()
      const result=await engine.project(row.id,{prompt:instructions(run,row),signal,deep:row.phase==='study',
        tools:cap.tools,invoke:cap.invoke}).finally(()=>cap.close())
      signal.throwIfAborted()
      Object.assign(row,{text:sanitizeText(result.text),input:result.input??null,output:result.output??null,
        model:result.model,responseModel:result.responseModel??null})
      if(!row.text.trim()||row.text.length>48000)fail('PROTOCOL')
      if(row.phase==='study'){
        if(!row.tools.some(t=>t.name==='read_file'&&t.ok&&/\.(?:[cm]?[jt]sx?|py|html|css|vue|svelte)$/.test(t.file)))fail('NO_EVIDENCE')
        if(row.id==='codex'&&!row.draft)fail('NO_PLAN')
      }
      if(row.phase==='vote'&&typeof row.agree!=='boolean')fail('NO_VOTE')
      if(row.phase==='edit'){
        const writes=latest(run).rows.filter(x=>x.phase==='edit'&&x.id===row.id)
          .flatMap(x=>x.tools).filter(t=>t.name==='write_file'&&t.ok&&t.sha===run.manifest[t.file])
        if(row.repairId){
          const actual=latest(run).rows.filter(x=>x.repairId===row.repairId)
            .flatMap(x=>x.tools).filter(t=>t.name==='write_file'&&t.ok&&t.sha===run.manifest[t.file])
          if(!actual.length||run.repair.patches?.some(p=>!actual.some(t=>t.file===p.path)))fail('NO_EDIT')
        }else if(!run.plan.files.filter(f=>run.plan.owners[f]===row.id).every(f=>writes.some(t=>t.file===f)))fail('NO_EDIT')
        const last=lastCheck(row)
        if(last?.name!=='test_project'||!last.ok)fail('TEST_FAILED')
      }
      row.state='returned'
    }catch(e){
      row.state='failed'
      row.code=signal.aborted?'UNCERTAIN':cleanError(e)
    }
    row.ms=Date.now()-start
    await save(run)
  }
  async function drive(run,signal){
    let last=latest(run)
    const phase=async(name,ids)=>{
      await live?.lease?.verify()
      signal.throwIfAborted()
      const fix=run.repair
      const rows=ids.filter(id=>fix?!last.rows.some(x=>x.repairId===fix.id&&x.state==='returned'):
        !passed(run,name,id)&&!(name==='vote'&&veto(run,id))).map(id=>({id,phase:name,state:'waiting',tools:[],
          ...(fix?{repairId:fix.id,feedback:fix.text}:{}),
          ...(fix?.attempt?{failureAttempt:fix.attempt,failureEvidence:fix.failureEvidence}:{})}))
      if(!rows.length)return
      last.rows.push(...rows)
      await save(run)
      const results=await Promise.allSettled(rows.map(row=>dispatch(run,row,signal)))
      signal.throwIfAborted()
      if(results.some(x=>x.status==='rejected'))fail('STORAGE')
      const broken=rows.find(x=>x.state!=='returned')
      if(broken)fail(broken.code)
    }
    try{
      await checkCopy(run)
      if(run.mode==='maintenance'){
        await maintain(run,{dir:workspace(run),engine,checks,signal,cleanError,save:()=>save(run),
          verify:async()=>{
            await live?.lease?.verify()
            await maintenanceSource(await projectRoots(),run)
            await checkCopy(run)
          }})
        signal.throwIfAborted()
        run.status='complete'
      }else if(run.approved){
        await checkWrite(run)
        for(const id of (run.repair?[run.repair.owner]:members))await phase('edit',[id])
        await checkWrite(run)
        const test=await checks(workspace(run),run.plan.files,signal)
        signal.throwIfAborted()
        run.test={ok:test.ok===true,output:sanitizeText(test.output).slice(0,7200)}
        if(!run.test.ok)fail('TEST_FAILED')
        await checkWrite(run)
        run.status='complete'
      }else{
        if(!last.studyRound){
          await phase('study',members)
          run.plan=passed(run,'study','codex').draft
        }
        last.plan=run.plan
        await checkCopy(run)
        if(planHash(run,run.plan)!==run.plan.hash||run.plan.base!==fingerprint(run.manifest))fail('CHANGED')
        run.status='voting'
        await phase('vote',members)
        await checkCopy(run)
        signal.throwIfAborted()
        run.status=unanimous(run)?'ready':'disputed'
      }
      await live?.lease?.verify()
    }catch(e){
      run.status=signal.aborted?'stopped':run.status==='voting'&&veto(run)&&
        members.every(id=>passed(run,'vote',id)||veto(run,id))?'disputed':'failed'
      run.code=signal.aborted?'CANCELLED':cleanError(e)
      last=latest(run)
      for(const row of last.rows)if(row.state==='waiting')Object.assign(row,{state:'failed',code:'UNCERTAIN'})
    }
    last=latest(run)
    last.status=run.status
    if(run.test){
      last.test=run.test
      ;(last.checks??=[]).push(run.test)
    }
    last.changes=clone(run.changes)
    await save(run)
    if(run.status==='failed')fail(run.code)
  }
  async function request(value){
    if(!value||typeof value!=='object'||Array.isArray(value))fail('INPUT')
    const {action,id}=value
    if(Object.hasOwn(value,'mode')||Object.hasOwn(value,'strategy'))fail('INPUT')
    if(action==='pick'){
      if(!picker||Object.keys(value).length!==1)fail('INPUT')
      if(live||occupied()||closed)fail('BUSY')
      live={}
      try{return {project:await picker.choose(roots)}}finally{live=null}
    }
    if(action==='list')return {picker:Boolean(picker),
      projects:(await inventory(await projectRoots())).map(({root,...publicProject})=>publicProject),
      runs:[...records.values()].sort((a,b)=>b.updated-a.updated).map(({id,title,project,status,updated})=>({id,title,project,status,updated})),
      profiles:engine.profiles.map(({id,model,ready})=>({id,model,ready}))}
    if(action==='start'||action==='maintain'){
      if(Object.hasOwn(value,'id'))fail('INPUT')
    }else{
      if(!['get','stop','continue','amend','approve','retry','repair'].includes(action))fail('INPUT')
      if(!records.has(id))fail('MISSING')
    }
    if(action==='get'){
      const {manifest:_,binding:__,...view}=records.get(id)
      return {...clone(view),canAmend:canAmend(records.get(id)),...failureState(records.get(id)),folder:workspace(view)}
    }
    if(action==='stop'){
      if(live?.id===id&&live.job)store.stop(live.job.id)
      return {id}
    }
    if(records.get(id)?.mode==='maintenance')fail('STALE')
    gate()
    live={id}
    try{
      let run
      if(action==='maintain'){
        const scope=maintenanceScope(value,cleanText)
        run={...scope,schema:1,id:randomUUID(),project:value.project,head:value.head,
          title:'云端修复 · '+scope.goal.slice(0,54),revision:0,
          rounds:[{goal:scope.goal,rows:[],started:Date.now()}],changes:[],checks:[],test:null}
        await authorizeRun(run)
        Object.assign(run,await maintenanceSource(await projectRoots(),run,workspace(run)))
      }else if(action==='start'){
        const goal=cleanText(value.text)
        run={project:value.project,head:value.head}
        await authorizeRun(run)
        const p=(await inventory(await projectRoots())).find(p=>p.id===value.project)
        if(!p)fail('MISSING')
        if(p.head!==value.head)fail('CHANGED')
        run={...run,schema:1,id:randomUUID(),project:p.id,name:p.name,head:p.head,title:goal.split('\n')[0].slice(0,64),
          revision:0,rounds:[]}
        run.manifest=await snapshot(p,workspace(run))
      }else{
        run=clone(records.get(id))
        if(value.revision!==run.revision||active(run))fail('STALE')
        await authorizeRun(run)
        await checkVersion(run)
        await checkCopy(run)
      }
      if(action==='maintain'){
        run.authorization={head:run.head,files:run.files,goals:run.goals,maxDispatch:run.maxDispatch,base:fingerprint(run.manifest),at:Date.now()}
      }else if(action==='start'||action==='continue'){
        run.goal=cleanText(value.text)
        run.plan=null
        run.test=null
        run.changes=[]
        run.approved=null
        run.repair=null
        run.rounds.push({goal:run.goal,rows:[],started:Date.now()})
      }else if(action==='amend'){
        if(!canAmend(run)||value.hash!==run.plan.hash)fail('STALE')
        if(Object.keys(value).some(k=>!['action','id','revision','hash','text'].includes(k)))fail('INPUT')
        const text=cleanText(value.text)
        if(text.length>650||run.plan.acceptance.includes(text))fail('INPUT')
        const studyRound=latest(run).studyRound??run.rounds.length
        const plan={...run.plan,acceptance:[...run.plan.acceptance,text]}
        if(Buffer.byteLength(JSON.stringify(plan))>14000)fail('LIMIT')
        run.rounds.push({goal:run.goal,studyRound,rows:[],started:Date.now()})
        plan.hash=planHash(run,plan)
        run.plan=plan
        latest(run).plan=plan
      }else if(action==='repair'){
        const redirect=failureState(run).failureRepair
        if((run.status!=='complete'&&!redirect)||!unanimous(run)||run.approved?.hash!==run.plan.hash||value.hash!==run.plan.hash)fail('STALE')
        if(redirect&&(!redirect.owners.includes(value.owner)||value.patches!==undefined))fail('INPUT')
        if(!members.includes(value.owner)||!run.plan.files.some(f=>run.plan.owners[f]===value.owner))fail('INPUT')
        const patches=value.patches
        if(patches!==undefined&&(!Array.isArray(patches)||!patches.length||patches.length>50||
          patches.some(p=>!p||Object.keys(p).length!==3||!run.plan.files.includes(p.path)||
            run.plan.owners[p.path]!==value.owner||typeof p.find!=='string'||!p.find||
            typeof p.content!=='string'||sanitizeText(p.find)!==p.find||sanitizeText(p.content)!==p.content)))fail('INPUT')
        run.repair={id:randomUUID(),text:cleanText(value.text),owner:value.owner,patches,
          ...(redirect?{attempt:maxFailureRepairs-redirect.remaining+1,failureEvidence:redirect.evidence}:{})}
        run.test=null
      }else if(action==='approve'){
        if(run.status!=='ready'||!unanimous(run)||value.hash!==run.plan.hash||run.plan.base!==fingerprint(run.manifest))fail('STALE')
        run.approved={hash:value.hash,revision:run.revision,at:Date.now()}
        latest(run).approved=run.approved
      }else if(!['failed','interrupted','stopped'].includes(run.status)||failureState(run).failureRepairLocked)fail('STALE')
      if(action==='retry')run.test=null
      run.status=run.approved||run.mode==='maintenance'?'editing':latest(run).studyRound?'voting':'studying'
      delete run.code
      live.id=run.id
      await save(run)
      if(closed)fail('OFFLINE')
      let job
      try{job=store.start('MAOE Project '+run.id,signal=>drive(run,signal))}
      catch{
        run.status='interrupted'
        run.code='STORAGE'
        await save(run)
        fail('STORAGE')
      }
      live.job=job
      job.done.catch(async()=>{
        if(active(run)){
          run.status='interrupted'
          await save(run)
        }
      }).finally(async()=>{
        if(live?.job===job){
          const lease=live.lease
          live=null
          await lease?.release()
        }
      }).catch(()=>{})
      return {id:run.id}
    }catch(e){
      const lease=live?.lease
      live=null
      await lease?.release()
      throw e
    }
  }
  return {request,busy:()=>Boolean(live),async close(){
    closed=true
    if(live?.job){store.stop(live.job.id);await live.job.done.catch(()=>{})}
    await queue
  }}
}
