// The only cross-window projection is a small, typed receipt. Do not return
// the order, project paths, diagnostics, goal, feedback text or model output.
import {randomUUID} from 'node:crypto'
import {mkdir,rename,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {directory,registration} from './lab-entry.mjs'

const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const statuses=['running','failed','stopped','interrupted','check_usage','needs_review','accepted']
const stages=['test','implement','validate','review','package','accept','tests','ui','return']
const check=(value,code='STORAGE')=>{if(!value)throw Object.assign(Error(code),{code})}

// The old reservation and its unconfirmed step describe the same call.
// A live dispatch only joins the count when it freezes without a receipt.
export function usageSummary(state){
  const nodes=new Set((state?.steps??[]).filter(s=>s.unconfirmed===true).map(s=>s.node))
  if(state?.reservedRetry)nodes.add(state.reservedRetry.node)
  if(state?.status==='check_usage')nodes.add(state.pending?.node)
  if(!nodes.size)return {}
  if(nodes.has(undefined))return {usageIncomplete:true}
  return {usageIncomplete:true,incompleteCalls:nodes.size}
}

async function location(base,key,create){
  check(uuid.test(key),'FEEDBACK')
  await directory(base)
  const dir=join(base,'feedback-receipts')
  if(create)await mkdir(dir,{mode:0o700}).catch(e=>{if(e.code!=='EEXIST')throw e})
  await directory(dir)
  return join(dir,key+'.json')
}

export async function feedbackReceipt(base,key,project,source){
  try{
    const row=await registration(await location(base,key,false))
    if(source&&source!==row.source)return
    const {approval,status,phase,calls,repairs,tests,reviews,updated}=row
    check(row.key===key&&row.project===project&&typeof approval==='string'&&/^[a-f0-9]{64}$/.test(approval)&&
      statuses.includes(status)&&stages.includes(phase)&&Number.isSafeInteger(updated)&&updated>0&&
      [calls,repairs,tests,reviews].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=64))
    let current=status,incompleteCalls=row.incompleteCalls
    if(incompleteCalls!==undefined)check(row.usageIncomplete===true&&
      Number.isSafeInteger(incompleteCalls)&&incompleteCalls>0&&incompleteCalls<=calls)
    if(status==='running'){
      check(Number.isSafeInteger(row.pid)&&row.pid>0)
      try{process.kill(row.pid,0)}
      catch{
        current=row.pending?'check_usage':'interrupted'
        if(row.pending&&(incompleteCalls!==undefined||row.usageIncomplete!==true)){
          incompleteCalls=(incompleteCalls??0)+1
          check(incompleteCalls<=calls)
        }
      }
    }
    return {approval,status:current,phase,calls,repairs,tests,reviews,updated,
      ...(row.usageIncomplete===true||current==='check_usage'?{usageIncomplete:true}:{}),
      ...(incompleteCalls!==undefined?{incompleteCalls}:{})}
  }catch(e){if(e.code!=='ENOENT')throw e}
}

// Caller holds the physical project lock. A preview cannot replace an open
// order, an unresolved charge, or an accepted delivery. Terminal failures can
// be superseded only by a fresh, explicitly authorized contract.
export async function checkFeedbackOrder(base,meta,action,started){
  const {feedbackId,project}=meta.spec
  if(!feedbackId)return
  const prior=await feedbackReceipt(base,feedbackId,project)
  const replaceable=status=>['failed','stopped'].includes(status)
  // The projection and the authoritative checkpoint are separate files.
  // Loss of either one must not turn this ticket into a fresh dispatch.
  if(prior){
    if(prior.approval===meta.approval)check(action!=='run','FEEDBACK_BUSY')
    else check(!prior.usageIncomplete&&replaceable(prior.status),'FEEDBACK_BUSY')
  }
  let own=false
  for await(const order of started()){
    if(order.meta.approval===meta.approval)own=true
    else check(!order.state.reservedRetry&&replaceable(order.state.status),'FEEDBACK_BUSY')
  }
  check(own===(action!=='run'),'FEEDBACK_BUSY')
}

export async function publishFeedback(base,meta,state){
  const {feedbackId:key,project}=meta.spec
  if(!key)return
  const path=await location(base,key,true)
  const row={key,project,approval:meta.approval,status:state.status,updated:state.updated,
    source:meta.stamp.ticket?.source,
    ...usageSummary(state),
    ...(state.status==='running'?{pid:state.pid,pending:Boolean(state.pending)}:{}),
    phase:state.status==='accepted'?'accept':state.phase,repairs:state.repairs,
    tests:state.steps.filter(s=>s.phase==='tests').length,
    reviews:state.steps.filter(s=>s.phase==='review').length,
    calls:state.steps.filter(s=>s.node).length}
  const tmp=path+'.'+randomUUID()
  await writeFile(tmp,JSON.stringify(row),{flag:'wx',mode:0o600})
  await rename(tmp,path)
}
