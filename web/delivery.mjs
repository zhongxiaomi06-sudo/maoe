import {randomUUID,createHash} from 'node:crypto'
import {mkdir,lstat} from 'node:fs/promises'
import {join} from 'node:path'
import {redactNames} from './private-names.mjs'
import {installFoundation} from './foundation.mjs'
import {skills,planFor,normalizeRequest,promptFor,problem,validateArtifact} from './skills.mjs'

const uuid=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/
const running=r=>r.status==='running'
const same=(a,b)=>['id','model','via','provider'].every(k=>a[k]===b[k])
const digest=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex')
const count=n=>Number.isSafeInteger(n)&&n>0?n:null
const cutoff=16000
const ttl=15*60*1000
const recipe=digest({version:1,skills})
const knownErrors=new Set(['CANCELLED','TIMEOUT','AUTH','PROTOCOL','LIMIT','RATE_LIMIT','QUOTA','NETWORK','TOOL_DENIED','UNAVAILABLE','CONTEXT','SKILL','USAGE','VERIFY','STORAGE','OFFLINE','CHANGED','UNCERTAIN','INVALID_CASES','DEPENDENCY'])
function safeCode(e){return knownErrors.has(e?.code)?e.code:'UNAVAILABLE'}
function usable(record){
  const {stamp,...data}=record
  if(stamp!==digest(data))throw problem('STORAGE')
  return data
}
function overview(r){
  const {id,status,request,started,updated,code,log,feedback,plan,jobId,resumed}=r
  return {id,status,kind:request.kind,title:request.goal.slice(0,64),started,updated,code,feedback,jobId,resumed,
    step:log.at(-1)?.label||'准备工作',sent:log.filter(x=>x.route).length,limit:plan.limit}
}
function observations(rows){
  return rows.filter(r=>r.learn&&!running(r)).sort((a,b)=>a.started-b.started).flatMap(r=>
    r.log.filter(x=>x.route&&x.state!=='uncertain'&&x.code!=='CANCELLED').map(x=>{
      const main=r.log.findLast(l=>['write','implement','repair'].includes(l.stage))
      const {id,provider,via,model}=x.route
      return {id,provider,via,model,stage:x.stage,kind:r.request.kind,ok:x.state==='done',
        verified:x.verified??null,feedback:main===x?r.feedback:null,ms:x.ms,input:x.input,output:x.output}
    }))
}
function stopRecord(run,code){
  run.code=code
  run.status=code==='CANCELLED'?'cancelled':'blocked'
  const last=run.log.at(-1)
  if(last?.state==='working'){
    last.state=last.route?'uncertain':'failed'
    last.code=code
  }
}

export async function createDelivery({root,load,engine,dir,isCouncilBusy=()=>false,clock=Date.now,foundation=installFoundation}){
  await mkdir(dir,{recursive:true,mode:0o700})
  const info=await lstat(dir)
  if(!info.isDirectory()||(info.mode&0o077)||info.uid!==process.getuid())throw problem('STORAGE')
  // DSH JSON has a single-writer contract. Hold a kernel-backed SQLite file
  // lock for the life of this host. There is no application data in this DB.
  const {DatabaseSync}=await import('node:sqlite')
  const mutex=new DatabaseSync(join(dir,'owner.db'))
  try{mutex.exec('BEGIN EXCLUSIVE')}catch{mutex.close();throw problem('BUSY')}
  root.effect(()=>()=>mutex.close())
  const store=await foundation(root,load,{dir,skills})
  const previews=new Map()
  const all=new Map()
  let live=null,closing=false,queue=Promise.resolve()
  async function persist(run){
    run.updated=clock()
    const snapshot=structuredClone(run)
    await store.write(run.id,{...snapshot,stamp:digest(snapshot)})
    all.set(run.id,snapshot)
  }
  function configured(plan){
    return plan.pipeline.every(s=>!s.route||engine.profiles.some(p=>p.ready&&same(p,s.route)))
  }
  async function drive(run,signal,jobId){
    run.jobId=jobId
    const timeout=AbortSignal.any([signal,AbortSignal.timeout(Math.max(1,Math.min(ttl,run.until-clock())))])
    function check(){
      if(signal.aborted)throw problem('CANCELLED')
      if(clock()>=run.until||timeout.aborted)throw problem('TIMEOUT')
    }
    const {plan,work,log,request}=run
    try{
      if(request.kind==='code'&&run.next<plan.pipeline.length)
        await import('./engineering.mjs').catch(()=>{throw problem('DEPENDENCY')})
      while(run.next<plan.pipeline.length){
        check()
        if(closing)return
        const step=plan.pipeline[run.next]
        if(step.optional&&!work.retry){run.next++;continue}
        const body=await store.skill(step.skill)
        if(!body||body!==skills.find(s=>s.name===step.skill)?.body)throw problem('SKILL')
        const row={...step,state:'working',started:clock(),skillVersion:digest(body).slice(0,12)}
        const {stage,route}=step
        if(route){
          const prior=log.filter(x=>x.route)
          if(prior.length>=plan.limit)throw problem('LIMIT')
          if(prior.some(x=>x.input==null||x.output==null))throw problem('USAGE')
          if(prior.reduce((a,x)=>a+x.input+x.output,0)>=cutoff)throw problem('LIMIT')
          if(!configured(plan))throw problem('CHANGED')
          const prompt=promptFor(request,step,body,work)
          log.push(row)
          // Persist a reservation before touching the provider. A torn round
          // has an unknown charge and is never sent a second time.
          await persist(run)
          check()
          const out=await engine.dispatch(route.id,prompt,timeout)
          Object.assign(row,{ms:out.ms??null,input:count(out.input),output:count(out.output),
            childId:out.childId??null,responseModel:out.responseModel??null})
          if(out.code||!out.text||out.id!==route.id||out.model!==route.model||out.provider!==route.provider){
            row.state='failed'
            row.code=signal.aborted?'CANCELLED':out.code?safeCode(out):'PROTOCOL'
            throw problem(row.code)
          }
          if(redactNames(out.text,prompt)!==out.text){row.code='PROTOCOL';row.state='failed';throw problem('PROTOCOL')}
          row.text=out.text
          row.state='done'
          if(stage==='spec'){
            const {testCases}=await import('./engineering.mjs')
            try{work.cases=testCases(out.text)}
            catch{row.code='INVALID_CASES';row.state='failed';throw problem(row.code)}
          }else if(stage==='review')work.review=out.text
          else work.draft=out.text
        }else{
          log.push(row)
          await persist(run)
          check()
          const verdict=await validateArtifact(body,work)
          row.ms=Math.max(0,clock()-row.started)
          row.text=work.report=verdict.report
          row.state=verdict.ok?'done':'failed'
          work.retry=!verdict.ok
          // Only execution of independently supplied tests is a semantic signal.
          const producer=log.findLast(x=>x.route)
          if(request.kind==='code')producer.verified=verdict.ok
          if(verdict.ok)work.files=verdict.files
          else if(!plan.pipeline[run.next+1]?.optional)throw problem('VERIFY')
        }
        run.next++
        await persist(run)
      }
      check()
      if(!work.files?.length)throw problem('VERIFY')
      if(log.some(x=>x.route&&(x.input==null||x.output==null)))throw problem('USAGE')
      run.status='complete'
    }catch(e){
      stopRecord(run,signal.aborted?'CANCELLED':safeCode(e))
    }
    await persist(run)
    if(run.status!=='complete')throw problem(run.code)
  }
  function launch(run){
    const job=store.start('MAOE '+run.id,(signal,id)=>drive(run,signal,id))
    live={id:run.id,job}
    job.done.catch(async ()=>{
      if(running(all.get(run.id))){
        stopRecord(run,'STORAGE')
        try{await persist(run)}catch{all.set(run.id,structuredClone(run))}
      }
    }).finally(()=>{if(live?.id===run.id)live=null})
  }
  // Resume only within the same authorization window and only at a known
  // boundary. A provider change or uncommitted call needs human inspection.
  for(const key of await store.keys()){
    if(!uuid.test(key))throw problem('STORAGE')
    const run=usable(await store.read(key))
    if(run.id!==key)throw problem('STORAGE')
    all.set(key,run)
  }
  for(const record of all.values()){
    if(!running(record))continue
    const r=structuredClone(record)
    const last=r.log.at(-1)
    if(last?.state==='working'&&last.route)stopRecord(r,'UNCERTAIN')
    else if(r.until<=clock()||clock()<r.started)stopRecord(r,'TIMEOUT')
    else if(live||!configured(r.plan)||r.recipe!==recipe)stopRecord(r,'CHANGED')
    else{
      if(last?.state==='working')r.log.pop()
      r.resumed++
    }
    await persist(r)
    if(running(r))launch(r)
  }

  async function request(v){
    if(!v||typeof v.space!=='string'||!uuid.test(v.space)||typeof v.project!=='string'||!uuid.test(v.project))throw problem('INPUT')
    const {space,project,action}=v
    const group=[...all.values()].filter(r=>r.space===space)
    const mine=group.filter(r=>r.project===project).sort((a,b)=>b.started-a.started)
    const run=mine.find(r=>r.id===v.id)
    const history=observations(group)
    if(action==='list')return {runs:mine.map(overview),samples:history.length,profiles:structuredClone(engine.profiles)}
    if(action==='preview'){
      const input=normalizeRequest(v.input)
      if(input.kind==='code')await import('./engineering.mjs').catch(()=>{throw problem('DEPENDENCY')})
      const plan=planFor(input,engine.profiles,history)
      const ticket=randomUUID()
      for(const [key,value] of previews)if(previews.size>=16||value.expires<=clock())previews.delete(key)
      previews.set(ticket,{space,project,input,plan,expires:clock()+300000})
      const reuse=mine.find(r=>r.status==='complete'&&r.feedback!=='down'&&r.recipe===recipe&&
        digest(r.request)===digest(input)&&r.work.files?.length)
      return structuredClone({ticket,input,plan,cutoff,minutes:ttl/60000,reuse:reuse?overview(reuse):null})
    }
    if(action==='start'){
      const pre=previews.get(v.ticket)
      if(!pre||pre.space!==space||pre.project!==project||pre.expires<=clock()||
        !previews.delete(v.ticket)||Object.keys(v).length!==4)throw problem('STALE')
      if(live||closing||isCouncilBusy())throw problem('BUSY')
      if(!configured(pre.plan))throw problem('CHANGED')
      const r={id:randomUUID(),space,project,request:pre.input,plan:pre.plan,recipe,
        log:[],work:{},learn:true,feedback:null,next:0,started:clock(),until:clock()+ttl,
        status:'running',jobId:null,resumed:0,code:null}
      // Reserve the shared engine while the initial durable write is pending.
      live={id:r.id}
      try{await persist(r);launch(r)}catch{
        live=null;stopRecord(r,'STORAGE');await persist(r);throw problem('STORAGE')
      }
      return {id:r.id}
    }
    if(action==='forget'||action==='purge'){
      const targets=action==='forget'?group:mine
      if(targets.some(r=>running(r)))throw problem('BUSY')
      for(const [key,x] of previews)if(x.space===space)previews.delete(key)
      for(const r of targets){
        if(action==='forget')await persist({...r,learn:false,feedback:null})
        else{await store.remove(r.id);all.delete(r.id)}
      }
      return {ok:true}
    }
    if(!run)throw problem('MISSING')
    if(action==='get'){
      const {space:_,project:__,...view}=run
      return structuredClone(view)
    }
    if(action==='check'){
      if(live||isCouncilBusy())throw problem('BUSY')
      if(run.status!=='complete'||run.request.kind!=='code'||typeof v.cases!=='string'||v.cases.length>8000)
        throw problem('INPUT')
      const {testCases,verifyCode}=await import('./engineering.mjs')
      let cases
      try{cases=testCases(v.cases)}catch{throw problem('INPUT')}
      const {ok,report}=await verifyCode(run.work.files[0].content,cases)
      return {ok,report}
    }
    if(action==='stop'){
      if(live?.id===run.id&&live.job){
        const job=live.job
        store.stop(job.id)
        await job.done.catch(()=>{})
        const saved=usable(await store.read(run.id))
        if(running(saved))throw problem('STORAGE')
      }
      return {ok:true}
    }
    if(action==='feedback'){
      if(run.status!=='complete'||!['up','down',null].includes(v.feedback))throw problem('INPUT')
      await persist({...run,feedback:v.feedback,learn:true})
      return {ok:true}
    }
    if(action==='delete'){
      if(running(run))throw problem('BUSY')
      await store.remove(run.id);all.delete(run.id)
      return {ok:true}
    }
    throw problem('INPUT')
  }
  return {
    busy:()=>!!live,
    request(value){
      const result=queue.then(()=>request(value))
      queue=result.catch(()=>{})
      return result
    },
    async close(){
      closing=true
      await queue
      // Let an in-flight call publish its receipt, then checkpoint before
      // dispatching another one. No automatic cancellation on tab close.
      if(live?.job)await live.job.done.catch(()=>{})
    }
  }
}
