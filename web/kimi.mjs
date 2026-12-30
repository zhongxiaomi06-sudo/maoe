// Kimi Code 2.8.1 has no stdin prompt option. Keep --prompt=... a single
// argument, with no shell, goal commands, project context or inherited secrets.
import childProcess from 'node:child_process'
import {lstat, mkdir, mkdtemp, realpath, readFile, readdir, rm, stat, symlink, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {hasAlias,kimiCredentials,kimiProfile} from './kimi-subscription.mjs'
import {join} from 'node:path'
import {reviewer, reviewImages, verifyVisual, visualInput} from './kimi-acp.mjs'
import {KIMI_CODE_MS, STUDIO_CODE_ORDER} from './kimi-time.mjs'
import {failedTurn,isTruncated} from './kimi-terminal.mjs'
import {supportedKimiCli} from './kimi-version.mjs'

const CLI = '/opt/homebrew/bin/kimi'
const MODEL = 'kimi-code/k3.1-pro'
const VIA = 'Kimi Code CLI · OAuth'
// A host-only one-shot grant. JSON requests cannot opt into the larger
// allowance reserved for authoring the independent Studio acceptance tests.
export const STUDIO_TEST_ORDER = Symbol('Studio independent Kimi test author')
export {STUDIO_CODE_ORDER}
export const ENGINEERING_INPUT = Symbol('bounded engineering prompt')
// Only the host knows whether this implementation is a full desktop page.
// This bounds the returned text, not the model budget. The host separately
// checks each path and the assembled JSON including the frozen tests.
export const DESKTOP_PAGE_OUTPUT = Symbol('bounded desktop implementation response')
const desktopPageBytes = 72_000
export const SHORT_IMPLEMENTATION = Symbol('single truncated engineering repair')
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
const config = (deep, visual, testOrder, short) => `default_model = "kimi-code/k3.1-pro"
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
default_effort = "${deep && !short ? 'high' : 'low'}"
max_output_size = ${deep ? 16384 : testOrder ? STUDIO_TEST_LIMIT.tokens : 2048}
`

// Only closed categories cross the disposable process boundary. In particular
// an exit without an observed meter is not evidence of a free invocation.
const reasons=Object.freeze({
  START:'本机 CLI 未能启动',EXIT:'CLI 非正常退出',SIGNAL:'CLI 被信号终止',
  REMOTE:'CLI 报告上游服务异常',PROFILE:'临时工作目录或配置准备失败',
  CLEANUP:'临时目录清理失败',STREAM:'回复格式检查失败',RECEIPT:'回执检查失败',
  OUTPUT_CHARS:'回复超过本机字符上限',OUTPUT_BYTES:'整页回复超过本机 UTF-8 字节上限',
  TIMEOUT:'本机 CLI 达到时限',CANCELLED:'宿主取消了 CLI',BUFFER:'本机输出缓冲达到上限'
})
export const kimiFailureLabel=stage=>typeof stage==='string'&&Object.hasOwn(reasons,stage)?reasons[stage]:undefined
const observations=Object.freeze({
  OPEN:'未观察到步骤或回合结束',STEP_END:'观察到步骤结束，未见回合结束',
  RETRY:'观察到重试事件',TOOL:'观察到工具请求标志',TRUNCATED:'观察到输出截断标志',
  FAILED:'回合标记失败',OTHER_END:'回合结束原因无法确认',COMPLETED:'回合标记完成，交付未核验'
})
export const kimiJournalLabel=key=>typeof key==='string'&&Object.hasOwn(observations,key)?observations[key]:undefined
// Never infer a provider error, a charge or a successful result from these
// hints. Only examine typed events already loaded for the current run's meter.
function journalHint(wire){
  let step=false,ended,retry=false,tool=false,truncated=false
  if(!wire.length)return
  for(const row of wire){
    if(!row||typeof row!=='object'||row.agentId&&row.agentId!=='main')return
    if(row.type==='turn.ended'){
      if(ended)return
      if(isTruncated(row))truncated=true
      ended=row.reason==='completed'?'COMPLETED':row.reason==='failed'?'FAILED':'OTHER_END'
    }
    if(row.type==='turn.step.retrying')retry=true
    if(row.type!=='context.append_loop_event')continue
    const event=row.event
    if(event?.type==='step.retrying')retry=true
    if(event?.type==='step.end'){
      step=true
      if(event.rawFinishReason==='tool_calls')tool=true
      if(isTruncated(event))truncated=true
    }
  }
  return truncated?'TRUNCATED':tool?'TOOL':ended??(retry?'RETRY':step?'STEP_END':'OPEN')
}
function fail(code,stage) {
  return Object.assign(new Error('Kimi Code 调用未完成'), {code,...(kimiFailureLabel(stage)?{stage}:{})})
}

function stageOf(error,stderr,aborted){
  if(aborted||error.name==='AbortError')return 'CANCELLED'
  if(error.code==='ERR_CHILD_PROCESS_STDIO_MAXBUFFER')return 'BUFFER'
  if(error.killed&&error.signal==='SIGKILL')return 'TIMEOUT'
  if(['ENOENT','EACCES','ENOEXEC','E2BIG','EMFILE','ENFILE'].includes(error.code))return 'START'
  if(error.signal||error.killed)return 'SIGNAL'
  if(/\b(?:HTTP(?:\/[\d.]+)?|status(?: code)?)\s*[:=]?\s*5\d\d\b/i.test(stderr))return 'REMOTE'
  return 'EXIT'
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

function run(args, cwd, home, timeout, signal, oneShot=false) {
  if (signal?.aborted) throw fail('TIMEOUT')
  const env = environment(cwd, home)
  // No hot reload in a single-use, tool-free engineering session. A failed
  // filesystem watcher must not take down the CLI while waiting for an answer.
  if(oneShot)env.KIMI_CODE_WATCH='0'
  return new Promise((resolve, reject) => {
    const options = {cwd, env, signal, timeout, killSignal: 'SIGKILL', maxBuffer: 128 * 1024}
    childProcess.execFile(CLI, args, options, (error, stdout, stderr) => {
      if (error) reject(fail(errorCode(error, stderr),stageOf(error,stderr,signal?.aborted)))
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
    throw fail('UNAVAILABLE','PROFILE')
  } finally {
    if (dir) await rm(dir, {recursive: true, force: true}).catch(() => { throw fail('UNAVAILABLE','CLEANUP') })
  }
}

// The CLI may create a default config, device ID or migration marker even on
// "provider list". No write, login, credential store, network or project read
// is allowed in this probe. Only the official CLI parses its local config.
// Never request --json: that output can include API keys.
const PROBE_PROFILE = `(version 1)
(deny default)
(import "dyld-support.sb")
(allow process-exec (literal "/usr/bin/env") (subpath "/opt/homebrew/Cellar/node")
  (subpath "/opt/homebrew/lib/node_modules/@moonshot-ai/kimi-code"))
(allow file-read* file-map-executable
  (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/bin")
  (subpath "/opt/homebrew/lib/node_modules/@moonshot-ai/kimi-code")
  (subpath "/System/Library") (subpath "/usr/lib") (literal "/usr/bin/env")
  (literal "/opt/homebrew/etc/openssl@3/openssl.cnf") (literal "/dev/null") (literal "/dev/urandom"))
(allow file-read* (literal (param "CONFIG")) (subpath (param "WORK")))
(allow file-read-metadata file-test-existence (literal "/opt") (subpath "/opt/homebrew")
  (path-ancestors (param "CONFIG")) (path-ancestors (param "WORK")))
(allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "kern.os")
  (sysctl-name "kern.version" "kern.hostname" "kern.maxfilesperproc" "kern.boottime"))`

async function query(cwd, home, file, args) {
  const env = {...environment(cwd, home), KIMI_CODE_WATCH:'0'}
  return new Promise((resolve, reject) => {
    childProcess.execFile('/usr/bin/sandbox-exec', [
      '-D','WORK='+cwd,'-D','CONFIG='+file,'-p',PROBE_PROFILE,CLI,...args
    ], {cwd, env, timeout:15000, killSignal:'SIGKILL', maxBuffer:128*1024}, (error, stdout) => {
      if (error?.killed) reject(Object.assign(Error('PROBE_TIMEOUT'),{code:'PROBE_TIMEOUT'}))
      else if (error) reject(fail('UNAVAILABLE'))
      else resolve(stdout)
    }).stdin?.end()
  })
}

function providerStatus(info) {
  if (/^No providers configured\.(?:\r?\n)?$/.test(info)) return {code:'PROVIDER_ABSENT'}
  const providers = new Set()
  let managed, alias, otherKimiOAuth = false
  for (const line of info.split(/\r?\n/)) {
    if (!line) continue
    const entry = /^(\S+) +type=(\S+) +models=(0|[1-9]\d*) +source=(oauth|inline|apiJson\(.*\))$/.exec(line)
    if (entry && !providers.has(entry[1]) && alias === undefined) {
      providers.add(entry[1])
      if (entry[1] === 'managed:kimi-code') managed = entry
      else if (entry[2] === 'kimi' && entry[4] === 'oauth') otherKimiOAuth = true
      continue
    }
    const row = /^Default model: (\S+)$/.exec(line)
    if (!row || alias !== undefined) return {code:'LIST_FORMAT'}
    alias = row[1]
  }
  if (!providers.size) return {code:'LIST_FORMAT'}
  const managedType = !managed ? 'ABSENT' :
    ['kimi','openai','anthropic','openai_responses'].includes(managed[2]) ? managed[2] : 'OTHER'
  const managedSource = !managed ? 'ABSENT' : ['oauth','inline'].includes(managed[4]) ? managed[4] : 'REGISTRY'
  const managedOAuth = managedType === 'kimi' && managedSource === 'oauth'
  const defaultModel = [MODEL,'kimi-code/k3','kimi-code/kimi-for-coding'].includes(alias) ? alias : alias ? 'OTHER' : 'ABSENT'
  const code = !managed ? 'MANAGED_ABSENT' : !managedOAuth ? 'OAUTH_MISMATCH'
    : managed[3] === '0' ? 'MODELS_ABSENT' : alias !== MODEL ? 'DEFAULT_MODEL_MISMATCH' : 'CONFIGURED'
  return {code, managedOAuth, managedType, managedSource, otherKimiOAuth, defaultModel}
}

// Closed, local-only observations. This cannot establish remaining quota,
// cloud availability or remaining entitlement for a listed alias.
export async function kimiStatus() {
  return isolated(async dir => {
    const cwd = await realpath(dir)
    const version = (await query(cwd,cwd,join(cwd,'config.toml'),['-V'])).trim()
    if (!supportedKimiCli(version)) return {code:'CLI_UNSUPPORTED'}
    try {
      const {home,dedicated}=await kimiProfile(), file=join(home,'config.toml')
      const folder = await lstat(home)
      if (!folder.isDirectory() || folder.uid !== process.getuid()) return {version,code:'CONFIG_UNSAFE'}
      const before = await lstat(file)
      if (!before.isFile() || before.nlink !== 1 || before.uid !== process.getuid()) return {version,code:'CONFIG_UNSAFE'}
      if(dedicated&&(before.mode&0o077)!==0)return {version,code:'CONFIG_UNSAFE'}
      const info = await query(cwd,home,file,['provider','list'])
      const status=providerStatus(info)
      if(dedicated){
        status.dedicated=true
        const one=/^managed:kimi-code +type=kimi +models=([1-9]\d*) +source=oauth\r?\n(?:\r?\n)*Default model: \S+\r?\n?$/.exec(info)
        if(!one||!status.managedOAuth)return {version,code:'DEDICATED_MISMATCH'}
        const listed=await hasAlias({cwd,home,cli:CLI,model:MODEL,version,count:Number(one[1]),
          defaultModel:status.defaultModel,profile:PROBE_PROFILE,env:environment(cwd,home)}).catch(e=>{
            if(e?.code==='CATALOG_TIMEOUT')throw e
          })
        status.code=listed===undefined?'CATALOG_UNKNOWN':listed?'CONFIGURED':'MODEL_ABSENT'
        if(listed!==undefined)status.pinnedListed=listed
        const current=await kimiProfile()
        if(!current.dedicated||current.home!==home)return {version,code:'CONFIG_CHANGED'}
      }
      const after = await lstat(file)
      if (['dev','ino','ctimeMs','size'].some(k=>before[k]!==after[k])) return {version,code:'CONFIG_CHANGED'}
      return {version, ...status}
    } catch (error) {
      if(['CATALOG_TIMEOUT','PROBE_TIMEOUT'].includes(error?.code))return {version,code:error.code}
      return {version,code:error.code==='ENOENT' ? 'CONFIG_ABSENT' : error.code==='CONFIG_UNSAFE'?'CONFIG_UNSAFE':'LIST_FAILED'}
    }
  }).catch(e => ({code:e?.code==='PROBE_TIMEOUT'?'PROBE_TIMEOUT':'CLI_FAILED'}))
}

export async function probeKimi() {
  const {code} = await kimiStatus()
  return {ready:code==='CONFIGURED', model: MODEL, via: VIA}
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

async function receipt(home, visual, testOrder = false, author=false, short=false) {
  const wire = await journal(home, visual?.sessionId, author)
  const single=author&&!visual
  if(short){
    const profiles=wire.filter(r=>r?.type==='profile.bind')
    if(profiles.length!==1||profiles[0].thinkingEffort!=='low'||
      wire.some(r=>r?.type==='config.update'&&[r.thinkingEffort,r.thinkingLevel].some(v=>v!=null&&v!=='low')))throw fail('PROTOCOL')
  }
  let end
  let model = null
  for (const item of wire) {
    if(single&&item?.agentId&&item.agentId!=='main')throw fail('PROTOCOL')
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
      if(single&&isTruncated(item))throw fail('LIMIT')
      if(single&&(end||item.error!=null))throw fail('PROTOCOL')
      end=item
      if (item.reason !== 'completed') throw fail('PROTOCOL')
      const id = item.replyModel?.model
      if (id && id !== 'k3.1-pro' && id !== MODEL) throw fail('PROTOCOL')
      model = id || null
    }
    if (item?.type === 'context.append_loop_event' && item.event?.type === 'step.end' &&
        isTruncated(item.event)) throw fail('LIMIT')
  }
  const usage=meter(wire)
  if(single){
    const turn=wire.find(r=>r?.type==='usage.record'&&r.usageScope==='turn'&&r.agentId==='main')
    if(turn?.turnId!=null&&end?.turnId!=null&&turn.turnId!==end.turnId)throw fail('PROTOCOL')
    if(!model||!usage.input||!usage.output)throw fail('NO_RECEIPT')
  }
  return {model, ...usage, ...(visual ? verifyVisual(wire, visual) : {})}
}

async function observeFailure(error, home, sessionId, author=false) {
  try {
    const wire=await journal(home, sessionId, author)
    if(author&&!sessionId){
      error.journal=wire.length?'PRESENT':'ABSENT'
      const hint=journalHint(wire)
      if(hint)error.journalHint=hint
      const failure=failedTurn(wire)
      if(failure)error.turnFailure=failure
    }
    const {input, output} = meter(wire)
    if (input || output) error.observed = sessionId ? {partialInput:input, partialOutput:output} : {
      ...(input ? {partialInput:input} : {}), ...(output ? {partialOutput:output} : {}),
    }
  } catch { /* A missing or ambiguous meter is unknown, never zero. */ }
}

function textAnswer(stdout, limit, testOrder, author, page) {
  let text, version
  for (const item of jsonLines(stdout)) {
    if (item?.role === 'tool' || item?.tool_calls?.length || item?.function_call) throw fail('TOOL_DENIED')
    if ((testOrder||author) && isTruncated(item)) throw fail('LIMIT')
    if (item?.role === 'meta') {
      if (item.type === 'system.version') {
        if (version || !supportedKimiCli(item.version)) throw fail('PROTOCOL')
        version = item.version
      }
      if (item.type === 'turn.step.retrying') throw fail('NETWORK')
      continue
    }
    if (item?.role !== 'assistant' || typeof item.content !== 'string' || text !== undefined) throw fail('PROTOCOL')
    if (testOrder && item.content.length > limit) throw fail('LIMIT')
    text = item.content.trim()
  }
  if (!text) throw fail('PROTOCOL')
  if (page) {
    if (Buffer.byteLength(text) > desktopPageBytes) throw fail('LIMIT','OUTPUT_BYTES')
  } else if (text.length > limit) throw fail('LIMIT',author?'OUTPUT_CHARS':undefined)
  return text
}

export async function callKimi({prompt, model, signal, deep = false, images, [STUDIO_TEST_ORDER]:testOrder,
  [STUDIO_CODE_ORDER]:codeOrder, [ENGINEERING_INPUT]:engineering, [SHORT_IMPLEMENTATION]:short=false,
  [DESKTOP_PAGE_OUTPUT]:page=false}) {
  const author=codeOrder===true
  if(short!==false||page!==false){
    if(typeof short!=='boolean'||typeof page!=='boolean'||!author||engineering!==true||deep!==true||
      images!==undefined||typeof prompt!=='string'||!prompt.startsWith('IMPLEMENT '))throw fail('TOOL_DENIED')
  }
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
    await writeFile(join(home, 'config.toml'), config(deep, visual, testOrder, short))
    // Only the official CLI opens and refreshes its own login. No credential
    // content is read or copied by MAOE. rm removes this link, not its target.
    await symlink(await kimiCredentials(), join(home, 'credentials'), 'dir')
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
    let stage='START'
    try {
      const stdout = await run(['--skills-dir', skills, '--agent-file', agent, '--model', MODEL,
        '--output-format', 'stream-json', '--prompt=' + prompt], work, home,
        timeout, signal, author&&engineering===true)
      stage='STREAM'
      const text = textAnswer(stdout, deep ? 20_000 : testOrder ? STUDIO_TEST_LIMIT.chars : 4500, testOrder,author,page)
      stage='RECEIPT'
      return {text, ...await receipt(home, null, testOrder, author,short)}
    } catch (err) {
      const safe=err?.message==='Kimi Code 调用未完成'?err:fail('UNAVAILABLE',stage)
      safe.stage??=stage
      if (testOrder||author) await observeFailure(safe, home,undefined,author)
      throw safe
    }
  })
}
