import {legacyBin} from './legacy-bin.mjs'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { test } from 'node:test'
import { chooseLead, maxCalls, validateInput } from './council.mjs'
import { redactNames } from './private-names.mjs'
import { startServer } from './server.mjs'

const dshBin = legacyBin
const integrated = { skip: !existsSync(dshBin) && '需要本机 DSH 发行包', timeout: 12000 }
const participants = ['deepseek', 'kimi', 'codex']
const input = { text: '三次演示均完成，所以接口永远可靠。', request: '核对证据并修正结论。' }
const marker = { 'x-maoe-request': 'council' }
const privateData = /测试员|fixture@example\.invalid|13900000000|\/Users\/fake-user|raw failure/

test('会审只接受选定的原段落与要求，按任务选择执笔人', () => {
  assert.equal(maxCalls, 6)
  assert.ok(validateInput(input))
  for (const invalid of [null, { ...input, history: [] }, { ...input, request: ' ' },
    { ...input, text: '文'.repeat(3001) }, { ...input, request: '文'.repeat(451) }]) {
    assert.ok(!validateInput(invalid))
  }
  assert.equal(chooseLead(input).id, 'codex')
  assert.equal(chooseLead({ text: '邀请函', request: '润色' }).id, 'kimi')
  assert.equal(chooseLead({ text: '五次抽样', request: '核实结论' }).id, 'deepseek')
})

// Only the router, agent loops and HTTP host are real. Passing all three
// fixture profiles prevents discovery of the operator's credentials or CLIs.
async function serve(t, { fail, missing, paid = true, wait } = {}) {
  const calls = []
  const fixture = participants.map((id, index) => {
    let count = 0
    return {
      id, name: id, provider: 'test-' + id, model: 'requested-' + id, via: 'fixture', ready: missing !== id,
      async call({ prompt, model, signal }) {
        const key = id + '-' + (++count)
        calls.push({ id, key, prompt, model, aborted: signal.aborted })
        if (wait) await wait(key, signal)
        if (key === fail) throw Object.assign(new Error('raw failure'), { code: 'RATE_LIMIT' })
        const usage = key === 'kimi-2' ? {} : { input: 10 * index + count, output: count + 3 }
        const salutation = key === 'deepseek-1' ? '尊敬的测试员，fixture@example.invalid 13900000000 /Users/fake-user/ ' : ''
        return { text: salutation + 'REPLY-' + key, model: 'returned-' + id, ...usage }
      },
    }
  })
  const server = await startServer({ port: 0, paid, fixture, dshBin })
  t.after(() => server.close())
  assert.equal(server.status.host, 'dsh')
  if (paid) assert.equal(server.status.council, true)
  const url = new URL('/api/council', server.url)
  const send = (headers, body) => fetch(url, {
    headers, body, method: body === undefined ? 'GET' : 'POST',
    redirect: 'error', signal: AbortSignal.timeout(8000),
  })
  async function preview() {
    const response = await send(marker)
    assert.equal(response.status, 200)
    assert.equal(response.headers.get('cache-control'), 'no-store')
    const data = await response.json()
    assert.ok(data.ticket)
    assert.equal(data.limit, maxCalls)
    assert.deepEqual(data.profiles.map(p => p.provider), fixture.map(p => p.provider))
    return data
  }
  const post = (ticket, payload = input, extra = {}) => send({
    ...marker, origin: url.origin, 'content-type': 'application/json',
    ...(ticket && { 'x-maoe-ticket': ticket }), ...extra,
  }, JSON.stringify(payload))
  return { send, post, preview, calls }
}

async function readRound(response) {
  assert.equal(response.status, 200)
  assert.match(response.headers.get('content-type'), /^application\/x-ndjson/)
  const raw = await response.text()
  assert.doesNotMatch(raw, privateData)
  const events = raw.trim().split('\n').map(line => JSON.parse(line))
  const end = events.at(-1)
  assert.equal(events[0].event, 'round')
  assert.equal(events[0].limit, maxCalls)
  assert.equal(end.event, 'complete')
  assert.equal(end.run, events[0].run)
  assert.ok(end.sent <= maxCalls)
  assert.equal(end.sent, end.rows.length)
  assert.equal(events.length, 2 + 2 * end.sent)
  const starts = events.filter(e => e.event === 'start')
  const results = events.filter(e => e.event === 'result')
  assert.deepEqual(starts.map(e => e.sequence), end.rows.map(r => r.sequence))
  assert.deepEqual(results.map(e => e.row).sort((a, b) => a.sequence - b.sequence), end.rows)
  for (const row of end.rows) {
    const start = starts.find(e => e.sequence === row.sequence)
    assert.deepEqual(start.reads, row.reads)
    assert.equal(start.phase, row.phase)
    for (const seq of row.reads) {
      assert.ok(events.indexOf(results.find(e => e.row.sequence === seq)) < events.indexOf(start))
    }
  }
  return end
}

test('DSH 票据只可同源使用一次，未授权请求不触发模型', integrated, async t => {
  const { send, post, preview, calls } = await serve(t)
  assert.equal((await send({})).status, 403)
  assert.equal((await send({ ...marker, origin: 'https://other.invalid' })).status, 403)
  const { ticket } = await preview()
  assert.equal((await send({ ...marker, 'x-maoe-ticket': ticket }, JSON.stringify(input))).status, 403)
  assert.equal((await post(ticket, input, { origin: 'https://other.invalid' })).status, 403)
  assert.equal((await post(ticket, input, { 'content-type': 'text/plain' })).status, 415)
  assert.equal((await post()).status, 409)
  assert.equal((await post('forged-ticket')).status, 409)
  assert.equal((await post(ticket, { ...input, history: ['private'] })).status, 400)
  assert.equal((await post(ticket)).status, 409)
  assert.equal((await post((await preview()).ticket, { ...input, text: 'x'.repeat(24001) })).status, 413)
  assert.equal(calls.length, 0)
})

test('本机隐私词拦截未请求的称呼，保留请求内已有的称呼', () => {
  const output = '甲同学，乙同学提到了甲同学'
  assert.equal(redactNames(output,'乙同学',['甲同学','乙同学']),
    '〔称呼已隐去〕，乙同学提到了〔称呼已隐去〕')
  assert.equal(redactNames(output,'',[]), output)
})

test('DSH 三方先独立判断，随后互评、执笔，保留真实依赖和未知用量', integrated, async t => {
  const { post, preview, calls } = await serve(t)
  const { ticket } = await preview()
  assert.equal(calls.length, 0)
  const result = await readRound(await post(ticket))
  assert.equal((await post(ticket)).status, 409)
  assert.equal(result.status, 'complete')
  assert.equal(result.sent, 6)
  assert.equal(calls.length, 6)
  assert.equal(result.changed, true)
  assert.equal(result.lead.id, 'codex')
  assert.deepEqual(result.rows.map(r => r.phase), ['blind', 'blind', 'blind', 'challenge', 'challenge', 'revision'])
  assert.deepEqual(result.rows.map(r => r.reads), [[], [], [], [1, 2, 3], [1, 2, 3], [1, 2, 3, 4, 5]])
  assert.equal(new Set(result.rows.map(r => r.childId)).size, 6)
  for (const row of result.rows) {
    const attempt = row.phase === 'blind' ? 1 : 2
    const key = row.id + '-' + attempt
    const call = calls.find(x => x.key === key)
    assert.ok(call && !call.aborted && row.childId)
    assert.equal(row.provider, 'test-' + row.id)
    assert.equal(row.model, 'requested-' + row.id)
    assert.equal(call.model, row.model)
    assert.equal(row.responseModel, 'returned-' + row.id)
    assert.equal(row.code, null)
    assert.equal(row.input, key === 'kimi-2' ? null : 10 * participants.indexOf(row.id) + attempt)
    assert.equal(row.output, key === 'kimi-2' ? null : attempt + 3)
    assert.ok(row.text.includes('REPLY-' + key))
    assert.ok(call.prompt.includes(input.text) && call.prompt.includes(input.request))
    assert.doesNotMatch(call.prompt, privateData)
    const dependencies = row.reads.map(seq => result.rows[seq - 1])
    for (const other of calls) {
      assert.equal(call.prompt.includes('REPLY-' + other.key),
        dependencies.some(r => r.text.includes('REPLY-' + other.key)))
    }
  }
  assert.equal(result.rows.at(-1).id, result.lead.id)
})

for (const [failure, count] of [['kimi-1', 3], ['deepseek-2', 5]]) {
  test('DSH 失败阻断后续付费阶段，不替换或重试 ' + failure, integrated, async t => {
    const { post, preview, calls } = await serve(t, { fail: failure })
    const result = await readRound(await post((await preview()).ticket))
    assert.equal(result.status, 'incomplete')
    assert.equal(result.changed, false)
    assert.equal(result.sent, count)
    assert.equal(calls.length, count)
    assert.ok(result.rows.every(r => r.phase !== 'revision'))
    const failed = result.rows.filter(r => r.code)
    assert.equal(failed.length, 1)
    assert.equal(failed[0].id, failure.split('-')[0])
    assert.equal(failed[0].code, 'RATE_LIMIT')
    assert.equal(failed[0].text, null)
    assert.equal(failed[0].input, null)
    assert.equal(failed[0].output, null)
    assert.equal(calls.filter(c => c.key === failure).length, 1)
  })
}

test('DSH 参与者未就绪和会审关闭时均禁止发出', integrated, async t => {
  const missing = await serve(t, { missing: 'kimi' })
  assert.equal((await missing.post((await missing.preview()).ticket)).status, 503)
  assert.equal(missing.calls.length, 0)
  const disabled = await serve(t, { paid: false })
  assert.equal((await disabled.send(marker)).status, 503)
  assert.equal(disabled.calls.length, 0)
})

test('DSH 运行中拒绝票据重放与并发会审，释放后不重复消费', integrated, async t => {
  const entered = Promise.withResolvers()
  const release = Promise.withResolvers()
  const { preview, post, calls } = await serve(t, { wait(key) {
    if (key === 'kimi-1') {
      entered.resolve()
      return release.promise
    }
  } })
  const first = await preview()
  const other = await preview()
  assert.notEqual(first.ticket, other.ticket)
  const running = post(first.ticket)
  try {
    await entered.promise
    assert.equal((await post(first.ticket)).status, 409)
    assert.equal((await post(other.ticket)).status, 429)
    assert.ok(calls.length <= 3)
  } finally {
    release.resolve()
  }
  assert.equal((await readRound(await running)).status, 'complete')
  assert.equal((await post(other.ticket)).status, 409)
  assert.equal(calls.length, 6)
})

test('DSH 过期票据不发起新调用', integrated, async t => {
  const { preview, post, calls } = await serve(t)
  const { ticket } = await preview()
  const expired = Date.now() + 300001
  const clock = t.mock.method(Date, 'now', () => expired)
  try {
    assert.equal((await post(ticket)).status, 409)
    assert.equal(calls.length, 0)
  } finally {
    clock.mock.restore()
  }
})

test('DSH 客户端中断会审会通知在途模型，并停止交叉轮', integrated, async t => {
  const entered = Promise.withResolvers()
  const cancelled = Promise.withResolvers()
  const { post, preview, calls } = await serve(t, { wait(key, signal) {
    if (key !== 'kimi-1') return
    signal.addEventListener('abort', () => cancelled.resolve(signal.aborted), { once: true })
    entered.resolve()
    return cancelled.promise
  } })
  try {
    const response = await post((await preview()).ticket)
    assert.equal(response.status, 200)
    await entered.promise
    await response.body.cancel()
    assert.equal(await cancelled.promise, true)
    assert.ok(calls.every(c => c.key.endsWith('-1')))
  } finally {
    cancelled.resolve(false)
  }
})
