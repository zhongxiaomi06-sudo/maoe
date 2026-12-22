// Only the launcher chooses a lab. The client cannot provide roots or logins.
import {createHash} from 'node:crypto'
import {mkdir,readdir} from 'node:fs/promises'
import {basename,dirname,isAbsolute,join,resolve,sep} from 'node:path'
import {createIntake} from './intake.mjs'
import {directory,registration} from './lab-entry.mjs'
import {accountContext} from './account-link.mjs'
import {ensureProjectGit} from './git-policy.mjs'
import {gather} from './research.mjs'
import {collectLocal} from './research-sources.mjs'

const deny=(code='SCOPE')=>{throw Object.assign(Error(code),{code})}
const check=ok=>{if(!ok)deny()}
const hash=value=>createHash('sha256').update(value).digest('hex')
const web=async()=>({sources:[],notices:['本次仅核对已绑定项目，未执行联网检索。']})

async function bindLab(env){
  const {MAOE_LAB_ID:id,HOME:home}=env
  check(typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&id!=='maoe')
  check(typeof home==='string'&&isAbsolute(home)&&resolve(home)===home&&home!==sep)
  const folder=dirname(home)
  check(basename(home)==='home'&&basename(folder)===id&&/^2\d{4}$/.test(env.MAOE_LAB_PORT))
  check([undefined,'0','1'].includes(env.MAOE_LAB_MODELS))
  const base=join(home,'.maoe-independent')
  const profile=join(base,'profile'),records=join(base,'records')
  check(env.DSH_HOME===profile&&env.MAOE_DELIVERY_DIR===records)
  check(env.MAOE_LOCAL!=='1'&&env.MAOE_ARK_PROFILE!=='1')
  const intake=join(base,'intake'),projects=join(intake,'projects'),entry=join(projects,id)

  async function binding(){
    const parents=await Promise.all([folder,home,base,profile,records,intake,projects,entry].map(p=>directory(p)))
    const names=await readdir(projects)
    check(names.length===1&&names[0]===id)
    const p=await registration(join(entry,'project.json'))
    const pinned=await registration(join(folder,'binding.json'))
    check(pinned.id===id&&pinned.port===Number(env.MAOE_LAB_PORT)&&pinned.identity===p.identity&&
      Array.isArray(p.references)&&p.references.length===0)
    // Recheck the original intake boundary on disk, before scan() sees a path.
    check(Array.isArray(p.include)&&p.include.length>0&&p.include.length<=48&&
      p.include.every(s=>typeof s==='string'&&s.trim()&&s.length<=100&&!s.startsWith('.')&&!/[\\/\x00-\x1f]/.test(s)))
    check(typeof p.version==='string'&&/^[a-f0-9]{64}$/.test(p.version))
    const {root}=p
    check(p.id===id&&p.parked===false&&typeof root==='string'&&isAbsolute(root)&&resolve(root)===root&&
      root!==sep&&root!==folder&&!root.startsWith(folder+sep)&&!folder.startsWith(root+sep))
    check(p.identity===await directory(root,false))
    const git=await ensureProjectGit(root)
    return {root,identity:p.identity,include:p.include,git:git.identity,parents}
  }

  const initial=await binding()
  const {root,git}=initial
  const roots=Object.freeze(git?[root]:[])
  // A version update is valid. A replacement directory at the same path
  // must never inherit the previous project's execution history.
  const dir=join(records,'lab-'+hash(JSON.stringify([id,root,initial.identity,git])))
  await mkdir(dir,{recursive:true,mode:0o700})
  const instance=await directory(dir)
  async function verify(){
    try{
      if(env.MAOE_LINKED==='1')check((await accountContext()).linked)
      check(JSON.stringify(await binding())===JSON.stringify(initial))
      check(await directory(dir)===instance)
    }catch{deny('CHANGED')}
  }
  const guarded=fn=>async(...args)=>{
    await verify()
    const result=await fn(...args)
    await verify()
    return result
  }
  const registry=createIntake(intake)
  const request=guarded(async body=>{
    check(body?.action==='catalog'||body?.id===id)
    const result=await registry.request(body)
    if(body.action==='catalog')check(result.projects.length===1&&result.projects[0].id===id)
    return result
  })
  // Neither the administrator's list of other repositories nor a remote
  // search service is available to the project's research room.
  const collect=guarded((text,_roots,{signal})=>gather(text,roots,{
    signal,web,async local(input,options){
      const result=await collectLocal(input,options)
      check(!result.query.includes('〔材料不可用〕'))
      return result
    }
  }))
  function service(api){
    return {...api,request:guarded(api.request),...(api.command?{command:guarded(api.command)}:{})}
  }
  const models=env.MAOE_LAB_MODELS==='1'&&!env.MAOE_TEST_HOME
  async function engine(install){
    await verify()
    if(!models){
      const offline=async()=>deny('ROUTES')
      const profiles=['deepseek','kimi','codex'].map(id=>({
        id,name:id,via:'未在此副本启用',model:'未配置',provider:'disabled-'+id,ready:false
      }))
      return {profiles,dispatch:offline,project:offline,work:offline}
    }
    const active=await install()
    return {profiles:active.profiles,dispatch:guarded(active.dispatch),work:guarded(active.work),
      project:guarded((id,options)=>active.project(id,{...options,invoke:guarded(options.invoke)})),
      explorationBytes:active.explorationBytes&&guarded(active.explorationBytes)}
  }
  return {id,roots,dir,verify,intake:{request},collect,web,service,engine,models}
}

export async function labScope(env=process.env){
  if(!Object.hasOwn(env,'MAOE_LAB_ID'))return null
  try{return await bindLab(env)}catch{deny()}
}
