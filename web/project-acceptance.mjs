import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {mkdtemp,rename,rm,lstat} from 'node:fs/promises'
import {adapterFor} from './adapter-registry.mjs'
import {verifier} from './native-attestation.mjs'
import {policy} from './engineering-policy.mjs'
import {checkTypes} from './project-semantic.mjs'
import {assemble,inspectCandidate,materialize,verifyTree,standalone} from './project-candidate.mjs'

const fail=code=>{throw Object.assign(Error(code),{code})}
const targets=(files,spec)=>Object.fromEntries(spec.files.map(path=>[path,files[path]]))
const references=(files,spec)=>Object.fromEntries(spec.context.map(path=>[path,files[path]]))
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const checks=(spec,report,build,interactive)=>[
  ['L1','语法与结构',!report.partial&&report.structure?.ok!==false],
  ['L2','冻结功能测试',true],
  ['L3','登记范围组装与构建',build],
  ['L4','指定页面交互',!!spec.ui&&interactive],
  ['L5','原生平台验收',false]
].map(([id,label,passed])=>({id,label,status:passed?'passed':
  id==='L4'&&!spec.ui&&!report.adapter?'not_requested':
  id==='L5'&&!report.adapter?'not_applicable':'unverified'}))

// Executed after a successful frozen test. Missing prerequisites are evidence
// gaps. Only a reproducible failure in approved material is sent for repair.
export async function evaluate(run,files,signal,interactive=false){
  const {spec,stamp,proof,profile}=run
  const whole=spec.acceptance==='project'
  const staticOnly=spec.files.filter(path=>policy(profile.id,path).validation==='static')
  const typed=Object.keys(files).some(name=>/\.(?:tsx|ts|mts)$/.test(name))
  const semantic=typed?await checkTypes(files,signal):null
  signal?.throwIfAborted()
  if(semantic&&!semantic.ok&&!semantic.blocked)return {ok:false,detail:semantic.report}
  const assembled=whole?await assemble(profile,proof,targets(files,spec),signal,references(files,spec)):null
  const info=whole?await inspectCandidate(profile,proof,assembled):
    {base:proof.version,adapter:stamp.binding.adapter,count:proof.files.length}
  if(whole&&!info.partial&&info.structure?.ok===false){
    const detail=adapterFor(profile.id)?.repairTarget?.(assembled.files,spec.files)
    if(detail)return {ok:false,phase:'structure',detail}
  }
  const build=whole&&!info.partial&&!info.adapter&&standalone(assembled,spec,semantic)
  const levels=checks(spec,info,build,interactive)
  const reasons=[]
  if(spec.ui&&!interactive)reasons.push('页面显示判据已检查，未证实操作带来的结果变化。')
  if(!whole)reasons.push('仅验收本单授权文件。')
  if(semantic&&!semantic.ok)reasons.push(semantic.report)
  if(whole&&info.partial)reasons.push('存在跳过的链接或超限文件。')
  if(whole&&info.structure)reasons.push(info.structure.report)
  if(whole&&!build)reasons.push(info.adapter?'需要同一候选版本的原生构建和交互证据。':'尚未覆盖全部登记实现，或需要专用构建工具。')
  const evidence={...info,scope:spec.acceptance,levels,staticOnly,
    semantic:semantic?.report,canAccept:whole?build&&(!spec.ui||interactive):true,reasons}
  return {ok:true,evidence}
}

// Rebuild independently before acceptance. The durable snapshot is separate
// from the immutable, narrowly scoped patch archive.
export async function checkAssembly(run,dir,files,evidence,create=false){
  if(run.spec.acceptance!=='project')return
  const candidate=await assemble(run.profile,run.proof,targets(files,run.spec),undefined,references(files,run.spec))
  if(candidate.version!==evidence?.candidate)fail('CHANGED')
  const root=join(dir,'candidate')
  if(create&&!await exists(root)){
    const stage=await mkdtemp(join(dir,'assembling-'))
    try{
      await materialize(join(stage,'tree'),candidate)
      if(await exists(root))fail('CHANGED')
      await rename(join(stage,'tree'),root)
    }finally{await rm(stage,{force:true,recursive:true})}
  }
  await verifyTree(root,candidate)
  return candidate
}

// A command receipt alone cannot upgrade the acceptance level. The adapter
// must also prove execution against the candidate and the interaction.
export function combineNative(evidence,receipt){
  if(!receipt)return evidence
  if(!evidence?.candidate||receipt.candidate!==evidence.candidate||evidence.partial||
    !evidence.structure?.ok||!evidence.adapter)fail('CHANGED')
  // Only nativeGate can consume a fresh proof during an owner acceptance.
  const observed=receipt.result?.commandPassed===true
  return {...evidence,canAccept:false,reasons:[...evidence.reasons,observed?
    '历史记录显示官方校验命令通过。尚需独立复验候选版本和交互。':
    '未记录完整的官方校验。请从主控检查原生回执。']}
}

const digest=x=>createHash('sha256').update(x).digest('hex')
const nextSteps={
  REPAIR:['STRUCTURE','FROZEN_REPLAY','NATIVE_BUILD','INTERACTION_FAILED'],
  REPLAN:['PARTIAL','REPLAY_SCOPE','MANIFEST_MISMATCH','CHANGED','READBACK'],
  VERIFY_PLATFORM:['CLI_EXIT','CLI_PROTOCOL','VERIFY_TIMEOUT','VERIFY_INCOMPLETE','VERIFY_FAILED','CLI_UNAVAILABLE','REVISION_REQUIRED','MANIFEST_INVALID','PROOF'],
  VERIFY_DEVICE:['DEVICE_REQUIRED','INTERACTION_REQUIRED','WITNESS_PENDING'],
  VERIFY_TRUST:['VERIFIER_REQUIRED','VERIFIER_CHANGED','CHALLENGE','ATTESTATION','SIGNATURE','EXPIRED','REPLAYED'],
  STOP:['CANCELLED','OBSERVATION_ONLY']
}
// No arbitrary tool output or platform message becomes a model instruction.
// An actionable repair is a suggestion only. Old reservations and authorizations
// remain intact until a new order is explicitly approved.
export function acceptanceBlock(candidate,reason){
  const action=Object.keys(nextSteps).find(k=>nextSteps[k].includes(reason))
  return {ok:false,canAccept:false,candidate,code:action?reason:'ATTESTATION',
    next:action??'VERIFY_TRUST',requiresApproval:true,autoRetry:false}
}

// Owner CLI only. Never use archived native JSON, screenshots or facts sent
// by a browser/model as authority. The two callers have already replayed tests.
export async function nativeGate({owner,profile,approval,candidate,evidence,signal,verify,beforeConsume}){
  const block=code=>acceptanceBlock(candidate.version,code)
  const service=adapterFor(profile.id)
  if(!service?.surfaces?.length||service.id!==evidence?.adapter||evidence.scope!=='project'||
    typeof verify!=='function')fail('SCOPE')
  if(evidence.observationOnly||evidence.landing?.observationOnly)return block('OBSERVATION_ONLY')
  if(evidence.partial!==false||evidence.partialReplay)return block('PARTIAL')
  if(!evidence.structure?.ok)return block('STRUCTURE')
  const guard=async()=>{
    signal?.throwIfAborted()
    await verify()
    const manifest=[...candidate.files.keys()].sort().map(path=>({path,hash:digest(candidate.files.get(path))}))
    if(evidence.candidate!==candidate.version||manifest.length!==evidence.count||
      JSON.stringify(manifest)!==JSON.stringify(candidate.manifest)||
      digest(JSON.stringify({base:evidence.base,manifest}))!==candidate.version)fail('CHANGED')
    signal?.throwIfAborted()
  }
  await guard()
  if(!(await service.inspect({files:candidate.files})).ok)return block('STRUCTURE')
  let witness
  try{witness=await verifier({owner,profile,approval,candidate,service})}
  catch(e){return block(e.code)}
  const {inspectDelivery}=await import('./project-audit.mjs')
  await guard()
  const pending=proof=>({...block('WITNESS_PENDING'),scope:proof.scope,expires:proof.expires})
  let waiting
  try{waiting=await witness.preflight()}
  catch(e){return block(signal?.aborted?'CANCELLED':e.code)}
  signal?.throwIfAborted()
  if(waiting)return pending(waiting)
  let native
  try{native=await inspectDelivery({owner,profile,candidate,signal})}
  catch(e){return block(e.code)}
  await guard()
  // Missing manifest is recoverable solely via the independent physical
  // verifier's signed readback. Any actual disagreement is terminal.
  if(native.commandPassed!==true||native.versionObserved!==true||!native.revisionHash||
    native.observationOnly||!(native.ok&&native.verified||native.code==='MANIFEST_REQUIRED'))
    return block(native.code??'PROOF')
  let proof
  try{proof=await witness(native.revisionHash,guard,beforeConsume)}
  catch(e){return block(signal?.aborted?'CANCELLED':e.code)}
  if(proof.pending)return pending(proof)
  await guard()
  return {ok:true,canAccept:true,candidate:candidate.version,scope:proof.scope,
    build:true,interaction:true,platform:true,device:true,actions:proof.actions,receipt:proof.receipt,
    manifest:native.verified?'platform_and_device':'device_readback'}
}
