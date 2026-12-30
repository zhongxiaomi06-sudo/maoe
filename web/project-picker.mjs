import {constants} from 'node:fs'
import {open,writeFile,rename,realpath} from 'node:fs/promises'
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {randomUUID} from 'node:crypto'
import {join,isAbsolute} from 'node:path'
import {inventory} from './project-files.mjs'

// A fixed local system dialog. Neither the browser nor a model supplies a path.
// This grant is separate from the older research-room roots.
async function macFolder(){
  const script='try\nset sourceFolder to choose folder with prompt "选择要加入 MAOE 本机列表的 Git 仓库。调查时，三家云端模型可读取过滤过的已提交源码。"\nreturn POSIX path of sourceFolder\non error number -128\nreturn ""\nend try'
  const {stdout}=await promisify(execFile)('/usr/bin/osascript',['-e',script],{
    timeout:90000,maxBuffer:8192,env:{PATH:'/usr/bin:/bin'},encoding:'utf8'})
  return stdout.trimEnd()
}
export function projectPicker(dir,select){
  if(!select&&process.platform!=='darwin')return
  const registry=join(dir,'project-roots.json')
  const roots=async()=>{
    let file
    try{
      file=await open(registry,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
      const stat=await file.stat()
      if(!stat.isFile()||stat.size>65536||stat.uid!==process.getuid()||(stat.mode&0o077))throw Error()
      const list=JSON.parse(await file.readFile('utf8'))
      if(!Array.isArray(list)||!list.every(p=>typeof p==='string'&&isAbsolute(p)))throw Error()
      return list
    }catch(e){
      if(e.code==='ENOENT')return []
      throw Object.assign(Error('STORAGE'),{code:'STORAGE'})
    }finally{await file?.close()}
  }
  return {roots,async choose(base){
    const folder=await (select||macFolder)()
    if(!folder)return null
    const path=await realpath(folder)
    const prior=await roots()
    const all=[...new Set([...base,...prior,path])]
    const project=(await inventory(all)).find(p=>p.root===path)
    if(!project)throw Object.assign(Error('MISSING'),{code:'MISSING'})
    if(!base.includes(path)&&!prior.includes(path)){
      const data=JSON.stringify([...prior,path])
      if(prior.length>=48||Buffer.byteLength(data)>65536)throw Object.assign(Error('INPUT'),{code:'INPUT'})
      const temp=registry+'-'+randomUUID()
      await writeFile(temp,data,{flag:'wx',mode:0o600})
      await rename(temp,registry)
    }
    return project.id
  }}
}
