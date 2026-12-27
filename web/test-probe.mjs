// Exceptional local examination, not freezing, editing or dispatching a test.
// An exclusive ticket survives interruption; a crash never grants another run.
import {join} from 'node:path'
import {lstat} from 'node:fs/promises'
import {directory} from './lab-entry.mjs'
import {digest,insist,save} from './studio-delegate.mjs'
import {projectProof} from './project-proof.mjs'
import {localBaseline} from './engineering-contract.mjs'
import {readCodexReceipt,readKimiReceipt} from './engineering-receipts.mjs'
import {testIssue} from './engineering-test-format.mjs'
import {originalWrapper} from './baseline-gate.mjs'
import {observeLocalOnce} from './project-local-tests.mjs'
const json=JSON.stringify
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const maximum=20000
const safeFailure=new Set(['BASELINE_GREEN','BASELINE_LAYOUT','BASELINE_TYPES','BASELINE_EVIDENCE',
  'BASELINE_SCOPE','BASELINE_RUNTIME','BASELINE_CHANGED','TEST_ENVIRONMENT',
  'PROBE_NO_REPORT','PROBE_STDERR','PROBE_INCOMPLETE','PROBE_MIXED','PROBE_RUNTIME',
  'PROBE_TEST_SYNTAX','PROBE_TARGET_SYNTAX','PROBE_NOT_LOADED'])

export async function probeTest({account,meta,state,input,dir,root,ctx,reread,prompt,signal,verify}){
  const {spec,stamp,approval}=meta
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).sort().join(',')==='bytes,once,receipt'&&input.once===true&&
    Number.isSafeInteger(input.bytes)&&input.bytes>8000&&input.bytes<=maximum&&
    typeof input.receipt==='string'&&/^[a-f0-9]{64}$/.test(input.receipt),'INPUT')
  insist(spec.red&&spec.sourceMode==='contract'&&spec.acceptance==='patch'&&!spec.context.length&&
    !spec.ui&&spec.local.length===1&&spec.files.length===1&&spec.tests.length===1&&
    state?.status==='failed'&&state.phase==='test'&&['TEST_PROTOCOL','TEST_BYTES'].includes(state.code)&&
    state.steps.length===1&&state.repairs===0&&!state.pending&&!state.reservedRetry&&!state.bundle&&
    !state.tester&&!state.baseline&&!state.author&&!state.continuation,'STALE')
  const [step]=state.steps
  insist(step.phase==='test'&&step.node==='test-1'&&step.ok===false&&step.hash===input.receipt&&
    !step.unconfirmed&&['kimi','codex'].includes(step.id)&&typeof step.model==='string'&&
    Number.isSafeInteger(step.ms)&&step.ms>=0&&[step.input,step.output].every(n=>Number.isSafeInteger(n)&&n>0),'RECHECK')
  const read=step.id==='kimi'?readKimiReceipt:readCodexReceipt
  const prefix=join(root,'test-probe-'+approval)
  const grant=prefix+'.once.json'
  const bound=async()=>{
    signal?.throwIfAborted()
    const now=await ctx()
    insist(now.id===account.id&&now.home===account.home&&now.owner===account.owner&&now.linked,'SCOPE')
    const current=await reread()
    insist(json(current.meta)===json(meta)&&json(current.state)===json(state)&&
      !await exists(join(dir,'stop.json'))&&!await exists(join(dir,'reserved-retry.json')),'CHANGED')
    const {summary}=await localBaseline(now,meta)
    insist(summary.match,'CHANGED')
    const {text}=await read(dir,step,prompt())
    let obj
    try{obj=JSON.parse(text)}catch{insist(false,'RECHECK')}
    const issue=testIssue(obj)
    insist(issue?.reason==='BYTES'&&issue.bytes===input.bytes&&
      (!step.testIssue||json(step.testIssue)===json(issue))&&
      obj.content.includes('node:test')&&obj.content.includes('node:assert'),'RECHECK')
    return obj.content
  }
  await directory(root)
  insist(!await exists(grant),'PROBE_USED')
  const content=await bound()
  const {registration}=await import('./lab-entry.mjs')
  const profile=await registration(join(account.home,'.maoe-independent','intake','projects',account.id,'project.json'))
  insist(profile.identity===stamp.root&&profile.id===spec.project&&!profile.parked&&
    json(profile.include)===json(stamp.include)&&await directory(profile.root,false)===stamp.root,'CHANGED')
  const proof=await projectProof(profile)
  const {wrapper}=await originalWrapper({spec,proof,profile},signal)
  insist(proof.version===stamp.binding.version&&content===await bound(),'CHANGED')
  await verify()
  await save(grant,json({approval,hash:step.hash,testHash:digest(content),bytes:input.bytes,at:Date.now()}))
    .catch(e=>{if(e.code==='EEXIST')insist(false,'PROBE_USED');throw e})
  const result={status:'blocked',authorized:false,accepted:false,frozen:false,modelCalls:0,
    bytes:input.bytes,consumed:true}
  try{
    await verify()
    const [source]=spec.files,[test]=spec.tests
    const files=new Map([[source,Buffer.from(wrapper)],[test,Buffer.from(content)]])
    const data=await observeLocalOnce({id:spec.project,files,selection:{modules:[source],tests:[test]},signal})
    if(data.kind==='blocked'&&safeFailure.has(data.reason))insist(false,data.reason)
    insist(data.kind==='observation',({types:'BASELINE_TYPES',evidence:'BASELINE_EVIDENCE',
      environment:'TEST_ENVIRONMENT',runtime:'BASELINE_RUNTIME'})[data.kind]??'BASELINE_SCOPE')
    insist(data.failures>0,'BASELINE_GREEN')
    Object.assign(result,{status:'reproduced',kind:'assertion',tests:data.tests,failures:data.failures})
  }catch(e){
    if(!safeFailure.has(e.code))throw e
    result.reason=e.code
  }
  insist(content===await bound(),'CHANGED')
  await verify()
  await save(prefix+'.result.json',json({...result,testHash:digest(content),approval}))
  return result
}
