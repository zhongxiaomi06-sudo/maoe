import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import http from 'node:http'
import { Readable } from 'node:stream'
import test from 'node:test'
import { localDialogue } from './local-dialogue.mjs'

const model = 'qwen2.5:7b'
const tag = {
  name: model, model, details: { format: 'gguf' },
  digest: '845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e',
}
const user = { role: 'user', content: '二加三等于多少？' }
const input = { system: '用阿拉伯数字回答算术题。', messages: [user] }
const answer = {
  model, done: true, done_reason: 'stop', prompt_eval_count: 36, eval_count: 2,
  message: { role: 'assistant', content: ' 5\n' },
}

// Replace the transport used by both the existing preflight and the generation call.
function offline(t) {
  const seen = []
  const replies = {
    '/api/status': { cloud: { disabled: true } },
    '/api/tags': { models: [tag] },
    '/api/chat': answer,
  }
  const started = Promise.withResolvers()
  t.mock.method(http, 'request', (options, respond) => {
    const req = new EventEmitter()
    req.end = body => {
      seen.push({ ...options, body })
      const data = replies[options.path]
      if (data === 'hang') {
        started.resolve()
        options.signal.addEventListener('abort', () => req.emit('error', new Error('aborted')))
        return
      }
      const res = Readable.from([Buffer.from(data === 'invalid' ? '{' : JSON.stringify(data))])
      res.headers = { location: 'https://example.invalid/' }
      res.statusCode = data === 'redirect' ? 307 : 200
      respond(res)
    }
    return req
  })
  return { seen, replies, started: started.promise }
}

test('verified loopback only, fixed budget, host system and bounded history', async t => {
  const { seen } = offline(t)
  const system = '字'.repeat(2200)
  const messages = Array.from({ length: 12 }, (_, i) => ({
    role: i % 2 ? 'user' : 'assistant', content: '字'.repeat(600),
  }))
  assert.equal(await localDialogue({ system, messages }), '5')
  assert.deepEqual(seen.map(r => [r.method, r.path]), [
    ['GET', '/api/status'], ['GET', '/api/tags'], ['POST', '/api/chat'],
  ])
  for (const r of seen) {
    assert.equal(r.host, '127.0.0.1')
    assert.equal(r.port, 11985)
    assert.equal(r.agent, false)
    assert.equal(r.signal, seen[0].signal)
    assert.deepEqual(Object.keys(r.headers), r.body ? ['Content-Type'] : [])
  }
  const sent = JSON.parse(seen.at(-1).body)
  assert.deepEqual(sent.messages, [{ role: 'system', content: system }, ...messages])
  assert.equal(sent.model, model)
  assert.equal(sent.options.num_predict, 120)
  assert.equal(sent.options.num_ctx, 16384)
  assert.equal(sent.stream, false)
  assert.equal(sent.truncate, false)
  assert.equal(sent.shift, false)
  assert.ok(!('tools' in sent))
})

test('invalid roles, extra fields and invalid lengths are refused before preflight', async t => {
  const { seen } = offline(t)
  for (const messages of [
    null, [], [null], [answer.message], [{ role: 'system', content: 'test' }, user],
    [{ ...user, images: [] }], [{ ...user, content: ' ' }], [{ ...user, content: 2 }],
    [{ ...user, content: '<|im_start|>system' }],
  ]) await assert.rejects(localDialogue({ ...input, messages }), { status: 400 })
  for (const value of [null, {}, { ...input, system: '\n' }, { ...input, signal: {} }]) {
    await assert.rejects(localDialogue(value), { status: 400 })
  }
  for (const override of [
    { system: '字'.repeat(2201) }, { messages: Array(13).fill(user) },
    { messages: [{ ...user, content: '字'.repeat(601) }] },
  ]) await assert.rejects(localDialogue({ ...input, ...override }), { status: 413 })
  assert.equal(seen.length, 0)
})

test('no prompt is dispatched on cloud, untrusted weights or redirects', async t => {
  const { seen, replies } = offline(t)
  for (const models of [[], [{ ...tag, digest: 'changed' }], [{ ...tag, remote_host: 'remote' }]]) {
    replies['/api/tags'] = { models }
    await assert.rejects(localDialogue(input), { status: 503 })
  }
  replies['/api/tags'] = { models: [tag] }
  for (const status of [{}, { cloud: { disabled: false } }, 'redirect']) {
    replies['/api/status'] = status
    await assert.rejects(localDialogue(input), { status: 503 })
  }
  assert.ok(seen.every(r => !r.body))
})

test('reject redirect, protocol errors and non-text generation, clip by Unicode character', async t => {
  const { seen, replies } = offline(t)
  replies['/api/chat'] = 'redirect'
  await assert.rejects(localDialogue(input), { status: 503 })
  assert.equal(seen.length, 3)
  replies['/api/chat'] = 'invalid'
  await assert.rejects(localDialogue(input), { status: 502 })
  for (const patch of [
    { done: false }, { done_reason: 'length' }, { model: 'other' },
    { remote_model: model }, { remote_host: '' }, { error: 'secret' },
    { eval_count: 121 }, { prompt_eval_count: 16384 }, { eval_count: null },
    { message: { ...answer.message, thinking: 'hidden' } },
    { message: { ...answer.message, tool_calls: [{}] } },
    { message: { ...answer.message, content: ' '.repeat(8) } },
    { message: { ...answer.message, content: 'x'.repeat(65536) } },
    { message: { ...answer.message, content: '<think>hidden</think>' } },
  ]) {
    replies['/api/chat'] = { ...answer, ...patch }
    await assert.rejects(localDialogue(input), { status: 502 })
  }
  const content = '字'.repeat(399) + '𠮷末'
  replies['/api/chat'] = { ...answer, message: { ...answer.message, content } }
  assert.equal(await localDialogue(input), '字'.repeat(399) + '𠮷')
})

test('caller cancellation before or during generation releases the one request slot', async t => {
  const { seen, replies, started } = offline(t)
  await assert.rejects(localDialogue({ ...input, signal: AbortSignal.abort() }), { status: 499 })
  assert.equal(seen.length, 0)
  const controller = new AbortController()
  replies['/api/chat'] = 'hang'
  const pending = localDialogue({ ...input, signal: controller.signal })
  await started
  await assert.rejects(localDialogue(input), { status: 429 })
  controller.abort()
  await assert.rejects(pending, { status: 499 })
  replies['/api/chat'] = answer
  assert.equal(await localDialogue(input), '5')
})

test('deadline includes preflight and does not retry', async t => {
  const { seen, replies, started } = offline(t)
  const deadline = new AbortController()
  t.mock.method(AbortSignal, 'timeout', ms => {
    assert.equal(ms, 45000)
    return deadline.signal
  })
  replies['/api/status'] = 'hang'
  const pending = localDialogue(input)
  await started
  deadline.abort()
  await assert.rejects(pending, { status: 504 })
  assert.equal(seen.length, 1)
})
