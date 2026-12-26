// One lock per physical project, including separate MAOE hosts. The kernel
// releases it on process death. Do not unlink a lock file while peers use it.
import {spawnSync} from 'node:child_process'
import {constants as C} from 'node:fs'
import {lstat,mkdir,open,realpath} from 'node:fs/promises'
import {join,dirname,basename} from 'node:path'
import {directory} from './lab-entry.mjs'

const ensure=(ok,code='LOCK_UNAVAILABLE')=>{if(!ok)throw Object.assign(Error(code),{code})}
const take=`import fcntl,sys
try:
    fcntl.flock(3,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(73)`

// Only a controller-created lab HOME shares its parent's lock namespace.
// Custom registries (including temporary fixtures) stay under their own base.
export function lockStore(base){
  const store=dirname(base),home=dirname(store),labs=dirname(dirname(home))
  if(basename(store)!=='.maoe-independent')return base
  if(basename(labs)==='.maoe-labs'&&basename(home)==='home'&&
    basename(dirname(home))===process.env.MAOE_LAB_ID)
    return join(dirname(labs),'.maoe-independent')
  return store
}

async function fileLock(dir,file,observe=false){
  await directory(dir)
  const path=join(dir,file)
  const handle=await open(path,(observe?C.O_RDONLY:C.O_RDWR|C.O_CREAT)|C.O_NOFOLLOW|C.O_NONBLOCK,0o600)
  try{
    const s=await handle.stat()
    ensure(s.isFile()&&s.nlink===1&&s.uid===process.getuid()&&(s.mode&0o7777)===0o600&&await realpath(path)===path)
    // flock attaches to the shared open file description. Node retains the
    // same description after the fixed helper exits. No PID or expiry races.
    const r=spawnSync('/usr/bin/python3',['-IB','-c',observe?take.replace('LOCK_EX','LOCK_SH'):take],{
      cwd:'/',stdio:['ignore','ignore','ignore',handle.fd],timeout:5000,
      env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'}})
    ensure(r.status===0,r.status===73?'BUSY':'LOCK_UNAVAILABLE')
    const current=await lstat(path)
    ensure(current.ino===s.ino&&current.dev===s.dev&&current.nlink===1)
    if(observe){await handle.close();return 'FREE'}
    return ()=>handle.close()
  }catch(error){await handle.close();throw error}
}

// A momentary shared probe on existing files only. Never reserves the slot,
// deletes a legacy directory, or certifies the absence of external writers.
export async function inspectLocks(root,store,identity){
  ensure(typeof identity==='string'&&/^\d+-\d+$/.test(identity),'SCOPE')
  await directory(store)
  const probe=async(dir,file)=>{
    try{return await fileLock(dir,file,true)}
    catch(error){
      if(error.code==='ENOENT')return 'ABSENT'
      if(error.code==='BUSY')return 'BUSY'
      throw error
    }
  }
  return {slot:await probe(root,'.lock-engineering'),
    project:await probe(join(store,'project-locks'),identity+'.lock')}
}

export async function projectLock(store,identity){
  ensure(typeof identity==='string'&&/^\d+-\d+$/.test(identity),'SCOPE')
  await directory(store)
  const dir=join(store,'project-locks')
  await mkdir(dir,{mode:0o700}).catch(e=>{if(e.code!=='EEXIST')throw e})
  return fileLock(dir,identity+'.lock')
}

// Keep each private registry's own coordination names out of project-locks.
// Reuse the former path so an existing mkdir lock still blocks both versions.
// Never delete a legacy directory or guess whether its owner is alive.
export async function namedLock(dir,name){
  ensure(typeof name==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(name),'SCOPE')
  try{return await fileLock(dir,'.lock-'+name)}
  catch(error){if(error.code==='EISDIR')ensure(false,'BUSY');throw error}
}

export async function withProjectLock(store,identity,work){
  const release=await projectLock(store,identity)
  try{return await work()}finally{await release()}
}
