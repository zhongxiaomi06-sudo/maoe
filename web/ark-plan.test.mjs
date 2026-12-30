import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {chmod,mkdtemp,readFile,rm,symlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import childProcess from 'node:child_process'
import {inspectTextAccount} from './ark-cost.mjs'
import {protectArkRuntime} from './ark-plan.mjs'

const model='deepseek-v4-1-flash-261214',billingItem='online-inference'
const sha=v=>createHash('sha256').update(v).digest('hex')
const selected='ark-'+'x'.repeat(42)
const accountSha256=sha(selected)
const config={model,provider:'maoe-ark',maxTokens:512}
const iso=offset=>new Date(Date.now()+offset).toISOString()
const quota=err=>err.code==='QUOTA'&&err.message==='QUOTA'
async function sample(t){
  const dir=await mkdtemp(join(tmpdir(),'maoe-plan-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const f={free:0,calls:0,dir,miss:false,account:accountSha256}
  const llm={async prepareCall(config){
    return {config,retryPolicy:{maxRetries:0},async *stream(){
      f.calls++
      if(f.onCall)await f.onCall()
      if(!f.miss)yield {type:'usage',usage:{inputTokens:f.usage??111,outputTokens:35,cacheReadTokens:4}}
      yield {type:'finish',reason:{kind:'stop'}}
    }}
  }}
  const inspect=async()=>({accountSha256,freeTokens:f.free})
  const runtime=()=>protectArkRuntime(llm,async()=>f.account,{inspect,dir})
  f.call=async(params=config,text='ok')=>{
    const signal=new AbortController().signal
    const call=await runtime().prepareCall(params,signal)
    return Array.fromAsync(call.stream({...params,messages:[{role:'user',content:text}],signal}))
  }
  f.approve=async(p={},e={})=>{
    const common={model,billingItem,accountSha256}
    const bytes=JSON.stringify({...common,checkedAt:iso(-5000),reference:'local bill line',covered:true,...e})
    const plan={...common,maxTokens:50000,remainingTokens:50000,approved:true,
      approvedAt:iso(-2000),expiresAt:iso(60000),evidenceSha256:sha(bytes),...p}
    await writeFile(join(dir,'plan.json'),JSON.stringify(plan),{mode:0o600})
    await writeFile(join(dir,'evidence.json'),bytes,{mode:0o600})
  }
  f.ledger=async()=>JSON.parse(await readFile(join(dir,'text-'+accountSha256+'.json')))
  return f
}

test('Ark status for an exhausted free pack is distinct from missing or ambiguous quota',async t=>{
  const auth={
    logged_in:true,project_name:'default',ark_api_key:{status:'active',key:'fake****unit'},
    active_profile:{region:'cn-beijing',type:'platform',is_default:true,project:'default'}
  }
  const name='deepseek-v4-1-flash'
  const card={id:model,name,pricing:{state:'Available',model_name:name,sub_services:[{sub_service:'base',status:'Available'}]}}
  const pack={type:'FreeInference',total:500000,remaining:0,consumed:500000}
  const balance={total_count:1,items:[{model:name,state:'Available',resource_packs:[pack]}]}
  t.mock.method(childProcess,'execFile',(_,args,opts,cb)=>{
    if(args[0]==='profile')return cb(null,selected)
    const result={auth,models:card,usage:balance}[args[0]]
    assert.ok(result)
    cb(null,JSON.stringify(result))
  })
  assert.deepEqual(await inspectTextAccount(),{accountSha256,freeTokens:0})
  delete pack.remaining
  await assert.rejects(inspectTextAccount(),{code:'ARK_QUOTA'})
  pack.remaining=0
  balance.items[0].model+='-economy'
  await assert.rejects(inspectTextAccount(),{code:'ARK_QUOTA'})
})

test('free first and delayed remote balance is capped by the last local settlement',async t=>{
  const f=await sample(t)
  f.free=1150
  await f.call()
  assert.equal((await f.ledger()).free,1000)
  await assert.rejects(f.call(),quota)
  await f.approve()
  await f.call()
  const ledger=await f.ledger()
  assert.equal(ledger.spent,150)
  assert.equal(ledger.last.funding,'plan')
  f.free=0
  await f.call()
  assert.equal((await f.ledger()).spent,300)
  assert.equal(f.calls,3)
})
test('bounded plan persists across new runtime instances and tool turns',async t=>{
  const f=await sample(t)
  await f.approve({maxTokens:1200})
  await assert.rejects(f.call(config,'task'.repeat(60)),quota)
  await f.call()
  await assert.rejects(f.call(),quota)
  assert.equal(f.calls,1)
})
test('sibling processes cannot both reserve the same plan',async t=>{
  const f=await sample(t)
  await f.approve()
  const started=Promise.withResolvers(),running=Promise.withResolvers()
  f.onCall=()=>{started.resolve();return running.promise}
  const first=f.call()
  await started.promise
  await assert.rejects(f.call(),quota)
  running.resolve()
  await first
  assert.equal(f.calls,1)
})
test('unknown or over-limit usage remains pending, including after reapproval',async t=>{
  for(const kind of ['missing','over','terminated']){
    await t.test(kind,async t=>{
      const f=await sample(t)
      await f.approve()
      if(kind==='missing')f.miss=true
      if(kind==='over')f.usage=100000
      if(kind==='terminated')f.onCall=()=>{throw Error('interrupted')}
      await assert.rejects(f.call())
      assert.ok((await f.ledger()).pending)
      f.free=500000
      await f.approve()
      await assert.rejects(f.call(),quota)
      assert.equal(f.calls,1)
    })
  }
})
test('blocked if wrong channel, model, identity, billing item or file permission',async t=>{
  const f=await sample(t)
  await f.approve()
  await assert.rejects(f.call({...config,model:'kimi-k3-1-pro'}),quota)
  await assert.rejects(f.call({...config,provider:'maoe-kimi'}),quota)
  f.account=sha('foreign')
  f.free=500000
  await assert.rejects(f.call(),quota)
  f.account=accountSha256
  f.free=0
  for(const [p,e] of [
    [{approved:false}], [{expiresAt:iso(-1)}], [{expiresAt:iso(86400000)}],
    [{maxTokens:50001}], [{remainingTokens:50001}], [{remainingTokens:0}],
    [{approvedAt:'not-a-date'}],[{billingItem:'offline'}],[{evidenceSha256:sha('changed')}],
    [{accountSha256:sha('different')}],[{}, {billingItem:'batch'}],[{}, {covered:false}],
    [{},{reference:'missing'}],[{},{checkedAt:iso(-86400000)}],[{},{accountSha256:sha('other')}]
  ]){
    await f.approve(p,e)
    await assert.rejects(f.call(),quota)
  }
  await f.approve()
  await chmod(join(f.dir,'plan.json'),0o644)
  await assert.rejects(f.call(),quota)
  await chmod(join(f.dir,'plan.json'),0o600)
  await chmod(f.dir,0o755)
  await assert.rejects(f.call(),quota)
  await chmod(f.dir,0o700)
  const file=join(f.dir,'evidence.json')
  const dest=join(f.dir,'elsewhere')
  await writeFile(dest,await readFile(file),{mode:0o600})
  await rm(file)
  await symlink(dest,file)
  await assert.rejects(f.call(),quota)
  assert.equal(f.calls,0)
})
