// Finder entry. The official DSH CLI owns Web, authentication and its plugin graph.
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {lstat,mkdir,mkdtemp,rm,writeFile} from 'node:fs/promises'
import {createServer} from 'node:net'
import {homedir,tmpdir} from 'node:os'
import {join} from 'node:path'
import {setTimeout as sleep} from 'node:timers/promises'
import {fileURLToPath} from 'node:url'
import {preflight} from '../web/local.mjs'

const root=fileURLToPath(new URL('./',import.meta.url))
const bin=join(root,'runtime/node_modules/@deepseek-ai/dsh/lib/bin.js')
const verify=process.argv[2]==='--check'
const env={PATH:process.env.PATH,HOME:homedir(),TMPDIR:tmpdir(),NO_COLOR:'1'}
const host='127.0.0.1'
const port=verify?0:4827
const scratch=await mkdtemp(join(tmpdir(),'maoe-native-'))
const home=verify?join(scratch,'profile'):join(homedir(),'.maoe-dsh')
let model,app,closing=false
function running(child){
  return child?.pid && child.exitCode===null && child.signalCode===null
}
async function terminate(child){
  if(!running(child))return
  const exited=once(child,'exit')
  child.kill('SIGTERM')
  await exited
}
async function stop(){
  if(closing)return
  closing=true
  await terminate(app)
  await terminate(model)
  await rm(scratch,{recursive:true,force:true})
}
for(const signal of ['SIGINT','SIGTERM','SIGHUP'])process.on(signal,stop)

async function available(port){
  const check=createServer()
  check.listen({host,port,exclusive:true})
  try{await once(check,'listening')}catch{return false}
  await new Promise(resolve=>check.close(resolve))
  return true
}

async function local(){
  if(await available(11984)){
    if(closing)return false
    model=spawn('ollama',['serve'],{stdio:'ignore',env:{
      ...env,HOME:scratch,OLLAMA_MODELS:join(env.HOME,'.ollama/models'),
      OLLAMA_HOST:host+':11984',OLLAMA_NO_CLOUD:'1',OLLAMA_NOPRUNE:'1',
      OLLAMA_NUM_PARALLEL:'1',OLLAMA_CONTEXT_LENGTH:'16384',
    }})
    await once(model,'spawn')
  }
  const deadline=Date.now()+8000
  while(!closing&&Date.now()<deadline){
    if(model&&!running(model))break
    try{await preflight(AbortSignal.timeout(900));return true}catch{await sleep(240)}
  }
  return false
}

async function run(){
  if(port&&!await available(port)){
    console.error('4827 已被占用。已启动 MAOE 时，请返回原浏览器窗口。')
    process.exitCode=1
    return
  }
  await mkdir(home,{mode:0o700,recursive:true})
  const info=await lstat(home)
  if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw Error('storage')
  const workspace=join(home,'workspace')
  await mkdir(workspace,{mode:0o700,recursive:true})
  const ready=await local().catch(()=>false)
  if(closing)return
  const patch=join(scratch,'maoe.yml')
  const overlay=[{insert:[{id:'maoe-dsh',name:join(root,'index.mjs')}]}]
  if(ready){
    overlay.push({id:'agent-default-model',config:{provider:'maoe-local',model:'qwen2.5:7b'}})
  }
  await writeFile(patch,JSON.stringify(overlay),{mode:0o600,flag:'wx'})
  const childEnv={...env,DSH_HOME:home,MAOE_DSH_BIN:bin,DSH_TELEMETRY_DISABLED:'1',
    MAOE_LOCAL:ready?'1':'0',MAOE_ARK_PROFILE:verify?'0':'1'}
  if(verify)Object.assign(childEnv,{HOME:scratch,MAOE_DELIVERY_DIR:join(scratch,'records')})
  const args=[bin,'web','--patch',join(root,'discussion.json'),'--patch',patch,'--host',host,'--port',String(port)]
  if(verify)args.push('--no-open')
  console.log('正在启动 DeepSeek Harness …',ready?'已连接本机 Qwen':'本机模型未就绪，云端入口需先配置。')
  app=spawn(process.execPath,args,{env:childEnv,cwd:workspace,stdio:['ignore','pipe','pipe']})
  const exited=once(app,'exit')
  // Never echo the signed entry URL or CLI diagnostics containing user data.
  let announced=false,buffer=''
  const boot=new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('timeout')),50000)
    app.on('exit',()=>{clearTimeout(timer);if(!announced)reject(Error('exit'))})
    app.on('error',()=>{clearTimeout(timer);reject(Error('spawn'))})
    app.stderr.resume()
    app.stdout.on('data',data=>{
      if(announced)return
      buffer=(buffer+data.toString()).slice(-8192)
      const match=buffer.match(/http:\/\/127\.0\.0\.1:\d+\/\?[^\s\x1b]+(?=\s|\x1b)/)
      if(!match)return
      buffer=''
      announced=true
      clearTimeout(timer)
      resolve(match[0])
    })
  })
  const address=await boot
  if(verify){
    const entry=await fetch(address,{redirect:'manual'})
    if(entry.status!==303)throw Error('auth')
    const cookie=entry.headers.getSetCookie().map(line=>line.split(';')[0]).join('; ')
    const request=async(path,opts={})=>{
      const res=await fetch(new URL('/maoe/api/'+path,address),{...opts,headers:{Cookie:cookie,
        Origin:new URL(address).origin,'Content-Type':'application/json'},redirect:'error'})
      if(!res.ok)throw Error('http')
      return res.json()
    }
    const status=await request('status')
    if(!status.native||!status.delivery||!status.council||!status.research||status.version!=='0.3.0-rc.4')throw Error('host')
    console.log('Verified signed launch, owner and MAOE plugin',status)
    if(status.local){
      const reply=await request('chat',{method:'POST',body:JSON.stringify({
        task:'discuss',messages:[{role:'user',content:'请仅输出数字，计算 11 加 12。'}]})})
      if(!/^23[。.]?$/.test(reply.text.trim()))throw Error('local')
      console.log('Local Qwen verified 11 + 12 = 23',reply.tokens,'tokens',reply.ms,'ms')
    }
    return
  }
  console.log('已启动 http://127.0.0.1:4827/  ·  点击聊天输入框旁的「协作」选择模式。保留此窗口，按 Control + C 停止。')
  const [code]=await exited
  if(!closing&&code!==0)process.exitCode=1
}
try{await run()}catch(error){
  if(!closing){
    const reason=['timeout','auth','http','local','storage','exit','host','spawn'].includes(error.message)?error.message:'start'
    console.error('启动或自检未通过，请确认运行依赖和本机存储。',reason)
    process.exitCode=1
  }
}finally{await stop()}
