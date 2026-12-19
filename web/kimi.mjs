// Kimi Code 2.8.1 has no stdin prompt option. Keep --prompt=... a single
// argument, with no shell, goal commands, project context or inherited secrets.
import childProcess from 'node:child_process'
import {mkdir, mkdtemp, readFile, readdir, rm, stat, symlink, writeFile} from 'node:fs/promises'
import {homedir, tmpdir} from 'node:os'
import {join} from 'node:path'

const CLI = '/opt/homebrew/bin/kimi'
const MODEL = 'kimi-code/k3.1-pro'
const HOME = join(homedir(), '.kimi-code')
const VIA = 'Kimi Code CLI · OAuth'
const AGENT = `---
name: maoe-reviewer
description: Independent text reviewer for MAOE.
tools: []
subagents: []
---
你是独立审阅人。只处理本次提供的文本，返回最终答复。禁止工具调用、执行命令和访问外部资料。
`
// No global config, MCP servers, hooks, extra agents, custom endpoints or keys.
const CONFIG = `default_model = "kimi-code/k3.1-pro"
[providers."managed:kimi-code"]
type = "kimi"
base_url = "https://api.kimi.com/coding/v1"
api_key = ""
oauth = { storage = "file", key = "oauth/kimi-code" }
[models."kimi-code/k3.1-pro"]
provider = "managed:kimi-code"
model = "k3.1-pro"
max_context_size = 32768
capabilities = ["thinking", "always_thinking", "tool_use"]
support_efforts = ["low", "high", "max"]
default_effort = "low"
max_output_size = 2048
`

function fail(code) {
  return Object.assign(new Error('Kimi Code 调用未完成'), {code})
}

function errorCode(error, stderr) {
  if (error.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER') return 'LIMIT'
  if (error.killed || error.name === 'AbortError' || error.signal === 'SIGKILL') return 'TIMEOUT'
  if (/401|403|unauthorized|forbidden|not logged in|oauth|login|sign in|credential/i.test(stderr)) return 'AUTH'
  if (/402|429|quota|rate.limit|token limit|too many requests/i.test(stderr)) return 'LIMIT'
  if (/timeout|timed out/i.test(stderr)) return 'TIMEOUT'
  if (/network|fetch failed|ENOTFOUND|ECONN|EAI_AGAIN|socket/i.test(stderr)) return 'NETWORK'
  return 'UNAVAILABLE'
}

function run(args, cwd, home, timeout, signal) {
  if (signal?.aborted) throw fail('TIMEOUT')
  const env = {
    PATH: '/opt/homebrew/bin:/usr/bin:/bin', HOME: cwd, KIMI_CODE_HOME: home,
    KIMI_DISABLE_TELEMETRY: '1', KIMI_DISABLE_CRON: '1', NO_COLOR: '1',
    KIMI_CODE_NO_AUTO_UPDATE: '1', KIMI_CODE_MODEL_CATALOG_REFRESH_ON_START: '0',
    KIMI_LOOP_MAX_ATTEMPTS_PER_STEP: '1', KIMI_LOOP_MAX_STEPS_PER_TURN: '1',
  }
  return new Promise((resolve, reject) => {
    const options = {cwd, env, signal, timeout, killSignal: 'SIGKILL', maxBuffer: 128 * 1024}
    childProcess.execFile(CLI, args, options, (error, stdout, stderr) => {
      if (error) reject(fail(errorCode(error, stderr)))
      else resolve(stdout)
    }).stdin?.end()
  })
}

async function isolated(fn) {
  let dir
  try {
    dir = await mkdtemp(join(tmpdir(), 'maoe-kimi-'))
    return await fn(dir)
  } catch (err) {
    if (err?.message === 'Kimi Code 调用未完成') throw err
    throw fail('UNAVAILABLE')
  } finally {
    if (dir) await rm(dir, {recursive: true, force: true}).catch(() => { throw fail('UNAVAILABLE') })
  }
}

export async function probeKimi() {
  // Plain provider list prints provider labels and the default model. The
  // --json form may include credentials and must never be used here.
  const ready = await isolated(async dir => {
    const info = await run(['provider', 'list'], dir, HOME, 7000)
    return /^managed:kimi-code +type=kimi +models=[1-9]\d* +source=oauth\r?$/m.test(info) &&
      /^Default model: kimi-code\/k3\.1-pro\r?$/m.test(info)
  }).catch(() => false)
  return {ready, model: MODEL, via: VIA}
}

function jsonLines(data) {
  try {
    return data.trim().split(/\r?\n/).map(line => JSON.parse(line))
  } catch {
    throw fail('PROTOCOL')
  }
}

function count(n) {
  return Number.isSafeInteger(n) && n >= 0 ? n : null
}

// The CLI's stdout has no usage. Read only this run's isolated main-agent
// journal. Never consult previous sessions or infer usage from text length.
async function receipt(home) {
  const sessions = join(home, 'sessions')
  let wire
  try {
    const entries = await readdir(sessions, {recursive: true, withFileTypes: true})
    const files = entries.filter(e => e.isFile() && e.name === 'wire.jsonl' &&
      e.parentPath.endsWith('/agents/main'))
    if (!files.length) return {model: null, input: null, output: null}
    if (files.length !== 1) throw fail('PROTOCOL')
    const path = join(files[0].parentPath, 'wire.jsonl')
    if ((await stat(path)).size > 2_000_000) throw fail('LIMIT')
    wire = jsonLines(await readFile(path, 'utf8'))
  } catch (e) {
    if (e.code === 'ENOENT') return {model: null, input: null, output: null}
    throw e
  }
  let model = null, input = null, output = null, seen = false
  for (const item of wire) {
    if (item?.type === 'tool.started' ||
        (item?.type === 'llm.tools_snapshot' && item.tools?.length) ||
        (item?.type === 'profile.bind' && (item.activeToolNames?.length || item.subagents?.length))) {
      throw fail('TOOL_DENIED')
    }
    if (item?.type === 'turn.ended') {
      if (item.reason !== 'completed') throw fail('PROTOCOL')
      const id = item.replyModel?.model
      if (id && id !== 'k3.1-pro' && id !== MODEL) throw fail('PROTOCOL')
      model = id || null
    }
    if (item?.type === 'context.append_loop_event' && item.event?.type === 'step.end' &&
        ['length', 'max_tokens'].includes(item.event.rawFinishReason)) throw fail('LIMIT')
    if (item?.type !== 'usage.record' || item.usageScope !== 'turn' || item.agentId !== 'main') continue
    if (seen || (item.model && item.model !== MODEL)) throw fail('PROTOCOL')
    seen = true
    const u = item.usage || {}
    const parts = [u.inputOther, u.inputCacheRead ?? 0, u.inputCacheCreation ?? 0]
    if (parts.every(n => count(n) !== null)) input = count(parts.reduce((a, b) => a+b))
    output = count(u.output)
  }
  // With no usage chunk the CLI synthesizes zeroes. A non-empty prompt and
  // response both require tokens, so those totals do not constitute evidence.
  return {model, input: input || null, output: output || null}
}

export async function callKimi({prompt, model, signal}) {
  if (model !== MODEL) throw fail('UNAVAILABLE')
  if (typeof prompt !== 'string' || !prompt.trim() || prompt.includes('\0')) throw fail('PROTOCOL')
  if (/^\s*\/goal\b/i.test(prompt)) throw fail('TOOL_DENIED')
  if (Buffer.byteLength(prompt) > 48000) throw fail('LIMIT')
  if (signal?.aborted) throw fail('TIMEOUT')
  return isolated(async dir => {
    const home = join(dir, 'kimi'), work = join(dir, 'work'), skills = join(dir, 'skills')
    const agent = join(dir, 'review.md')
    for (const path of [home, work, skills]) await mkdir(path)
    await writeFile(agent, AGENT)
    await writeFile(join(home, 'config.toml'), CONFIG)
    // Only the official CLI opens and refreshes its own login. No credential
    // content is read or copied by MAOE. rm removes this link, not its target.
    await symlink(join(HOME, 'credentials'), join(home, 'credentials'), 'dir')
    const stdout = await run(['--skills-dir', skills, '--agent-file', agent, '--model', MODEL,
      '--output-format', 'stream-json', '--prompt=' + prompt], work, home, 90000, signal)
    let text
    for (const item of jsonLines(stdout)) {
      if (item?.role === 'tool' || item?.tool_calls?.length || item?.function_call) throw fail('TOOL_DENIED')
      if (item?.role === 'meta') {
        if (item.type === 'turn.step.retrying') throw fail('NETWORK')
        continue
      }
      if (item?.role !== 'assistant' || typeof item.content !== 'string' || text !== undefined) throw fail('PROTOCOL')
      text = item.content.trim()
    }
    if (!text) throw fail('PROTOCOL')
    if (text.length > 4500) throw fail('LIMIT')
    return {text, ...await receipt(home)}
  })
}
