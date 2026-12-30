// Host-only constraints. Nothing in a prompt, project checkout, lab HOME or
// browser request can authorize another provider or turn on shared learning.
import {randomUUID} from 'node:crypto'
import {mkdir,readdir,rename} from 'node:fs/promises'
import {join} from 'node:path'
import {setTimeout as pause} from 'node:timers/promises'
import {directory,registration} from './lab-entry.mjs'
import {namedLock} from './project-lock.mjs'
import {routes,save,insist} from './studio-delegate.mjs'
import {readHistory,ready} from './task-order.mjs'
import {observations,selectRoute} from './task-routing.mjs'

const ids=['kimi','codex']
const models={kimi:routes.builder,codex:routes.director}
const phases=['test','implement','review']
const outcomes=['accepted','veto','tests','protocol','truncated','unavailable','timeout']
const buckets=[1000,5000,15000,30000,60000,120000,300000,600000,900000,1800000,3600000]
const task=spec=>spec.acceptance==='project'?'project':spec.ui?'interface':'module'
const optional=path=>registration(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const valid=ok=>insist(ok,'ROUTING_POLICY')
const object=(v,keys)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).every(k=>keys.includes(k))
const count=n=>Number.isSafeInteger(n)&&n>=0
const store=run=>join(run.owner,'.maoe-independent')
const noRoute=()=>insist(false,'NO_ROUTE')

async function atomic(path,value){
  const temporary=path+'.'+randomUUID()
  await save(temporary,JSON.stringify(value))
  await rename(temporary,path)
}
async function policy(run){
  const base=store(run)
  await directory(base)
  const present=await optional(join(base,'routing-policy.json'))
  const data=present===undefined?{version:1}:present
  valid(object(data,['version','providers','learn'])&&data.version===1)
  const {providers={},learn=[]}=data
  valid(object(providers,ids)&&Array.isArray(learn)&&learn.length<=512&&
    learn.every(x=>typeof x==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(x)))
  for(const p of Object.values(providers)){
    valid(object(p,['enabled','health','busy','capabilities','remainingCalls','asOf','expiresAt'])&&
      typeof p.enabled==='boolean'&&typeof p.busy==='boolean'&&['ok','degraded','down'].includes(p.health)&&
      Array.isArray(p.capabilities)&&p.capabilities.every(c=>['code','review','long'].includes(c))&&
      count(p.remainingCalls)&&count(p.asOf)&&count(p.expiresAt)&&
      p.asOf<=Date.now()&&p.asOf<p.expiresAt&&p.expiresAt-p.asOf<=86400000)
  }
  // Never turn a missing policy or a stale export into an unlimited balance.
  // A higher ceiling (or a longer expiry) requires a newer host observation.
  const ledger=await debitTable(base)
  for(const [id,row] of Object.entries(ledger)){
    const p=providers[id]
    valid(p&&(p.asOf>row.asOf||p.asOf===row.asOf&&p.remainingCalls<=row.limit&&p.expiresAt<=row.expiresAt))
  }
  return {providers,ledger,share:learn.includes(run.spec.project)}
}
async function debitTable(base){
  const rows=await optional(join(base,'routing-allocation.json'))
  if(rows===undefined)return {}
  valid(object(rows,ids)&&Object.values(rows).every(r=>object(r,['asOf','used','limit','expiresAt'])&&
    count(r.asOf)&&count(r.used)&&count(r.limit)&&count(r.expiresAt)))
  return rows
}
async function lock(base,name){
  // Parallel independent labs may finish in the same millisecond. Only
  // retry the short local mutex, never retry a provider request.
  for(let i=0;;i++){
    try{return await namedLock(base,name)}
    catch(e){if(e.code!=='BUSY'||i>=5)throw e}
    await pause(25*(i+1))
  }
}
function left(p,row){
  if(!p.enabled||p.busy||p.health==='down'||Date.now()>=p.expiresAt||row?.asOf>p.asOf)return 0
  return Math.max(0,p.remainingCalls-(row?.asOf===p.asOf?row.used:0))
}

// No identifiers, paths, exact times, free text or task hashes leave a lab.
// Bounded statistical bins only. The local history wins when available.
async function stats(base){
  const data=await optional(join(base,'routing-outcomes.json'))
  if(data===undefined)return []
  valid(Array.isArray(data)&&data.length<=160&&data.every(r=>
    object(r,['id','model','phase','kind','outcome','ms','count'])&&ids.includes(r.id)&&
    typeof r.model==='string'&&r.model.length<=96&&phases.includes(r.phase)&&
    ['module','interface','project'].includes(r.kind)&&outcomes.includes(r.outcome)&&
    buckets.includes(r.ms)&&count(r.count)&&r.count>0&&r.count<=24))
  return data
}
async function historyFor(run,root,share,audit){
  const dir=join(root,'history')
  if(!audit)await mkdir(dir,{mode:0o700}).catch(e=>{if(e.code!=='EEXIST')throw e})
  const present=await directory(dir).catch(e=>{if(!audit||e.code!=='ENOENT')throw e})
  const kind=task(run.spec)
  // 025 recorded local checks as successes even when independent review
  // rejected delivery. Keep their timing bound without positive quality credit.
  const local=(present?await readHistory(dir,run.spec.project):[]).filter(row=>
    (!row.kind||row.kind===kind)&&(!row.model||row.model===models[row.id]))
    .map(row=>({...row,latencyOnly:row.ok&&row.outcome!=='accepted'}))
  if(!share)return local
  const pool=[]
  for(const row of await stats(store(run))){
    if(row.kind!==kind||row.model!==models[row.id]||
      local.some(r=>!r.latencyOnly&&r.id===row.id&&r.phase===row.phase))continue
    for(let i=0;i<row.count;i++)pool.push({...row,shared:true,ok:row.outcome==='accepted'})
  }
  return [...pool,...local]
}

export async function recordOutcome(root,run,step,outcome,elapsed){
  if(!step||!ids.includes(step.id)||!phases.includes(step.phase)||!outcomes.includes(outcome))return
  const {id,phase}=step,model=models[id],kind=task(run.spec)
  const ms=Math.min(count(step.ms)?step.ms:count(elapsed)?elapsed:0,buckets.at(-1))
  const row={project:run.spec.project,id,model,kind,phase,ms,ok:outcome==='accepted',outcome}
  const dir=join(root,'history')
  await directory(dir)
  const index=Number(step.node.split('-').at(-1))
  valid(Number.isInteger(index)&&index>0&&index<=64&&/^[a-f0-9]{64}$/.test(run.approval))
  // Same node = same observation, even when a checkpoint is replayed.
  const key=join(dir,Date.now()+'-'+run.approval+'-'+index+'.json')
  if((await readdir(dir)).some(n=>n.endsWith('-'+run.approval+'-'+index+'.json')))return
  await save(key,JSON.stringify(row))
  if(!(await policy(run)).share)return
  const base=store(run),unlock=await lock(base,'routing-outcomes')
  try{
    if(!(await policy(run)).share)return
    const bins=await stats(base)
    const bucket=buckets.find(b=>b>=ms)
    const found=bins.findIndex(r=>r.id===id&&r.model===model&&r.kind===kind&&r.phase===phase&&
      r.outcome===outcome&&r.ms===bucket)
    const old=found===-1?0:bins.splice(found,1)[0].count
    bins.push({id,model,phase,kind,outcome,ms:bucket,count:Math.min(24,old+1)})
    await atomic(join(base,'routing-outcomes.json'),bins.slice(-160))
  }finally{await unlock()}
}
export async function recordAcceptance(root,run,state){
  if(state.status!=='accepted'||state.steps.at(-1)?.phase!=='accept'||!state.steps.at(-1).ok)return
  for(const phase of phases){
    const step=state.steps.findLast(s=>s.phase===phase)
    if(step?.ok)await recordOutcome(root,run,step,'accepted')
  }
}

// Rank entire feasible assignments. Picking a tester first would silently
// decide the author before any implementation evidence had been considered.
export function assignment({profiles,history,spec,state,remainingMs}){
  const {phase,tester,author,reservedRetry}=state
  const candidates=[]
  for(const writer of ids){
    if(writer===tester||author&&writer!==author||reservedRetry&&writer!==reservedRetry.id||
       spec.implementationEffort==='low'&&writer!=='kimi')continue
    const reviewer=ids.find(id=>id!==writer)
    const sequence=phases.slice(phases.indexOf(phase)).map(name=>[name,name==='implement'?writer:reviewer])
    const needed=id=>sequence.filter(pair=>pair[1]===id).length
    let score=0,ms=0,first
    for(const [part,id] of sequence){
      const eligible=profiles.filter(p=>p.id===id&&p.remainingCalls>=needed(id))
      let route
      try{route=selectRoute({phase:part,profiles:eligible,history,remainingMs,
        prefer:part==='implement'&&(spec.acceptance==='project'||spec.context.length>=3||
          spec.files.length>=3)?'long':null})}
      catch(e){if(e.code!=='NO_ROUTE')throw e;first=null;break}
      first??=route
      ms+=observations(id,part,history).p75??0
      score+=route.ranked[0].score*(part==='implement'?3:1)
    }
    if(!first||ms>remainingMs)continue
    const reasons=[...first.reasons]
    if(phase!=='review')reasons.push('按剩余额度及全程预计用时匹配，'+
      (writer==='kimi'?'Kimi 实现，Codex 独立复核。':'Codex 实现，Kimi 独立复核。'))
    if(sequence.some(([p])=>history.some(h=>h.shared&&h.phase===p)))
      reasons.push('本项目缺少同类记录的阶段参考了已授权的匿名分组统计。')
    candidates.push({id:first.id,score,reasons,sequence})
  }
  return candidates.sort((a,b)=>b.score-a.score)[0]??noRoute()
}

// Two alternative call ceilings for an unstarted order, not additive grants
// or time estimates. The original sequence includes the final review. A
// failed local test repeats only the implementation, a veto repeats both.
function repairBudget(sequence,profiles,maxRepairs){
  const perProvider=fn=>Object.fromEntries(ids.map(id=>[id,fn(id)]))
  const calls=parts=>perProvider(id=>parts.filter(([,provider])=>provider===id).length)
  const availableCalls=perProvider(id=>profiles.find(p=>p.id===id).remainingCalls)
  const initialCalls=calls(sequence)
  function scenario(repeated){
    const extra=calls(sequence.filter(([phase])=>repeated.includes(phase)))
    const capacity=Math.min(maxRepairs,...ids.filter(id=>extra[id]>0).map(id=>
      Math.floor((availableCalls[id]-initialCalls[id])/extra[id])))
    const requiredCalls=perProvider(id=>initialCalls[id]+maxRepairs*extra[id])
    const missingCalls=perProvider(id=>Math.max(0,requiredCalls[id]-availableCalls[id]))
    return {capacity,requiredCalls,missingCalls}
  }
  return {unit:'calls',maxRepairs,availableCalls,initialCalls,
    testFailure:scenario(['implement']),reviewVeto:scenario(['implement','review'])}
}

export async function planStep({run,root,state,fixture,audit=false}){
  const {spec}=run
  const {providers,share,ledger}=await policy(run)
  const history=await historyFor(run,root,share,audit)
  const profiles=await Promise.all(ids.map(async id=>{
    const limit=providers[id]
    const remaining=spec.subscriptions[id]-state.steps.filter(s=>s.id===id).length
    const remainingCalls=limit?Math.min(remaining,left(limit,ledger[id])):remaining
    return {id,authorized:true,subscription:true,busy:limit?.busy??false,
      capabilities:limit?.capabilities??['code','review','long'],health:limit?.health,
      remainingCalls,ready:remainingCalls>0&&(fixture?true:await ready(id)),...fixture?.profiles?.[id]}
  }))
  if(audit){
    const available=Object.fromEntries(profiles.map(p=>[p.id,p.ready===true]))
    try{
      const {sequence}=assignment({profiles,history,spec,state,remainingMs:state.deadline-Date.now()})
      return {available,possible:true,sequence,
        ...(spec.desktop===true?{repairBudget:repairBudget(sequence,profiles,spec.maxRepairs)}:{})}
    }catch(e){
      if(e.code!=='NO_ROUTE')throw e
      return {available,possible:false,reason:'NO_ROUTE'}
    }
  }
  const route=assignment({profiles,history,spec,state,remainingMs:state.deadline-Date.now()})
  return {...route,providers}
}

// This optional host snapshot is a tighter cap, never a replacement for
// the per-order budget. Debits survive transport errors and unknown usage.
export async function reserveRoute(run,route){
  const base=store(run)
  if(!Object.keys(route.providers).length){
    if(Object.keys((await policy(run)).providers).length)noRoute()
    return
  }
  const unlock=await lock(base,'routing-quota')
  try{
    const {providers,ledger}=await policy(run)
    if(JSON.stringify(providers)!==JSON.stringify(route.providers))noRoute()
    for(const [id,p] of Object.entries(providers)){
      if(left(p,ledger[id])<route.sequence.filter(pair=>pair[1]===id).length)noRoute()
      const used=ledger[id]?.asOf===p.asOf?ledger[id].used:0
      ledger[id]={asOf:p.asOf,used:used+Number(id===route.id),limit:p.remainingCalls,expiresAt:p.expiresAt}
    }
    await atomic(join(base,'routing-allocation.json'),ledger)
  }finally{await unlock()}
}
