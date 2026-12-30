// Owner-side sealing, UI and evidence checks. Only the compiler and its
// composition source are doubles. No account, project, runtime login or URL.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync,readdirSync} from 'node:fs'
import {mkdir,mkdtemp,readFile,readdir,realpath,rm,stat,writeFile,symlink,rename,link} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import childProcess from 'node:child_process'
import {syncBuiltinESMExports} from 'node:module'
import {buildPreview} from './composition-build.mjs'
import {verifyHost} from './host-check.mjs'
import {digest} from './studio-delegate.mjs'

const options={skip:!existsSync('/opt/homebrew/bin/python3')}
const profile='taro-canvas-probe-420'
const json=JSON.stringify
const canonicalHash=value=>digest(json(value,(_,v)=>v&&Object.getPrototypeOf(v)===Object.prototype?
  Object.fromEntries(Object.entries(v).sort(([a],[b])=>a<b?-1:a>b?1:0)):v))
const page=body=>`<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
  <button style="height:80px;width:155px" id="start">private_marker</button>
  <main hidden id="result">private_result</main>
  <script>
    const probe=false
    const button=document.getElementById('start'),result=document.getElementById('result')
    const enable=()=>{
      button.id='ready'
      button.addEventListener('click',()=>{result.hidden=false})
    }
    ${body}
  </script>`

async function setup(t,{body='enable()',adjust,partial=false,owner}={}){
  const dir=owner??await mkdtemp(join(await realpath(tmpdir()),'maoe-host-check-'))
  if(!owner)t.after(()=>rm(dir,{recursive:true,force:true}))
  const html=Buffer.from(page(body)),version=digest(html)
  const candidate={version,files:new Map([['index.html',html]])}
  const base=digest('base'),dependencies=digest('compiler')
  const blocks=[{order:digest('order'),source:'src/module.mjs',targets:['src/module.mjs'],
    first:1,last:1,beforeHash:digest('initial')}]
  const seal=digest(json({base,blocks,version}))
  const composition={base,blocks,confirm:seal}
  const trial={entry:'index.html',steps:[{action:'tap',selector:'#ready'}],
    claim:{ready:'#ready',effect:'#result',ms:650}}
  const input={composition,trial}
  const calls=[],landings=[]
  const adapter={h5Profiles:[profile],async buildH5({root,h5Profile}){
    const dist=join(root,'dist')
    for(const path of ['.maoe-h5','node_modules','dist'])await mkdir(join(root,path))
    const source=await readFile(join(root,'index.html'))
    assert.deepEqual(source,html)
    await writeFile(join(dist,'index.html'),h5Profile?
      source.toString().replace('const probe=false','const probe=true'):source)
    return {ok:true,code:'OK',dist,dependencies,h5Profile}
  }}
  const compose=async req=>{
    assert.deepEqual(req,{...composition,check:true,...(req.h5?{h5:true}:{}),
      ...(req.h5Profile?{h5Profile:profile}:{})})
    calls.push(req.h5?req.h5Profile??'ordinary':'post')
    const item={seal,candidate:version,replay:{ok:true},structure:{ok:true},partial}
    if(req.h5){
      let checks=0
      item.landing=await buildPreview({dir,adapter,candidate,seal,h5Profile:req.h5Profile,
        verify:async()=>{assert.equal(digest(candidate.files.get('index.html')),version);checks++}})
      assert.equal(item.landing.ok,true)
      assert.equal(checks,3)
      landings.push({...item.landing})
    }
    await adjust?.(item,req)
    return item
  }
  const run=(overrides={},signal)=>verifyHost({dir,allowedProfiles:[profile],compose,signal,input:{...input,...overrides}})
  return {dir,run,input,calls,landings}
}

async function receipt(report){
  const {receipt,...body}=report
  const file=join(receipt,'receipt.json')
  assert.equal((await stat(file)).mode&0o777,0o600)
  assert.deepEqual(JSON.parse(await readFile(file,'utf8')),body)
  const first=body.attempts[0],intent=join(receipt,'intent.json')
  assert.equal((await stat(receipt)).mode&0o777,0o700)
  if(first.interaction){
    assert.equal((await stat(intent)).mode&0o777,0o600)
    const {gesture,...saved}=JSON.parse(await readFile(intent,'utf8'))
    assert.match(gesture,/^[0-9a-f]{64}$/)
    assert.deepEqual(saved,
      {version:1,plan:body.plan,seal:body.seal,candidate:first.candidate,dist:first.dist})
  }else assert.equal(existsSync(intent),false)
  for(const key of ['accepted','canAccept','platform','device'])assert.equal(body[key],false)
  assert.equal(body.scope,'landing')
  assert.doesNotMatch(json(body),/private_marker|private_result|#ready|#result|private_error|__maoeCanvasProbe/)
}

test('admission: no caller paths, profile override, unapproved fallback, free script or actionless claims',options,async t=>{
  const {input,run,calls,dir}=await setup(t)
  const {composition,trial}=input
  for(const extra of [{directory:dir},{composition:{...composition,h5Profile:profile}},
    {composition:{...composition,check:false}},{composition:{...composition,confirm:'0'}},
    {composition:{...composition,blocks:[]}},{trial:{...trial,statsKey:'__app'}},
    {trial:{...trial,claim:{...trial.claim,ms:8001}}},{trial:{...trial,steps:[]}},
    {trial:{...trial,steps:[{action:'script',source:'enable()'}]}},
    {trial:{...trial,claim:{...trial.claim,effect:'#ready'}}}]){
    await assert.rejects(run(extra),{code:'INPUT'})
  }
  for(const extra of [{fallback:profile},{diagnose:true,fallback:'custom'}]){
    await assert.rejects(run(extra),{code:'SCOPE'})
  }
  assert.deepEqual(calls,[])
  assert.deepEqual(await readdir(dir),[])
})

test('admission: an unavailable local tool cannot cause a build or profile retry',async t=>{
  const {calls,run}=await setup(t)
  const stub=t.mock.method(childProcess,'execFile',(_command,_args,_opts,cb)=>{
    queueMicrotask(()=>cb(Object.assign(Error('private_error'),{code:'ENOENT'}),'',''))
    return {stdin:{on(){},end(){}}}
  })
  syncBuiltinESMExports()
  try{
    await assert.rejects(run({diagnose:true,fallback:profile}),{code:'UI_ENVIRONMENT'})
    assert.deepEqual(calls,[])
  }finally{stub.mock.restore();syncBuiltinESMExports()}
})

test('admission: compareWebGL1 requires explicit diagnosis with a permitted fallback, never a graphics override',options,async t=>{
  const {input,run,calls}=await setup(t)
  for(const extra of [
    {compareWebGL1:true},{fallback:profile,compareWebGL1:true},{diagnose:true,compareWebGL1:true},
    {diagnose:true,fallback:'custom',compareWebGL1:true},
    {diagnose:true,fallback:profile,compareWebGL1:'true'},
    {diagnose:true,fallback:profile,graphics:'webgl1'},
    {diagnose:true,fallback:profile,trial:{...input.trial,graphics:'webgl1'}}
  ])await assert.rejects(run(extra),{code:/^(INPUT|SCOPE)$/})
  assert.deepEqual(calls,[])
})

test('admission: seal, evidence, dist and post-check drift cannot earn receipts',options,async t=>{
  for(const [expected,adjust,started] of [
    ['CHANGED',item=>{item.seal=digest('different')}],
    ['EVIDENCE',item=>{item.landing.evidence=digest('different')}],
    ['CHANGED',item=>writeFile(join(item.landing.directory,'index.html'),'changed'),true],
    ['CHANGED',(item,req)=>{if(!req.h5)item.partial=true},true],
    ['CHANGED',(item,req)=>{if(!req.h5)item.replay.ok=false},true]
  ]){
    const {dir,input,run,calls,landings}=await setup(t,{adjust})
    // A missing manifest entry refuses the trial before opening a browser.
    const trial={...input.trial,entry:'missing.html'}
    await assert.rejects(run({trial}),{code:expected})
    const hosts=(await readdir(dir)).filter(name=>name.startsWith('host-check-'))
    assert.equal(hosts.length,started?1:0)
    if(!started)continue
    const folder=join(dir,hosts[0])
    assert.deepEqual(await readdir(folder),['intent.json'])
    const intent=JSON.parse(await readFile(join(folder,'intent.json'),'utf8'))
    assert.equal(intent.dist,landings[0].dist)
    assert.equal(intent.plan,canonicalHash({...input,trial}))
    const count=calls.length
    await assert.rejects(run({trial}),{code:'HOST_UNPROVEN'})
    assert.equal(calls.length,count)
    const next=await setup(t,{owner:dir,body:'/* new version */enable()'})
    await assert.rejects(next.run({trial}),{code:'HOST_UNPROVEN'})
    assert.deepEqual(next.calls,[])
  }
})

test('admission: a missing entry or failed replay never triggers a diagnostic fallback',options,async t=>{
  for(const replay of [true,false]){
    const {input,run,calls}=await setup(t,{adjust:item=>{item.replay.ok=replay}})
    const out=await run({trial:{...input.trial,entry:'missing.html'},diagnose:true,fallback:profile})
    assert.equal(out.status,'blocked')
    assert.equal(out.code,replay?'ENTRY':'REPLAY')
    assert.deepEqual(calls,replay?['ordinary','post']:['ordinary'])
    await receipt(out)
  }
})

test('admission: reordered fields cannot replay a terminal plan, a fresh authorized seal can proceed',options,async t=>{
  const {run,input,calls,dir}=await setup(t)
  const trial={...input.trial,entry:'missing.html'}
  const out=await run({trial})
  await receipt(out)
  const reverse=obj=>Object.fromEntries(Object.entries(obj).reverse())
  const composition={...reverse(input.composition),blocks:input.composition.blocks.map(reverse)}
  const changed={...reverse(trial),steps:trial.steps.map(reverse),claim:reverse(trial.claim)}
  await assert.rejects(run({trial:changed,composition,diagnose:false}),{code:'HOST_REPLAYED'})
  await assert.rejects(run({trial:changed,diagnose:true,fallback:profile}),{code:'HOST_REPLAYED'})
  assert.deepEqual(calls,['ordinary','post'])
  const next=await setup(t,{owner:dir,body:'/* new version */enable()'})
  const other=await next.run({trial})
  assert.notEqual(other.seal,out.seal)
  await receipt(other)
  // A legacy action used a noncanonical plan digest. Its old seal cannot be retried.
  await rm(join(other.receipt,'intent.json'))
  await assert.rejects(next.run({trial:{...trial,entry:'other.html'}}),{code:'HOST_REPLAYED'})
})

test('admission: reject damaged host history, links and unbound output paths before composing',options,async t=>{
  const {run,input,calls,dir}=await setup(t)
  const trial={...input.trial,entry:'missing.html'}
  const out=await run({trial})
  const folder=out.receipt,file=join(folder,'receipt.json'),intent=join(folder,'intent.json')
  const original=await readFile(file),previous=await readFile(intent)
  const blocked=async()=>{
    await assert.rejects(run({trial:{...trial,entry:'other.html'}}),{code:'HOST_UNPROVEN'})
    assert.deepEqual(calls,['ordinary','post'])
  }
  await writeFile(intent,json({...JSON.parse(previous),dist:digest('other')}))
  await blocked()
  await writeFile(intent,previous)
  await writeFile(file,'{}')
  await blocked()
  const tampered=JSON.parse(original)
  tampered.attempts[0].interaction.directory=join(dir,'..','host-xxxxxx')
  await writeFile(file,json(tampered))
  await blocked()
  await writeFile(file,original)
  const outside=join(dir,'elsewhere')
  await rename(file,outside)
  await symlink(outside,file)
  await blocked()
  await rm(file)
  await link(outside,file)
  await blocked()
  await rm(file)
  await rename(outside,file)
  await rename(folder,outside)
  await symlink(outside,folder)
  await blocked()
})

test('admission: only an actionless diagnostic may record a denied request and cannot recover from it',options,async t=>{
  const {run}=await setup(t)
  const real=childProcess.execFile
  let reads=0
  const stub=t.mock.method(childProcess,'execFile',(command,args,opts,cb)=>{
    if(args.length!==4)return real(command,args,opts,cb)
    const code=reads++?'POLICY':'SCRIPT'
    const policy={phase:'READY',reason:'REQUEST_FAILED',scope:'LOCAL',resource:'PRIVATE_TYPE',url:'private_error'}
    const failed={ok:false,code,startedInput:false,...(code==='POLICY'?{diagnostic:{policy}}:{})}
    queueMicrotask(()=>cb(Object.assign(Error(),{code:2}),json(failed),''))
    return {stdin:{on(){},end(){}}}
  })
  syncBuiltinESMExports()
  try{
    const out=await run({diagnose:true,fallback:profile})
    assert.equal(out.status,'blocked')
    assert.equal(out.attempts.length,1)
    assert.equal(reads,2)
    assert.equal(out.attempts[0].interaction.diagnostic,undefined)
    assert.deepEqual(out.attempts[0].observation.diagnostic.policy,
      {phase:'READY',reason:'REQUEST_FAILED',resource:'UNKNOWN',scope:'LOCAL'})
    await receipt(out)
  }finally{stub.mock.restore();syncBuiltinESMExports()}
})

test('recovery: no fallback or extra input after denial, uncertain diagnostic or CSP',options,async t=>{
  const real=childProcess.execFile
  const script={ok:false,code:'SCRIPT',startedInput:false}
  const diag={limited:false,firstScript:{type:'CONSOLE_ERROR',phase:'READY'}}
  // These are raw replies from the local browser tool, not trusted receipts.
  for(const [which,reply] of [
    [0,{...script,diagnostic:{policy:{reason:'EXTERNAL'}}}],
    [1,{...script,diagnostic:{...diag,failure:{consoleGroup:'CSP',cspGroup:'CONNECT'}}}],
    [1,{...script,diagnostic:{policy:{reason:'GUARD'}}}],
    [1,{...script,startedInput:true,diagnostic:diag}],
    [1,{ok:false,code:'SCRIPT',diagnostic:diag}],
    [1,{...script,diagnostic:{...diag,limited:true}}],
    [1,{...script,diagnostic:{...diag,failure:{faults:['SECURITY']}}}],
    [1,{...script,diagnostic:{...diag,failure:{faults:['TYPE','STYLE','DOCUMENT','TOUCH',
      'RANGE','CANVAS_INSTANCE','ANIMATION_FRAME','DOM_RECT','SECURITY']}}}],
    [1,{...script,diagnostic:{...diag,failure:{cspGroup:'CONNECT'}}}],
    [1,{...script,diagnostic:{...diag,loadHints:{after:{}}}}],
    [1,{...script,diagnostic:{}}]
  ]){
    const {run,calls}=await setup(t)
    let reads=0
    const stub=t.mock.method(childProcess,'execFile',(command,args,opts,cb)=>{
      if(args.length!==4)return real(command,args,opts,cb)
      const failed=reads++===which?reply:script
      queueMicrotask(()=>cb(Object.assign(Error(),{code:2}),json(failed),''))
      return {stdin:{on(){},end(){}}}
    })
    syncBuiltinESMExports()
    try{
      const out=await run({diagnose:true,fallback:profile,compareWebGL1:true})
      assert.equal(out.status,'blocked')
      assert.equal(reads,which+1)
      assert.deepEqual(calls,['ordinary','post'])
      assert.equal(out.attempts.length,1)
      await receipt(out)
      await assert.rejects(run(),{code:'HOST_REPLAYED'})
    }finally{stub.mock.restore();syncBuiltinESMExports()}
  }
})

test('admission: intent precedes UI and driver observations accept only the fixed categories',options,async t=>{
  const {run,dir}=await setup(t)
  const real=childProcess.execFile
  let sawIntent=false
  const stub=t.mock.method(childProcess,'execFile',(command,args,opts,cb)=>{
    if(args.length!==4)return real(command,args,opts,cb)
    const [name]=readdirSync(dir).filter(x=>/^host-check-[a-zA-Z0-9]{6}$/.test(x))
    const previous=JSON.parse(readFileSync(join(dir,name,'intent.json')))
    sawIntent=previous.version===1&&!existsSync(join(dir,name,'receipt.json'))
    const driver={vertex:'MACRO_REDEFINITION',fragment:'REDECLARATION',program:'LINK',
      unknown:'private_error',other:'private_marker'}
    const failed={ok:false,code:'SCRIPT',startedInput:false,diagnostic:{failure:{driver}}}
    queueMicrotask(()=>cb(Object.assign(Error(),{code:2}),json(failed),''))
    return {stdin:{on(){},end(){}}}
  })
  syncBuiltinESMExports()
  try{
    const out=await run()
    assert.equal(sawIntent,true)
    assert.equal(out.status,'blocked')
    const {diagnostic}=out.attempts[0].interaction
    assert.equal(diagnostic.untrusted,true)
    assert.deepEqual(diagnostic.failure.driver,{vertex:'MACRO_REDEFINITION',fragment:'REDECLARATION',
      program:'LINK',unknown:'UNKNOWN'})
    await receipt(out)
  }finally{stub.mock.restore();syncBuiltinESMExports()}
})

test('browser: visible readiness and a trusted contact produce sealed before/after frame evidence',options,async t=>{
  const {run,input,calls,landings}=await setup(t)
  const out=await run()
  assert.deepEqual(calls,['ordinary','post'])
  assert.equal(out.plan,canonicalHash(input))
  assert.equal(out.seal,input.composition.confirm)
  assert.equal(out.status,'host_checked')
  assert.equal(out.code,'OBSERVED')
  const [attempt]=out.attempts
  assert.equal(attempt.dist,landings[0].dist)
  assert.equal(attempt.evidence,landings[0].evidence)
  assert.equal(attempt.observationOnly,false)
  const {actions,claim,frames,directory}=attempt.interaction
  assert.equal(actions,1)
  assert.deepEqual(claim,{ready:true,absentBefore:true,visibleAfter:true})
  assert.notEqual(frames[0],frames[1])
  for(const [index,name] of ['before.png','after.png'].entries())
    assert.equal(frames[index],digest(await readFile(join(directory,name))))
  await receipt(out)
  const intent=JSON.parse(await readFile(join(out.receipt,'intent.json')))
  const {entry,steps}=input.trial
  assert.equal(intent.gesture,canonicalHash({entry,steps}))
  await assert.rejects(run({diagnose:true,fallback:profile,compareWebGL1:true}),{code:'HOST_REPLAYED'})
  const file=join(out.receipt,'receipt.json'),saved=JSON.parse(await readFile(file))
  saved.attempts[0].interaction.claim={ready:true}
  await writeFile(file,json(saved))
  await assert.rejects(run(),{code:'HOST_UNPROVEN'})
  assert.deepEqual(calls,['ordinary','post'])
})

test('browser: partial structure and partial replay never certify the complete host',options,async t=>{
  const {run,calls}=await setup(t,{adjust:item=>{
    item.structure.ok=false
    item.partialReplay=true
    if(item.landing)item.landing.observationOnly=true
  }})
  const out=await run({diagnose:true,fallback:profile})
  assert.equal(out.status,'observed')
  assert.deepEqual(calls,['ordinary','post'])
  assert.equal(out.attempts[0].structure,false)
  assert.equal(out.attempts[0].partial,true)
  await receipt(out)
})

test('browser: only a cold start failure can reach one permitted observation profile',options,async t=>{
  const {run,calls}=await setup(t,{body:'if(probe)enable();else console.warn("EMPTY_DATA","private_error")'})
  const out=await run({diagnose:true,fallback:profile})
  assert.deepEqual(calls,['ordinary','post',profile,'post'])
  assert.equal(out.status,'observed')
  const [first,second]=out.attempts
  assert.equal(first.interaction.code,'CLAIM_READY')
  assert.equal(first.interaction.startedInput,false)
  assert.equal(first.observation.code,'DIAGNOSTIC')
  assert.equal(first.observation.actions,0)
  assert.equal(first.observation.diagnostic.untrusted,true)
  const hints=first.observation.diagnostic.loadHints
  assert.equal(hints.untrusted,true)
  assert.deepEqual(hints.before.warning,['EMPTY_DATA'])
  assert.equal(hints.after,undefined)
  assert.equal(second.interaction.diagnostic,undefined)
  assert.equal(second.observationOnly,true)
  assert.equal(second.interaction.ok,true)
  assert.equal(second.interaction.actions,1)
  assert.equal(first.dependencies,second.dependencies)
  assert.equal(first.candidate,second.candidate)
  assert.notEqual(first.evidence,second.evidence)
  assert.notEqual(first.dist,second.dist)
  await receipt(out)
  // The first session may contain two frames but never a touch or veto.
  const file=join(out.receipt,'receipt.json')
  const saved=JSON.parse(await readFile(file))
  const obs=saved.attempts[0].observation
  for(const change of [{actions:1},{accepted:true},{diagnostic:{untrusted:true,limited:true}},
    {diagnostic:{untrusted:true,failure:{consoleGroup:'CSP'}}}]){
    saved.attempts[0].observation={...obs,...change}
    await writeFile(file,json(saved))
    await assert.rejects(run(),{code:'HOST_UNPROVEN'})
  }
  assert.deepEqual(calls,['ordinary','post',profile,'post'])
})

test('browser: a script and policy violation together cannot start a second page',options,async t=>{
  const body='console.error("private_error");dispatchEvent(new Event("securitypolicyviolation"))'
  const {run,calls}=await setup(t,{body})
  const out=await run({diagnose:true,fallback:profile,compareWebGL1:true})
  assert.deepEqual(calls,['ordinary','post'])
  assert.equal(out.code,'POLICY')
  assert.equal(out.attempts[0].interaction.startedInput,false)
  assert.equal(out.attempts[0].observation,undefined)
  await receipt(out)
})

test('browser: compareWebGL1 never retries a 2D fault despite explicit permission',options,async t=>{
  const body=`
    if(probe){
      const canvas=document.createElement("canvas")
      document.body.appendChild(canvas)
      const bounds=canvas.getBoundingClientRect()
      window.__maoeCanvasProbe?.("QUERY",0,0,0)
      window.__maoeCanvasProbe?.("CALLBACK",canvas.isConnected?1:2,bounds.width>0?1:2,bounds.height>0?1:2)
      canvas.getContext("2d")
      throw new TypeError("private_error")
    }`
  const {run,calls}=await setup(t,{body})
  const out=await run({diagnose:true,fallback:profile,compareWebGL1:true})
  assert.deepEqual(calls,['ordinary','post',profile,'post'],
    'First host/diagnostic: '+out.attempts[0].interaction?.code+'/'+out.attempts[0].observation?.code)
  assert.equal(out.status,'blocked')
  const attempt=out.attempts[1]
  assert.equal(attempt.comparison,undefined)
  assert.equal(attempt.interaction.code,'SCRIPT')
  assert.equal(attempt.observation.ok,false)
  const {selector,firstScript,untrusted}=attempt.observation.diagnostic
  assert.equal(untrusted,true)
  assert.deepEqual(selector,{query:'OBSERVED',callback:'OBSERVED',node:'PRESENT',width:'POSITIVE',height:'POSITIVE'})
  assert.equal(firstScript.type,'TYPE_ERROR')
  assert.deepEqual(attempt.observation.diagnostic.failure.contexts,['2d'])
  assert.ok(attempt.observation.diagnostic.failure.faults.includes('TYPE'))
  await receipt(out)
})

test('browser: compareWebGL1 must not replay an ordinary script fault after input',options,async t=>{
  const {run,calls}=await setup(t,{body:`
    button.id="ready"
    button.addEventListener("click",()=>{throw new Error("private_error")})`})
  const out=await run({diagnose:true,fallback:profile,compareWebGL1:true})
  assert.equal(out.status,'blocked')
  assert.deepEqual(calls,['ordinary','post'])
  assert.equal(out.code,'SCRIPT')
  assert.equal(out.attempts[0].interaction.startedInput,true)
  assert.equal(out.attempts[0].observation,undefined)
  assert.equal(out.attempts[0].comparison,undefined)
  await receipt(out)
})

// Real browser contexts and driver status queries. No prototype override or
// synthetic SDK signal. Only a browser without WebGL2 may enter the 1.x path.
const shaderTrial=`
  function render(){
    const canvas=document.createElement("canvas")
    document.body.appendChild(canvas)
    const gl=canvas.getContext("webgl2")
    if(!gl){
      const legacy=canvas.getContext("webgl")
      if(legacy instanceof WebGLRenderingContext)enable()
      return
    }
    const shader=gl.createShader(gl.VERTEX_SHADER)
    gl.shaderSource(shader,"#version 300 es\\nvoid main(){ gl_Position=private_error; }")
    gl.compileShader(shader)
    const compiled=gl.getShaderParameter(shader,gl.COMPILE_STATUS)
    const program=gl.createProgram()
    gl.attachShader(program,shader)
    gl.linkProgram(program)
    const linked=gl.getProgramParameter(program,gl.LINK_STATUS)
    if(!compiled&&!linked)console.error("shader link failed private_error")
  }`

for(const enabled of [false,true]){
  test('browser: compareWebGL1 '+(enabled?'observes the same dist without clearing SCRIPT':'is disabled by default for a real link failure'),options,async t=>{
    const {run,calls,landings}=await setup(t,{body:shaderTrial+';if(probe)render()'})
    const out=await run({diagnose:true,fallback:profile,...(enabled?{compareWebGL1:true}:{})})
    assert.deepEqual(calls.filter(name=>name!=='post'),['ordinary',profile],
      'First host/diagnostic: '+out.attempts[0].interaction?.code+'/'+out.attempts[0].observation?.code)
    assert.equal(calls.at(-1),'post')
    assert.equal(out.status,'blocked')
    assert.equal(out.code,'SCRIPT')
    assert.equal(out.attempts.length,2)
    const [first,second]=out.attempts
    assert.equal(first.interaction.code,'CLAIM_READY')
    assert.equal(first.interaction.startedInput,false)
    assert.equal(first.comparison,undefined)
    assert.equal(second.interaction.startedInput,false)
    assert.equal(second.interaction.code,'SCRIPT')
    assert.equal(second.observation.code,'SCRIPT')
    const {failure}=second.observation.diagnostic
    assert.ok(failure.contexts.includes('webgl2'))
    assert.ok(['FAILED','MIXED'].includes(failure.program.link))
    assert.equal(second.dist,landings[1].dist)
    if(enabled){
      const comparison=second.comparison
      assert.equal(comparison.graphics,'webgl1')
      assert.equal(comparison.observationOnly,true)
      assert.equal(comparison.ok,true)
      assert.equal(comparison.actions,1)
      assert.deepEqual(comparison.claim,{ready:true,absentBefore:true,visibleAfter:true})
      assert.notEqual(comparison.frames[0],comparison.frames[1])
    }else assert.equal(second.comparison,undefined)
    await receipt(out)
    if(enabled){
      await assert.rejects(run(),{code:'HOST_REPLAYED'})
      const f=join(out.receipt,'receipt.json'),saved=JSON.parse(await readFile(f))
      saved.attempts[1].observation.diagnostic.failure.program.link='UNKNOWN'
      await writeFile(f,json(saved))
      await assert.rejects(run(),{code:'HOST_UNPROVEN'})
    }
  })
}

test('browser: compareWebGL1 cannot replay a compatibility attempt that already took input',options,async t=>{
  const body=shaderTrial+`;if(probe){
    button.id="ready"
    button.addEventListener("click",render)
  }`
  const {run,calls}=await setup(t,{body})
  const out=await run({diagnose:true,fallback:profile,compareWebGL1:true})
  assert.deepEqual(calls,['ordinary','post',profile,'post'])
  assert.equal(out.status,'blocked')
  assert.equal(out.code,'SCRIPT')
  const second=out.attempts[1]
  assert.equal(second.interaction.startedInput,true)
  assert.equal(second.observation,undefined)
  assert.equal(second.comparison,undefined)
  await receipt(out)
})
