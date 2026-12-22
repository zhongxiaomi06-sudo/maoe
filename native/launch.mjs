// Finder entry. The official DSH CLI owns Web, authentication and its plugin graph.
import {labEntry} from '../web/lab-entry.mjs'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {lstat,mkdir,mkdtemp,realpath,rename,rm,writeFile} from 'node:fs/promises'
import {createServer} from 'node:net'
import {homedir,tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {setTimeout as sleep} from 'node:timers/promises'
import {fileURLToPath} from 'node:url'

const root=fileURLToPath(new URL('./',import.meta.url))
const bin=join(root,'runtime/node_modules/@deepseek-ai/dsh/lib/bin.js')
const flags=new Set(process.argv.slice(2))
const lab=process.env.MAOE_LAB_ID
const labPort=process.env.MAOE_LAB_PORT
const models=process.env.MAOE_LAB_MODELS
let scoped
try{scoped=Boolean(await labEntry(import.meta.url,'launch'))}catch{
  console.error('项目副本的绑定或启动环境无效。请从副本的启动文件进入。')
  process.exit(2)
}
const unattended=flags.has('--no-open')
const verify=flags.has('--check')
const checkLinked=flags.has('--check-linked')
const useLocal=flags.has('--local')
const useArk=flags.has('--ark-profile')
if([...flags].some(k=>!['--check','--check-linked','--local','--ark-profile','--no-open','--open'].includes(k))||
    (checkLinked&&(flags.size!==1||scoped))||
    (unattended&&flags.has('--open'))||(verify&&(useLocal||useArk||flags.has('--open')))){
  console.error('启动参数冲突。自检不加载模型或方舟配置，也不打开浏览器。')
  process.exit(2)
}
if(scoped&&(verify||useLocal||useArk)){
  console.error('项目副本不支持主窗口的自检、本机推理或方舟配置。')
  process.exit(2)
}
const host='127.0.0.1'
const port=verify?0:scoped?Number(labPort):4857
const isolated=verify||(scoped&&models!=='1')
// macOS may spell the temporary parent /var even when its canonical path is
// /private/var. Keep the host's strict no-alias storage check intact.
const scratch=await mkdtemp(join(await realpath(tmpdir()),'maoe-native-'))
const env={
  HOME:verify?scratch:homedir(),TMPDIR:scratch,NO_COLOR:'1',
  PATH:isolated?dirname(process.execPath)+':/usr/bin:/bin:/usr/sbin:/sbin':process.env.PATH,
}
if(isolated)env.MAOE_TEST_HOME=env.HOME
if(scoped)Object.assign(env,{MAOE_LAB_ID:lab,MAOE_LAB_PORT:labPort,MAOE_LAB_MODELS:models||'0'})
if(scoped&&process.env.MAOE_LINKED==='1')env.MAOE_LINKED='1'
const home=join(env.HOME,'.maoe-independent')
const entry=join(home,'lab-entry.url')
let published
let app,model,closing
function running(child){
  return child?.pid && child.exitCode===null && child.signalCode===null
}
async function terminate(child){
  if(!running(child))return
  const exited=once(child,'exit')
  const timer=setTimeout(()=>{if(running(child))child.kill('SIGKILL')},8000)
  child.kill('SIGTERM')
  try{await exited}finally{clearTimeout(timer)}
}
function stop(){
  return closing??=(async()=>{
    await terminate(app)
    await terminate(model)
    await rm(scratch,{recursive:true,force:true})
  })()
}
for(const signal of ['SIGINT','SIGTERM','SIGHUP'])process.on(signal,stop)

async function available(port){
  const check=createServer()
  check.listen({host,port,exclusive:true})
  try{await once(check,'listening')}catch{return false}
  await new Promise(resolve=>check.close(resolve))
  return true
}

async function privateDir(path,create=true){
  if(create)await mkdir(path,{mode:0o700,recursive:true})
  const info=await lstat(path)
  if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077)||await realpath(path)!==path)
    throw Error('storage')
}

async function clearEntry(){
  if(!published)return
  const info=await lstat(entry).catch(()=>null)
  if(info?.ino===published.ino&&info.dev===published.dev)await rm(entry,{force:true})
  published=null
}

async function publishEntry(address){
  // A locked lab launcher consumes and unlinks this file. No browser token in logs.
  const temp=join(home,'.lab-entry-'+process.pid)
  await writeFile(temp,address+'\n',{mode:0o600,flag:'wx'})
  try{
    const info=await lstat(temp)
    await rename(temp,entry)
    published=info
    setTimeout(()=>clearEntry().catch(()=>{}),120000).unref()
  }finally{await rm(temp,{force:true})}
}

async function startLocal(){
  const {preflight}=await import('../web/local.mjs')
  const models=join(home,'models')
  await privateDir(models)
  // Never attach a project to an unknown listener, even if it advertises Qwen.
  if(!await available(11985))throw Error('local')
  if(closing)return
  model=spawn('ollama',['serve'],{stdio:'ignore',cwd:scratch,env:{
    ...env,HOME:scratch,OLLAMA_MODELS:models,OLLAMA_HOST:host+':11985',
    OLLAMA_NO_CLOUD:'1',OLLAMA_NOPRUNE:'1',OLLAMA_NUM_PARALLEL:'1',OLLAMA_CONTEXT_LENGTH:'16384',
  }})
  try{await once(model,'spawn')}catch{throw Error('local')}
  const deadline=Date.now()+8000
  while(!closing&&running(model)&&Date.now()<deadline){
    try{
      await preflight(AbortSignal.timeout(900))
      if(running(model))return
    }catch{await sleep(250)}
  }
  throw Error('local')
}

async function verifyHost(address){
  const origin=new URL(address).origin
  const options={redirect:'manual',signal:AbortSignal.timeout(10000)}
  const request=(path,cookie='')=>{
    const headers={'Origin':origin,'Content-Type':'application/json','X-MAOE-Request':path}
    if(cookie)headers.Cookie=cookie
    const query=path==='status'?{}:{method:'POST',body:JSON.stringify({action:path==='engineer'?'history':'catalog'})}
    return fetch(origin+'/maoe/api/'+path,{...options,...query,headers})
  }
  for(const path of ['status','intake',...(checkLinked?['engineer']:[])]){
    const res=await request(path)
    if(![401,403].includes(res.status))throw Error('auth')
    await res.body?.cancel()
  }
  const entry=await fetch(address,options)
  const cookie=entry.headers.getSetCookie().map(line=>line.split(';')[0]).join('; ')
  if(entry.status!==303||!cookie)throw Error('auth')
  const status=await request('status',cookie)
  const catalog=await request('intake',cookie)
  if(!status.ok||!catalog.ok)throw Error('http')
  const info=await status.json()
  const result=await catalog.json()
  if(checkLinked){
    if(!info.linked||!info.native||!Array.isArray(result.projects)||result.unavailable)throw Error('host')
    const page=await fetch(origin+'/maoe/engineer.html',{...options,headers:{Cookie:cookie}})
    const history=await request('engineer',cookie)
    if(info.engineering!==true||!page.ok||!(await page.text()).includes('engineer.js')||
       !history.ok||!Array.isArray((await history.json()).runs))throw Error('engineering')
    console.log(JSON.stringify({registered:result.projects.length,engineering:true,media:info.media,voice:info.speechConfigured,
      ready:info.profiles.filter(p=>p.ready).map(p=>p.id)}))
    return
  }
  const required=['native','delivery','council','research','speech','projects','intake','cards']
  if(required.some(key=>info[key]!==true)||info.local!==false||info.version!=='0.3.0-rc.4'||
     !Array.isArray(result.projects)||result.projects.length!==0||result.unavailable)throw Error('host')
}

async function run(){
  if(port&&!await available(port)){
    console.error(port+' 已被占用。已启动 MAOE 时，请返回原浏览器窗口。')
    process.exitCode=1
    return
  }
  if(scoped)await privateDir(env.HOME,false)
  await privateDir(home)
  if(scoped)await rm(entry,{force:true})
  for(const dir of ['profile','records','workspace'])await privateDir(join(home,dir))
  const workspace=join(home,'workspace')
  if(useLocal)await startLocal()
  if(closing)return
  const patch=join(scratch,'maoe.yml')
  const overlay=[{insert:[{id:'maoe-dsh',name:join(root,'index.mjs')}]}]
  if(useLocal)overlay.push({id:'agent-default-model',config:{provider:'maoe-local',model:'qwen2.5:7b'}})
  await writeFile(patch,JSON.stringify(overlay),{mode:0o600,flag:'wx'})
  if(closing)return
  const childEnv={...env,DSH_HOME:join(home,'profile'),MAOE_DSH_BIN:bin,DSH_TELEMETRY_DISABLED:'1',
    MAOE_DELIVERY_DIR:join(home,'records'),MAOE_LOCAL:useLocal?'1':'0',MAOE_ARK_PROFILE:useArk?'1':'0'}
  const args=[bin,'web','--patch',join(root,'discussion.json'),'--patch',patch,'--host',host,'--port',String(port)]
  if(verify||unattended||checkLinked)args.push('--no-open')
  console.log('正在启动 DeepSeek Harness …','独立协作版，外发模型需另行确认。')
  if(useLocal&&!running(model))throw Error('local')
  model?.once('exit',()=>{
    if(closing)return
    console.error('本机模型已退出，停止本次服务。')
    process.exitCode=1
    void stop()
  })
  app=spawn(process.execPath,args,{env:childEnv,cwd:workspace,stdio:['ignore','pipe','pipe']})
  const exited=new Promise(resolve=>app.once('exit',resolve))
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
  if(port&&new URL(address).origin!=='http://'+host+':'+port)throw Error('host')
  if(verify||checkLinked){
    await verifyHost(address)
    if(checkLinked)return
    console.log('DSH 自检通过。匿名访问已拒绝，签名登录、插件状态及临时空项目列表均已核对。')
    return
  }
  if(scoped&&unattended&&!closing)await publishEntry(address)
  console.log('已启动 http://'+host+':'+port+'/  ·  点击左侧 MAOE · 项目调度。保留此窗口，按 Control + C 停止。')
  const code=await exited
  if(!closing&&code!==0)process.exitCode=1
}
try{await run()}catch(error){
  if(!closing){
    const reason=['timeout','auth','http','local','storage','exit','host','spawn'].includes(error.message)?error.message:'start'
    if(reason==='local')console.error('独立模型未就绪。请检查 Ollama、11985 端口与独立模型库，未切换云端。')
    else console.error('启动或自检未通过，请确认运行依赖和本机存储。',reason)
    process.exitCode=1
  }
}finally{
  try{await clearEntry()}finally{await stop()}
}
