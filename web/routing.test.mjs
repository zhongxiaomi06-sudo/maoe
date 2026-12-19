import assert from 'node:assert/strict'
import { test } from 'node:test'
import { rankRoutes } from './routing.mjs'

const profiles = ['kimi', 'codex', 'deepseek'].map(id => ({
  id, name: id, model: id + '-v1', provider: 'provider-' + id, via: 'client-' + id, ready: true,
}))
const base = { profiles, stage: 'write', kind: 'document', chars: 120, history: [] }
const rank = options => rankRoutes({ ...base, ...options })
const top = options => rank(options)[0].id
const score = (history, id = 'deepseek') => rank({ history }).find(item => item.id === id).score
function rows(id, count, overrides = {}) {
  const { provider, model, via } = profiles.find(p => p.id === id)
  return Array.from({ length: count }, () => ({
    id, provider, model, via, stage: base.stage, kind: base.kind, ok: true,
    input: null, output: null, ms: null, verified: null, feedback: null, ...overrides,
  }))
}

test('首轮按任务和长度分工，不依赖入口传入顺序', () => {
  assert.equal(top({ chars: 750 }), 'deepseek')
  assert.equal(top({ chars: 751 }), 'kimi')
  assert.equal(top({ kind: 'code', stage: 'spec', chars: 5000 }), 'deepseek')
  assert.equal(top({ kind: 'code', stage: 'implement' }), 'codex')
  assert.equal(top({ kind: 'code', stage: 'repair' }), 'codex')
  assert.equal(top({ kind: 'code', stage: 'review' }), 'deepseek')
  assert.deepEqual(rank({ profiles: [...profiles].reverse() }), rank())
  for (const r of rank()) {
    assert.match(r.why, /0 次/)
    assert.match(r.why, /用量和费用未知/)
    assert.ok(Number.isFinite(r.score))
  }
})

test('排除指定参与者、未授权、身份不全或重复的入口，无可用项时返回空数组', () => {
  assert.equal(top({ kind: 'code', stage: 'implement', exclude: ['codex'] }), 'deepseek')
  assert.deepEqual(rank({ exclude: profiles.map(p => p.id) }), [])
  assert.deepEqual(rank({ profiles: [{ ...profiles[0], ready: false }, { ...profiles[1], via: '' },
    profiles[2], profiles[2]] }), [])
  assert.deepEqual(rank({ stage: 'other' }), [])
})

test('入口、供应商、请求模型、授权渠道、阶段、任务类型需全部匹配', () => {
  const history = ['id', 'provider', 'model', 'via', 'stage', 'kind'].flatMap(key =>
    rows('deepseek', 10, { [key]: 'unrelated', ok: false }))
  history.push(null, ...rows('deepseek', 20, { ok: 'true' }))
  assert.deepEqual(rank({ history }), rank())
  assert.deepEqual(rank({ history: [...rows('kimi', 2), ...history] }), rank({ history: rows('kimi', 2) }))
})

test('单条异常或偶然好评不翻转首选，多次失败或独立验收可更换首选', () => {
  assert.equal(top({ history: rows('deepseek', 1, { ok: false }) }), 'deepseek')
  assert.equal(top({ history: rows('kimi', 1, { verified: true, feedback: 'up' }) }), 'deepseek')
  assert.equal(top({ exclude: ['deepseek'], history: rows('kimi', 1, { ok: false }) }), 'kimi')
  const promoted = rank({ history: rows('deepseek', 4, { ok: false }) })[0]
  assert.equal(promoted.id, 'kimi')
  assert.match(promoted.why, /DeepSeek 的 4 次同类记录/)
  assert.equal(top({ history: rows('deepseek', 5, { verified: false }) }), 'kimi')
  const history = rows('kimi', 5, { verified: true })
  assert.equal(top({ history }), 'kimi')
  assert.match(rank({ history })[0].why, /5 次.*独立验收通过 5\/5/)
  assert.ok(score(history, 'kimi') > score(rows('kimi', 5), 'kimi'))
  assert.equal(top({ history, exclude: ['kimi'] }), 'deepseek')
})

test('人工反馈影响后续选择，失败调用不能靠好评或短耗时获益', () => {
  const up = rows('kimi', 7, { feedback: 'up' })
  const down = rows('deepseek', 7, { feedback: 'down' })
  assert.equal(top({ history: up }), 'kimi')
  assert.equal(top({ history: down }), 'kimi')
  const failures = rows('deepseek', 7, { ok: false })
  assert.equal(score(failures), score(rows('deepseek', 7, {
    ok: false, verified: true, feedback: 'up', ms: 1, input: 2, output: 1,
  })))
})

test('已知用量与耗时仅作弱信号，缺失、部分缺失和无效计量不视为免费', () => {
  const peers = rows('kimi', 5, { input: 900, output: 100, ms: 1200 })
  const compare = metrics => score([...peers, ...rows('deepseek', 5, metrics)])
  assert.ok(compare({ ms: 500 }) > compare({ ms: 7000 }))
  assert.ok(compare({ input: 80, output: 20 }) > compare({ input: 3000, output: 1000 }))
  assert.equal(compare({ input: 10 }), compare({}))
  assert.equal(compare({ ms: NaN, output: -1, input: 3 }), compare({}))
  assert.equal(compare({ input: 0, output: 0 }), compare({}))
  assert.equal(compare({}), compare({ input: 500, output: 500, ms: 1200 }))
  const sparse = rank({ history: [...peers, ...rows('deepseek', 1, { input: 900, ms: 1 })] })
  assert.match(sparse.find(r => r.id === 'deepseek').why, /用量未知.*费用未知/)
  assert.equal(top({ history: [...peers, ...rows('deepseek', 5, {
    ms: 100, input: 10, output: 10, verified: false,
  })] }), 'kimi')
})

test('按同入口最近 24 次加权，旧记录、项目名、正文、价格均不进入排序或解释', () => {
  const good = rows('deepseek', 5, { verified: true })
  const bad = rows('deepseek', 5, { ok: false })
  assert.ok(score([...good, ...bad]) < score([...bad, ...good]))
  const recent = rows('deepseek', 24)
  assert.deepEqual(rank({ history: [...bad, ...recent] }), rank({ history: recent }))
  assert.match(rank({ history: recent })[0].why, /24 次/)
  const history = Object.freeze(recent.map(row => Object.freeze({
    ...row, text: 'private-input', project: 'private-project', cost: 999,
  })))
  assert.deepEqual(rank({ history }), rank({ history: recent }))
  assert.doesNotMatch(JSON.stringify(rank({ history })), /private|999/)
})

test('离线小工具沿用文案首选，历史只参考小工具', () => {
  const same = { kind: 'app' }
  const docs = rows('deepseek', 8, { ok: false })
  const apps = rows('deepseek', 8, { kind: 'app', ok: false })
  assert.equal(top({ ...same, history: docs }), 'deepseek')
  assert.equal(top({ ...same, history: apps }), 'kimi')
  assert.equal(top({ ...same, chars: 800 }), 'kimi')
  assert.match(rank(same)[0].why, /离线小工具/)
  assert.match(rank({ ...same, stage: 'spec' })[0].why, /离线小工具/)
  assert.deepEqual(rank({ history: apps }), rank())
})
