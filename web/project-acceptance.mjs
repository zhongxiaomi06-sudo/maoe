import {join} from 'node:path'
import {mkdtemp,rename,rm,lstat} from 'node:fs/promises'
import {policy} from './engineering-policy.mjs'
import {checkTypes} from './project-semantic.mjs'
import {assemble,inspectCandidate,materialize,verifyTree,standalone} from './project-candidate.mjs'

const fail=code=>{throw Object.assign(Error(code),{code})}
const targets=(files,spec)=>Object.fromEntries(spec.files.map(path=>[path,files[path]]))
const references=(files,spec)=>Object.fromEntries(spec.context.map(path=>[path,files[path]]))
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const checks=(spec,report,build,interactive)=>[
  ['L1','语法与结构',true],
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
  // The stored record is useful history, not an authority. A future adapter
  // must revalidate live evidence at acceptance before promoting any level.
  const observed=receipt.result?.commandPassed===true
  return {...evidence,canAccept:false,reasons:[...evidence.reasons,observed?
    '历史记录显示官方校验命令通过。尚需独立复验候选版本和交互。':
    '未记录完整的官方校验。请从主控检查原生回执。']}
}
