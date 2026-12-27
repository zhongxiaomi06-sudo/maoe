// Owner-only. Planning has no lock, network, state mutation or dispatch.
// Both the original approval and the new binding must remain verifiable.
import {join} from 'node:path'
import {lstat,readdir} from 'node:fs/promises'
import {localBaseline,mergeFiles} from './engineering-contract.mjs'
import {frozenTest} from './engineering-failures.mjs'
import {directory,registration} from './lab-entry.mjs'
import {privateText,readKimiReceipt,readCodexReceipt} from './engineering-receipts.mjs'
import {caps} from './engineering-policy.mjs'
import {testProtocol} from './engineering-test-format.mjs'
import {digest,insist,save} from './studio-delegate.mjs'
import {proofVersion} from './doc-index.mjs'
import {gitBoundary,verifyDocumentCommit} from './git-policy.mjs'

const json=JSON.stringify
const sha=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)
const present=p=>lstat(p).then(()=>true,e=>{if(e.code==='ENOENT')return false;throw e})
const indexPath=dir=>join(dir,'approved-index.json')
const read=async(file,max)=>JSON.parse(await privateText(file,max))
const maxIndex=16*1024*1024
const targetPath=(root,to)=>join(root,'linked-'+to+'.json')
const receiptPath=(dir,seal)=>join(dir,'continuation-'+seal+'.json')
async function exclusive(file,value,max){
  const text=json(value)
  insist(Buffer.byteLength(text)<=max,'LIMIT')
  await save(file,text).catch(async e=>{
    if(e.code!=='EEXIST')throw e
    insist(json(await read(file,max))===text,'CHANGED')
  })
}

export async function saveIndex(dir,run){
  const rows=run.proof.files
  insist(proofVersion(run.profile,rows)===run.stamp.binding.version,'CHANGED')
  await exclusive(indexPath(dir),rows,maxIndex)
}
export async function approvedIndex(dir,meta,profile){
  if(!await present(indexPath(dir)))return
  const rows=await read(indexPath(dir),maxIndex)
  insist(Array.isArray(rows)&&rows.length===meta.stamp.binding.count&&
    proofVersion(profile,rows)===meta.stamp.binding.version,'RECHECK')
  return rows
}
export function confirmOptions(input){
  insist(input&&typeof input==='object'&&sha(input.confirm)&&
    Object.keys(input).every(k=>['confirm','operation','previous','reapproveGit'].includes(k))&&
    (!Object.hasOwn(input,'reapproveGit')||sha(input.reapproveGit))&&
    (!Object.hasOwn(input,'previous')||sha(input.previous))&&
    ['retryTruncatedAfterWait','retryTruncated','retryReserved','retryAfterWait'].includes(input.operation),'INPUT')
  return {shortRepair:input.operation.startsWith('retryTruncated'),creditWait:input.operation.endsWith('AfterWait')}
}

function refusal({parts,match,drift},spec){
  if(!parts.models||!parts.ticket||!drift.fields.adapter)return 'PERMISSIONS'
  if(!parts.selected)return 'REPLAN'
  if(match)return 'UNCHANGED'
  if(!drift.changes)return 'NO_PROOF'
  const {added,removed,changed}=drift.changes
  const classes=new Set([...Object.keys(added),...Object.keys(removed),...Object.keys(changed)])
  if(classes.has('AGENTS'))return 'PERMISSIONS'
  if(['ASSET','STYLE','DEPENDENCY','CONFIG','ROUTE'].some(k=>classes.has(k)))return 'REBUILD'
  if(!drift.fields.skipped||!drift.fields.count||(!classes.size&&!parts.binding)||Object.keys(added).length||
     Object.keys(removed).length||[...classes].some(k=>!['DESIGN','README','HANDOFF'].includes(k)))return 'REPLAN'
  if(spec.sourceMode!=='contract'||spec.context.length||spec.local.length||spec.acceptance!=='patch')return 'REPLAN'
}

async function gitTransition(project,stamp,local){
  if(!stamp.gitBoundary||!stamp.git||stamp.git.identity!==local.git.identity)return
  try{
    const boundary=await gitBoundary(project.root,local.git)
    if(json(boundary)!==json(stamp.gitBoundary))return
    if(stamp.git.head===local.git.head)return 'METADATA'
    if(boundary.index!=='TREE'||!local.documentDiff.length)return
    await verifyDocumentCommit(project.root,stamp.git.head,local.git.head,new Map(local.documentDiff))
    return 'DOCUMENT_COMMIT'
  }catch(e){
    if(e.code!=='GIT_INVALID')throw e
  }
}

// A generated-test protocol revision never supplies a second call budget.
// Keep the original key order (testProtocol immediately before tests), and
// check the same Git shape as well as both older witness formats.
async function occupiedAlias(root,project,stamp,spec,key){
  const contracts=[spec],variants=[stamp]
  if(spec.tests.length===1&&!spec.context.includes(spec.tests[0])){
    const {tests,...other}=spec
    if(Object.hasOwn(other,'testProtocol'))delete other.testProtocol
    else other.testProtocol=testProtocol
    contracts.push({...other,tests})
  }
  if(spec.sourceMode==='contract'&&spec.acceptance==='patch'&&!spec.local.length){
    const {gitBoundary:witness,...legacy}=stamp
    if(witness!==undefined)variants.push(legacy)
    if(witness!==null)variants.push({...legacy,gitBoundary:null})
    if(!witness){
      const current=await gitBoundary(project.root,stamp.git).catch(e=>{
        if(e.code!=='GIT_INVALID')throw e
      })
      if(current)variants.push({...legacy,gitBoundary:current})
    }
  }
  for(const shape of variants)for(const contract of contracts){
    const alt=digest(json({stamp:shape,spec:contract}))
    if(alt!==key&&(await present(join(root,alt))||await present(targetPath(root,alt))))return true
  }
  return false
}

// The same reservation validator is used by the unchanged-baseline CLI.
// Recompute from disk at confirmation, after both locks and again after remote I/O.
export async function planContinuation({account,project,root,dir,meta,state,previous,validate,requestText}){
  const {spec,stamp,approval:from}=meta
  const blocked=reason=>({summary:{status:'blocked',reason}})
  if(await present(join(dir,'stop.json')))return blocked('STOPPED')
  if(state?.status!=='check_usage'||state.reservedRetry||state.continuation||
    !['LIMIT','UNAVAILABLE'].includes(state.code)||state.steps?.length!==2||
    state.steps[1].ok!==false||state.author||state.feedback||state.bundle||
    state.pending?.hash||json(state.pending)!==json(state.steps[1]))return blocked('INELIGIBLE')
  const rows=await approvedIndex(dir,meta,project)
  const local=await localBaseline(account,meta,true,previous,rows)
  const incomplete=[stamp.binding,local.binding].some(b=>b.skipped?.linked!==0||b.skipped?.large!==0)
  const reason=incomplete?'NO_PROOF':refusal(local.summary,spec)
  const {changes,evidence}=local.summary.drift
  const result={...local,summary:{...local.summary,status:'blocked',reason,evidence}}
  if(reason)return result
  const gitChanged=!local.summary.parts.git
  const transition=gitChanged?await gitTransition(project,stamp,local):undefined
  if(gitChanged&&!transition)return {...result,summary:{...result.summary,reason:'REPLAN',gitProof:'UNPROVEN'}}
  const short=state.code==='LIMIT',credit=Date.now()>=state.deadline
  const operation=short?(credit?'retryTruncatedAfterWait':'retryTruncated'):(credit?'retryAfterWait':'retryReserved')
  const creditMs=credit?Math.min(900000,state.deadline-state.updated):0
  if(!Number.isSafeInteger(state.updated)||state.updated<meta.at||state.updated>=state.deadline||
    state.deadline>state.updated+spec.timeoutMs)return blocked('BUDGET')
  const test=await frozenTest(dir,state.steps[0],requestText('test',spec,{}))
  const {fail,req,current}=await validate({shortRepair:short,creditWait:credit},dir,state,{spec,base:{}})
  insist(json(current)===json({[spec.tests[0]]:test}),'RECHECK')
  if((await readdir(dir)).some(name=>/^(?:test|implement|review)-\d+\./.test(name)&&
      !/^(?:test-1|implement-2)\./.test(name)))return blocked('INELIGIBLE')
  const nextStamp={...stamp,binding:local.binding,git:local.git}
  const to=digest(json({stamp:nextStamp,spec}))
  if(await occupiedAlias(root,project,nextStamp,spec,to))return blocked('LINKED_ORDER')
  const target=join(root,to)
  if(await present(target)){
    await directory(target)
    if(await present(join(target,'state.json'))||await present(join(target,'stop.json')))return blocked('LINKED_ORDER')
  }
  const plan={version:1,from,to,binding:local.binding,operation,creditMs,changes,evidence,
    ...(gitChanged?{git:local.git,transition}:{}),
    original:digest(json(state)),failure:digest(json([req,fail])),frame:state.frame,
    previous:previous??null}
  const seal=digest(json(plan))
  const link={...plan,seal}
  const receipt={link,original:state}
  const granted=await present(join(dir,'reserved-retry.json'))
  for(const [file,value,max] of [[targetPath(root,to),{from,to},65536],[receiptPath(dir,seal),receipt,131072]]){
    if(await present(file)){
      if(json(await read(file,max))!==json(value))return blocked('LINKED_ORDER')
    }else if(granted)return blocked('INELIGIBLE')
  }
  if(granted){
    const prior=await registration(join(dir,'reserved-retry.json'))
    if(prior.continuation!==seal)return blocked('INELIGIBLE')
  }
  return {...local,link,summary:{status:'confirm_required',operation,creditMs,changes,evidence,seal,
    ...(gitChanged?{reapproveGit:to,gitProof:transition}:{}),
    frozen:true,remaining:{kimi:spec.subscriptions.kimi-1,codex:spec.subscriptions.codex-1},
    limit:{implementation:1,review:1},partial:short}}
}

export async function reserveLink(root,dir,link,original){
  insist(digest(json(original))===link.original,'CHANGED')
  // A process can stop before the exclusive grant. Archive by seal: a later
  // expired-wait proposal requires a new confirmation but no old grant is reset.
  await exclusive(receiptPath(dir,link.seal),{link,original},131072)
  await exclusive(targetPath(root,link.to),{from:link.from,to:link.to},65536)
}
export async function assertUnlinked(root,{approval,stamp,spec,profile}){
  insist(!await present(targetPath(root,approval))&&
    !await occupiedAlias(root,profile,stamp,spec,approval),'LINKED_ORDER')
}
export async function bindRun(root,dir,run,meta,state,requestText,proposed){
  const {approval}=meta
  const link=proposed??state?.continuation
  if(!link){
    insist(run.approval===approval&&!state?.reservedRetry?.continuation,'CHANGED')
    const marker=join(dir,'reserved-retry.json')
    if(await present(marker))insist(!(await registration(marker)).continuation,'CHANGED')
    return run
  }
  const {seal,...plan}=link
  insist(plan.from===approval&&plan.to===run.approval&&plan.version===1&&seal===digest(json(plan))&&
    json({...meta.stamp,binding:plan.binding,git:plan.git??meta.stamp.git})===json(run.stamp),'CHANGED')
  if(!proposed){
    const saved=await read(receiptPath(dir,seal),131072)
    const target=await registration(targetPath(root,plan.to))
    const grant=await registration(join(dir,'reserved-retry.json'))
    insist(json(saved.link)===json(link)&&digest(json(saved.original))===plan.original&&
      target.to===plan.to&&target.from===approval&&state.reservedRetry?.continuation===seal&&
      json(state.reservedRetry)===json(grant)&&grant.frame===plan.frame,'RECHECK')
    const prior=saved.original
    const originalDeadline=plan.creditMs?grant.at+plan.creditMs:prior.deadline
    const req=await registration(join(dir,'implement-2.request.json'))
    const fail=await registration(join(dir,'implement-2.failure.json'))
    insist(prior.frame===grant.frame&&state.deadline===originalDeadline&&
      state.repairs===1&&state.tester==='codex'&&prior.steps.length===2&&grant.approval===approval&&
      digest(json([req,fail]))===plan.failure&&json(state.steps.slice(0,2))===
        json([prior.steps[0],{...prior.steps[1],unconfirmed:true}]),'RECHECK')
    const test=await frozenTest(dir,state.steps[0],requestText('test',meta.spec,{}))
    const frozen={[meta.spec.tests[0]]:test}
    insist(digest(json(frozen))===grant.frame&&
      json(await registration(join(dir,grant.frame+'.files.json'),caps.assembled))===json(frozen)&&
      await privateText(join(dir,'implement-2.task.md'),caps.prompt)===requestText('implement',meta.spec,frozen)&&
      !await present(join(dir,'implement-2.receipt.json'))&&!await present(join(dir,'implement-2.txt')),'RECHECK')
    if(state.phase==='implement'){
      insist(state.frame===grant.frame&&!state.feedback&&!state.author&&
        (!state.pending||state.pending.node==='implement-3'&&state.pending.id==='kimi')&&
        state.steps.length===(state.pending?3:2),'RECHECK')
    }else{
      insist(['validate','review','package'].includes(state.phase),'RECHECK')
      const step=state.steps[2]
      insist(step?.ok===true&&step.node==='implement-3'&&step.phase==='implement'&&
        step.id==='kimi'&&state.author==='kimi'&&step.effort===(grant.shortRepair?'low':meta.spec.implementationEffort),'RECHECK')
      const prompt=requestText('implement',meta.spec,frozen,undefined,grant.shortRepair)
      const {text}=await readKimiReceipt(dir,step,prompt)
      const expected=mergeFiles(frozen,JSON.parse(text).files,meta.spec)
      insist(digest(json(expected))===state.frame,'RECHECK')
      if(state.phase==='validate'){
        insist(state.steps.length===3&&!state.pending&&!state.feedback,'RECHECK')
      }else{
        const checks=meta.spec.ui?['tests','ui']:['tests']
        const pos=3+checks.length,node='review-'+(pos+1)
        const reports=state.steps.slice(3,pos)
        insist(checks.every((name,i)=>reports[i]?.phase===name&&reports[i].ok===true&&!reports[i].id)&&
          json(reports.map(s=>s.report))===json(state.feedback),'RECHECK')
        if(state.phase==='review'){
          insist(state.steps.length===pos+(state.pending?1:0)&&
            (!state.pending||state.pending.id==='codex'&&state.pending.node===node),'RECHECK')
        }else{
          const review=state.steps[pos],accepted=state.status==='accepted'
          insist(!state.pending&&review?.id==='codex'&&review.node===node&&review.ok===true&&
            review.phase==='review'&&state.steps.length===pos+1+(state.bundle?1:0)+(accepted?1:0)&&
            (!state.bundle||state.steps[pos+1]?.phase==='package'&&state.steps[pos+1].ok===true)&&
            (!accepted||state.steps.at(-1).phase==='accept'&&state.steps.at(-1).ok===true),'RECHECK')
          const prompt=requestText('review',meta.spec,expected,state.feedback)
          const answer=JSON.parse((await readCodexReceipt(dir,review,prompt)).text)
          insist(answer.approved===true&&answer.reason===review.report,'RECHECK')
        }
      }
    }
  }
  // Address the original ledger only. verify() remains bound to the new capture.
  return {...run,approval}
}
