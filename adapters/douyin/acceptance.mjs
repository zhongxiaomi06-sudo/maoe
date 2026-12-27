// 023 / T003. The host owns the project lock, exact candidate, admission,
// consent and executable path. Never pass browser/model input through to verify.
import {resolveCli} from './cli.mjs'
import * as localImports from './local-imports.mjs'
import {face} from './offline-face.mjs'
import {offlineSourcePath as scriptPath,offlineSourceIssue as scriptIssue} from './offline-source.mjs'
import {ordinary} from '../../web/doc-index.mjs'
import {checkCSS} from '../../web/project-css.mjs'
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
class Denied extends Error {
  constructor(message,code='PROOF'){super(message);this.code=code}
}
const check=(value,report,code)=>{if(!value)throw new Denied(report,code)}
const failed=e=>({ok:false,...none,code:e instanceof Denied?e.code:'PROOF',
  report:e instanceof Denied?e.message:'兴趣卡证据不可读或状态异常，未能验证。'})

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
// Called only on exact, owner-approved output paths. Do not return raw source,
// unscoped names or CLI errors to the model. Missing deployment choices are
// a host decision and are deliberately excluded from automatic repairs.
function repairTarget(files,targets){
  for(const path of targets){
    const bytes=files.get(path)
    if(!Buffer.isBuffer(bytes)||protectedPath(path))continue
    if(path==='feed/feed-card.json'){
      try{
        if(!Object.keys(json(bytes,'')).length)return '展示配置必须是非空 JSON 对象。'
      }catch{return '展示配置必须是非空 JSON 对象。'}
    }
    if(/^(?:opencard\/)?src\/.*\.css$/i.test(path)){
      const issue=checkCSS(readText(bytes))
      if(issue)return issue
    }
  }
}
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

async function inspect(input) {return inspectFiles(input,false)}

// Local diagnosis only. Keep the counter out of inspection inputs and
// receipts so a caller cannot enable catalog resolution for a native check.
async function auditAssets({files,offline}={}){
  const empty={catalogs:0,references:0,uniqueAssets:0}
  if(!(files instanceof Map)||!(offline?.imports instanceof Map)||!(offline.indexed instanceof Map))return empty
  for(const [name,pin] of offline.imports){
    const bytes=files.get(name)
    if(!Buffer.isBuffer(bytes)||sha(bytes)!==pin)return empty
  }
  let catalogs=0,references=0
  const targets=new Set()
  const inspected=await inspectFiles({files,offline},false,paths=>{
    catalogs++
    for(const path of paths){
      references++
      targets.add(path)
    }
  })
  return inspected.ok?{catalogs,references,uniqueAssets:targets.size}:empty
}

// Only a missing declaration can be deferred for a private offline H5
// observation. Never invent a value or relax the platform inspection.
async function canObserveLanding(files){
  if(!files.has(routingPath))return false
  const result=await inspectFiles({files},true)
  return result.ok
}
async function inspectFiles({files,offline}={},observation=false,onCatalog) {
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
    if(observation){
      const cfg=json(get(routingPath),'需要只读路由材料。')
      check(cfg.isCardTypeUpdating!==true&&!Object.hasOwn(cfg,'server_deploy_mode'),'只可单独观察缺少部署声明的离线候选。')
    }else routing(files.get(routingPath))
    let pages=0,assets=0,external=0,mapped=0
    const {assetReader}=await import('./asset-references.mjs')
    const references=assetReader(files,path=>readText(get(path)),media,offline,onCatalog)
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
      if(/\.css$/i.test(name)){
        const issue=checkCSS(text)
        check(!issue,issue,'STYLE_STRUCTURE')
      }
      check(!/<(?:web-?view|iframe)\b/i.test(text),'发现不支持的网页嵌入组件。')
      for(const {ref,mapped:viaMap,literalMedia} of references(name,text)){
        check(typeof ref==='string','素材拼接不能在静态检查中确认。','ASSET_UNRESOLVED')
        const path=ref.split(/[?#]/,1)[0]
        if(!media.test(path)&&!literalMedia)continue
        check(media.test(path)&&!ref.includes('$'+'{'),'素材地址不能在静态检查中确认。','ASSET_ADDRESS')
        if(/^https:\/\//i.test(path)){
          const url=new URL(ref)
          check(!url.username&&!url.password&&!url.search,'素材地址含凭据或时效参数，需核对转存来源。','ASSET_ADDRESS')
          external++
          if(viaMap)mapped++
          continue
        }
        const base=name.startsWith('opencard/')?'opencard/':''
        const local=path.startsWith('@/')?base+'src/'+path.slice(2):path.startsWith('/')?base+path.slice(1):posix.join(posix.dirname(name),path)
        check(safe(local),'素材地址越界或不符合本地路径规则。','ASSET_PATH')
        // A literal can also be a key or a suffix joined to a remote base.
        // Neither a filename match elsewhere nor syntax proves resolution.
        check(files.has(local),'登记范围内无法按字面路径定位素材。需核实引用位置或动态拼接方式。','ASSET_UNRESOLVED')
        check(files.get(local).length,'已登记的素材为空。','ASSET_EMPTY')
        assets++
      }
    }
    return {ok:true,...none,pages,assets,external,mapped,report:'离线检查覆盖 '+pages+' 个卡面和落地页入口、'+assets+
      ' 处本地素材引用。'+external+' 处远端引用未联网核实，其中 '+mapped+' 处依赖运行时映射。未验证平台构建、交互或真机。'}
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
    if(cmd==='verify'&&!signal?.aborted&&!e.killed&&e.stdout){
      let receipt
      try{receipt=JSON.parse(e.stdout)}catch{}
      const details=receipt?.error?.details
      if([receipt,receipt?.error,details].some(timedOut))throw new Denied('官方平台全量校验超时，未自动重试。','VERIFY_TIMEOUT')
      if(details?.exitCode<0)throw new Denied('平台命令未正常结束，未自动重试。','VERIFY_INCOMPLETE')
      if(sandboxOnly&&receipt?.ok===false&&receipt.error?.code==='CARD_VERIFY_FAILED'&&details?.full===true&&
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
    throw new Denied('官方 CLI '+stage+' 阶段'+reason+'，未自动重试。',
      signal?.aborted?'CANCELLED':e.killed?'VERIFY_TIMEOUT':'CLI_EXIT')
  }
  check(!/available .*interest-card-cli upgrade|skills .*out of sync|project skills refreshed/i.test(result.stderr),
    '官方工具或技能有更新，请独立核对版本后再验收。')
  const body=json(Buffer.from(result.stdout),'官方 CLI 未返回有效 JSON。')
  const names={upgrade:['card-upgrade','card-upgrade-check','upgrade'],status:['card-status'],
    verify:['card-verify']}
  const match=cmd==='browser'?body.protocol===1&&body.verb===args[1]&&
    body.session===args[args.indexOf('--session')+1]&&Array.isArray(body.artifacts)
    :names[cmd].includes(body.command)&&object(body.data)
  if(cmd==='verify'){
    const rows=[body,body.data,body.error,body.error?.details]
    check(!rows.some(timedOut),'官方平台全量校验超时，未自动重试。','VERIFY_TIMEOUT')
    check(!rows.some(row=>row?.exitCode<0),'平台命令未正常结束，未自动重试。','VERIFY_INCOMPLETE')
    check(body.error==null&&(!Object.hasOwn(body,'exitCode')||body.exitCode===0)&&
      (!Object.hasOwn(body,'status')||['success','completed','ok'].includes(body.status))&&
      ![body,body.data].some(row=>row?.success===false||row?.observationOnly||row?.failed||
        row?.cancelled||row?.canceled||row?.aborted||row?.ok===false||row?.error!=null),
      '官方平台校验回执存在失败或冲突标记。','VERIFY_FAILED')
  }
  check(body.ok===true&&match,'官方 CLI 回执缺失或命令不符。','CLI_PROTOCOL')
  return body
}

// The official command can succeed without attesting to a candidate. Do not
// substitute a clean working copy or an unchanged remote HEAD for file proof.
const versionKeys=['remoteRevision','remoteCommitId','remoteHead','remoteVersion','revision','commitId']
// stdout often contains optimistic progress text. Only structured transport
// and command fields matter. In particular, -1 is an incomplete outer run.
const timedOut=row=>row&&(row.timedOut===true||row.timeout===true||
  ['TIMEOUT','DEADLINE','TIMED_OUT'].includes(row.code)||['timeout','timed_out'].includes(row.status))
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
      (!Object.hasOwn(full,'projectId')||full.projectId===id),'平台全量校验尚未完成、失败或指向了其他项目。','VERIFY_FAILED')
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
    let revisionHash
    if(!sandboxOnly){
      check(revision&&full[revision]===before[revision],
        '缺少贯穿校验前后和全量回执的同一版本标识，无法确认本次候选。','REVISION_REQUIRED')
      revisionHash=sha(JSON.stringify([id,g.conversation,revision,before[revision]]))
      // A separate, trusted on-device observer can supply a complete, signed
      // readback of this exact revision. Never override a contradictory manifest.
      if(!Object.hasOwn(full,'manifest'))return {...none,ok:false,commandPassed,versionObserved,revisionHash,
        code:'MANIFEST_REQUIRED',report:'平台全量命令已通过，候选验收未通过。缺少同版逐文件清单。'}
      const remote=manifestHash(full.manifest)
      check(remote,'平台全量回执未提供有效的逐文件 SHA-256 清单，无法确认本次候选。','MANIFEST_INVALID')
      check(remote===candidate,'平台清单与宿主候选的路径或文件摘要不一致。','MANIFEST_MISMATCH')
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
    return {ok:true,commandPassed,verified:true,versionObserved,revisionHash,interactive:false,device:false,screenshots,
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
const buildFile=path=>/^(?:opencard\/)?(?:config\/(?:index|dev|prod)\.ts|tsconfig\.json|babel\.config\.js|package\.json|src\/index\.html|src\/styles\/tokens\.css)$/.test(path)
// The ordinary token-name denylist remains in force for inventory, writes
// and model input. Only explicitly requested local palette sheets qualify.
async function validateBuildFile(path,bytes){
  if(!buildFile(path))return false
  if(!path.endsWith('.css'))return true
  return palette(bytes)
}
// A directly imported stylesheet excluded from general indexing may be
// pinned for this one offline build. It is never a free-form build input.
function palettePath(path){
  if(typeof path!=='string')return false
  const m=/^opencard\/src\/tokens?\.([a-z][a-z0-9-]{0,39})\.css$/.exec(path)
  return !!m&&(m[1]==='generated'||ordinary(m[1])&&
    !/(?:auth|private|access|keys?|secret|credential|password|session|login|user|profile|owner|token|config|server|module|cookie|admin|env|api|[a-z0-9]{32})/.test(m[1]))
}
const offlineSourcePath=path=>scriptPath(path)||palettePath(path)
async function offlineSourceIssue(path,bytes,context){
  if(!palettePath(path))return scriptIssue(path,bytes,context)
  return context?.offlineBuild===true&&await palette(bytes)?null:'SOURCE_POLICY'
}
async function palette(bytes){
  if(!Buffer.isBuffer(bytes)||bytes.length>64*1024)return false
  const {clean}=await import('../../web/project-files.mjs')
  let text
  try{text=readText(bytes)}catch{return false}
  const sensitive=/(?:https?|data|file):|password|passwd|secret|credential|cookie|bearer|authorization|api[-_ ]?key|access[-_ ]?token/i
  if(!clean(text)||checkCSS(text)||sensitive.test(text)||text.includes('\\'))return false
  // Inspect comments too. Only an isolated 40-hex revision in a comment
  // is exempt from the long-identifier rule. At-rules remain forbidden in CSS.
  let quote='',sheet=''
  for(let i=0;i<text.length;i++){
    if(text.startsWith('/*',i)){
      if(quote)return false
      const end=text.indexOf('*/',i+2)
      if(end<0)return false
      const body=text.slice(i+2,end).replace(/\b[a-f0-9]{40}\b/ig,'')
      if(body.includes('/*')||/[a-z0-9_]{32,}/i.test(body))return false
      i=end+1
      continue
    }
    if(!quote&&/['"]/.test(text[i]))quote=text[i]
    else if(quote===text[i])quote=''
    sheet+=text[i]
  }
  sheet=sheet.trim()
  const functions=sheet.replace(/\benv\(\s*safe-area-inset-(?:top|right|bottom|left)\s*\)/g,'0px')
  if(quote||!sheet.endsWith('}')||sensitive.test(sheet)||!clean(sheet)||
    /@|[a-z0-9_]{32,}|(?:url|image|image-set|src|attr|expression|paint|env)\s*\(/i.test(functions))return false
  let count=0
  for(const block of sheet.slice(0,-1).split('}')){
    const parts=block.split('{')
    if(parts.length!==2||!parts[0].split(',').every(s=>/^(?::root|html|body|page|[.#][a-z][\w-]*)$/i.test(s.trim())))return false
    for(const item of parts[1].split(';')){
      if(!item.trim())continue
      const m=/^--([a-z][\w-]*)\s*:\s*([^:;{}]+)$/i.exec(item.trim())
      if(!m)return false
      const words=m[1].replace(/([A-Z]+)([A-Z][a-z])/g,'$1-$2').replace(/([a-z\d])([A-Z])/g,'$1-$2')
      if(/(?:^|[-_])(?:keys?|auth|tokens?|sessions?|user|login)(?:$|[-_])/i.test(words)||
        !/^[\p{L}\p{N}_.,%#'"\s()+*/-]+$/u.test(m[2])||++count>1024)return false
    }
  }
  return count>0
}
const buildH5=async input=>(await import('./build.mjs')).buildH5(input)
// This owner-only transform receives a tested JSON module from a sealed
// order, not free-form CLI or browser arguments. Never infer a deployment.
async function deploy(files,text){
  const {deploymentPath,applyDeployment}=await import('./deployment.mjs')
  const match=typeof text==='string'&&/^\s*\{\s*"server_deploy_mode"\s*:\s*"(none|vefaas)"\s*\}\s*$/.exec(text)
  if(!match||!files.has(deploymentPath))throw Object.assign(Error('SCOPE'),{code:'SCOPE'})
  const bytes=applyDeployment(files.get(deploymentPath),match[1])
  routing(bytes)
  return {path:deploymentPath,bytes}
}
const h5Profiles=Object.freeze(['taro-canvas-420','taro-canvas-host-420','taro-canvas-probe-420'])
const surfaces=Object.freeze(['face','landing'])
// The owner can approve individual static imports from the shared image
// location. This selector receives verified source bytes, never a filesystem
// handle. No project parser, module resolver or build configuration is run.
const importedImages=Object.freeze({
  source:path=>/^(?:opencard\/)?src\/.*\.[cm]?[jt]sx?$/i.test(path)&&!/\.d\.[cm]?ts$/i.test(path)&&
    !/(?:^|[./_-])(?:tests?|specs?|__tests__)(?:[./_-]|$)/i.test(path),
  target:path=>/^upload-assets\/[\p{L}\p{N}_-]+\.(?:png|jpe?g|webp|gif)$/u.test(path)&&
    path===path.normalize('NFKC'),
  async select(path,bytes){
    if(!bytes.includes('upload-assets/'))return []
    const {default:ts}=await import('../../web/node_modules/typescript/lib/typescript.js')
    const tree=ts.createSourceFile(path,readText(bytes),ts.ScriptTarget.Latest,false)
    if(tree.parseDiagnostics.length)return []
    const results=[]
    for(const node of tree.statements){
      if(!ts.isImportDeclaration(node)||node.importClause?.isTypeOnly||
        !ts.isStringLiteral(node.moduleSpecifier))continue
      const bindings=node.importClause?.namedBindings
      if(!node.importClause?.name&&bindings&&ts.isNamedImports(bindings)&&
        bindings.elements.every(item=>item.isTypeOnly))continue
      const spec=node.moduleSpecifier.text
      if(!/^(?:\.\.\/)+upload-assets\/[^/]+$/.test(spec)||node.moduleSpecifier.getText(tree).slice(1,-1)!==spec)continue
      const target=posix.join(posix.dirname(path),spec)
      if(importedImages.target(target))results.push(target)
    }
    return results
  }
})
export const adapter=Object.freeze({id:'douyin',surfaces,repairTarget,bindingDirectory,cliName,resolveCli,matches,bindFile,protectedPath,inspect,auditAssets,inspectSupplement,deploy,buildFile,validateBuildFile,buildH5,h5Profiles,canObserveLanding,stage,verify,plan,importedImages,
  face,offlineSourcePath,offlineSourceIssue,tableBudget:localImports.tableBudget,
  localImportPath:localImports.localImportPath,validateLocalImport:localImports.validateLocalImport,
  localImportIssue:localImports.localImportIssue,localImportGroup:path=>path.endsWith('.js')?'decoder':null})
