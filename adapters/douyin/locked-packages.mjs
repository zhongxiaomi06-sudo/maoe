// Explicit owner mode only. This is the only network phase. Never send an
// application, a lock, a manifest, user setup or browser state to a registry.
import {execFile} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {mkdtemp,realpath,rm,statfs} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'

const downloader=fileURLToPath(new URL('../../tools/face_packages.py',import.meta.url))
const problem=code=>({ok:false,code})
const decoder=new TextDecoder('utf-8',{fatal:true})
const integer=x=>Number.isSafeInteger(x)&&x>=0
function execute(data,folder,confirm,signal){
  return new Promise(resolve=>{
    const proc=execFile('/opt/homebrew/bin/python3',['-IB',downloader,...(confirm?[]:['--check'])],
      {cwd:folder,env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:confirm?510000:60000,
       signal,killSignal:'SIGKILL',maxBuffer:4096},(err,out)=>{
        try{
          const row=JSON.parse(out)
          if(typeof row.code!=='string'||!/^[A-Z][A-Z_0-9]{1,35}$/.test(row.code))throw Error()
          if(err||row.ok!==true){
            if(row.ok===false&&err?.code===2)return resolve({...problem(row.code),
              verified:integer(row.verified)?row.verified:0})
            throw Error()
          }
          const {code,count,packages,skipped,verified,bytes}=row
          if(code!==(confirm?'DOWNLOADED':'CHECKED')||![count,packages,skipped,verified,bytes].every(integer)||
            count<1||count>packages||packages>1600||skipped>packages-count||verified!==(confirm?count:0)||
            confirm&&bytes===0)throw Error()
          resolve({ok:true,code,count,packages,skipped,verified,bytes})
        }catch{resolve(problem(err?.killed?'DEADLINE':'PROTOCOL'))}
      })
    proc.stdin.on('error',()=>{})
    proc.stdin.end(JSON.stringify(data))
  })
}

export async function preparePackages(face,signal,stage){
  signal?.throwIfAborted()
  const folder=stage??await mkdtemp(join(await realpath(tmpdir()),'maoe-lock-'))
  try{
    if(stage){
      const disk=await statfs(stage)
      if(disk.bavail*disk.bsize<4*1024**3)return problem('STORAGE')
    }
    const data={manifest:decoder.decode(face.files.get('package.json')),
      lock:decoder.decode(face.files.get('pnpm-lock.yaml'))}
    const report=await execute(data,folder,!!stage,signal)
    signal?.throwIfAborted()
    if(!stage||!report.ok)return report
    const {assemblePackages}=await import('./offline-pnpm.mjs')
    const status=await assemblePackages(stage,signal)
    signal?.throwIfAborted()
    if(!status.ok)return {...report,...problem('PNPM_'+status.code)}
    return {...report,code:'ASSEMBLED'}
  }finally{
    if(!stage)await rm(folder,{recursive:true,force:true})
  }
}
