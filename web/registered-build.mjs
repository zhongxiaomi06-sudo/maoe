// Owner-only diagnostic build of a registered tree. An unmodified baseline
// can be compiled before an order exists. It never grants acceptance.
import {beginBuild,attestBuild,inspectBuildPair,inspectCurrentBuild,assertBuildAvailable} from './registered-receipt.mjs'
import {directory} from './lab-entry.mjs'
import {retainSource,retainedPair} from './registered-source.mjs'
import {gitBaseline} from './git-policy.mjs'
import {buildPreview,manifest} from './composition-build.mjs'
import {verifyImportEdges} from './composition.mjs'
import {projectProof,buildEvidence,supplementaryEvidence,boundLocalImports} from './project-proof.mjs'
import {assemble,finalizeCandidate,incomplete} from './project-candidate.mjs'
import {digest,insist} from './studio-delegate.mjs'
import {adapterFor} from './adapter-registry.mjs'

const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const json=JSON.stringify

function buildSeal({id,identity},git,{base,buildInputs,supplement,localImports},
  {release,candidate,surface,projection,packages,packageCount}){
  const meta=surface==='face'?{surface,projection,packages,packageCount}:{}
  return digest(json({scope:'registered-build-v1',release,id,identity,git,base,
    candidate,buildInputs,supplement,localImports,...meta}))
}

async function prepareRegistered({profile,release,input,signal,guard,publicPackages=false}){
  const {id,root,identity}=profile
  const adapter=adapterFor(id)
  insist(adapter?.buildH5&&profile.parked===false&&/^[a-f0-9]{40}$/.test(release),'SCOPE')
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).every(k=>['base','buildInputs','supplement','localImports','confirm','surface'].includes(k))&&
    hash(input.base)&&(!Object.hasOwn(input,'confirm')||hash(input.confirm)),'INPUT')
  const {base,buildInputs,supplement,localImports}=input
  const surface=Object.hasOwn(input,'surface')?input.surface:'landing'
  insist(surface==='landing'||(surface==='face'&&adapter.face),'INPUT')
  insist(publicPackages===false||publicPackages===true&&surface==='face','SCOPE')
  const git=await gitBaseline(root)
  const capture=async()=>{
    signal?.throwIfAborted()
    await guard()
    insist(await directory(root,false)===identity&&json(await gitBaseline(root))===json(git),'CHANGED')
    const proof=await projectProof(profile)
    insist(proof.version===base&&!incomplete(proof)&&proof.files.length,'CHANGED')
    const extra=new Map()
    const ingest=rows=>{
      for(const [name,b] of rows){
        insist(!extra.has(name)&&!proof.files.some(f=>f.path===name),'SCOPE')
        extra.set(name,b)
      }
    }
    if(supplement!==undefined)await supplementaryEvidence(profile,proof,supplement,ingest)
    if(buildInputs!==undefined)await buildEvidence(profile,proof,buildInputs,ingest)
    if(localImports!==undefined)ingest(await boundLocalImports(profile,proof,localImports,{offlineBuild:true}))
    return {proof,extra}
  }
  const {proof,extra}=await capture()
  const tree=await assemble(profile,proof,{},signal)
  const files=new Map(tree.files)
  for(const [k,b] of extra){insist(!files.has(k),'SCOPE');files.set(k,b)}
  const candidate=await finalizeCandidate(profile,proof,files,signal)
  if(localImports)await verifyImportEdges(localImports,tree.files,candidate.files,signal,{offlineBuild:true})
  insist(candidate.files.has('package.json')&&candidate.files.has('config/index.ts'),'BUILD_INPUTS')
  const face=surface==='face'?await adapter.face.project(candidate,proof):undefined
  const meta=face?{surface,projection:face.version}:{}
  // Keep offline plan counters out of the original seal and receipt schema.
  const packagePlan=publicPackages?await adapter.face.prepare(face,signal):undefined
  if(publicPackages){
    insist(packagePlan.ok,'LOCK_'+packagePlan.code)
    Object.assign(meta,{packages:'public-locked',packageCount:packagePlan.count})
  }
  const seal=buildSeal(profile,git,input,{release,candidate:candidate.version,...meta})
  const common={scope:'baseline',surface,...meta,accepted:false,canAccept:false,
    platform:false,device:false,interactions:0,modelCalls:0,release,base,
    candidate:candidate.version,seal,files:files.size}
  const verify=async()=>{
    const next=await capture()
    insist(next.extra.size===extra.size&&[...extra].every(([k,b])=>b.equals(next.extra.get(k))),'CHANGED')
    signal?.throwIfAborted()
  }
  await verify()
  return {common,verify,git,candidate,adapter,face,packagePlan}
}

export async function buildRegistered({profile,release,store,input,signal,guard,verifyRemote,
  compile=buildPreview,verifyRelease,publicPackages=false}){
  const {common,verify,git,candidate,adapter,face}=await prepareRegistered({
    profile,release,input,signal,guard,publicPackages})
  const {root}=profile,{confirm}=input,{seal}=common
  if(confirm===undefined)return {...common,status:'preview',built:false}
  insist(confirm===seal,'APPROVAL')
  // Check both exact and equivalent reservations before any network operation.
  // The exclusive directory created by beginBuild is still required.
  await assertBuildAvailable(store,common,signal)
  const remote=await verifyRemote(profile,git)
  insist(remote?.verified===true&&Number.isSafeInteger(remote.repository)&&!remote.created,'CLOUD_REQUIRED')
  await verify()
  await assertBuildAvailable(store,common,signal)
  const {dir,check}=await beginBuild(store,common)
  const recheck=async()=>{
    await check()
    await verify()
  }
  await recheck()
  const build=await compile({dir,source:root,candidate,seal,signal,adapter,verify:recheck,face,publicPackages})
  await verifyRelease()
  await recheck()
  const verifySource=build.ok===true?await retainSource(dir,seal,input):null
  const result={...common,status:build.ok?'built':'blocked',built:build.ok===true,build}
  await attestBuild(dir,result,async path=>{
    const seen=await (face?adapter.face.manifest:manifest)(path,signal)
    await verifySource()
    signal?.throwIfAborted()
    return seen
  })
  return {...result,receipt:dir}
}

// No confirmation, reservation, remote, model or compiler path. Recompute
// the old seal with the *current* verifier and the original release as data.
export const auditRegisteredPair=options=>checkPair(options,false)
export const previewRegisteredPair=options=>checkPair(options,true)

async function checkPair({profile,release,store,input,signal,guard,verifyRelease},preview){
  const object=v=>v&&Object.getPrototypeOf(v)===Object.prototype
  const retained=preview&&input?.source==='retained'
  insist(typeof release==='string'&&/^[a-f0-9]{40}$/.test(release)&&object(input)&&
    Object.keys(input).length===3&&hash(input.landing)&&hash(input.face)&&
    (retained||object(input.source)&&hash(input.source.base)&&
    Object.keys(input.source).every(k=>['base','supplement','buildInputs','localImports'].includes(k))),'INPUT')
  input=structuredClone(input)
  await verifyRelease()
  await guard()
  const saved=await inspectBuildPair(store,input,signal)
  const handoff=retained?await retainedPair(saved):null
  if(handoff)input.source=handoff.source
  const {landing,face}=saved
  insist(['candidate','base','files'].every(k=>landing[k]===face[k])&&
    landing.base===input.source.base,'PAIR_MISMATCH')
  // Bind the requested lists before any source material is opened. This
  // first pass uses recorded digests; the second recomputes them from bytes.
  const git=await gitBaseline(profile.root)
  for(const original of [landing,face]){
    insist(original.seal===buildSeal(profile,git,input.source,original),'SEAL_MISMATCH')
  }
  const checks=[],results={},current={},recheckCurrent=[],capacity=[]
  for(const surface of ['landing','face']){
    const original=saved[surface]
    const prepared=await prepareRegistered({profile,release:original.release,
      input:{...input.source,surface},signal,guard,publicPackages:surface==='face'&&Object.hasOwn(face,'packages')})
    const inspect=surface==='face'?prepared.adapter.face.manifest:manifest
    const check=async()=>{
      await prepared.verify()
      await saved.check()
      results[surface]=await saved.verify(surface,prepared.common,inspect,prepared.packagePlan)
    }
    await check()
    checks.push(check)
    if(preview){
      // Only the release changes. Input order, package source and the projection
      // must come from the just verified original, never from a caller override.
      const common={...prepared.common,release}
      common.seal=buildSeal(profile,prepared.git,input.source,common)
      const result=await inspectCurrentBuild(store,common,inspect,prepared.packagePlan,signal)
      recheckCurrent.push(result.check)
      const {state}=result
      insist(state==='VERIFIED'||state==='MISSING','BUILD_UNPROVEN')
      if(state==='MISSING')capacity.push(result.remaining)
      current[surface]=state==='VERIFIED'?{state,files:result.files,bytes:result.bytes}:
        {state,seal:common.seal}
      if(surface==='face'){
        current.face.packages=common.packages??'installed'
        if(common.packages)current.face.packageCount=common.packageCount
      }
    }
  }
  await verifyRelease()
  // Re-read inputs and both outputs after the slow controller check.
  for(const check of checks)await check()
  for(const check of recheckCurrent)await check()
  if(handoff)await handoff.check()
  await saved.check()
  signal?.throwIfAborted()
  const pair=landing.release!==face.release?'CROSS_RELEASE':
    !saved.legacy&&landing.release===release?'CURRENT_RELEASE':'HISTORICAL_RELEASE'
  const history={status:'checked',scope:'baseline',pair,readOnly:true,accepted:false,authorized:false,
    built:false,canAccept:false,device:false,platform:false,interactions:0,modelCalls:0,
    dependenciesRechecked:false,remoteChecked:false,artifactVerified:true,sealRecomputed:true,
    files:landing.files,...results,next:pair==='CURRENT_RELEASE'?'VERIFY_RUNTIME':'REVIEW_RELEASE_GAP'}
  if(!preview)return history
  insist(capacity.every(remaining=>remaining>=capacity.length),'BUILD_CAPACITY')
  const complete=current.landing.state==='VERIFIED'&&current.face.state==='VERIFIED'
  return {status:complete?'checked':'preview',scope:'baseline',release,
    readOnly:true,accepted:false,authorized:false,canAccept:false,built:false,
    modelCalls:0,device:false,platform:false,interactions:0,dependenciesRechecked:false,
    remoteChecked:false,artifactVerified:complete,history,files:landing.files,
    candidate:landing.candidate,projection:face.projection,...current,
    next:complete?'VERIFY_RUNTIME':'CONFIRM_MISSING_SURFACES'}
}
