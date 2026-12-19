import assert from 'node:assert/strict'
import {test} from 'node:test'
import {realpathSync} from 'node:fs'
import {mkdir, mkdtemp, readFile, readdir, rm, writeFile} from 'node:fs/promises'
import {createRequire} from 'node:module'
import {homedir, tmpdir} from 'node:os'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {installNativeModel, registerArk} from './native-model.mjs'

const bin = process.env.DSH_BIN || '/opt/homebrew/bin/dsh'
let load
try {
  const resolve = createRequire(realpathSync(bin))
  if (resolve('@deepseek-ai/dsh-llm/package.json').version === '0.3.0-rc.4') {
    load = name => import(pathToFileURL(resolve.resolve('@deepseek-ai/' + name)))
  }
} catch {}
const integrated = {skip: !load && '需要 DSH 0.3.0-rc.4', timeout: 12000}
const profile = (id, call) => ({
  id, name: id, via: 'offline', model: id + '-test', provider: 'mock-' + id, ready: true, call,
})

async function host(t, credentials = {configured: false}) {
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
    async resolve() { assert.fail('The test profile only permits status queries') }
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

test('DSH pi-ai registers the active profile route with a bounded prepared call and no key lookup', integrated, async t => {
  const {ctx} = await host(t, {configured:true,source:'file'})
  const route = await registerArk(ctx, load)
  assert.ok(route.ready)
  const prepared = await ctx.llm.prepareCall({provider:route.provider, model:route.model, maxTokens:512})
  assert.equal(prepared.retryPolicy.maxRetries, 0)
  assert.equal(prepared.config.reasoningEffort, 'off')
  assert.equal((await registerArk(ctx, load)).ready, false)
})

test('Opt-in original profile is read-only, isolated and stops on activation of the current credential', integrated, async t => {
  const home = await mkdtemp(join(tmpdir(), 'maoe-native-model-'))
  const previous = {HOME:process.env.HOME, MAOE_ARK_PROFILE:process.env.MAOE_ARK_PROFILE}
  t.after(async () => {
    for (const [key,value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key]
      else process.env[key] = value
    }
    await rm(home, {recursive:true, force:true})
  })
  process.env.HOME = home
  assert.equal(homedir(), home)
  const dir = join(home, '.dsh')
  const fake = 'ARK_API_KEY: synthetic-example\n'
  await mkdir(dir, {mode:0o700})
  const path = join(dir,'.credentials.yaml')
  await writeFile(path, fake, {mode:0o600,flag:'wx'})
  const info = {configured:false}
  const {ctx} = await host(t, info)
  delete process.env.MAOE_ARK_PROFILE
  assert.equal((await registerArk(ctx,load)).ready, false)
  process.env.MAOE_ARK_PROFILE = '1'
  const route = await registerArk(ctx,load)
  assert.ok(route.ready)
  assert.ok(!ctx.llm.listProviders().some(p => p.id === route.provider))
  const prepared = await route.llm.prepareCall({provider:route.provider, model:route.model,maxTokens:512})
  assert.equal(prepared.retryPolicy.maxRetries, 0)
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
  assert.equal(body.max_tokens, 512)
  assert.equal(JSON.stringify(receipt).includes('synthetic-example'), false)
  info.configured = true
  const result = await engine.dispatch('deepseek','local only')
  assert.equal(result.code, 'MISSING_KEY')
  assert.equal(requests.length, 1)
  assert.equal(await readFile(path, 'utf8'), fake)
  assert.deepEqual(await readdir(dir), ['.credentials.yaml'])
  assert.ok(!JSON.stringify(engine.profiles).includes('synthetic-example'))
})
