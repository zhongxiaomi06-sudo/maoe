// Owner-only audit of an existing registered project. This entry point never
// writes to the source, starts a model, installs a dependency or pushes code.
import {join} from 'node:path'
import {mkdir,mkdtemp,realpath,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {directory,registration} from './lab-entry.mjs'
import {projectLock} from './project-lock.mjs'
import {cloudProject} from './cloud-git.mjs'
import {gitBaseline} from './git-policy.mjs'
import {projectProof,supplementaryEvidence} from './project-proof.mjs'
import {assemble,inspectCandidate,verifyTree,materialize,incomplete} from './project-candidate.mjs'
import {adapterFor} from './adapter-registry.mjs'
import {policy} from './engineering-policy.mjs'

const check=(ok,code='CHANGED')=>{if(!ok)throw Object.assign(Error(code),{code})}
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b)

async function nativeCheck({profile,root,service,owner,signal,preview,candidate,sandboxOnly=false,save}){
  // Use a separate transport directory. The CLI checks the remote sandbox.
  // It cannot establish equivalence from the local sync state of a fresh copy.
  const transport=join(root,'..','transport')
  await mkdir(transport,{mode:0o700})
  const cli=await service.resolveCli(owner)
  const grant=await service.stage({source:profile.root,root:transport,id:profile.id})
  if(!grant.ok)return grant
  return service.verify({id:profile.id,root:transport,owner,signal,authorize:true,preview,
    manifest:candidate.manifest,cli,sandboxOnly,save})
}

// Called only by the host CLI, with the same project lock and approval as
// engineering. Verify in a disposable staging area, not the retained release.
export async function inspectDelivery({owner,profile,candidate,signal}){
  const service=adapterFor(profile.id)
  check(!!service,'NO_ADAPTER')
  const stage=await mkdtemp(join(await realpath(tmpdir()),'maoe-delivery-proof-'))
  const root=join(stage,'project')
  try{
    await materialize(root,candidate)
    const result=await nativeCheck({profile,root,service,owner,signal,preview:false,candidate})
    await verifyTree(root,candidate)
    return result
  }finally{await rm(stage,{recursive:true,force:true})}
}

export async function inspectRegistered({owner,id,platform=false,preview=false,sandboxOnly=false,preflight=false,expected,signal,selection,proposal,evidence},remote=cloudProject){
  check(typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&id!=='maoe'&&
    typeof platform==='boolean'&&typeof preview==='boolean'&&(!preview||platform)&&
    typeof sandboxOnly==='boolean'&&(!sandboxOnly||preview),'INPUT')
  check(typeof preflight==='boolean'&&Number(preflight)+Number(platform)+Number(selection!==undefined)+Number(proposal!==undefined)+Number(evidence!==undefined)<=1,'INPUT')
  const base=join(owner,'.maoe-independent'),store=join(base,'intake')
  const projects=join(store,'projects'),entry=join(projects,id)
  const profile=async()=>{
    for(const path of [base,store,projects,entry])await directory(path)
    const p=await registration(join(entry,'project.json'))
    check(p.id===id&&p.parked===false&&await directory(p.root,false)===p.identity,'SCOPE')
    return p
  }
  const p=await profile()
  const release=await projectLock(base,p.identity)
  let stage,images,retain=false
  try{
    const service=adapterFor(id)
    check(!platform||!!service,'NO_ADAPTER')
    const git=await gitBaseline(p.root)
    const cloud=await remote(p,git,{owner})
    check(cloud.verified===true&&Number.isSafeInteger(cloud.repository),'CLOUD_REQUIRED')
    const proof=await projectProof(p)
    check(proof.files.length,'EMPTY')
    if(platform||selection!==undefined||proposal!==undefined||evidence!==undefined)check(expected===proof.version,'STALE')
    if(evidence!==undefined){
      const supplement=await supplementaryEvidence(p,proof,evidence,service?.inspectSupplement)
      check(equal(await profile(),p)&&equal(proof,await projectProof(p))&&
        equal(supplement,await supplementaryEvidence(p,proof,evidence,service?.inspectSupplement))&&equal(git,await gitBaseline(p.root)))
      return {status:supplement.review?.ok===false?'blocked':'inspected',base:proof.version,supplement}
    }
    if(proposal!==undefined){
      check(!!service,'NO_ADAPTER')
      const plan=service.plan(proposal)
      check(equal(await profile(),p)&&equal(proof,await projectProof(p)),'CHANGED')
      return {status:plan.ok?'planned':'blocked',base:proof.version,plan}
    }
    const candidate=await assemble(p,proof,{},signal)
    const guard=async()=>{
      signal?.throwIfAborted()
      check(equal(await profile(),p)&&equal(git,await gitBaseline(p.root))&&equal(await projectProof(p),proof))
    }
    await guard()
    stage=await mkdtemp(join(await realpath(tmpdir()),'maoe-acceptance-'))
    const root=join(stage,'project')
    await materialize(root,candidate)
    const result=await inspectCandidate(p,proof,candidate)
    const local=proof.files.filter(f=>!policy(id,f.path,p).external).length
    const aligned=p.version===proof.version
    if(preflight){
      check(expected===proof.version&&aligned,'STALE')
      const {scanSyntax}=await import('./project-tests.mjs')
      const syntax=await scanSyntax(candidate.files,signal)
      await verifyTree(root,candidate)
      await guard()
      const ready=syntax.ok&&!result.partial&&result.structure?.ok!==false
      const code=result.partial?'INCOMPLETE':!syntax.ok?syntax.code:
        result.structure?.ok===false?'STRUCTURE':'OK'
      return {...result,status:ready?'inspected':'blocked',code,syntax,registeredVersionMatches:aligned,
        canAccept:false,build:false,interaction:false,platform:false,device:false}
    }
    let native=null,localTests=null
    if(selection!==undefined){
      const {verifyLocal}=await import('./project-local-tests.mjs')
      localTests=await verifyLocal({id,files:candidate.files,selection,signal})
    }
    if(platform){
      if(incomplete(proof)||!result.structure?.ok&&!sandboxOnly){
        native={ok:false,report:'登记范围存在缺失或结构检查未通过，原生校验未启动。'}
      }else{
        await guard()
        const save=async(name,data)=>{
          check(preview&&/^[a-z]{1,24}$/.test(name))
          images??=await mkdtemp(join(await realpath(tmpdir()),'maoe-preview-'))
          await writeFile(join(images,name+'.png'),data,{mode:0o600,flag:'wx'})
        }
        native=await nativeCheck({profile:p,root,service,owner,signal,preview,candidate,sandboxOnly,save})
      }
    }
    await verifyTree(root,candidate)
    await guard()
    const coverage={assembled:true,localOnly:local,registeredVersionMatches:aligned,
      structure:result.structure?.ok??null,platform:native?.verified===true,
      interaction:native?.interactive===true,device:native?.device===true}
    retain=!!images&&!!native?.screenshots?.length
    const blocked=localTests?.ok===false||result.partial||result.structure?.ok===false||
      (platform&&(sandboxOnly?!native?.ok:!native?.verified))
    return {...result,coverage,native,localTests,...(retain?{previewDirectory:images}:{}),
      status:blocked?'blocked':sandboxOnly?'sandbox_checked':'inspected'}
  }finally{
    try{
      if(stage)await rm(stage,{recursive:true,force:true})
      if(images&&!retain)await rm(images,{recursive:true,force:true})
    }finally{await release()}
  }
}
