import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdtemp, readFile, readdir, rm, stat, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {test} from 'node:test'
import {setTimeout as delay} from 'node:timers/promises'
import {createDelivery} from './delivery.mjs'
import {loadHarness} from './harness.mjs'
import {nativeFoundation} from './native-services.mjs'
import {skills} from './skills.mjs'

const bin = process.env.DSH_BIN || '/opt/homebrew/bin/dsh'
const integrated = {skip: !existsSync(bin) && '需要本机 DSH 发行包', timeout: 12000}

// Mount the real host services first, then attach and detach just MAOE.
// Storage is synthetic. Never load the user's profile, clients or models.
async function fixture(t) {
  const {Context, load} = await loadHarness(bin)
  const base = await mkdtemp(join(tmpdir(), 'maoe-native-services-'))
  const dir = join(base, 'deliveries')
  const root = new Context()
  t.after(async () => {
    try { await root.fiber.dispose() } finally { await rm(base, {recursive: true, force: true}) }
  })
  await root.plugin((await load('dsh-storage')).default)
  await root.plugin(await load('dsh-storage-json'), {root: join(base, 'host')})
  await root.plugin(await load('dsh-storage-domain'), {backend: 'json'})
  await root.plugin((await load('dsh-jobs-local')).default, {})
  await root.plugin((await load('dsh-skill')).default, {})
  const defaultBackend = root.storage.backend.get('json')
  const open = async () => {
    let api
    const fiber = await root.plugin({
      name: 'maoe-test', inject: ['jobs', 'skills', 'storage'],
      async apply(ctx) { api = await nativeFoundation(ctx, load, {dir, skills}) },
    })
    assert.ok(api)
    assert.ok(root.storage.backend.get('json') === defaultBackend)
    assert.equal(root.storageDomain.get('maoe'), undefined)
    return {api, detach: () => fiber.dispose()}
  }
  return {root, load, dir, open}
}

test('原交付流程的产物能在原生插件取回，新任务由同一宿主运行，无额外调用', integrated, async t => {
  const {root, load, dir} = await fixture(t)
  const original = await loadHarness(process.env.DSH_LEGACY_BIN || bin)
  const scope = {space: randomUUID(), project: randomUUID()}
  const input = {kind: 'document', goal: '拟一份活动说明', context: '', review: false, repair: false}
  const route = {id: 'deepseek', name: '替身', via: 'offline', model: 'test', provider: 'local', ready: true}
  let calls = 0
  const engine = {
    profiles: [route],
    async dispatch() {
      calls++
      return {...route, text: '活动说明第 ' + calls + ' 版', input: 10, output: 5, ms: 1}
    },
  }
  async function generate(api, goal) {
    const {ticket} = await api.request({...scope, action: 'preview', input: {...input, goal}})
    const {id} = await api.request({...scope, action: 'start', ticket})
    const end = Date.now() + 3000
    while (api.busy() && Date.now() < end) await delay(5)
    const run = await api.request({...scope, action: 'get', id})
    assert.equal(run.status, 'complete')
    return run
  }
  const old = new original.Context()
  let first
  try {
    const legacy = await createDelivery({root: old, load: original.load, dir, engine})
    first = await generate(legacy, input.goal)
    await legacy.close()
  } finally {
    await old.fiber.dispose()
  }
  let api
  await root.plugin({
    name: 'maoe-test', inject: ['jobs', 'skills', 'storage'],
    async apply(ctx) {
      api = await createDelivery({root: ctx, load, dir, engine, foundation: nativeFoundation})
      ctx.effect(() => () => api.close())
    },
  })
  const {reuse} = await api.request({...scope, action: 'preview', input})
  assert.equal(reuse.id, first.id)
  assert.deepEqual(await api.request({...scope, action: 'get', id: first.id}), first)
  assert.equal(calls, 1)
  const second = await generate(api, '草拟一份活动安排')
  assert.equal(root.jobs.get(second.jobId).status, 'completed')
  assert.equal(second.work.files[0].content, '活动说明第 2 版')
  assert.equal(calls, 2)
})

test('原生服务沿用原有 v1 交付文件，独立挂载和卸载且不改写宿主存储', integrated, async t => {
  const {root, open, dir} = await fixture(t)
  const first = await open()
  const file = join(dir, 'maoe.json')
  const sample = {draft: '保留原文', passed: false, steps: [0, 1]}
  await first.api.write('run-1', sample)
  await first.detach()
  assert.deepEqual(root.storage.backend.names(), ['json'])
  const legacy = {unit: {name: 'maoe', version: 1}, global: null, tables: {records: {'run-1': sample}}}
  assert.deepEqual(JSON.parse(await readFile(file, 'utf8')), legacy)
  const reopened = await open()
  const saved = await reopened.api.read('run-1')
  saved.draft = '外部改动'
  assert.deepEqual(await reopened.api.read('run-1'), sample)
  await assert.rejects(reopened.api.write('run-1', JSON.parse('{"__proto__":{"bad":1}}')))
  await assert.rejects(reopened.api.remove('../other'))
  assert.deepEqual(await reopened.api.keys(), ['run-1'])
  assert.deepEqual(JSON.parse(await readFile(file, 'utf8')), legacy)
  assert.deepEqual(await readdir(dir), ['maoe.json'])
  if (process.platform !== 'win32') assert.equal((await stat(file)).mode & 0o777, 0o600)
  assert.deepEqual(await readdir(join(dir, '..')), ['deliveries'])
  await reopened.detach()
})

test('插件技能在宿主有独立名字，不进入其他会话的提示，卸载时释放', integrated, async t => {
  const {root, open} = await fixture(t)
  const local = {name: skills[0].name, description: '外部技能', content: '外部原文', source: 'runtime'}
  root.skills.register(local)
  const {api, detach} = await open()
  for (const {name, body} of skills) {
    const entry = await root.skills.get('maoe-' + name)
    assert.equal(entry.provider, 'maoe')
    assert.deepEqual(entry.invocation, {modelInvocable: false, userInvocable: false})
    assert.equal(await api.skill(name), body)
  }
  await assert.rejects(api.skill('missing'))
  assert.equal((await root.skills.get(local.name)).content, local.content)
  await detach()
  assert.deepEqual((await root.skills.list()).map(s => s.name), [local.name])
})

test('技能冲突和不兼容的交付格式均拒绝启动，保留宿主服务与原文件', integrated, async t => {
  const {root, load, dir} = await fixture(t)
  const collision = 'maoe-' + skills.at(-1).name
  const undo = root.skills.register({name: collision, description: '外部技能', content: '不覆盖', source: 'runtime'})
  await assert.rejects(nativeFoundation(root, load, {dir, skills}), /冲突/)
  assert.deepEqual(root.storage.backend.names(), ['json'])
  assert.deepEqual((await root.skills.list()).map(s => s.name), [collision])
  undo()
  const file = join(dir, 'maoe.json')
  const invalid = JSON.stringify({unit: {name: 'maoe', version: 999}, tables: {records: {}}})
  await writeFile(file, invalid)
  await assert.rejects(nativeFoundation(root, load, {dir, skills}))
  assert.equal(await readFile(file, 'utf8'), invalid)
  assert.deepEqual(root.storage.backend.names(), ['json'])
  assert.deepEqual(await root.skills.list(), [])
})

test('注册后其他高优先级来源覆盖同名技能时中止该步骤', integrated, async t => {
  const {root, open} = await fixture(t)
  const {api} = await open()
  const step = skills[0]
  const override = {
    name: 'maoe-' + step.name, description: '工作区定义', source: 'project-dsh', provider: 'other',
    invocation: {modelInvocable: true, userInvocable: true},
  }
  const remove = root.skills.registerProvider(() => ({
    name: 'other',
    async list() { return [{...override, rank: 1, locator: 'other'}] },
    async get() { return {...override, content: '外部内容'} },
  }))
  await assert.rejects(api.skill(step.name), /替换/)
  remove()
  assert.equal(await api.skill(step.name), step.body)
})

test('原生作业只公开状态，撤下插件能等待清理，不能停止其他插件的作业', integrated, async t => {
  const {root, open} = await fixture(t)
  root.jobs.attachController('other')
  const foreign = Promise.withResolvers()
  const other = root.jobs.start({
    kind: 'other', label: '其他作业',
    run: () => ({done: foreign.promise, cancel: () => foreign.resolve({status: 'killed'})}),
  })
  const {api, detach} = await open()
  const job = api.start('MAOE 试验', async (signal, id) => {
    assert.equal(root.jobs.get(id).status, 'running')
    return '私有产物'
  })
  assert.equal(await job.done, '私有产物')
  assert.equal(root.jobs.get(job.id).status, 'completed')
  const output = root.jobs.read(job.id)
  if ('chunks' in output) assert.deepEqual(output.chunks, [])
  else assert.equal(output.text, '')
  assert.doesNotMatch(JSON.stringify(output), /私有产物/)
  assert.equal(api.stop(other), false)
  const worker = async signal => {
    await new Promise(resolve => signal.addEventListener('abort', resolve, {once: true}))
    await new Promise(resolve => setImmediate(resolve))
    return '已清理'
  }
  const cancelled = api.start('停止', worker)
  const unloaded = api.start('卸载', worker)
  await Promise.resolve()
  assert.equal(api.stop(cancelled.id), true)
  assert.equal(await cancelled.done, '已清理')
  assert.equal(root.jobs.get(cancelled.id).status, 'killed')
  await detach()
  assert.equal(await unloaded.done, '已清理')
  assert.equal(root.jobs.get(unloaded.id).status, 'killed')
  assert.throws(() => api.start('不可执行', worker))
  assert.equal(root.jobs.get(other).status, 'running')
  assert.equal(root.jobs.kill(other), 'requested')
})

test('DSH 宿主关闭时等待后台交付清理，并保留上次持久化的检查点', integrated, async t => {
  const {root, open, dir} = await fixture(t)
  const {api} = await open()
  const ready = Promise.withResolvers()
  let stopped = false
  const job = api.start('MAOE 后台交付', async (signal, id) => {
    await api.write('run-2', {id, pending: true})
    ready.resolve()
    await new Promise(resolve => signal.addEventListener('abort', resolve, {once: true}))
    await new Promise(resolve => setImmediate(resolve))
    stopped = true
  })
  await ready.promise
  await root.fiber.dispose()
  assert.equal(stopped, true)
  await job.done
  const raw = JSON.parse(await readFile(join(dir, 'maoe.json'), 'utf8'))
  assert.deepEqual(raw.tables.records['run-2'], {id: job.id, pending: true})
})
