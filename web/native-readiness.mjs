// Owner-only preflight. No platform, model, challenge, meter or order mutation.
// This file returns only enumerated diagnostics. It never grants authority.
import {join} from 'node:path'
import {adapterFor} from './adapter-registry.mjs'
import {directory,registration} from './lab-entry.mjs'
import {inspectLocks} from './project-lock.mjs'
import {localSnapshot} from './engineering-contract.mjs'
import {verifyBundle} from './engineering-bundle.mjs'
import {checkAssembly} from './project-acceptance.mjs'
import {verifyTree} from './project-candidate.mjs'
import {insist} from './studio-delegate.mjs'

const json=JSON.stringify
const fixed=Object.freeze({readOnly:true,authorized:false,accepted:false,canAccept:false,modelCalls:0,
  remoteChecked:false,platform:false,device:false,testsExecuted:false,proofConsumed:false})
const plain=o=>o&&Object.getPrototypeOf(o)===Object.prototype
const known=new Set(['ASSET_UNRESOLVED','ASSET_ADDRESS','ASSET_EMPTY','ASSET_PATH',
  'PROOF','SCOPE','UNSUPPORTED','ROUTING','MISSING_FILE'])
const trustIssues=new Set(['VERIFIER_REQUIRED','VERIFIER_CHANGED','CHALLENGE','EXPIRED',
  'REPLAYED','SIGNATURE','READBACK','DEVICE_REQUIRED','NATIVE_BUILD','INTERACTION_REQUIRED',
  'INTERACTION_FAILED','ATTESTATION'])

export async function nativeReadiness({owner,profile,candidate,approval,receipt,paired=false,source,engineeringOnly=false}){
  const service=adapterFor(profile.id)
  insist(service?.surfaces?.length&&receipt.adapter===service.id&&
    receipt.candidate===candidate.version&&receipt.count===candidate.files.size,'SCOPE')
  const blockers=[]
  if(receipt.localOnly)blockers.push('LOCAL_IMPORTS')
  if(receipt.offlineProof)blockers.push('OFFLINE_PROOF')
  if(paired)blockers.push('PAIRED_BODY')
  if(receipt.partialReplay)blockers.push('PARTIAL_REPLAY')
  if(receipt.partial!==false)blockers.push('INCOMPLETE')
  // Repeat the unassisted inspection used by nativeGate, never the offline one.
  const inspection=await service.inspect({files:candidate.files})
  if(inspection.ok!==true)blockers.push(known.has(inspection.code)?inspection.code:'STRUCTURE')
  let replan
  if(source&&(blockers.length||engineeringOnly)){
    const {nextScope}=await import('./native-replan.mjs')
    replan=await nextScope({profile,candidate,receipt,inspection,service,source,engineeringOnly})
  }
  // The engineering command ends at the local evidence boundary. It never
  // consults a verifier store, attempts a challenge, or unlocks acceptance.
  if(engineeringOnly){
    const next=receipt.partial!==false?'VERIFY_INDEX_COVERAGE':
      replan?.stages[0]??(blockers.length?'REVIEW_NATIVE_STRUCTURE':'VERIFY_BOTH_SURFACES')
    return {...fixed,status:blockers.length?'blocked':'checked',stage:'ENGINEERING_CHECKS',
      next,blockers,...(replan?{replan}:{}),scope:receipt.seal?'composition':'project',
      files:candidate.files.size,nativeStructure:inspection.ok===true,verifierChecked:false,
      laterRequires:['PLATFORM_PROOF','DEVICE_PROOF']}
  }
  let pinned=false,witnessIssue
  try{
    // Read only. Never invoke the challenge creation / consumption function.
    const {verifier}=await import('./native-attestation.mjs')
    const witness=await verifier({owner,profile,approval,candidate,service})
    pinned=true
    if(!blockers.length&&(await witness.preflight())?.pending)witnessIssue='WITNESS_PENDING'
  }catch(e){
    witnessIssue=trustIssues.has(e.code)?e.code:'ATTESTATION'
  }
  if(witnessIssue)blockers.push(witnessIssue)
  const next=receipt.localOnly||receipt.offlineProof?'REPLAN_NATIVE_INPUTS':
    receipt.partialReplay||paired?'REPLAN_FULL_MODULE':
    receipt.partial!==false||!inspection.ok?'REVIEW_NATIVE_STRUCTURE':
    !pinned?'CONNECT_INDEPENDENT_VERIFIER':witnessIssue==='WITNESS_PENDING'?'WAIT_FOR_DEVICE':
    witnessIssue?'REVIEW_WITNESS':'SEPARATE_NATIVE_APPROVAL'
  return {...fixed,status:blockers.length?'blocked':'checked',next,blockers,...(replan?{replan}:{}),
    scope:receipt.seal?'composition':'project',files:candidate.files.size,
    nativeStructure:inspection.ok===true,verifierPinned:pinned}
}

export async function auditNative({account,ctx,project,registry,root,approval,input,signal,
  record,restore,optional,live,delivery,engineeringOnly=false}){
  const {owner,id,home}=account
  const activity=async()=>{
    const active=await optional(join(root,'active.json'))
    return {...await inspectLocks(root,join(owner,'.maoe-independent'),project.identity),
      marker:!active?'ABSENT':live(active.pid)?'LIVE':'STALE'}
  }
  const prior=await activity()
  if(prior.marker!=='ABSENT'||Object.values(prior).includes('BUSY'))
    return {...fixed,status:'busy',next:'WAIT_SLOT',blockers:['BUSY']}
  const dir=join(root,approval),saved=new Map()
  const load=async key=>{
    signal?.throwIfAborted()
    const folder=join(root,key)
    const {meta,state}=await record(folder,id,key)
    insist(meta.stamp.root===project.identity&&state&&!state.pending&&!state.continuation&&
      !await optional(join(folder,'stop.json')),'STALE')
    const {spec}=meta
    const patch=spec.acceptance==='patch'
    insist(patch?state.status==='accepted'&&state.steps?.at(-1)?.phase==='accept'&&
      state.steps.at(-1).ok===true:spec.acceptance==='project'&&state.status==='needs_review','STALE')
    const snapshot=await localSnapshot(account,meta)
    insist(snapshot.summary.match&&json(snapshot.profile)===json(project),'CHANGED')
    const run={approval:key,stamp:meta.stamp,spec,base:snapshot.base,profile:project,proof:snapshot.proof}
    const files=await restore(folder,state.frame,run)
    // Same verification as the formal gate. Git only runs in a disposable
    // local directory, with no hooks, remotes, provider or project scripts.
    const bundle=await verifyBundle(delivery(run,join(folder,'release'),files))
    insist(json(bundle)===json(state.bundle),'CHANGED')
    const token=json([meta,state,snapshot.observed])
    if(saved.has(key))insist(saved.get(key)===token,'CHANGED')
    saved.set(key,token)
    return {run,files,frame:state.frame,state}
  }
  const stable=async()=>{
    const current=await ctx()
    insist(current.linked&&current.id===id&&current.home===home&&current.owner===owner&&
      json(await registration(join(registry,'project.json')))===json(project)&&
      await directory(project.root,false)===project.identity&&json(prior)===json(await activity()),'CHANGED')
    signal?.throwIfAborted()
  }
  const guard=async()=>{
    await stable()
    for(const key of saved.keys())await load(key)
    await stable()
  }
  insist(plain(input)&&Object.keys(input).length===1,'INPUT')
  let result
  if(Object.hasOwn(input,'composition')){
    const c=input.composition
    insist(plain(c)&&typeof c.confirm==='string'&&
      Object.keys(c).every(k=>['confirm','base','blocks','deployment','supplement',
        'buildInputs','offlineProof','localImports'].includes(k)),'INPUT')
    const {compose}=await import('./composition.mjs')
    result=await compose({primary:approval,input:{...c,check:true},dir,signal,owner,
      auditNative:true,engineeringOnly,guard,load:async key=>{
        const entry=await load(key)
        insist(entry.run.spec.acceptance==='patch','SCOPE')
        return entry
      }})
  }else{
    insist(input.project===true&&Object.hasOwn(input,'project'),'INPUT')
    const {run,files,state}=await load(approval)
    insist(run.spec.acceptance==='project'&&state.evidence?.scope==='project','SCOPE')
    const candidate=await checkAssembly(run,dir,files,state.evidence)
    result=await nativeReadiness({owner,profile:project,candidate,approval,receipt:state.evidence,engineeringOnly})
    await guard()
    await verifyTree(join(dir,'candidate'),candidate)
  }
  await stable()
  return result
}
