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

// Selection is by explicit seal under the bound store. A receipt never
// supplies a path to follow. Old releases used random reservation names.
async function selectedRecords(store,seals){
  const dest=join(store,'builds'),owner=await privateDir(store),parent=await privateDir(dest)
  const names=await readdir(dest),rows={}
  unproven(names.length<=128)
  for(const name of names){
    const legacy=/^baseline-[a-zA-Z0-9]{6}$/.test(name)
    unproven(legacy||/^baseline-[a-f0-9]{64}$/.test(name))
    if(!legacy&&name!=='baseline-'+seals.landing&&name!=='baseline-'+seals.face)continue
    const dir=join(dest,name),id=await privateDir(dir)
    const intent=await read(dir,'intent.json')
    unproven(intent)
    const {data:c}=intent
    const side=c.seal===seals.landing?'landing':c.seal===seals.face?'face':null
    if(!side&&legacy)continue
    unproven(side&&c.surface===side&&validCommon(c)&&!rows[side]&&(legacy||name==='baseline-'+c.seal))
    rows[side]={dir,id,intent,legacy}
  }
  for(const side of ['landing','face']){
    const row=rows[side]
    unproven(row)
    await readSuccess(row)
  }
  changed(await privateDir(dest)===parent&&await privateDir(store)===owner)
  return {owner,parent,rows}
}

async function readSuccess(row){
  const {dir,id,intent:{data:c}}=row,side=c.surface
  const terminal=await read(dir,'receipt.json')
  unproven(terminal&&!await lookup(join(dir,'.receipt-pending')))
  validateResult(dir,terminal.data,c)
  unproven(terminal.data.built)
  const build=terminal.data.build
  const fields=['ok','code','directory','dependencies','dist','evidence','files','bytes']
  if(Object.hasOwn(c,'packages')){
    const p=build.packages
    fields.push('packages')
    evidence(side==='face'&&c.packages==='public-locked'&&positive(c.packageCount)&&p&&
      Object.keys(p).length===7&&p.ok===true&&p.code==='ASSEMBLED'&&
      p.count===c.packageCount&&p.verified===p.count&&positive(p.packages)&&
      p.count<=p.packages&&p.packages<=1600&&Number.isSafeInteger(p.skipped)&&
      p.skipped>=0&&p.skipped<=p.packages-p.count&&positive(p.bytes)&&p.bytes<=2*1024**3)
  }
  evidence(Object.keys(build).length===fields.length&&fields.every(k=>Object.hasOwn(build,k)))
  const children=await readdir(dir)
  const output=children.filter(n=>/^(?:landing|face)-/.test(n))
  unproven(children.length<=35&&output.length===1&&new RegExp('^'+side+'-[0-9A-Za-z]{6}$').test(output[0]))
  const local=join(dir,output[0],'dist')
  evidence(build.directory===local)
  Object.assign(row,{terminal,local,parent:await privateDir(dirname(local)),root:await privateDir(local)})
  changed(await privateDir(dir)===id)
}

async function verifySuccess(row,manifest,packagePlan,signal){
  const {dist,files,bytes,packages}=row.terminal.data.build
  if(Object.hasOwn(row.intent.data,'packages')){
    evidence(packagePlan?.ok===true&&packagePlan.code==='CHECKED'&&
      ['count','packages','skipped'].every(k=>packages[k]===packagePlan[k]))
  }
  try{
    await verifyArtifact({directory:row.local,dist,files,bytes},async path=>{
      const result=await manifest(path,signal)
      insist(result,'ARTIFACT_UNPROVEN')
      return result
    })
  }catch(e){
    signal?.throwIfAborted()
    insist(false,e.code==='EVIDENCE'?'ARTIFACT_CHANGED':'ARTIFACT_UNPROVEN')
  }
  return {files,bytes}
}

export async function inspectBuildPair(store,seals,signal){
  insist(hash(seals.landing)&&hash(seals.face)&&seals.landing!==seals.face,'INPUT')
  const scan=async()=>{
    signal?.throwIfAborted()
    try{return await selectedRecords(store,seals)}
    catch(e){
      if(['CHANGED','EVIDENCE'].includes(e.code))throw e
      unproven(false)
    }
  }
  const snapshot=await scan(),pinned=json(snapshot)
  const {landing,face}=snapshot.rows
  const check=async()=>changed(json(await scan())===pinned)
  return {
    landing:landing.intent.data,face:face.intent.data,legacy:landing.legacy||face.legacy,check,
    sourceDir(side){
      insist(side==='landing'||side==='face','INPUT')
      return snapshot.rows[side].dir
    },
    async verify(side,common,manifest,packagePlan){
      insist(side==='landing'||side==='face','INPUT')
      const row=snapshot.rows[side]
      insist(same(common,row.intent.data),'SEAL_MISMATCH')
      return verifySuccess(row,manifest,packagePlan,signal)
    }
  }
}

// Caller holds the physical project lock. Inspect only baseline intents to
// detect equivalent work, including legacy names and reordered input lists.
// Never open another candidate's receipt or follow a path from an intent.
async function currentReservation(store,common,signal,forConfirmation){
  insist(validCommon(common),'INPUT')
  signal?.throwIfAborted()
  try{
    const dest=join(store,'builds'),owner=await privateDir(store)
    if(!await lookup(dest))return {owner,remaining:128}
    const parent=await privateDir(dest)
    if(forConfirmation){
      // Preserve exact-seal replay errors without visiting unrelated intents.
      const exact=join(dest,'baseline-'+common.seal)
      if(await lookup(exact))await prior(exact,common,false)
    }
    const names=await readdir(dest)
    unproven(names.length<=128)
    let row
    for(const name of names){
      signal?.throwIfAborted()
      const legacy=/^baseline-[a-zA-Z0-9]{6}$/.test(name)
      unproven(legacy||/^baseline-[a-f0-9]{64}$/.test(name))
      const dir=join(dest,name),id=await privateDir(dir)
      const intent=await read(dir,'intent.json'),c=intent?.data
      unproven(validCommon(c)&&(legacy||name==='baseline-'+c.seal))
      changed(await privateDir(dir)===id)
      if(c.seal!==common.seal){
        insist(['release','surface','base','candidate'].some(k=>c[k]!==common[k]),'BUILD_CONFLICT')
        continue
      }
      unproven(same(c,common)&&!row)
      if(forConfirmation)await prior(dir,common,false)
      // A legacy record can prevent a retry but never prove a current build.
      unproven(!legacy)
      row={dir,id,intent}
    }
    if(row)await readSuccess(row)
    else unproven(names.length<128)
    changed(await privateDir(dest)===parent&&await privateDir(store)===owner)
    signal?.throwIfAborted()
    return {owner,parent,row,remaining:128-names.length}
  }catch(e){
    signal?.throwIfAborted()
    if(['CHANGED','BUILD_REPLAYED','BUILD_CONFLICT'].includes(e.code)||
      !forConfirmation&&e.code==='EVIDENCE')throw e
    unproven(false)
  }
}

// Fail before the remote check. beginBuild still reserves the seal exclusively.
export async function assertBuildAvailable(store,common,signal){
  await currentReservation(store,common,signal,true)
}

export async function inspectCurrentBuild(store,common,manifest,packagePlan,signal){
  const scan=()=>currentReservation(store,common,signal,false)
  const snapshot=await scan(),pinned=json(snapshot)
  const stable=async()=>changed(json(await scan())===pinned)
  if(!snapshot.row)return {state:'MISSING',check:stable,remaining:snapshot.remaining}
  const verify=async()=>{
    const counts=await verifySuccess(snapshot.row,manifest,packagePlan,signal)
    await stable()
    return counts
  }
  const counts=await verify()
  return {state:'VERIFIED',...counts,check:async()=>{
    await stable()
    await verify()
  }}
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
