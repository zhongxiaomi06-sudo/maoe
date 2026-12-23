// Kimi Code 2.8.1 has no stdin prompt option. Keep --prompt=... a single
// argument, with no shell, goal commands, project context or inherited secrets.
import childProcess from 'node:child_process'
import {mkdir, mkdtemp, readFile, readdir, rm, stat, symlink, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {accountHome} from './account-link.mjs'
import {join} from 'node:path'
import {reviewer, reviewImages, verifyVisual, visualInput} from './kimi-acp.mjs'
import {KIMI_CODE_MS, STUDIO_CODE_ORDER} from './kimi-time.mjs'

const CLI = '/opt/homebrew/bin/kimi'
const MODEL = 'kimi-code/k3.1-pro'
const login = () => join(accountHome(), '.kimi-code')
const VIA = 'Kimi Code CLI · OAuth'
// A host-only one-shot grant. JSON requests cannot opt into the larger
// allowance reserved for authoring the independent Studio acceptance tests.
export const STUDIO_TEST_ORDER = Symbol('Studio independent Kimi test author')
export {STUDIO_CODE_ORDER}
export const ENGINEERING_INPUT = Symbol('bounded engineering prompt')
export const STUDIO_TEST_LIMIT = Object.freeze({tokens:6144, chars:10000})
const AGENT = `---
name: maoe-reviewer
description: Independent text reviewer for MAOE.
tools: []
subagents: []
---
你是独立审阅人。只处理本次提供的文本，返回最终答复。禁止工具调用、执行命令和访问外部资料。
`
// No global config, MCP servers, hooks, extra agents, custom endpoints or keys.
const config = (deep, visual, testOrder) => `default_model = "kimi-code/k3.1-pro"
[providers."managed:kimi-code"]
type = "kimi"
base_url = "https://api.kimi.com/coding/v1"
api_key = ""
oauth = { storage = "file", key = "oauth/kimi-code" }
[models."kimi-code/k3.1-pro"]
provider = "managed:kimi-code"
model = "k3.1-pro"
max_context_size = ${deep ? 65536 : 32768}
capabilities = [${visual ? '"image_in", ' : ''}"thinking", "always_thinking", "tool_use"]
support_efforts = ["low", "high", "max"]
default_effort = "${deep ? 'high' : 'low'}"
max_output_size = ${deep ? 16384 : testOrder ? STUDIO_TEST_LIMIT.tokens : 2048}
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

function environment(cwd, home) {
  return {
    PATH: '/opt/homebrew/bin:/usr/bin:/bin', HOME: cwd, KIMI_CODE_HOME: home,
    KIMI_DISABLE_TELEMETRY: '1', KIMI_DISABLE_CRON: '1', NO_COLOR: '1',
    KIMI_CODE_NO_AUTO_UPDATE: '1', KIMI_CODE_MODEL_CATALOG_REFRESH_ON_START: '0',
    KIMI_LOOP_MAX_ATTEMPTS_PER_STEP: '1', KIMI_LOOP_MAX_STEPS_PER_TURN: '1',
  }
}

function run(args, cwd, home, timeout, signal) {
  if (signal?.aborted) throw fail('TIMEOUT')
  const env = environment(cwd, home)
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
    const info = await run(['provider', 'list'], dir, login(), 7000)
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
async function journal(home, sessionId, author=false) {
  const sessions = join(home, 'sessions')
  try {
    const entries = await readdir(sessions, {recursive: true, withFileTypes: true})
    const files = entries.filter(e => e.isFile() && e.name === 'wire.jsonl' &&
      e.parentPath.endsWith('/agents/main'))
    if (!files.length && !sessionId) return []
    if (files.length !== 1) throw fail('PROTOCOL')
    if (sessionId && !files[0].parentPath.endsWith('/' + sessionId + '/agents/main')) throw fail('PROTOCOL')
    const path = join(files[0].parentPath, 'wire.jsonl')
    if ((await stat(path)).size > (author?12_000_000:2_000_000)) throw fail(author?'JOURNAL_LIMIT':'LIMIT')
    return jsonLines(await readFile(path, 'utf8'))
  } catch (e) {
    if (e.code === 'ENOENT' && !sessionId) return []
    throw e
  }
}

function meter(wire) {
  const turns = wire.filter(r => r?.type === 'usage.record' && r.usageScope === 'turn' && r.agentId === 'main')
  if (turns.length > 1 || (turns[0]?.model && turns[0].model !== MODEL)) throw fail('PROTOCOL')
  const u = turns[0]?.usage || {}
  const parts = [u.inputOther, u.inputCacheRead ?? 0, u.inputCacheCreation ?? 0]
  const input = parts.every(n => count(n) !== null) ? count(parts.reduce((a,b) => a+b)) : null
  // CLI zeroes stand for missing usage, never free inference.
  return {input:input || null, output:count(u.output) || null}
}

async function receipt(home, visual, testOrder = false, author=false) {
  const wire = await journal(home, visual?.sessionId, author)
  let model = null
  for (const item of wire) {
    if (testOrder) {
      if (item?.type === 'turn.step.retrying' || item?.event?.type === 'step.retrying') throw fail('NETWORK')
      if (['tool.call', 'tool.result'].includes(item?.event?.type) ||
          item?.event?.rawFinishReason === 'tool_calls' ||
          (item?.type === 'profile.bind' && item.agentsMdPaths?.length)) throw fail('TOOL_DENIED')
      if (item?.type === 'profile.bind' && item.thinkingEffort && item.thinkingEffort !== 'low') throw fail('PROTOCOL')
    }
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
  }
  return {model, ...meter(wire), ...(visual ? verifyVisual(wire, visual) : {})}
}

async function observeFailure(error, home, sessionId, author=false) {
  try {
    const {input, output} = meter(await journal(home, sessionId, author))
    if (input || output) error.observed = sessionId ? {partialInput:input, partialOutput:output} : {
      ...(input ? {partialInput:input} : {}), ...(output ? {partialOutput:output} : {}),
    }
  } catch { /* A missing or ambiguous meter is unknown, never zero. */ }
}

function textAnswer(stdout, limit, testOrder) {
  let text
  for (const item of jsonLines(stdout)) {
    if (item?.role === 'tool' || item?.tool_calls?.length || item?.function_call) throw fail('TOOL_DENIED')
    if (testOrder && ['length', 'max_tokens'].includes(item?.finish_reason)) throw fail('LIMIT')
    if (item?.role === 'meta') {
      if (item.type === 'turn.step.retrying') throw fail('NETWORK')
      continue
    }
    if (item?.role !== 'assistant' || typeof item.content !== 'string' || text !== undefined) throw fail('PROTOCOL')
    if (testOrder && item.content.length > limit) throw fail('LIMIT')
    text = item.content.trim()
  }
  if (!text) throw fail('PROTOCOL')
  if (text.length > limit) throw fail('LIMIT')
  return text
}

export async function callKimi({prompt, model, signal, deep = false, images, [STUDIO_TEST_ORDER]:testOrder, [STUDIO_CODE_ORDER]:codeOrder, [ENGINEERING_INPUT]:engineering}) {
  const author=codeOrder===true
  if(author&&(!deep||testOrder!==undefined))throw fail('TOOL_DENIED')
  if (model !== MODEL) throw fail('UNAVAILABLE')
  if (typeof prompt !== 'string' || !prompt.trim() || prompt.includes('\0')) throw fail('PROTOCOL')
  if (/^\s*\/goal\b/i.test(prompt)) throw fail('TOOL_DENIED')
  if (typeof deep !== 'boolean') throw fail('PROTOCOL')
  if (testOrder !== undefined && (testOrder !== true || deep || images !== undefined ||
      /^\s*\//.test(prompt))) throw fail('TOOL_DENIED')
  if (Buffer.byteLength(prompt) > (author && engineering===true && !images ? 96000 : deep ? 48 * 1024 : 48000)) throw fail('LIMIT')
  if (signal?.aborted) throw fail('TIMEOUT')
  const visual = images === undefined ? null : visualInput(prompt, images)
  const timeout = author ? KIMI_CODE_MS : deep ? 540_000 : testOrder ? 180_000 : 90_000
  return isolated(async dir => {
    const home = join(dir, 'kimi'), work = join(dir, 'work'), skills = join(dir, 'skills')
    const agent = join(dir, 'review.md')
    for (const path of [home, work, skills]) await mkdir(path)
    if (visual) {
      // ACP does not inherit --agent-file. Override the default profile in
      // this invocation's private home, then check the actual tool snapshot.
      await mkdir(join(home, 'agents'))
      await writeFile(join(home, 'agents','agent.md'), reviewer)
    } else await writeFile(agent, AGENT)
    await writeFile(join(home, 'config.toml'), config(deep, visual, testOrder))
    // Only the official CLI opens and refreshes its own login. No credential
    // content is read or copied by MAOE. rm removes this link, not its target.
    await symlink(join(login(), 'credentials'), join(home, 'credentials'), 'dir')
    if (visual) {
      const request = {...visual, model, effort:deep ? 'high' : 'low'}
      try {
        const text = await reviewImages(CLI, {...request, cwd:work, env:environment(work, home),
          bind: id => { request.sessionId = id }, signal,
          timeout, limit:author ? 24_000 : deep ? 20_000 : 4500,author})
        return {text, ...await receipt(home, request,false,author)}
      } catch (err) {
        // A failed turn may still cost tokens. Keep only the actual meter,
        // never unverified text, path, session id or image acknowledgement.
        if (request.sessionId) await observeFailure(err, home, request.sessionId,author)
        throw err
      }
    }
    try {
      const stdout = await run(['--skills-dir', skills, '--agent-file', agent, '--model', MODEL,
        '--output-format', 'stream-json', '--prompt=' + prompt], work, home,
        timeout, signal)
      const text = textAnswer(stdout, deep ? 20_000 : testOrder ? STUDIO_TEST_LIMIT.chars : 4500, testOrder)
      return {text, ...await receipt(home, null, testOrder, author)}
    } catch (err) {
      if (testOrder||author) await observeFailure(err, home,undefined,author)
      throw err
    }
  })
}
