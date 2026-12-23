// 023 / T003. The host owns the project lock, exact candidate, admission,
// consent and executable path. Never pass browser/model input through to verify.
import {resolveCli} from './cli.mjs'
import {execFile} from 'node:child_process'
import {createHash,randomUUID} from 'node:crypto'
import {constants as C} from 'node:fs'
import {lstat,mkdir,open,realpath} from 'node:fs/promises'
import {homedir} from 'node:os'
import {basename,dirname,isAbsolute,join,posix,resolve} from 'node:path'
import {promisify} from 'node:util'
import {crc32} from 'node:zlib'

const run=promisify(execFile)
const bindingDirectory='.dycard',cliName='interest-card-cli'
const sha=data=>createHash('sha256').update(data).digest('hex')
const object=x=>!!x&&typeof x==='object'&&!Array.isArray(x)
const matches=id=>typeof id==='string'&&/^card_[0-9]{1,26}_ext$/.test(id)
const media=/\.(?:png|jpe?g|webp|gif|svg|mp3|wav|ogg|m4a|aac|flac|mp4|mov|webm|woff2?|ttf|otf|glb)$/i
const segment=s=>s&&s!=='.'&&s!=='..'&&!s.endsWith('.')&&s===s.trim()&&!/[\\:%\0-\x1f\x7f]/.test(s)
const relative=p=>typeof p==='string'&&p.length<=512&&p.split('/').every(segment)
const safe=p=>relative(p)&&!p.split('/').some(s=>s.startsWith('.'))
const none={commandPassed:false,verified:false,interactive:false,device:false}
class Denied extends Error {}
const check=(value,report)=>{if(!value)throw new Denied(report)}
const failed=e=>({ok:false,...none,report:e instanceof Denied?e.message:'兴趣卡证据不可读或状态异常，未能验证。'})

// Positive write area. Platform scripts, dependency metadata, dot files,
// generated output and server administration stay outside the grant.
function protectedPath(path) {
  if(!safe(path)||path.normalize('NFKC')!==path)return true
  if(['DESIGN.md','README.md','config/card-routing.json','feed/feed-card.json'].includes(path))return false
  if(!/^(?:(?:opencard|server|closed-domain-server)\/)?src\//.test(path)||
      !/\.(?:[cm]?[jt]sx?|s?css|less|json|ttml|ttss|md)$/i.test(path))return true
  const words=path.replace(/([a-z])([A-Z])/g,'$1-$2')
  return /(?:^|[\/._ -])(?:scripts?|node_modules|dist|build|verify|pack|dev-run|lint|check-routes|validate-feed-card|start-server|init-mysql-db|package|lock|env|secrets?|secretkeys?|sessions?|credentials?|creds?|cookies?|auth|oauth|authorization|login|passwords?|tokens?|keys?|apikeys?|private|passwd|id_rsa|id_ed25519|webpack|vite|babel|tsconfig)(?:$|[\/._ -])/i.test(words)
}

// These are proposals only. No plan can reach the CLI runner below.
function plan(input) {
  const invalid=()=>({ok:false,executed:false,report:'依赖或素材参数超出允许的操作范围。'})
  if(!object(input))return invalid()
  const {action,target='root',name,path}=input
  let args
  if(action==='transfer'&&Object.keys(input).every(k=>['action','path'].includes(k))&&
     typeof path==='string'&&/^\.tmp\/[\p{L}\p{N}_][\p{L}\p{N}_.-]{0,150}$/u.test(path)&&
     media.test(path)&&!/\.svg$/i.test(path)){
    args=['transfer-file',path]
  }else if(['add','remove'].includes(action)&&Object.keys(input).every(k=>['action','target','name'].includes(k))&&
      ['root','server','opencard'].includes(target)&&typeof name==='string'&&name.length<=214&&
      /^(?:@[a-z0-9][\w-]*\/)?[a-z0-9][a-z0-9._-]*(?:@\d+\.\d+\.\d+)?$/.test(name)&&!name.includes('..')&&
      !(action==='remove'&&/@\d+\.\d+\.\d+$/.test(name))){
    args=['deps',action,name,...(target==='root'?[]:['--target',target])]
  }else return invalid()
  return {ok:true,executed:false,requiresApproval:true,args:[...args,'--json'],
    report:'仅供宿主审核。执行前另核项目、包版本或素材来源、用途、实际格式和大小。'}
}

const code=/\.(?:[cm]?[jt]sx?|ttml)$/i
const configNames=['app.config.ts','app.config.js','app.json']
const routeError='路由需要可静态识别的页面数组。动态配置需人工核对。'
const readText=b=>new TextDecoder('utf-8',{fatal:true}).decode(b)
function json(bytes,message) {
  try{const x=JSON.parse(readText(bytes));if(object(x))return x}catch{}
  throw new Denied(message)
}

// Parse literals only. No require() of the project's config, plugins or build.
async function routes(name,bytes) {
  if(name.endsWith('.json'))return json(bytes,'页面配置不是有效的 JSON 对象。')
  const {default:ts}=await import('../../web/node_modules/typescript/lib/typescript.js')
    .catch(()=>{throw new Denied('宿主缺少 TypeScript 路由解析器。')})
  const tree=ts.createSourceFile(name,readText(bytes),ts.ScriptTarget.Latest,false)
  check(!tree.parseDiagnostics.length,'页面配置语法错误。')
  function value(node,depth=0) {
    check(node&&depth<10,routeError)
    if(ts.isStringLiteralLike(node))return node.text
    if(ts.isAsExpression(node)||ts.isSatisfiesExpression(node)||ts.isParenthesizedExpression(node))
      return value(node.expression,depth+1)
    if(ts.isArrayLiteralExpression(node))return node.elements.map(x=>value(x,depth+1))
    if(ts.isCallExpression(node)&&ts.isIdentifier(node.expression)&&node.expression.text==='defineAppConfig'&&node.arguments.length===1)
      return value(node.arguments[0],depth+1)
    check(ts.isObjectLiteralExpression(node),routeError)
    const out=Object.create(null)
    for(const item of node.properties){
      check(!ts.isSpreadAssignment(item)&&!ts.isComputedPropertyName(item.name),routeError)
      const key=item.name.text
      if(!['pages','subpackages','subPackages','root'].includes(key))continue
      check(ts.isPropertyAssignment(item)&&!Object.hasOwn(out,key),routeError)
      out[key]=value(item.initializer,depth+1)
    }
    return out
  }
  const entry=tree.statements.filter(ts.isExportAssignment)
  check(entry.length===1,routeError)
  return value(entry[0].expression)
}

const routingPath='config/card-routing.json'
function routing(bytes){
  check(bytes?.length&&bytes.length<=2*1024*1024,'缺少登记范围内的平台路由。请由宿主单独核对部署声明。')
  const cfg=json(bytes,'平台路由不是有效的 JSON 对象。')
  check(cfg.isCardTypeUpdating!==true,'平台路由处于切换中。')
  check(Object.hasOwn(cfg,'server_deploy_mode')&&['none','vefaas'].includes(cfg.server_deploy_mode),
    '部署方式 server_deploy_mode 缺失或无效，需明确选择 none 或 vefaas。')
}
function inspectSupplement(files){
  if(!files.has(routingPath))return null
  try{
    routing(files.get(routingPath))
    return {ok:true,report:'部署声明格式有效，未核对部署适用性或平台版本。'}
  }catch(e){return failed(e)}
}

async function inspect({files}={}) {
  try {
    check(files instanceof Map&&files.size>0&&files.size<=30000,'缺少登记的兴趣卡文件或清单过大。')
    for(const [p,b] of files)check(relative(p)&&Buffer.isBuffer(b),'文件清单需要相对路径和二进制内容。')
    const get=path=>{
      const bytes=files.get(path)
      check(bytes?.length&&bytes.length<=2*1024*1024,'入口或文本资源缺失、为空或超过离线检查上限。')
      return bytes
    }
    check(files.has('feed/feed-card.json'),'缺少兴趣卡展示配置。')
    const feed=json(get('feed/feed-card.json'),'缺少有效的兴趣卡展示配置。')
    check(Object.keys(feed).length>0,'兴趣卡展示配置为空。')
    routing(files.get(routingPath))
    let pages=0,assets=0,external=0
    for(const [prefix,label] of [['opencard/src/','卡面'],['src/','落地页']]){
      const configs=configNames.filter(p=>files.has(prefix+p))
      const entry=stem=>['','.tsx','.ts','.jsx','.js','.mjs','.ttml','/index.tsx','/index.jsx','/index.ts','/index.js']
        .some(s=>code.test(stem+s)&&files.get(prefix+stem+s)?.length)
      check(configs.length<=1,label+'存在多份入口路由，无法判定生效版本。')
      if(!configs.length){
        check(entry('index'),label+'缺少静态入口或可判定的路由。')
        pages++
        continue
      }
      const file=prefix+configs[0],cfg=await routes(file,get(file))
      check(Array.isArray(cfg.pages)&&cfg.pages.length,routeError)
      const targets=[...cfg.pages]
      const groups=cfg.subPackages??cfg.subpackages??[]
      check(Array.isArray(groups)&&!(cfg.subPackages&&cfg.subpackages),routeError)
      for(const sub of groups){
        check(safe(sub?.root)&&Array.isArray(sub.pages),routeError)
        for(const page of sub.pages){check(safe(page),routeError);targets.push(sub.root+'/'+page)}
      }
      check(new Set(targets).size===targets.length&&targets.length<=256,label+'路由重复或数量超限。')
      for(const target of targets){
        check(safe(target)&&entry(target),label+'路由引用的页面未登记、越界或为空。')
        pages++
      }
    }
    for(const [name,bytes] of files){
      if(!/^(?:opencard\/src|src|feed)\//.test(name)||!/\.(?:[cm]?[jt]sx?|s?css|less|ttml|ttss|json)$/i.test(name))continue
      const text=readText(get(name))
      check(!/<(?:web-?view|iframe)\b/i.test(text),'发现不支持的网页嵌入组件。')
      // Check only literal asset references. Remote origin and rendering
      // cannot be proven by matching a string.
      for(const m of text.matchAll(/["'\x60]([^"'\x60\r\n]{1,2048})["'\x60]|url\(\s*([^'"\s()]{1,2048})\s*\)/g)){
        const ref=m[1]??m[2],path=ref.split(/[?#]/,1)[0]
        if(!media.test(path)||ref.includes('$'+'{'))continue
        if(/^https:\/\//i.test(path)){
          const url=new URL(ref)
          check(!url.username&&!url.password&&!url.search,'素材地址含凭据或时效参数，需核对转存来源。')
          external++
          continue
        }
        const base=name.startsWith('opencard/')?'opencard/':''
        const local=path.startsWith('@/')?base+'src/'+path.slice(2):path.startsWith('/')?base+path.slice(1):posix.join(posix.dirname(name),path)
        check(safe(local)&&files.get(local)?.length,'素材引用未登记、为空或地址不安全。')
        assets++
      }
    }
    return {ok:true,...none,pages,assets,external,report:'离线检查覆盖 '+pages+' 个卡面和落地页入口、'+assets+
      ' 处本地素材引用。'+external+' 处远端素材未联网核实。未验证平台构建、交互或真机。'}
  }catch(e){return failed(e)}
}


// A stage grant lives only in this trusted process and is consumed once.
// The same host must also compare candidate file hashes before and after verify.
const grants=new Map()
const bindingError='平台项目、会话或临时副本绑定不符。'
const changed='平台或项目绑定发生变化，本次证据已失效。'
const canonical=p=>typeof p==='string'&&isAbsolute(p)&&resolve(p)===p&&p!=='/'
const same=(a,b)=>a.dev===b.dev&&a.ino===b.ino
const stable=(a,b)=>same(a,b)&&a.size===b.size&&a.ctimeMs===b.ctimeMs
const inside=(dir,p)=>p===dir||p.startsWith(dir+'/')
async function directory(path,privateOnly=false){
  check(canonical(path),bindingError)
  const st=await lstat(path)
  check(st.isDirectory()&&st.uid===process.getuid()&&!(st.mode&(privateOnly?0o077:0o022))&&
    await realpath(path)===path,bindingError)
  return st
}

async function readFile(path,limit) {
  const st=await lstat(path)
  check(st.isFile()&&st.uid===process.getuid()&&st.nlink===1&&st.size>0&&st.size<=limit&&
    await realpath(path)===path,bindingError)
  const file=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const verify=async()=>{
      check(stable(st,await file.stat())&&stable(st,await lstat(path))&&await realpath(path)===path,changed)
    }
    await verify()
    const data=Buffer.alloc(st.size)
    for(let offset=0;offset<data.length;){
      const {bytesRead}=await file.read(data,offset,data.length-offset,offset)
      check(bytesRead>0,changed)
      offset+=bytesRead
    }
    await verify()
    return {data,st}
  }finally{await file.close()}
}

async function binding(root,id,privateOnly=false) {
  const dir=await directory(root,privateOnly)
  const meta=join(root,bindingDirectory),local=await directory(meta,privateOnly)
  const {data,st}=await readFile(join(meta,'project.json'),65536)
  check(same(dir,await directory(root,privateOnly))&&same(local,await directory(meta,privateOnly)),changed)
  const {version,platform,projectId,remoteRoot,conversationId}=json(data,bindingError)
  check(version===1&&platform==='ext'&&projectId===id&&remoteRoot==='card-app'&&
    typeof conversationId==='string'&&/^conv_[a-zA-Z0-9_-]{1,96}_ext$/.test(conversationId),bindingError)
  const stamp=sha(JSON.stringify([dir.dev,dir.ino,local.dev,local.ino,st.dev,st.ino,st.ctimeMs,sha(data)]))
  return {fields:{version,platform,projectId,remoteRoot,conversationId},stamp}
}

async function stage({source,root,id}={}) {
  try {
    check(matches(id)&&canonical(source)&&canonical(root)&&!inside(source,root)&&!inside(root,source),bindingError)
    const from=await binding(source,id),dest=await directory(root,true)
    const dir=join(root,bindingDirectory)
    await mkdir(dir,{mode:0o700}) // Never reuse an existing directory.
    check(same(dest,await directory(root,true)),changed)
    await directory(dir,true)
    const file=await open(join(dir,'project.json'),C.O_WRONLY|C.O_CREAT|C.O_EXCL|C.O_NOFOLLOW,0o600)
    try{await file.writeFile(JSON.stringify(from.fields))}finally{await file.close()}
    const to=await binding(root,id,true)
    check(from.stamp===(await binding(source,id)).stamp&&same(dest,await directory(root,true))&&
      JSON.stringify(to.fields)===JSON.stringify(from.fields),changed)
    for(const [p,g] of grants)if(g.until<=Date.now())grants.delete(p)
    check(grants.size<128,'未使用的临时授权过多。')
    grants.set(root,{source,id,from:from.stamp,to:to.stamp,conversation:to.fields.conversationId,until:Date.now()+900000})
    return {ok:true,...none,report:'已在私有副本重建白名单绑定，尚未访问平台。'}
  }catch(e){
    if(e.code==='ENOENT')return failed(new Denied('缺少已绑定的项目元数据或宿主临时目录。'))
    if(e.code==='EEXIST')return failed(new Denied('临时副本已含平台元数据，拒绝覆盖。'))
    return failed(e)
  }
}

async function executable(cli,root,source) {
  const reason='仅允许宿主指定工程目录外的官方 CLI。'
  check(canonical(cli)&&basename(cli)===cliName,reason)
  const path=await realpath(cli).catch(()=>{throw new Denied('受信宿主没有可用的官方 CLI。')})
  for(const dir of [root,source])check(!inside(dir,cli)&&!inside(dir,path),reason)
  const st=await lstat(path)
  check(st.isFile()&&[0,process.getuid()].includes(st.uid)&&!(st.mode&0o022)&&(st.mode&0o111),reason)
  return {path,st}
}

async function invoke(cli,args,cwd,signal,owner,sandboxOnly) {
  const cmd=args[0]
  const timeout=cmd==='verify'?630000:cmd==='browser'?330000:45000
  let result
  try{
    result=await run(cli,[...args,'--json'],{
      cwd,timeout,signal,killSignal:'SIGKILL',maxBuffer:8*1024*1024,encoding:'utf8',
      env:{HOME:owner,PATH:[dirname(process.execPath),dirname(cli),'/usr/bin','/bin','/opt/homebrew/bin'].join(':'),LANG:'en_US.UTF-8'}
    })
  }catch(e){
    // Never echo project details, stderr, session paths or vendor output.
    if(cmd==='verify'&&sandboxOnly&&!signal?.aborted&&!e.killed&&e.stdout){
      let receipt
      try{receipt=JSON.parse(e.stdout)}catch{}
      const details=receipt?.error?.details
      if(receipt?.ok===false&&receipt.error?.code==='CARD_VERIFY_FAILED'&&details?.full===true&&
        details.status==='completed'&&Number.isSafeInteger(details.exitCode)&&details.exitCode>0){
        return {data:details}
      }
    }
    const reason=signal?.aborted?'已取消':e.killed?'已超时':
      /ERR_MODULE_NOT_FOUND|MODULE_NOT_FOUND/.test(e.stderr)?'缺少运行依赖':
      /CARD_VERIFY_FAILED/.test(e.stdout)?'沙箱校验失败':'执行失败'
    let stage=cmd
    if(cmd==='browser'){
      stage+=' '+args[1]
      let code
      try{code=JSON.parse(e.stdout).code}catch{}
      if(['USAGE','OPEN_FAILED','NO_LANDING','SHOT_FAILED','DEV_NOT_READY','SESSION_NOT_OPEN',
          'BROWSER_RUNTIME_MISSING','CLOSE_FAILED','TIMEOUT','BROWSER_PROTOCOL_UNSUPPORTED'].includes(code))stage+=' '+code
    }
    throw new Denied('官方 CLI '+stage+' 阶段'+reason+'，未自动重试。')
  }
  check(!/available .*interest-card-cli upgrade|skills .*out of sync|project skills refreshed/i.test(result.stderr),
    '官方工具或技能有更新，请独立核对版本后再验收。')
  const body=json(Buffer.from(result.stdout),'官方 CLI 未返回有效 JSON。')
  const names={upgrade:['card-upgrade','card-upgrade-check','upgrade'],status:['card-status'],
    verify:['card-verify']}
  const match=cmd==='browser'?body.protocol===1&&body.verb===args[1]&&
    body.session===args[args.indexOf('--session')+1]&&Array.isArray(body.artifacts)
    :names[cmd].includes(body.command)&&object(body.data)
  check(body.ok===true&&match,'官方 CLI 回执缺失或命令不符。')
  return body
}

// The official command can succeed without attesting to a candidate. Do not
// substitute a clean working copy or an unchanged remote HEAD for file proof.
const versionKeys=['remoteRevision','remoteCommitId','remoteHead','remoteVersion','revision','commitId']
const validVersion=v=>Number.isSafeInteger(v)&&v>=0||
  typeof v==='string'&&/^[a-zA-Z0-9][a-zA-Z0-9.:_-]{0,199}$/.test(v)
function statusStamp(data,g) {
  check(data.loggedIn===true&&data.sandboxOnline===true&&data.projectId===g.id&&data.conversationId===g.conversation,bindingError)
  const empty=v=>Array.isArray(v)&&!v.length
  check(data.pendingCommit===false&&empty(data.conflicts)&&empty(data.unsynced?.changed)&&empty(data.unsynced?.deleted)&&
    Object.values(data.unsynced).every(x=>!Array.isArray(x)||!x.length)&&!data.remoteChanged&&!data.behind,
    '平台同步状态不明、有冲突或有未同步变更，未执行上传。')
  const fields=[...versionKeys,'baseRevision','latestCommitId','remoteHash','manifestHash','lastSyncCommitId']
  return sha(JSON.stringify(fields.map(k=>data[k])))
}

// A strict optional evidence format, not an assumption about CLI availability.
// Exact path sets are required, not just an intersection with registered files.
function manifestHash(rows) {
  if(!Array.isArray(rows)||!rows.length||rows.length>12000)return null
  const map=new Map(),seen=new Set()
  for(const row of rows){
    if(!object(row)||!safe(row.path)||typeof row.hash!=='string'||!/^[0-9a-f]{64}$/.test(row.hash))return null
    const key=row.path.normalize('NFKC').toLowerCase()
    if(seen.has(key))return null
    seen.add(key)
    map.set(row.path,row.hash)
  }
  return sha(JSON.stringify([...map.keys()].sort().map(path=>({path,hash:map.get(path)}))))
}

// Check fresh, bounded PNG artifacts only. Never expose paths or infer user
// interactions, visual quality, or device results from an image.
async function evidence(body,root,area,name,save) {
  const artifacts=body.artifacts
  const path=artifacts?.[0]?.path
  check(Array.isArray(artifacts)&&artifacts.length===1&&!artifacts[0]?.downloadError&&canonical(path)&&
    path===join(root,bindingDirectory,'artifacts','browser',body.session,name+'.png'),'缺少当前独立会话的截图。')
  check(body.page?.in===(area==='landing'?'landing':'card')&&body.data?.area===(area==='face'?'face':'page')&&
    !body.data.truncated,'截图实际页面或区域不匹配，或长图被截断。')
  const {data}=await readFile(path,16*1024*1024)
  const bad='预览截图格式或尺寸无效。'
  check(data.length>=57&&data.subarray(0,8).toString('hex')==='89504e470d0a1a0a',bad)
  let hasData=false,done=false
  for(let i=8;i<data.length;){
    check(!done&&i+12<=data.length,bad)
    const len=data.readUInt32BE(i),end=i+8+len,type=data.toString('ascii',i+4,i+8)
    check(end+4<=data.length&&crc32(data.subarray(i+4,end))===data.readUInt32BE(end),bad)
    if(i===8)check(type==='IHDR'&&len===13,bad)
    if(type==='IDAT'&&len)hasData=true
    if(type==='IEND')done=len===0
    i=end+4
  }
  const width=data.readUInt32BE(16),height=data.readUInt32BE(20)
  const min=area==='face'?64:300
  check(done&&hasData&&width>=min&&height>=min&&width<=4096&&height<=32768,bad)
  if(save)await save(area,data)
  return {area,width,height,sha256:sha(data)}
}

async function verify({root,id,signal,authorize,cli,preview=false,sandboxOnly=false,save,manifest,owner=homedir()}={}) {
  let commandPassed=false,versionObserved=false
  try{
    check(authorize===true&&typeof preview==='boolean'&&typeof sandboxOnly==='boolean'&&(!sandboxOnly||preview),'尚未明确授权官方平台校验。')
    const g=grants.get(root)
    check(g&&g.id===id&&g.until>Date.now(),'未找到当前隔离副本的有效绑定。')
    grants.delete(root)
    const candidate=manifestHash(manifest)
    check(candidate,'宿主候选文件清单缺失或格式无效，未调用平台。')
    const binary=await executable(cli,root,g.source)
    async function guard(){
      check(!signal?.aborted,'平台校验已取消。')
      const current=await executable(cli,root,g.source)
      check(current.path===binary.path&&stable(current.st,binary.st)&&
        g.from===(await binding(g.source,id)).stamp&&g.to===(await binding(root,id,true)).stamp,changed)
    }
    async function call(...args){
      await guard()
      const data=await invoke(cli,args,root,signal,owner,sandboxOnly)
      await guard()
      return data
    }
    const version=(await call('upgrade','--check')).data
    check(version.updateAvailable===false&&version.pathCli!=='shadowed','官方 CLI 版本待更新或不明，未执行升级。')
    const status=async()=>(await call('status')).data
    const before=await status(),initial=statusStamp(before,g)
    const full=(await call('verify','--full','--timeout','600')).data
    check(full.full===true&&(full.exitCode===0||sandboxOnly&&Number.isSafeInteger(full.exitCode)&&full.exitCode>0)&&full.status==='completed'&&full.conversationId===g.conversation&&
      (!Object.hasOwn(full,'projectId')||full.projectId===id),'平台全量校验尚未完成、失败或指向了其他项目。')
    commandPassed=full.exitCode===0
    const recheck=async()=>{
      const after=await status()
      check(initial===statusStamp(after,g),changed)
      if(Object.hasOwn(after,'manifest')||Object.hasOwn(before,'manifest')){
        const first=manifestHash(before.manifest)
        check(first&&manifestHash(after.manifest)===first&&(sandboxOnly||first===candidate),changed)
      }
    }
    await recheck()
    const revision=versionKeys.find(k=>validVersion(before[k]))
    versionObserved=!!revision
    // Explicit observation of an existing sandbox never attests to the local
    // candidate. Reject contradictory identifiers even in observation mode.
    check(versionKeys.every(k=>!Object.hasOwn(before,k)||!Object.hasOwn(full,k)||full[k]===before[k]),changed)
    if(!sandboxOnly){
      check(revision&&full[revision]===before[revision],
        '缺少贯穿校验前后和全量回执的同一版本标识，无法确认本次候选。')
      const remote=manifestHash(full.manifest)
      check(remote,'平台全量回执未提供有效的逐文件 SHA-256 清单，无法确认本次候选。')
      check(remote===candidate,'平台清单与宿主候选的路径或文件摘要不一致。')
    }
    const screenshots=[]
    if(preview){
      for(const landing of [false,true]){
        const session='maoe-'+randomUUID()
        const browser=(verb,...args)=>call('browser',verb,'--session',session,...args)
        try{
          // The first stable DOM can be the loading screen. Let the remote
          // viewer settle, then require the CLI to recheck stability. Human
          // inspection is still necessary for canvases and delayed content.
          const conditions=landing?['ms:8000','stable']:['stable']
          const opened=await browser('open','--viewport','375x812','--timeout','45s',
            ...(landing?['--page','landing']:[]),...conditions.flatMap(c=>['--expect',c]))
          check(opened.outcome==='opened'&&Array.isArray(opened.expect)&&
            conditions.every(cond=>opened.expect.some(row=>row.cond===cond&&row.ok===true)),
            '未能在独立会话确认页面稳定。')
          for(const area of landing?['landing']:['card','face']){
            const flags=landing?['--full']:area==='face'?['--area','face']:[]
            const body=await browser('shot',...flags,'--name',area)
            screenshots.push(await evidence(body,root,area,area,save))
          }
        }finally{
          if(!signal?.aborted)await browser('close')
        }
      }
      check(new Set(screenshots.map(x=>x.sha256)).size===3,'预览截图重复，未取得三个不同的画面。')
      await recheck()
    }
    if(sandboxOnly)return {ok:commandPassed,commandPassed,verified:false,versionObserved,interactive:false,device:false,
      screenshots,report:(commandPassed?'沙箱校验通过。':'沙箱校验失败。')+
        '已取得三张预览。未绑定候选版本，未证明交互或真机体验。'}
    return {ok:true,commandPassed,verified:true,versionObserved,interactive:false,device:false,screenshots,
      report:'官方沙箱全量校验通过，版本标识和文件清单与候选一致。'+
        (preview?'已核对三份 PNG 文件，尚未评图。':'')+
        '交互和真机体验尚未验证。'}
  }catch(e){
    const result=failed(e)
    return {...result,commandPassed,versionObserved,
      report:(commandPassed?'平台全量命令已通过，候选验收未通过。':'')+result.report}
  }
}

const bindFile=path=>path==='feed/feed-card.json'
export const adapter=Object.freeze({id:'douyin',bindingDirectory,cliName,resolveCli,matches,bindFile,protectedPath,inspect,inspectSupplement,stage,verify,plan})
