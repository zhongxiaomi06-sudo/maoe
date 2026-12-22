import http from 'node:http'
import { LOCAL_PORT, preflight } from './local.mjs'

const MODEL = 'qwen2.5:7b'
const CONTEXT = 16384
const OUTPUT = 120
let busy = false

function fail(status, message) {
  return Object.assign(new Error(message), { status })
}

function text(value, limit) {
  if (typeof value !== 'string') throw fail(400, '只接受纯文字。')
  if (value.length > limit * 2 || [...value].length > limit) throw fail(413, '对话内容过长。')
  if (!value.trim() || !value.isWellFormed() || /<\|[^<>]*\|>/u.test(value)) {
    throw fail(400, '对话中含有无效文字或控制标记。')
  }
  return value
}

function requestBody(system, messages) {
  if (!Array.isArray(messages) || !messages.length) throw fail(400, '请提供对话。')
  if (messages.length > 12) throw fail(413, '对话最多 12 条。')
  if (messages.at(-1)?.role !== 'user') throw fail(400, '末条须为用户发言。')
  const turns = [{ role: 'system', content: text(system, 2200) }]
  for (const turn of messages) {
    if (!turn || !['user', 'assistant'].includes(turn.role) ||
        Object.keys(turn).some(key => key !== 'role' && key !== 'content')) {
      throw fail(400, '对话格式无效。')
    }
    turns.push({ role: turn.role, content: text(turn.content, 600) })
  }
  return JSON.stringify({
    model: MODEL, messages: turns, stream: false, truncate: false, shift: false,
    options: { num_ctx: CONTEXT, num_predict: OUTPUT, temperature: 0.5 },
  })
}

// Use the same fixed listener as preflight, with no proxy, redirect or credential handling.
function generate(body, signal) {
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: '127.0.0.1', port: LOCAL_PORT, path: '/api/chat', method: 'POST', signal,
      agent: false, headers: { 'Content-Type': 'application/json' },
    }, res => {
      res.once('error', reject)
      if (res.statusCode !== 200) {
        reject(fail(503, '本机模型服务不可用。'))
        return res.destroy()
      }
      const chunks = []
      let size = 0
      res.on('data', chunk => {
        size += chunk.length
        if (size > 65536) {
          reject(fail(502, '本机模型响应过大。'))
          res.destroy()
        } else chunks.push(chunk)
      })
      res.once('end', () => {
        try {
          resolve(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks))))
        } catch {
          reject(fail(502, '本机模型响应格式无效。'))
        }
      })
    })
    req.once('error', reject)
    req.end(body)
  })
}

function reply(data) {
  const msg = data?.message
  const content = typeof msg?.content === 'string' ? msg.content.trim() : ''
  const prompt = data?.prompt_eval_count
  const output = data?.eval_count
  if (data?.model !== MODEL || 'error' in data || 'remote_host' in data || 'remote_model' in data ||
      data.done !== true || data.done_reason !== 'stop' || 'tool_calls' in data ||
      msg?.role !== 'assistant' || msg.thinking ||
      ('tool_calls' in msg && (!Array.isArray(msg.tool_calls) || msg.tool_calls.length)) ||
      !Number.isSafeInteger(prompt) || prompt < 1 || !Number.isSafeInteger(output) ||
      output < 1 || output > OUTPUT || prompt + output > CONTEXT ||
      !content || !content.isWellFormed() || /<[^>]+>/u.test(content)) {
    throw fail(502, '本机模型未返回完整的纯文字回复。')
  }
  return [...content].slice(0, 400).join('')
}

// The host owns the system template. Never forward a browser-supplied system prompt.
export async function localDialogue(input) {
  const { system, messages, signal } = input ?? {}
  if (signal !== undefined && !(signal instanceof AbortSignal)) throw fail(400, '取消信号无效。')
  if (signal?.aborted) throw fail(499, '对话已取消。')
  if (busy) throw fail(429, '已有本机对话正在进行。')
  const body = requestBody(system, messages)
  const timeout = AbortSignal.timeout(45_000)
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout
  busy = true
  try {
    await preflight(combined)
    combined.throwIfAborted()
    const data = await generate(body, combined)
    combined.throwIfAborted()
    return reply(data)
  } catch (error) {
    if (signal?.aborted) throw fail(499, '对话已取消。')
    if (timeout.aborted) throw fail(504, '本机对话超时。')
    if (error?.status === 502 || error?.status === 503) throw error
    throw fail(503, '本机模型未连接。')
  } finally {
    busy = false
  }
}
