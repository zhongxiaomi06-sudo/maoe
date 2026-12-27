// Synthetic signing key, synthetic CLI and disposable worktrees only.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash,generateKeyPairSync,sign} from 'node:crypto'
import {mkdir,mkdtemp,writeFile,readFile,rm,realpath,readdir,symlink} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join,dirname} from 'node:path'
import {directory} from './lab-entry.mjs'
import {projectProof} from './project-proof.mjs'
import {assemble,inspectCandidate} from './project-candidate.mjs'
import {evaluate,nativeGate} from './project-acceptance.mjs'
import {compose} from './composition.mjs'
import {verifier} from './native-attestation.mjs'
import {adapterFor} from './adapter-registry.mjs'

const id=['card','1234567','ext'].join('_'),approval='a'.repeat(64)
const session={version:1,projectId:id,platform:'ext',remoteRoot:'card-app',conversationId:'conv_PRIVATE_ext'}
const json=JSON.stringify
const sha=v=>createHash('sha256').update(v).digest('hex')
const revision=sha(json([id,session.conversationId,'remoteRevision','A']))
const read=async path=>JSON.parse(await readFile(path,'utf8'))
const save=(path,obj)=>writeFile(path,json(obj),{mode:0o600})
const source='export const increment=n=>n+1\n'
const route='config/card-routing.json'
const platformCheck='upgrade\nstatus\nverify\nstatus\n'

function simulation(mode,metadata,manifest){
  const args=process.argv.slice(2)
  if(args.at(-1)!=='--json')process.exit(9)
  const command=args[0]
  if(!['upgrade','status','verify'].includes(command))process.exit(10)
  require('node:fs').appendFileSync(require('node:path').join(__dirname,'calls'),command+'\n')
  const data=command==='upgrade'?{updateAvailable:false}:command==='status'?
    {...metadata,remoteRevision:'A',loggedIn:true,sandboxOnline:true,unsynced:{changed:[],deleted:[]},pendingCommit:false,conflicts:[]}:
    {...metadata,remoteRevision:'A',status:'completed',full:true,exitCode:0,manifest,stdout:'PRIVATE PASSED'}
  const body={ok:true,command:'card-'+command,data}
  if(mode==='new-revision'&&command!=='upgrade')data.remoteRevision='B'
  if(command==='verify'){
    if(mode==='no-file-proof')delete data.manifest
    if(mode==='wrong-version')data.remoteRevision='B'
    if(mode==='extra-file')data.manifest.push({path:'unexpected.mjs',hash:'a'.repeat(64)})
    if(mode==='negative')data.exitCode=-1
    if(mode==='timeout')data.timedOut=true
    if(mode==='observation')data.observationOnly=true
    if(mode==='conflict')body.exitCode=1
    if(mode==='outer-status')body.status='failed'
    if(mode==='outer-fail')process.exitCode=1
    if(mode==='remote-timeout'){
      process.stdout.write(JSON.stringify({ok:false,error:{code:'CARD_VERIFY_FAILED',details:{...data,status:'timed_out',exitCode:-1}}}))
      process.exitCode=2
      return
    }
  }
  process.stdout.write(JSON.stringify(body))
}

async function setup(t){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-gate-')))
  t.after(()=>rm(owner,{recursive:true,force:true}))
  const base=join(owner,'.maoe-independent'),root=join(owner,'work'),store=join(base,'acceptance',id)
  const bin=join(base,'bin'),dir=join(owner,'order'),registration=join(base,'intake','projects',id)
  for(const path of [bin,dir,store,registration])await mkdir(path,{recursive:true,mode:0o700})
  const put=async(name,value)=>{
    await mkdir(dirname(join(root,name)),{recursive:true,mode:0o700})
    await writeFile(join(root,name),value,{mode:0o600})
  }
  await put('.dycard/project.json',json(session))
  await put('src/index.mjs',source)
  await put('opencard/src/index.mjs',source)
  await put('feed/feed-card.json','{"title":"fixture"}')
  await put(route,'{"server_deploy_mode":"none"}')
  const profile={root,id,identity:await directory(root),parked:false,include:['src','opencard','feed','config']}
  const proof=await projectProof(profile)
  profile.version=proof.version
  await save(join(registration,'project.json'),profile)
  const candidate=await assemble(profile,proof,{})
  const service=adapterFor(id)
  const evidence={...await inspectCandidate(profile,proof,candidate),scope:'project'}
  const install=async(mode='ok',rows=candidate.manifest)=>writeFile(join(bin,'interest-card-cli'),
    '#!/usr/bin/env node\n('+simulation.toString()+')('+[mode,session,rows].map(v=>json(v)).join(',')+')\n',{mode:0o700})
  await install()
  const {privateKey,publicKey}=generateKeyPairSync('ed25519')
  const enroll=()=>save(join(store,'verifier.json'),{schema:1,publicKey:publicKey.export({type:'spki',format:'der'}).toString('base64')})
  const gate=async extra=>nativeGate({owner,profile,candidate,approval,evidence,verify:async()=>{},...extra})
  const calls=()=>readFile(join(bin,'calls'),'utf8').catch(()=>'')
  const signProof=async(scope,edit=()=>{},alter=false,files=candidate.manifest)=>{
    const challenge=await read(join(store,scope+'.request.json'))
    const artifact=sha('build')
    const payload={challenge:sha(json(challenge)),started:challenge.issued,finished:Date.now(),
      readback:{kind:'remote',revision,manifest:sha(json(files)),count:files.length},
      device:'physical-ios',build:{exitCode:0,status:'completed',artifact,typeCheck:'passed'},
      steps:['face','landing'].map(surface=>({surface,action:'tap',before:sha(surface),after:sha(surface+'-after'),
        result:'passed',assertion:sha('assertion'),artifact}))}
    edit(payload)
    const signature=sign(null,Buffer.from(json(payload)),privateKey).toString('base64')
    if(alter)payload.device='physical-android'
    await save(join(store,scope+'.proof.json'),{payload,signature})
  }
  return {owner,dir,profile,proof,candidate,evidence,service,store,install,enroll,gate,calls,signProof}
}

test('preflight rejects missing trust, unsafe key, observation and altered candidates before invoking CLI',async t=>{
  const f=await setup(t)
  assert.equal((await f.gate()).code,'VERIFIER_REQUIRED')
  await symlink('/dev/null',join(f.store,'verifier.json'))
  assert.equal((await f.gate()).code,'VERIFIER_REQUIRED')
  for(const patch of [{partial:true},{partialReplay:true},{structure:{ok:false}},{observationOnly:true},{landing:{observationOnly:true}}])
    assert.equal((await f.gate({evidence:{...f.evidence,...patch}})).ok,false)
  await assert.rejects(f.gate({evidence:{...f.evidence,scope:'patch'}}),{code:'SCOPE'})
  await assert.rejects(f.gate({signal:AbortSignal.abort()}))
  f.candidate.files.set('src/index.mjs',Buffer.from('bad'))
  await assert.rejects(f.gate(),{code:'CHANGED'})
  assert.equal(await f.calls(),'')
})

test('both surfaces check CSS and only an approved structural defect triggers bounded rework',async t=>{
  const f=await setup(t)
  const evaluateFile=(path,contents)=>evaluate({...f,spec:{acceptance:'project',files:[path],context:[]}},{
    [path]:contents})
  for(const name of ['src/style.css','opencard/src/style.css']){
    const broken=await evaluateFile(name,'p{color:red}}')
    assert.equal(broken.phase,'structure')
    assert.match(broken.detail,/CSS 1:/)
    const valid=await evaluateFile(name,'/*}*/p{content:"}";color:red}')
    assert.equal(valid.evidence.structure.ok,true)
    assert.equal(valid.evidence.canAccept,false)
  }
  const broken=await evaluateFile('feed/feed-card.json','{}')
  assert.equal(broken.phase,'structure')
  const path=join(f.profile.root,'src/style.css')
  await writeFile(path,'.PRIVATE{color:red}}')
  f.proof=await projectProof(f.profile)
  const unrelated=await evaluateFile('src/index.mjs',source)
  assert.equal(unrelated.ok,true)
  assert.equal(unrelated.evidence.structure.ok,false)
  assert.equal(unrelated.evidence.levels[0].status,'unverified')
  assert.equal(unrelated.evidence.canAccept,false)
  assert.doesNotMatch(json(unrelated),/PRIVATE/)
})

test('outer negative exit, timeout, observation, conflicting version and manifest cannot trigger a signed fallback',async t=>{
  const f=await setup(t)
  await f.enroll()
  for(const [mode,code] of [['negative','VERIFY_INCOMPLETE'],['timeout','VERIFY_TIMEOUT'],['remote-timeout','VERIFY_TIMEOUT'],
    ['outer-status','VERIFY_FAILED'],
    ['conflict','VERIFY_FAILED'],['outer-fail','CLI_EXIT'],['observation','VERIFY_FAILED'],['wrong-version','PROOF'],['extra-file','MANIFEST_MISMATCH']]){
    await f.install(mode)
    const result=await f.gate()
    assert.equal(result.code,code,mode+json(result))
    assert.equal(result.ok,false)
    assert.equal(result.autoRetry,false)
    assert.doesNotMatch(json(result),/PRIVATE/)
    assert.deepEqual(await readdir(f.store),['verifier.json'])
  }
})

test('a stop accepted at the point of consumption preserves the signed answer',async t=>{
  const f=await setup(t)
  await f.enroll()
  const first=await f.gate()
  await new Promise(resolve=>setTimeout(resolve,10))
  await f.signProof(first.scope)
  const stopped=await f.gate({beforeConsume:async()=>{throw Object.assign(Error(),{code:'CANCELLED'})}})
  assert.equal(stopped.code,'CANCELLED')
  assert.equal((await readdir(f.store)).some(x=>x.endsWith('.used')),false)
  assert.equal((await f.gate()).ok,true)
  assert.equal((await f.gate()).code,'REPLAYED')
})

test('audit distinguishes partial and local-only candidates even without a verifier',async t=>{
  const f=await setup(t)
  const {nativeReadiness}=await import('./native-readiness.mjs')
  const receipt={...f.evidence,partialReplay:true}
  const a=await nativeReadiness({...f,approval,receipt,paired:true})
  assert.deepEqual(a.blockers,['PAIRED_BODY','PARTIAL_REPLAY','VERIFIER_REQUIRED'])
  assert.equal(a.next,'REPLAN_FULL_MODULE')
  const b=await nativeReadiness({...f,approval,receipt:{...receipt,offlineProof:true,localOnly:true}})
  assert.deepEqual(b.blockers,['LOCAL_IMPORTS','OFFLINE_PROOF','PARTIAL_REPLAY','VERIFIER_REQUIRED'])
  assert.equal(b.next,'REPLAN_NATIVE_INPUTS')
  assert.equal(b.proofConsumed,false)
  assert.equal(await f.calls(),'')
})

test('two fresh checks consume a signed on-device proof once, with and without CLI file rows',async t=>{
  for(const mode of ['ok','no-file-proof']){
    const f=await setup(t)
    await f.enroll()
    await f.install(mode)
    const first=await f.gate()
    assert.equal(first.code,'WITNESS_PENDING',json(first))
    assert.equal(await f.calls(),platformCheck)
    assert.deepEqual(await f.gate(),first)
    assert.equal(await f.calls(),platformCheck)
    await f.signProof(first.scope)
    const ready=await f.gate()
    assert.equal(ready.ok,true,json(ready))
    assert.equal(ready.actions,2)
    assert.equal(ready.manifest,mode==='ok'?'platform_and_device':'device_readback')
    assert.equal(await f.calls(),platformCheck.repeat(2))
    assert.doesNotMatch(json(ready),/PRIVATE|src|conv_/)
    assert.equal((await f.gate()).code,'REPLAYED')
    assert.equal(await f.calls(),platformCheck.repeat(2))
  }
})

test('local witness checks refuse orphaned, expired and invalid proofs without calling the platform',async t=>{
  const f=await setup(t)
  await f.enroll()
  const first=await f.gate()
  assert.equal(first.code,'WITNESS_PENDING')
  const request=join(f.store,first.scope+'.request.json')
  const challenge=await read(request)
  const refused=async code=>{
    const result=await f.gate()
    assert.equal(result.code,code,json(result))
    assert.equal(result.canAccept,false)
    assert.equal(await f.calls(),platformCheck)
    assert.equal((await readdir(f.store)).some(s=>s.endsWith('.used')),false)
  }
  await f.signProof(first.scope,undefined,true)
  await refused('SIGNATURE')
  for(const [code,modify] of [
    ['READBACK',p=>p.readback.manifest=sha('another manifest')],
    ['DEVICE_REQUIRED',p=>p.device='sim'],
    ['INTERACTION_REQUIRED',p=>p.steps.pop()],
    ['INTERACTION_FAILED',p=>p.steps[0].result='rejected'],
    ['NATIVE_BUILD',p=>p.build.typeCheck='skipped']
  ]){
    await f.signProof(first.scope,modify)
    await refused(code)
  }
  // Even an internally consistent signed answer has to match the local candidate.
  const other=sha('other')
  await save(request,{...challenge,binding:sha(json([revision,other,f.candidate.manifest.length]))})
  await f.signProof(first.scope,p=>p.readback.manifest=other)
  await refused('READBACK')
  await rm(request)
  await refused('CHALLENGE')
  const expires=Date.now()-1
  await save(request,{...challenge,issued:expires-45*60*1000,expires})
  await refused('EXPIRED')
  assert.deepEqual(await read(request),{...challenge,issued:expires-45*60*1000,expires})
})

test('a valid proof still needs a fresh platform result and cannot change during it',async t=>{
  const f=await setup(t)
  await f.enroll()
  const first=await f.gate()
  await f.signProof(first.scope)
  await f.install('extra-file')
  assert.equal((await f.gate()).code,'MANIFEST_MISMATCH')
  assert.equal(await f.calls(),platformCheck.repeat(2))
  await f.install('new-revision')
  assert.equal((await f.gate()).code,'CHALLENGE')
  assert.equal(await f.calls(),platformCheck.repeat(3))
  await f.install()
  let swapped=false
  const result=await f.gate({verify:async()=>{
    if(!swapped&&(await f.calls())===platformCheck.repeat(4)){
      await f.signProof(first.scope,p=>p.device='physical-android')
      swapped=true
    }
  }})
  assert.equal(swapped,true)
  assert.equal(result.code,'CHALLENGE')
  assert.equal((await readdir(f.store)).some(s=>s.endsWith('.used')),false)
  assert.equal((await f.gate()).ok,true)
  assert.equal(await f.calls(),platformCheck.repeat(5))
})

test('fresh signature alone cannot authorize a different candidate, missing surface, old run, failed assertion or simulated device',async t=>{
  const f=await setup(t)
  await f.enroll()
  const prompt=await f.gate()
  const request=await read(join(f.store,prompt.scope+'.request.json'))
  assert.equal(request.manifest,undefined)
  const consume=await verifier({...f,approval})
  const verify=async()=>{}
  for(const [code,modify] of [
    ['READBACK',p=>p.readback.count++],['READBACK',p=>p.readback.manifest=sha('different')],
    ['READBACK',p=>p.readback.revision=sha('wrong')],['CHALLENGE',p=>p.challenge=sha('unknown')],
    ['EXPIRED',p=>p.started--],['NATIVE_BUILD',p=>p.build.exitCode=1],['NATIVE_BUILD',p=>p.build.typeCheck='skipped'],
    ['DEVICE_REQUIRED',p=>p.device='sim'],['INTERACTION_REQUIRED',p=>p.steps.pop()],
    ['INTERACTION_FAILED',p=>p.steps[0].result='rejected'],['INTERACTION_REQUIRED',p=>p.steps[0].artifact=sha('other')],
    ['INTERACTION_FAILED',p=>p.steps[0].after=p.steps[0].before],['INTERACTION_REQUIRED',p=>p.steps[0].surface='landing'],
    ['CHALLENGE',p=>p.observationOnly=true]]){
    await f.signProof(prompt.scope,modify)
    await assert.rejects(consume(revision,verify),{code})
  }
  await f.signProof(prompt.scope,undefined,true)
  await assert.rejects(consume(revision,verify),{code:'SIGNATURE'})
  await f.signProof(prompt.scope)
  await assert.rejects(consume(sha('another-revision'),verify),{code:'CHALLENGE'})
  await assert.rejects(consume(revision,async()=>{throw Error('changed')}) ,/changed/)
  assert.equal((await consume(revision,verify)).actions,2)
  await assert.rejects(consume(revision,verify),{code:'REPLAYED'})
})

test('sealed composition requires explicit native recheck and rejects mixed H5 mode or caller-supplied proof',async t=>{
  const f=await setup(t)
  const source='src/deploy.json'
  const order={run:{stamp:{},proof:f.proof,profile:f.profile,spec:{files:[source]}},
    files:{[source]:'{"server_deploy_mode":"vefaas"}'},frame:sha('frame')}
  const run=(extra,authorizeNative=false)=>compose({owner:f.owner,dir:f.dir,primary:approval,authorizeNative,guard:async()=>{},load:async()=>order,
    input:{base:f.proof.version,deployment:{order:approval,source},...extra}})
  const preview=await run({})
  const confirm=preview.seal
  await assert.rejects(run({confirm,native:true}),{code:'INPUT'})
  await assert.rejects(run({confirm,check:true,h5:true,native:true}),{code:'INPUT'})
  await assert.rejects(run({confirm,check:true,native:true,proof:{ok:true}}),{code:'INPUT'})
  await assert.rejects(run({confirm,check:true,native:true}),{code:'SCOPE'})
  await assert.rejects(run({confirm,check:true},true),{code:'SCOPE'})
  const copy=await run({confirm})
  assert.equal(copy.status,'assembled')
  const gate=()=>run({confirm,check:true,native:true},true)
  assert.equal((await gate()).code,'VERIFIER_REQUIRED')
  await f.enroll()
  await f.install('no-file-proof')
  const pending=await gate()
  assert.equal(pending.code,'WITNESS_PENDING',json(pending))
  const files=await Promise.all(f.candidate.manifest.map(async({path})=>({path,
    hash:sha(await readFile(join(copy.directory,path)))})))
  await f.signProof(pending.scope,undefined,false,files)
  assert.equal((await gate()).status,'accepted')
  assert.equal((await gate()).status,'blocked')
  assert.equal((await run({confirm,check:true})).canAccept,false)
})

test('engine owner acceptance reruns tests without new model calls or project writes', {
  skip:process.platform!=='darwin'||process.arch!=='arm64'},async t=>{
  const f=await setup(t),root=f.profile.root,home=f.owner
  execFileSync('/usr/bin/git',['init','--quiet','--initial-branch=main','--template='],{cwd:root,
    env:{HOME:home,GIT_CONFIG_NOSYSTEM:'1',PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:''}})
  const {engineer}=await import('./engineering-loop.mjs')
  const app='src/counter.mjs',calls=[]
  const fixture={
    context:async()=>({id,home,owner:home,linked:true}),
    remote:async()=>({full:'example/demo',repository:42,private:true,verified:true}),
    driver:async({prompt,model})=>{
      calls.push(model)
      const content="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
        "import {increment} from './counter.mjs'\ntest('addition',()=>assert.equal(increment(0),1))\n"
      const text=json(prompt.startsWith('TEST')?{content}:prompt.startsWith('IMPLEMENT')?
        {files:{[app]:source}}:{approved:true,reason:'verified'})
      return {text,model,threadModel:model,harness:model.startsWith('kimi-code/')?'kimi-code':'native-v1',
        rerouted:false,input:12,output:4}
    }}
  const {approval}=await engineer({action:'preview',input:{
    project:id,goal:'提供增量计数器函数',files:[app],acceptance:'project',sourceMode:'contract',
    subscriptions:{codex:2,kimi:2},timeoutMs:60000,maxRepairs:1}},fixture)
  const perform=action=>engineer({action,approval},fixture)
  const order=await perform('run')
  assert.equal(order.status,'needs_review',json(order))
  const initial=calls.length
  await assert.rejects(perform('accept'),{code:'PROJECT_INCOMPLETE'})
  assert.equal((await perform('acceptNative')).code,'VERIFIER_REQUIRED')
  assert.equal((await perform('status')).status,'needs_review')
  await f.enroll()
  await f.install('no-file-proof')
  const pending=await perform('acceptNative')
  assert.equal(pending.code,'WITNESS_PENDING',json(pending))
  const paths=[...f.candidate.files.keys(),app].sort()
  await f.signProof(pending.scope,undefined,false,await Promise.all(paths.map(async path=>({path,
    hash:sha(await readFile(join(order.assembled,path)))}))))
  const result=await perform('acceptNative')
  assert.equal(result.status,'accepted',json(result))
  assert.equal(result.nativeAcceptance.ok,true)
  assert.equal(calls.length,initial)
  assert.deepEqual(await readdir(join(root,'src')),['index.mjs'])
})
