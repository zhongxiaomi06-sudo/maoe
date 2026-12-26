// The controller selects the project. Arguments never contain a contract or source.
import {engineer} from '../web/engineering-loop.mjs'
import {labEntry} from '../web/lab-entry.mjs'

process.umask(0o077)
const [action,approval,...extra]=process.argv.slice(2)
const controller=new AbortController()
for(const name of ['SIGINT','SIGTERM'])process.on(name,()=>controller.abort())
console.log=()=>{}
try{
  if(process.env.MAOE_LINKED!=='1'||extra.length||
    (['preview','history'].includes(action)?approval!==undefined:!approval))throw Error()
  await labEntry(import.meta.url,'order')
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
  if(['preview','replay','compose','composeNative','continueOnce'].includes(action)){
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
  const result=await engineer({action:creditWait||extraRepair||reviewRepair||shortRepair?'retryReserved':action,
    creditWait,extraRepair,reviewRepair,shortRepair,input,approval,signal:controller.signal})
  process.stdout.write(JSON.stringify(result)+'\n')
  if(action==='compose'&&result.status==='blocked')process.exitCode=2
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
  process.exitCode=1
}
