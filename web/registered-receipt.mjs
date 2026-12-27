// Called under the physical project lock. The directory is a durable reservation,
// not a process lock. Never remove an uncertain or earlier build to make room.
import {constants as C} from 'node:fs'
import {link,lstat,mkdir,open,readdir,unlink} from 'node:fs/promises'
import {dirname,join} from 'node:path'
import {directory} from './lab-entry.mjs'
import {digest,insist} from './studio-delegate.mjs'

const json=JSON.stringify
const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const positive=x=>Number.isSafeInteger(x)&&x>0
const current=new Map()
const changed=ok=>insist(ok,'CHANGED')
const evidence=ok=>insist(ok,'EVIDENCE')
const unproven=ok=>insist(ok,'BUILD_UNPROVEN')
const lookup=p=>lstat(p).catch(e=>{if(e.code!=='ENOENT')throw e})

async function privateDir(path){
  const id=await directory(path)
  changed(((await lstat(path)).mode&0o7777)===0o700)
  return id
}
async function syncDir(path){
  const fd=await open(path,C.O_RDONLY|C.O_DIRECTORY|C.O_NOFOLLOW)
  try{await fd.sync()}finally{await fd.close()}
}
async function write(path,bytes){
  const fd=await open(path,C.O_WRONLY|C.O_CREAT|C.O_EXCL|C.O_NOFOLLOW,0o600)
  try{await fd.writeFile(bytes);await fd.sync();return identity(await fd.stat())}finally{await fd.close()}
}
const identity=v=>[v.dev,v.ino,v.ctimeMs,v.size].join('-')
async function read(dir,name){
  const file=join(dir,name),s=await lookup(file)
  if(!s)return
  unproven(s.isFile()&&s.nlink===1&&s.uid===process.getuid()&&(s.mode&0o7777)===0o600&&
    positive(s.size)&&s.size<=(name==='intent.json'?2048:65536))
  const fd=await open(file,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    unproven(identity(await fd.stat())===identity(s))
    const bytes=await fd.readFile(),data=JSON.parse(bytes.toString('utf8'))
    unproven(identity(await lstat(file))===identity(s)&&bytes.equals(Buffer.from(json(data)))&&hash(data?.seal))
    return {data,id:identity(s)}
  }finally{await fd.close()}
}

function validCommon(c){
  return c?.scope==='baseline'&&['landing','face'].includes(c.surface)&&
    (c.surface==='face'?hash(c.projection):!Object.hasOwn(c,'projection'))&&
    ['accepted','canAccept','platform','device'].every(k=>c[k]===false)&&
    c.interactions===0&&c.modelCalls===0&&typeof c.release==='string'&&/^[0-9a-f]{40}$/.test(c.release)&&
    hash(c.seal)&&hash(c.base)&&hash(c.candidate)&&positive(c.files)
}
const same=(a,b)=>Object.keys(a).length===Object.keys(b).length&&
  Object.entries(a).every(([k,v])=>Object.hasOwn(b,k)&&b[k]===v)

// Only old random names need inspection. Never follow an artifact location
// from history. A different identified seal is outside this reservation.
async function prior(dir,common,legacy){
  const id=await privateDir(dir)
  const intent=await read(dir,'intent.json')
  if(legacy&&intent&&intent.data.seal!==common.seal)return
  const receipt=await read(dir,'receipt.json')
  if(legacy&&!intent&&receipt&&receipt.data.seal!==common.seal)return
  unproven(await privateDir(dir)===id&&intent&&same(intent.data,common)&&receipt)
  validateResult(dir,receipt.data,common)
  insist(false,'BUILD_REPLAYED')
}

export async function beginBuild(store,common){
  insist(validCommon(common),'INPUT')
  return reserve(store,common,'builds','baseline-')
}

// A patch build belongs to one already accepted order, never to the
// registry's baseline inventory. Use the same crash-safe reservation.
export async function beginFaceCheck(store,common){
  insist(common.scope==='composition'&&common.surface==='face'&&hash(common.approval)&&
    hash(common.composition)&&validCommon({...common,scope:'baseline'}),'INPUT')
  return reserve(store,common,'face-checks','patch-')
}

async function reserve(store,common,folder,prefix){
  const bytes=json(common),dest=join(store,folder),dir=join(dest,prefix+common.seal)
  try{
    const owner=await privateDir(store)
    await mkdir(dest,{mode:0o700}).catch(e=>{if(e.code!=='EEXIST')throw e})
    const parent=await privateDir(dest)
    await syncDir(store)
    for(const name of await readdir(dest)){
      if(folder==='builds'&&/^baseline-[a-zA-Z0-9]{6}$/.test(name))await prior(join(dest,name),common,true)
    }
    try{await mkdir(dir,{mode:0o700})}
    catch(e){
      if(e.code==='EEXIST')await prior(dir,common,false)
      throw e
    }
    const here=await privateDir(dir)
    await syncDir(dest)
    const intent=await write(join(dir,'intent.json'),bytes)
    await syncDir(dir)
    const check=async()=>{
      try{
        changed(await privateDir(store)===owner&&await privateDir(dest)===parent&&await privateDir(dir)===here)
        const now=await read(dir,'intent.json')
        changed(now&&now.id===intent&&json(now.data)===bytes)
      }catch{changed(false)}
    }
    await check()
    // Never resume a pre-existing intent after interruption or a new process.
    current.set(dir,{check,common:JSON.parse(bytes)})
    return {dir,check}
  }catch(e){
    if(e.code==='BUILD_REPLAYED'||e.code==='CHANGED')throw e
    unproven(false)
  }
}

function validateResult(dir,result,common){
  const {status,built,build:report,...original}=result
  evidence(same(original,common)&&typeof built==='boolean'&&report?.ok===built&&
    status===(built?'built':'blocked'))
  if(!built){
    evidence(typeof report.code==='string'&&report.code!=='OK'&&!report.directory&&!report.evidence)
    return
  }
  const {seal,candidate,surface,projection,build}=result
  const {directory:path,dependencies,dist,files,bytes}=build
  const mode=surface==='face'?{surface,projection}:{}
  evidence(build.code==='OK'&&!build.observationOnly&&!build.h5Profile&&hash(dist)&&hash(dependencies)&&
    positive(files)&&positive(bytes)&&typeof path==='string'&&path.startsWith(dir+'/')&&
    new RegExp('^'+surface+'-[a-zA-Z0-9]{6}/dist$').test(path.slice(dir.length+1))&&
    build.evidence===digest(json({seal,candidate,dependencies,dist,...mode})))
}
async function verifyArtifact({directory:path,dist,files,bytes},manifest){
  const parent=await privateDir(dirname(path)),root=await privateDir(path)
  const seen=await manifest(path)
  evidence(seen?.dist===dist&&seen.files===files&&seen.bytes===bytes&&
    await privateDir(dirname(path))===parent&&await privateDir(path)===root)
}

export async function attestBuild(dir,result,manifest){
  const active=current.get(dir)
  unproven(active)
  current.delete(dir)
  const {check,common}=active
  await check()
  const bytes=json(result),snapshot=JSON.parse(bytes)
  evidence(Buffer.byteLength(bytes)<=65536)
  validateResult(dir,snapshot,common)
  if(snapshot.built){
    try{await verifyArtifact(snapshot.build,manifest)}
    catch(e){
      if(['AbortError','TimeoutError'].includes(e.name)||['CANCELLED','CHANGED','CONTROLLER_CHANGED'].includes(e.code))throw e
      evidence(false)
    }
  }
  await check()
  changed(bytes===json(result))
  // Publish complete bytes without ever replacing another receipt. A crash
  // before unlink leaves two links, so subsequent readers fail closed.
  const tmp=join(dir,'.receipt-pending')
  try{
    const stamp=await write(tmp,bytes)
    await check()
    const pending=await read(dir,'.receipt-pending')
    unproven(pending&&pending.id===stamp&&json(pending.data)===bytes)
    await link(tmp,join(dir,'receipt.json'))
    await unlink(tmp)
    await syncDir(dir)
  }catch(e){
    if(e.code==='CHANGED')throw e
    unproven(false)
  }
}
