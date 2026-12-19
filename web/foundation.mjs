import {isAbsolute} from 'node:path'

export function keyOf(key) {
  if (typeof key !== 'string' || !/^[a-zA-Z0-9-]+$/.test(key) ||
      key === 'prototype' || Object.hasOwn(Object.prototype, key)) {
    throw new TypeError('无效的存储键')
  }
  return key
}

// Check keys before parsing. A schema that strips __proto__ would silently
// turn a rejected record into a different, apparently valid one.
export function plain(value) {
  if (value === null || typeof value !== 'object') return value
  const proto = Object.getPrototypeOf(value)
  if (!Array.isArray(value) && proto !== null && proto !== Object.prototype) {
    throw new TypeError('只允许普通 JSON 数据')
  }
  for (const key of Object.keys(value)) {
    if (key === '__proto__' || key === 'prototype' || key === 'constructor') {
      throw new TypeError('无效的 JSON 字段')
    }
    plain(value[key])
  }
  return value
}

export function launch(jobs, title, worker) {
  if (typeof title !== 'string' || !title.trim() || typeof worker !== 'function') {
    throw new TypeError('缺少任务名称或执行函数')
  }
  let result, settlement
  const id = jobs.start({
    kind: 'maoe', label: title,
    run() {
      const controller = new AbortController()
      const {signal} = controller
      // DSH assigns the id immediately after run() returns the producer hooks.
      result = Promise.resolve().then(() => {
        signal.throwIfAborted()
        return worker(signal, id)
      })
      // The registry requires a non-rejecting terminal status. Keep private
      // results and failures on the caller's promise, out of DSH logs.
      settlement = result.then(
        () => ({status: signal.aborted ? 'killed' : 'completed'}),
        () => ({status: signal.aborted ? 'killed' : 'failed'}),
      )
      return {done: settlement, cancel: () => controller.abort()}
    },
  })
  // Let the registry publish its snapshot before the caller observes done.
  const done = settlement.then(() => result)
  done.catch(() => {}) // A disconnected caller may never await its result.
  return {id, done}
}

export async function installFoundation(root, load, {dir, skills = []}) {
  if (typeof dir !== 'string' || !isAbsolute(dir)) throw new TypeError('需要私有存储目录的绝对路径')
  const [storage, json, domain, jobs, skill, {z}] = await Promise.all([
    'dsh-storage', 'dsh-storage-json', 'dsh-storage-domain', 'dsh-jobs-local', 'dsh-skill', 'zod',
  ].map(name => load(name)))
  const names = new Set()
  for (const {name, description, body} of skills) {
    if (typeof name !== 'string' || !skill.isSkillName(name) || names.has(name) ||
        typeof description !== 'string' || !description.trim() || typeof body !== 'string' || !body.trim()) {
      throw new TypeError('技能名称重复或内容无效')
    }
    names.add(name)
  }
  const schema = z.preprocess(plain, z.json())
  const spec = domain.defineDomain({
    name: 'maoe', version: 1, tables: {records: domain.domainTable(schema)},
  })
  await root.plugin(storage.default)
  await root.plugin(json, {root: dir})
  await root.plugin(domain, {backend: 'json'})
  await root.plugin(jobs.default, {})
  await root.plugin(skill.default, {})

  let api
  await root.plugin({
    name: 'maoe-foundation', inject: ['storageDomain', 'jobs', 'skills'],
    async apply(ctx) {
      const db = await ctx.storageDomain.open(spec)
      ctx.effect(() => () => db.close())
      const records = db.table('records')
      for (const key of records.keys()) keyOf(key)
      ctx.jobs.attachController('maoe')
      for (const {name, description, body} of skills) {
        ctx.skills.register({name, description, content: body, source: 'runtime'})
      }
      api = {
        // DSH's domain serializes writes, publishing only after durability.
        // Copies prevent callers from mutating the domain outside that queue.
        async read(key) { return structuredClone(records.get(keyOf(key)) ?? null) },
        async write(key, value) { await records.put(keyOf(key), schema.parse(value)) },
        async remove(key) { return records.delete(keyOf(key)) },
        async keys() { return [...records.keys()] },
        async skill(name) {
          const entry = await ctx.skills.get(name)
          if (!entry) throw new Error('技能未加载')
          return entry.content
        },
        start(title, worker) { return launch(ctx.jobs, title, worker) },
        stop(id) {
          const active = ctx.jobs.list().some(job =>
            job.id === id && job.kind === 'maoe' && job.status === 'running')
          return active && ctx.jobs.kill(id) === 'requested'
        },
      }
    },
  })
  if (!api) throw new Error('DSH 的存储、后台任务或技能服务未就绪')
  return api
}
