// This launcher cannot accept source roots, commands or model endpoints.
import {join} from 'node:path'
import {buildRelease} from './build-release.mjs'
import {setTimeout as delay} from 'node:timers/promises'
import {labEntry,registration,directory} from '../web/lab-entry.mjs'
import {projectLock,namedLock} from '../web/project-lock.mjs'
import {cloudProject} from '../web/cloud-git.mjs'
import {buildRegistered} from '../web/registered-build.mjs'
import {insist} from '../web/studio-delegate.mjs'

process.umask(0o077)
console.log=()=>{}
const ctl=new AbortController()
for(const event of ['SIGINT','SIGTERM'])process.on(event,()=>ctl.abort())
const signal=AbortSignal.any([ctl.signal,AbortSignal.timeout(2100000)])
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
  const [release,...other]=process.argv.slice(2)
  const publicPackages=other.length===1&&other[0]==='--public-packages'
  insist((!other.length||publicPackages)&&process.env.MAOE_LAB_MODELS==='0'&&!process.env.MAOE_LINKED,'SCOPE')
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
  }
  await directory(main)
  await guard()
  const releaseBuild=input?.confirm?await queue(main):null
  try{
    const releaseProject=await projectLock(main,profile.identity)
    try{
      await verifyRelease()
      return await buildRegistered({profile,store,release,input,signal,guard,verifyRelease,publicPackages,
        verifyRemote:(p,git)=>cloudProject(p,git,{owner})})
    }finally{await releaseProject()}
  }finally{await releaseBuild?.()}
}
try{
  const result=await main()
  process.stdout.write(JSON.stringify(result)+'\n')
  if(result.status==='blocked')process.exitCode=2
}catch(e){
  const code=/^[A-Z_]{2,50}$/.test(e?.code)?e.code:'INPUT'
  process.stdout.write(JSON.stringify({status:'blocked',scope:'baseline',code,built:false,accepted:false})+'\n')
  process.exitCode=2
}
