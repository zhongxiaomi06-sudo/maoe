// This launcher cannot accept source roots, commands or model endpoints.
import {join} from 'node:path'
import {lstat} from 'node:fs/promises'
import {buildRelease} from './build-release.mjs'
import {setTimeout as delay} from 'node:timers/promises'
import {labEntry,registration,directory} from '../web/lab-entry.mjs'
import {projectLock,namedLock,inspectLocks} from '../web/project-lock.mjs'
import {auditRegisteredPair,buildRegistered,previewRegisteredPair} from '../web/registered-build.mjs'
import {insist} from '../web/studio-delegate.mjs'

process.umask(0o077)
console.log=()=>{}
const ctl=new AbortController()
for(const event of ['SIGINT','SIGTERM'])process.on(event,()=>ctl.abort())
const [release,...other]=process.argv.slice(2)
const preview=other.includes('--preview-pair')
const pair=preview||other.includes('--audit-pair')
const signal=AbortSignal.any([ctl.signal,AbortSignal.timeout(pair?180000:2100000)])
// Only wait for the compiler mutex before a start. No retries of a compiler,
// a remote probe, an order, or an operation with an uncertain outcome.
async function queue(dir){
  const until=performance.now()+1500000
  for(;;){
    signal.throwIfAborted()
    try{return await namedLock(dir,'baseline-build')}
    catch(e){
      if(e.code!=='BUSY'||performance.now()>=until)throw e
      await delay(2500,undefined,{signal})
    }
  }
}
async function main(){
  const publicPackages=other.length===1&&other[0]==='--public-packages'
  insist((!other.length||publicPackages||(pair&&other.length===1))&&
    process.env.MAOE_LAB_MODELS==='0'&&!process.env.MAOE_LINKED,'SCOPE')
  const lab=await labEntry(import.meta.url,'order')
  insist(lab&&!lab.staging,'SCOPE')
  const {home,owner,verifyRelease}=await buildRelease(lab,release,signal)
  const cancel=()=>process.stdin.destroy()
  signal.addEventListener('abort',cancel,{once:true})
  let raw=''
  try{
    for await(const bytes of process.stdin.setEncoding('utf8')){
      raw+=bytes
      insist(Buffer.byteLength(raw)<=32000,'INPUT')
    }
  }finally{signal.removeEventListener('abort',cancel)}
  signal.throwIfAborted()
  const input=JSON.parse(raw)
  if(pair)insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    !Object.hasOwn(input,'confirm'),'INPUT')
  const store=join(home,'.maoe-independent'),main=join(owner,'.maoe-independent')
  const file=join(store,'intake','projects',lab.id,'project.json')
  const master=join(main,'intake','projects',lab.id,'project.json')
  const profile=await registration(file),record=await registration(master)
  const guard=async()=>{
    const current=await labEntry(import.meta.url,'order')
    insist(current?.id===lab.id&&record.id===lab.id&&record.parked===false&&
      !Object.hasOwn(record,'activationRequired')&&
      ['id','identity','root','documentIndex','include'].every(k=>JSON.stringify(record[k])===JSON.stringify(profile[k]))&&
      JSON.stringify(await registration(file))===JSON.stringify(profile)&&
      JSON.stringify(await registration(master))===JSON.stringify(record),'CHANGED')
    if(pair){
      const orders=join(store,'engineering')
      const exists=async path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
      if(await exists(orders)){
        await directory(orders)
        insist(!await exists(join(orders,'active.json')),'BUSY')
      }
    }
  }
  await directory(main)
  await guard()
  if(pair){
    const state=await inspectLocks(join(store,'engineering'),main,profile.identity)
    insist(state.slot!=='BUSY'&&state.project!=='BUSY','BUSY')
    const releaseProject=await projectLock(main,profile.identity)
    try{
      const inspect=preview?previewRegisteredPair:auditRegisteredPair
      return await inspect({profile,store,release,input,signal,guard,verifyRelease})
    }finally{await releaseProject()}
  }
  const releaseBuild=input?.confirm?await queue(main):null
  try{
    const releaseProject=await projectLock(main,profile.identity)
    try{
      await verifyRelease()
      return await buildRegistered({profile,store,release,input,signal,guard,verifyRelease,publicPackages,
        verifyRemote:async(p,git)=>(await import('../web/cloud-git.mjs')).cloudProject(p,git,{owner})})
    }finally{await releaseProject()}
  }finally{await releaseBuild?.()}
}
try{
  const result=await main()
  process.stdout.write(JSON.stringify(result)+'\n')
  if(result.status==='blocked')process.exitCode=2
}catch(e){
  const code=signal.aborted?(ctl.signal.aborted?'CANCELLED':'TIMEOUT'):
    /^[A-Z_]{2,50}$/.test(e?.code)?e.code:'INPUT'
  const flags=pair?{readOnly:true,authorized:false,artifactVerified:false,modelCalls:0,platform:false,device:false}:{}
  process.stdout.write(JSON.stringify({status:'blocked',scope:'baseline',code,built:false,accepted:false,...flags})+'\n')
  process.exitCode=2
}
