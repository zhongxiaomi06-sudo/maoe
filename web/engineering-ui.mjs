// The runner gets approved static sources over stdin. It never receives a
// project directory, shell arguments from the page, a persistent home or keys.
import childProcess from 'node:child_process'
import {access, constants, mkdtemp, realpath, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {types} from 'node:util'

const runner=fileURLToPath(new URL('../tools/engineering_ui.py',import.meta.url))
const check=ok=>{if(!ok)throw Object.assign(Error('INPUT'),{code:'INPUT'})}
const safePath=p=>typeof p==='string'&&p.length<=240&&p.split('/').length<=12&&
  p.split('/').every(s=>/^[\p{L}\p{N}_][\p{L}\p{N}_.-]*$/u.test(s)&&!s.includes('..'))
const publicAsset=p=>/\.(html|js|mjs|css|json)$/.test(p)&&
  !/(^|[._/-])(tests?|specs?|fixtures?|coverage|node_modules|package|lock|secrets?|private|auth|credentials?|keys?|tokens?|config|settings|env)([._/-]|$)/i.test(p)
// Use CSS only. Do not accept Playwright engines, selector chains, or XPath.
const part=/(?:[#.]?[A-Za-z_][\w-]*|\[(?:data-[\w-]+|name|type|role)(?:=(?:"[\w-]+"|'[\w-]+'|[\w-]+))?\])/y
function selector(s){
  if(typeof s!=='string'||!s||s.length>128||s.trim()!==s)return false
  for(let i=0;i<s.length;){
    part.lastIndex=i
    if(!part.test(s))return false
    i=part.lastIndex
    if(s[i]===' ')i++
  }
  return true
}
function keys(v,array=false){
  check(v!==null&&typeof v==='object'&&!types.isProxy(v))
  const proto=Object.getPrototypeOf(v)
  check(array?Array.isArray(v)&&proto===Array.prototype:proto===Object.prototype||proto===null)
  const all=Reflect.ownKeys(v)
  if(array)check(all.length===v.length+1&&all.pop()==='length')
  for(const [i,k] of all.entries()){
    const d=Object.getOwnPropertyDescriptor(v,k)
    check(typeof k==='string'&&(!array||k===String(i))&&d.enumerable&&Object.hasOwn(d,'value'))
  }
  return all
}
export function validateUI(ui,paths){
  const names=keys(paths,true)
  check(names.length>=1&&names.length<=128&&paths.every(safePath)&&new Set(paths).size===paths.length)
  check(keys(ui).sort().join(',')==='entry,steps'&&paths.includes(ui.entry)&&
    publicAsset(ui.entry)&&ui.entry.endsWith('.html'))
  const n=keys(ui.steps,true).length
  check(n>=1&&n<=24)
  let assertions=0
  for(const step of ui.steps){
    const fields=keys(step).sort()
    const value=step.action==='text'||step.action==='fill'
    check(['text','fill','click','visible'].includes(step.action)&&selector(step.selector))
    check(fields.join(',')===(value?'action,selector,value':'action,selector'))
    if(value)check(typeof step.value==='string'&&step.value.length<=1024&&
      !step.value.includes('\0')&&step.value.isWellFormed())
    if(step.action==='text'||step.action==='visible')assertions++
  }
  check(assertions>0)
  return true
}
function payload(files,ui){
  const names=keys(files)
  validateUI(ui,names)
  const assets=Object.create(null)
  let size=0
  for(const name of names){
    if(!publicAsset(name)||(name.endsWith('.html')&&name!==ui.entry))continue
    const source=files[name]
    check(typeof source==='string'&&source.isWellFormed()&&!source.includes('\0'))
    const bytes=Buffer.byteLength(source)
    size+=bytes
    check(bytes<=256*1024&&size<=1024*1024)
    assets[name]=source
  }
  return JSON.stringify({files:assets,ui})
}

const reasons={
  INPUT:'验收输入无效',DEPENDENCY:'离线浏览器或验收依赖不可用',CANCELLED:'已取消验收',
  TIMEOUT:'验收超时',POLICY:'拦截了未授权的资源或浏览器操作',SCRIPT:'页面脚本异常',
  TARGET:'目标元素不可见或不唯一',ACTION:'无法完成指定操作',TEXT:'可见文本不完全匹配',
  LOAD:'页面未能加载',RUNNER:'离线验收未完成',
}
// A harness/startup failure is not evidence of a product defect. The caller
// must stop instead of using another subscription call to repair the page.
const failure=code=>({ok:false,report:reasons[code],
  ...(['DEPENDENCY','RUNNER','TIMEOUT'].includes(code)?{code:'UI_ENVIRONMENT'}:{})})
export const uiHostStage=stage=>['DRIVER','LAUNCH','CONTEXT','PAGE','CONTEXT_CLOSE','BROWSER_CLOSE','DRIVER_CLOSE'].includes(stage)
function decode(bytes,actions){
  const n=actions.length
  const {code,view,step,png,changes,cleanupFailed,stage}=JSON.parse(bytes)
  check(cleanupFailed===undefined||cleanupFailed===true)
  if(code==='DEPENDENCY'&&uiHostStage(stage)){
    const result=failure(code)
    return {...result,stage,report:result.report+'（'+stage+'）'}
  }
  if(code==='DEPENDENCY'||code==='RUNNER')return failure(code)
  check(['desktop','mobile'].includes(view)&&Number.isInteger(step)&&step>=0&&step<=n)
  const ok=code==='OK'
  check(ok?view==='mobile'&&step===n:Object.hasOwn(reasons,code))
  const position=(view==='desktop'?'桌面':'窄屏')+' · '+(step?'第 '+step+' 步':'页面加载')
  const result={ok,report:position+' · '+reasons[code]}
  if(cleanupFailed){
    if(ok)return failure('RUNNER')
    return {...result,code:'UI_ENVIRONMENT',report:result.report+'。关闭验收环境时中断，未授权返工。'}
  }
  if(ok){
    // Correlate host-observed assertion numbers, never a page's own success flag.
    const desktop=changes?.desktop,mobile=changes?.mobile
    result.interactive=Array.isArray(desktop)&&Array.isArray(mobile)&&
      actions.some((action,i)=>['text','visible'].includes(action)&&
        desktop.includes(i+1)&&mobile.includes(i+1)&&
        actions.slice(0,i).some(a=>a==='click'||a==='fill'))
    result.report='桌面和窄屏各通过 '+n+' 步'+(result.interactive?'，已观察到交互结果。':'，仅完成显示检查。')
  }
  if(typeof png==='string'&&png){
    const image=Buffer.from(png,'base64')
    check(image.length<=2*1024*1024&&image.subarray(0,8).toString('hex')==='89504e470d0a1a0a')
    result.screenshot=image
  }
  return result
}

async function executable(){
  // The native Harness limits PATH in offline mode. Never execute a project
  // interpreter, virtualenv, shell startup file or a path supplied by the page.
  for(const path of ['/opt/homebrew/bin/python3','/usr/local/bin/python3','/usr/bin/python3']){
    try{await access(path,constants.X_OK);return path}catch{}
  }
}
function run(python,home,input,actions,signal){
  return new Promise(resolve=>{
    if(signal?.aborted)return resolve(failure('CANCELLED'))
    const child=childProcess.spawn(python,['-IB',runner],{cwd:home,shell:false,detached:true,
      env:{HOME:home,TMPDIR:home,XDG_CONFIG_HOME:home,XDG_CACHE_HOME:home,PATH:'/usr/bin:/bin'},
      stdio:['pipe','pipe','ignore']})
    let reason,kill,bytes=0
    const output=[]
    const stop=code=>{
      if(reason)return
      reason=code
      child.kill('SIGTERM')
      // Allow Playwright to shut down Chrome, even after a stalled renderer.
      kill=setTimeout(()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL')}catch{}},2000)
    }
    const abort=()=>stop('CANCELLED')
    // Keep both existing interaction deadlines. Reserve separate teardown time
    // for the host. Cancellation and the enclosing order's deadline still win.
    const timeout=setTimeout(()=>stop('TIMEOUT'),78000)
    signal?.addEventListener('abort',abort,{once:true})
    child.stdout.on('data',chunk=>{
      bytes+=chunk.length
      if(bytes>3*1024*1024)stop('RUNNER')
      else output.push(chunk)
    })
    child.on('error',()=>{reason??='DEPENDENCY'})
    child.stdin.on('error',()=>{})
    child.once('close',code=>{
      clearTimeout(timeout)
      clearTimeout(kill)
      signal?.removeEventListener('abort',abort)
      if(reason||code!==0)return resolve(failure(reason||'RUNNER'))
      try{resolve(decode(Buffer.concat(output).toString('utf8'),actions))}
      catch{resolve(failure('RUNNER'))}
    })
    child.stdin.end(input)
  })
}

export async function checkUI(files,ui,signal){
  let home
  try{
    check(signal==null||signal instanceof AbortSignal)
    if(signal?.aborted)return failure('CANCELLED')
    const input=payload(files,ui)
    const actions=ui.steps.map(step=>step.action)
    const python=await executable()
    if(!python)return failure('DEPENDENCY')
    home=await mkdtemp(join(await realpath(tmpdir()),'maoe-offline-ui-'))
    return await run(python,home,input,actions,signal)
  }catch(e){
    return failure(e?.code==='INPUT'?'INPUT':'RUNNER')
  }finally{
    if(home)await rm(home,{recursive:true,force:true,maxRetries:2}).catch(()=>{})
  }
}
