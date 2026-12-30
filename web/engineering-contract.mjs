// Host side only. Paths come from the validated project registration and
// a frozen, owner-approved list. The model cannot request more context.
import {dirname,join} from 'node:path'
import {lstat} from 'node:fs/promises'
import {directory,registration} from './lab-entry.mjs'
import {clean,selectedSource} from './project-files.mjs'
import {gitBaseline,gitBoundary} from './git-policy.mjs'
import {createIntake} from './intake.mjs'
import {cloudProject} from './cloud-git.mjs'
import {validateUI} from './engineering-ui.mjs'
import {moduleTarget} from './project-tests.mjs'
import {digest,insist,routes} from './studio-delegate.mjs'

import {projectProof} from './project-proof.mjs'
import {redSpec,originalWrapper} from './baseline-gate.mjs'
import {policy,caps} from './engineering-policy.mjs'
import {adapterFor} from './adapter-registry.mjs'
import {testProtocol} from './engineering-test-format.mjs'

const check=v=>insist(v,'INPUT')
const plain=v=>v&&typeof v==='object'&&!Array.isArray(v)
const field=(v,n)=>typeof v==='string'&&v.trim()&&clean(v)&&Buffer.byteLength(v)<=n
const uuid=/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i
const testPath=path=>path.endsWith('.test.mjs')
const game='src/desktop/game.js',entry='src/desktop/index.html',style='src/desktop/style.css'
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
export const fingerprint=files=>Object.fromEntries(Object.keys(files).sort().map(k=>[k,digest(files[k])]))

function specOf(input,p,preview=false){
  check(plain(input)&&input.project===p.id&&Object.keys(input).every(k=>
    ['project','sourceMode','goal','files','context','subscriptions','timeoutMs','maxRepairs','ui','feedbackId','acceptance','local','implementationEffort','red','testProtocol','desktop','desktopOutput','priorRevision'].includes(k)))
  const desktop=Object.hasOwn(input,'desktop')
  const implementationEffort=Object.hasOwn(input,'implementationEffort')?input.implementationEffort:undefined
  check(implementationEffort===undefined||implementationEffort==='low')
  const {goal,files,context=[],local=[],acceptance='patch',subscriptions,timeoutMs,maxRepairs,sourceMode='contract',ui,feedbackId}=input
  check(field(goal,3000)&&(!feedbackId?feedbackId===undefined:uuid.test(feedbackId)))
  check(['contract','scoped'].includes(sourceMode)&&Array.isArray(files)&&files.length&&Array.isArray(context))
  check(sourceMode==='scoped'||context.length===0)
  check(plain(subscriptions)&&Object.keys(subscriptions).sort().join(',')==='codex,kimi'&&
    Object.values(subscriptions).every(n=>Number.isInteger(n)&&n>=1&&n<=6))
  check(Number.isInteger(timeoutMs)&&timeoutMs>=30000&&timeoutMs<=3600000&&
    Number.isInteger(maxRepairs)&&maxRepairs>=0&&maxRepairs<=3)
  check(['patch','project'].includes(acceptance)&&Array.isArray(local))
  const paths=[...files,...context]
  check(paths.length+local.length<=caps.paths&&[...paths,...local].every(f=>
    typeof f==='string'&&f.length<=400&&f.normalize()===f&&p.include.includes(f.split('/')[0])))
  // A fixed, absent-only entry in an anonymous patch. No HTML grant for
  // scoped input, project assembly, or the platform adapter itself.
  if(desktop)check(input.desktop===true&&sourceMode==='contract'&&acceptance==='patch'&&
    !context.length&&!local.length&&!Object.hasOwn(input,'red')&&files.includes(game)&&
    files.every(f=>[game,entry,style].includes(f))&&(!files.includes(style)||files.includes(entry)))
  check(files.every(f=>(desktop&&f===entry)||policy(p.id,f,p).writable)&&
    context.every(f=>policy(p.id,f,p).external))
  // Local evidence must also match the verified index exactly, never a free path.
  check(local.every(f=>f.split('/').every(part=>part&&!part.startsWith('.')&&!part.includes('\\'))))
  check(Buffer.byteLength(JSON.stringify(input))<=30000&&Buffer.byteLength(JSON.stringify([goal,files,ui]))<=16500)
  const tests=context.filter(testPath)
  check(!Object.hasOwn(input,'testProtocol')||input.testProtocol===testProtocol&&!tests.length)
  const versioned=!tests.length&&(preview||input.testProtocol===testProtocol)
  const strict=Object.hasOwn(input,'desktopOutput')
  if(strict)check(desktop&&versioned&&(input.desktopOutput==='write-only-v1'||
    (input.desktopOutput==='write-only-v2'&&files.length===1&&files[0]===game&&!ui)||
    (input.desktopOutput==='page-v2'&&files.length===3&&ui)))
  const prior=Object.hasOwn(input,'priorRevision')
  if(prior){
    const link=input.priorRevision
    check(desktop&&implementationEffort==='low'&&!feedbackId&&(ui||files.length===1)&&
      maxRepairs===0&&subscriptions.codex===1&&subscriptions.kimi===1&&
      plain(link)&&Object.keys(link).join(',')==='approval,proof'&&
      Object.values(link).every(v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)))
  }
  if(implementationEffort)insist(subscriptions.codex>=((tests.length||prior)?1:2),'BUDGET')
  if(!tests.length){
    const proposed=join(dirname(files[0]),'maoe.test.mjs')
    // A host-generated test is staged only. A root-level test need not be
    // indexed, but it must be absent and is never opened in the original.
    check(prior||subscriptions.codex+subscriptions.kimi>=3)
    paths.push(proposed)
    tests.push(proposed)
  }
  const lower=[...paths,...local].map(f=>f.toLowerCase())
  check(lower.length<=caps.paths&&new Set(lower).size===lower.length&&!lower.some(a=>lower.some(b=>a.startsWith(b+'/'))))
  if(paths.some(p=>p.endsWith('.html'))||ui!==undefined){
    check(ui&&validateUI(ui,paths)&&field(JSON.stringify(ui),4000))
    check(paths.filter(p=>p.endsWith('.html')).length===1)
    if(desktop)check(ui.entry===entry&&ui.steps.some(({action},i)=>
      (action==='click'||action==='fill')&&ui.steps.slice(i+1).some(s=>s.action==='text'||s.action==='visible')))
  }
  // TSX and CSS syntax alone cannot satisfy the functional target gate.
  insist(files.some(moduleTarget)||(ui&&files.some(f=>/\.(?:html|css)$/.test(f))),'TEST_TARGET')
  return {project:p.id,sourceMode,goal,files,context,local,acceptance,subscriptions:{kimi:subscriptions.kimi,codex:subscriptions.codex},
    timeoutMs,maxRepairs,...(ui?{ui}:{}),...(feedbackId?{feedbackId}:{}),...(implementationEffort?{implementationEffort}:{}),...redSpec(input,p),...(desktop?{desktop:true}:{}),
    ...(strict?{desktopOutput:input.desktopOutput}:{}),
    ...(prior?{priorRevision:input.priorRevision}:{}),...(versioned?{testProtocol}:{}),tests}
}

async function registered(account){
  const dir=join(account.home,'.maoe-independent','intake','projects',account.id)
  await directory(dir)
  const p=await registration(join(dir,'project.json'))
  insist(p.id===account.id&&p.parked===false&&!Object.hasOwn(p,'activationRequired')&&Array.isArray(p.include)&&
    await directory(p.root,false)===p.identity,'SCOPE')
  return p
}
async function capture(p,spec){
  const git=await gitBaseline(p.root)
  const proof=await projectProof(p)
  const index=new Map(proof.files.map(({path,hash})=>[path,hash]))
  insist(spec.local.every(f=>index.has(f)),'MISSING')
  // A named document must have a current proof row before selectedSource
  // opens it. Recheck the digest below after privacy and UTF-8 validation.
  if(p.documentIndex)insist(spec.context.every(f=>!f.endsWith('.md')||index.has(f)),'MISSING')
  const base={}
  for(const path of new Set([...spec.files,...spec.context,...spec.tests])){
    const absentOnly=spec.sourceMode==='contract'||spec.tests.includes(path)&&!spec.context.includes(path)
    const text=await selectedSource(p.root,path,{absentOnly})
    if(text===null){insist(!spec.context.includes(path),'MISSING');continue}
    // Synthetic contracts never send existing files. Generated tests cannot
    // replace a pre-existing file, even when it is absent from the context.
    insist(spec.sourceMode==='scoped'&&(!spec.tests.includes(path)||spec.context.includes(path)),'SCOPE')
    if(index.has(path))insist(index.get(path)===digest(text),'CHANGED')
    base[path]=text
  }
  insist(Buffer.byteLength(JSON.stringify(base))<=caps.base,'LIMIT')
  const binding={version:proof.version,count:proof.files.length,skipped:proof.skipped,
    adapter:adapterFor(p.id)?.id??null}
  return {base,git,hashes:fingerprint(base),binding,proof}
}
// Compare only the approved local inputs. No synthetic remote verification
// and no scan of files beyond the project registration.
export function checkLocalSpec(p,{spec,stamp}){
  const {tests,...input}=spec
  insist(stamp.version===3&&p.identity===stamp.root&&same(p.include,stamp.include)&&same(specOf(input,p),spec),'SCOPE')
}
export async function localBaseline(account,meta,drift=false,documentHash,original){
  const {summary,observed,git,binding,documentDiff}=await localSnapshot(account,meta,drift,documentHash,original)
  return {summary,observed,git,binding,documentDiff}
}
// Private host data for local diagnostics only. Never expose the captured
// source or proof in CLI output and never supply this snapshot to a provider.
export async function localSnapshot(account,meta,drift=false,documentHash,original){
  const {spec,stamp}=meta,p=await registered(account)
  checkLocalSpec(p,meta)
  const {git,hashes,binding,proof,base}=await capture(p,spec)
  const intake=createIntake(join(account.home,'.maoe-independent','intake'),p.id==='maoe'?p.root:undefined)
  const ticket=spec.feedbackId?await intake.feedback(p.id,spec.feedbackId):null
  const parts={git:same(git,stamp.git),binding:same(binding,stamp.binding),
    selected:same(hashes,stamp.hashes),models:same(routes,stamp.models),ticket:same(ticket,stamp.ticket)}
  const summary={parts,match:Object.values(parts).every(Boolean)}
  if(drift){
    const {classifyDrift}=await import('./engineering-drift.mjs')
    summary.drift=await classifyDrift(intake,p,stamp.binding,binding,proof.files,documentHash,original)
  }
  // Two captures can disagree even if both differ from the old approval.
  const documentDiff=[]
  if(!parts.git&&original&&stamp.git.head!==git.head){
    const next=new Map(proof.files.map(row=>[row.path,row.hash]))
    for(const {path,hash} of original){
      if(next.get(path)!==hash)documentDiff.push([path,[hash,next.get(path)]])
    }
  }
  return {summary,observed:digest(JSON.stringify({binding,git,hashes,ticket})),git,binding,documentDiff,
    proof,base,profile:p}
}

async function bindGitBoundary(account,p,stamp,spec,prior){
  if(spec.sourceMode!=='contract'||spec.acceptance!=='patch'||spec.local.length)return
  if(prior&&!Object.hasOwn(prior,'gitBoundary'))return
  if(!prior){
    const root=join(account.home,'.maoe-independent','engineering')
    const exists=file=>lstat(file).catch(e=>{if(e.code!=='ENOENT')throw e})
    const occupied=async key=>await exists(join(root,key))||await exists(join(root,'linked-'+key+'.json'))
    if(await occupied(digest(JSON.stringify({stamp,spec}))))return
    if(await occupied(digest(JSON.stringify({stamp:{...stamp,gitBoundary:null},spec})))){
      stamp.gitBoundary=null
      return
    }
  }
  stamp.gitBoundary=prior?.gitBoundary===null?null:await gitBoundary(p.root,stamp.git).catch(e=>{
    if(e.code!=='GIT_INVALID')throw e
    return null
  })
}

export async function contract(account,input,remote=cloudProject,prior){
  const p=await registered(account)
  if(prior)insist(same(prior.include,p.include),'SCOPE')
  // New approvals explicitly bind the prompt protocol. Older receipts must
  // continue to verify byte-for-byte against their original request.
  let spec=specOf(input,p,!prior)
  const intake=createIntake(join(account.home,'.maoe-independent','intake'),p.id==='maoe'?p.root:undefined)
  const ticket=spec.feedbackId?await intake.feedback(p.id,spec.feedbackId):null
  const {base,git,hashes,binding,proof}=await capture(p,spec)
  if(spec.red)await originalWrapper({spec,profile:p,proof})
  const cloud=await remote(p,git,{owner:account.owner})
  insist(cloud.verified===true&&Number.isSafeInteger(cloud.repository),'CLOUD_REQUIRED')
  const stamp={version:3,binding,project:p.id,root:p.identity,include:p.include,git,hashes,ticket,
    repository:cloud.repository,remote:cloud.full,models:routes}
  // Old approvals retain their original key. A witness cannot be backfilled
  // from today's repository for a previously approved order.
  // Do not let a new prompt revision mint a fresh budget for an already
  // previewed/failed order, including an older Git witness or linked grant.
  if(!prior&&spec.testProtocol){
    const old={...spec},witness={...stamp}
    delete old.testProtocol
    await bindGitBoundary(account,p,witness,old)
    const key=digest(JSON.stringify({stamp:witness,spec:old}))
    const root=join(account.home,'.maoe-independent','engineering')
    const used=async name=>lstat(join(root,name)).catch(e=>{if(e.code!=='ENOENT')throw e})
    if(await used(key)||await used('linked-'+key+'.json')){
      delete spec.testProtocol
      Object.assign(stamp,witness)
    }else await bindGitBoundary(account,p,stamp,spec,prior)
  }else await bindGitBoundary(account,p,stamp,spec,prior)
  // A new implementation prompt may only bind a fresh desktop preview.
  // Existing approvals, claims and child orders keep the original protocol.
  if(!prior&&spec.desktop&&spec.testProtocol){
    insist(!Object.hasOwn(input,'desktopOutput'),'SCOPE')
    const key=digest(JSON.stringify({stamp,spec}))
    const root=join(account.home,'.maoe-independent','engineering')
    const occupied=async name=>lstat(join(root,name)).catch(e=>{if(e.code!=='ENOENT')throw e})
    if(!await occupied(key)&&!await occupied('linked-'+key+'.json')){
      spec=specOf({...input,desktopOutput:'write-only-v1'},p,true)
      // A previous v1 preview or its linked allocation still owns the budget.
      const previous=digest(JSON.stringify({stamp,spec}))
      const next=spec.files.length===1?'write-only-v2':spec.files.length===3&&spec.ui?'page-v2':null
      if(next&&!await occupied(previous)&&!await occupied('linked-'+previous+'.json'))
        spec=specOf({...input,desktopOutput:next},p,true)
    }
  }
  const approval=digest(JSON.stringify({stamp,spec}))
  async function verify(current,online=false){
    insist(current.linked&&current.home===account.home&&current.id===account.id&&current.owner===account.owner,'SCOPE')
    const next=await registered(current)
    insist(p.identity===next.identity&&p.root===next.root&&same(p.include,next.include),'CHANGED')
    const now=await capture(next,spec)
    insist(same(now.git,git)&&same(now.hashes,hashes)&&same(now.binding,binding),'CHANGED')
    if(ticket)insist(same(ticket,await intake.feedback(p.id,spec.feedbackId)),'FEEDBACK')
    if(online){
      const seen=await remote(next,git,{owner:current.owner})
      insist(seen.verified&&seen.repository===stamp.repository&&seen.full===stamp.remote,'CLOUD_MISMATCH')
      insist(same(await gitBaseline(next.root),git),'CHANGED')
    }
  }
  // Owner is trusted host context. Never include it in the contract or prompt.
  return {spec,stamp,base,approval,verify,profile:p,proof,owner:account.owner}
}

export function mergeFiles(current,changes,spec){
  insist(plain(changes)&&Object.keys(changes).length>0,'NO_CHANGE')
  let modified=false
  const files={...current}
  for(const [path,text] of Object.entries(changes)){
    insist(spec.files.includes(path)&&field(text,caps.file),'SCOPE')
    if(files[path]!==text)modified=true
    files[path]=text
  }
  insist(modified&&spec.files.every(path=>Object.hasOwn(files,path)),'NO_CHANGE')
  insist(Buffer.byteLength(JSON.stringify(files))<=caps.assembled,'LIMIT')
  return files
}
