// All project, account, Git and model inputs are disposable test doubles. The
// sandbox, Chromium, local Git, ZIP, patch and integrity checks are real.
import assert from 'node:assert/strict'
import childProcess,{execFileSync,spawnSync} from 'node:child_process'
import {createHash,generateKeyPairSync} from 'node:crypto'
import {existsSync} from 'node:fs'
import {cp,mkdir,mkdtemp,readFile,readdir,realpath,rm,stat,writeFile} from 'node:fs/promises'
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

async function setup(respond=response,{existing=false,id='demo',include=['src']}={}){
  const base=await mkdtemp(join(scratch,'fixture-')),home=join(base,'home'),root=join(base,'project')
  const record=join(home,'.maoe-independent','intake','projects',id)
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
  const p={id,root,include,parked:false,identity:s.dev+'-'+s.ino,version:'a'.repeat(64)}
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
      return {text,model,threadModel:model,harness:model.startsWith('kimi-code/')?'kimi-code':'native-v1',rerouted:false,input:57,output:13}
    }
  }
  const preview=(patch={})=>engineer({action:'preview',input:structuredClone({...contract,project:id,...patch})},fixture)
  const send=(action,approval)=>engineer({action,approval},fixture)
  return {preview,send,calls,binding,root,home,fixture,record,unchanged:async()=>assert.deepEqual(await snapshot(),beforeRun)}
}

function stalledValidation({phase}){
  if(phase==='TEST')return {content:checks+"\nawait new Promise(r=>setTimeout(r,7000))\n"}
  if(phase==='IMPLEMENT')return {files:{[app]:source}}
  assert.fail('Validation has not completed')
}

// The simulated verifier has its own private HOME and no transport. A live
// child deliberately waits so the test must cancel the actual adapter call.
async function nativeOrder(action){
  const id='card_12345678_ext',composed=action==='composeNative'
  const f=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'verified'},
    {id,include:['src','opencard','feed','config']})
  const base=join(f.home,'.maoe-independent'),root=join(base,'engineering'),bin=join(base,'bin')
  const store=join(base,'acceptance',id),active=join(root,'active.json'),calls=join(bin,'calls')
  const session={version:1,projectId:id,platform:'ext',remoteRoot:'card-app',conversationId:'conv_SYNTHETIC_ext'}
  for(const p of [bin,store,...['.dycard','config','opencard/src','feed'].map(p=>join(f.root,p))])
    await mkdir(p,{mode:0o700,recursive:true})
  const target='opencard/src/index.mjs'
  for(const [path,text] of Object.entries({
    'src/index.mjs':wrong,[target]:wrong,'feed/feed-card.json':'{"title":"fixture"}',
    'config/card-routing.json':'{"server_deploy_mode":"none"}','.dycard/project.json':JSON.stringify(session)
  }))await writeFile(join(f.root,path),text,{mode:0o600})
  const {privateKey,publicKey}=generateKeyPairSync('ed25519')
  await writeFile(join(store,'verifier.json'),JSON.stringify({schema:1,
    publicKey:publicKey.export({type:'spki',format:'der'}).toString('base64')}),{mode:0o600})
  await writeFile(join(bin,'interest-card-cli'),[
    '#!/usr/bin/env node',
    'const command=process.argv[2]',
    'require("node:fs").appendFileSync(__dirname+"/calls",command+"\\n")',
    'setTimeout(()=>{require("node:fs").appendFileSync(__dirname+"/calls","expired");process.exit(9)},8000)'
  ].join('\n'),{mode:0o700})
  const {approval,binding}=await f.preview({files:[app],ui:undefined,acceptance:composed?'patch':'project'})
  assert.equal((await f.send('run',approval)).status,'needs_review')
  let input
  if(composed){
    assert.equal((await f.send('accept',approval)).status,'accepted')
    const plan={base:binding.version,blocks:[{order:approval,source:app,targets:[target],
      first:1,last:1,beforeHash:sha(wrong.trimEnd())}]}
    const assemble=input=>engineer({action:'compose',approval,input},f.fixture)
    const {seal}=await assemble(plan)
    assert.equal((await assemble({...plan,confirm:seal})).status,'assembled')
    input={...plan,confirm:seal,check:true,native:true}
  }
  const dir=join(root,approval),count=f.calls.length
  const snapshot=()=>Promise.all(['preview.json','state.json'].map(name=>readFile(join(dir,name))))
  const initial=await snapshot()
  return {...f,approval,active,calls,root,dir,store,session,privateKey,cli:join(bin,'interest-card-cli'),
    perform:(fixture=f.fixture,signal)=>
    engineer({action,approval,input,signal},fixture),unchanged:async()=>{
      assert.deepEqual(await snapshot(),initial)
      assert.equal(f.calls.length,count)
      assert.equal(existsSync(active),false)
      assert.equal(existsSync(join(dir,'stop.json')),false)
    }}
}

test('029 acceptNative finishes exactly once when the owner signal aborts just after proof consumption',requiresSandbox,async t=>{
  const f=await nativeOrder('acceptNative')
  const {assembled}=await f.send('status',f.approval)
  const manifest=[]
  for(const path of (await readdir(assembled,{recursive:true})).sort()){
    const file=join(assembled,path)
    if((await stat(file)).isFile())manifest.push({path,hash:sha(await readFile(file))})
  }
  // The CLI and signing device are disposable doubles. Exercise the real
  // challenge, signature, exclusive consume, final rechecks and state write.
  const json=JSON.stringify,metadata={...f.session,remoteRevision:'A'}
  const replies={upgrade:{updateAvailable:false},status:{...metadata,loggedIn:true,sandboxOnline:true,
    unsynced:{changed:[],deleted:[]},pendingCommit:false,conflicts:[]},
    verify:{...metadata,status:'completed',full:true,exitCode:0,manifest}}
  await writeFile(f.cli,[
    '#!/usr/bin/env node',
    'const command=process.argv[2],data='+json(replies)+'[command]',
    'if(!data||process.argv.at(-1)!=="--json")process.exit(9)',
    'require("node:fs").appendFileSync(__dirname+"/calls",command+"\\n")',
    'process.stdout.write(JSON.stringify({ok:true,command:"card-"+command,data}))'
  ].join('\n'))
  const pending=await f.perform()
  assert.equal(pending.code,'WITNESS_PENDING')
  const prefix=join(f.store,pending.scope),challenge=JSON.parse(await readFile(prefix+'.request.json'))
  const {sign}=await import('node:crypto')
  const revision=sha(json([f.session.projectId,f.session.conversationId,'remoteRevision','A']))
  const artifact=sha('synthetic artifact')
  const payload={challenge:sha(json(challenge)),started:challenge.issued,finished:Date.now(),
    readback:{kind:'remote',revision,manifest:sha(json(manifest)),count:manifest.length},
    device:'physical-ios',build:{exitCode:0,status:'completed',artifact,typeCheck:'passed'},
    steps:['face','landing'].map(surface=>({surface,action:'tap',before:sha(surface),after:sha(surface+'-after'),
      result:'passed',assertion:sha('synthetic assertion'),artifact}))}
  const proof=json({payload,signature:sign(null,Buffer.from(json(payload)),f.privateKey).toString('base64')})
  await writeFile(prefix+'.proof.json',proof,{flag:'wx',mode:0o600})
  const {default:fs}=await import('node:fs/promises')
  const {syncBuiltinESMExports}=await import('node:module')
  const write=fs.writeFile,used=prefix+'.'+challenge.nonce+'.used',controller=new AbortController()
  let writes=0
  const hook=t.mock.method(fs,'writeFile',async(path,...args)=>{
    await write(path,...args)
    if(path===used){
      controller.abort()
      writes++
      assert.equal(JSON.parse(await readFile(f.active)).closing,true)
    }
  })
  syncBuiltinESMExports()
  let result
  try{result=await f.perform(f.fixture,controller.signal)}
  finally{hook.mock.restore();syncBuiltinESMExports()}
  assert.equal(controller.signal.aborted,true)
  assert.equal(writes,1)
  assert.equal(result.status,'accepted')
  assert.equal(result.nativeAcceptance.receipt,sha(proof))
  assert.equal(JSON.parse(await readFile(used)).receipt,sha(proof))
  await assert.rejects(f.perform(),{code:'STALE'})
  const persisted=await f.send('status',f.approval)
  assert.equal(persisted.status,'accepted')
  assert.equal(persisted.steps.filter(s=>s.phase==='accept').length,1)
  assert.deepEqual((await readdir(f.store)).filter(name=>name.endsWith('.used')),[pending.scope+'.'+challenge.nonce+'.used'])
  assert.equal(await readFile(f.calls,'utf8'),'upgrade\nstatus\nverify\nstatus\n'.repeat(2))
})

test('029 native stop before the final fence wins, after it cannot claim cancellation',requiresSandbox,async t=>{
  const f=await nativeOrder('acceptNative')
  await rm(join(f.store,'verifier.json'))
  const {default:fs}=await import('node:fs/promises')
  const {syncBuiltinESMExports}=await import('node:module')
  const rename=fs.rename,requests=[]
  const hook=t.mock.method(fs,'rename',async(from,to)=>{
    if(to!==f.active||!JSON.parse(await readFile(from)).closing)return rename(from,to)
    // Stop just before the final marker replaces the open one. The next
    // poll is too late. A second stop sees the closed marker and must not
    // return a fresh acknowledgement.
    requests.push((await f.send('stop',f.approval)).nativeStopRequested)
    await rename(from,to)
    requests.push((await f.send('stop',f.approval)).nativeStopRequested)
  })
  syncBuiltinESMExports()
  try{await assert.rejects(f.perform(),{code:'CANCELLED'})}
  finally{hook.mock.restore();syncBuiltinESMExports()}
  assert.deepEqual(requests,[true,undefined])
  assert.equal(existsSync(f.calls),false)
  await f.unchanged()
})

for(const action of ['acceptNative','composeNative']){
  test('029 '+action+' owner stop reaches a live synthetic CLI without touching the order',requiresSandbox,async()=>{
    const f=await nativeOrder(action)
    const pending=f.perform().then(value=>({value}),error=>({error}))
    const started=Date.now()
    while(!existsSync(f.calls)&&Date.now()-started<45000)
      assert.equal(await Promise.race([pending,new Promise(resolve=>setTimeout(resolve,30))]),undefined)
    assert.equal(existsSync(f.calls),true)
    const active=JSON.parse(await readFile(f.active))
    assert.equal(active.action,action)
    assert.equal(active.approval,f.approval)
    const stopped=await f.send('stop',f.approval)
    assert.equal(stopped.nativeStopRequested,true)
    assert.equal(stopped.status,action==='composeNative'?'accepted':'needs_review')
    assert.equal((await pending).error?.code,'CANCELLED')
    assert.ok(existsSync(join(f.root,'stop-local-'+active.nonce+'.json')))
    assert.equal(await readFile(f.calls,'utf8'),'upgrade\n')
    assert.deepEqual(await readdir(f.store),['verifier.json'])
    assert.equal((await f.send('stop',f.approval)).nativeStopRequested,undefined)
    await f.unchanged()
  })
  test('029 '+action+' checks a stop immediately during preflight and does not replay it on a new nonce',requiresSandbox,async()=>{
    const f=await nativeOrder(action)
    const remote=async()=>{
      const result=await f.send('stop',f.approval)
      assert.equal(result.nativeStopRequested,true)
      return f.fixture.remote()
    }
    await assert.rejects(f.perform({...f.fixture,remote}),{code:'CANCELLED'})
    assert.equal(existsSync(f.calls),false)
    await f.unchanged()
    await rm(join(f.store,'verifier.json'))
    const result=await f.perform()
    assert.equal(result.code,'VERIFIER_REQUIRED')
    assert.equal(result.autoRetry,false)
    await f.unchanged()
    await assert.rejects(f.perform(f.fixture,AbortSignal.abort()),{code:'CANCELLED'})
    await f.unchanged()
  })
}

test('029 auditNative checks a project locally without a challenge, platform, remote, or receipt mutation',requiresSandbox,async()=>{
  const f=await nativeOrder('acceptNative')
  const fixture={...f.fixture,remote:async()=>assert.fail('unexpected remote')}
  const inspect=input=>engineer({action:'auditNative',approval:f.approval,input},fixture)
  const local=input=>engineer({action:'auditEngineering',approval:f.approval,input},fixture)
  const engineering=await local({project:true})
  assert.equal(engineering.status,'checked')
  assert.equal(engineering.stage,'ENGINEERING_CHECKS')
  assert.equal(engineering.next,'VERIFY_BOTH_SURFACES')
  assert.deepEqual(engineering.laterRequires,['PLATFORM_PROOF','DEVICE_PROOF'])
  assert.equal(engineering.verifierChecked,false)
  assert.equal(engineering.verifierPinned,undefined)
  for(const k of ['accepted','authorized','canAccept','platform','device','testsExecuted','proofConsumed'])
    assert.equal(engineering[k],false)
  await assert.rejects(local({project:true,native:true}),{code:'INPUT'})
  const plan=await inspect({project:true})
  assert.equal(plan.scope,'project')
  assert.equal(plan.status,'checked')
  assert.equal(plan.next,'SEPARATE_NATIVE_APPROVAL')
  assert.deepEqual(plan.blockers,[])
  assert.ok(plan.verifierPinned&&!plan.authorized&&!plan.accepted&&!plan.proofConsumed)
  assert.deepEqual(await readdir(f.store),['verifier.json'])
  assert.equal(existsSync(f.calls),false)
  await assert.rejects(inspect({project:true,authorize:true}),{code:'INPUT'})
  const marker=JSON.stringify({pid:process.pid,action:'acceptNative',approval:f.approval})
  await writeFile(f.active,marker,{mode:0o600})
  assert.equal((await inspect({project:true})).status,'busy')
  assert.equal((await local({project:true})).status,'busy')
  assert.equal(await readFile(f.active,'utf8'),marker)
  await rm(f.active)
  await f.unchanged()
  const archive=join(f.dir,'release','source.zip'),bytes=await readFile(archive)
  await writeFile(archive,Buffer.alloc(bytes.length))
  await assert.rejects(inspect({project:true}),{code:'CHANGED'})
  await assert.rejects(local({project:true}),{code:'CHANGED'})
  assert.deepEqual(await readFile(archive),Buffer.alloc(bytes.length))
  await writeFile(archive,bytes)
  await f.unchanged()
  const project=JSON.parse(await readFile(join(f.record,'project.json'),'utf8'))
  await writeFile(join(project.root,'src/index.mjs'),'export const drift=1')
  await assert.rejects(inspect({project:true}),{code:'CHANGED'})
  await f.unchanged()
})

test('029 verifyFace replays only the accepted card tree without a dispatch or an implicit first assembly',requiresSandbox,async()=>{
  const id='card_12345678_ext',target='opencard/src/index.mjs'
  const f=await setup(({phase})=>phase==='TEST'?{content:checks}:
    phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'verified'},
    {id,include:['src','opencard','feed','config']})
  for(const path of ['config','opencard/src','opencard/config','feed'])await mkdir(join(f.root,path),{recursive:true})
  for(const [path,text] of Object.entries({
    'src/index.mjs':wrong,[target]:wrong,'feed/feed-card.json':'{"demo":true}',
    'config/card-routing.json':'{"server_deploy_mode":"none","cardData":{"serviceDomain":"none"}}',
    'opencard/config/index.ts':'export default {}','opencard/package.json':'{}',
    'opencard/pnpm-lock.yaml':'lockfileVersion: "9.0"'
  }))await writeFile(join(f.root,path),text)
  const {approval,binding}=await f.preview({files:[app],ui:undefined})
  assert.equal((await f.send('run',approval)).status,'needs_review')
  assert.equal((await f.send('accept',approval)).status,'accepted')
  const count=f.calls.length
  const request={base:binding.version,buildInputs:['opencard/config/index.ts'],
    blocks:[{order:approval,source:app,targets:[target],first:1,last:1,beforeHash:sha(wrong.trimEnd())}]}
  const assemble=input=>engineer({action:'compose',approval,input},f.fixture)
  const {seal}=await assemble(request),composition={...request,confirm:seal}
  const audit=input=>engineer({action:'auditNative',approval,input},
    {...f.fixture,remote:async()=>assert.fail('unexpected remote check')})
  await assert.rejects(audit({composition}),{code:'MISSING'})
  let checked=0
  const faceCheck={release:'b'.repeat(40),publicPackages:false,verifyRelease:async()=>{checked++}}
  const verify=input=>engineer({action:'verifyFace',approval,input,faceCheck},f.fixture)
  await assert.rejects(verify({composition:{...composition,native:true}}),{code:'INPUT'})
  await assert.rejects(verify({composition}),{code:'MISSING'})
  const assembled=await assemble(composition)
  assert.equal(assembled.status,'assembled')
  const preview=await verify({composition})
  const home=join(f.home,'.maoe-independent')
  const prior=await readdir(home,{recursive:true})
  const auditResult=await audit({composition})
  const local=input=>engineer({action:'auditEngineering',approval,input},
    {...f.fixture,remote:async()=>assert.fail('unexpected remote check')})
  const engineering=await local({composition})
  assert.equal(engineering.scope,'composition')
  assert.equal(engineering.stage,'ENGINEERING_CHECKS')
  assert.equal(engineering.status,'checked')
  assert.deepEqual(engineering.blockers,[])
  assert.equal(engineering.verifierChecked,false)
  assert.equal(engineering.authorized,false)
  assert.equal(engineering.accepted,false)
  await assert.rejects(local({composition:{...composition,native:true}}),{code:'INPUT'})
  await assert.rejects(local({composition:{...composition,confirm:'5'.repeat(64)}}),{code:'APPROVAL'})
  assert.equal(auditResult.status,'blocked')
  assert.equal(auditResult.readOnly,true)
  assert.equal(auditResult.authorized,false)
  assert.equal(auditResult.nativeStructure,true)
  assert.equal(auditResult.next,'CONNECT_INDEPENDENT_VERIFIER')
  assert.deepEqual(auditResult.blockers,['VERIFIER_REQUIRED'])
  assert.deepEqual(prior,await readdir(home,{recursive:true}))
  assert.doesNotMatch(JSON.stringify(auditResult),/opencard|[a-f0-9]{32}|Users|increment/)
  await assert.rejects(audit({composition:{...composition,confirm:'5'.repeat(64)}}),{code:'APPROVAL'})
  await assert.rejects(audit({composition:{...composition,native:true}}),{code:'INPUT'})
  await assert.rejects(audit({composition,confirm:seal}),{code:'INPUT'})
  await assert.rejects(audit({project:true}),{code:'SCOPE'})
  assert.equal(preview.status,'preview')
  assert.equal(preview.composition,seal)
  assert.equal(preview.candidate,assembled.candidate)
  assert.equal(preview.accepted,false)
  assert.ok(checked>1)
  await assert.rejects(verify({composition,confirm:seal}),{code:'APPROVAL'})
  await writeFile(join(assembled.directory,target),wrong)
  await assert.rejects(audit({composition}),{code:'CHANGED'})
  await assert.rejects(verify({composition}),{code:'CHANGED'})
  assert.equal(f.calls.length,count)
  assert.equal(await readFile(join(f.root,target),'utf8'),wrong)
})

test('024 compose requires accepted scoped receipts and immutable twin targets, no outside files or dispatch',requiresSandbox,async()=>{
  const id=['card','12345678','ext'].join('_')
  const decision='src/decision.json',route='config/card-routing.json'
  const targets=['src/index.mjs','opencard/src/index.mjs']
  const a=await setup(({phase,prompt})=>{
    const deploy=prompt.includes(decision)
    if(phase==='TEST')return {content:deploy?
      "import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
      "import config from './decision.json' with { type:'json' }\n"+
      "test('declared',()=>assert.equal(config.server_deploy_mode,'none'))":checks}
    if(phase==='IMPLEMENT')return {files:deploy?{[decision]:'{"server_deploy_mode":"none"}'}:{[app]:source}}
    return {approved:true,reason:'verified'}
  },{id,include:['src','opencard','feed']})
  for(const path of ['config','opencard/src','feed'])await mkdir(join(a.root,path),{recursive:true})
  const initial='{"x":"LOCAL_ONLY"}'
  await writeFile(join(a.root,route),initial)
  await writeFile(join(a.root,'feed/feed-card.json'),'{"demo":true}')
  for(const path of targets)await writeFile(join(a.root,path),wrong)
  const {projectProof,supplementaryEvidence}=await import('./project-proof.mjs')
  const profile=JSON.parse(await readFile(join(a.record,'project.json'),'utf8'))
  const proof=await projectProof(profile),paths=[route]
  const {version}=await supplementaryEvidence(profile,proof,paths)
  const make=async file=>{
    const {approval}=await a.preview({ui:undefined,files:[file]})
    const out=await a.send('run',approval)
    assert.equal(out.status,'needs_review',JSON.stringify(out))
    return approval
  }
  const config=await make(decision)
  const module=await make(app)
  const request={base:proof.version,supplement:{paths,version},deployment:{order:config,source:decision},
    blocks:[{order:module,source:app,targets,first:1,last:1,beforeHash:sha(wrong.trimEnd())}]}
  const compose=extra=>engineer({action:'compose',approval:config,input:{...request,...extra}},a.fixture)
  await assert.rejects(compose(),{code:'STALE'})
  for(const order of [config,module])assert.equal((await a.send('accept',order)).status,'accepted')
  const count=a.calls.length
  const preview=await compose()
  assert.equal(preview.status,'preview')
  assert.equal(preview.directory,undefined)
  assert.equal(preview.changes.length,3)
  await assert.rejects(compose({confirm:'0'.repeat(64)}),{code:'APPROVAL'})
  await assert.rejects(compose({deployment:{order:config,source:decision,value:'none'}}),{code:'INPUT'})
  await assert.rejects(compose({blocks:[{...request.blocks[0],order:'a'.repeat(64)}]}))
  const confirm=preview.seal
  await assert.rejects(compose({h5:true,confirm}),{code:'INPUT'})
  await assert.rejects(compose({h5Profile:'taro-canvas-420',confirm}),{code:'INPUT'})
  await assert.rejects(compose({h5:true,h5Profile:'../path',confirm,check:true}),{code:'INPUT'})
  await assert.rejects(compose({h5:true,h5Profile:'unknown',confirm,check:true}),{code:'SCOPE'})
  await assert.rejects(compose({buildInputs:['config/private.ts']}),{code:'SCOPE'})
  const buildInputs=['config/index.ts']
  const file=join(a.root,buildInputs[0])
  await writeFile(file,'// LOCAL_BUILD_ONLY')
  const bound=await compose({buildInputs})
  assert.notEqual(bound.seal,confirm)
  assert.doesNotMatch(JSON.stringify(bound),/LOCAL_BUILD_ONLY/)
  await writeFile(file,'// drift')
  await assert.rejects(compose({buildInputs,confirm:bound.seal}),{code:'APPROVAL'})
  const result=await compose({confirm})
  assert.equal(result.status,'assembled',JSON.stringify(result))
  assert.equal(result.changedSourceChecks,2)
  assert.equal(result.replay.ok,true)
  assert.equal(result.replay.rows.length,2)
  assert.ok(result.replay.rows.every(row=>row.before.kind==='assertion'&&row.after.ok))
  assert.equal(result.canAccept,false)
  assert.equal(result.platform,false)
  for(const target of targets){
    assert.equal(await readFile(join(a.root,target),'utf8'),wrong)
    assert.equal(await readFile(join(result.directory,target),'utf8'),source)
  }
  assert.equal(await readFile(join(a.root,route),'utf8'),initial)
  const cfg=JSON.parse(await readFile(join(result.directory,route),'utf8'))
  assert.deepEqual(cfg,{x:'LOCAL_ONLY',server_deploy_mode:'none'})
  assert.ok(!existsSync(join(result.directory,decision)))
  assert.ok(!existsSync(join(result.directory,app)))
  assert.doesNotMatch(JSON.stringify([result,a.calls]),/LOCAL_ONLY/)
  assert.equal((await compose({confirm,check:true})).status,'rechecked')
  const visual=extra=>engineer({action:'compose',approval:module,
    input:{base:request.base,supplement:request.supplement,blocks:request.blocks,...extra}},a.fixture)
  const only=await visual()
  const partial=await visual({confirm:only.seal})
  assert.equal(partial.status,'blocked')
  assert.equal(partial.replay.ok,true)
  assert.equal(partial.landing,undefined)
  const observed=await visual({confirm:only.seal,check:true,h5:true})
  assert.equal(observed.status,'blocked')
  assert.equal(observed.canAccept,false)
  assert.equal(observed.landing.observationOnly,true)
  assert.equal(observed.landing.code,'DEPENDENCIES')
  const hostInput={composition:{base:request.base,supplement:request.supplement,blocks:request.blocks,
    confirm:only.seal},trial:{entry:'index.html',steps:[{action:'tap',x:30,y:22}],
      claim:{ready:'#ready',effect:'#done',ms:600}}}
  const host=()=>engineer({action:'verifyHost',approval:module,input:hostInput},a.fixture)
  const checked=await host()
  assert.equal(checked.status,'blocked')
  assert.equal(checked.accepted,false)
  assert.equal(checked.attempts.length,1)
  assert.equal(checked.attempts[0].build,false)
  assert.equal((await a.send('status',module)).status,'accepted')
  assert.equal(a.calls.length,count)
  assert.equal(await readFile(join(observed.directory,route),'utf8'),initial)
  await writeFile(join(a.root,route),initial+' ')
  await assert.rejects(compose({confirm}),{code:'CHANGED'})
  await writeFile(join(a.root,route),initial)
  await writeFile(join(result.directory,targets[0]),wrong)
  await assert.rejects(compose({confirm,check:true}),{code:'CHANGED'})
  assert.equal(a.calls.length,count)
})

const gateHeader='export function update(r:{n:number},x:number):void {'
const gateBody='  r.n-=x'
const gateHost="import 'HOST_MUST_NOT_LEAVE'\nclass Demo {\n  apply(r:{n:number},x:number){\n"+gateBody+"\n  }\n}\n"
const gateSpec="import {update} from './update.ts'\nimport test from 'node:test'\n"+
  "import assert from 'node:assert/strict'\ntest('increase',()=>{const r={n:7};update(r,2);assert.equal(r.n,9)})"
async function gated(content=gateSpec,{wrong=false,tsx=false,custom}={}){
  const file='src/update.ts',target='src/scene.'+(tsx?'tsx':'ts')
  const host=tsx?gateHost+'export const page=<div/>\n':gateHost
  const a=await setup(({phase,attempt,prompt})=>{
    assert.doesNotMatch(prompt,/HOST_MUST_NOT_LEAVE|scene\.tsx?|r\.n-=x|forbidden-hint/)
    if(phase==='TEST')return {content}
    if(phase==='IMPLEMENT')return {files:{[file]:custom??gateHeader+'\n'+(wrong&&attempt===1?'  r.n=x':'  r.n+=x')+'\n}\n'}}
    return {approved:true,reason:'checked'}
  })
  await writeFile(join(a.root,target),host)
  const red={header:gateHeader,first:4,last:4,beforeHash:sha(gateBody)}
  const patch={ui:undefined,files:[file],goal:'匿名递增 '+gateHeader,local:[target],red}
  return {a,patch,red,host,file,target}
}
test('029 explicit single replay of a metered oversized test only examines the original body',requiresSandbox,async()=>{
  for(const [bytes,legacy] of [[8911,true],[18666,false]]){
    const {a,patch,target,host}=await gated(gateSpec+' '.repeat(bytes-Buffer.byteLength(gateSpec)),{tsx:true})
    let {approval}=await a.preview(patch)
    if(legacy){
      const root=join(a.home,'.maoe-independent','engineering')
      const meta=JSON.parse(await readFile(join(root,approval,'preview.json'),'utf8'))
      const {spec,stamp}=meta
      delete spec.testProtocol
      await rm(join(root,approval),{recursive:true})
      approval=sha(JSON.stringify({stamp,spec}))
      await mkdir(join(root,approval),{mode:0o700})
      await writeFile(join(root,approval,'preview.json'),JSON.stringify({...meta,approval}),{mode:0o600})
    }
    const result=await a.send('run',approval)
    if(legacy)assert.doesNotMatch(a.calls[0].prompt,/8000 UTF-8/)
    assert.equal(result.code,'TEST_BYTES')
    const [step]=result.steps
    const dir=join(a.home,'.maoe-independent','engineering',approval)
    const path=join(dir,'state.json')
    if(legacy){
      const state=JSON.parse(await readFile(path,'utf8'))
      delete state.steps[0].testIssue
      state.code='TEST_PROTOCOL'
      await writeFile(path,JSON.stringify(state))
    }
    const before=await readFile(path)
    const run=extra=>engineer({action:'probeTest',approval,
      input:{once:true,bytes,receipt:step.hash,...extra}},a.fixture)
    a.fixture.remote=()=>assert.fail('no remote')
    a.fixture.driver=()=>assert.fail('no dispatch')
    await assert.rejects(run({once:false}),{code:'INPUT'})
    await assert.rejects(run({bytes:20001}),{code:'INPUT'})
    await assert.rejects(run({bytes:bytes-1}),{code:'RECHECK'})
    await assert.rejects(run({receipt:'0'.repeat(64)}),{code:'RECHECK'})
    await writeFile(join(a.root,target),host+' ')
    await assert.rejects(run(),{code:'CHANGED'})
    await writeFile(join(a.root,target),host)
    const output=await run()
    assert.deepEqual(output,{status:'reproduced',authorized:false,accepted:false,frozen:false,
      modelCalls:0,bytes,consumed:true,kind:'assertion',tests:1,failures:1})
    await assert.rejects(run(),{code:'PROBE_USED'})
    assert.deepEqual(await readFile(path),before)
    assert.equal(a.calls.length,1)
  }
})
test('029 green isolated probe never grants implementation or another replay',requiresSandbox,async()=>{
  const content=gateSpec.replace('r.n,9','r.n,5')+' '.repeat(8100)
  const {a,patch}=await gated(content)
  const {approval}=await a.preview(patch)
  const task=await a.send('run',approval)
  const input={once:true,receipt:task.steps[0].hash,bytes:Buffer.byteLength(content)}
  const run=()=>engineer({action:'probeTest',approval,input},a.fixture)
  const result=await run()
  assert.equal(result.status,'blocked')
  assert.equal(result.reason,'BASELINE_GREEN')
  await assert.rejects(run(),{code:'PROBE_USED'})
  assert.equal(a.calls.length,1)
})
test('029 stopping a probe before consumption only marks this live action',requiresSandbox,async()=>{
  const content=gateSpec+' '.repeat(8100)
  const {a,patch}=await gated(content)
  const {approval}=await a.preview(patch)
  const task=await a.send('run',approval)
  const root=join(a.home,'.maoe-independent','engineering')
  const input={once:true,receipt:task.steps[0].hash,bytes:Buffer.byteLength(content)}
  const marker=join(root,'test-probe-'+approval+'.once.json')
  const before=await readFile(join(root,approval,'state.json'))
  let stopped=false
  const fixture={...a.fixture,context:async()=>{
    if(!stopped&&existsSync(join(root,'active.json'))){
      const out=await a.send('stop',approval)
      assert.equal(out.probeStopRequested,true)
      stopped=true
    }
    return a.binding
  }}
  await assert.rejects(engineer({action:'probeTest',approval,input},fixture),{code:'CANCELLED'})
  assert.equal(stopped,true)
  assert.equal(existsSync(marker),false)
  assert.equal(existsSync(join(root,approval,'stop.json')),false)
  assert.deepEqual(await readFile(join(root,approval,'state.json')),before)
  await writeFile(marker,'{}',{mode:0o600})
  await assert.rejects(engineer({action:'probeTest',approval,input},a.fixture),{code:'PROBE_USED'})
  assert.equal(a.calls.length,1)
})
test('028 legacy preview stays on its byte-identical test prompt and cannot be reissued by a format upgrade',requiresSandbox,async()=>{
  const a=await setup(()=>({content:gateSpec+' '.repeat(8000)}))
  const config={ui:undefined,files:[app]}
  const {approval}=await a.preview(config)
  const root=join(a.home,'.maoe-independent','engineering')
  const meta=JSON.parse(await readFile(join(root,approval,'preview.json'),'utf8'))
  const {spec,stamp}=meta
  delete spec.testProtocol
  const key=sha(JSON.stringify({stamp,spec}))
  await rm(join(root,approval),{recursive:true})
  await mkdir(join(root,key),{mode:0o700})
  await writeFile(join(root,key,'preview.json'),JSON.stringify({...meta,approval:key}),{mode:0o600})
  assert.equal((await a.preview(config)).approval,key)
  const old=await a.send('run',key)
  assert.equal(old.code,'TEST_BYTES')
  assert.doesNotMatch(a.calls[0].prompt,/8000 UTF-8/)
  // Reconstruct the former terminal shape. Its authenticated bytes remain
  // untouched, and a repeat preview must not authorize the same slot again.
  const path=join(root,key,'state.json')
  const state=JSON.parse(await readFile(path,'utf8'))
  delete state.steps[0].testIssue
  state.code='TEST_PROTOCOL'
  await writeFile(path,JSON.stringify(state))
  const prior=await a.preview({...config,testProtocol:'utf8-8000-v1'})
  assert.equal(prior.approval,key)
  assert.equal(prior.status,'failed')
  assert.equal((await a.send('auditTest',key)).issue.reason,'BYTES')
  assert.equal(a.calls.length,1)
})

test('028 one repair receives all failed case indices while details stay bounded',requiresSandbox,async()=>{
  const {repairDetail,testProtocol}=await import('./engineering-test-format.mjs')
  const data={tests:64,loaded:true,stderr:false,kind:'ASSERTION',
    failures:Array.from({length:64},(_,i)=>({index:i+1}))}
  const long='note '.repeat(500)
  const detail=repairDetail(testProtocol,data,long)
  assert.match(detail,/#1 #2 #3 #4 #5/)
  assert.match(detail,/#64/)
  assert.ok(detail.length<=1600)
  assert.equal(repairDetail(undefined,data,long),long.slice(0,1600))
  const a=await setup(call=>{
    if(call.phase==='TEST')return {content:checks.split("test('")[0]+
      "for(let i=0;i<5;i++)test('add '+i,()=>assert.equal(increment(i),i+1))\n"}
    if(call.phase==='IMPLEMENT')return {files:{[app]:call.attempt===1?wrong:source}}
    return {approved:true,reason:'ok'}
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1})
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',result.code)
  const attempts=a.calls.filter(c=>c.phase==='IMPLEMENT')
  assert.equal(attempts.length,2)
  assert.match(attempts[1].prompt,/#1 #2 #3 #4 #5/)
})

test('028 invalid envelope is auditable only with complete terminal evidence',requiresSandbox,async()=>{
  const a=await setup(()=>[])
  const {approval}=await a.preview({ui:undefined,files:[app]})
  const result=await a.send('run',approval)
  assert.equal(result.code,'TEST_PROTOCOL')
  const file=join(a.home,'.maoe-independent','engineering',approval,'state.json')
  const state=JSON.parse(await readFile(file,'utf8'))
  const checked=()=>a.send('auditTest',approval)
  assert.deepEqual((await checked()).issue,{reason:'SHAPE'})
  delete state.steps[0].testIssue
  state.code='PROTOCOL'
  await writeFile(file,JSON.stringify(state))
  assert.equal((await checked()).issue.reason,'SHAPE')
  for(const key of ['output','ms','model','input','unconfirmed']){
    const altered=structuredClone(state)
    if(key==='unconfirmed')altered.steps[0][key]=true
    else delete altered.steps[0][key]
    await writeFile(file,JSON.stringify(altered))
    await assert.rejects(checked(),{code:'RECHECK'})
  }
  assert.equal(a.calls.length,1)
})

test('028 invalid generated test byte counts are metered, classified and auditable without retry',requiresSandbox,async()=>{
  const {testIssue}=await import('./engineering-test-format.mjs')
  const prefix=gateSpec+'// 合成🙂'
  const sample=n=>prefix+' '.repeat(n-Buffer.byteLength(prefix))
  assert.equal(testIssue({content:sample(8000)}),null)
  assert.equal(testIssue({content:'x'}).reason,'IMPORTS')
  assert.equal(testIssue({content:gateSpec,x:0}).reason,'SHAPE')
  assert.equal(testIssue({content:gateSpec+'\u0000'}).reason,'UNSAFE')
  for(const bytes of [8001,8911,18666]){
    const a=await setup(()=>({content:sample(bytes)}))
    const preview=await a.preview({ui:undefined,files:[app]})
    const {approval}=preview
    assert.equal(preview.testProtocol,'utf8-8000-v1')
    const result=await a.send('run',approval)
    assert.equal(result.status,'failed')
    assert.equal(result.code,'TEST_BYTES')
    const issue={reason:'BYTES',bytes,limit:8000}
    assert.deepEqual(result.steps[0].testIssue,issue)
    assert.ok(result.steps[0].input>0&&result.steps[0].output>0)
    assert.match(a.calls[0].prompt,/8000 UTF-8/)
    a.fixture.remote=()=>assert.fail('audit cannot go online')
    const checked=await a.send('auditTest',approval)
    assert.deepEqual(checked,{status:'checked',readOnly:true,authorized:false,issue})
    assert.equal(a.calls.length,1)
    const dir=join(a.home,'.maoe-independent','engineering',approval)
    assert.equal((await readdir(dir)).some(f=>f.startsWith('implement-')),false)
    await writeFile(join(dir,'test-1.txt'),'{}')
    await assert.rejects(a.send('auditTest',approval),{code:'RECHECK'})
  }
})
test('028 an advisory route for an unstarted preview never debits, dispatches or creates history',requiresSandbox,async()=>{
  const a=await setup(response)
  const {approval}=await a.preview()
  a.fixture.remote=async()=>assert.fail('no remote in local route audit')
  const root=join(a.home,'.maoe-independent'),store=join(root,'engineering')
  const audit=()=>a.send('auditRoute',approval)
  const plan=await audit()
  assert.equal(plan.readOnly,true)
  assert.equal(plan.authorized,false)
  assert.equal(plan.route.possible,true)
  assert.deepEqual(plan.route.sequence.map(r=>r[0]),['test','implement','review'])
  assert.notEqual(plan.route.sequence[1][1],plan.route.sequence[2][1])
  a.fixture.profiles={kimi:{ready:false}}
  const hold=await audit()
  assert.deepEqual(hold.route,{available:{kimi:false,codex:true},possible:false,reason:'NO_ROUTE'})
  assert.equal(a.calls.length,0)
  assert.deepEqual(await readdir(store),[approval])
  assert.equal(existsSync(join(root,'routing-allocation.json')),false)
  await a.unchanged()
})
test('029 paired red orders bind two independent witnesses on one host without extra calls',requiresSandbox,async()=>{
  const target='src/host.ts'
  const host=['function main(ns:any, raw:any, r:any,x:number){',
    '  const component = new ns.Widget({enabled:true,raw})',
    '  component.start()',
    '  r.n-=x',
    '}',''].join('\n')
  const head='export function open(ns:{Widget:new(o:{enabled:boolean,raw?:object})=>object}, raw:object):void {'
  const init='src/open.ts',update='src/update.ts'
  const tests="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
    "import {open} from './open.ts'\n"+
    "test('only options',()=>{const seen=[];class Widget{constructor(o){seen.push(o)}};"+
    "open({Widget},{});assert.deepEqual(seen,[{enabled:true}])})"
  const f=await setup(({phase,prompt})=>{
    const first=prompt.includes(init)
    assert.doesNotMatch(prompt,/component\.start|src\/host|r\.n-=x|enabled:true,raw/)
    if(phase==='TEST')return {content:first?tests:gateSpec}
    if(phase==='IMPLEMENT')return {files:first?
      {[init]:head+'\n  const component = new ns.Widget({enabled:true})\n}'}:
      {[update]:gateHeader+'\n  r.n+=x\n}'}}
    return {approved:true,reason:'reviewed'}
  })
  await writeFile(join(f.root,target),host)
  let base
  const blocks=[]
  for(const [source,header,first] of [[init,head,2],[update,gateHeader,4]]){
    const anchor={first,last:first,beforeHash:sha(host.split('\n')[first-1])}
    const {approval,binding}=await f.preview({goal:'匿名实例验证 '+header,files:[source],
      subscriptions:{codex:2,kimi:2},implementationEffort:'low',maxRepairs:1,
      ui:undefined,red:{header,...anchor},local:[target]})
    const run=await f.send('run',approval)
    assert.equal(run.status,'needs_review',run.code)
    assert.equal(run.baseline.failures,1)
    assert.equal((await f.send('accept',approval)).status,'accepted')
    blocks.push({order:approval,source,targets:[target],...anchor,fragment:'body',pickFirst:2,pickLast:2})
    base=binding.version
  }
  const compose=extra=>engineer({action:'compose',approval:blocks[0].order,
    input:{base,blocks,...extra}},f.fixture)
  const {seal}=await compose()
  const result=await compose({confirm:seal})
  assert.equal(result.status,'assembled')
  assert.equal(result.canAccept,false)
  assert.equal(result.partialReplay,true)
  assert.deepEqual(result.replay.rows.map(r=>[r.before.kind,r.after.ok]),[['assertion',true],['assertion',true]])
  assert.equal(await readFile(join(f.root,target),'utf8'),host)
  assert.equal(f.calls.length,6)
})

test('028 gated test must fail on real host bytes before repair, acceptance and same-boundary composition',requiresSandbox,async()=>{
  const {a,patch,red,file,target,host}=await gated(gateSpec,{wrong:true,tsx:true})
  const {approval,binding,coverage}=await a.preview(patch)
  assert.deepEqual(coverage,{scope:'BODY',wholeProject:false,targets:1,requires:'FRAMEWORK_HOST'})
  const audit=await a.send('auditRoute',approval)
  assert.deepEqual(audit.coverage,coverage)
  assert.equal(audit.authorized,false)
  assert.equal(a.calls.length,0)
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',result.code)
  assert.deepEqual(a.calls.map(r=>r.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
  assert.equal(result.baseline.kind,'assertion')
  assert.equal(result.baseline.tests,1)
  assert.equal(result.baseline.failures,1)
  assert.equal((await a.send('auditRoute',approval)).route.reason,'ALREADY_STARTED')
  assert.equal((await a.send('auditRoute',approval)).coverage,undefined)
  assert.equal(result.repairs,1)
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await assert.rejects(engineer({action:'replay',approval,
    input:{replace:{[file]:'src/other.ts'}}},a.fixture),{code:'SCOPE'})
  const {header,...anchor}=red
  const block={order:approval,source:file,targets:[target],...anchor,pickFirst:2,pickLast:2,fragment:'body'}
  const compose=(block,extra={})=>engineer({action:'compose',approval,
    input:{base:binding.version,blocks:[block],...extra}},a.fixture)
  await assert.rejects(compose({...block,fragment:undefined}))
  const plan=await compose(block)
  const assembled=await compose(block,{confirm:plan.seal})
  assert.equal(assembled.status,'assembled')
  const final=await compose(block,{confirm:plan.seal,check:true})
  assert.equal(final.status,'rechecked')
  assert.equal(final.partialReplay,true)
  assert.equal(final.replay.rows[0].before.kind,'assertion')
  assert.equal(final.replay.rows[0].after.ok,true)
  assert.equal(await readFile(join(a.root,target),'utf8'),host)
  const store=join(a.home,'.maoe-independent','engineering',approval)
  await writeFile(join(store,'test-1.txt'),'{}')
  await assert.rejects(compose(block),{code:'RECHECK'})
  assert.equal(a.calls.length,4)
})
test('028 no author on green, runtime, skipped, no wrapper call, missing imports or drift',requiresSandbox,async()=>{
  for(const [content,code] of [
    [gateSpec.replace('r.n,9','r.n,5'),'BASELINE_GREEN'],
    [gateSpec.replace('assert.equal(r.n,9)',"throw new Error('forbidden-hint')"),'BASELINE_RUNTIME'],
    [gateSpec.replace("test('increase'","test.skip('increase'"),'BASELINE_RUNTIME'],
    [gateSpec.replace('update(r,2);',''),'BASELINE_EVIDENCE'],
    [gateSpec.replace('./update.ts','./missing.ts'),'BASELINE_RUNTIME']
  ]){
    const {a,patch}=await gated(content)
    const {approval}=await a.preview(patch)
    const res=await a.send('run',approval)
    assert.equal(res.status,'failed',res.status)
    assert.equal(res.code,code,JSON.stringify(res.steps))
    assert.deepEqual(a.calls.map(x=>x.phase),['TEST'])
    assert.ok(res.steps[0].input>0&&res.steps[0].output>0)
    assert.doesNotMatch(JSON.stringify(res),/forbidden-hint|HOST_MUST_NOT_LEAVE/)
    assert.equal((await a.send('run',approval)).status,'failed')
    assert.equal(a.calls.length,1)
  }
  const {a,patch,red}=await gated()
  for(const p of [{local:[]},{red:{...red,extra:0}},{red:{...red,first:0}},{red:{...red,beforeHash:sha('other')}},
      {sourceMode:'scoped'},{goal:'missing signature'},{acceptance:'project'},{local:['src/other.ts']}])
    await assert.rejects(a.preview({...patch,...p}))
  assert.equal(a.calls.length,0)
})

test('024 body replay binds the repaired order, leaves both originals intact and cannot accept a whole app',requiresSandbox,async()=>{
  const file='src/update.ts',targets=['src/primary.ts','src/secondary.ts']
  const wrapper="export function update(r:{n:number},x:number):void {\n  r.n+=x\n}\n"
  const content="import {update} from './update.ts'\nimport test from 'node:test'\n"+
    "import assert from 'node:assert/strict'\ntest('increase',()=>{const r={n:7};update(r,2);assert.equal(r.n,9)})"
  const initial="import 'HOST_MUST_NOT_LEAVE'\nclass Demo {\n  apply(r:{n:number},x:number){\n  r.n-=x\n  }\n}\n"
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content}
    if(phase==='IMPLEMENT')return {files:{[file]:attempt===1?wrapper.replace('+=','-='):wrapper}}
    return {approved:true,reason:'checked'}
  })
  for(const path of targets)await writeFile(join(a.root,path),initial)
  const preview=await a.preview({ui:undefined,files:[file]})
  const {approval}=preview
  const run=await a.send('run',approval)
  assert.equal(run.status,'needs_review',JSON.stringify(run))
  assert.deepEqual(a.calls.map(r=>r.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
  assert.equal((await a.send('accept',approval)).status,'accepted')
  const block={order:approval,source:file,targets,first:4,last:4,beforeHash:sha('  r.n-=x'),
    pickFirst:2,pickLast:2}
  const compose=(blocks,extra={})=>engineer({action:'compose',approval,
    input:{base:preview.binding.version,blocks,...extra}},a.fixture)
  const plain=await compose([block])
  const blocks=[{...block,fragment:'body'}]
  const body=await compose(blocks)
  assert.equal(body.partialReplay,true)
  assert.notEqual(plain.seal,body.seal)
  await assert.rejects(compose(blocks,{confirm:plain.seal}),{code:'APPROVAL'})
  for(const check of [false,true]){
    const out=await compose(blocks,{confirm:body.seal,check})
    assert.equal(out.status,check?'rechecked':'assembled',JSON.stringify(out))
    assert.equal(out.replay.ok,true)
    assert.equal(out.replay.partial,true)
    assert.equal(out.replay.rows.length,2)
    assert.ok(out.replay.rows.every(r=>r.before.kind==='assertion'&&r.after.ok&&r.mode==='body'))
    assert.equal(out.canAccept,false)
    assert.equal(out.build,false)
    assert.equal(out.interaction,false)
    for(const path of targets){
      assert.equal(await readFile(join(a.root,path),'utf8'),initial)
      assert.equal(await readFile(join(out.directory,path),'utf8'),initial.replace('-=','+='))
    }
  }
  assert.equal(a.calls.length,4)
  assert.ok(a.calls.every(c=>!c.prompt.includes('HOST_MUST_NOT_LEAVE')))
})

test('024 mixed assembly keeps the accepted configuration and separates full and partial coverage',requiresSandbox,async()=>{
  const id=['card','12345678','ext'].join('_')
  const decision='src/decision.json',route='config/card-routing.json',part='src/reduce.ts'
  const hosts=['src/host.ts','opencard/src/host.ts'],modules=['src/index.mjs','opencard/src/index.mjs']
  const initial="import 'LOCAL_ONLY_FRAMEWORK'\nclass A {\n  change(data:{n:number}){\n    data.n--\n  }\n}\n"
  const a=await setup(({phase,prompt})=>{
    const config=prompt.includes(decision),body=prompt.includes(part)
    if(phase==='TEST')return {content:config?
      "import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
      "import config from './decision.json' with { type:'json' }\n"+
      "test('declared',()=>assert.equal(config.server_deploy_mode,'none'))":body?
      "import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
      "import {advance} from './reduce.ts'\ntest('updates',()=>{const a={n:1};advance(a);assert.equal(a.n,2)})":checks}
    if(phase==='IMPLEMENT')return {files:config?{[decision]:'{"server_deploy_mode":"none"}'}:body?
      {[part]:'export function advance(data:{n:number}):void {\n    data.n++\n}\n'}:{[app]:source}}
    return {approved:true,reason:'checked'}
  },{id,include:['src','opencard','feed']})
  for(const path of ['config','opencard/src','feed'])await mkdir(join(a.root,path),{recursive:true})
  await writeFile(join(a.root,route),'{"x":"LOCAL_ONLY"}')
  await writeFile(join(a.root,'feed/feed-card.json'),'{"demo":true}')
  for(const path of hosts)await writeFile(join(a.root,path),initial)
  for(const path of modules)await writeFile(join(a.root,path),wrong)
  const {projectProof,supplementaryEvidence}=await import('./project-proof.mjs')
  const profile=JSON.parse(await readFile(join(a.record,'project.json'),'utf8'))
  const proof=await projectProof(profile),paths=[route]
  const {version}=await supplementaryEvidence(profile,proof,paths)
  const accepted=async file=>{
    const {approval}=await a.preview({ui:undefined,files:[file]})
    assert.equal((await a.send('run',approval)).status,'needs_review')
    assert.equal((await a.send('accept',approval)).status,'accepted')
    return approval
  }
  const approval=await accepted(decision)
  const compose=(blocks,extra={})=>engineer({action:'compose',approval,
    input:{base:proof.version,supplement:{paths,version},deployment:{order:approval,source:decision},
      blocks,...extra}},a.fixture)
  const original=await compose([])
  const first=await compose([],{confirm:original.seal})
  assert.equal(first.status,'assembled',JSON.stringify(first))
  const blocks=[{order:await accepted(app),source:app,targets:modules,first:1,last:1,beforeHash:sha(wrong.trimEnd())},
    {order:await accepted(part),source:part,targets:hosts,first:4,last:4,beforeHash:sha('    data.n--'),
      pickFirst:2,pickLast:2,fragment:'body'}]
  const count=a.calls.length
  const preview=await compose(blocks)
  assert.notEqual(preview.seal,first.seal)
  const combined=await compose(blocks,{confirm:preview.seal})
  assert.equal(combined.status,'assembled',JSON.stringify(combined))
  assert.equal(combined.changes.length,5)
  assert.equal(combined.canAccept,false)
  assert.equal(combined.replay.partial,true)
  assert.equal(combined.replay.rows.filter(row=>row.mode==='body').length,2)
  assert.equal(combined.replay.rows.length,4)
  assert.ok(combined.replay.rows.every(r=>r.after.ok&&r.before.kind==='assertion'))
  for(const dir of [first.directory,combined.directory]){
    assert.equal(JSON.parse(await readFile(join(dir,route),'utf8')).server_deploy_mode,'none')
  }
  for(const path of hosts){
    assert.equal(await readFile(join(first.directory,path),'utf8'),initial)
    assert.equal(await readFile(join(combined.directory,path),'utf8'),initial.replace('--','++'))
  }
  assert.ok(a.calls.every(c=>!c.prompt.includes('LOCAL_ONLY')))
  assert.equal(a.calls.length,count)
})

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

const desktopId='card_30010001_ext',desktopDir='src/desktop/'
const game=desktopDir+'game.js',html=desktopDir+'index.html',css=desktopDir+'style.css'
const frozen=desktopDir+'maoe.test.mjs'
const gameLogic="function step(n){return n+1}\nif(typeof module!=='undefined')module.exports={step}\n"
const gameTest="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
  "import game from './game.js'\ntest('one point',()=>assert.equal(game.step(2),3))\n"
const desktopSpec={desktop:true,files:[game],ui:undefined,goal:'Provide step(n) returning n+1. Score one point per play.'}
const desktopUI={entry:html,steps:[{action:'click',selector:'#play'},{action:'text',selector:'#score',value:'1'}]}
const desktopPage={...desktopSpec,files:[game,html,css],ui:desktopUI}
const desktopOrder=(a,approval)=>join(a.home,'.maoe-independent','engineering',approval)
async function desktopHandoff(a,approval){
  const {desktopPatch}=await import('../tools/helmet-binding.mjs')
  const dir=desktopOrder(a,approval)
  const meta=JSON.parse(await readFile(join(dir,'preview.json'),'utf8'))
  return desktopPatch(dir,a.binding,approval,meta.stamp.git,meta.stamp.binding.version)
}

test('030 desktop merges keep frozen tests, path limits and UTF-8 budgets',requiresSandbox,async()=>{
  const {mergeFiles}=await import('./engineering-contract.mjs')
  const current={[frozen]:gameTest}
  const source={[game]:'棋 '.repeat(12000),[html]:'<div></div>',[css]:'body{color:black}'}
  assert.equal(Buffer.byteLength(source[game]),48000)
  assert.deepEqual(mergeFiles(current,source,desktopPage),{...current,...source})
  for(const extra of [{[game]:source[game]+' '},{[frozen]:'rewrite'},{'src/app.js':'extra'}])
    assert.throws(()=>mergeFiles(current,{...source,...extra},desktopPage),{code:'SCOPE'})
  assert.throws(()=>mergeFiles(current,{[game]:gameLogic},desktopPage),{code:'NO_CHANGE'})
  assert.throws(()=>mergeFiles(current,{...source,[html]:'<p>x</p>'.repeat(3000)},desktopPage),{code:'LIMIT'})
})

test('030 desktop preview is isolated from card paths, existing inputs and old approvals',requiresSandbox,async()=>{
  const a=await setup(undefined,{id:desktopId})
  const {approval}=await a.preview(desktopPage)
  assert.equal((await a.preview(desktopPage)).approval,approval)
  assert.notEqual((await a.preview({...desktopPage,files:[html,game]})).approval,approval)
  const {desktop,...ordinary}=desktopPage
  await assert.rejects(a.preview(ordinary),{code:'INPUT'})
  const js=await a.preview(desktopSpec)
  assert.equal(js.desktop,true)
  assert.deepEqual(js.tests,[frozen])
  assert.notEqual(js.approval,(await a.preview({files:[game],ui:undefined})).approval)
  for(const patch of [
    {desktop:false},{desktop:1},{desktop:'true'},{sourceMode:'scoped'},{acceptance:'project'},
    {local:['src/unrelated.mjs']},{context:['src/unrelated.mjs']},{red:{}},
    {files:[html]},{files:[game,css],ui:undefined},{ui:undefined},{files:[game]},
    {files:[game,'src/main.js']},{files:[game,game]},{files:[game,desktopDir+'../game.js']},
    {files:[game,frozen]},{files:[game,desktopDir+'other.html']},
    {ui:{entry:html,steps:desktopUI.steps.slice(1)}},{ui:{entry:html,steps:desktopUI.steps.toReversed()}}
  ])await assert.rejects(a.preview({...desktopPage,...patch}),{code:'INPUT'})
  assert.equal(a.calls.length,0)
  await a.unchanged()
  await mkdir(join(a.root,desktopDir))
  for(const path of [html,css,frozen,game]){
    await writeFile(join(a.root,path),'existing')
    await assert.rejects(a.preview(desktopPage),{code:'SCOPE'})
    await rm(join(a.root,path))
  }
})

test('030 desktop constant material needs a verified test, review and acceptance before projection',requiresSandbox,async()=>{
  const doc={field:{layers:[['linear',90,[[0,'#12345600'],[100,'#98765420']]]]}}
  const body='function paint(){return '+JSON.stringify(doc)+';}module.exports={paint};'
  const suite="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
    "import surface from './game.js'\n"+
    "test('ascending stops',()=>{const [a,b]=surface.paint().field.layers[0][2];assert.ok(a[0]<b[0])})\n"
  const a=await setup(({phase})=>phase==='TEST'?{content:suite}:phase==='IMPLEMENT'?
    {files:{[game]:body}}:{approved:true,reason:'Stops ordered'},{id:desktopId})
  const {approval}=await a.preview({...desktopSpec,goal:'Return a constant literal paint() palette for one surface.',
    implementationEffort:'low',subscriptions:{kimi:2,codex:3},maxRepairs:1})
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',result.code)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','REVIEW'])
  await assert.rejects(desktopHandoff(a,approval),{code:'UNACCEPTED'})
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.deepEqual((await desktopHandoff(a,approval)).files,{'game.js':body})
  await a.unchanged()
})

test('030 desktop game.js alone keeps the test frozen and delivers only a patch',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:phase==='IMPLEMENT'?
    {files:{[game]:gameLogic}}:{approved:true,reason:'Reviewed'},{id:desktopId})
  const {approval}=await a.preview(desktopSpec)
  assert.equal((await a.send('auditRoute',approval)).route.possible,true)
  assert.equal(a.calls.length,0)
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','REVIEW'])
  assert.notEqual(a.calls[0].model,a.calls[1].model)
  assert.notEqual(a.calls[1].model,a.calls[2].model)
  const data=a.calls.map(c=>JSON.parse(c.prompt.split('\n').at(-1)))
  assert.deepEqual(data[0].files,{})
  assert.deepEqual(data[1].files,{[frozen]:gameTest})
  assert.equal(result.evidence.scope,'patch')
  assert.equal(result.assembled,undefined)
  const repo=join(result.folder,result.bundle.repository)
  assert.equal(await readFile(join(repo,game),'utf8'),gameLogic)
  assert.equal(await readFile(join(repo,frozen),'utf8'),gameTest)
  await assert.rejects(desktopHandoff(a,approval),{code:'UNACCEPTED'})
  const receipt=join(desktopOrder(a,approval),'test-1.txt')
  const original=await readFile(receipt)
  await writeFile(receipt,JSON.stringify({content:gameTest+'// changed'}))
  await assert.rejects(a.send('accept',approval),{code:'RECHECK'})
  await writeFile(receipt,original)
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.deepEqual((await desktopHandoff(a,approval)).files,{'game.js':gameLogic})
  for(const operation of ['compose','platform','verifyHost','verifyFace','acceptNative','composeNative','replay'])
    await assert.rejects(a.send(operation,approval),{code:'SCOPE'})
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

for(const firstFailed of [false,true])test('030 desktop revision after '+(firstFailed?'REPAIR_LIMIT':'NO_ROUTE')+' verifies the original veto and never reissues the test',requiresSandbox,async()=>{
  const a=await setup(({phase,attempt})=>phase==='TEST'?{content:gameTest}:phase==='IMPLEMENT'?
    {files:{[game]:(firstFailed&&attempt===1?gameLogic.replace('n+1','n-1'):gameLogic)+'//'+attempt}}:
    {approved:attempt>1,reason:attempt===1?'correct boundary':'done'},{id:desktopId})
  const {approval}=await a.preview({...desktopSpec,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1})
  const parent=await a.send('run',approval)
  assert.equal(parent.code,firstFailed?'REPAIR_LIMIT':'NO_ROUTE',JSON.stringify(parent))
  const old=desktopOrder(a,approval),file=join(old,'state.json')
  const initial=await readFile(file)
  const revise=(revisionOf,extra={})=>engineer({action:'preview',input:{project:desktopId,revisionOf,...extra}},a.fixture)
  const size=a.calls.length
  await assert.rejects(revise(approval,{goal:'other'}),{code:'SCOPE'})
  await assert.rejects(a.preview({...desktopSpec,priorRevision:null}),{code:'SCOPE'})
  const {approval:child}=await revise(approval)
  assert.notEqual(child,approval)
  assert.equal((await revise(approval)).approval,child)
  const audit=await a.send('auditRoute',child)
  assert.deepEqual(audit.route.sequence,[['implement','kimi'],['review','codex']])
  assert.equal(audit.coverage.inheritedTests,true)
  const batch=join(old,'..','desktop-030-'+sha(desktopId)+'.json')
  a.fixture.profiles={codex:{ready:false}}
  await assert.rejects(a.send('run',child),{code:'NO_ROUTE'})
  assert.equal(existsSync(batch),false)
  assert.equal(existsSync(join(desktopOrder(a,child),'state.json')),false)
  delete a.fixture.profiles
  const meta=JSON.parse(await readFile(join(desktopOrder(a,child),'preview.json')))
  await writeFile(batch,JSON.stringify({approval:child,proof:meta.spec.priorRevision.proof}),{mode:0o600})
  assert.deepEqual((await a.send('auditRoute',child)).route,{possible:false,reason:'ALREADY_STARTED'})
  await rm(batch)
  await writeFile(batch,JSON.stringify({approval:'1'.repeat(64),proof:'2'.repeat(64)}),{mode:0o600})
  await assert.rejects(revise(approval),{code:'CHANGED'})
  await assert.rejects(a.send('run',child),{code:'CHANGED'})
  await rm(batch)
  const veto=join(old,firstFailed?'review-6.txt':'review-4.txt')
  const original=await readFile(veto)
  await writeFile(veto,JSON.stringify({approved:false,reason:'substitution'}))
  await assert.rejects(revise(approval))
  await assert.rejects(a.send('run',child))
  await writeFile(veto,original)
  assert.equal(a.calls.length,size)
  const updated=await a.send('run',child)
  assert.equal(updated.status,'needs_review',JSON.stringify(updated))
  assert.deepEqual(a.calls.slice(size).map(c=>c.phase),['IMPLEMENT','REVIEW'])
  const payload=JSON.parse(a.calls[size].prompt.split('\n').at(-1))
  assert.deepEqual(payload.feedback,['correct boundary'])
  assert.equal(JSON.parse(a.calls[size+1].prompt.split('\n').at(-1)).objection,'correct boundary')
  assert.ok(!a.calls[size+1].prompt.includes(approval))
  assert.deepEqual(payload.files,{[frozen]:gameTest,[game]:gameLogic+'//'+(firstFailed?2:1)})
  assert.equal((await a.send('accept',child)).status,'accepted')
  assert.deepEqual((await desktopHandoff(a,child)).files,{'game.js':gameLogic+'//'+(firstFailed?3:2)})
  await writeFile(veto,'invalid')
  await assert.rejects(desktopHandoff(a,child))
  await writeFile(veto,original)
  await assert.rejects(revise(child))
  const code=join(desktopOrder(a,child),'implement-1.txt')
  const bytes=await readFile(code)
  await writeFile(code,JSON.stringify({files:{[game]:gameLogic+'// real but replaced'}}))
  await assert.rejects(desktopHandoff(a,child),{code:'RECHECK'})
  await writeFile(code,bytes)
  await a.send('run',child).catch(e=>assert.equal(e.code,'STALE'))
  assert.equal(a.calls.length,size+2)
  assert.deepEqual(await readFile(file),initial)
  await a.unchanged()
})

test('030 desktop page v2 only expands Kimi implementation output on fresh sealed pages',requiresSandbox,async()=>{
  const {DESKTOP_PAGE_OUTPUT}=await import('./kimi.mjs')
  const selected=[]
  const refusal='function start(){let next=0;const mountToken=++next;return mountToken===next}'
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:
    {files:{[game]:gameLogic+refusal,[html]:'<button>play</button>',[css]:'button{color:navy}'}},{id:desktopId})
  const fake=a.fixture.driver
  a.fixture.driver=args=>{selected.push(args[DESKTOP_PAGE_OUTPUT]);return fake(args)}
  const config={...desktopPage,implementationEffort:'low',subscriptions:{kimi:2,codex:3},maxRepairs:1}
  const first=await a.preview(config)
  assert.equal(first.desktopOutput,'page-v2')
  await assert.rejects(a.preview({...config,desktopOutput:'page-v2'}),{code:'SCOPE'})
  const folder=desktopOrder(a,first.approval)
  const {stamp,spec}=JSON.parse(await readFile(join(folder,'preview.json')))
  assert.equal((await a.send('run',first.approval)).code,'SCOPE')
  assert.deepEqual(selected,[undefined,true])
  assert.match(a.calls[1].prompt,/mountId/)
  const raw=await readFile(join(folder,'state.json'))
  const result=await a.send('auditReceipts',first.approval)
  assert.deepEqual(result.scopeIssue,{issue:'SOURCE_POLICY',identifierSites:['COMPARISON','INCREMENT']})
  assert.deepEqual([result.readOnly,result.authorized,result.executed,result.accepted],[true,false,false,false])
  assert.doesNotMatch(JSON.stringify(result),/mountToken|one point|next|\.js/)
  assert.deepEqual(await readFile(join(folder,'state.json')),raw)
  assert.equal((await a.preview(config)).approval,first.approval)
  await writeFile(join(folder,'test-1.txt'),'changed')
  assert.deepEqual((await a.send('auditReceipts',first.approval)).scopeIssue,{issue:'UNPROVEN'})
  // A pre-v2 page keeps its old preview, request hash and response cap.
  await rm(folder,{recursive:true})
  spec.desktopOutput='write-only-v1'
  const key=sha(JSON.stringify({stamp,spec})),old=desktopOrder(a,key)
  await mkdir(old,{mode:0o700})
  await writeFile(join(old,'preview.json'),JSON.stringify({stamp,spec,approval:key,at:1}),{mode:0o600})
  assert.equal((await a.preview(config)).approval,key)
  assert.equal((await a.send('run',key)).code,'SCOPE')
  assert.deepEqual(selected,[undefined,true,undefined,undefined])
  assert.doesNotMatch(a.calls[3].prompt,/mountId/)
  assert.deepEqual((await a.send('auditReceipts',key)).scopeIssue,result.scopeIssue)
  await a.unchanged()
})

test('030 desktop script v2 pinpoints a missing closer on repair only and refuses unchanged bytes',requiresSandbox,async()=>{
  const source='// }\nfunction f(){return {a:{b:1};}'
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:{files:{[game]:source}},{id:desktopId})
  const config={...desktopSpec,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1}
  const first=await a.preview(config)
  assert.equal(first.desktopOutput,'write-only-v2')
  const run=await a.send('run',first.approval)
  assert.equal(run.code,'NO_CHANGE')
  assert.equal(run.steps[2].diagnostic.kind,'TARGET_SYNTAX')
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT'])
  const [one,two]=a.calls.slice(1).map(c=>JSON.parse(c.prompt.split('\n').at(-1)))
  assert.equal(one.feedback,undefined)
  assert.equal(two.files[game],source)
  assert.equal(two.files[frozen],gameTest)
  assert.deepEqual(two.feedback,['实现文件未通过语法检查',
    '第 2 行第 29 列出现语法错误。第 2 行第 21 列的左花括号在此处缺少右花括号。请检查闭合位置，勿原样重交。'])
  assert.equal((await a.preview(config)).approval,first.approval)
  await a.unchanged()
})

test('030 desktop script v2 confirms EOF but never guesses from an unterminated expression',requiresSandbox,async()=>{
  for(const [broken,expected] of [
    ['function f(){return /}/.test("}");\n','第 2 行第 1 列出现语法错误。第 1 行第 13 列的左花括号在此处缺少右花括号。请检查闭合位置，勿原样重交。'],
    ['function f(){return 1 + ;}','第 1 行第 25 列出现语法错误。'],
  ]){
    const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:{files:{[game]:broken}},{id:desktopId})
    const {approval}=await a.preview({...desktopSpec,maxRepairs:1})
    assert.equal((await a.send('run',approval)).code,'NO_CHANGE')
    assert.deepEqual(JSON.parse(a.calls[2].prompt.split('\n').at(-1)).feedback,
      ['实现文件未通过语法检查',expected])
    await a.unchanged()
  }
})

test('030 desktop script v1 linked allocation and directory both prevent reissue',requiresSandbox,async()=>{
  const broken='function f(){return {a:{b:1};}'
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:{files:{[game]:broken}},{id:desktopId})
  const config={...desktopSpec,maxRepairs:1}
  const first=await a.preview(config)
  const path=desktopOrder(a,first.approval)
  const {stamp,spec}=JSON.parse(await readFile(join(path,'preview.json')))
  assert.equal(spec.desktopOutput,'write-only-v2')
  spec.desktopOutput='write-only-v1'
  const key=sha(JSON.stringify({stamp,spec})),old=desktopOrder(a,key)
  const marker=desktopOrder(a,'linked-'+key+'.json')
  await rm(path,{recursive:true})
  await writeFile(marker,'{}',{mode:0o600})
  assert.equal((await a.preview(config)).approval,key)
  await rm(marker)
  assert.equal((await a.preview(config)).approval,key)
  assert.equal((await a.send('run',key)).code,'NO_CHANGE')
  assert.equal(JSON.parse(await readFile(join(old,'preview.json'))).spec.desktopOutput,'write-only-v1')
  assert.match(a.calls[2].prompt,/只允许返回 write/)
  assert.doesNotMatch(a.calls[2].prompt,/右花括号|勿原样重交/)
  assert.equal((await a.preview(config)).approval,key)
  await a.unchanged()
})

test('030 desktop revision pins new boundaries and preserves old preview keys and prompts',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:phase==='IMPLEMENT'?
    {files:{[game]:gameLogic}}:{approved:false,reason:'edge case'},{id:desktopId})
  const config={...desktopSpec,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1}
  const first=await a.preview(config)
  assert.equal(first.desktopOutput,'write-only-v2')
  await assert.rejects(a.preview({...config,desktopOutput:first.desktopOutput}),{code:'SCOPE'})
  const path=desktopOrder(a,first.approval)
  const {stamp,spec}=JSON.parse(await readFile(join(path,'preview.json')))
  delete spec.desktopOutput
  const key=sha(JSON.stringify({stamp,spec})),old=desktopOrder(a,key)
  await rm(path,{recursive:true})
  await mkdir(old,{mode:0o700})
  await writeFile(join(old,'preview.json'),JSON.stringify({stamp,spec,approval:key,at:1}),{mode:0o600})
  assert.equal((await a.preview(config)).approval,key)
  assert.equal((await a.send('run',key)).code,'NO_ROUTE')
  assert.doesNotMatch(a.calls[1].prompt,/只允许返回 write/)
  const preview=await engineer({action:'preview',input:{project:desktopId,revisionOf:key}},a.fixture)
  assert.equal(preview.desktopOutput,undefined)
  assert.equal((await a.preview(config)).approval,key)
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

for(const kind of ['FROZEN_TEST','COUNTER_PATTERN'])test('030 desktop revision scope audit '+kind+' verifies the inherited proof without replay',requiresSandbox,async()=>{
  const alias='function frame(){let generation=0; generation++; const token = generation; return token !== generation}'
  const extra=kind==='FROZEN_TEST'?{[game]:gameLogic+'//new',[frozen]:gameTest}:{[game]:gameLogic+alias}
  const a=await setup(({phase,attempt})=>phase==='TEST'?{content:gameTest}:phase==='IMPLEMENT'?
    {files:attempt===1?{[game]:gameLogic}:extra}:{approved:false,reason:'check focus'},{id:desktopId})
  const {approval}=await a.preview({...desktopSpec,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1})
  assert.equal((await a.send('run',approval)).code,'NO_ROUTE')
  const {approval:child}=await engineer({action:'preview',input:{project:desktopId,revisionOf:approval}},a.fixture)
  const outcome=await a.send('run',child)
  assert.equal(outcome.code,'SCOPE')
  assert.match(a.calls.at(-1).prompt,/只允许返回 write/)
  const folder=desktopOrder(a,child),state=join(folder,'state.json'),raw=await readFile(state)
  const list=await readdir(folder)
  const result=await a.send('auditReceipts',child)
  assert.deepEqual(result.scopeIssue,{issue:kind})
  assert.deepEqual([result.readOnly,result.authorized,result.executed,result.accepted],[true,false,false,false])
  assert.equal(result.calls[0].meter,'VERIFIED')
  assert.doesNotMatch(JSON.stringify(result),/check focus|desktop|\.js|generation|one point/)
  assert.deepEqual(await readFile(state),raw)
  assert.deepEqual(await readdir(folder),list)
  await writeFile(join(desktopOrder(a,approval),'review-4.txt'),'{}')
  assert.deepEqual((await a.send('auditReceipts',child)).scopeIssue,{issue:'UNPROVEN'})
  await assert.rejects(a.send('accept',child))
  assert.equal(a.calls.length,4)
  await a.unchanged()
})

test('030 desktop revision stops on failed tests and cannot spawn a new child',requiresSandbox,async()=>{
  const a=await setup(({phase,attempt})=>phase==='TEST'?{content:gameTest}:phase==='IMPLEMENT'?
    {files:{[game]:attempt===1?gameLogic:gameLogic.replace('n+1','n-1')}}:
    {approved:false,reason:'must handle edges'},{id:desktopId})
  const {approval}=await a.preview({...desktopSpec,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1})
  await a.send('run',approval)
  const revise=revisionOf=>engineer({action:'preview',input:{project:desktopId,revisionOf}},a.fixture)
  const {approval:child}=await revise(approval)
  const result=await a.send('run',child)
  assert.equal(result.code,'REPAIR_LIMIT')
  assert.deepEqual(result.steps.map(s=>s.phase),['implement','tests'])
  assert.equal((await revise(approval)).approval,child)
  await assert.rejects(revise(child))
  await assert.rejects(a.send('accept',child))
  await assert.rejects(a.send('resume',child))
  assert.equal(a.calls.length,4)
  await a.unchanged()
})

test('030 archived desktop observation binds the failed response and cannot replay twice',requiresBrowser,async()=>{
  const page='<meta charset="UTF-8"><link rel="stylesheet" href="./style.css">'+
    '<button id="play">Play</button><span id="score">0</span><script src="./game.js"></script>'
  const script=gameLogic+"if(typeof document!=='undefined'){const s=document.getElementById('score');"+
    "document.getElementById('play').addEventListener('click',()=>{s.textContent=step(+s.textContent)})}"
  const code=script+'\nlet epoch=0; function reset(){epoch++; const token = epoch; return () => token !== epoch}'
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:gameTest}
    if(phase==='REVIEW')return {approved:false,reason:'Recheck frame ownership'}
    return {files:attempt===1?{[game]:script,[html]:page,[css]:'body{color:#111}'}:{[game]:code}}
  },{id:desktopId})
  const {approval}=await a.preview({...desktopPage,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1})
  assert.equal((await a.send('run',approval)).code,'NO_ROUTE')
  const {approval:child}=await engineer({action:'preview',input:{project:desktopId,revisionOf:approval}},a.fixture)
  assert.equal((await a.send('run',child)).code,'SCOPE')
  const dir=desktopOrder(a,child),raw=await readFile(join(dir,'state.json'))
  const output=join(dir,'implement-1.txt'),reply=await readFile(output)
  const input={once:true,receipt:sha(reply),tests:1,steps:2}
  const run=(overrides={})=>engineer({action:'probeDesktop',approval:child,input:{...input,...overrides}},a.fixture)
  for(const bad of [{once:false},{receipt:'1'.repeat(64)},{steps:1},{tests:2},{other:true}])
    await assert.rejects(run(bad))
  await writeFile(output,'{}')
  await assert.rejects(run())
  await writeFile(output,reply)
  const result=await run()
  assert.deepEqual(result,{status:'observed',consumed:true,authorized:false,accepted:false,
    modelCalls:0,archived:true,interactive:true,uiStarted:true,tests:1,failures:0,views:2,stepsPerView:2})
  await assert.rejects(run(),{code:'PROBE_USED'})
  await assert.rejects(a.send('accept',child))
  assert.equal((await a.send('status',child)).code,'SCOPE')
  assert.deepEqual(await readFile(join(dir,'state.json')),raw)
  assert.deepEqual(await readFile(output),reply)
  assert.equal(a.calls.length,4)
  await a.unchanged()
})

test('030 desktop revision keeps the HTML, original action plan and separate UI evidence',requiresBrowser,async()=>{
  const page='<!doctype html><meta charset="UTF-8"><link rel="stylesheet" href="./style.css">'+
    '<button id="play">Play</button><span id="score">0</span><script src="./game.js"></script>'
  const script=gameLogic+"if(typeof document!=='undefined'){const s=document.getElementById('score');"+
    "document.getElementById('play').addEventListener('click',()=>{s.textContent=step(+s.textContent)})}"
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:gameTest}
    if(phase==='REVIEW')return {approved:attempt===2,reason:attempt===1?'Improve contrast':'Reviewed'}
    if(attempt===1)return {files:{[game]:script,[html]:page,[css]:'body{color:#999}'}}
    return {files:{[css]:'body{color:#111}'}}
  },{id:desktopId})
  const {approval}=await a.preview({...desktopPage,implementationEffort:'low',subscriptions:{kimi:2,codex:2},maxRepairs:1})
  const rejected=await a.send('run',approval)
  assert.equal(rejected.code,'NO_ROUTE',JSON.stringify(rejected))
  const {approval:child}=await engineer({action:'preview',input:{project:desktopId,revisionOf:approval}},a.fixture)
  const result=await a.send('run',child)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.deepEqual(result.steps.map(s=>s.phase),['implement','tests','ui','review','package'])
  for(const c of a.calls.slice(3))assert.deepEqual(JSON.parse(c.prompt.split('\n').at(-1)).ui,desktopUI)
  assert.equal(JSON.parse(a.calls.at(-1).prompt.split('\n').at(-1)).objection,'Improve contrast')
  assert.equal((await a.send('accept',child)).status,'accepted')
  assert.deepEqual((await desktopHandoff(a,child)).files,
    {'game.js':script,'index.html':page,'style.css':'body{color:#111}'})
  assert.equal(a.calls.length,5)
  await a.unchanged()
})

test('030 desktop browser cleanup failure blocks before review without spending a repair',requiresSandbox,async t=>{
  const spawn=childProcess.spawn
  t.mock.method(childProcess,'spawn',(exe,args,options)=>{
    if(!args?.[1]?.endsWith?.('/tools/engineering_ui.py'))return spawn(exe,args,options)
    return spawn(process.execPath,['-e','process.stdin.resume();process.stdout.write(process.argv[1])',
      JSON.stringify({code:'DEPENDENCY',stage:'BROWSER_CLOSE'})],options)
  })
  const a=await setup(({phase})=>phase==='TEST'?{content:gameTest}:
    {files:{[game]:gameLogic,[html]:'<button id="play">Play</button>',[css]:'body{color:black}'}},{id:desktopId})
  const {approval}=await a.preview(desktopPage)
  const result=await a.send('run',approval)
  assert.equal(result.status,'interrupted')
  assert.equal(result.code,'UI_ENVIRONMENT')
  assert.equal((await a.send('status',approval)).uiStage,'BROWSER_CLOSE')
  assert.equal(result.repairs,0)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT'])
  await assert.rejects(desktopHandoff(a,approval),{code:'UNACCEPTED'})
  await a.unchanged()
})

test('030 desktop rejects a pre-existing result, repairs and independently rechecks the click',requiresBrowser,async()=>{
  const markup='<!doctype html><meta charset="UTF-8"><link rel="stylesheet" href="./style.css">'+
    '<button id="play">Play</button><span id="score">0</span><script src="./game.js"></script>'
  const script=gameLogic+"if(typeof document!=='undefined'){\n"+
    "const s=document.getElementById('score');document.getElementById('play').addEventListener('click',()=>{s.textContent=step(+s.textContent)})\n}"
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:gameTest}
    if(phase==='REVIEW')return {approved:attempt===2,reason:attempt===1?'Improve contrast':'Reviewed'}
    if(attempt===1)return {files:{[game]:gameLogic,[html]:markup.replace('>0<','>1<'),[css]:'body{color:#333}'}}
    if(attempt===2)return {files:{[game]:script,[html]:markup}}
    return {files:{[css]:'body{color:#111}'}}
  },{id:desktopId})
  const {approval}=await a.preview({...desktopPage,implementationEffort:'low'})
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW','IMPLEMENT','REVIEW'])
  assert.deepEqual(result.steps.filter(s=>s.phase==='ui').map(s=>s.ok),[false,true,true])
  assert.equal(result.evidence.levels.find(l=>l.id==='L4').status,'passed')
  const feedback=i=>JSON.parse(a.calls[i].prompt.split('\n').at(-1)).feedback
  assert.match(feedback(2)[0],/交互/)
  assert.deepEqual(feedback(4),['Improve contrast'])
  for(const {prompt} of a.calls){
    assert.match(prompt,/game\.js/)
    assert.ok(!prompt.includes(scratch)&&!prompt.includes(desktopId))
    assert.doesNotMatch(prompt,/UNRELATED_SOURCE_MARKER|unrelated\.mjs|iVBORw0KGgo/)
  }
  assert.match(a.calls[0].prompt,/import game from '\.\/game\.js'/)
  assert.match(a.calls[1].prompt,/12000 字符.*48000 UTF-8 字节/)
  assert.match(a.calls[3].prompt,/拒绝伪造交互/)
  assert.equal(result.repairs,2)
  assert.equal((await a.send('accept',approval)).status,'accepted')
  assert.deepEqual((await desktopHandoff(a,approval)).files,
    {'game.js':script,'index.html':markup,'style.css':'body{color:#111}'})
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

test('024 reserved retry charges the failed call, reuses frozen tests, and permits one explicit attempt only',requiresSandbox,async()=>{
  for(const failAgain of [false,true]){
    const a=await setup(({phase,attempt})=>{
      if(phase==='TEST')return {content:checks}
      if(phase==='REVIEW')return {approved:true,reason:'checked'}
      if(attempt===1||failAgain)throw Object.assign(Error(),{code:'UNAVAILABLE',stage:'EXIT',
        journal:failAgain?'PRESENT':'ABSENT',journalHint:failAgain?'COMPLETED':'PRIVATE_VALUE'})
      return {files:{[app]:source}}
    })
    const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:2,kimi:2}})
    const failed=await a.send('run',approval)
    assert.equal(failed.status,'check_usage')
    await assert.rejects(a.send('resume',approval),{code:'STALE'})
    const next=await a.send('retryReserved',approval)
    assert.equal(next.status,failAgain?'check_usage':'needs_review',JSON.stringify(next))
    assert.equal(next.repairs,1)
    assert.equal(next.usageIncomplete,true)
    assert.equal(next.incompleteCalls,failAgain?2:1)
    assert.equal(next.steps[1].unconfirmed,true)
    assert.equal(next.steps[1].failureStage,'EXIT')
    assert.match(next.steps[1].report,failAgain?/回合标记完成，交付未核验/:/未观察到会话记录/)
    assert.equal(next.steps[1].journalHint,failAgain?'COMPLETED':undefined)
    assert.doesNotMatch(next.steps[1].report,/PRIVATE_VALUE/)
    assert.equal(next.steps[1].input,undefined)
    assert.equal(next.steps.filter(s=>s.id==='kimi').length,2)
    assert.equal(next.steps.filter(s=>s.phase==='test').length,1)
    assert.equal(a.calls[1].prompt,a.calls[2].prompt)
    await assert.rejects(a.send('retryReserved',approval),{code:'STALE'})
    if(!failAgain)assert.equal((await a.send('accept',approval)).usageIncomplete,true)
    assert.equal(a.calls.length,failAgain?3:4)
    await a.unchanged()
  }
})

test('024 local receipt inspection includes superseded failures, never executes or exposes the ticket',requiresSandbox,async()=>{
  const a=await setup(({phase})=>{
    if(phase==='TEST')return {content:checks}
    throw Object.assign(Error('PRIVATE'),{code:'UNAVAILABLE',stage:'EXIT',journal:'PRESENT',
      journalHint:'FAILED',turnFailure:'INCOMPLETE_STREAM',observed:{partialInput:19}})
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:2,kimi:2}})
  await a.send('run',approval)
  const result=await a.send('retryReserved',approval)
  assert.equal(result.incompleteCalls,2)
  assert.equal(result.steps[2].turnFailure,'INCOMPLETE_STREAM')
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  const snapshot=async()=>Promise.all((await readdir(dir)).sort().map(async name=>{
    const file=join(dir,name),info=await stat(file)
    return [name,info.mtimeMs,info.isFile()?sha(await readFile(file)):null]
  }))
  const prior=await snapshot()
  a.fixture.remote=async()=>assert.fail('network')
  a.fixture.driver=async()=>assert.fail('dispatch')
  const report=await a.send('auditReceipts',approval)
  assert.deepEqual(report.calls.map(c=>c.step),[2,3])
  assert.equal(report.readOnly,true)
  assert.ok(report.calls.every(c=>c.result==='MISSING_RECEIPT'&&c.meter==='PARTIAL'&&
    c.stage==='EXIT'&&c.journalHint==='FAILED'&&c.turnFailure==='INCOMPLETE_STREAM'))
  assert.doesNotMatch(JSON.stringify(report),/PRIVATE|demo|approval|increment|src|\.json|\.md|[a-f0-9]{40}/)
  assert.deepEqual(await snapshot(),prior)
  // The owner CLI must reach the same read-only check without Git bootstrap,
  // a model, an existing login, or an available remote.
  const owner=join(await mkdtemp(join(scratch,'owner-')),'home')
  const lab=join(owner,'.maoe-labs','demo'),controller=await realpath('.')
  const master=join(owner,'.maoe-independent'),accounts=join(master,'accounts')
  const registration=JSON.parse(await readFile(join(a.record,'project.json')))
  const {identity}=registration
  const marker={id:'demo',controller,identity,port:23456}
  for(const path of [accounts,join(master,'intake','projects'),join(lab,'tool','.git')])
    await mkdir(path,{mode:0o700,recursive:true})
  await cp(a.home,join(lab,'home'),{recursive:true})
  await cp(a.record,join(master,'intake','projects','demo'),{recursive:true})
  await writeFile(join(lab,'home','.maoe-independent','intake','projects','demo','project.json'),
    JSON.stringify({...registration,references:[]}))
  await writeFile(join(lab,'binding.json'),JSON.stringify({...marker,branch:'lab/'+'a'.repeat(16)}),{mode:0o600})
  await writeFile(join(accounts,'demo.json'),JSON.stringify(marker),{mode:0o600})
  const runCLI=()=>spawnSync(python,['-IB','tools/lab.py','engineer','demo','--audit-receipts',approval],{
    encoding:'utf8',timeout:10000,env:{HOME:owner,PATH:'/usr/bin:/bin'}})
  const cli=runCLI()
  assert.equal(cli.status,0,cli.stdout+cli.stderr)
  assert.deepEqual(JSON.parse(cli.stdout),report)
  await rm(join(accounts,'demo.json'))
  assert.notEqual(runCLI().status,0)
  const prefix=join(dir,'implement-3')
  await writeFile(prefix+'.txt','PRIVATE',{mode:0o600})
  assert.equal((await a.send('auditReceipts',approval)).calls[1].result,'OUTPUT_ONLY')
  await writeFile(prefix+'.receipt.json','{}',{mode:0o600})
  assert.equal((await a.send('auditReceipts',approval)).calls[1].result,'CONFLICT')
  const f=join(dir,'state.json'),state=JSON.parse(await readFile(f,'utf8'))
  state.pending.node='../other'
  await writeFile(f,JSON.stringify(state))
  await assert.rejects(a.send('auditReceipts',approval),{code:'STORAGE'})
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('024 local receipt inspection rechecks pending durable bytes and refuses stale or edited receipts',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:phase==='IMPLEMENT'?{files:{[app]:source}}:{approved:true,reason:'ok'})
  const {approval}=await a.preview({files:[app],ui:undefined})
  assert.equal((await a.send('run',approval)).status,'needs_review')
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  const prefix=join(dir,'implement-2'),file=prefix+'.receipt.json'
  const receipt=JSON.parse(await readFile(file,'utf8'))
  const audit=async()=> (await a.send('auditReceipts',approval)).calls[0]
  assert.deepEqual(await audit(),{step:2,phase:'implement',result:'RECORDED',meter:'VERIFIED'})
  for(const change of [{actual:'other'},{node:'implement-3'},{harness:'wrong'},{input:1.5},{output:0},{input:75},{hash:'0'.repeat(64)}]){
    await writeFile(file,JSON.stringify({...receipt,...change}))
    assert.equal((await audit()).result,'INVALID_RECEIPT')
  }
  await writeFile(file,JSON.stringify(receipt))
  const filename=join(dir,'state.json'),state=JSON.parse(await readFile(filename,'utf8'))
  const frame=JSON.stringify({[spec]:checks})
  const pending={phase:'implement',node:'implement-2',id:'kimi',ok:false}
  const interrupted={...state,steps:[state.steps[0],pending],frame:sha(frame),pending,phase:'implement',feedback:undefined,status:'interrupted'}
  assert.ok(existsSync(join(dir,interrupted.frame+'.files.json')))
  await writeFile(filename,JSON.stringify({...interrupted,status:'running',pid:process.pid}))
  await assert.rejects(a.send('auditReceipts',approval),{code:'BUSY'})
  await writeFile(filename,JSON.stringify(interrupted))
  assert.equal((await audit()).result,'VERIFIED_PENDING')
  const task=prefix+'.task.md'
  await writeFile(task,'PRIVATE')
  assert.equal((await audit()).result,'INVALID_RECEIPT')
  const old=a.calls.length
  assert.notEqual((await a.send('resume',approval)).status,'needs_review')
  assert.equal(a.calls.length,old)
  await a.unchanged()
})

test('024 owner audits traverse lab CLI without Git setup, writes, or cloud admission',requiresSandbox,async()=>{
  const a=await setup(({phase,attempt})=>phase==='TEST'?{content:checks}:
    {files:{[app]:attempt===1?'export const increment = (':wrong}})
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1})
  const failed=await a.send('run',approval)
  assert.equal(failed.code,'REPAIR_LIMIT')
  const controller=await realpath(new URL('..',import.meta.url))
  const owner=await mkdtemp(join(scratch,'owner-')),main=join(owner,'.maoe-independent')
  const folder=join(owner,'.maoe-labs','demo'),home=join(folder,'home')
  const registry=join(main,'intake','projects','demo'),accounts=join(main,'accounts')
  for(const path of [registry,accounts,join(folder,'tool','.git'),join(home,'tmp')])
    await mkdir(path,{mode:0o700,recursive:true})
  const project={...JSON.parse(await readFile(join(a.record,'project.json'))),references:[]}
  const link={controller,identity:project.identity,id:'demo',port:20001}
  const save=(file,value)=>writeFile(file,JSON.stringify(value),{mode:0o600})
  await save(join(a.record,'project.json'),project)
  await save(join(registry,'project.json'),project)
  await save(join(folder,'binding.json'),{...link,branch:'lab/'+'a'.repeat(16)})
  await save(join(accounts,'demo.json'),link)
  await cp(join(a.home,'.maoe-independent'),join(home,'.maoe-independent'),{recursive:true})
  const run=(flag,input='',expected=0)=>{
    const p=spawnSync('/usr/bin/python3',['-IB','tools/lab.py','engineer','demo',flag,approval],
      {cwd:controller,env:{HOME:owner,PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:''},input,encoding:'utf8',timeout:30000})
    assert.equal(p.status,expected,p.stdout+p.stderr)
    return JSON.parse(p.stdout)
  }
  const baseline=run('--audit-baseline')
  assert.equal(baseline.match,true)
  assert.equal(baseline.remoteChecked,false)
  assert.equal(existsSync(join(main,'project-locks')),false)
  const drift=run('--audit-drift',sha('prior')+'\n')
  assert.equal(drift.drift.evidence,'IDENTICAL')
  assert.equal(drift.authorized,false)
  const refusal=run('--plan-continuation','',2)
  assert.equal(refusal.reason,'INELIGIBLE')
  assert.equal(refusal.readOnly,true)
  assert.equal(run('--continue-once','{}',1).code,'INPUT')
  assert.equal(existsSync(join(main,'project-locks')),false)
  const check=run('--audit-failures')
  assert.equal(check.accepted,false)
  assert.deepEqual(check.attempts.map(x=>x.kind),['TARGET_SYNTAX','ASSERTION'])
  assert.deepEqual(await readdir(join(home,'tmp')),[])
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('024 failure audit replays both authenticated versions offline, without mutable inputs or payloads',requiresSandbox,async()=>{
  const file='src/sample.ts'
  const frozen=checks.replace('./app.mjs','./sample.ts')+
    "test('PRIVATE_TITLE',()=>assert.equal(increment(4),5))\n"
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:frozen}
    assert.equal(phase,'IMPLEMENT')
    return {files:{[file]:attempt===1?
      "export function increment(n:number){if(n===4)throw new RangeError('PRIVATE_FAILURE');return n}":
      "export function increment(n:number){return n===4 ? n : n+1}"}}
  })
  const {approval}=await a.preview({files:[file],ui:undefined,maxRepairs:1,implementationEffort:'low'})
  const inspect=()=>a.send('auditFailures',approval)
  await assert.rejects(inspect(),{code:'STALE'})
  const failed=await a.send('run',approval)
  assert.equal(failed.code,'REPAIR_LIMIT')
  assert.deepEqual(failed.steps.map(s=>s.phase),['test','implement','tests','implement','tests'])
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  a.fixture.remote=async()=>assert.fail('offline only')
  const snapshot=async()=>Promise.all((await readdir(dir)).sort().map(async name=>
    [name,sha(await readFile(join(dir,name))),(await stat(join(dir,name))).mtimeMs]))
  const before=await snapshot()
  await rm(a.root,{recursive:true})
  const out=await inspect()
  assert.equal(out.readOnly,true)
  assert.equal(out.status,'checked')
  assert.equal(out.accepted,false)
  assert.deepEqual(out.attempts.map(r=>[r.step,r.kind,r.tests,r.loaded]),[[2,'MIXED',2,true],[4,'ASSERTION',2,true]])
  assert.deepEqual(out.attempts[0].failures,[{index:1,line:4,type:'strictEqual'},{index:2,line:5,type:'RANGE_ERROR'}])
  assert.deepEqual(out.attempts[1].failures,[{index:2,line:5,type:'strictEqual'}])
  assert.doesNotMatch(JSON.stringify(out),/PRIVATE|fixture|\.ts|increment|actual|expected|demo|sample|diagnostic|prompt/)
  assert.deepEqual(await snapshot(),before)
  assert.equal(a.calls.length,3)
  assert.equal(failed.steps[2].diagnostic?.kind,'MIXED')
  // Old transactions had only a generic report label and no diagnostic field.
  const state=JSON.parse(await readFile(join(dir,'state.json')))
  for(const step of state.steps)delete step.diagnostic
  await writeFile(join(dir,'state.json'),JSON.stringify(state))
  assert.deepEqual(await inspect(),out)
  for(const name of ['test-1.txt','implement-2.task.md','implement-4.txt','failure-0.json',state.frame+'.files.json']){
    const path=join(dir,name),bytes=await readFile(path)
    await writeFile(path,'{}')
    await assert.rejects(inspect(),e=>['RECHECK','CHANGED'].includes(e.code),name)
    await writeFile(path,bytes)
  }
  assert.equal(a.calls.length,3)
})

test('024 drift audit only attributes an exact approved snapshot or a proven single-document difference',requiresSandbox,async()=>{
  const a=await setup(),dir=join(a.root,'src')
  const name=join(dir,'DESIGN.md'),secret='PRIVATE_OLD_TEXT'
  await writeFile(name,secret)
  const {projectProof}=await import('./project-proof.mjs')
  const profile=JSON.parse(await readFile(join(a.record,'project.json')))
  const proof=await projectProof(profile)
  const {approval}=await a.preview({files:[app],ui:undefined})
  const store=join(a.home,'.maoe-independent','engineering',approval)
  const before=await readFile(join(store,'preview.json'))
  const inspect=input=>engineer({action:'auditDrift',input,approval},a.fixture)
  a.fixture.remote=async()=>assert.fail('must never query a remote')
  await writeFile(name,'PRIVATE_NEW_TEXT')
  for(const invalid of ['../DESIGN.md',{},[sha(secret)],'x'.repeat(64)])await assert.rejects(inspect(invalid),{code:'INPUT'})
  assert.equal((await inspect()).drift.evidence,'UNPROVEN')
  assert.equal((await inspect(sha('not the document'))).drift.evidence,'UNPROVEN')
  const found=await inspect(sha(secret))
  assert.equal(found.match,false)
  assert.equal(found.authorized,false)
  assert.equal(found.drift.evidence,'DOCUMENT_HASH')
  assert.deepEqual(found.drift.changes,{added:{},removed:{},changed:{DESIGN:1}})
  assert.doesNotMatch(JSON.stringify(found),/\.md|PRIVATE|src|[0-9a-f]{32}|demo|approval|fixture-/)
  await writeFile(join(dir,'extra.js'),'const x=2')
  assert.equal((await inspect(sha(secret))).drift.evidence,'UNPROVEN')
  await rm(join(dir,'unrelated.mjs'))
  assert.equal((await inspect(sha(secret))).drift.evidence,'UNPROVEN')
  const versions=join(a.record,'versions'),path=join(versions,proof.version+'.json')
  await mkdir(versions,{mode:0o700})
  const save=v=>writeFile(path,JSON.stringify(v),{mode:0o600})
  await save(proof)
  const exact=await inspect()
  assert.equal(exact.drift.evidence,'SNAPSHOT')
  assert.deepEqual(exact.drift.changes,{added:{SOURCE:1},removed:{SOURCE:1},changed:{DESIGN:1}})
  await save({...proof,files:[]})
  await assert.rejects(inspect(sha(secret)),{code:'STALE'})
  await save(proof)
  let reads=0
  a.fixture.context=async()=>{if(++reads===2)await writeFile(name,'MOVED_AGAIN');return a.binding}
  await assert.rejects(inspect(),{code:'CHANGED'})
  assert.equal(a.calls.length,0)
  assert.deepEqual(await readdir(store),['preview.json'])
  assert.deepEqual(await readFile(join(store,'preview.json')),before)
})

test('024 baseline audit checks only bound inputs, without creating locks or a remote request',requiresSandbox,async()=>{
  const a=await setup()
  const {approval}=await a.preview({files:[app],ui:undefined})
  const root=join(a.home,'.maoe-independent'),store=join(root,'engineering')
  a.fixture.remote=async()=>assert.fail('offline only')
  const inspect=()=>a.send('auditBaseline',approval)
  const original=await inspect()
  assert.equal(original.match,true)
  assert.equal(original.readOnly,true)
  assert.equal(original.remoteChecked,false)
  assert.equal(original.outsideChecked,false)
  assert.deepEqual(original.activity,{slot:'ABSENT',project:'ABSENT',marker:'ABSENT'})
  assert.equal(existsSync(join(root,'project-locks')),false)
  assert.deepEqual(await readdir(store),[approval])
  await a.unchanged()
  await mkdir(join(a.root,'notes'))
  await writeFile(join(a.root,'notes','README.md'),'UNBOUND_MARKER')
  assert.deepEqual(await inspect(),original)
  await writeFile(join(a.root,'src','HANDOFF.md'),'BOUND_MARKER')
  const changed=await inspect()
  assert.equal(changed.match,false)
  assert.equal(changed.parts.git,true)
  assert.equal(changed.parts.binding,false)
  assert.doesNotMatch(JSON.stringify(changed),/MARKER|HANDOFF|approval|demo|fixture-/)
  await rm(join(a.root,'src','HANDOFF.md'))
  const {projectLock,namedLock}=await import('./project-lock.mjs')
  const {identity}=JSON.parse(await readFile(join(a.record,'project.json')))
  const unlock=await projectLock(root,identity),release=await namedLock(store,'engineering')
  try{
    const active=join(store,'active.json')
    await writeFile(active,JSON.stringify({pid:process.pid}),{mode:0o600})
    const busy=await inspect()
    assert.equal(busy.status,'busy')
    assert.equal(busy.match,undefined)
    assert.deepEqual(busy.activity,{slot:'BUSY',project:'BUSY',marker:'LIVE'})
    await rm(active)
  }finally{await release();await unlock()}
  assert.deepEqual((await inspect()).activity,{slot:'FREE',project:'FREE',marker:'ABSENT'})
  await writeFile(join(a.root,app),'export const alreadyPresent=true')
  await assert.rejects(inspect(),e=>['CHANGED','SCOPE','EXISTS'].includes(e.code))
  assert.equal(a.calls.length,0)
})

test('024 new low implementation contracts bind effort to approval and never downgrade test or review',requiresSandbox,async()=>{
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:true,reason:'ok'}
    return {files:{[app]:attempt===1?wrong:source}}
  })
  const input={files:[app],ui:undefined,maxRepairs:1}
  const original=await a.preview(input)
  const low={...input,implementationEffort:'low'}
  for(const invalid of [false,0,'off','high',{},'max'])await assert.rejects(a.preview({...input,implementationEffort:invalid}),{code:'INPUT'})
  await assert.rejects(a.preview({...low,subscriptions:{kimi:3,codex:1}}),{code:'BUDGET'})
  const preview=await a.preview(low)
  assert.equal(preview.implementationEffort,'low')
  assert.notEqual(preview.approval,original.approval)
  assert.equal((await a.preview(input)).approval,original.approval)
  assert.equal(a.calls.length,0)
  const {approval}=preview
  const order=await a.send('run',approval)
  assert.equal(order.status,'needs_review',JSON.stringify(order))
  assert.deepEqual(order.steps.filter(s=>s.id).map(s=>[s.phase,s.id,s.effort]),
    [['test','codex',undefined],['implement','kimi','low'],['implement','kimi','low'],['review','codex',undefined]])
  assert.match(a.calls[1].prompt,/短实现/)
  assert.doesNotMatch(a.calls[1].prompt,/上次输出截断/)
  for(const s of order.steps.filter(s=>s.id)){
    const file=join(a.home,'.maoe-independent','engineering',approval,s.node+'.request.json')
    const r=JSON.parse(await readFile(file))
    assert.equal(r.effort,s.effort)
    assert.equal(r.deep,true)
  }
  assert.deepEqual((await a.send('auditReceipts',approval)).calls.map(c=>c.result),['RECORDED','RECORDED'])
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await a.unchanged()
})
test('024 new low implementation survives authorized missing receipt recovery without changing effort',requiresSandbox,async()=>{
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:true,reason:'ok'}
    if(attempt===1)throw Object.assign(Error(),{code:'UNAVAILABLE',stage:'EXIT'})
    return {files:{[app]:source}}
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,implementationEffort:'low'})
  assert.equal((await a.send('run',approval)).status,'check_usage')
  const result=await a.send('retryReserved',approval)
  assert.equal(result.status,'needs_review')
  assert.equal(a.calls[1].prompt,a.calls[2].prompt)
  assert.equal(result.steps[2].effort,'low')
  assert.equal(result.incompleteCalls,1)
})

async function cutOrder(failAgain=false,prepare){
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:true,reason:'ok'}
    if(attempt===1||failAgain)throw Object.assign(Error(),{code:'LIMIT',stage:'RECEIPT',
      journal:'PRESENT',journalHint:'TRUNCATED',observed:{partialInput:37,partialOutput:16384}})
    return {files:{[app]:source}}
  })
  if(prepare)await prepare(a)
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,timeoutMs:1200000,subscriptions:{codex:3,kimi:3}})
  const prior=await a.send('run',approval)
  assert.equal(prior.code,'LIMIT')
  const retry=more=>engineer({action:'retryReserved',approval,shortRepair:true,...more},a.fixture)
  return {a,approval,prior,retry,dir:join(a.home,'.maoe-independent','engineering',approval)}
}
test('025 old truncated order only continues once after an exact local plan and fresh remote verification',requiresSandbox,async t=>{
  const path=a=>join(a.root,'src','DESIGN.md')
  const {a,approval,prior,dir}=await cutOrder(false,a=>writeFile(path(a),'original'))
  const now=Date.now.bind(Date)
  t.mock.method(Date,'now',()=>now()+3600000)
  await rm(join(dir,'approved-index.json'))
  const snapshot=async()=>Promise.all((await readdir(dir)).sort().map(async f=>[f,sha(await readFile(join(dir,f)))]))
  const before=await snapshot()
  await writeFile(path(a),'moved links')
  const remote=a.fixture.remote
  a.fixture.remote=()=>assert.fail('preview must not go online')
  const previous=sha('original')
  const plan=()=>engineer({action:'planContinuation',approval,input:previous},a.fixture)
  assert.equal((await a.send('planContinuation',approval)).reason,'NO_PROOF')
  const proposal=await plan()
  assert.equal(proposal.status,'confirm_required')
  assert.equal(proposal.authorized,false)
  assert.equal(proposal.creditMs,900000)
  assert.equal(proposal.operation,'retryTruncatedAfterWait')
  assert.equal(proposal.evidence,'DOCUMENT_HASH')
  assert.doesNotMatch(JSON.stringify(proposal),/moved links|original|DESIGN.md|increment|src\//)
  assert.deepEqual(await snapshot(),before)
  assert.equal(a.calls.length,2)
  const input={confirm:proposal.seal,previous,operation:proposal.operation}
  const run=(overrides={})=>engineer({action:'continueOnce',approval,input:{...input,...overrides}},a.fixture)
  a.fixture.remote=remote
  await assert.rejects(run({operation:'retryTruncated'}))
  await assert.rejects(run({confirm:'0'.repeat(64)}))
  await assert.rejects(run({previous:'0'.repeat(64)}))
  await writeFile(path(a),'changed once more')
  await assert.rejects(run())
  await writeFile(path(a),'moved links')
  a.fixture.remote=async()=>({...await remote(),repository:99})
  await assert.rejects(run())
  a.fixture.remote=remote
  assert.equal(a.calls.length,2)
  assert.deepEqual(await snapshot(),before)
  const result=await run()
  assert.equal(result.status,'needs_review')
  assert.equal(result.approval,approval)
  assert.equal(result.continuation.seal,proposal.seal)
  assert.equal(result.repairs,1)
  assert.equal(result.steps[0].hash,prior.steps[0].hash)
  assert.equal(result.steps[1].output,16384)
  assert.equal(result.incompleteCalls,1)
  assert.equal(result.reservedRetry.creditMs,900000)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
  const audit=await a.send('auditBaseline',approval)
  assert.equal(audit.match,false)
  assert.equal(audit.continuedMatch,true)
  assert.equal(audit.authorized,false)
  const statePath=join(dir,'state.json'),saved=await readFile(statePath)
  const completed=JSON.parse(saved)
  const prefix=completed.steps.slice(0,4)
  const review={...completed,status:'interrupted',phase:'review',steps:prefix,bundle:undefined}
  for(const tampered of [{...review,phase:'test'},{...review,feedback:['EXTRA']}]){
    await writeFile(statePath,JSON.stringify(tampered))
    await assert.rejects(a.send('resume',approval),{code:'RECHECK'})
  }
  const archived=JSON.parse(await readFile(join(dir,'continuation-'+proposal.seal+'.json')))
  const target=join(dir,'..','linked-'+archived.link.to+'.json')
  const marker=await readFile(target)
  const missing=join(dir,'implement-3.request.json')
  // A pre-existing target claim must not be reconstructed on behalf of a
  // grant already on disk, even if request evidence is no longer present.
  const held=[]
  for(const name of [target,missing,...['receipt.json','task.md','txt'].map(s=>join(dir,'implement-3.'+s)),
    ...['request.json','receipt.json','task.md','txt'].map(s=>join(dir,'review-5.'+s))]){
    held.push([name,await readFile(name)])
    await rm(name)
  }
  await writeFile(statePath,JSON.stringify(archived.original))
  assert.equal((await plan()).reason,'INELIGIBLE')
  assert.equal(existsSync(target),false)
  for(const [name,data] of held)await writeFile(name,data,{mode:0o600})
  assert.deepEqual(await readFile(target),marker)
  await writeFile(statePath,saved)
  const altered=JSON.parse(saved)
  altered.steps[1].output--
  await writeFile(statePath,JSON.stringify(altered))
  await assert.rejects(a.send('accept',approval),{code:'RECHECK'})
  await writeFile(statePath,saved)
  await writeFile(path(a),'moved again')
  assert.equal((await a.send('auditBaseline',approval)).continuedMatch,false)
  await assert.rejects(a.send('accept',approval),{code:'CHANGED'})
  await writeFile(path(a),'moved links')
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await assert.rejects(run())
  const next=await a.preview({files:[app],ui:undefined,maxRepairs:1,timeoutMs:1200000,subscriptions:{codex:3,kimi:3}})
  await assert.rejects(a.send('run',next.approval),{code:'LINKED_ORDER'})
  assert.equal(a.calls.length,4)
})

test('025 stored index detects unsafe drift, stop, damaged evidence and insufficient verification',requiresSandbox,async()=>{
  const {a,approval,dir}=await cutOrder(false,a=>writeFile(join(a.root,'src','DESIGN.md'),'old'))
  const plan=()=>a.send('planContinuation',approval)
  assert.equal((await plan()).reason,'UNCHANGED')
  await writeFile(join(a.root,'src','DESIGN.md'),'layout')
  assert.equal((await plan()).evidence,'ORDER')
  for(const [path,reason] of [['lib.mjs','REPLAN'],['app.png','REBUILD'],['AGENTS.md','PERMISSIONS']]){
    const p=join(a.root,'src',path)
    await writeFile(p,'extra')
    assert.equal((await plan()).reason,reason)
    await rm(p)
  }
  const p=join(dir,'test-1.txt'),body=await readFile(p)
  await writeFile(p,'{}')
  await assert.rejects(plan(),{code:'RECHECK'})
  await writeFile(p,body)
  await writeFile(join(dir,'stop.json'),'{}',{mode:0o600})
  assert.equal((await plan()).reason,'STOPPED')
  assert.equal(a.calls.length,2)
})

test('025 continuation retains an unknown debit and rejects stale reservations and interrupted frame substitutions',requiresSandbox,async()=>{
  let cut=false
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:true,reason:'checked'}
    if(attempt===1)throw Object.assign(Error(),{code:'UNAVAILABLE',stage:'EXIT',journal:'PRESENT'})
    cut=true
    return {files:{[app]:source}}
  })
  const context=a.fixture.context
  a.fixture.context=async()=>{
    if(cut){cut=false;throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})}
    return context()
  }
  const doc=join(a.root,'src','HANDOFF.md')
  await writeFile(doc,'before')
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,timeoutMs:600000,subscriptions:{codex:2,kimi:2}})
  assert.equal((await a.send('run',approval)).status,'check_usage')
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  const plan=()=>a.send('planContinuation',approval)
  await writeFile(doc,'after')
  const request=join(dir,'implement-2.task.md'),prev=await readFile(request)
  await writeFile(request,'changed')
  await assert.rejects(plan(),{code:'RECHECK'})
  await writeFile(request,prev)
  const conflict=join(dir,'implement-3.receipt.json')
  await writeFile(conflict,'{}',{mode:0o600})
  await assert.rejects(plan(),{code:'CHECK_USAGE'})
  await rm(conflict)
  const {operation,seal}=await plan()
  assert.equal(operation,'retryReserved')
  const send=()=>engineer({action:'continueOnce',approval,input:{operation,confirm:seal}},a.fixture)
  const result=await send()
  assert.equal(result.status,'interrupted')
  const path=join(dir,'state.json'),saved=await readFile(path)
  const state=JSON.parse(saved)
  await writeFile(path,JSON.stringify({...state,frame:sha('{}')}))
  await assert.rejects(a.send('resume',approval),{code:'RECHECK'})
  await writeFile(path,saved)
  const next=await a.send('resume',approval)
  assert.equal(next.status,'needs_review')
  assert.equal(next.incompleteCalls,1)
  await assert.rejects(send(),{code:'STALE'})
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
})

test('025 an explicitly selected read-only document informs the model without entering the delivery',requiresSandbox,async()=>{
  const a=await setup(({phase})=>phase==='TEST'?{content:checks}:phase==='IMPLEMENT'?
    {files:{[app]:source}}:{approved:true,reason:'checked'},{include:['src','docs']})
  const path=join(a.record,'project.json')
  const profile=JSON.parse(await readFile(path))
  await writeFile(path,JSON.stringify({...profile,documentIndex:{version:1,references:[]}}))
  await mkdir(join(a.root,'docs'))
  await writeFile(join(a.root,'docs','HANDOFF.md'),'context marker')
  const {approval}=await a.preview({sourceMode:'scoped',files:[app],ui:undefined,context:['docs/HANDOFF.md']})
  const result=await a.send('run',approval)
  assert.equal(result.status,'needs_review',result.code)
  assert.ok(a.calls.every(c=>c.prompt.includes('context marker')))
  const manifest=JSON.parse(await readFile(join(result.folder,'manifest.json')))
  assert.deepEqual(manifest.files.map(f=>f.path).sort(),[app,spec].sort())
  assert.equal((await a.send('accept',approval)).status,'accepted')
})

test('025 unchanged skip counts never prove a documents-only change',requiresSandbox,async()=>{
  const path=a=>join(a.root,'src','README.md')
  const {a,approval}=await cutOrder(false,async a=>{
    await writeFile(path(a),'before')
    const {symlink}=await import('node:fs/promises')
    await symlink('README.md',join(a.root,'src','alias.mjs'))
  })
  await writeFile(path(a),'after')
  assert.equal((await a.send('planContinuation',approval)).reason,'NO_PROOF')
  assert.equal(a.calls.length,2)
})

test('025 actual owner CLI on an older order reconstructs a single document without writes or network',requiresSandbox,async()=>{
  const path=a=>join(a.root,'src','DESIGN.md')
  const {a,approval,dir}=await cutOrder(false,a=>writeFile(path(a),'old'))
  await rm(join(dir,'approved-index.json'))
  await writeFile(path(a),'new')
  const controller=await realpath(new URL('..',import.meta.url))
  const owner=await mkdtemp(join(scratch,'owner-')),main=join(owner,'.maoe-independent')
  const folder=join(owner,'.maoe-labs','demo'),home=join(folder,'home')
  const registry=join(main,'intake','projects','demo'),accounts=join(main,'accounts')
  for(const path of [registry,accounts,join(folder,'tool','.git'),join(home,'tmp')])
    await mkdir(path,{mode:0o700,recursive:true})
  const project={...JSON.parse(await readFile(join(a.record,'project.json'))),references:[]}
  const link={controller,identity:project.identity,id:'demo',port:20001}
  const save=(file,value)=>writeFile(file,JSON.stringify(value),{mode:0o600})
  await save(join(a.record,'project.json'),project)
  await save(join(registry,'project.json'),project)
  await save(join(folder,'binding.json'),{...link,branch:'lab/'+'a'.repeat(16)})
  await save(join(accounts,'demo.json'),link)
  await cp(join(a.home,'.maoe-independent'),join(home,'.maoe-independent'),{recursive:true})
  const approved=join(home,'.maoe-independent','engineering',approval)
  const snapshot=async()=>Promise.all((await readdir(approved)).sort().map(async f=>[f,sha(await readFile(join(approved,f)))]))
  const before=await snapshot()
  for(const [input,code] of [['',2],[sha('old')+'\n',0],['fake',1]]){
    const cli=spawnSync('/usr/bin/python3',['-IB','tools/lab.py','engineer','demo','--plan-continuation',approval],
      {cwd:controller,env:{HOME:owner,PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:''},input,encoding:'utf8',timeout:30000})
    assert.equal(cli.status,code,cli.stdout+cli.stderr)
    const r=JSON.parse(cli.stdout)
    if(code===1)assert.equal(r.code,'INPUT')
    else{
      assert.equal(r.readOnly,true)
      assert.equal(r.authorized,false)
      assert.equal(r.remoteChecked,false)
      assert.equal(r.status,code?'blocked':'confirm_required')
      if(code===0)assert.deepEqual(r.changes,{added:{},removed:{},changed:{DESIGN:1}})
      assert.doesNotMatch(cli.stdout,/PRIVATE|increment|input|output|\.md|src\/|"old"|"new"/)
    }
  }
  assert.deepEqual(before,await snapshot())
  assert.equal(existsSync(join(main,'project-locks')),false)
  assert.equal(a.calls.length,2)
})

test('024 short repair binds a real output ceiling, frozen tests, low effort and one independent review',requiresSandbox,async()=>{
  const {a,approval,prior,retry,dir}=await cutOrder()
  await assert.rejects(a.send('retryReserved',approval),{code:'CHECK_USAGE'})
  await assert.rejects(retry({creditWait:true}),{code:'BUDGET'})
  await assert.rejects(retry({extraRepair:true}),{code:'CHECK_USAGE'})
  const name=join(dir,'implement-2.failure.json')
  const original=JSON.parse(await readFile(name,'utf8'))
  for(const patch of [{output:8192},{stage:'STREAM'},{journalHint:'FAILED'},{input:99},{turnFailure:'OVERLOADED'}]){
    await writeFile(name,JSON.stringify({...original,...patch}))
    await assert.rejects(retry(),{code:'CHECK_USAGE'})
  }
  await writeFile(name,JSON.stringify(original))
  const task=join(dir,'implement-2.task.md')
  await writeFile(task,'modified')
  await assert.rejects(retry(),{code:'RECHECK'})
  await writeFile(task,a.calls[1].prompt)
  assert.equal(a.calls.length,2)
  const result=await retry()
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.equal(result.repairs,1)
  assert.equal(result.reservedRetry.shortRepair,true)
  assert.equal(result.reservedRetry.creditMs,undefined)
  assert.equal(result.steps[0].hash,prior.steps[0].hash)
  assert.equal(result.steps[1].output,16384)
  assert.equal(result.steps[1].unconfirmed,true)
  assert.equal(result.incompleteCalls,1)
  assert.equal(result.steps[2].effort,'low')
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
  assert.notEqual(a.calls[2].model,a.calls[3].model)
  assert.match(a.calls[2].prompt,/短实现/)
  assert.equal(a.calls[1].prompt.split('\n').at(-1),a.calls[2].prompt.split('\n').at(-1))
  const req=JSON.parse(await readFile(join(dir,'implement-3.request.json'),'utf8'))
  assert.equal(req.effort,'low')
  assert.equal(req.deep,true)
  assert.equal(JSON.parse(await readFile(join(dir,'review-5.request.json'),'utf8')).effort,undefined)
  assert.equal((await a.send('auditReceipts',approval)).calls[1].result,'RECORDED')
  await assert.rejects(retry(),{code:'STALE'})
  await a.unchanged()
})
test('024 short repair when expired needs a separate wait grant and a second truncation freezes',requiresSandbox,async t=>{
  const {a,retry}=await cutOrder(true)
  const now=Date.now.bind(Date)
  t.mock.method(Date,'now',()=>now()+3600000)
  await assert.rejects(retry(),{code:'BUDGET'})
  const result=await retry({creditWait:true})
  assert.equal(result.reservedRetry.creditMs,900000)
  assert.equal(result.status,'check_usage')
  assert.equal(result.incompleteCalls,2)
  assert.equal(result.steps[2].output,16384)
  await assert.rejects(retry({creditWait:true}),{code:'STALE'})
  assert.equal(a.calls.length,3)
})

test('024 a leap past the absolute deadline cancels in-flight work and freezes unresolved usage',requiresSandbox,async t=>{
  const real=Date.now.bind(Date)
  let leap=0,cancelled=false
  t.mock.method(Date,'now',()=>real()+leap)
  const a=await setup(async({phase,signal})=>{
    if(phase==='TEST')return {content:checks}
    assert.equal(phase,'IMPLEMENT')
    leap=90*60*1000
    await new Promise(resolve=>{
      const timeout=setTimeout(resolve,2200)
      signal.addEventListener('abort',()=>{clearTimeout(timeout);cancelled=true;resolve()},{once:true})
    })
    throw Object.assign(Error(),{code:'UNAVAILABLE'})
  })
  const {approval}=await a.preview({files:[app],ui:undefined,timeoutMs:120000})
  const failed=await a.send('run',approval)
  assert.equal(cancelled,true)
  assert.equal(failed.code,'TIMEOUT')
  assert.equal(failed.status,'check_usage')
  assert.equal(failed.steps[0].ok,true)
  assert.equal(failed.steps[1].input,undefined)
  assert.equal((await a.send('run',approval)).status,'check_usage')
  await assert.rejects(a.send('resume',approval),{code:'STALE'})
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT'])
  await a.unchanged()
})

test('024 only an expired and unsent retry may reclaim frozen time, once, never over 15 minutes',requiresSandbox,async t=>{
  const now=Date.now.bind(Date)
  let elapsed=0
  t.mock.method(Date,'now',()=>now()+elapsed)
  for(const timeoutMs of [120000,1800000]){
    const a=await setup(({phase,attempt})=>{
      if(phase==='TEST')return {content:checks}
      if(phase==='REVIEW')return {approved:true,reason:'verified'}
      if(attempt===1)throw Object.assign(Error(),{code:'UNAVAILABLE'})
      return {files:{[app]:source}}
    })
    const {approval}=await a.preview({timeoutMs,files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:2,kimi:2}})
    const failed=await a.send('run',approval)
    assert.equal(failed.status,'check_usage')
    const recover=()=>engineer({action:'retryReserved',approval,creditWait:true},a.fixture)
    await assert.rejects(recover(),{code:'BUDGET'})
    elapsed+=timeoutMs+10000
    await assert.rejects(a.send('retryReserved',approval),{code:'BUDGET'})
    const result=await recover()
    assert.equal(result.status,'needs_review',JSON.stringify(result))
    const {creditMs,at,originalDeadline,deadline,held}=result.reservedRetry
    assert.equal(held,failed.updated)
    assert.ok(held<originalDeadline&&originalDeadline<=at)
    assert.equal(creditMs,Math.min(900000,originalDeadline-held))
    assert.equal(deadline,at+creditMs)
    assert.equal(result.steps.filter(x=>x.id==='kimi').length,2)
    assert.equal(result.usageIncomplete,true)
    await assert.rejects(recover(),{code:'STALE'})
    assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
    await a.unchanged()
  }
})

test('024 every transient check after a receipt reuses that node, even with no calls left',requiresSandbox,async()=>{
  let interrupt=false
  const a=await setup(({phase,attempt})=>{
    if(phase==='IMPLEMENT'&&attempt===1)throw Object.assign(Error(),{code:'UNAVAILABLE'})
    interrupt=true
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:true,reason:'checked'}
    return {files:{[app]:source}}
  })
  const context=a.fixture.context
  a.fixture.context=async()=>{
    if(interrupt){interrupt=false;throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})}
    return context()
  }
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:2,kimi:2}})
  assert.equal((await a.send('run',approval)).status,'interrupted')
  assert.equal((await a.send('resume',approval)).status,'check_usage')
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  const {frame}=JSON.parse(await readFile(join(dir,'state.json')))
  const grant={node:'implement-2',id:'kimi',approval,frame,at:Date.now(),usage:'unknown'}
  await writeFile(join(dir,'reserved-retry.json'),JSON.stringify(grant),{mode:0o600})
  assert.equal((await a.send('retryReserved',approval)).status,'interrupted')
  assert.equal((await a.send('resume',approval)).status,'interrupted')
  const complete=await a.send('resume',approval)
  assert.equal(complete.status,'needs_review',JSON.stringify(complete))
  assert.deepEqual(complete.reservedRetry,grant)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','REVIEW'])
  await a.unchanged()
})

async function failedRepair(replacement=source,review=true){
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:review,reason:review?'checked':'missing boundary case'}
    if(attempt===1)return {files:{[app]:wrong}}
    if(attempt===2)throw Object.assign(Error(),{code:'UNAVAILABLE'})
    if(!replacement)throw Object.assign(Error(),{code:'UNAVAILABLE'})
    return {files:{[app]:replacement}}
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:3,kimi:3}})
  const failed=await a.send('run',approval)
  assert.equal(failed.status,'check_usage')
  assert.equal(failed.steps.at(-1).node,'implement-4')
  assert.equal(failed.repairs,1)
  return {a,approval}
}

async function reviewFailure(outcome,subscriptions={codex:3,kimi:3}){
  const a=await setup(({phase,attempt})=>{
    if(phase==='TEST')return {content:checks}
    if(phase==='REVIEW')return {approved:attempt===2&&outcome==='pass',reason:'verify edge cases'}
    if(attempt===2||attempt===3&&outcome==='unknown')
      throw Object.assign(Error(),{code:'UNAVAILABLE',stage:'EXIT',journal:'PRESENT',observed:{partialInput:13}})
    return {files:{[app]:attempt===1?source:outcome==='red'?wrong:'export const increment=n=>1+n\n'}}
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions,timeoutMs:1800000})
  const initial=await a.send('run',approval)
  assert.equal(initial.status,'check_usage',JSON.stringify(initial))
  assert.equal(initial.steps[4].node,'implement-5')
  const retry=patch=>engineer({action:'retryReserved',approval,reviewRepair:true,...patch},a.fixture)
  return {a,approval,retry,dir:join(a.home,'.maoe-independent','engineering',approval)}
}
test('024 reviewed repair independently authenticates the veto and reuses exactly its request',requiresSandbox,async t=>{
  const {a,approval,retry,dir}=await reviewFailure('pass')
  const now=Date.now.bind(Date)
  t.mock.method(Date,'now',()=>now()+7200000)
  for(const patch of [{reviewRepair:false},{reviewRepair:false,extraRepair:true},{extraRepair:true},{creditWait:true}])
    await assert.rejects(retry(patch),{code:'CHECK_USAGE'})
  const veto=join(dir,'review-4.txt')
  const refusal=await readFile(veto)
  await writeFile(veto,'{"approved":true,"reason":"changed"}')
  await assert.rejects(retry(),{code:'RECHECK'})
  await writeFile(veto,refusal)
  const record=join(dir,'review-4.receipt.json')
  const prior=await readFile(record)
  await writeFile(record,JSON.stringify({...JSON.parse(prior),actual:'other'}))
  await assert.rejects(retry(),{code:'RECHECK'})
  await writeFile(record,prior)
  assert.equal(a.calls.length,4)
  assert.equal(existsSync(join(dir,'reserved-retry.json')),false)
  const result=await retry()
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.equal(result.reservedRetry.reviewRepair,true)
  assert.deepEqual((await a.send('auditReceipts',approval)).calls.map(c=>[c.step,c.result]),
    [[2,'RECORDED'],[5,'MISSING_RECEIPT'],[6,'RECORDED']])
  assert.equal(result.incompleteCalls,1)
  assert.equal(result.reservedRetry.extraMs,900000)
  assert.equal(result.usageIncomplete,true)
  assert.equal(result.steps[4].unconfirmed,true)
  assert.equal(result.steps[4].input,13)
  assert.equal(result.steps[3].report,'verify edge cases')
  assert.equal(a.calls[3].prompt,a.calls[4].prompt)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','REVIEW','IMPLEMENT','IMPLEMENT','REVIEW'])
  await assert.rejects(retry(),{code:'STALE'})
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await a.unchanged()
})
test('024 reviewed repair never buys another attempt after rejection, failed checks or missing receipts',requiresSandbox,async()=>{
  for(const state of ['unknown','red','veto']){
    const {a,retry}=await reviewFailure(state)
    const result=await retry()
    assert.equal(result.status,state==='unknown'?'check_usage':'failed')
    assert.equal(result.incompleteCalls,state==='unknown'?2:1)
    assert.equal(result.bundle,undefined)
    assert.equal(result.usageIncomplete,true)
    assert.equal(a.calls.length,state==='veto'?6:5)
    await assert.rejects(retry(),{code:'STALE'})
  }
  const budget=await reviewFailure('pass',{codex:3,kimi:2})
  await assert.rejects(budget.retry(),{code:'CHECK_USAGE'})
  assert.equal(budget.a.calls.length,4)
})

test('024 a prior first-attempt grant does not authorize any failed repair',requiresSandbox,async()=>{
  const {a,approval}=await failedRepair()
  await assert.rejects(a.send('retryReserved',approval),{code:'CHECK_USAGE'})
  await assert.rejects(engineer({action:'retryReserved',approval,creditWait:true},a.fixture),{code:'CHECK_USAGE'})
  assert.equal(a.calls.length,3)
  await a.unchanged()
})

test('024 separate failed-repair grant keeps the first result, its failed assertion, tests and missing receipt',requiresSandbox,async t=>{
  const {a,approval}=await failedRepair()
  const now=Date.now.bind(Date)
  t.mock.method(Date,'now',()=>now()+3600000)
  const retry=()=>engineer({action:'retryReserved',approval,extraRepair:true},a.fixture)
  const result=await retry()
  assert.equal(result.status,'needs_review',JSON.stringify(result))
  assert.equal(result.usageIncomplete,true)
  assert.equal(result.steps[3].unconfirmed,true)
  assert.equal(result.repairs,2)
  assert.equal(result.reservedRetry.extraRepair,true)
  assert.ok(result.reservedRetry.deadline-result.reservedRetry.at<=900000)
  assert.equal(a.calls[2].prompt,a.calls[3].prompt)
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','IMPLEMENT','REVIEW'])
  await assert.rejects(retry(),{code:'STALE'})
  assert.equal((await a.send('accept',approval)).status,'accepted')
  await a.unchanged()
})

test('024 passing frozen tests cannot override a reviewer veto or cause another dispatch',requiresSandbox,async()=>{
  const {a,approval}=await failedRepair(source,false)
  const result=await engineer({action:'retryReserved',approval,extraRepair:true},a.fixture)
  assert.equal(result.status,'failed')
  assert.equal(result.code,'REPAIR_LIMIT')
  assert.equal(result.steps.at(-2).phase,'tests')
  assert.equal(result.steps.at(-2).ok,true)
  assert.equal(result.steps.at(-1).phase,'review')
  assert.equal(result.steps.at(-1).ok,false)
  assert.equal(result.steps[3].unconfirmed,true)
  assert.equal(result.bundle,undefined)
  await assert.rejects(a.send('accept',approval),{code:'STALE'})
  await assert.rejects(a.send('resume',approval),{code:'STALE'})
  assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','IMPLEMENT','REVIEW'])
  await a.unchanged()
})

test('024 extra repair cannot omit evidence or reach review after another failure',requiresSandbox,async()=>{
  for(const replacement of [null,wrong+'\n']){
    const {a,approval}=await failedRepair(replacement)
    const path=join(a.home,'.maoe-independent','engineering',approval,'failure-0.json')
    const original=await readFile(path)
    const retry=()=>engineer({action:'retryReserved',approval,extraRepair:true},a.fixture)
    await writeFile(path,JSON.stringify({diagnostic:'unrelated'}))
    await assert.rejects(retry(),{code:'RECHECK'})
    await writeFile(path,original)
    const result=await retry()
    assert.equal(result.status,replacement?'failed':'check_usage')
    assert.equal(result.steps[3].unconfirmed,true)
    assert.equal(result.usageIncomplete,true)
    await assert.rejects(retry(),{code:'STALE'})
    assert.deepEqual(a.calls.map(c=>c.phase),['TEST','IMPLEMENT','IMPLEMENT','IMPLEMENT'])
  }
})

test('024 reserved retry cannot bypass a stop during preflight or a changed frozen test',requiresSandbox,async()=>{
  const a=await setup(({phase})=>{
    if(phase==='TEST')return {content:checks}
    throw Object.assign(Error(),{code:'UNAVAILABLE',observed:{partialInput:17}})
  })
  const {approval}=await a.preview({files:[app],ui:undefined,maxRepairs:1,subscriptions:{codex:2,kimi:2}})
  const dir=join(a.home,'.maoe-independent','engineering',approval)
  assert.equal((await a.send('run',approval)).status,'check_usage')
  const path=join(dir,'test-1.txt'),bytes=await readFile(path)
  await writeFile(path,JSON.stringify({content:checks+' '}))
  await assert.rejects(a.send('retryReserved',approval),{code:'RECHECK'})
  await writeFile(path,bytes)
  const remote=a.fixture.remote
  a.fixture.remote=async()=>{await a.send('stop',approval);return remote()}
  const stopped=await a.send('retryReserved',approval)
  assert.equal(stopped.status,'check_usage')
  assert.equal(stopped.steps[1].input,17)
  assert.equal(existsSync(join(dir,'reserved-retry.json')),false)
  assert.equal(existsSync(join(dir,'stop.json')),true)
  assert.equal(a.calls.length,2)
  await a.unchanged()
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
  const context=a.fixture.context
  let count=0
  a.fixture.context=async()=>{
    if(++count===2)throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})
    return context()
  }
  assert.equal((await a.send('resume',approval)).status,'interrupted')
  assert.equal(a.calls.length,0)
  a.fixture.context=context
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
