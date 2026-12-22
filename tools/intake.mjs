// Local administrator CLI. Register, restore and git-init can create an empty Git repo.
import {createIntake} from '../web/intake.mjs'
import {labEntry} from '../web/lab-entry.mjs'
import {resolve} from 'node:path'
import {userInfo,homedir} from 'node:os'
import {cloudProject} from '../web/cloud-git.mjs'

process.umask(0o077)
const [op,id,root,name,...include]=process.argv.slice(2)
try{
  const lab=await labEntry(import.meta.url,op==='import'?'import':'intake')
  if(lab&&!lab.staging&&op!=='list'&&(!['show','check','save','handoff','record','git-status'].includes(op)||id!==lab.id))
    throw Error('SCOPE')
  // A lab import mirrors an existing registration. Only the owner's controller
  // provisions a remote. The temporary no-model DSH test host never contacts GitHub.
  const isolated=process.env.MAOE_TEST_HOME===homedir()&&homedir()!==userInfo().homedir
  const provision=lab||isolated?undefined:(p,git)=>cloudProject(p,git,{initialize:true,
    slug:op==='git-init'?root:undefined})
  const intake=createIntake(undefined,undefined,provision)
  let result
  if(op==='git-status'||op==='git-init'){
    if(!id||name!==undefined||root!==undefined&&op!=='git-init')throw Error('INPUT')
    result=await intake.git(id,{initialize:op==='git-init'})
  }else if(op==='register'){
    if(!root||!name||!include.length)throw Error('INPUT')
    result=await intake.register({id,name,root:resolve(root),include,group:name,
      origin:'本机目录',rules:'先读项目自己的开发与验收约定。其他项目规则不继承。',
      focus:'在本项目窗口明确首轮目标和测试方法。',references:[]})
  }else if(['check','save','park','restore','handoff'].includes(op)){
    result=await intake.update(id,op)
  }else if(op==='record'){
    const [version,stage,status,file]=process.argv.slice(4)
    result=await intake.record(id,version,stage,status,file)
  }else if(op==='list'){
    result=await intake.request({action:'catalog'})
  }else if(op==='show'){
    result=await intake.request({action:'open',id})
  }else if(op==='import'){
    // No filesystem paths are taken from a web request.
    let input=''
    for await(const chunk of process.stdin){input+=chunk;if(input.length>128000)throw Error('LIMIT')}
    const items=JSON.parse(input)
    if(!Array.isArray(items)||items.length>100||!items.length)throw Error('INPUT')
    if(lab&&(items.length!==1||items[0]?.id!==lab.id||!Array.isArray(items[0].references)||items[0].references.length))
      throw Error('SCOPE')
    result=[]
    for(const item of items)result.push(await intake.register(item))
  }else throw Error('INPUT')
  console.log(JSON.stringify(result,null,2))
}catch(error){
  console.error('未完成。请检查项目标识、选定目录与本机权限。',error.code||'INPUT')
  process.exitCode=1
}
