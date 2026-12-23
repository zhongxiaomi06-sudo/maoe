// All project, account, Git and model inputs are disposable test doubles. The
// sandbox, Chromium, local Git, ZIP, patch and integrity checks are real.
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdir,mkdtemp,readFile,readdir,realpath,rm,stat,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test,{after,before} from 'node:test'

const sandbox=process.platform==='darwin'&&process.arch==='arm64'&&
  existsSync('/usr/bin/sandbox-exec')&&existsSync('/usr/bin/git')&&
  existsSync(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node',import.meta.url))
const python=['/opt/homebrew/bin/python3','/usr/local/bin/python3','/usr/bin/python3'].find(existsSync)
const chrome=sandbox&&python&&existsSync('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')&&
  spawnSync(python,['-IB','-c','from playwright.async_api import BrowserContext; BrowserContext.route_web_socket'],
    {env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'},timeout:5000}).status===0
const requiresSandbox={skip:!sandbox&&'requires the locked macOS Node sandbox and Git'}
const requiresBrowser={skip:!chrome&&'requires the macOS sandbox, Chrome and Playwright',timeout:120000}
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const originalHome=process.env.HOME
let scratch,engineer
before(async()=>{
  if(!sandbox)return
  // Import only after switching HOME: the privacy filter reads its list at load time.
  scratch=await realpath(await mkdtemp(join(tmpdir(),'maoe-loop-')))
  process.env.HOME=scratch
  ;({engineer}=await import('./engineering-loop.mjs'))
})
after(async()=>{
  if(!scratch)return
  if(originalHome===undefined)delete process.env.HOME
  else process.env.HOME=originalHome
  await rm(scratch,{recursive:true,force:true})
})

const app='src/app.mjs',entry='src/index.html',spec='src/maoe.test.mjs'
const source='export const increment = n => n + 1\n'
const wrong='export const increment = n => n - 1\n'
const checks="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
  "import {increment} from './app.mjs'\n"+
  "test('increments',()=>{assert.equal(increment(0),1);assert.equal(increment(-1),0)})\n"
const reviewIssue='为加号按钮补上明确的无障碍名称'
function page(round){
  const label=round>=3?' aria-label="加一"':''
  const next=round===1?'"DOM_ONLY_"+"MARKER"':'increment(Number(counter.innerText))'
  return '<!doctype html><meta charset="utf-8"><button id="inc"'+label+'>+</button>'+
    '<span id="counter">0</span><script type="module">\n'+
    'import {increment} from "./app.mjs"\nconst counter=document.getElementById("counter")\n'+
    'document.getElementById("inc").addEventListener("click",()=>{counter.innerText='+next+'})\n</script>\n'
}
const contract={
  project:'demo',goal:'为计数页面提供 increment 函数，按钮每次点击将显示值加一。',
  files:[app,entry],context:[],sourceMode:'contract',
  ui:{entry,steps:[{action:'click',selector:'#inc'},{action:'text',selector:'#counter',value:'1'}]},
  subscriptions:{kimi:4,codex:4},maxRepairs:3,timeoutMs:180000,
}
function response({phase,attempt}){
  if(phase==='TEST')return {content:checks}
  if(phase==='IMPLEMENT')return {files:attempt===1?{[app]:source,[entry]:page(1)}:{[entry]:page(attempt)}}
  if(phase==='REVIEW')return {approved:attempt>1,reason:attempt>1?'按钮名称和加一行为均符合要求':reviewIssue}
  assert.fail('Unexpected model action')
}

async function setup(respond=response,{existing=false}={}){
  const base=await mkdtemp(join(scratch,'fixture-')),home=join(base,'home'),root=join(base,'project')
  const record=join(home,'.maoe-independent','intake','projects','demo')
  for(const p of [record,join(root,'src')])await mkdir(p,{mode:0o700,recursive:true})
  const git=(...args)=>execFileSync('/usr/bin/git',['--no-optional-locks','-c','core.hooksPath=/dev/null',...args],{
    cwd:root,env:{HOME:home,PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:'',GIT_CONFIG_NOSYSTEM:'1',
      GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0'},encoding:'utf8',stdio:['ignore','pipe','pipe'],
  })
  git('init','--quiet','--initial-branch=main','--template=')
  const initial=existing?app:'src/unrelated.mjs'
  await writeFile(join(root,initial),'export const increment=n=>n\n')
  git('add','--',initial)
  // Deliberately different staged and working versions in an unborn repository.
  await writeFile(join(root,initial),'export const increment=n=>n+0\n')
  await writeFile(join(root,'unrelated.md'),'UNRELATED_SOURCE_MARKER\n')
  const s=await stat(root)
  const p={id:'demo',root,include:['src'],parked:false,identity:s.dev+'-'+s.ino,version:'a'.repeat(64)}
  await writeFile(join(record,'project.json'),JSON.stringify(p),{mode:0o600})
  const snapshot=async()=>({
    status:git('status','--porcelain','--untracked-files=all'),files:await readdir(join(root,'src')),
    bytes:await Promise.all([initial,'.git/HEAD','.git/index','.git/config','unrelated.md']
      .map(async f=>sha(await readFile(join(root,f))))),
  })
  const beforeRun=await snapshot(),calls=[]
  const binding={id:p.id,home,owner:home,linked:true}
  const fixture={
    context:async()=>binding,
    remote:async()=>({full:'example/demo',repository:42,private:true,verified:true}),
    driver:async({prompt,model,signal})=>{
      const phase=/^(TEST|IMPLEMENT|REVIEW)\b/.exec(prompt)?.[1]
      const attempt=1+calls.filter(c=>c.phase===phase).length
      const call={phase,attempt,prompt,model,signal}
      calls.push(call)
      const text=JSON.stringify(await respond(call))
      return {text,model,threadModel:model,harness:'native-v1',rerouted:false,input:57,output:13}
    }
  }
  const preview=(patch={})=>engineer({action:'preview',input:structuredClone({...contract,...patch})},fixture)
  const send=(action,approval)=>engineer({action,approval},fixture)
  return {preview,send,calls,binding,root,home,fixture,record,unchanged:async()=>assert.deepEqual(await snapshot(),beforeRun)}
}

function stalledValidation({phase}){
  if(phase==='TEST')return {content:checks+"\nawait new Promise(r=>setTimeout(r,7000))\n"}
  if(phase==='IMPLEMENT')return {files:{[app]:source}}
  assert.fail('Validation has not completed')
}

test('sandbox timeout preserves the candidate without sending a repair or blaming the author',requiresSandbox,async()=>{
  const a=await setup(stalledValidation)
  const {approval}=await a.preview({files:[app],ui:undefined})
  for(const action of ['run','resume']){
    const result=await a.send(action,approval)
    assert.equal(result.status,'interrupted')
    assert.equal(result.code,'TEST_ENVIRONMENT')
    assert.equal(result.repairs,0)
    assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT'])
    assert.equal(result.steps.find(s=>s.phase==='implement').ok,true)
  }
  await a.unchanged()
})

test('stop before the next poll wins over a sandbox timeout on disk and in feedback',requiresSandbox,async t=>{
  const a=await setup(stalledValidation)
  const {randomUUID}=await import('node:crypto')
  const feedbackId=randomUUID()
  await mkdir(join(a.record,'issues'),{mode:0o700})
  await writeFile(join(a.record,'issues',feedbackId+'.json'),JSON.stringify({key:feedbackId,id:'demo',
    version:'a'.repeat(64),topic:'quality',to:'project',note:'Synthetic feedback'}),{mode:0o600})
  const {approval}=await a.preview({files:[app],ui:undefined,feedbackId})
  const base=join(a.home,'.maoe-independent'),dir=join(base,'engineering',approval)
  // Let the real sandbox timer expire. Stop as validation unwinds, keeping
  // only the worker's polling timer from noticing the marker first.
  const {default:fs}=await import('node:fs/promises')
  const {syncBuiltinESMExports}=await import('node:module')
  const remove=fs.rm,interval=globalThis.setInterval
  const poll=t.mock.method(globalThis,'setInterval',(fn,ms,...args)=>interval(fn,ms===160?60000:ms,...args))
  const cleanup=t.mock.method(fs,'rm',async(path,...args)=>{
    await remove(path,...args)
    if(path.startsWith(join(dir,'check-')))await a.send('stop',approval)
  })
  syncBuiltinESMExports()
  let result
  try{result=await a.send('run',approval)}
  finally{cleanup.mock.restore();poll.mock.restore();syncBuiltinESMExports()}
  assert.equal(existsSync(join(dir,'stop.json')),true)
  const saved=JSON.parse(await readFile(join(dir,'state.json'),'utf8'))
  const receipt=JSON.parse(await readFile(join(base,'feedback-receipts',feedbackId+'.json'),'utf8'))
  for(const row of [result,saved,await a.send('status',approval)]){
    assert.equal(row.status,'stopped')
    assert.equal(row.code,'CANCELLED')
    assert.equal(row.repairs,0)
  }
  assert.equal(receipt.status,'stopped')
  assert.equal(receipt.phase,'validate')
  await assert.rejects(a.send('resume',approval),{code:'STALE'})
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT'])
  await a.unchanged()
})

test('a change to the bound cloud repository invalidates authorization before any model call',requiresSandbox,async()=>{
  const a=await setup()
  const {approval}=await a.preview()
  a.fixture.remote=async()=>({full:'example/demo',repository:43,verified:true})
  await assert.rejects(a.send('run',approval),{code:'CHANGED'})
  assert.equal(a.calls.length,0)
  await a.unchanged()
})

test('a staged or tracking-only change invalidates the preview, with HEAD unchanged',requiresSandbox,async()=>{
  for(const kind of ['index','tracking','head-pointer']){
    const a=await setup()
    const {approval}=await a.preview()
    if(kind==='index'){
      execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null','add','--','src/unrelated.mjs'],
        {cwd:a.root,env:{HOME:a.home,PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1'}})
    }else if(kind==='tracking'){
      await mkdir(join(a.root,'.git/refs/remotes/origin'),{recursive:true})
      await writeFile(join(a.root,'.git/refs/remotes/origin/main'),'1'.repeat(40)+'\n')
    }else await writeFile(join(a.root,'.git/HEAD'),'ref: refs/heads/next\n')
    await assert.rejects(a.send('run',approval),{code:'CHANGED'})
    assert.equal(a.calls.length,0)
    assert.notEqual((await a.preview()).approval,approval)
  }
})

test('cross-window lock covers work and an external index change halts the next dispatch without rollback',requiresSandbox,async()=>{
  const {projectLock}=await import('./project-lock.mjs')
  const a=await setup(async()=>{
    const st=await stat(a.root)
    await assert.rejects(projectLock(join(a.home,'.maoe-independent'),st.dev+'-'+st.ino),{code:'BUSY'})
    await writeFile(join(a.root,'.git/index'),'EXTERNAL_INDEX')
    return {content:checks}
  })
  const {approval}=await a.preview()
  const outcome=await a.send('run',approval)
  assert.equal(outcome.code,'CHANGED')
  assert.equal(outcome.status,'failed')
  assert.equal(a.calls.length,1)
  assert.equal(outcome.steps[0].input,57)
  assert.equal(await readFile(join(a.root,'.git/index'),'utf8'),'EXTERNAL_INDEX')
})

test('root-level module gets its own staged test without reading or overwriting a local test',requiresSandbox,async()=>{
  const a=await setup()
  const path=join(a.record,'project.json')
  const p=JSON.parse(await readFile(path,'utf8'))
  await writeFile(path,JSON.stringify({...p,include:['counter.mjs']}))
  const patch={files:['counter.mjs'],ui:undefined}
  const preview=await a.preview(patch)
  assert.deepEqual(preview.tests,['maoe.test.mjs'])
  await writeFile(join(a.root,'maoe.test.mjs'),'unapproved local text')
  await assert.rejects(a.send('run',preview.approval),{code:'SCOPE'})
  assert.equal(a.calls.length,0)
})

test('a transient remote failure before packaging resumes at the verified checkpoint with zero new calls',requiresSandbox,async()=>{
  const a=await setup(call=>call.phase==='TEST'?{content:checks}:call.phase==='IMPLEMENT'?
    {files:{[app]:source}}:{approved:true,reason:'已验证加一行为'})
  let count=0
  const good=a.fixture.remote
  a.fixture.remote=async()=>{
    if(++count===3)throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})
    return good()
  }
  const {approval}=await a.preview({files:[app],ui:undefined})
  const interrupted=await a.send('run',approval)
  assert.equal(interrupted.status,'interrupted',JSON.stringify(interrupted))
  assert.equal(interrupted.code,'CLOUD_UNREACHABLE')
  assert.equal(a.calls.length,3)
  const result=await a.send('resume',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.equal(result.code,undefined)
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('离线交互失败与异模型否决分别返工，验收核对交付仓和补丁且不写原仓',requiresBrowser,async()=>{
  const a=await setup()
  const {approval}=await a.preview()
  assert.match(approval,/^[a-f0-9]{64}$/)
  assert.equal(a.calls.length,0)
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW','IMPLEMENT','REVIEW'])
  const checksFor=phase=>result.steps.filter(s=>s.phase===phase).map(s=>s.ok)
  assert.deepEqual(checksFor('tests'),[true,true,true])
  assert.deepEqual(checksFor('ui'),[false,true,true])
  assert.deepEqual(checksFor('review'),[false,true])
  assert.deepEqual(checksFor('package'),[true])
  assert.notEqual(a.calls[0].model,a.calls[1].model)
  const feedback=call=>JSON.parse(call.prompt.split('\n').at(-1)).feedback
  assert.match(feedback(a.calls[2])[0],/第 2 步.*文本/)
  assert.deepEqual(feedback(a.calls[4]),[reviewIssue])
  for(const i of [3,5])assert.notEqual(a.calls[i-1].model,a.calls[i].model)
  for(const c of a.calls){
    assert.ok(!c.prompt.includes(a.home)&&!c.prompt.includes(a.root))
    assert.doesNotMatch(c.prompt,/UNRELATED_SOURCE_MARKER|DOM_ONLY_MARKER|iVBORw0KGgo/)
  }
  const {bundle,folder}=result
  assert.equal(bundle.approval,approval)
  assert.equal(bundle.head,null)
  const png=await readFile(join(folder,'..',result.screenshot))
  assert.equal(png.subarray(0,8).toString('hex'),'89504e470d0a1a0a')
  assert.equal(result.screenshot,'viewport-'+sha(png)+'.png')
  for(const r of [bundle.zip,bundle.patch,bundle.manifest]){
    const bytes=await readFile(join(folder,r.path))
    assert.equal(sha(bytes),r.sha256)
    assert.equal(bytes.length,r.bytes)
  }
  const repo=join(folder,bundle.repository)
  assert.equal(await readFile(join(repo,app),'utf8'),source)
  assert.equal(await readFile(join(repo,entry),'utf8'),page(3))
  assert.equal(await readFile(join(repo,spec),'utf8'),checks)
  assert.equal((await a.send('status',approval)).status,'needs_review')
  assert.equal((await a.send('run',approval)).status,'needs_review')
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.equal((await a.send('status',approval)).status,'accepted')
  assert.equal(a.calls.length,6)
  await a.unchanged()
})

test('断言失败后仅在订阅额度内返工，没有合格产物不得进入验收',requiresSandbox,async()=>{
  const a=await setup(call=>call.phase==='IMPLEMENT'?
    {files:{[app]:wrong+'// attempt '+call.attempt+'\n',[entry]:page(2)}}:response(call))
  const {approval}=await a.preview({subscriptions:{kimi:2,codex:1}})
  const result=await a.send('run',approval)
  assert.equal(a.calls[0].phase,'TEST')
  assert.equal(a.calls[1].phase,'IMPLEMENT')
  assert.ok(!a.calls.some(c=>c.phase==='REVIEW'))
  assert.ok(a.calls.filter(c=>c.model.startsWith('kimi')).length<=2)
  assert.ok(a.calls.filter(c=>c.model.startsWith('gpt')).length<=1)
  assert.equal(result.status,'failed')
  assert.equal(result.code,'NO_ROUTE')
  assert.equal(result.bundle,undefined)
  assert.ok(result.steps.some(s=>s.phase==='tests'&&!s.ok&&s.report==='断言未通过'))
  await a.unchanged()
})

for(const scoped of [false,true])test('冻结测试为空时不复核、返工或交付 '+(scoped?'已有测试':'模型出题'),requiresSandbox,async()=>{
  const content="import test from 'node:test';import assert from 'node:assert/strict';test('increments',()=>{})"
  const a=await setup(call=>call.phase==='TEST'?{content}:call.phase==='IMPLEMENT'?
    {files:{[app]:wrong}}:{approved:true,reason:'不应进入此步'},{existing:scoped})
  if(scoped)await writeFile(join(a.root,spec),content)
  const patch=scoped?{context:[spec],sourceMode:'scoped'}:{}
  const {approval}=await a.preview({files:[app],ui:undefined,...patch})
  const result=await a.send('run',approval)
  assert.equal(result.status,'failed')
  assert.equal(result.code,'TEST_EVIDENCE')
  assert.equal(result.bundle,undefined)
  assert.equal(result.steps.at(-1).phase,'tests')
  assert.equal(result.steps.at(-1).ok,false)
  assert.deepEqual(a.calls.map(x=>x.phase),scoped?['IMPLEMENT']:['TEST','IMPLEMENT'])
  await assert.rejects(a.send('accept',approval),{code:'STALE'})
  if(scoped)assert.equal(await readFile(join(a.root,spec),'utf8'),content)
  else await a.unchanged()
})

test('终验会独立拒绝旧检查点中的具名空测试，不能沿用旧版通过标记',requiresSandbox,async()=>{
  const a=await setup()
  const {approval}=await a.preview({files:[app],ui:undefined})
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  // Simulate a pre-fix review checkpoint. No release is needed: evidence
  // must be rechecked before even attempting to verify a candidate bundle.
  const files=JSON.stringify({[app]:wrong,[spec]:"import './app.mjs';import test from 'node:test';"+
    "import assert from 'node:assert/strict';test('increments',()=>{})"})
  const frame=sha(files)
  const state={status:'needs_review',frame,steps:[{phase:'tests',ok:true}]}
  await writeFile(join(dir,frame+'.files.json'),files,{mode:0o600})
  await writeFile(join(dir,'state.json'),JSON.stringify(state),{mode:0o600})
  await assert.rejects(a.send('accept',approval),{code:'TEST_EVIDENCE'})
  assert.equal((await a.send('status',approval)).status,'needs_review')
  assert.equal(a.calls.length,0)
  await a.unchanged()
})

test('只有材料或只支持语法检查的目标在派单前阻断，页面仍可使用独立交互判据',requiresSandbox,async()=>{
  const a=await setup()
  for(const path of ['src/notes.md','src/main.py','src/style.css'])
    await assert.rejects(a.preview({files:[path],ui:undefined}),{code:'TEST_TARGET'})
  assert.equal((await a.preview({files:[entry]})).status,'preview')
  assert.equal(a.calls.length,0)
  await a.unchanged()
})

test('越界路径、无界面断言、伪造审批和预览后源码漂移均在派单前拒绝',requiresSandbox,async()=>{
  const a=await setup(response,{existing:true})
  for(const patch of [
    {project:'other'},{files:['../outside.mjs',entry]},{files:['other/main.mjs',entry]},
    {ui:{entry,steps:[{action:'click',selector:'#inc'}]}},{subscriptions:{kimi:999,codex:1}},
  ])await assert.rejects(a.preview(patch))
  await assert.rejects(a.preview(),{code:'SCOPE'})
  const {approval}=await a.preview({sourceMode:'scoped'})
  await assert.rejects(a.send('run','../'))
  await writeFile(join(a.root,app),'export const increment=n=>n+9\n')
  await assert.rejects(a.send('run',approval))
  assert.equal(a.calls.length,0)
})

test('替换 ZIP 后不能凭旧回执通过终审，核验不发起新调用',requiresBrowser,async()=>{
  const a=await setup(call=>call.phase==='TEST'?response(call):
    call.phase==='IMPLEMENT'?{files:{[app]:source,[entry]:page(3)}}:{approved:true,reason:'行为正常'})
  const {approval}=await a.preview()
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  await writeFile(join(result.folder,result.bundle.zip.path),'tampered')
  await assert.rejects(a.send('accept',approval))
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('模型不得修改锁定的只读测试或把越界文件塞进实现结果',requiresSandbox,async()=>{
  const a=await setup(()=>({files:{[app]:source,[entry]:page(3),[spec]:'// skip','../other':'x'}}))
  await writeFile(join(a.root,spec),checks)
  const {approval}=await a.preview({sourceMode:'scoped',context:[spec],maxRepairs:0})
  const result=await a.send('run',approval)
  assert.deepEqual(a.calls.map(c=>c.phase),['IMPLEMENT'])
  assert.equal(result.status,'failed')
  assert.equal(result.bundle,undefined)
  assert.equal(await readFile(join(a.root,spec),'utf8'),checks)
  assert.equal(existsSync(join(a.root,app)),false)
  assert.equal(existsSync(join(a.root,'../other')),false)
})

test('scoped changes use the working version, a frozen host test and a real Git patch without changing the index',requiresSandbox,async()=>{
  const a=await setup(call=>call.phase==='IMPLEMENT'?{files:{[app]:source}}:
    {approved:true,reason:'负数和零已通过'},{existing:true})
  const {randomUUID}=await import('node:crypto')
  const feedbackId=randomUUID()
  await mkdir(join(a.record,'issues'),{mode:0o700})
  await writeFile(join(a.record,'issues',feedbackId+'.json'),JSON.stringify({key:feedbackId,id:'demo',
    version:'a'.repeat(64),topic:'quality',to:'project',note:'UNRELATED_SOURCE_MARKER'}),{mode:0o600})
  await writeFile(join(a.root,spec),checks)
  const index=await readFile(join(a.root,'.git/index'))
  const {approval}=await a.preview({sourceMode:'scoped',files:[app],context:[spec],ui:undefined,feedbackId})
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.equal(result.feedbackId,feedbackId)
  assert.deepEqual(a.calls.map(c=>c.phase),['IMPLEMENT','REVIEW'])
  assert.notEqual(a.calls[0].model,a.calls[1].model)
  const input=JSON.parse(a.calls[0].prompt.split('\n').at(-1))
  assert.deepEqual(input.files,{[app]:'export const increment=n=>n+0\n',[spec]:checks})
  assert.ok(a.calls.every(c=>!c.prompt.includes(feedbackId)&&!c.prompt.includes('UNRELATED_SOURCE_MARKER')))
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.deepEqual(await readFile(join(a.root,'.git/index')),index)
  assert.equal(await readFile(join(a.root,app),'utf8'),input.files[app])
  assert.equal(await readFile(join(a.root,spec),'utf8'),checks)
})

test('unknown billing keeps partial observations and prevents duplicate dispatch',requiresSandbox,async()=>{
  const a=await setup(()=>{
    throw Object.assign(Error(),{code:'UNAVAILABLE',observed:{partialInput:215,partialOutput:7}})
  })
  const {approval}=await a.preview()
  const result=await a.send('run',approval)
  assert.equal(result.status,'check_usage')
  assert.equal(result.steps[0].input,215)
  assert.equal(result.steps[0].output,7)
  assert.equal((await a.send('run',approval)).status,'check_usage')
  await assert.rejects(a.send('resume',approval),{code:'STALE'})
  assert.equal(a.calls.length,1)
})

test('同一授权不可重复派单，停止在途请求后不自动重发',requiresSandbox,async()=>{
  const {promise:entered,resolve:begin}=Promise.withResolvers()
  const a=await setup(call=>new Promise(resolve=>{
    begin()
    const fallback=setTimeout(()=>resolve(response(call)),8000)
    call.signal.addEventListener('abort',()=>{clearTimeout(fallback);resolve(response(call))},{once:true})
  }))
  const {approval}=await a.preview()
  const running=a.send('run',approval)
  await Promise.race([entered,running])
  assert.equal(a.calls.length,1)
  try{
    assert.equal((await a.send('status',approval)).status,'running')
    assert.equal((await a.send('run',approval)).status,'running')
  }finally{
    await a.send('stop',approval)
  }
  const final=await running
  // An already dispatched call without a receipt has unknown usage. Stop must
  // leave the order frozen, including across another run/resume attempt.
  assert.equal(final.status,'check_usage')
  assert.equal(a.calls[0].signal.aborted,true)
  assert.equal((await a.send('status',approval)).status,'check_usage')
  assert.equal((await a.send('run',approval)).status,'check_usage')
  await assert.rejects(a.send('resume',approval),{code:'STALE'})
  assert.equal(a.calls.length,1)
  await a.unchanged()
})

test('已落盘回执后进程退出，只恢复未完成步骤，不重复出题',requiresSandbox,async()=>{
  const a=await setup(call=>call.phase==='IMPLEMENT'?{files:{[app]:source}}:
    {approved:true,reason:'增量和负数边界均正确'})
  const {approval}=await a.preview({files:[app],ui:undefined})
  // Interrupt the actual worker at its first persisted receipt, before the
  // next state checkpoint. No journal files are manufactured or rewritten.
  const script=[
    'import {engineer} from '+JSON.stringify(new URL('./engineering-loop.mjs',import.meta.url).href),
    'import {existsSync} from "node:fs"',
    'const {HOME:home}=process.env, approval=process.argv[1]',
    'const receipt=home+"/.maoe-independent/engineering/"+approval+"/test-1.receipt.json"',
    'console.log=()=>{if(existsSync(receipt))process.exit(86)}',
    'await engineer({action:"run",approval},{',
    '  context:async()=>({id:"demo",home,owner:home,linked:true}),',
    '  remote:async()=>({full:"example/demo",repository:42,private:true,verified:true}),',
    '  driver:async({model})=>({model,threadModel:model,harness:"native-v1",rerouted:false,',
    '    input:51,output:14,text:'+JSON.stringify(JSON.stringify({content:checks}))+'})',
    '})',
  ].join('\n')
  const child=spawnSync(process.execPath,['--input-type=module','-e',script,approval],{
    cwd:a.home,env:{HOME:a.home,PATH:'/usr/bin:/bin'},timeout:15000,
  })
  assert.equal(child.status,86)
  assert.equal((await a.send('status',approval)).status,'interrupted')
  const result=await a.send('resume',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.deepEqual(a.calls.map(c=>c.phase),['IMPLEMENT','REVIEW'])
  assert.equal(result.steps[0].input,51)
  await a.unchanged()
})

for(const action of ['run','resume'])test(action+' 预检停单仅取消本单，未发起的请求不占用额度',requiresSandbox,async()=>{
  const a=await setup(()=>assert.fail('停单后不应派单'))
  const {approval}=await a.preview()
  const other=await a.preview({goal:'另一份独立的计数器验收需求'})
  if(action==='resume'){
    // Interrupt the first scope recheck after the running checkpoint, before
    // the initial assignment. No forged state files or provider calls.
    const context=a.fixture.context
    let calls=0
    a.fixture.context=async()=>{
      if(++calls===2)throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})
      return context()
    }
    assert.equal((await a.send('run',approval)).status,'interrupted')
    a.fixture.context=context
  }
  const entered=Promise.withResolvers(),release=Promise.withResolvers()
  const remote=a.fixture.remote
  a.fixture.remote=async()=>{entered.resolve();await release.promise;return remote()}
  const work=a.send(action,approval)
  await Promise.race([entered.promise,work])
  let inactive,cancelled
  try{
    inactive=await a.send('stop',other.approval)
    cancelled=await a.send('stop',approval)
  }finally{release.resolve()}
  const result=await work
  assert.equal(inactive.status,'preview')
  assert.equal(existsSync(join(a.home,'.maoe-independent','engineering',other.approval,'stop.json')),false)
  assert.equal(cancelled.status,'stopped')
  assert.equal(result.status,'stopped')
  assert.equal(result.code,'CANCELLED')
  assert.deepEqual(result.steps,[])
  assert.equal((await a.send('status',approval)).status,'stopped')
  assert.equal((await a.send('run',approval)).status,'stopped')
  assert.equal(a.calls.length,0)
  await a.unchanged()
})

test('派单准备落盘后停单，撤销未发请求且不标记未知用量',requiresSandbox,async t=>{
  const a=await setup(()=>assert.fail('派发前必须检查停止标记'))
  const {approval}=await a.preview()
  const task=join(a.home,'.maoe-independent','engineering',approval,'test-1.task.md')
  // Pause precisely after the delegate's final preparatory write. Waiting for
  // the periodic cancellation poll instead would mask the dispatch race.
  const {default:fs}=await import('node:fs/promises')
  const {syncBuiltinESMExports}=await import('node:module')
  const original=fs.writeFile
  let stops=0
  const hook=t.mock.method(fs,'writeFile',async(path,...args)=>{
    await original(path,...args)
    if(path===task){
      stops++
      await a.send('stop',approval)
    }
  })
  syncBuiltinESMExports()
  let result
  try{result=await a.send('run',approval)}
  finally{hook.mock.restore();syncBuiltinESMExports()}
  assert.equal(stops,1)
  assert.equal(result.status,'stopped')
  assert.equal(result.code,'CANCELLED')
  assert.deepEqual(result.steps,[])
  assert.equal(a.calls.length,0)
  assert.equal((await a.send('status',approval)).status,'stopped')
  await a.unchanged()
})

test('有历史回执的恢复在重新核验时停单，保留原调用而不新增未知用量',requiresSandbox,async()=>{
  const a=await setup(()=>assert.fail('恢复中止后不得发起新请求'))
  const {approval}=await a.preview({files:[app],ui:undefined})
  const child=spawnSync(process.execPath,['--input-type=module','-e',[
    'import {engineer} from '+JSON.stringify(new URL('./engineering-loop.mjs',import.meta.url).href),
    'const home=process.env.HOME',
    'console.log=()=>process.exit(86)', // delegate emits its first durable receipt
    'await engineer({action:"run",approval:process.argv[1]},{',
    '  context:async()=>({id:"demo",home,owner:home,linked:true}),',
    '  remote:async()=>({full:"example/demo",repository:42,private:true,verified:true}),',
    '  driver:async({model})=>({model,threadModel:model,harness:"native-v1",rerouted:false,',
    '    input:51,output:14,text:'+JSON.stringify(JSON.stringify({content:checks}))+'})',
    '})',
  ].join('\n'),approval],{cwd:a.home,env:{HOME:a.home,PATH:'/usr/bin:/bin'},timeout:15000})
  assert.equal(child.status,86)
  const prior=await a.send('status',approval)
  assert.equal(prior.status,'interrupted')
  assert.equal(prior.steps.length,1)
  const context=a.fixture.context
  let contexts=0
  a.fixture.context=async()=>{
    if(++contexts===2)await a.send('stop',approval)
    return context()
  }
  const result=await a.send('resume',approval)
  assert.equal(result.status,'stopped')
  assert.deepEqual(result.steps,prior.steps)
  assert.equal(a.calls.length,0)
  await a.unchanged()
})

test('023 项目复检重建同一份独立候选，目标文件被替换时拦下',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'符合合成判据'},{existing:true})
  const {approval}=await a.preview({acceptance:'project',sourceMode:'scoped',files:[app],ui:undefined})
  const done=await a.send('run',approval)
  assert.equal(done.status,'needs_review',JSON.stringify(done))
  assert.equal(done.evidence.canAccept,true)
  assert.equal(done.evidence.levels[2].status,'passed')
  assert.equal(await readFile(join(done.assembled,app),'utf8'),source)
  assert.deepEqual(await readdir(join(done.assembled,'src')),['app.mjs'])
  await writeFile(join(done.assembled,app),wrong)
  await assert.rejects(a.send('accept',approval),{code:'CHANGED'})
  await writeFile(join(done.assembled,app),source)
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('023 部分功能测试与模型放行均不可替代项目验收，本机证据不送模',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'行为正确'})
  const metadata='src/package.json'
  await writeFile(join(a.root,metadata),JSON.stringify({name:'KEEP_THIS_LOCAL'}))
  const patch={files:[app],acceptance:'project',ui:undefined,local:[metadata]}
  await assert.rejects(a.preview({...patch,files:[app,metadata],local:[]}),{code:'INPUT'})
  await assert.rejects(a.preview({...patch,local:['src/unknown.json']}),{code:'MISSING'})
  const {approval}=await a.preview(patch)
  const done=await a.send('run',approval)
  assert.equal(done.evidence.canAccept,false)
  assert.equal(done.evidence.levels[1].status,'passed')
  assert.equal(done.evidence.levels[2].status,'unverified')
  assert.ok(a.calls.every(call=>!call.prompt.includes('KEEP_THIS_LOCAL')&&!call.prompt.includes(metadata)))
  await assert.rejects(a.send('accept',approval),{code:'PROJECT_INCOMPLETE'})
  assert.equal((await a.send('status',approval)).status,'needs_review')
})

test('023 路由、交接和二进制未暂存变化均使同一工单失效',requiresSandbox,async()=>{
  const a=await setup()
  for(const path of ['src/routes.json','src/app.config.ts','src/cover.png','src/pnpm-lock.yaml','src/HANDOFF.md']){
    await writeFile(join(a.root,path),'v1')
    const {approval}=await a.preview({local:[path]})
    await writeFile(join(a.root,path),'v2')
    await assert.rejects(a.send('run',approval),{code:'CHANGED'})
  }
  assert.equal(a.calls.length,0)
})

test('023 超过16个路径与36KB的受限上下文可恢复，仍有上限',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'验证完成'})
  const context=Array.from({length:20},(_,i)=>'src/note-'+i+'.md')
  for(const path of context)await writeFile(join(a.root,path),'a'.repeat(2000))
  const patch={sourceMode:'scoped',files:[app],context,ui:undefined}
  const {approval}=await a.preview(patch)
  const done=await a.send('run',approval)
  assert.equal(done.status,'needs_review',JSON.stringify(done))
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await assert.rejects(a.preview({...patch,context:Array.from({length:64},(_,i)=>'src/note-'+i+'.md')}),{code:'INPUT'})
})

test('023 密封复放将同份冻结测试换入登记的 ESM 模块，不向模型发送内容或结果',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'选定单元测试通过'})
  const actual='src/existing.js',bad='src/negative.js'
  await writeFile(join(a.root,actual),source+'// LOCAL_IMPLEMENTATION_SENTINEL')
  await writeFile(join(a.root,bad),wrong+'// LOCAL_IMPLEMENTATION_SENTINEL')
  const {approval}=await a.preview({files:[app],ui:undefined})
  const exercise=path=>engineer({action:'replay',approval,input:{replace:{[app]:path}}},a.fixture)
  await assert.rejects(exercise(actual),{code:'STALE'})
  await a.send('run',approval)
  await a.send('accept',approval)
  const before=a.calls.length
  const yes=await exercise(actual)
  assert.equal(yes.localReplay.ok,true,JSON.stringify(yes.localReplay))
  assert.equal(yes.localReplay.modules,1)
  assert.equal(yes.localReplay.tests,1)
  assert.equal(yes.status,'accepted')
  const no=await exercise(bad)
  assert.equal(no.localReplay.ok,false)
  assert.notEqual(no.localReplay.selectionId,yes.localReplay.selectionId)
  assert.equal((await a.send('status',approval)).localReplay.ok,false)
  for(const path of ['src/unlisted.js','../other.js','src/.env','src/negative.js/../existing.js'])
    await assert.rejects(exercise(path),{code:'SCOPE'})
  await writeFile(join(a.root,actual),wrong)
  await assert.rejects(exercise(actual),{code:'CHANGED'})
  assert.equal(a.calls.length,before)
  assert.ok(a.calls.every(c=>!c.prompt.includes('LOCAL_IMPLEMENTATION_SENTINEL')))
  assert.doesNotMatch(JSON.stringify(no),/LOCAL_IMPLEMENTATION_SENTINEL|negative\.js/)
})

test('023 工程快照必须包含登记过滤器之外的显式只读运行时 JSON',requiresSandbox,async()=>{
  const implementation="import values from './labels.json' with {type:'json'}\nexport const increment = n => n + values.step\n"
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:implementation}}:{approved:true,reason:'行为正确'},{existing:true})
  const values='src/labels.json'
  await writeFile(join(a.root,values),'{"step":1}')
  const {approval}=await a.preview({acceptance:'project',sourceMode:'scoped',files:[app],context:[values],ui:undefined})
  const done=await a.send('run',approval)
  assert.equal(done.status,'needs_review',JSON.stringify(done))
  assert.equal(await readFile(join(done.assembled,values),'utf8'),'{"step":1}')
  assert.equal((await a.send('accept',approval)).status,'accepted')
})

test('023 项目模式的未加载只读运行依赖阻断交付，不消耗复核或返工',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:assert.fail('must not reach review'))
  const other='src/unrelated.mjs'
  await writeFile(join(a.root,other),"import './missing.mjs'")
  const {approval}=await a.preview({acceptance:'project',sourceMode:'scoped',files:[app],context:[other],ui:undefined})
  const done=await a.send('run',approval)
  assert.equal(done.code,'TEST_EVIDENCE')
  assert.equal(done.repairs,0)
  assert.equal(a.calls.length,2)
})
