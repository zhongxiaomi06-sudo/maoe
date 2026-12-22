import {legacyBin} from './legacy-bin.mjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import { constants, promises as fs, realpathSync } from 'node:fs'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'
import { installDeepSeek } from './deepseek.mjs'

const bin = legacyBin
let require
try { require = createRequire(realpathSync(bin)) } catch {}
const offline = { skip: !require && '需要本机 DSH 发行包' }
const load = name => import(pathToFileURL(require.resolve('@deepseek-ai/' + name)))
const doc = 'version: 1\nrefs:\n  ARK_API_KEY: ark-dummy\n  DEEPSEEK_API_KEY: direct-dummy\n'

function sse() {
  const frame = data => 'data: ' + JSON.stringify({ id: 'fixture', model: 'response-model', ...data }) + '\n\n'
  return new Response(
    frame({ choices: [{ index: 0, delta: { role: 'assistant', content: 'fixture' }, finish_reason: null }] }) +
    frame({ choices: [{ index: 0, delta: {}, finish_reason: 'stop' }],
      usage: { prompt_tokens: 4, completion_tokens: 3, total_tokens: 7 } }) +
    'data: [DONE]\n\n', { headers: { 'content-type': 'text/event-stream' } })
}

async function setup(t, direct = false) {
  const { Context } = await load('cordis')
  const { LlmRuntime, createUserMessage } = await load('dsh-llm')
  const root = new Context()
  const fixture = { yaml: doc, mode: 0o600, requests: [], respond: sse }
  const orig = process.env.MAOE_DEEPSEEK_DIRECT
  process.env.MAOE_DEEPSEEK_DIRECT = direct ? '1' : '0'
  t.after(async () => {
    if (orig === undefined) delete process.env.MAOE_DEEPSEEK_DIRECT
    else process.env.MAOE_DEEPSEEK_DIRECT = orig
    await root.fiber.dispose()
  })
  t.mock.method(fs, 'realpath', async path => fixture.alias ? path + '-alias' : path)
  t.mock.method(fs, 'lstat', async path => {
    assert.match(path, /\.maoe-independent(?:\/profile)?$/)
    return { isDirectory: () => !fixture.linked, uid: process.getuid(), mode: 0o700 }
  })
  t.mock.method(fs, 'open', async (path, flags) => {
    assert.match(path, /\.maoe-independent\/profile\/\.credentials\.yaml$/)
    assert.ok(flags & constants.O_NOFOLLOW)
    return {
      stat: async () => ({ isFile: () => true, uid: process.getuid(), mode: fixture.mode, size: 100, nlink: fixture.nlink ?? 1 }),
      readFile: async () => fixture.yaml, close: async () => {},
    }
  })
  const transport = t.mock.method(globalThis, 'fetch', async (url, opts) => {
    fixture.requests.push({ url, opts })
    return fixture.respond()
  })
  await root.plugin(LlmRuntime)
  fixture.install = () => installDeepSeek(root, load)
  fixture.query = async ({ provider, model, options }) => {
    const signal = AbortSignal.timeout(3000)
    const call = await root.llm.prepareCall({ provider, model, ...options, maxTokens: 512 }, signal)
    assert.equal(call.retryPolicy.maxRetries, 0)
    const messages = [createUserMessage({ source: { kind: 'user' }, content: [{ type: 'text', text: 'test' }] })]
    const result = []
    for await (const chunk of call.stream({ ...call.config, messages, system: 'test', signal })) result.push(chunk)
    assert.equal(globalThis.fetch, transport)
    return result
  }
  return fixture
}

for (const direct of [false, true]) {
  const provider = direct ? 'deepseek-official' : 'ark'
  test('真实 DSH + 离线 SSE · ' + provider, offline, async t => {
    const data = await setup(t, direct)
    const route = await data.install()
    assert.equal(route.provider, provider)
    assert.equal(route.ready, true)
    assert.doesNotMatch(JSON.stringify(route), /dummy/)
    const chunks = await data.query(route)
    assert.equal(data.requests.length, 1)
    const [{ url, opts }] = data.requests
    assert.equal(String(url), direct ? 'https://api.deepseek.com/chat/completions' :
      'https://ark.cn-beijing.volces.com/api/v3/chat/completions')
    assert.equal(opts.redirect, 'error')
    assert.equal(opts.headers.get('authorization'), direct ? 'Bearer direct-dummy' : 'Bearer ark-dummy')
    const body = JSON.parse(opts.body)
    assert.equal(body.model, route.model)
    assert.equal(body.max_tokens, 512)
    assert.equal(body.thinking.type, 'disabled')
    assert.ok(body.stream)
    assert.equal(body.tools, undefined)
    assert.equal(chunks.at(-1).reason.kind, 'stop')
    assert.equal(chunks.find(c => c.type === 'text-delta').text, 'fixture')
    assert.equal(chunks.find(c => c.type === 'usage').usage.outputTokens, 3)
    if (!direct) assert.equal(chunks.at(-1).replayState.response.responseModel, 'response-model')

    data.respond = () => new Response('{"error":{"message":"ark-dummy direct-dummy"}}', { status: 503 })
    const failed = await data.query(route)
    assert.equal(failed.at(-1).reason.kind, 'error')
    assert.doesNotMatch(JSON.stringify(failed), /dummy/)
    assert.equal(data.requests.length, 2)
    data.yaml = 'version: 1\n'
    assert.equal((await data.query(route)).at(-1).reason.kind, 'error')
    assert.equal(data.requests.length, 2)
  })

  test('缺失、格式错误、权限过宽时禁止回退 · ' + provider, offline, async t => {
    const data = await setup(t, direct)
    data.yaml = doc.replace(direct ? 'DEEPSEEK_API_KEY' : 'ARK_API_KEY', 'OTHER')
    assert.equal((await data.install()).ready, false)
    data.yaml = 'invalid private data: ['
    assert.equal((await data.install()).ready, false)
    data.yaml = doc
    data.mode = 0o644
    assert.equal((await data.install()).ready, false)
    data.mode = 0o600
    data.nlink = 2
    assert.equal((await data.install()).ready, false)
    data.nlink = 1
    data.alias = true
    assert.equal((await data.install()).ready, false)
    data.alias = false
    data.linked = true
    assert.equal((await data.install()).ready, false)
    assert.equal(data.requests.length, 0)
  })
}

test('会审以外的请求保持原样，未授权模型不会触发传输', offline, async t => {
  const data = await setup(t)
  const route = await data.install()
  const waiting = Promise.withResolvers()
  const release = Promise.withResolvers()
  data.respond = () => {
    if (data.requests.length === 1) {
      waiting.resolve()
      return release.promise
    }
    return new Response('unrelated fixture')
  }
  const pending = data.query(route)
  await Promise.race([waiting.promise, pending])
  try {
    const response = await fetch('https://offline.invalid/not-a-real-request', { method: 'GET' })
    assert.equal(await response.text(), 'unrelated fixture')
    assert.equal(data.requests[1].opts.redirect, undefined)
  } finally {
    release.resolve(sse())
  }
  assert.equal((await pending).at(-1).reason.kind, 'stop')
  assert.equal(data.requests.length, 2)
  await assert.rejects(data.query({ ...route, model: 'unknown-model' }))
  assert.equal(data.requests.length, 2)
})
