import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdtemp, readFile, readdir, rm, stat} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {test} from 'node:test'
import {loadHarness} from './harness.mjs'
import {installFoundation} from './foundation.mjs'

const bin = process.env.DSH_BIN || '/opt/homebrew/bin/dsh'
const integrated = {skip: !existsSync(bin) && '需要本机 DSH 发行包', timeout: 12000}
const review = {name: 'verify-example', description: '核验样例', body: '核对实际输出是否符合验收条件。'}

// Only the released DSH services and throwaway data. No user profiles,
// model adapters, file-system skill discovery, shell tools or network.
async function fixture(t) {
  const {Context, load} = await loadHarness(bin)
  const dir = await mkdtemp(join(tmpdir(), 'maoe-foundation-'))
  let root
  async function close() {
    if (root) await root.fiber.dispose()
    root = undefined
  }
  t.after(async () => {
    try { await close() } finally { await rm(dir, {recursive: true, force: true}) }
  })
  async function open(skills = [review]) {
    await close()
    root = new Context()
    const api = await installFoundation(root, load, {dir, skills})
    return {root, api}
  }
  return {dir, open, close}
}

test('DSH JSON 持久化超过 128 KiB 的嵌套记录，串行提交并跨宿主重开', integrated, async t => {
  const {open, dir} = await fixture(t)
  const {api, root} = await open()
  assert.deepEqual(root.storage.backend.names(), ['json'])
  assert.equal(await api.read('run-1'), null)
  const source = {stages: [{reply: {text: '内容'.repeat(24000)}}], active: true, notes: [false, 0, null]}
  const copy = structuredClone(source)
  assert.ok(Buffer.byteLength(JSON.stringify(source)) > 128 * 1024)
  const saving = api.write('run-1', source)
  source.stages[0].reply.text = '外部改动'
  await saving
  const read = await api.read('run-1')
  read.notes.push(1)
  assert.deepEqual(await api.read('run-1'), copy)
  await Promise.all([api.write('B-2', 1), api.write('B-2', 2), api.write('flag', false), api.write('temp', 0)])
  assert.equal(await api.remove('temp'), true)
  assert.equal(await api.remove('temp'), false)
  assert.deepEqual(await readdir(dir), ['maoe.json'])
  const path = join(dir, 'maoe.json')
  if (process.platform !== 'win32') assert.equal((await stat(path)).mode & 0o777, 0o600)
  const raw = JSON.parse(await readFile(path, 'utf8'))
  assert.deepEqual(raw.unit, {name: 'maoe', version: 1})
  assert.deepEqual(raw.tables.records['run-1'], copy)
  const reopened = (await open()).api
  assert.deepEqual((await reopened.keys()).sort(), ['B-2', 'flag', 'run-1'])
  assert.deepEqual(await reopened.read('run-1'), copy)
  assert.equal(await reopened.read('B-2'), 2)
  assert.equal(await reopened.read('flag'), false)
  assert.equal(await reopened.read('temp'), null)
})

test('拒绝路径、原型字段与非 JSON 值，保留上次已提交的内容', integrated, async t => {
  const {open} = await fixture(t)
  const {api} = await open()
  await api.write('ok', '原文')
  for (const key of ['', null, 'a/b', '../data', 'a_b', '__proto__', 'constructor', 'prototype', 'toString']) {
    await assert.rejects(api.write(key, 1))
    await assert.rejects(api.read(key))
    await assert.rejects(api.remove(key))
  }
  for (const value of [
    JSON.parse('{"nested":[{"__proto__":{"changed":true}}]}'), {constructor: {prototype: {changed: true}}},
    {nested: [{prototype: 'unexpected'}]}, {__proto__: {changed: true}}, undefined,
    {data: undefined}, NaN, Infinity, new Date(), {raw: 1n},
  ]) await assert.rejects(api.write('ok', value))
  assert.equal(({}).changed, undefined)
  assert.equal(await api.read('ok'), '原文')
  assert.deepEqual(await api.keys(), ['ok'])
})

test('只通过 DSH 注册并加载显式技能，重启不继承其他实例的技能', integrated, async t => {
  const {open} = await fixture(t)
  const {api, root} = await open()
  const entry = await root.skills.get(review.name)
  assert.equal(entry.source, 'runtime')
  assert.equal(entry.description, review.description)
  assert.equal(await api.skill(review.name), entry.content)
  assert.equal(entry.content, review.body)
  await assert.rejects(api.skill('missing'))
  const {api: empty, root: fresh} = await open([])
  assert.deepEqual(await fresh.skills.list(), [])
  await assert.rejects(empty.skill(review.name))
  await assert.rejects(open([review, review]))
})

test('DSH 提供作业 ID 和终态，worker 的结果或错误只交付给调用者', integrated, async t => {
  const {open} = await fixture(t)
  const {api, root} = await open()
  const job = api.start('检查文档', async (signal, id) => {
    assert.equal(signal.aborted, false)
    assert.equal(root.jobs.get(id).status, 'running')
    return {id, privateResult: '仅给调用者'}
  })
  assert.equal(root.jobs.get(job.id).label, '检查文档')
  assert.deepEqual(await job.done, {id: job.id, privateResult: '仅给调用者'})
  assert.equal(root.jobs.get(job.id).status, 'completed')
  const output = root.jobs.read(job.id)
  if ('chunks' in output) assert.deepEqual(output.chunks, [])
  else assert.equal(output.text, '')
  assert.doesNotMatch(JSON.stringify(output), /仅给调用者/)
  assert.equal(api.stop(job.id), false)
  const error = new Error('不应写入注册表')
  const failed = api.start('检查失败', async () => { throw error })
  await assert.rejects(failed.done, e => e === error)
  assert.equal(root.jobs.get(failed.id).status, 'failed')
  assert.doesNotMatch(JSON.stringify(root.jobs.get(failed.id)), /不应写入注册表/)
})

test('按 DSH ID 取消单项任务，释放宿主会中止并等待其余 worker 清理', integrated, async t => {
  const {open, close} = await fixture(t)
  const {api, root} = await open()
  const ended = []
  const worker = async (signal, id) => {
    await new Promise(resolve => signal.addEventListener('abort', resolve, {once: true}))
    await new Promise(resolve => setImmediate(resolve))
    ended.push(id)
    return '已清理'
  }
  const first = api.start('第一项', worker)
  const second = api.start('第二项', worker)
  await Promise.resolve()
  assert.equal(api.stop('unknown-1'), false)
  assert.equal(api.stop(first.id), true)
  assert.equal(root.jobs.get(first.id).status, 'stopping')
  assert.equal(await first.done, '已清理')
  assert.equal(root.jobs.get(first.id).status, 'killed')
  assert.deepEqual(ended, [first.id])
  assert.equal(root.jobs.get(second.id).status, 'running')
  await close()
  assert.deepEqual(ended, [first.id, second.id])
  assert.equal(await second.done, '已清理')
})

test('中断时保留已派发检查点，主动停止时可先写回未知状态', integrated, async t => {
  const {open, close} = await fixture(t)
  for (const graceful of [false, true]) {
    const {api} = await open()
    const ready = Promise.withResolvers()
    const job = api.start('等待回执', async (signal, jobId) => {
      await api.write('run-R', {jobId, state: 'sent'})
      ready.resolve()
      await new Promise(resolve => signal.addEventListener('abort', resolve, {once: true}))
      // During root disposal Cordis can close the domain concurrently with
      // jobs. Only an explicit stop can rely on further writes here.
      if (graceful) await api.write('run-R', {jobId, state: 'unknown'})
    })
    await ready.promise
    if (graceful) api.stop(job.id)
    else await close()
    await job.done
    const {api: reopened} = await open()
    assert.deepEqual(await reopened.read('run-R'), {jobId: job.id, state: graceful ? 'unknown' : 'sent'})
  }
})
