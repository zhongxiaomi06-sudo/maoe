// Host-only entry. The caller has already bound these bytes to a registered
// version. The selection is an exact list, never a directory or a glob.
import {mkdtemp,realpath,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {caps,policy} from './engineering-policy.mjs'
import {clean,writeSource} from './project-files.mjs'
import {runChecks,observeSuiteOnce} from './project-tests.mjs'
import {checkTypes} from './project-semantic.mjs'

const utf8=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
const moduleFile=/\.(?:[mc]?js|m?ts)$/
const declaration=/\.d\.m?ts$/
const administrative=/(?:^|[\/._ -])(?:scripts?|tools?|hooks?|bin|cli|deploy|publish|preinstall|postinstall|prepare|start-server|init-mysql-db|webpack|vite|babel|tsconfig|package|node_modules)(?:$|[\/._ -])/i
const rejected=report=>({ok:false,report,tests:0,modules:0})
const denied=()=>rejected('本机验证清单不符合授权范围，或缺少已登记的材料。')
const interrupted=()=>rejected('本机受限验证已取消、超时或环境不可用。')

function permits(id,path,role) {
  if(typeof id!=='string'||!/^[a-z][a-z0-9_-]{1,60}$/.test(id)||
     typeof path!=='string'||path.length>400||path.normalize('NFKC')!==path||
     administrative.test(path.replace(/([a-z])([A-Z])/g,'$1-$2')))return false
  const grant=policy(id,path)
  if(role==='tests')return grant.external&&path.endsWith('.test.mjs')
  return grant.writable&&(moduleFile.test(path)||(role==='support'&&path.endsWith('.json')))&&
    (role!=='modules'||!declaration.test(path))
}

// Apply the same check to both ends of any host-defined module alias.
export function localModule(id,path) {
  return permits(id,path,'modules')
}

function snapshot(id,files,selection) {
  if(!(files instanceof Map)||!selection||![Object.prototype,null].includes(Object.getPrototypeOf(selection))||
     !Reflect.ownKeys(selection).every(k=>['modules','tests','support'].includes(k)))return
  const {modules,tests,support=[]}=selection
  if(![modules,tests,support].every(Array.isArray)||!modules.length||!tests.length||
     modules.length+tests.length+support.length>caps.paths)return

  const entries=Object.create(null),seen=new Set()
  let size=0
  for(const [role,paths] of Object.entries({modules,tests,support})){
    for(const path of paths){
      if(!permits(id,path,role))return
      const key=path.toLowerCase()
      if(seen.has(key)||[...seen].some(p=>p.startsWith(key+'/')||key.startsWith(p+'/')))return
      seen.add(key)
      // Do not enumerate, stage or decode any other entry in the candidate.
      const bytes=Map.prototype.get.call(files,path)
      if(!Buffer.isBuffer(bytes)||bytes.length>160*1024||(size+=bytes.length)>4*1024*1024)return
      const text=utf8.decode(bytes)
      if(!clean(text))return
      entries[path]=text
    }
  }
  return {entries,modules:[...modules]}
}

// Only an in-process host callback may collect anonymous failure positions.
// Neither input JSON nor the public result gains an evidence/diagnostic field.
export async function verifyLocal(input,onFailure,bodyLine,requireRedCall=false) {
  return executeLocal(input,onFailure,bodyLine,requireRedCall,false)
}

export async function observeLocalOnce(input) {
  let outcome={kind:'scope'}
  await executeLocal(input,r=>{outcome=r},undefined,false,true)
  return outcome
}

async function executeLocal(input,onFailure,bodyLine,requireRedCall,once) {
  const collect=typeof onFailure==='function'?onFailure:null
  try{
    const {id,files,selection,signal}=input
    signal?.throwIfAborted()
    const selected=snapshot(id,files,selection)
    if(!selected)return denied()
    const {entries,modules}=selected
    const paths=Object.keys(entries)
    const typed=paths.some(path=>/\.m?ts$/.test(path)&&!declaration.test(path))
    if(typed){
      const result=await checkTypes(entries,signal)
      signal?.throwIfAborted()
      if(result.hostInterrupted){
        collect?.({kind:'environment'})
        return interrupted()
      }
      if(!result.ok||!result.emitted){
        collect?.({kind:'types'})
        return rejected('本机类型检查或编译未通过，请核对获准依赖和类型。')
      }
    }
    const dir=await mkdtemp(join(await realpath(tmpdir()),'maoe-module-check-'))
    try{
      for(const path of paths){
        signal?.throwIfAborted()
        await writeSource(dir,path,entries[path],{createOnly:true})
      }
      const result=once?await observeSuiteOnce(dir,paths,signal,modules):
        await runChecks(dir,paths,signal,{classify:true,collectNames:true,targets:modules,anonymous:!!collect,bodyLine,requireRedCall})
      if(signal?.aborted||result.hostInterrupted){
        collect?.({kind:'environment'})
        return interrupted()
      }
      if(!result.ok){
        if(collect){
          if(once&&result.issue)collect({kind:'blocked',reason:result.issue})
          else if(once&&result.classification==='observation')
            collect({kind:'observation',tests:result.count,failures:result.failed})
          else if(result.classification==='assertion'&&result.failures?.length)
            collect({kind:'assertion',tests:result.count,failures:result.failures})
          else collect({kind:result.classification==='evidence'?'evidence':'runtime'})
        }
        if(result.classification==='evidence')return rejected('未能验证全部目标模块的加载或每项测试的断言。')
        return rejected('本机受限功能测试未通过。')
      }
      if(!result.names?.length||!modules.every(path=>result.loadedTargets?.includes(path)))return denied()
      // Never forward test names, paths, logs, compiler diagnostics or source.
      return {ok:true,report:'本机纯模块受限测试通过，未验证整项目构建、页面交互或平台。',
        tests:result.names.length,modules:modules.length}
    }finally{
      await rm(dir,{recursive:true,force:true})
    }
  }catch{
    return input?.signal?.aborted?interrupted():denied()
  }
}
