// The controller selects the project. Arguments never contain a contract or source.
import {labEntry} from '../web/lab-entry.mjs'

process.umask(0o077)
const [action,approval,...extra]=process.argv.slice(2)
const desktopProbe=action==='probeDesktop'
const controller=new AbortController()
for(const name of ['SIGINT','SIGTERM'])process.on(name,()=>controller.abort())
console.log=()=>{}
try{
  const face=action==='verifyFace'
  const engineering=action==='auditEngineering'
  if(process.env.MAOE_LINKED!=='1'||(face||engineering?
    !(/^[a-f0-9]{40}$/.test(extra[0])&&(extra.length===1||face&&extra.length===2&&extra[1]==='--public-packages')):
    extra.length)||
    (['preview','history'].includes(action)?approval!==undefined:!approval))throw Error()
  const lab=await labEntry(import.meta.url,'order')
  if(desktopProbe&&(!lab?.id||lab.id!==process.env.MAOE_LAB_ID||!/^[a-f0-9]{64}$/.test(approval)))throw Error()
  let faceCheck,verifyEngineering
  if(face||engineering){
    const {buildRelease}=await import('./build-release.mjs')
    const {verifyRelease}=await buildRelease(lab,extra[0],controller.signal)
    await verifyRelease()
    if(face)faceCheck={release:extra[0],publicPackages:extra.length===2,verifyRelease}
    else verifyEngineering=verifyRelease
  }
  let input
  if(['auditDrift','planContinuation'].includes(action)&&!process.stdin.isTTY){
    let value=''
    for await(const chunk of process.stdin.setEncoding('utf8')){
      value+=chunk
      if(value.length>66)throw Error()
    }
    if(value){
      if(!/^[0-9a-f]{64}(?:\r?\n)?$/.test(value))throw Error()
      input=value.slice(0,64)
    }
  }
  const readiness=action==='auditNative'||action==='auditEngineering'
  if(face||readiness||desktopProbe||['preview','replay','compose','composeNative','verifyHost','probeTest','continueOnce'].includes(action)){
    let text=''
    for await(const value of process.stdin.setEncoding('utf8')){
      text+=value
      if(Buffer.byteLength(text)>32000)throw Error()
    }
    input=JSON.parse(text)
  }
  const creditWait=action==='retryAfterWait'||action==='retryTruncatedAfterWait'
  const shortRepair=action==='retryTruncated'||action==='retryTruncatedAfterWait'
  const extraRepair=action==='retryFailedRepair'
  const reviewRepair=action==='retryReviewedRepair'
  const {engineer}=await import('../web/engineering-loop.mjs')
  if(verifyEngineering)await verifyEngineering()
  const result=await engineer({action:creditWait||extraRepair||reviewRepair||shortRepair?'retryReserved':action,
    creditWait,extraRepair,reviewRepair,shortRepair,input,approval,signal:controller.signal,faceCheck})
  if(verifyEngineering)await verifyEngineering()
  if(face&&result.status!=='preview'&&result.status!=='built')process.exitCode=2
  if(readiness&&result.status!=='checked')process.exitCode=2
  process.stdout.write(JSON.stringify(result)+'\n')
  if(action==='compose'&&result.status==='blocked')process.exitCode=2
  if(action==='verifyHost'&&result.status!=='host_checked')process.exitCode=2
  if(action==='probeTest'&&result.status!=='reproduced')process.exitCode=2
  if(desktopProbe&&result.status!=='observed')process.exitCode=2
  if(action==='auditRoute'&&result.route?.possible!==true)process.exitCode=2
  if(['acceptNative','composeNative'].includes(action)&&result.status!=='accepted')process.exitCode=2
  if(action==='planContinuation'&&result.status!=='confirm_required')process.exitCode=2
  if(action==='continueOnce'&&!['accepted','needs_review'].includes(result.status))process.exitCode=1
  if(action==='platform'&&!result.evidence?.canAccept)process.exitCode=2
  if(action==='replay'&&!result.localReplay?.ok)process.exitCode=2
  if((shortRepair||['run','resume','accept','retryReserved','retryAfterWait','retryFailedRepair','retryReviewedRepair'].includes(action))&&!['accepted','needs_review'].includes(result.status))
    process.exitCode=1
}catch(e){
  const code=/^[A-Z_]{2,40}$/.test(e?.code)?e.code:'INPUT'
  process.stdout.write(JSON.stringify({status:'error',code})+'\n')
  process.exitCode=desktopProbe?2:1
}
