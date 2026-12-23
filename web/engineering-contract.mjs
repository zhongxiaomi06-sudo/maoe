// Host side only. Paths come from the validated project registration and
// a frozen, owner-approved list. The model cannot request more context.
import {dirname,join} from 'node:path'
import {directory,registration} from './lab-entry.mjs'
import {clean,selectedSource} from './project-files.mjs'
import {gitBaseline} from './git-policy.mjs'
import {createIntake} from './intake.mjs'
import {cloudProject} from './cloud-git.mjs'
import {validateUI} from './engineering-ui.mjs'
import {moduleTarget} from './project-tests.mjs'
import {digest,insist,routes} from './studio-delegate.mjs'

import {projectProof} from './project-proof.mjs'
import {policy,caps} from './engineering-policy.mjs'
import {adapterFor} from './adapter-registry.mjs'

const check=v=>insist(v,'INPUT')
const plain=v=>v&&typeof v==='object'&&!Array.isArray(v)
const field=(v,n)=>typeof v==='string'&&v.trim()&&clean(v)&&Buffer.byteLength(v)<=n
const uuid=/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i
const testPath=path=>path.endsWith('.test.mjs')
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
export const fingerprint=files=>Object.fromEntries(Object.keys(files).sort().map(k=>[k,digest(files[k])]))

function specOf(input,p){
  check(plain(input)&&input.project===p.id&&Object.keys(input).every(k=>
    ['project','sourceMode','goal','files','context','subscriptions','timeoutMs','maxRepairs','ui','feedbackId','acceptance','local'].includes(k)))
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
  check(files.every(f=>policy(p.id,f).writable)&&context.every(f=>policy(p.id,f).external))
  // Local evidence must also match the verified index exactly, never a free path.
  check(local.every(f=>f.split('/').every(part=>part&&!part.startsWith('.')&&!part.includes('\\'))))
  check(Buffer.byteLength(JSON.stringify(input))<=30000&&Buffer.byteLength(JSON.stringify([goal,files,ui]))<=16500)
  const tests=context.filter(testPath)
  if(!tests.length){
    const proposed=join(dirname(files[0]),'maoe.test.mjs')
    // A host-generated test is staged only. A root-level test need not be
    // indexed, but it must be absent and is never opened in the original.
    check(subscriptions.codex+subscriptions.kimi>=3)
    paths.push(proposed)
    tests.push(proposed)
  }
  const lower=[...paths,...local].map(f=>f.toLowerCase())
  check(lower.length<=caps.paths&&new Set(lower).size===lower.length&&!lower.some(a=>lower.some(b=>a.startsWith(b+'/'))))
  if(paths.some(p=>p.endsWith('.html'))||ui!==undefined){
    check(ui&&validateUI(ui,paths)&&field(JSON.stringify(ui),4000))
    check(paths.filter(p=>p.endsWith('.html')).length===1)
  }
  // TSX and CSS syntax alone cannot satisfy the functional target gate.
  insist(files.some(moduleTarget)||(ui&&files.some(f=>/\.(?:html|css)$/.test(f))),'TEST_TARGET')
  return {project:p.id,sourceMode,goal,files,context,local,acceptance,subscriptions:{kimi:subscriptions.kimi,codex:subscriptions.codex},
    timeoutMs,maxRepairs,...(ui?{ui}:{}),...(feedbackId?{feedbackId}:{}),tests}
}

async function registered(account){
  const dir=join(account.home,'.maoe-independent','intake','projects',account.id)
  await directory(dir)
  const p=await registration(join(dir,'project.json'))
  insist(p.id===account.id&&p.parked===false&&Array.isArray(p.include)&&
    await directory(p.root,false)===p.identity,'SCOPE')
  return p
}
async function capture(p,spec){
  const git=await gitBaseline(p.root)
  const proof=await projectProof(p)
  const index=new Map(proof.files.map(({path,hash})=>[path,hash]))
  insist(spec.local.every(f=>index.has(f)),'MISSING')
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
export async function contract(account,input,remote=cloudProject){
  const p=await registered(account)
  const spec=specOf(input,p)
  const intake=createIntake(join(account.home,'.maoe-independent','intake'),p.id==='maoe'?p.root:undefined)
  const ticket=spec.feedbackId?await intake.feedback(p.id,spec.feedbackId):null
  const {base,git,hashes,binding,proof}=await capture(p,spec)
  const cloud=await remote(p,git,{owner:account.owner})
  insist(cloud.verified===true&&Number.isSafeInteger(cloud.repository),'CLOUD_REQUIRED')
  const stamp={version:3,binding,project:p.id,root:p.identity,include:p.include,git,hashes,ticket,
    repository:cloud.repository,remote:cloud.full,models:routes}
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
  return {spec,stamp,base,approval,verify,profile:p,proof}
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
