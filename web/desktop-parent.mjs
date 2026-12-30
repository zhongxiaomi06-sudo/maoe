// Host-only reconstruction. A vetoed first order cannot itself authorize
// another call. Never run a file or forward feedback from the order state.
import {readdir} from 'node:fs/promises'
import {join} from 'node:path'
import {directory,registration} from './lab-entry.mjs'
import {checkLocalSpec,mergeFiles} from './engineering-contract.mjs'
import {readCodexReceipt,readKimiReceipt} from './engineering-receipts.mjs'
import {testIssue,testProtocol} from './engineering-test-format.mjs'
import {clean} from './project-files.mjs'
import {digest,insist,routes} from './studio-delegate.mjs'

const json=JSON.stringify
const same=(a,b)=>json(a)===json(b)
const check=ok=>insist(ok,'RECHECK')
const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const game='src/desktop/game.js',suite='src/desktop/maoe.test.mjs'

function eligible({meta,state},id,approval){
  const {spec,stamp}=meta
  insist(approval===meta.approval&&approval===digest(json({stamp,spec}))&&
    spec.project===id&&stamp.project===id,'APPROVAL')
  insist(spec.desktop===true&&spec.sourceMode==='contract'&&spec.acceptance==='patch'&&
    (spec.ui||same(spec.files,[game]))&&same(spec.tests,[suite])&&same(spec.local,[])&&same(spec.context,[])&&
    spec.testProtocol===testProtocol&&spec.implementationEffort==='low'&&spec.maxRepairs===1&&
    spec.subscriptions?.codex===2&&spec.subscriptions.kimi===2&&
    ['feedbackId','red','priorRevision'].every(k=>!Object.hasOwn(spec,k))&&
    same(stamp.hashes,{})&&stamp.ticket===null&&same(stamp.models,routes),'SCOPE')
  // Validate canonical contract shape only. The caller separately checks
  // the live registration and binding, which this reader must never open.
  checkLocalSpec({id,identity:stamp.root,include:stamp.include},meta)
  const repaired=state?.code==='REPAIR_LIMIT'&&state.phase==='review'
  const phases=spec.ui?['test','implement','tests','ui','review']:['test','implement','tests','review']
  insist(state?.status==='failed'&&(repaired||state.code==='NO_ROUTE'&&state.phase==='implement')&&
    state.tester==='codex'&&state.author==='kimi'&&state.repairs===1&&hash(state.frame)&&
    ['pending','reservedRetry','continuation','bundle','inherited','usageIncomplete'].every(k=>!Object.hasOwn(state,k))&&
    Array.isArray(state.steps)&&same(state.steps.map(s=>s.phase),repaired&&!spec.ui?
      ['test','implement','tests','implement','tests','review']:phases)&&!(repaired&&spec.ui),'STALE')
  const e=state.evidence
  check(e?.scope==='patch'&&e.canAccept===true&&e.base===stamp.binding.version&&
    e.count===stamp.binding.count&&e.adapter===stamp.binding.adapter&&
    e.levels?.some(l=>l.id==='L2'&&l.status==='passed'))
  return repaired
}

export function passedDesktopTests(spec,report){
  const match=/^隔离测试通过 ([1-9][0-9]?) 项(.*)$/u.exec(report)
  const suffix=spec.files.includes('src/desktop/style.css')?'。CSS 仅检查结构，未验证属性兼容性或视觉效果。':''
  return !!match&&Number(match[1])<=64&&match[2]===suffix
}

async function reconstruct({root,id,approval,record,restore,requestText}){
  const dir=join(root,approval)
  await directory(root)
  const identity=await directory(dir)
  const {meta,state}=await record(dir,id,approval)
  const repaired=eligible({meta,state},id,approval)
  const {spec}=meta,{steps}=state
  const names=new Set(await readdir(dir))
  insist(!names.has('stop.json'),'CANCELLED')
  check(!names.has('reserved-retry.json')&&!names.has('release'))
  const calls=[],frames=[]
  let files={}
  async function checkpoint(){
    const key=digest(json(files))
    insist(same(await restore(dir,key),files),'CHANGED')
    frames.push(key)
  }
  async function call(index,feedback,ok){
    const step=steps[index],{phase,node}=step
    const writer=phase==='implement'
    check(node===phase+'-'+(index+1)&&step.id===(writer?'kimi':'codex')&&step.ok===ok&&
      step.effort===(writer?'low':undefined)&&!step.unconfirmed&&!step.failureStage&&
      hash(step.hash)&&step.model&&['input','output','ms'].every(k=>Number.isSafeInteger(step[k])))
    const prompt=requestText(phase,spec,files,feedback)
    const read=writer?readKimiReceipt:readCodexReceipt
    const {text,receipt}=await read(dir,step,prompt)
    const request=await registration(join(dir,node+'.request.json'))
    check(request.key===receipt.key&&request.pictures===undefined&&
      request.maxTokens===(writer?undefined:24000))
    calls.push({request,receipt})
    let result
    try{result=JSON.parse(text)}catch{check(false)}
    check(result&&typeof result==='object'&&!Array.isArray(result))
    return result
  }
  await checkpoint()
  const test=await call(0,undefined,true)
  check(!testIssue(test))
  files={[suite]:test.content}
  await checkpoint()
  let feedback
  for(const index of repaired?[1,3]:[1]){
    const failed=repaired&&index===1
    const result=await call(index,feedback,!failed)
    check(same(Object.keys(result),['files']))
    files=mergeFiles(files,result.files,spec)
    await checkpoint()
    const unit=steps[index+1]
    check(unit.ok===!failed&&!unit.id&&!unit.node&&!unit.unconfirmed&&clean(unit.report))
    if(failed){
      // This feedback is only a candidate for verifying the original
      // implement-4 request. Never return it to the child.
      let detail
      if(names.has('failure-0.json')){
        const saved=await registration(join(dir,'failure-0.json'))
        detail=saved.diagnostic
        check(clean(detail)&&detail.length>0&&detail.length<=1600)
      }
      check(unit.report.trim()&&!unit.report.startsWith('隔离测试通过'))
      feedback=[unit.report,detail].filter(Boolean)
    }else{
      check(passedDesktopTests(spec,unit.report)&&!unit.diagnostic)
      feedback=[unit.report]
    }
  }
  insist(state.frame===frames.at(-1),'CHANGED')
  if(spec.ui){
    const ui=steps[3]
    check(state.evidence.levels.some(l=>l.id==='L4'&&l.status==='passed')&&
      ui.ok===true&&!ui.id&&!ui.node&&!ui.unconfirmed&&
      ui.report==='桌面和窄屏各通过 '+spec.ui.steps.length+' 步，已观察到交互结果。')
    feedback.push(ui.report)
  }
  const {approved,reason}=await call(steps.length-1,feedback,false)
  check(approved===false&&clean(reason)&&reason.trim()&&reason.length<=700&&steps.at(-1).report===reason&&
    same(state.feedback,repaired?feedback:[reason]))
  // A truncated step list must not conceal a further attempt or reservation.
  const observed=await readdir(dir)
  insist(!observed.includes('stop.json'),'CANCELLED')
  insist(identity===await directory(dir)&&observed.length===names.size&&observed.every(n=>names.has(n)),'CHANGED')
  for(const name of names){
    const extra=/^((?:test|implement|review)-\d+)\.(request\.json|receipt\.json|failure\.json|task\.md|txt)$/.exec(name)
    if(extra)check(calls.some(({receipt})=>receipt.node===extra[1])&&extra[2]!=='failure.json')
    if(/^failure-\d+\.json$/.test(name))check(repaired&&name==='failure-0.json')
  }
  const latest=await record(dir,id,approval)
  insist(same(meta,latest.meta)&&same(state,latest.state),'CHANGED')
  // Receipt keys cover the exact prompts. Their hashes cover original
  // responses, including the independently recorded decision and reason.
  const proof=digest(json({version:1,meta,state,frames,calls,reason}))
  return {meta,files,reason,proof}
}

export async function verifiedParent(args){
  insist(hash(args.approval),'APPROVAL')
  try{
    const parent=await reconstruct(args)
    insist(parent.proof===(await reconstruct(args)).proof,'CHANGED')
    return parent
  }catch(error){
    // A malformed private JSON document may appear in parser errors.
    const code=error?.code
    insist(false,['APPROVAL','SCOPE','STALE','CANCELLED','CHANGED'].includes(code)?code:'RECHECK')
  }
}
