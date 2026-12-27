// Owner-only recompilation of a frozen, assembled card. Neither a successful
// landing build nor the unmodified baseline can attest a card-side patch.
import {beginFaceCheck,attestBuild} from './registered-receipt.mjs'
import {buildPreview} from './composition-build.mjs'
import {digest,insist} from './studio-delegate.mjs'

export async function checkFace({dir,primary,source,proof,candidate,original,adapter,receipt,signal,
  authority,verify,compile=buildPreview}){
  const {release,publicPackages,verifyRelease,confirm}=authority
  insist(typeof release==='string'&&/^[a-f0-9]{40}$/.test(release)&&
    typeof publicPackages==='boolean'&&typeof verifyRelease==='function'&&
    (confirm===undefined||typeof confirm==='string'&&/^[a-f0-9]{64}$/.test(confirm)),'INPUT')
  const ready=async()=>{
    signal?.throwIfAborted()
    await verifyRelease()
    await verify()
  }
  await ready()
  insist(receipt.base===proof.version&&receipt.candidate===candidate.version&&
    receipt.count===candidate.files.size&&receipt.orders?.includes(primary)&&
    typeof receipt.seal==='string'&&/^[a-f0-9]{64}$/.test(receipt.seal),'CHANGED')
  const face=await adapter.face.project(candidate,proof,original)
  insist(receipt.changes.length>0&&receipt.changes.every(row=>
    original.has(row.path)&&digest(original.get(row.path))===row.before&&
    adapter.face.includesChange(face,row)),'FACE_SCOPE')
  const meta={scope:'composition',surface:'face',accepted:false,canAccept:false,
    platform:false,device:false,interactions:0,modelCalls:0,release,approval:primary,
    composition:receipt.seal,base:proof.version,candidate:candidate.version,files:candidate.files.size,
    projection:face.version}
  if(publicPackages){
    const plan=await adapter.face.prepare(face,signal)
    insist(plan.ok,'LOCK_'+plan.code)
    insist(plan.code==='CHECKED'&&Number.isSafeInteger(plan.count)&&plan.count>0&&plan.verified===0,'EVIDENCE')
    Object.assign(meta,{packages:'public-locked',packageCount:plan.count})
  }
  const seal=digest(JSON.stringify({schema:'composition-face-v1',...meta}))
  const common={...meta,seal}
  await ready()
  if(confirm===undefined)return {...common,status:'preview',built:false}
  insist(seal===confirm,'APPROVAL')
  const reservation=await beginFaceCheck(dir,common)
  const recheck=async()=>{
    signal?.throwIfAborted()
    await reservation.check()
    await verify()
  }
  await recheck()
  const build=await compile({dir:reservation.dir,source,candidate,seal,signal,adapter,
    verify:recheck,face,publicPackages})
  if(build.ok&&publicPackages)insist(build.packages?.ok===true&&build.packages.code==='ASSEMBLED'&&
    build.packages.verified===meta.packageCount&&build.packages.count===meta.packageCount,'EVIDENCE')
  await ready()
  await recheck()
  const result={...common,status:build.ok?'built':'blocked',built:build.ok===true,build}
  await attestBuild(reservation.dir,result,async path=>{
    const seen=await adapter.face.manifest(path,signal)
    signal?.throwIfAborted()
    return seen
  })
  return {...result,receipt:reservation.dir}
}
