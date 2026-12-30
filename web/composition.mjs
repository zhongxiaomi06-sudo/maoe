// Owner CLI only. Build an immutable input for a check. No project
// path, replacement code, arbitrary command or acceptance flag from the caller.
import {join} from 'node:path'
import {lstat,mkdtemp,rename,rm} from 'node:fs/promises'
import {adapterFor} from './adapter-registry.mjs'
import {directory} from './lab-entry.mjs'
import {assemble,finalizeCandidate,materialize,verifyTree,inspectCandidate,incomplete} from './project-candidate.mjs'
import {supplementaryEvidence,buildEvidence,boundLocalImports} from './project-proof.mjs'
import {policy} from './engineering-policy.mjs'
import {applyBlocks} from './composition-blocks.mjs'
import {matchRedBlock} from './baseline-gate.mjs'
import {replayBlocks} from './composition-replay.mjs'
import {sameBodyTarget,preparePair} from './paired-bodies.mjs'
import {checkAssemblySyntax,moduleTarget} from './project-tests.mjs'
import {digest,insist} from './studio-delegate.mjs'

const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const json=JSON.stringify
function object(input,keys){
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).every(k=>keys.includes(k)),'INPUT')
}
function request(input,primary){
  object(input,['base','supplement','deployment','blocks','confirm','check','buildInputs','h5','h5Profile','native','localImports','offlineProof'])
  const {localImports}=input
  if(Object.hasOwn(input,'localImports'))insist(Array.isArray(localImports)&&!input.native,'SCOPE')
  const {base,supplement,deployment,blocks=[],confirm,check=false,buildInputs,h5=false,native=false}=input
  insist(typeof native==='boolean'&&(!native||confirm&&check&&!h5),'INPUT')
  insist(typeof h5==='boolean'&&(!h5||confirm&&check),'INPUT')
  const {h5Profile}=input
  if(Object.hasOwn(input,'h5Profile'))insist(h5&&typeof h5Profile==='string'&&/^[a-z][a-z0-9-]{0,47}$/.test(h5Profile),'INPUT')
  insist(hash(base)&&(!Object.hasOwn(input,'confirm')||hash(confirm))&&
    typeof check==='boolean'&&(!check||confirm)&&Array.isArray(blocks)&&blocks.length<=16,'INPUT')
  if(supplement!==undefined){
    object(supplement,['paths','version'])
    insist(Array.isArray(supplement.paths)&&supplement.paths.every(k=>typeof k==='string')&&hash(supplement.version),'INPUT')
  }
  if(deployment!==undefined)object(deployment,['order','source'])
  const entries=deployment?[deployment,...blocks]:blocks
  insist(entries.every(item=>hash(item?.order)&&typeof item.source==='string'),'INPUT')
  const orders=[...new Set(entries.map(item=>item.order))].sort()
  insist(orders.includes(primary)&&orders.length<=6,'SCOPE')
  const offlineProof=Object.hasOwn(input,'offlineProof')
  if(offlineProof)insist(input.offlineProof===true&&localImports?.length&&blocks.length&&
    !native&&deployment===undefined,'SCOPE')
  return {base,supplement,deployment,blocks,confirm,check,orders,buildInputs,h5,h5Profile,native,localImports,offlineProof}
}

async function inputs(profile,proof,supplement,buildInputs,localImports,options){
  const extra=new Map()
  if(supplement){
    const info=await supplementaryEvidence(profile,proof,supplement.paths,rows=>{
      for(const [name,bytes] of rows)extra.set(name,bytes)
    })
    insist(info.version===supplement.version,'CHANGED')
  }
  if(buildInputs!==undefined)await buildEvidence(profile,proof,buildInputs,rows=>{
    for(const [name,bytes] of rows){
      insist(!extra.has(name),'SCOPE')
      extra.set(name,bytes)
    }
  })
  if(localImports)for(const [name,bytes] of await boundLocalImports(profile,proof,localImports,options)){
    insist(!extra.has(name),'SCOPE')
    extra.set(name,bytes)
  }
  return extra
}

// Prove both edges, not just the one implied by a generated change. The
// pre-change importer must come from the proof or an already proven parent.
export async function verifyImportEdges(entries,original,files,signal,options){
  const {importsTarget}=await import('./local-import-edges.mjs')
  const paths=[...files.keys()],seen=new Set()
  for(const {path,from,sha256} of entries){
    signal?.throwIfAborted()
    const target=files.get(path),after=files.get(from),before=seen.has(from)?after:original.get(from)
    insist(target&&digest(target)===sha256&&before&&after&&!seen.has(path)&&!original.has(path),'SCOPE')
    const alias=options?.offlineBuild===true&&before.equals(after)
    insist(await importsTarget(from,before,path,signal,paths,alias),'IMPORT_UNPROVEN')
    if(!before.equals(after))insist(await importsTarget(from,after,path,signal,paths),'IMPORT_UNPROVEN')
    seen.add(path)
  }
  signal?.throwIfAborted()
}

export async function compose({primary,input,dir,signal,load,guard,owner,authorizeNative=false,faceCheck,auditNative=false,engineeringOnly=false,beforeConsume}){
  const req=request(input,primary)
  // The ordinary --compose contract can never authorize a platform call.
  insist(req.native===authorizeNative,'SCOPE')
  const {orders,base,supplement,blocks,deployment,confirm,check,buildInputs,h5}=req
  insist(!engineeringOnly||auditNative,'SCOPE')
  if(auditNative)insist(confirm&&check&&!h5&&!req.native&&!faceCheck&&!authorizeNative,'SCOPE')
  if(faceCheck)insist(confirm&&check&&!h5&&!req.native&&!deployment&&blocks.length,'SCOPE')
  const paired=sameBodyTarget(blocks)
  if(paired)insist(!req.native&&!deployment&&orders.length===blocks.length,'SCOPE')
  const selected=new Map(),receipts=[]
  for(const key of orders){
    signal?.throwIfAborted()
    const entry=await load(key)
    const {stamp,proof}=entry.run
    insist(proof.version===base&&!incomplete(proof),'CHANGED')
    if(selected.size){
      const prior=selected.values().next().value.run.stamp
      insist(['root','project','repository','remote','git','binding','include']
        .every(field=>json(stamp[field])===json(prior[field])),'CHANGED')
    }
    matchRedBlock(key,entry,blocks)
    selected.set(key,entry)
    receipts.push({approval:key,frame:entry.frame})
  }
  const {profile,proof}=selected.get(primary).run
  const {id}=profile
  const adapter=adapterFor(id)
  if(req.native)insist(adapter?.surfaces?.length&&typeof owner==='string','SCOPE')
  if(req.h5Profile)insist(adapter?.h5Profiles?.includes(req.h5Profile),'SCOPE')
  const getSource=(order,source)=>{
    const entry=selected.get(order)
    insist(entry?.run.spec.files.includes(source)&&moduleTarget(source)&&
      policy(id,source).writable&&typeof entry.files[source]==='string','SCOPE')
    return entry.files[source]
  }
  let candidate=await assemble(profile,proof,{},signal)
  // Owner-only composition of already accepted work. Reuse the registered
  // build's tracked-byte proof, never the authority to execute or send data.
  const binding=req.offlineProof?{offlineBuild:true}:undefined
  const extra=await inputs(profile,proof,supplement,buildInputs,req.localImports,binding)
  const original=new Map(candidate.files)
  const pair=paired?await preparePair({id,blocks,original,selected,getSource,signal}):null
  const changed=pair?pair.changed:blocks.length?applyBlocks({id,files:candidate.files,blocks,getSource}):new Map()
  const code=[...changed.keys()]
  for(const [path,data] of extra){
    insist(!candidate.files.has(path),'SCOPE')
    candidate.files.set(path,data)
  }
  if(deployment){
    insist(adapter?.deploy&&deployment.source.endsWith('.json'),'SCOPE')
    const {path,bytes}=await adapter.deploy(candidate.files,getSource(deployment.order,deployment.source))
    insist(candidate.files.has(path)&&!changed.has(path)&&Buffer.isBuffer(bytes),'SCOPE')
    if(!bytes.equals(candidate.files.get(path)))changed.set(path,bytes)
  }
  insist(changed.size>0,'NO_CHANGE')
  const changes=[]
  for(const [path,data] of changed){
    const original=candidate.files.get(path)
    insist(original&&Buffer.isBuffer(data),'SCOPE')
    changes.push({path,before:digest(original),after:digest(data)})
    candidate.files.set(path,data)
  }
  candidate=await finalizeCandidate(profile,proof,candidate.files,signal)
  if(req.localImports)await verifyImportEdges(req.localImports,original,candidate.files,signal,binding)
  const plan={version:1,primary,base,receipts,supplement,blocks,deployment,changes,candidate:candidate.version}
  if(pair)plan.pairedBodies=blocks.length===3?2:1
  if(req.localImports)plan.localImports=req.localImports
  if(req.offlineProof)plan.offlineProof=true
  const seal=digest(json(plan,(_,v)=>v&&Object.getPrototypeOf(v)===Object.prototype?
    Object.fromEntries(Object.entries(v).sort(([a],[b])=>a<b?-1:a>b?1:0)):v))
  insist(!confirm||confirm===seal,'APPROVAL')
  const verify=async()=>{
    signal?.throwIfAborted()
    await guard([...selected.values()])
    const current=await inputs(profile,proof,supplement,buildInputs,req.localImports,binding)
    insist(current.size===extra.size&&[...extra].every(([name,bytes])=>bytes.equals(current.get(name))),'CHANGED')
    signal?.throwIfAborted()
  }
  const info=await inspectCandidate(profile,proof,candidate,binding?req.localImports:undefined)
  const receipt={...info,seal,changes,orders,build:false,interaction:false,platform:false,device:false,canAccept:false,
    ...(req.localImports?{localOnly:true,boundImports:req.localImports.length}:{}),
    ...(req.offlineProof?{offlineProof:true}:{}),
    ...(blocks.some(b=>b.fragment==='body')?{partialReplay:true}:{})}
  await verify()
  if(!confirm)return {...receipt,status:'preview'}
  const target=join(dir,'composition-'+seal)
  const existing=await lstat(target).catch(e=>{if(e.code!=='ENOENT')throw e})
  insist(existing||!check,'MISSING')
  if(auditNative){
    // No materialization, execution of a frozen suite, or native CLI. Reuse
    // the caller's sealed assembly, but inspect it without offline exemptions.
    const {nativeReadiness}=await import('./native-readiness.mjs')
    await verifyTree(target,candidate)
    const plan=await nativeReadiness({owner,profile,candidate,approval:seal,receipt,paired,engineeringOnly,
      source:{original,blocks,proof,imports:req.localImports}})
    await verify()
    await verifyTree(target,candidate)
    return plan
  }
  const temp=existing?null:await mkdtemp(join(dir,'composing-'))
  const tree=existing?target:join(temp,'project')
  try{
    if(temp)await materialize(tree,candidate)
    else await verifyTree(tree,candidate)
    // Only the changed source paths are syntax-checked here. The accepted
    // module tests and this check never imply a successful application build.
    if(code.length){
      const syntax=await checkAssemblySyntax(candidate.files,code,signal)
      insist(syntax.ok&&!syntax.hostInterrupted,'SYNTAX')
    }
    const replay=pair?await pair.replay(candidate.files):
      blocks.length?await replayBlocks({id,blocks,original,candidate:candidate.files,selected,signal}):null
    await verifyTree(tree,candidate)
    await verify()
    if(temp){
      await directory(dir)
      await rename(tree,target)
    }
    await verifyTree(target,candidate)
    const blocked=info.structure?.ok===false||replay?.ok===false
    if(faceCheck){
      insist(info.structure?.ok===true&&replay?.ok===true&&adapter?.face,'RECHECK')
      const {checkFace}=await import('./composition-face.mjs')
      return checkFace({dir,primary,source:profile.root,proof,candidate,original,adapter,receipt,signal,
        authority:faceCheck,verify:async()=>{
          await verify()
          await verifyTree(target,candidate)
        }})
    }
    if(req.native){
      const {nativeGate,acceptanceBlock}=await import('./project-acceptance.mjs')
      const verifyReady=async()=>{
        await verify()
        await verifyTree(target,candidate)
      }
      const native=blocked?acceptanceBlock(candidate.version,info.structure?.ok===false?'STRUCTURE':
        replay.rows.some(r=>r.after.kind==='assertion')?'FROZEN_REPLAY':'REPLAY_SCOPE'):
        await nativeGate({owner,profile,candidate,approval:seal,signal,verify:verifyReady,beforeConsume,
          evidence:{...receipt,scope:'project'}})
      await verifyReady()
      return {...receipt,...native,status:native.ok?'accepted':'blocked',native,
        directory:target,changedSourceChecks:code.length,replay}
    }
    let landing
    const observation=h5&&blocked&&!deployment&&replay?.ok===true&&
      await adapter?.canObserveLanding?.(candidate.files)===true
    if(h5&&(!blocked||observation)){
      insist(adapter?.buildH5,'SCOPE')
      const {buildPreview}=await import('./composition-build.mjs')
      landing=await buildPreview({dir,source:profile.root,candidate,seal,signal,adapter,h5Profile:req.h5Profile,verify:async()=>{
        await verify()
        await verifyTree(target,candidate)
      }})
      if(observation)landing.observationOnly=true
    }
    return {...receipt,status:blocked||landing?.ok===false?'blocked':check?'rechecked':'assembled',
      directory:target,changedSourceChecks:code.length,replay,landing}
  }finally{
    if(temp)await rm(temp,{recursive:true,force:true})
  }
}
