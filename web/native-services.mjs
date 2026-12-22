import {isAbsolute} from 'node:path'
import {keyOf, launch, plain} from './foundation.mjs'

const skillName = name => 'maoe-' + name

// The web host already provides jobs, skills and the storage hub. Keep its
// default JSON backend and all profile-level routes unchanged. A second,
// named DSH backend retains the existing MAOE directory and v1 file format.
export async function nativeFoundation(ctx, load, {dir, skills = [], research = false, projects = false}) {
  const backendName = projects ? 'maoe-projects' : research ? 'maoe-research' : 'maoe-deliveries'
  if (typeof dir !== 'string' || !isAbsolute(dir)) throw new TypeError('需要私有存储目录的绝对路径')
  const [{JsonStorageBackend}, domain, {isSkillName}, {z}] = await Promise.all([
    'dsh-storage-json', 'dsh-storage-domain', 'dsh-skill', 'zod',
  ].map(name => load(name)))
  const bodies = new Map()
  for (const {name, description, body} of skills) {
    if (typeof name !== 'string' || !isSkillName(name) || bodies.has(name) ||
        typeof description !== 'string' || !description.trim() ||
        typeof body !== 'string' || !body.trim()) {
      throw new TypeError('技能名称重复或内容无效')
    }
    bodies.set(name, body)
  }

  const schema = z.preprocess(plain, z.json())
  const spec = domain.defineDomain({
    name: projects ? 'maoe_projects' : research ? 'maoe_research' : 'maoe', version: 1, tables: {records: domain.domainTable(schema)},
  })
  const backend = new JsonStorageBackend(dir)
  const facility = new domain.DomainFacility(ctx, {backend: backendName})
  const release = ctx.storage.backend.register(backendName, backend)
  const unregister = []
  const active = new Map()
  let disposed = false
  async function dispose() {
    if (disposed) return
    disposed = true
    try {
      for (const id of active.keys()) stop(id)
      await Promise.allSettled(active.values())
      await facility.closeAll()
    } finally {
      for (const undo of unregister.reverse()) undo()
      release()
      await backend.close()
    }
  }
  function stop(id) {
    // Never let the MAOE stop button affect a job from another plugin.
    return active.has(id) && ctx.jobs.kill(id) === 'requested'
  }
  try {
    const db = await facility.open(spec)
    const records = db.table('records')
    for (const key of records.keys()) keyOf(key)
    const occupied = new Set((await ctx.skills.list()).map(entry => entry.name))
    for (const {name, description, body} of skills) {
      if (occupied.has(skillName(name))) throw new Error('MAOE 技能名称冲突')
      // These are pipeline instructions (including local validation IDs).
      // Keep them out of unrelated DSH model prompts and slash commands.
      unregister.push(ctx.skills.register({
        name: skillName(name), description, content: body, source: 'runtime', provider: 'maoe',
        invocation: {modelInvocable: false, userInvocable: false},
      }))
    }
    if (!research && !projects) unregister.push(ctx.jobs.attachController('maoe'))
    ctx.effect(() => dispose)
    return {
      async read(key) { return structuredClone(records.get(keyOf(key)) ?? null) },
      async write(key, value) { await records.put(keyOf(key), schema.parse(value)) },
      async remove(key) { return records.delete(keyOf(key)) },
      async keys() { return [...records.keys()] },
      async skill(name) {
        if (!bodies.has(name)) throw new Error('技能未加载')
        const entry = await ctx.skills.get(skillName(name))
        if (entry?.provider !== 'maoe' || entry.content !== bodies.get(name)) {
          throw new Error('MAOE 技能已被替换')
        }
        return entry.content
      },
      start(title, worker) {
        if (disposed) throw new Error('MAOE 已停止')
        const job = launch(ctx.jobs, title, worker)
        active.set(job.id, job.done)
        const forget = () => active.delete(job.id)
        job.done.then(forget, forget)
        return job
      },
      stop,
    }
  } catch (error) {
    await dispose()
    throw error
  }
}
