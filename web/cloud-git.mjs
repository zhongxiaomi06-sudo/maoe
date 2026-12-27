// Only the controller provisions remotes. No push, fetch, worktree scan or
// user-provided command is part of this path.
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {homedir,userInfo} from 'node:os'
import {join} from 'node:path'
import {mkdir,writeFile,lstat,readdir} from 'node:fs/promises'
import {setTimeout as delay} from 'node:timers/promises'
import {createHash} from 'node:crypto'
import {directory,registration} from './lab-entry.mjs'
import {ensureProjectGit} from './git-policy.mjs'
import {namedLock} from './project-lock.mjs'

const exec=promisify(execFile)
const gh='/opt/homebrew/bin/gh'
const check=(ok,code='CLOUD_MISMATCH')=>{if(!ok)throw Object.assign(Error(code),{code})}
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const validSlug=x=>typeof x==='string'&&/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,98}$/.test(x)&&!x.endsWith('.git')
const safeEnv=home=>({HOME:home,PATH:'/opt/homebrew/bin:/usr/bin:/bin',LANG:'C',GIT_CONFIG_NOSYSTEM:'1',
  GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0',GIT_NO_LAZY_FETCH:'1',GIT_ALLOW_PROTOCOL:'https',
  GH_HOST:'github.com',GH_PROMPT_DISABLED:'1',GH_NO_UPDATE_NOTIFIER:'1',GH_NO_EXTENSION_UPDATE_NOTIFIER:'1'})
function github(home){
  check(home===userInfo().homedir,'CLOUD_AUTH')
  const options={cwd:'/',env:safeEnv(home),timeout:10000,maxBuffer:160000}
  async function api(path,...args){
    try{return JSON.parse((await exec(gh,['api','--hostname','github.com',path,...args],
      path==='user/repos'?{...options,timeout:20000}:options)).stdout)}
    catch(e){check(false,path==='user'?identityError(e):path==='user/repos'?'CLOUD_CREATE':'CLOUD_UNAVAILABLE')}
  }
  return {
    who:()=>api('user'),
    create:name=>api('user/repos','--method','POST','-f','name='+name,'-F','private=true','-F','auto_init=false'),
    read:full=>api('repos/'+full),
    async probe(full){
      // No local Git configuration, credential string, remote helper or URL from a project.
      try{await exec('/usr/bin/git',['-c','credential.helper=!'+gh+' auth git-credential',
        '-c','http.followRedirects=false','ls-remote','https://github.com/'+full+'.git','HEAD'],options)}
      catch{check(false,'CLOUD_UNREACHABLE')}
    }
  }
}
// A timed-out identity lookup is not a rejected credential. Keep arbitrary
// CLI diagnostics private. Never infer authorization from a transient error.
export function identityError(error){
  const reason=typeof error?.stderr==='string'?error.stderr:''
  if(/HTTP (?:401|403)\b|authentication required|bad credentials|not logged|gh auth login/i.test(reason))
    return 'CLOUD_AUTH'
  if(error?.killed||error?.code==='ETIMEDOUT'||
    /HTTP (?:408|5\d\d)\b|timeout|timed out|could not resolve|error connecting|dial tcp|connection reset/i.test(reason))
    return 'CLOUD_UNAVAILABLE'
  return 'CLOUD_AUTH'
}
// One bounded retry for idempotent repository reads. Never replay a POST
// after a missing response, and never treat an unverified pin as a pass.
async function readRemote(operation){
  try{return await operation()}
  catch(error){
    if(!['CLOUD_UNAVAILABLE','CLOUD_UNREACHABLE'].includes(error.code))throw error
    await delay(400)
    return operation()
  }
}
function canonical(url){
  const m=/^(?:https:\/\/github\.com\/|git@github\.com:)([a-zA-Z0-9-]+)\/([a-zA-Z0-9._-]+)$/.exec(url)
  check(m,'CLOUD_ORIGIN')
  const slug=m[2].replace(/\.git$/,'')
  check(validSlug(slug),'CLOUD_ORIGIN')
  return m[1]+'/'+slug
}
async function remote(root,add){
  const options={cwd:root,env:safeEnv('/'),timeout:5000,maxBuffer:32768}
  async function git(...args){
    try{return (await exec('/usr/bin/git',['--git-dir=.git','-c','core.hooksPath=/dev/null',
      '-c','core.fsmonitor=false',...args],options)).stdout.trimEnd()}
    catch{check(false,'CLOUD_ORIGIN')}
  }
  const cf=join(root,'.git','config'),s=await lstat(cf)
  check(s.isFile()&&s.uid===process.getuid()&&s.nlink===1,'CLOUD_ORIGIN')
  const keys=(await git('config','--file',cf,'--no-includes','--name-only','--list')).split('\n')
  check(!keys.some(k=>/^(?:include(?:if)?\.|url\.|remote\.origin\.(?:pushurl|mirror|uploadpack|receivepack|proxy)|remote\.pushdefault$)/i.test(k)),'CLOUD_ORIGIN')
  const names=await git('remote')
  if(!names){
    if(!add)return null
    await git('remote','add','origin','https://github.com/'+add+'.git')
  }else check(!add&&names.split('\n').includes('origin'),'CLOUD_ORIGIN')
  const fetch=canonical(await git('remote','get-url','--all','origin'))
  check(fetch===canonical(await git('remote','get-url','--push','--all','origin')),'CLOUD_ORIGIN')
  return fetch
}
// Controller migrations can compare an already-present origin with a previous
// binding. No code on this path can initialize Git, attach an origin or claim a pin.
export async function remoteOrigin(root){
  await ensureProjectGit(root)
  return remote(root)
}
function checkRepository(repo,user,full){
  check(repo?.full_name===full&&repo.owner?.id===user.id&&Number.isSafeInteger(repo.id)&&repo.id>0&&
    repo.archived===false&&!repo.disabled&&repo.permissions?.push===true&&typeof repo.private==='boolean'&&
    (repo.visibility===undefined||repo.visibility===(repo.private?'private':'public')))
}
async function inspectRecorded(p,local,pin,{owner=homedir(),transport}){
  const {full}=pin
  check(/^[a-z][a-z0-9_-]{1,60}$/.test(p.id)&&p.id===pin.id&&
    await directory(p.root,false)===p.identity&&(await ensureProjectGit(p.root)).identity===local.identity&&
    full===await remote(p.root)&&typeof full==='string'&&typeof pin.private==='boolean')
  const api=transport??github(owner)
  const user=await readRemote(()=>api.who())
  check(typeof user?.login==='string'&&/^[a-zA-Z0-9-]+$/.test(user.login)&&
    Number.isSafeInteger(user.id)&&user.id>0&&pin.owner===user.id,'CLOUD_AUTH')
  check(full.startsWith(user.login+'/'))
  const repo=await readRemote(()=>api.read(full))
  checkRepository(repo,user,full)
  check(repo.id===pin.repository)
  return {api,repo,full}
}
async function probeRecorded(p,local,{api,repo,full}){
  await readRemote(()=>api.probe(full))
  check(await directory(p.root,false)===p.identity&&(await ensureProjectGit(p.root)).identity===local.identity&&
    await remote(p.root)===full)
  return {full,repository:repo.id,private:repo.private,created:false,verified:true}
}
// Read-only verification for a root migration. The caller binds the previous
// pin to its original root and independently verifies the candidate root.
export async function verifyRecordedGit(p,local,pin,options={}){
  const state=await inspectRecorded(p,local,pin,options)
  check(pin.private===state.repo.private)
  return probeRecorded(p,local,state)
}
// This is an observation, never a grant for admission, execution, or relocation.
export async function observeVisibility(p,local,pin,options={}){
  check(p.parked===false&&pin.identity===p.identity&&pin.git===local.identity)
  const state=await inspectRecorded(p,local,pin,options)
  check(state.repo.visibility===(state.repo.private?'private':'public'))
  await probeRecorded(p,local,state)
  // A change during the reference probe must not authorize the transition.
  const after=await inspectRecorded(p,local,pin,options)
  check(after.repo.visibility===state.repo.visibility&&after.repo.private===state.repo.private&&
    await directory(p.root,false)===p.identity&&await remoteOrigin(p.root)===pin.full)
  return state.repo.visibility
}
function defaultSlug(id){
  const suffix=/\d{6}/.test(id)?createHash('sha256').update(id).digest('hex').slice(0,12):id
  return 'maoe-'+suffix
}
async function claim(dir,path,data){
  // Per-project locks do not protect a repository shared between two ids.
  // Serialize only the local scan and exclusive write, never a network call.
  let release
  for(let attempt=0;;attempt++){
    try{release=await namedLock(dir,'claim');break}
    catch(e){
      check(e.code==='BUSY'&&attempt<40,'CLOUD_BUSY')
      await delay(50)
    }
  }
  try{
    for(const name of await readdir(dir)){
      if(/^[a-z][a-z0-9_-]{1,60}\.json$/.test(name))
        check((await registration(join(dir,name))).repository!==data.repository,'CLOUD_DUPLICATE')
    }
    await writeFile(path,JSON.stringify(data),{flag:'wx',mode:0o600})
  }finally{await release()}
}
export async function cloudProject(p,local,{owner=homedir(),initialize=false,slug,transport}={}){
  check(/^[a-z][a-z0-9_-]{1,60}$/.test(p.id)&&p.parked!==true&&await directory(p.root,false)===p.identity)
  const root=join(owner,'.maoe-independent'),dir=join(root,'git-remotes'),path=join(dir,p.id+'.json')
  await directory(root)
  if(initialize)await mkdir(dir,{mode:0o700,recursive:true})
  await directory(dir)
  const api=transport??github(owner)
  const pin=await exists(path)?await registration(path):null
  let origin=await remote(p.root)
  if(!initialize)check(pin&&origin,'CLOUD_REQUIRED')
  if(pin)check(pin.identity===p.identity&&pin.git===local.identity&&pin.id===p.id&&
    (!origin||origin===pin.full)&&(!slug||pin.full.endsWith('/'+slug)))
  const user=await readRemote(()=>api.who())
  check(/^[a-zA-Z0-9-]+$/.test(user?.login)&&Number.isSafeInteger(user.id)&&(!pin||pin.owner===user.id),'CLOUD_AUTH')
  let full=origin||pin?.full
  let createdId=null
  if(!full){
    const name=slug??defaultSlug(p.id)
    check(initialize&&validSlug(name),'CLOUD_REQUIRED')
    // POST never takes over a pre-existing repository on a naming collision.
    const result=await api.create(name)
    check(result?.private===true&&result.owner?.id===user.id&&result.full_name===user.login+'/'+name&&
      Number.isSafeInteger(result.id)&&result.id>0)
    full=result.full_name
    createdId=result.id
  }
  const created=createdId!==null
  check(canonical('https://github.com/'+full)===full&&full.startsWith(user.login+'/')&&
    (!slug||full===user.login+'/'+slug))
  const repo=await readRemote(()=>api.read(full))
  checkRepository(repo,user,full)
  check((!created||repo.private===true&&repo.id===createdId)&&
    (!pin||pin.repository===repo.id&&pin.private===repo.private))
  const data={id:p.id,identity:p.identity,git:local.identity,owner:user.id,repository:repo.id,full,private:repo.private}
  if(!pin)await claim(dir,path,data)
  await readRemote(()=>api.probe(full))
  check((await ensureProjectGit(p.root)).identity===local.identity)
  if(!origin){
    check(initialize,'CLOUD_REQUIRED')
    origin=await remote(p.root,full)
  }
  check(origin===full&&await remote(p.root)===full)
  return {full,repository:repo.id,private:repo.private,created,verified:true}
}
