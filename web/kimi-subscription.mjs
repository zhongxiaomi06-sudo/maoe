// The controller determines the home. A project, a model or an HTTP caller
// cannot pass in a profile, provider URL or credential. Never parse token files.
import childProcess from 'node:child_process'
import {lstat,mkdir,realpath,symlink} from 'node:fs/promises'
import {join} from 'node:path'
import {accountHome} from './account-link.mjs'

const check=ok=>{if(!ok)throw Object.assign(Error('PROFILE'),{code:'CONFIG_UNSAFE'})}
async function owned(path){
  const s=await lstat(path)
  check(s.isDirectory()&&s.uid===process.getuid()&&(s.mode&0o077)===0&&await realpath(path)===path)
}
export async function kimiProfile(){
  const owner=await realpath(accountHome()),base=join(owner,'.maoe-independent')
  const root=join(base,'kimi-subscription'),home=join(root,'.kimi-code')
  // Once opted in, a pending login or an unsafe path cannot select the
  // daily profile. No probing of other projects or alternative accounts.
  const present=await lstat(root).catch(e=>{if(e.code!=='ENOENT')throw e})
  if(!present)return {dedicated:false,home:join(owner,'.kimi-code')}
  await owned(base)
  await owned(root)
  await owned(home)
  await owned(join(home,'credentials'))
  return {dedicated:true,home}
}

export async function kimiCredentials(){
  return join((await kimiProfile()).home,'credentials')
}

// provider list only exposes the default alias. For a dedicated OAuth login
// allow the official CLI to enumerate its own local catalog via ACP. No
// model turn, tool approval, external network, raw provider JSON or project.
// Exactly one provider is required by the caller. Availability is not quota.
export async function hasAlias({cwd,home,cli,model,version,count,profile,env,defaultModel}){
  const work=join(cwd,'catalog'),config=join(home,'config.toml'),credentials=join(home,'credentials')
  await mkdir(work,{mode:0o700})
  await symlink(config,join(work,'config.toml'))
  await symlink(credentials,join(work,'credentials'),'dir')
  const rules=profile+'\n(allow file-read* (subpath (param "LOGIN")))\n(allow file-write* (subpath (param "WORK")))'
  return new Promise((resolve,reject)=>{
    const child=childProcess.spawn('/usr/bin/sandbox-exec',[
      '-D','WORK='+cwd,'-D','CONFIG='+config,'-D','LOGIN='+credentials,'-p',rules,cli,'acp'
    ],{cwd,env:{...env,KIMI_CODE_HOME:work,KIMI_CODE_WATCH:'0'},stdio:['pipe','pipe','ignore']})
    let stage=1,total=0,tail='',listed=false,bad=false,timedOut=false
    const stop=()=>{bad=true;child.kill('SIGKILL')}
    // Catalog only. A slow local startup is not an OAuth rejection.
    const timer=setTimeout(()=>{timedOut=true;stop()},20000)
    child.once('error',stop)
    child.stdin.once('error',stop)
    child.stdout.once('error',stop)
    child.once('close',code=>{
      clearTimeout(timer)
      if(timedOut)return reject(Object.assign(Error('CATALOG_TIMEOUT'),{code:'CATALOG_TIMEOUT'}))
      if(bad||code!==0||stage!==3||tail.trim())return reject(Error('CATALOG'))
      resolve(listed)
    })
    const send=(method,params)=>child.stdin.write(JSON.stringify({id:stage,jsonrpc:'2.0',method,params})+'\n')
    child.stdout.setEncoding('utf8')
    child.stdout.on('data',chunk=>{
      total+=Buffer.byteLength(chunk)
      if(total>256*1024||bad)return stop()
      const lines=(tail+chunk).split('\n')
      tail=lines.pop()
      try{
        for(const line of lines){
          const {jsonrpc,id,method,error,result}=JSON.parse(line)
          check(jsonrpc==='2.0'&&!error)
          // Ignore final session metadata notifications. Never respond to a
          // server request, even a permission or filesystem request.
          if(id===undefined&&stage===3&&method==='session/update')continue
          check(stage<=2&&id===stage&&!method&&result)
          if(stage===1){
            check(result.protocolVersion===1&&result.agentInfo?.name==='Kimi Code CLI'&&
              result.agentInfo.version===version)
            stage=2
            send('session/new',{cwd,mcpServers:[]})
          }else{
            const groups=result.configOptions.filter(o=>o.id==='model')
            check(typeof result.sessionId==='string'&&result.sessionId.length>0&&groups.length===1&&Array.isArray(groups[0].options))
            const aliases=groups[0].options.map(o=>o.value)
            check(aliases.length===count&&new Set(aliases).size===count&&aliases.every(x=>typeof x==='string'&&x.trim())&&
              groups[0].currentValue===defaultModel&&aliases.includes(defaultModel))
            listed=aliases.includes(model)
            stage=3
            child.stdin.end()
          }
        }
      }catch{stop()}
    })
    send('initialize',{protocolVersion:1,clientCapabilities:{}})
  })
}
