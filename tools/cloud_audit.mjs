// Read-only verification. No initialization, remote creation, fetch or push.
import {homedir,userInfo} from 'node:os'
import {join} from 'node:path'
import {readdir} from 'node:fs/promises'
import {directory,registration} from '../web/lab-entry.mjs'
import {ensureProjectGit} from '../web/git-policy.mjs'
import {cloudProject} from '../web/cloud-git.mjs'

export async function audit(){
  if(homedir()!==userInfo().homedir||process.env.MAOE_LAB_ID)throw Error('SCOPE')
  const projects=join(homedir(),'.maoe-independent','intake','projects')
  await directory(projects)
  const ids=(await readdir(projects)).filter(s=>/^[a-z][a-z0-9_-]{1,60}$/.test(s)).sort()
  const results=[]
  async function worker(){
    for(let id;(id=ids.shift());){
      try{
        const folder=join(projects,id)
        await directory(folder)
        const p=await registration(join(folder,'project.json'))
        if(p.id!==id)throw Error('SCOPE')
        if(p.parked===true)continue
        const git=await ensureProjectGit(p.root)
        const row=await cloudProject(p,git)
        results.push({id,...row,committed:!!git.head})
      }catch(e){
        results.push({id,verified:false,code:/^[A-Z_]+$/.test(e.code)?e.code:'FAILED'})
      }
    }
  }
  await Promise.all([worker(),worker(),worker()])
  results.sort((a,b)=>a.id.localeCompare(b.id))
  return results
}
try{
  const rows=await audit()
  const verified=rows.filter(r=>r.verified)
  const unique=new Set(verified.map(r=>r.repository)).size
  if(!rows.length||unique!==rows.length)process.exitCode=1
  console.log(JSON.stringify(process.argv[2]==='--list'?rows:{
    registered:rows.length,verified:verified.length,unique,private:verified.filter(r=>r.private).length,
    failed:rows.filter(r=>!r.verified).map(r=>r.code)
  }))
}catch{
  console.error('云端核验未完成，请从主控终端运行。')
  process.exitCode=1
}
