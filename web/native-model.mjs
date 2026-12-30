// Single bounded RequestUserInput via the running DSH host. No agent preset,
// parent transcript, tool registry, retry loop or global stream interceptor.
import {createHash} from 'node:crypto'
import {callCodex, probeCodex} from './codex.mjs'
import {codexProject, codexProjectLimit, STUDIO_NATIVE} from './codex-work.mjs'
import {callKimi, probeKimi, STUDIO_TEST_LIMIT, STUDIO_TEST_ORDER} from './kimi.mjs'
import {readKey} from './deepseek.mjs'
import {protectArkRuntime} from './ark-plan.mjs'

const noRetry = {mode: 'normal', maxRetries: 0}
// Internal only. A browser-supplied string cannot increase an ordinary request.
export const STUDIO_COVERAGE_RETRY=Symbol('studio-coverage-retry')
export const STUDIO_EVIDENCE_APPEAL=Symbol('studio-evidence-appeal')
const ark = {
  id: 'deepseek', name: 'DeepSeek', provider: 'maoe-ark',
  model: 'deepseek-v4-1-flash-261214', via: '火山方舟 · DSH pi-ai',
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

function accountHash(value) {
  if (typeof value!=='string'||value.length<12) throw problem('MISSING_KEY')
  return createHash('sha256').update(value).digest('hex')
}

function arkProfile() {
  return {
    displayName: 'MAOE · 火山方舟', apiKeyEnv: key, api: 'openai-completions',
    baseURL: 'https://ark.cn-beijing.volces.com/api/v3',
    timeoutMs: 540_000, streamIdleTimeoutMs: 60_000, retryPolicy: noRetry,
    models: [{id: ark.model, reasoningEfforts: {off: null, high: 'high'}}],
    reasoning: 'off',
    compat: {
      thinkingFormat: 'deepseek', supportsReasoningEffort: true, supportsStore: false,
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
    billingAccount:async()=>accountHash(await get()),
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
    billingAccount:async()=>accountHash((await ctx.credentials.resolve(key))?.value),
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
      try {
        result = await route.call({prompt: grant.prompt, model, signal, deep: grant.deep,
          ...(grant.testOrder ? {[STUDIO_TEST_ORDER]: true} : {}),
          ...(grant.images ? {images: grant.images} : {})})
      }
      catch (err) {
        grant.partialInput = count(err?.observed?.partialInput)
        grant.partialOutput = count(err?.observed?.partialOutput)
        grant.code = codeOf(err)
        throw problem(grant.code)
      }
      // A billed CLI turn can arrive after cancellation or exceed the output
      // limit. Preserve its meter, but never forward the rejected text.
      grant.responseModel = modelName(result?.model)
      grant.input = count(result?.input)
      grant.output = count(result?.output)
      if (grant.images) {
        const received = result?.imageSha256
        if (!Array.isArray(received) || received.length !== grant.hashes.length ||
            !grant.hashes.every((sha,i) => sha === received[i])) {
          grant.code = 'PROTOCOL'
          throw problem(grant.code)
        }
        grant.confirmed = grant.hashes
      }
      signal.throwIfAborted()
      const text = result?.text
      if (grant.testOrder && typeof text === 'string' && text.length > grant.limit) {
        grant.code = 'LIMIT'
        throw problem(grant.code)
      }
      if (typeof text !== 'string' || !text.trim() || text.length > grant.limit) throw problem('PROTOCOL')
      grant.reply = text.trim()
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
  if (!text || text.length > grant.limit || (grant.route.call && grant.reply !== text)) throw problem('PROTOCOL')
  return text
}

export async function installNativeModel(ctx, load, fixture) {
  const sdk = await load('dsh-llm')
  const pool = fixture === undefined ? await routes(ctx, load) : fixture
  // Attach once below the dispatch/work/project split. Multi-step tool turns
  // each reserve independently, including the growing tool transcript.
  if (fixture===undefined) for (const route of pool) {
    if (route.provider===ark.provider && route.ready)
      route.llm=protectArkRuntime(route.llm??ctx.llm,route.billingAccount)
  }
  const grants = new WeakMap()
  const busy = new Set()
  for (const route of pool) {
    if (route.ready && route.call) {
      ctx.llm.registerAdapter([route.provider], cliAdapter(sdk, route, grants))
    }
  }
  const profiles = pool.map(({id, name, via, provider, model, ready}) =>
    ({id, name, via, provider, model, ready, deepEffort: 'high'}))
  async function dispatch(id, prompt, abort = new AbortController().signal,
    {deep = false, images, [STUDIO_TEST_ORDER]: testOrder, [STUDIO_COVERAGE_RETRY]: coverage,
      [STUDIO_EVIDENCE_APPEAL]: appeal} = {}) {
    const route = pool.find(r => r.id === id)
    if (!route?.ready || busy.has(route.provider)) throw problem('UNAVAILABLE')
    if (typeof deep !== 'boolean') throw problem('PROTOCOL')
    if(coverage!==undefined&&(coverage!==true||id!=='deepseek'||route.call||
       deep||images!==undefined||testOrder!==undefined||route.provider!=='maoe-ark'))throw problem('TOOL_DENIED')
    if(appeal!==undefined&&(appeal!==true||coverage!==undefined||id!=='deepseek'||route.call||
       deep||images!==undefined||testOrder!==undefined||route.provider!=='maoe-ark'))throw problem('TOOL_DENIED')
    if (typeof prompt !== 'string' || !prompt.trim() || prompt.includes('\0') ||
        (!deep && prompt.length > 9000) || Buffer.byteLength(prompt) > (deep ? 48 * 1024 : 24576)) throw problem('LIMIT')
    if (testOrder !== undefined && (testOrder !== true || id !== 'kimi' || !route.call ||
        deep || images !== undefined || /^\s*\//.test(prompt))) throw problem('TOOL_DENIED')
    const {provider, model} = route
    const timeout = deep ? 540_000 : testOrder ? 195_000 : route.call ? 100_000 : 60_000
    const signal = AbortSignal.any([abort, AbortSignal.timeout(timeout)])
    const grant = {route, prompt, deep, testOrder, limit: deep ? 20_000 : testOrder ? STUDIO_TEST_LIMIT.chars : 4500,
      code: null, responseModel: null, input: null, output: null}
    // Binary evidence lives only in this CLI grant. It cannot be appended
    // by DSH middleware, forwarded to another provider or replayed by signal.
    if (images !== undefined) {
      if (id !== 'kimi' || !route.call || deep || !Array.isArray(images) ||
          ![1, 2].includes(images.length) || !images.every(b => Buffer.isBuffer(b) &&
            b.length > 4 && b.length <= 160*1024 && b.readUInt16BE(0) === 0xffd8 &&
            b.readUInt16BE(b.length-2) === 0xffd9)) throw problem('TOOL_DENIED')
      grant.images = images.map(b => Buffer.from(b))
      grant.hashes = grant.images.map(b => createHash('sha256').update(b).digest('hex'))
    }
    const start = Date.now()
    busy.add(provider)
    let text = null
    try {
      signal.throwIfAborted()
      if (route.check && !await route.check()) throw problem('MISSING_KEY')
      const config = {provider, model, maxTokens: deep ? 16384 : testOrder ? STUDIO_TEST_LIMIT.tokens : coverage ? 2048 : appeal ? 1536 : 512}
      // CLI effort is internal to its one-use grant. pi-ai takes a native DSH effort.
      if (!route.call && deep) config.reasoningEffort = 'high'
      const prepared = await (route.llm || ctx.llm).prepareCall(config, signal)
      if (prepared.config.provider !== provider || prepared.config.model !== model ||
          (coverage && prepared.config.maxTokens!==2048) ||
          (appeal && prepared.config.maxTokens!==1536) ||
          (!route.call && deep && prepared.config.reasoningEffort !== 'high') ||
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
      ...(grant.confirmed && !grant.code ? {imageSha256:grant.confirmed} : {}),
      ...(grant.partialInput || grant.partialOutput ?
        {partialInput:grant.partialInput, partialOutput:grant.partialOutput} : {}),
      input: grant.input, output: grant.output, ms: Date.now() - start, text, code: grant.code}
  }
  async function work(id, data, abort){
    const route=pool.find(p=>p.id===id)
    if(!route?.ready||busy.has(route.provider))throw problem('UNAVAILABLE')
    busy.add(route.provider)
    try{
      const signal=AbortSignal.any([abort,AbortSignal.timeout(540000)])
      signal.throwIfAborted()
      if(route.check&&!await route.check())throw problem('MISSING_KEY')
      const {executeWork}=await import('./work.mjs')
      return await executeWork({...data,id,model:route.model,provider:route.provider,signal,
        sdk,fs:ctx.fs,llm:route.llm||ctx.llm})
    }finally{busy.delete(route.provider)}
  }
  async function project(id, options) {
    const route=pool.find(p=>p.id===id)
    if(!route?.ready||busy.has(route.provider))throw problem('UNAVAILABLE')
    const limit=id==='codex'?codexProjectLimit(options):540_000
    const signal=AbortSignal.any([options.signal,AbortSignal.timeout(limit)])
    let result
    busy.add(route.provider)
    try{
      signal.throwIfAborted()
      if(route.check&&!await route.check())throw problem('MISSING_KEY')
      const args={...options,signal,model:route.model,provider:route.provider}
      result=id==='codex'?await codexProject(args)
        :id==='kimi'?await (await import('./kimi-work.mjs')).kimiProject(args)
        :id==='deepseek'?await (await import('./work.mjs')).harnessWork({...args,sdk,llm:route.llm||ctx.llm},{tools:[]})
        :null
      signal.throwIfAborted()
      if(result?.model!==route.model||typeof result.text!=='string'||!result.text.trim())throw problem('PROTOCOL')
      if(id==='codex'&&options[STUDIO_NATIVE]&&
        (result.harness!=='native-v1'||result.threadModel!==route.model||result.threadEffort!=='high'||result.rerouted!==false))
        throw Object.assign(problem('ROUTES'),{observed:{partialInput:count(result.input),partialOutput:count(result.output)}})
      return {...result,provider:route.provider}
    }catch(err){
      if(id!=='codex'||!signal.aborted)throw err
      // The outer time limit includes login and cleanup. If it expires after
      // turn/completed, keep the measured lower bound without returning text.
      // Never forward the caller's abort reason as an observation.
      const stopped=problem(options.signal.aborted?'CANCELLED':'TIMEOUT')
      if(result&&result.model===route.model){
        const {input,output,threadModel,threadEffort,rerouted,cachedInput,reasoningOutput}=result
        stopped.observed={partialInput:count(input),partialOutput:count(output),
          threadModel,threadEffort,rerouted,cachedInput,reasoningOutput}
        if(result.harness==='native-v1')Object.assign(stopped.observed,{harness:result.harness,nativeActions:result.nativeActions})
      }else if(err!==signal.reason&&err?.observed)stopped.observed=err.observed
      throw stopped
    }finally{busy.delete(route.provider)}
  }
  async function explorationBytes(){
    if(fixture!==undefined||!profiles.some(p=>p.provider===ark.provider&&p.ready))return
    const {inspectTextFunding}=await import('./ark-plan.mjs')
    const funds=await inspectTextFunding()
    if(!funds.verified)return
    // Stream preflight remains authoritative, including serialized framing.
    return Math.max(6000,Math.min(48000,Math.max(funds.freeTokens,funds.planTokens)-16384-2048))
  }
  return {profiles, dispatch, work, project, explorationBytes}
}
