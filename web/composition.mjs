// Owner CLI only. Build an immutable input for a check. No project
// path, replacement code, arbitrary command or acceptance flag from the caller.
import {join} from 'node:path'
import {lstat,mkdtemp,rename,rm} from 'node:fs/promises'
import {adapterFor} from './adapter-registry.mjs'
import {directory} from './lab-entry.mjs'
import {assemble,finalizeCandidate,materialize,verifyTree,inspectCandidate,incomplete} from './project-candidate.mjs'
import {supplementaryEvidence,buildEvidence} from './project-proof.mjs'
import {policy} from './engineering-policy.mjs'
import {applyBlocks} from './composition-blocks.mjs'
import {replayBlocks} from './composition-replay.mjs'
import {runChecks,moduleTarget} from './project-tests.mjs'
import {digest,insist} from './studio-delegate.mjs'

const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const json=JSON.stringify
function object(input,keys){
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).every(k=>keys.includes(k)),'INPUT')
}
function request(input,primary){
  object(input,['base','supplement','deployment','blocks','confirm','check','buildInputs','h5','h5Profile','native'])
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
  return {base,supplement,deployment,blocks,confirm,check,orders,buildInputs,h5,h5Profile,native}
}

async function inputs(profile,proof,supplement,buildInputs){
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
  return extra
}

export async function compose({primary,input,dir,signal,load,guard,owner,authorizeNative=false}){
  const req=request(input,primary)
  // The ordinary --compose contract can never authorize a platform call.
  insist(req.native===authorizeNative,'SCOPE')
  const {orders,base,supplement,blocks,deployment,confirm,check,buildInputs,h5}=req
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
  const extra=await inputs(profile,proof,supplement,buildInputs)
  const original=new Map(candidate.files)
  const changed=blocks.length?applyBlocks({id,files:candidate.files,blocks,getSource}):new Map()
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
  const plan={version:1,primary,base,receipts,supplement,blocks,deployment,changes,candidate:candidate.version}
  const seal=digest(json(plan,(_,v)=>v&&Object.getPrototypeOf(v)===Object.prototype?
    Object.fromEntries(Object.entries(v).sort(([a],[b])=>a<b?-1:a>b?1:0)):v))
  insist(!confirm||confirm===seal,'APPROVAL')
  const verify=async()=>{
    signal?.throwIfAborted()
    await guard([...selected.values()])
    const current=await inputs(profile,proof,supplement,buildInputs)
    insist(current.size===extra.size&&[...extra].every(([name,bytes])=>bytes.equals(current.get(name))),'CHANGED')
    signal?.throwIfAborted()
  }
  const info=await inspectCandidate(profile,proof,candidate)
  const receipt={...info,seal,changes,orders,build:false,interaction:false,platform:false,device:false,canAccept:false,
    ...(blocks.some(b=>b.fragment==='body')?{partialReplay:true}:{})}
  await verify()
  if(!confirm)return {...receipt,status:'preview'}
  const target=join(dir,'composition-'+seal)
  const existing=await lstat(target).catch(e=>{if(e.code!=='ENOENT')throw e})
  insist(existing||!check,'MISSING')
  const temp=existing?null:await mkdtemp(join(dir,'composing-'))
  const tree=existing?target:join(temp,'project')
  try{
    if(temp)await materialize(tree,candidate)
    else await verifyTree(tree,candidate)
    // Only the changed source paths are syntax-checked here. The accepted
    // module tests and this check never imply a successful application build.
    if(code.length){
      const syntax=await runChecks(tree,code,signal)
      insist(syntax.ok&&!syntax.hostInterrupted,'SYNTAX')
    }
    const replay=blocks.length?await replayBlocks({id,blocks,original,candidate:candidate.files,selected,signal}):null
    await verifyTree(tree,candidate)
    await verify()
    if(temp){
      await directory(dir)
      await rename(tree,target)
    }
    await verifyTree(target,candidate)
    const blocked=info.structure?.ok===false||replay?.ok===false
    if(req.native){
      const {nativeGate,acceptanceBlock}=await import('./project-acceptance.mjs')
      const verifyReady=async()=>{
        await verify()
        await verifyTree(target,candidate)
      }
      const native=blocked?acceptanceBlock(candidate.version,info.structure?.ok===false?'STRUCTURE':
        replay.rows.some(r=>r.after.kind==='assertion')?'FROZEN_REPLAY':'REPLAY_SCOPE'):
        await nativeGate({owner,profile,candidate,approval:seal,signal,verify:verifyReady,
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
