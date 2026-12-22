// DSH text-only routes. No CLI, launcher profiles, credential writes or CLI environment exports.
import { AsyncLocalStorage } from 'node:async_hooks'
import { randomUUID } from 'node:crypto'
import { constants, promises as fs } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'

const ark = {
  provider: 'ark', model: 'deepseek-v4-1-flash-261214', via: '火山方舟 · DSH pi-ai',
  baseURL: 'https://ark.cn-beijing.volces.com/api/v3', key: 'ARK_API_KEY',
}
const official = {
  provider: 'deepseek-official', model: 'deepseek-v4-flash', via: 'DeepSeek 官方 · DSH',
  baseURL: 'https://api.deepseek.com', key: 'DEEPSEEK_API_KEY',
}

export const independentProfile = () => join(homedir(), '.maoe-independent', 'profile')

export async function readKey(parse, ref) {
  // Match DSH's owner-only file policy. Do not fall back to shell or project variables.
  if (ref !== ark.key && ref !== official.key) return
  return readProfileSecret(parse,ref,independentProfile())
}

export async function readProfileSecret(parse,ref,profile) {
  if (![ark.key,official.key,'LIPVOICE_SIGN'].includes(ref)) return
  const path = join(profile, '.credentials.yaml')
  try {
    if(await fs.realpath(profile)!==profile)return
    for (const parent of [join(profile, '..'), profile]) {
      const st = await fs.lstat(parent)
      if (!st.isDirectory() || st.uid !== process.getuid() || (st.mode & 0o022)) return
    }
    const handle = await fs.open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
    try {
      const stat = await handle.stat()
      if (!stat.isFile() || stat.nlink !== 1 || (stat.mode & 0o077) || stat.uid !== process.getuid() ||
          stat.size > 1024 * 1024) return
      const value = parse(await handle.readFile('utf8'), path).refs.get(ref)
      if (typeof value === 'string' && /^[!-~]{1,4096}$/.test(value)) return value
    } finally {
      await handle.close()
    }
  } catch {
    // DSH parser errors can echo a line of YAML. Treat unreadable/invalid files as unavailable.
  }
}

// Both installed adapters use global fetch and expose no redirect option. Scope the
// guard to their async chain; unrelated calls keep their original transport/options.
const request = new AsyncLocalStorage()
let active = 0
let originalFetch
async function checkedFetch(input, init) {
  const current = request.getStore()
  if (!current) return originalFetch(input, init)
  const url = input instanceof Request ? input.url : String(input)
  if (current.sent || url !== current.url || init?.method !== 'POST') {
    throw new Error('DeepSeek 请求超出授权范围')
  }
  current.sent = true
  // Never forward OpenAI SDK metadata from an unrelated ambient account to Ark.
  const headers = new Headers(init.headers)
  headers.delete('openai-organization')
  headers.delete('openai-project')
  const response = await originalFetch(input, { ...init, headers, redirect: 'error' })
  if (response.ok) return response
  // Errors from providers can echo credentials or the submitted text. Keep the
  // HTTP status but never let error bodies enter the SDK or DSH session log.
  await response.body?.cancel().catch(() => {})
  return new Response(null, { status: response.status })
}

async function* restrictedStream(route, options, next) {
  if (options.model !== route.model || options.tools?.length ||
      (options.reasoningEffort ?? 'off') !== 'off') throw new Error('DeepSeek 调用配置不受支持')
  const current = { url: route.baseURL + '/chat/completions', sent: false }
  if (!active++) {
    originalFetch = globalThis.fetch
    globalThis.fetch = checkedFetch
  }
  let iterator
  try {
    iterator = request.run(current, () => next()[Symbol.asyncIterator]())
    while (true) {
      const result = await request.run(current, () => iterator.next())
      if (result.done) return
      const chunk = result.value
      if (chunk.type === 'finish' && chunk.reason.failure) {
        const { code, status } = chunk.reason.failure
        yield { type: 'finish', reason: { kind: chunk.reason.kind,
          failure: { message: 'DeepSeek 调用未完成', code, status } } }
      } else {
        yield chunk
      }
    }
  } finally {
    try {
      await request.run(current, () => iterator?.return?.())
    } finally {
      if (!--active && globalThis.fetch === checkedFetch) globalThis.fetch = originalFetch
    }
  }
}

export async function installDeepSeek(root, load) {
  const route = process.env.MAOE_DEEPSEEK_DIRECT === '1' ? official : ark
  const { provider, model, via, baseURL, key } = route
  const { parseCredentialsDocument } = await load('dsh-credentials-local')
  const resolveKey = () => readKey(parseCredentialsDocument, key)
  const ready = Boolean(await resolveKey())
  const status = { provider, model, via, ready, options: { reasoningEffort: 'off' } }
  if (!ready) return status

  const retryPolicy = { mode: 'normal', maxRetries: 0 }
  await root.plugin({
    name: 'maoe-deepseek', inject: ['llm'],
    async apply(ctx) {
      ctx.on('llm/stream', (options, next) => options.provider === provider
        ? restrictedStream(route, options, next) : next())
      if (route === official) {
        const { DeepSeekAdapter, resolveAdapterOptions } = await load('dsh-llm-deepseek')
        const options = resolveAdapterOptions({
          baseURL, apiKeyEnv: key, models: [{ id: model }], thinking: 'disabled',
          reasoningEffort: 'off', streamIdleTimeoutMs: 60_000, retryPolicy,
        })
        const id = randomUUID() // No DSH home writes or persistent user identifier.
        ctx.llm.registerAdapter([provider], new DeepSeekAdapter({
          options: () => options, resolveUserId: () => id,
          async resolveApiKey() {
            const value = await resolveKey()
            if (!value) throw new Error('DeepSeek 凭据不可用')
            return value
          },
        }))
        return
      }

      const { CredentialProvider } = await load('dsh-credentials')
      const scope = ctx.isolate('credentials').isolate('settings')
      await scope.plugin(class ArkCredentials extends CredentialProvider {
        async resolve(ref) {
          const value = ref === key && await resolveKey()
          return value ? { value, source: 'file' } : undefined
        }
      })
      await scope.plugin(await load('dsh-llm-pi-ai'), {
        providers: { [provider]: {
          baseURL, api: 'openai-completions', apiKeyEnv: key, retryPolicy,
          timeoutMs: 60_000, streamIdleTimeoutMs: 60_000,
          // pi-ai emits thinking.type=disabled only on a thinking-capable model.
          models: [{ id: model, reasoningEfforts: { off: null, high: 'high' } }],
          reasoning: 'off',
          compat: {
            thinkingFormat: 'deepseek', supportsReasoningEffort: false,
            supportsStore: false, supportsDeveloperRole: false,
            supportsUsageInStreaming: true, maxTokensField: 'max_tokens',
          },
        } },
      })
    },
  })
  return status
}
