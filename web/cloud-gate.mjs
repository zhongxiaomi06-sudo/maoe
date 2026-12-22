// The old project picker grants local visibility only. Execution additionally
// requires a live controller registration and its already-pinned GitHub repo.
import {createHash} from 'node:crypto'
import {readdir,realpath} from 'node:fs/promises'
import {join} from 'node:path'
import {directory,registration} from './lab-entry.mjs'
import {gitBaseline} from './git-policy.mjs'
import {projectLock} from './project-lock.mjs'
import {cloudProject} from './cloud-git.mjs'

const valid=id=>typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)
const digest=value=>createHash('sha256').update(value).digest('hex')
const deny=()=>{throw Object.assign(Error('请先在 MAOE 主控登记项目并核对 GitHub 绑定。'),{code:'UNBOUND'})}

async function verify(owner,id,transport,selection,hold){
  if(!valid(id))deny()
  const base=join(owner,'.maoe-independent'),store=join(base,'intake')
  const registry=join(store,'projects'),dir=join(registry,id)
  for(const path of [base,store,registry,dir])await directory(path)
  const file=join(dir,'project.json')
  async function current(){
    const p=await registration(file)
    if(p.id!==id||p.parked!==false||(selection&&p.root!==selection.root)||
      await directory(p.root,false)!==p.identity)deny()
    return p
  }
  const p=await current()
  const local=await gitBaseline(p.root)
  if(selection&&local.head!==selection.head)deny()
  // No initialize option: only the intake controller may provision or repair.
  const cloud=await cloudProject(p,local,{owner,transport})
  if(cloud.verified!==true||!Number.isSafeInteger(cloud.repository))deny()
  const after=await current()
  if(after.root!==p.root||after.identity!==p.identity)deny()
  if(hold){
    const release=await projectLock(base,p.identity)
    const verify=async()=>{
      const now=await current()
      if(now.root!==p.root||now.identity!==p.identity||
        JSON.stringify(await gitBaseline(p.root))!==JSON.stringify(local))
        throw Object.assign(Error('CHANGED'),{code:'CHANGED'})
    }
    try{await verify();hold({release,verify})}catch(e){await release();throw e}
  }
  return digest(JSON.stringify([id,p.identity,local,cloud.repository,cloud.full]))
}
function denied(error){
  if(['BUSY','LOCK_UNAVAILABLE','CHANGED'].includes(error?.code))throw error
  deny()
}

// The linked CLI already resolved the exact account through accountContext().
export async function verifyProjectCloud(account,{transport,hold}={}){
  try{
    if(account.linked!==true)deny()
    return await verify(account.owner,account.id,transport,null,hold)
  }catch(e){denied(e)}
}

async function lookup(owner,root){
  // Only compare controller pin metadata. Never load unrelated dossiers,
  // feedback or project source to map the old picker's opaque path hash.
  const base=join(owner,'.maoe-independent'),pins=join(base,'git-remotes')
  await directory(base)
  await directory(pins)
  const identity=await directory(root,false)
  let id
  for(const name of await readdir(pins)){
    if(!name.endsWith('.json')||!valid(name.slice(0,-5)))continue
    const pin=await registration(join(pins,name)).catch(()=>null)
    if(pin?.identity!==identity)continue
    if(id||pin.id!==name.slice(0,-5))deny()
    id=pin.id
  }
  return id
}

export function projectCloudGate(account,{transport}={}){
  return async({project,head},roots,hold)=>{
    try{
      const {owner,id,linked}=account
      if(id!=='maoe'&&!linked)deny()
      // Match project-files.mjs's path hash against host grants only. Inputs
      // never provide a root, account, repository name or registration id.
      for(const candidate of roots){
        const root=await realpath(candidate).catch(()=>null)
        if(!root||digest('maoe-project\0'+root).slice(0,32)!==project)continue
        const key=id==='maoe'?await lookup(owner,root):id
        return await verify(owner,key,transport,{root,head},hold)
      }
      deny()
    }catch(e){denied(e)}
  }
}
