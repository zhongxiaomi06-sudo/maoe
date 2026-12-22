import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {realpathSync} from 'node:fs'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import {installNativeModel, registerArk, STUDIO_COVERAGE_RETRY, STUDIO_EVIDENCE_APPEAL} from './native-model.mjs'
import {visualInput} from './kimi-acp.mjs'
import {STUDIO_TEST_ORDER} from './kimi.mjs'
import {linkedArk} from './linked-models.mjs'

const bin = process.env.DSH_BIN || '/opt/homebrew/bin/dsh'
let load
try {
  const resolve = createRequire(realpathSync(bin))
  if (resolve('@deepseek-ai/dsh-llm/package.json').version === '0.3.0-rc.4') {
    load = name => import(pathToFileURL(resolve.resolve('@deepseek-ai/' + name)))
  }
} catch {}
const integrated = {skip: !load && '需要 DSH 0.3.0-rc.4', timeout: 12000}
test('linked Ark credentials never register a billable route in the host DSH chat',integrated,async t=>{
  const {ctx}=await host(t)
  const key='synthetic-link-test-only'
  const route=await linkedArk(ctx,load,async ref=>{
    assert.equal(ref,'ARK_API_KEY')
    return key
  },registerArk)
  assert.equal(route.ready,true)
  assert.equal(await route.billingAccount(),createHash('sha256').update(key).digest('hex'))
  assert.equal(ctx.llm.listProviders().some(p=>p.id===route.provider),false)
  assert.equal(route.llm.listProviders().some(p=>p.id===route.provider),true)
  assert.equal(await route.check(),true)
})
const profile = (id, call) => ({
  id, name: id, via: 'offline', model: id + '-test', provider: 'mock-' + id, ready: true, call,
})

async function host(t, credentials = {configured: false}, resolve) {
  const {Context} = await load('cordis')
  const sdk = await load('dsh-llm')
  const {CredentialProvider} = await load('dsh-credentials')
  const root = new Context()
  t.after(() => root.fiber.dispose())
  await root.plugin(class FakeCredentials extends CredentialProvider {
    async describe(key) {
      assert.equal(key, 'ARK_API_KEY')
      return credentials
    }
    async resolve(ref) {
      if (!resolve) assert.fail('The test profile only permits status queries')
      assert.equal(ref, 'ARK_API_KEY')
      return resolve()
    }
  })
  await root.plugin(sdk.LlmRuntime)
  await root.plugin(await load('dsh-llm-pi-ai'), {})
  let ctx
  await root.plugin({
    name: 'native-proof', inject: ['llm', 'credentials', 'piAiProviders'],
    apply(child) { ctx = child },
  })
  assert.ok(ctx)
  return {ctx, sdk}
}

test('Host LLM keeps normal routes and dispatches three one-shot requests without tools or transcripts', integrated, async t => {
  const {ctx, sdk} = await host(t)
  const seen = []
  ctx.llm.registerAdapter(['unrelated'], new class extends sdk.LlmAdapter {
    async *stream() { yield {type: 'finish', reason: {kind: 'stop'}} }
  }())
  ctx.on('llm/stream', (options, next) => {
    seen.push(options)
    return next()
  })
  const calls = []
  const pool = ['deepseek','kimi','codex'].map(id => profile(id, async ({prompt}) => {
    calls.push({id, prompt})
    return {text: 'reply-' + id, input: 12, output: 2, model: 'recorded-' + id}
  }))
  const engine = await installNativeModel(ctx, load, pool)
  const replies = await Promise.all(pool.map(p => engine.dispatch(p.id, 'input-' + p.id)))
  for (const {id, provider} of pool) {
    const input = seen.find(r => r.provider === provider)
    assert.deepEqual(input.messages, [{role:'user', content:[{type:'text', text:'input-' + id}]}])
    assert.equal(input.system, undefined)
    assert.equal(input.tools, undefined)
    assert.equal(calls.find(c => c.id === id).prompt, 'input-' + id)
    const receipt = replies.find(c => c.id === id)
    assert.equal(receipt.code, null)
    assert.equal(receipt.childId, null)
    assert.equal(receipt.text, 'reply-' + id)
    assert.equal(receipt.responseModel, 'recorded-' + id)
    assert.equal(receipt.input, 12)
    assert.equal(receipt.output, 2)
    assert.equal(ctx.llm.providerRetryPolicy(provider).maxRetries, 0)
    // A copied prompt and even the original signal cannot replay the grant.
    const replay = await Array.fromAsync(ctx.llm.stream(input))
    assert.equal(replay.at(-1).reason.kind, 'error')
  }
  assert.equal(calls.length, 3)
  const other = await Array.fromAsync(ctx.llm.stream({provider:'unrelated', model:'test', messages:[]}))
  assert.equal(other.at(-1).reason.kind, 'stop')
})

// In-memory ACP boundary. Encode a one-pixel grayscale JPEG without starting a
// process or accessing any profile, journal, working directory or model.
const still = n => Buffer.from('ffd8ffdb004300' + n.toString(16).padStart(2,'0') + '01'.repeat(63) +
  'ffc0000b080001000101011100ffc400260001' + '00'.repeat(16) + '1001' + '00'.repeat(16) +
  'ffda0008010100003f003fffd9','hex')
const hash = bytes => createHash('sha256').update(bytes).digest('hex')

test('Kimi stills are copied into one private grant, not the host transcript or the next turn', integrated, async t => {
  const {ctx} = await host(t)
  const calls = [], seen = []
  ctx.on('llm/stream', (options, next) => { seen.push(options); return next() })
  const engine = await installNativeModel(ctx, load, [profile('kimi', async options => {
    calls.push(options)
    const {prompt, images} = options
    const hashes = images ? visualInput(prompt, images).hashes : [hash(still(3))]
    return {text:'verified', input:23, output:4, imageSha256:hashes}
  })])
  for (const expected of [[still(1),still(2)],[still(3)]]) {
    const images = expected.map(b => Buffer.from(b))
    const pending = engine.dispatch('kimi', 'read', undefined, {images})
    images[0].fill(0)
    images.reverse()
    const result = await pending
    assert.equal(result.code, null)
    assert.deepEqual(result.imageSha256, expected.map(hash))
    assert.deepEqual(calls.at(-1).images, expected)
    assert.equal(calls.at(-1).deep, false)
    const request = seen.at(-1)
    assert.deepEqual(request.messages, [{role:'user',content:[{type:'text',text:'read'}]}])
    assert.equal(request.images, undefined)
    assert.equal(request.tools, undefined)
    assert.ok(!JSON.stringify([request,result]).includes(expected[0].toString('base64')))
    const replay = await Array.fromAsync(ctx.llm.stream(request))
    assert.equal(replay.at(-1).reason.kind, 'error')
  }
  const ordinary = await engine.dispatch('kimi','text only')
  assert.equal(ordinary.code, null)
  assert.ok(!Object.hasOwn(calls.at(-1),'images'))
  assert.ok(!Object.hasOwn(ordinary,'imageSha256'))
  assert.equal(calls.length, 3)
})

test('Kimi stills cannot be forwarded, run at high effort or bypass the two-JPEG limit', integrated, async t => {
  const {ctx} = await host(t)
  let calls = 0
  const pool = ['deepseek','kimi','codex'].map(id => profile(id, async () => { calls++ }))
  const engine = await installNativeModel(ctx, load, pool)
  const a = still(1), tooBig = Buffer.concat([a.subarray(0,-2),Buffer.alloc(160*1024),a.subarray(-2)])
  for (const id of ['deepseek','codex']) {
    await assert.rejects(engine.dispatch(id,'reject',undefined,{images:[a]}), {code:'TOOL_DENIED'})
  }
  await assert.rejects(engine.dispatch('kimi','reject',undefined,{deep:true,images:[a]}), {code:'TOOL_DENIED'})
  for (const images of [[], [a,a,a], [tooBig], [a.subarray(1)], [a.subarray(0,-1)],
    [a.toString('base64')], [new Uint8Array(a)], 'file:///not-an-image']) {
    await assert.rejects(engine.dispatch('kimi','reject',undefined,{images}), {code:'TOOL_DENIED'})
  }
  const noCli = await installNativeModel(ctx, load, [profile('kimi', undefined)])
  await assert.rejects(noCli.dispatch('kimi','reject',undefined,{images:[a]}), {code:'TOOL_DENIED'})
  assert.equal(calls, 0)
})

test('Kimi stills need the exact ordered receipt, even after a paid, cancelled or interrupted turn', integrated, async t => {
  const {ctx} = await host(t)
  const images = [still(1),still(2)], [a,b] = images.map(hash)
  let calls = 0, ack
  const controller = new AbortController()
  const engine = await installNativeModel(ctx, load, [profile('kimi', async ({prompt}) => {
    calls++
    if (prompt === 'cancel') controller.abort()
    if (prompt === 'interrupted') throw Object.assign(Error('private'), {
      code:'TIMEOUT', observed:{partialInput:41,partialOutput:3,imageSha256:[a,b]},
    })
    return {text:'private answer', input:44, output:5, imageSha256:ack}
  })])
  for (ack of [undefined,[a],[b,a],[a,b,b],[a,hash(still(3))]]) {
    const result = await engine.dispatch('kimi','verify',undefined,{images})
    assert.deepEqual([result.code,result.text,result.input,result.output], ['PROTOCOL',null,44,5])
    assert.ok(!Object.hasOwn(result,'imageSha256'))
  }
  ack = [a,b]
  const cancelled = await engine.dispatch('kimi','cancel',controller.signal,{images})
  assert.deepEqual([cancelled.code,cancelled.input,cancelled.output], ['CANCELLED',44,5])
  const partial = await engine.dispatch('kimi','interrupted',undefined,{images})
  assert.deepEqual([partial.code,partial.partialInput,partial.partialOutput], ['TIMEOUT',41,3])
  assert.doesNotMatch(JSON.stringify([cancelled,partial]), /private|imageSha256/)
  assert.equal(calls, 7)
})

test('Studio tests use a one-shot Kimi-only grant without changing ordinary or visual budgets', integrated, async t => {
  const {ctx}=await host(t)
  const seen=[], calls=[]
  ctx.on('llm/stream',(opts,next)=>{ seen.push(opts); return next() })
  const pool=['deepseek','codex','kimi'].map(id=>profile(id,async options=>{
    calls.push(options)
    if(options.prompt==='fail')throw Object.assign(Error('private-message'),{
      code:'LIMIT',observed:{partialInput:24,partialOutput:17,raw:'private-content'},
    })
    return {text:'X'.repeat(options.prompt==='overflow'?10001:10000),input:55,output:77}
  }))
  const engine=await installNativeModel(ctx,load,pool)
  const grant={deep:false,[STUDIO_TEST_ORDER]:true}
  for(const [id,extra] of [['codex',{}],['deepseek',{}],['kimi',{deep:true}],
    ['kimi',{images:[still(1)]}],['kimi',{[STUDIO_TEST_ORDER]:'true'}]]) {
    await assert.rejects(engine.dispatch(id,'write',undefined,{...grant,...extra}),{code:'TOOL_DENIED'})
  }
  const noCli=await installNativeModel(ctx,load,[profile('kimi',undefined)])
  await assert.rejects(noCli.dispatch('kimi','write',undefined,grant),{code:'TOOL_DENIED'})
  assert.equal(calls.length,0)
  const reply=await engine.dispatch('kimi','write',undefined,grant)
  assert.deepEqual([reply.code,reply.text?.length],[null,10000])
  assert.equal(calls[0][STUDIO_TEST_ORDER],true)
  assert.equal(calls[0].deep,false)
  assert.equal(seen[0][STUDIO_TEST_ORDER],undefined)
  assert.equal(seen[0].maxTokens,6144)
  assert.equal(seen[0].tools,undefined)
  const replay=await Array.fromAsync(ctx.llm.stream(seen[0]))
  assert.equal(replay.at(-1).reason.kind,'error')
  const partial=await engine.dispatch('kimi','fail',undefined,grant)
  assert.deepEqual([partial.code,partial.text,partial.partialInput,partial.partialOutput],
    ['LIMIT',null,24,17])
  assert.doesNotMatch(JSON.stringify(partial),/private/)
  const over=await engine.dispatch('kimi','overflow',undefined,grant)
  assert.deepEqual([over.code,over.text,over.input,over.output],['LIMIT',null,55,77])
  const ordinary=await engine.dispatch('kimi','ordinary',undefined,{STUDIO_TEST_ORDER:true})
  assert.deepEqual([ordinary.code,ordinary.text],['PROTOCOL',null])
  assert.equal(calls.at(-1)[STUDIO_TEST_ORDER],undefined)
  assert.equal(seen.at(-1).maxTokens,512)
  assert.equal(calls.length,4)
})

test('high effort is a one-shot choice, accepts a larger prompt and never bleeds into normal tasks', integrated, async t => {
  const {ctx} = await host(t)
  const calls = []
  const engine = await installNativeModel(ctx, load, [profile('codex', async ({prompt, deep}) => {
    calls.push({prompt, deep})
    return {text: '答'.repeat(6000),input:19,output:7}
  })])
  assert.equal(engine.profiles[0].deepEffort, 'high')
  const prompt = '问'.repeat(16384)
  await assert.rejects(engine.dispatch('codex', prompt), {code:'LIMIT'})
  await assert.rejects(engine.dispatch('codex', prompt, undefined, {deep:1}), {code:'PROTOCOL'})
  await assert.rejects(engine.dispatch('codex', prompt + 'x', undefined, {deep:true}), {code:'LIMIT'})
  assert.equal(calls.length, 0)
  const full = await engine.dispatch('codex', prompt, undefined, {deep:true})
  assert.equal(full.code, null)
  assert.equal(full.text.length, 6000)
  const small = await engine.dispatch('codex', '执行')
  assert.equal(small.code, 'PROTOCOL')
  assert.deepEqual([small.input,small.output,small.text],[19,7,null])
  assert.deepEqual(calls, [{prompt, deep:true}, {prompt:'执行', deep:false}])
})

test('CLI receipt arriving during cancellation keeps actual counts and drops the answer', integrated, async t => {
  const {ctx} = await host(t)
  const controller = new AbortController()
  const engine = await installNativeModel(ctx, load, [profile('codex', async () => {
    controller.abort()
    return {text: 'private answer', input:21, output:5}
  })])
  const result = await engine.dispatch('codex', 'stop', controller.signal)
  assert.deepEqual([result.code,result.input,result.output,result.text],['CANCELLED',21,5,null])
  assert.doesNotMatch(JSON.stringify(result),/private answer/)
})

test('Host middleware cannot add a prior message or tool to the approved CLI input', integrated, async t => {
  const {ctx} = await host(t)
  let calls = 0
  const pool = [profile('kimi', async () => { calls++ })]
  const engine = await installNativeModel(ctx, load, pool)
  ctx.on('llm/stream', (options, next) => {
    if (options.messages[0].content[0].text === 'case A') options.tools = [{name:'unexpected'}]
    else options.messages.push({role:'user', content:[{type:'text', text:'unexpected'}]})
    return next()
  })
  for (const text of ['case A','case B']) {
    const result = await engine.dispatch('kimi', text)
    assert.equal(result.code, 'TOOL_DENIED')
    assert.equal(result.text, null)
  }
  assert.equal(calls, 0)
})

test('Cancellation, provider failure and unknown usage cannot silently become a successful free call', integrated, async t => {
  const {ctx} = await host(t)
  let attempts = 0
  const engine = await installNativeModel(ctx, load, [profile('codex', async ({prompt}) => {
    attempts++
    if (prompt === 'failure') throw Object.assign(Error('private diagnostic'), {code:'AUTH'})
    return {text:'ok', input:0, output:null}
  })])
  const cancelled = await engine.dispatch('codex', 'stop', AbortSignal.abort())
  assert.equal(cancelled.code, 'CANCELLED')
  assert.equal(attempts, 0)
  const error = await engine.dispatch('codex', 'failure')
  assert.equal(error.code, 'AUTH')
  assert.doesNotMatch(JSON.stringify(error), /private diagnostic/)
  assert.equal(attempts,1)
  const unmetered = await engine.dispatch('codex','no usage')
  assert.equal(unmetered.output, null)
  assert.equal(unmetered.input, null)
  assert.equal(attempts,2)
})

test('A synthetic host reply cannot pass as a completed CLI call', integrated, async t => {
  const {ctx} = await host(t)
  let calls = 0
  const engine = await installNativeModel(ctx, load, [profile('codex', async () => { calls++ })])
  ctx.on('llm/stream', async function* () {
    yield {type:'text-delta', index:0, text:'pretend-complete'}
    yield {type:'finish', reason:{kind:'stop'}}
  })
  const result = await engine.dispatch('codex', 'test')
  assert.equal(result.code, 'PROTOCOL')
  assert.equal(result.text, null)
  assert.equal(calls, 0)
})

test('grant for a truncated coverage check increases only its text-only Ark output bound', integrated, async t => {
  const {ctx}=await host(t)
  const seen=[]
  const route={...profile('deepseek'),provider:'maoe-ark',llm:{
    prepareCall:async config=>{seen.push(config);throw Error('offline probe')}
  }}
  const engine=await installNativeModel(ctx,load,[route,profile('kimi',()=>assert.fail('no CLI'))])
  const grant={[STUDIO_COVERAGE_RETRY]:true}
  await engine.dispatch('deepseek','brief',undefined,{STUDIO_COVERAGE_RETRY:true})
  await engine.dispatch('deepseek','brief',undefined,grant)
  for(const [id,args] of [['kimi',grant],['deepseek',{...grant,deep:true}],['deepseek',{...grant,images:[]}]]){
    await assert.rejects(engine.dispatch(id,'brief',undefined,args),{code:'TOOL_DENIED'})
  }
  await engine.dispatch('deepseek','facts',undefined,{[STUDIO_EVIDENCE_APPEAL]:true})
  await assert.rejects(engine.dispatch('deepseek','facts',undefined,{...grant,[STUDIO_EVIDENCE_APPEAL]:true}),{code:'TOOL_DENIED'})
  assert.deepEqual(seen.map(x=>x.maxTokens),[512,2048,1536])
})

test('DSH pi-ai registers the active profile route with a bounded prepared call and no key lookup', integrated, async t => {
  const {ctx} = await host(t, {configured:true,source:'file'})
  const route = await registerArk(ctx, load)
  assert.ok(route.ready)
  const prepared = await ctx.llm.prepareCall({provider:route.provider, model:route.model, maxTokens:512})
  assert.equal(prepared.retryPolicy.maxRetries, 0)
  assert.equal(prepared.config.reasoningEffort, 'off')
  assert.equal((await registerArk(ctx, load)).ready, false)
})

test('independent self-check never activates external providers', integrated, async t => {
  const before=process.env.MAOE_TEST_HOME
  t.after(()=>{
    if (before===undefined) delete process.env.MAOE_TEST_HOME
    else process.env.MAOE_TEST_HOME=before
  })
  process.env.MAOE_TEST_HOME='isolated-fixture'
  const engine=await installNativeModel({},load)
  assert.deepEqual(engine.profiles.map(p=>p.ready),[false,false,false])
  for(const id of ['deepseek','codex','kimi']) {
    await assert.rejects(engine.dispatch(id,'offline'),{code:'UNAVAILABLE'})
  }
})

test('independent Ark route ignores other credential sources and never opens an older profile', integrated, async t=>{
  const previous=process.env.MAOE_ARK_PROFILE
  t.after(()=>{
    if(previous===undefined)delete process.env.MAOE_ARK_PROFILE
    else process.env.MAOE_ARK_PROFILE=previous
  })
  process.env.MAOE_ARK_PROFILE='1'
  const info={configured:false}
  const {ctx}=await host(t,info)
  const forbidden=()=>assert.fail('unexpected profile lookup')
  assert.equal((await registerArk(ctx,forbidden)).ready,false)
  Object.assign(info,{configured:true,source:'env'})
  assert.equal((await registerArk(ctx,forbidden)).ready,false)
})

test('current profile Ark streaming and high effort use mocked transport and stop on revoked access', integrated, async t=>{
  const info={configured:true,source:'file'}
  const {ctx}=await host(t,info,async()=>({value:'synthetic-example',source:info.source}))
  const route=await registerArk(ctx)
  assert.equal(route.ready,true)
  assert.equal(await route.billingAccount(),createHash('sha256').update('synthetic-example').digest('hex'))
  const engine = await installNativeModel(ctx, load, [route])
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push({url, options})
    const frame = data => 'data: ' + JSON.stringify({id:'fixture', model:'example', ...data}) + '\n\n'
    return new Response(
      frame({choices:[{index:0, delta:{role:'assistant', content:'answer'}, finish_reason:null}]}) +
      frame({choices:[{index:0, delta:{}, finish_reason:'stop'}],
        usage:{prompt_tokens:10,completion_tokens:2,total_tokens:12}}) +
      'data: [DONE]\n\n', {headers:{'content-type':'text/event-stream'}})
  })
  const receipt = await engine.dispatch('deepseek','Only this request')
  assert.equal(receipt.code, null)
  assert.equal(receipt.text, 'answer')
  assert.equal(receipt.input, 10)
  assert.equal(receipt.output, 2)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].url, 'https://ark.cn-beijing.volces.com/api/v3/chat/completions')
  const headers = new Headers(requests[0].options.headers)
  assert.equal(headers.get('authorization'), 'Bearer synthetic-example')
  const body = JSON.parse(requests[0].options.body)
  assert.equal(body.tools?.length || 0, 0)
  assert.deepEqual(body.messages, [{role:'user', content:[{type:'text', text:'Only this request'}]}])
  assert.equal(body.thinking.type, 'disabled')
  assert.equal(body.model, 'deepseek-v4-1-flash-261214')
  assert.equal(body.reasoning_effort, undefined)
  assert.equal(body.max_tokens, 512)
  assert.equal(JSON.stringify(receipt).includes('synthetic-example'), false)
  const research = await engine.dispatch('deepseek','Deep input',undefined,{deep:true})
  assert.equal(research.code, null)
  const deep = JSON.parse(requests[1].options.body)
  assert.equal(deep.model, body.model)
  assert.equal(deep.max_tokens, 16384)
  assert.equal(deep.thinking.type, 'enabled')
  assert.equal(deep.reasoning_effort, 'high')
  assert.equal(deep.tools?.length || 0, 0)
  info.source='env'
  await assert.rejects(route.billingAccount(),{code:'MISSING_KEY'})
  info.configured = false
  const result = await engine.dispatch('deepseek','local only')
  assert.equal(result.code, 'MISSING_KEY')
  assert.equal(requests.length, 2)
  assert.ok(!JSON.stringify(engine.profiles).includes('synthetic-example'))
})
