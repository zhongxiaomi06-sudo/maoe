// Private stdin/stdout control channel for delivery_browser.py. No paid mode.
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { startServer } from '../web/server.mjs'

if (process.argv.length !== 2 || process.stdin.isTTY) throw Error('Use delivery_browser.py')
const calls = []
let gate
function reply(prompt) {
  const payload = JSON.parse(prompt.split('\n').at(-1))
  if (payload.goal.startsWith('为读书会')) return '# 活动介绍\n\n每周共读一本书。'
  if (payload.goal.startsWith('做一个阅读')) return JSON.stringify({
    title: '阅读记录', purpose: '记录读书时长',
    fields: [{ label: '书名', type: 'text' }, { label: '分钟', type: 'number' }],
  })
  if (payload.goal.startsWith('写一个 JavaScript')) {
    if (!payload.inputExamples) return JSON.stringify([
      { input: [1, 0], expected: 1 }, { input: [], expected: 0 },
      { input: ['3', false, 2, 1.5, -3, 4], expected: 2 },
    ])
    if (!payload.context.includes('只统计整数') || prompt.includes('"expected":')) {
      throw Error('Unexpected handoff')
    }
    return 'function solve(input) {return input.filter(n => Number.isInteger(n) && n > 0).length}'
  }
  throw Error('Unknown fixture task')
}

const fixture = ['deepseek', 'kimi', 'codex'].map(id => ({
  id, name: id, model: 'test-' + id, via: 'offline', provider: 'fixture-' + id, ready: true,
  async call({ prompt }) {
    calls.push(id)
    if (gate) await gate.promise
    return { text: reply(prompt), input: 12, output: 4 }
  },
}))
const deliveryDir = await mkdtemp(join(tmpdir(), 'maoe-qa-'))
const input = createInterface({ input: process.stdin })
let server
try {
  server = await startServer({ port: 0, paid: true, fixture, deliveryDir })
  if (server.status.host !== 'dsh' || !server.status.delivery || server.url.port === '4858') {
    throw Error('Expected isolated DSH delivery server')
  }
  console.log(JSON.stringify({ url: server.url.origin }))
  for await (const command of input) {
    if (command === 'stop') break
    if (command === 'hold') gate ??= Promise.withResolvers()
    else if (command === 'release') { gate?.resolve(); gate = null }
    else if (command !== 'stats') throw Error('Bad command')
    console.log(JSON.stringify({ calls }))
  }
} finally {
  input.close()
  gate?.resolve()
  await server?.close()
  await rm(deliveryDir, { recursive: true, force: true })
}
