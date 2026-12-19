// Single bounded RequestUserInput via the running DSH host. No agent preset,
// parent transcript, tool registry, retry loop or global stream interceptor.
import {callCodex, probeCodex} from './codex.mjs'
import {callKimi, probeKimi} from './kimi.mjs'
import {readKey} from './deepseek.mjs'

const noRetry = {mode: 'normal', maxRetries: 0}
const ark = {
  id: 'deepseek', name: 'DeepSeek', provider: 'maoe-ark',
  model: 'deepseek-v4-1-flash-261017', via: '火山方舟 · DSH pi-ai',
}
const key = 'ARK_API_KEY'
const codeSet = new Set(['AUTH', 'QUOTA', 'TIMEOUT', 'NETWORK', 'TOOL_DENIED', 'LIMIT',
  'UNAVAILABLE', 'PROTOCOL', 'RATE_LIMIT', 'CANCELLED', 'MISSING_KEY', 'EMPTY_RESPONSE'])
const problem = code => Object.assign(Error(code), {code})
const count = n => Number.isSafeInteger(n) && n > 0 ? n : null
const modelName = s => typeof s === 'string' && /^[a-z0-9./:_-]{1,90}$/i.test(s) ? s : null

function codeOf(error) {
  if (codeSet.has(error?.code)) return error.code
  if (error?.code === 'MISSING_CREDENTIAL') return 'MISSING_KEY'
  if (error?.code === 'TRANSPORT') return 'NETWORK'
  if (error?.status === 401 || error?.status === 403) return 'AUTH'
  if (error?.status === 429) return 'RATE_LIMIT'
  if (error?.status === 402) return 'QUOTA'
  return 'PROTOCOL'
}

async function arkEnabled(ctx) {
  const info = await ctx.credentials.describe(key)
  return info.configured === true && info.source === 'file'
}

function arkProfile() {
  return {
    displayName: 'MAOE · 火山方舟', apiKeyEnv: key, api: 'openai-completions',
    baseURL: 'https://ark.cn-beijing.volces.com/api/v3',
    timeoutMs: 60_000, streamIdleTimeoutMs: 60_000, retryPolicy: noRetry,
    models: [{id: ark.model, reasoningEfforts: {off: null, high: 'high'}}],
    reasoning: 'off',
    compat: {
      thinkingFormat: 'deepseek', supportsReasoningEffort: false, supportsStore: false,
      supportsDeveloperRole: false, supportsUsageInStreaming: true, maxTokensField: 'max_tokens',
    },
  }
}

// dsh-credentials-local can migrate an older file in place during startup,
// even with watch:false. For this opt-in fallback use its official parser in
// memory, with strictly read-only file access and just one allowed reference.
async function previousArk(ctx, load) {
  const {parseCredentialsDocument, renderFlatLayoutMigration} = await load('dsh-credentials-local')
  const parse = (text, path) => parseCredentialsDocument(renderFlatLayoutMigration(text) ?? text, path)
  const get = () => readKey(parse, key)
  if (!await get()) return {...ark, ready: false}
  const {CredentialProvider} = await load('dsh-credentials')
  const {LlmRuntime} = await load('dsh-llm')
  const scope = ctx.isolate('credentials').isolate('settings').isolate('authorization')
    .isolate('llm').isolate('piAiProviders')
  await scope.plugin(class PreviousCredential extends CredentialProvider {
    async resolve(ref) {
      if (ref !== key || (await ctx.credentials.describe(key)).configured) return
      const value = await get()
      return value ? {value, source: 'file'} : undefined
    }
    async readRecord() { return undefined }
    async listRecords() { return [] }
  })
  await scope.plugin(LlmRuntime)
  await scope.plugin(await load('dsh-llm-pi-ai'), {providers: {[ark.provider]: arkProfile()}})
  let llm
  await scope.plugin({
    name: 'maoe-private-ark', inject: ['llm'],
    apply(child) { llm = child.llm },
  })
  return {...ark, via: '火山方舟 · 原 DSH 只读授权', llm,
    ready: Boolean(llm?.listProviders().some(p => p.id === ark.provider)),
    check: async () => !(await ctx.credentials.describe(key)).configured}
}

// The active profile has priority. Never replace a different route, fall back
// after a provider error, or accept a project .env as a payment channel.
export async function registerArk(ctx, load) {
  const info = await ctx.credentials.describe(key)
  if (!info.configured && process.env.MAOE_ARK_PROFILE === '1') return previousArk(ctx, load)
  if (!info.configured || info.source !== 'file' ||
      ctx.llm.listProviders().some(p => p.id === ark.provider)) return {...ark, ready: false}
  ctx.piAiProviders.register(ark.provider, arkProfile())
  return {...ark, ready: ctx.llm.listProviders().some(p => p.id === ark.provider),
    check: () => arkEnabled(ctx)}
}

async function routes(ctx, load) {
  const off = {ready: false, model: '未配置', via: '未就绪'}
  const [deepseek, kimi, codex] = await Promise.all([
    registerArk(ctx, load).catch(() => ({...ark, ready: false})),
    probeKimi().catch(() => off), probeCodex().catch(() => off),
  ])
  return [
    deepseek,
    {...kimi, id: 'kimi', name: 'Kimi', provider: 'maoe-kimi', call: callKimi},
    {...codex, id: 'codex', name: 'Codex', provider: 'maoe-codex', call: callCodex},
  ]
}

// The CLI login belongs to its official client. Register the adapter only for
// this plugin's lifetime. An unrelated DSH turn cannot spend a CLI login by
// naming the provider: it also needs the one-use grant and exact request.
function cliAdapter(sdk, route, grants) {
  return new class extends sdk.LlmAdapter {
    providerRetryPolicy() { return sdk.resolveRetryPolicy(noRetry, 'MAOE') }
    async *stream(options) {
      const grant = grants.get(options.signal)
      if (!grant || grant.route !== route) throw problem('TOOL_DENIED')
      grants.delete(options.signal)
      const {signal, messages, model} = options
      const first = messages[0]
      if (options.provider !== route.provider || model !== route.model ||
          options.tools?.length || options.system || options.toolHistory ||
          messages.length !== 1 || first.role !== 'user' || first.source !== undefined ||
          first.content.length !== 1 || first.content[0].type !== 'text' ||
          first.content[0].text !== grant.prompt) {
        grant.code = 'TOOL_DENIED'
        throw problem(grant.code)
      }
      signal.throwIfAborted()
      let result
      try { result = await route.call({prompt: grant.prompt, model, signal}) }
      catch (err) {
        grant.code = codeOf(err)
        throw problem(grant.code)
      }
      signal.throwIfAborted()
      const text = result?.text
      if (typeof text !== 'string' || !text.trim() || text.length > 4500) throw problem('PROTOCOL')
      grant.reply = text.trim()
      grant.responseModel = modelName(result.model)
      grant.input = count(result.input)
      grant.output = count(result.output)
      yield {type: 'block-start', index: 0, blockType: 'text'}
      yield {type: 'text-delta', index: 0, text}
      yield {type: 'block-end', index: 0, block: {type: 'text', text}}
      if (grant.input && grant.output) {
        yield {type: 'usage', usage: {inputTokens: grant.input, outputTokens: grant.output}}
      }
      yield {type: 'finish', reason: {kind: 'stop'}}
    }
  }()
}

async function collect(sdk, prepared, grant, signal) {
  const messages = [{role: 'user', content: [{type: 'text', text: grant.prompt}]}]
  const assembler = new sdk.BlockAssembler()
  let finished = false, metered = false
  const request = {...prepared.config, signal, messages}
  // A CLI adapter checks the exact request against its one-use grant. For the
  // native pi-ai route, freeze the one-shot input before DSH runs middleware.
  if (!grant.route.call) {
    Object.freeze(messages[0].content[0])
    Object.freeze(messages[0].content)
    Object.freeze(messages[0])
    Object.freeze(messages)
    Object.freeze(request)
  }
  for await (const chunk of prepared.stream(request)) {
    signal.throwIfAborted()
    if (finished) throw problem('PROTOCOL')
    if (chunk.type === 'tool-call-delta' || chunk.blockType === 'tool-call' ||
        chunk.block?.type === 'tool-call') throw problem('TOOL_DENIED')
    if (chunk.type === 'usage') {
      if (metered) throw problem('PROTOCOL')
      metered = true
      const {inputTokens, cacheReadTokens = 0, cacheWriteTokens = 0, outputTokens} = chunk.usage
      const parts = [inputTokens, cacheReadTokens, cacheWriteTokens]
      if (parts.every(x => Number.isSafeInteger(x) && x >= 0)) {
        grant.input = count(inputTokens + cacheReadTokens + cacheWriteTokens)
      }
      grant.output = count(outputTokens)
    }
    if (chunk.type === 'finish') {
      finished = true
      const {kind, failure} = chunk.reason
      if (kind !== 'stop') throw problem(kind === 'max-tokens' ? 'LIMIT' : codeOf(failure))
      grant.responseModel ||= modelName(chunk.replayState?.response?.responseModel)
    }
    assembler.push(chunk)
  }
  signal.throwIfAborted()
  if (!finished) throw problem('PROTOCOL')
  const text = assembler.blocks().filter(b => b.type === 'text').map(b => b.text).join('').trim()
  if (!text || text.length > 4500 || (grant.route.call && grant.reply !== text)) throw problem('PROTOCOL')
  return text
}

export async function installNativeModel(ctx, load, fixture) {
  const sdk = await load('dsh-llm')
  const pool = fixture === undefined ? await routes(ctx, load) : fixture
  const grants = new WeakMap()
  const busy = new Set()
  for (const route of pool) {
    if (route.ready && route.call) {
      ctx.llm.registerAdapter([route.provider], cliAdapter(sdk, route, grants))
    }
  }
  const profiles = pool.map(({id, name, via, provider, model, ready}) =>
    ({id, name, via, provider, model, ready}))
  async function dispatch(id, prompt, abort = new AbortController().signal) {
    const route = pool.find(r => r.id === id)
    if (!route?.ready || busy.has(route.provider)) throw problem('UNAVAILABLE')
    if (typeof prompt !== 'string' || !prompt.trim() || prompt.includes('\0') ||
        prompt.length > 9000 || Buffer.byteLength(prompt) > 24576) throw problem('LIMIT')
    const {provider, model} = route
    const signal = AbortSignal.any([abort, AbortSignal.timeout(100_000)])
    const grant = {route, prompt, code: null, responseModel: null, input: null, output: null}
    const start = Date.now()
    busy.add(provider)
    let text = null
    try {
      signal.throwIfAborted()
      if (route.check && !await route.check()) throw problem('MISSING_KEY')
      const prepared = await (route.llm || ctx.llm).prepareCall({provider, model, maxTokens: 512}, signal)
      if (prepared.config.provider !== provider || prepared.config.model !== model ||
          prepared.retryPolicy.mode !== 'normal' || prepared.retryPolicy.maxRetries !== 0) {
        throw problem('UNAVAILABLE')
      }
      signal.throwIfAborted()
      if (route.call) grants.set(signal, grant)
      text = await collect(sdk, prepared, grant, signal)
    } catch (err) {
      grant.code = abort.aborted ? 'CANCELLED' : signal.aborted ? 'TIMEOUT' : grant.code || codeOf(err)
    } finally {
      grants.delete(signal)
      busy.delete(provider)
    }
    return {id, provider, model, responseModel: grant.responseModel, childId: null,
      input: grant.input, output: grant.output, ms: Date.now() - start, text, code: grant.code}
  }
  return {profiles, dispatch}
}
