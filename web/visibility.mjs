// Owner CLI only. A live observation can reconcile a public pin to private.
// No caller-selected roots, repository names, GitHub writes or provisioning.
import {createHash,randomUUID} from 'node:crypto'
import {constants as C} from 'node:fs'
import {lstat,open,readdir,realpath,rename,unlink} from 'node:fs/promises'
import {homedir,userInfo} from 'node:os'
import {join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {observeVisibility} from './cloud-git.mjs'
import {gitBaseline} from './git-policy.mjs'
import {directory,registration} from './lab-entry.mjs'
import {inspectLocks,namedLock,projectLock} from './project-lock.mjs'

const check=(ok,code='SCOPE')=>{if(!ok)throw Object.assign(Error(code),{code})}
const valid=id=>typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)
const sha=value=>createHash('sha256').update(value).digest('hex')
const hash=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})

async function bytes(path){
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const s=await f.stat()
    check(s.isFile()&&s.nlink===1&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size<=65536)
    const data=await f.readFile(),after=await lstat(path)
    check(s.dev===after.dev&&s.ino===after.ino&&s.ctimeMs===after.ctimeMs&&s.size===data.length,'CHANGED')
    return data
  }finally{await f.close()}
}
async function replace(path,data,before){
  const tmp=path+'.'+randomUUID()
  const f=await open(tmp,'wx',0o600)
  try{
    try{await f.writeFile(data);await f.sync()}finally{await f.close()}
    if(before)check(before.equals(await bytes(path)),'CHANGED')
    else check(!await exists(path),'CHANGED')
    await rename(tmp,path)
  }finally{await unlink(tmp).catch(()=>{})}
}

// Do not open orders, feedback or any business files. An intake-only project
// can have no engineering store. The physical project lock is shared either way.
async function engineering(owner,id){
  let path=owner
  const names=id==='maoe'?[]:['.maoe-labs',id,'home']
  for(const name of [...names,'.maoe-independent','engineering']){
    path=join(path,name)
    if(!await exists(path))return null
    await directory(path)
  }
  check(!await exists(join(path,'active.json')),'BUSY')
  return path
}

// A published registration may still have an unfinished migration journal.
// Its recovery checks the original pin bytes. Never change them in that gap.
async function checkMigration(base,id){
  let folder=base
  for(const name of ['registry-migrations',id]){
    folder=join(folder,name)
    if(!await exists(folder))return
    await directory(folder)
  }
  check(!await exists(join(folder,'pending')),'RECOVERY_REQUIRED')
}

async function unique(pins,pin){
  for(const name of await readdir(pins)){
    if(name===pin.id+'.json'||!name.endsWith('.json')||!valid(name.slice(0,-5)))continue
    const other=await registration(join(pins,name))
    check(other.id+'.json'===name&&Number.isSafeInteger(other.repository)&&typeof other.full==='string')
    check(other.repository!==pin.repository&&other.full.toLowerCase()!==pin.full.toLowerCase()&&
      other.identity!==pin.identity&&other.git!==pin.git,'CLOUD_DUPLICATE')
  }
}

export async function visibility(request,fixture){
  const {id,action,approval}=request??{}
  const preview=action==='preview'
  check(valid(id)&&(preview||action==='confirm-private'&&hash(approval))&&
    Object.keys(request).sort().join(',')===(preview?'action,id':'action,approval,id'),'INPUT')
  const owner=fixture?.owner??userInfo().homedir,transport=fixture?.transport
  const controller=fixture?.controller??resolve(fileURLToPath(new URL('..',import.meta.url)))
  if(fixture){
    check(owner!==userInfo().homedir&&resolve(owner)===owner&&await realpath(owner)===owner&&
      ['who','read','probe'].every(k=>typeof transport?.[k]==='function'))
  }else{
    check(homedir()===owner&&!['MAOE_TEST_HOME','MAOE_LAB_ID','MAOE_LAB_PORT','MAOE_LAB_MODELS','MAOE_LINKED']
      .some(key=>Object.hasOwn(process.env,key)))
  }
  const base=join(owner,'.maoe-independent'),intake=join(base,'intake'),projects=join(intake,'projects')
  const host=join(projects,'maoe'),project=join(projects,id),pins=join(base,'git-remotes'),file=join(pins,id+'.json')
  async function snapshot(){
    const dirs=[]
    for(const dir of [base,intake,projects,host,project,pins])dirs.push(await directory(dir))
    await checkMigration(base,id)
    const main=await registration(join(host,'project.json'))
    check(main.id==='maoe'&&main.parked===false&&main.root===controller&&
      main.identity===await directory(controller,false))
    const p=await registration(join(project,'project.json'))
    check(p.id===id&&p.parked===false&&!Object.hasOwn(p,'activationRequired')&&
      hash(p.version)&&p.identity===await directory(p.root,false)&&
      (id==='maoe')===(controller===p.root))
    const old=await bytes(file),pin=JSON.parse(old)
    check(pin.id===id&&pin.identity===p.identity&&typeof pin.private==='boolean'&&typeof pin.full==='string'&&
      Number.isSafeInteger(pin.owner)&&Number.isSafeInteger(pin.repository),'CLOUD_MISMATCH')
    const slot=await engineering(owner,id)
    if(preview){
      const locks=await inspectLocks(slot??base,base,p.identity)
      check(locks.project!=='BUSY'&&(!slot||locks.slot!=='BUSY'),'BUSY')
    }
    const local=await gitBaseline(p.root)
    check(pin.git===local.identity,'CLOUD_MISMATCH')
    await unique(pins,pin)
    // Exclude only the live visibility. This lets an owner verify the exact
    // target before taking the separate, external action on GitHub.
    const key=sha(JSON.stringify(['public-to-private-v1',dirs,main,p,local,sha(old),slot]))
    return {p,local,pin,old,key,slot}
  }

  const {p,local,pin,old,key,slot}=await snapshot()
  const unchanged=async()=>check((await snapshot()).key===key,'CHANGED')
  const observe=()=>observeVisibility(p,local,pin,{owner,transport})
  const info={id,owner:pin.owner,repository:pin.repository,full:pin.full,
    pinned:pin.private?'private':'public',target:'private',remoteChanged:false}
  if(preview){
    const observed=await observe()
    await unchanged()
    check(!pin.private||observed==='private','CLOUD_MISMATCH')
    return {...info,observed,readOnly:true,...(pin.private?{status:'already-private'}:{status:'preview',approval:key})}
  }

  check(!pin.private&&approval===key,'STALE')
  const locks=[]
  try{
    locks.push(await namedLock(intake,id))
    if(slot)locks.push(await namedLock(slot,'engineering'))
    locks.push(await projectLock(base,p.identity))
    await unchanged()
    check(await observe()==='private','NOT_PRIVATE')
    // Hold the shared repository-claim lock only during local verification
    // and replacement. Never block other registrations on our network call.
    locks.push(await namedLock(pins,'claim'))
    await unchanged()
    const archive=join(pins,'.visibility-'+id+'-'+key+'.before')
    if(!await exists(archive))await replace(archive,old)
    check(old.equals(await bytes(archive)),'ARCHIVE_MISMATCH')
    await replace(file,JSON.stringify({...pin,private:true}),old)
    return {...info,status:'updated',observed:'private',backup:true}
  }finally{for(const release of locks.reverse())await release()}
}
