// Owner-only diagnostic build of a registered tree. An unmodified baseline
// can be compiled before an order exists. It never grants acceptance.
import {beginBuild,attestBuild} from './registered-receipt.mjs'
import {directory} from './lab-entry.mjs'
import {gitBaseline} from './git-policy.mjs'
import {buildPreview,manifest} from './composition-build.mjs'
import {verifyImportEdges} from './composition.mjs'
import {projectProof,buildEvidence,supplementaryEvidence,boundLocalImports} from './project-proof.mjs'
import {assemble,finalizeCandidate,incomplete} from './project-candidate.mjs'
import {digest,insist} from './studio-delegate.mjs'
import {adapterFor} from './adapter-registry.mjs'

const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const json=JSON.stringify

export async function buildRegistered({profile,release,store,input,signal,guard,verifyRemote,
  compile=buildPreview,verifyRelease,publicPackages=false}){
  const {id,root,identity}=profile
  const adapter=adapterFor(id)
  insist(adapter?.buildH5&&profile.parked===false&&/^[a-f0-9]{40}$/.test(release),'SCOPE')
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).every(k=>['base','buildInputs','supplement','localImports','confirm','surface'].includes(k))&&
    hash(input.base)&&(!Object.hasOwn(input,'confirm')||hash(input.confirm)),'INPUT')
  const {base,buildInputs,supplement,localImports,confirm}=input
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
  if(publicPackages){
    const plan=await adapter.face.prepare(face,signal)
    insist(plan.ok,'LOCK_'+plan.code)
    Object.assign(meta,{packages:'public-locked',packageCount:plan.count})
  }
  const seal=digest(json({scope:'registered-build-v1',release,id,identity,git,base,
    candidate:candidate.version,buildInputs,supplement,localImports,...meta}))
  const common={scope:'baseline',surface,...meta,accepted:false,canAccept:false,
    platform:false,device:false,interactions:0,modelCalls:0,release,base,
    candidate:candidate.version,seal,files:files.size}
  const verify=async()=>{
    const next=await capture()
    insist(next.extra.size===extra.size&&[...extra].every(([k,b])=>b.equals(next.extra.get(k))),'CHANGED')
    signal?.throwIfAborted()
  }
  await verify()
  if(confirm===undefined)return {...common,status:'preview',built:false}
  insist(confirm===seal,'APPROVAL')
  const remote=await verifyRemote(profile,git)
  insist(remote?.verified===true&&Number.isSafeInteger(remote.repository)&&!remote.created,'CLOUD_REQUIRED')
  await verify()
  const {dir,check}=await beginBuild(store,common)
  const recheck=async()=>{
    await check()
    await verify()
  }
  await recheck()
  const build=await compile({dir,source:root,candidate,seal,signal,adapter,verify:recheck,face,publicPackages})
  await verifyRelease()
  await recheck()
  const result={...common,status:build.ok?'built':'blocked',built:build.ok===true,build}
  await attestBuild(dir,result,async path=>{
    const seen=await (face?adapter.face.manifest:manifest)(path,signal)
    signal?.throwIfAborted()
    return seen
  })
  return {...result,receipt:dir}
}
