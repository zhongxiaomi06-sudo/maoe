// Product defaults, not measured speed, price or model quality. History can
// overturn these preferences. Scores are ranking points, never probabilities.
const tasks = {
  spec: ['规格与测试设计', 'deepseek', 'codex', 'kimi'],
  code: ['代码实现', 'codex', 'deepseek', 'kimi'],
  repair: ['代码修复', 'codex', 'deepseek', 'kimi'],
  check: ['代码复核', 'deepseek', 'codex', 'kimi'],
  brief: ['短文', 'deepseek', 'kimi', 'codex'],
  long: ['长文', 'kimi', 'deepseek', 'codex'],
}
const points = [62, 56, 50]
const dimensions = ['id', 'provider', 'model', 'via']
const windowSize = 24
const decay = 0.92
const priorWeight = 4

function taskFor(stage, kind, chars) {
  if (stage === 'spec') return tasks.spec
  if (kind === 'code') {
    if (stage === 'review') return tasks.check
    return stage === 'repair' ? tasks.repair : tasks.code
  }
  return chars > 750 ? tasks.long : tasks.brief
}

function observed(row) {
  if (!row.ok) return -24
  const checks = row.verified === true ? 16 : row.verified === false ? -24 : 0
  const human = row.feedback === 'up' ? 11 : row.feedback === 'down' ? -17 : 0
  // One exceptional call cannot erase the six-point initial lead.
  return Math.max(-24, Math.min(24, 3 + checks + human))
}

function median(values) {
  if (!values.length) return null
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2
}

function summarize(profile, stage, kind, history) {
  const recent = []
  for (let i = history.length - 1; i >= 0 && recent.length < windowSize; i--) {
    const row = history[i]
    if (row?.stage === stage && row.kind === kind && typeof row.ok === 'boolean' &&
        dimensions.every(key => row[key] === profile[key])) recent.push(row)
  }
  const success = recent.filter(row => row.ok)
  const times = success.map(row => row.ms).filter(ms => Number.isFinite(ms) && ms >= 0 && ms <= Number.MAX_SAFE_INTEGER)
  const tokens = success
    .filter(row => [row.input, row.output].every(x => Number.isSafeInteger(x) && x >= 0))
    .map(row => row.input + row.output).filter(n => n > 0 && Number.isSafeInteger(n))
  let weight = 0, evidence = 0
  for (const [age, row] of recent.entries()) {
    weight += decay ** age
    evidence += observed(row) * decay ** age
  }
  return {
    count: recent.length, failed: recent.length - success.length, evidence, weight,
    verified: success.filter(row => typeof row.verified === 'boolean').length,
    passed: success.filter(row => row.verified === true).length,
    up: success.filter(row => row.feedback === 'up').length,
    down: success.filter(row => row.feedback === 'down').length,
    ms: median(times), tokens: median(tokens), timings: times.length, metered: tokens.length,
  }
}

// Only compare successful calls, with at least two measurements per route.
// Unknown measurements have no effect. Tokens are not converted into money.
function relative(value, baseline) {
  if (value == null || baseline == null || value === baseline) return 0
  return (baseline - value) / (baseline + value)
}

function explain(task, position, s, change) {
  const intro = task + '默认第 ' + position + ' 顺位'
  if (!s.count) return intro + '，同类记录 0 次，未调分。用量和费用未知。'
  const facts = ['参考最近 ' + s.count + ' 次同类调用', '失败 ' + s.failed + ' 次']
  if (s.verified) facts.push('独立验收通过 ' + s.passed + '/' + s.verified)
  if (s.up || s.down) facts.push('好评 ' + s.up + ' 次、差评 ' + s.down + ' 次')
  if (s.ms != null) facts.push('耗时中位数 ' + Math.round(s.ms) + ' 毫秒')
  facts.push(s.tokens == null ? '用量未知' : '用量中位数 ' + s.tokens + ' token')
  return intro + '。' + facts.join('，') + '，调整 ' + (change > 0 ? '+' : '') + change + ' 分。费用未知。'
}

/** Rank available routes using only per-call statistics, never project content. */
export function rankRoutes({ profiles = [], stage, kind, chars = 0, history = [], exclude = [] }) {
  if (!['write', 'spec', 'implement', 'review', 'repair'].includes(stage) ||
      !['document', 'code', 'app'].includes(kind)) return []
  const [label, ...order] = taskFor(stage, kind, chars)
  const task = kind === 'app' ? '离线小工具' : label
  const candidates = []
  for (const [index, id] of order.entries()) {
    const matches = profiles.filter(p => p?.id === id)
    const profile = matches[0]
    if (exclude.includes(id) || matches.length !== 1 || profile.ready !== true ||
        !dimensions.every(key => typeof profile[key] === 'string' && profile[key].trim())) continue
    candidates.push({ id, index, stats: summarize(profile, stage, kind, history) })
  }
  const time = median(candidates.filter(c => c.stats.timings >= 2).map(c => c.stats.ms))
  const usage = median(candidates.filter(c => c.stats.metered >= 2).map(c => c.stats.tokens))
  const ranked = candidates.map(({ id, index, stats }) => {
    const speed = stats.timings >= 2 ? relative(stats.ms, time) : 0
    const economy = stats.metered >= 2 ? relative(stats.tokens, usage) : 0
    const adjustment = (stats.evidence + stats.weight * (2 * speed + economy)) /
      (stats.weight + priorWeight)
    const change = Math.round(adjustment * 10) / 10
    const score = Math.round((points[index] + change) * 10) / 10
    return { id, why: explain(task, index + 1, stats, change), score }
  }).sort((a, b) => b.score - a.score)
  if (ranked.length && ranked[0].id !== candidates[0].id) {
    const names = { deepseek: 'DeepSeek', kimi: 'Kimi', codex: 'Codex' }
    const first = candidates[0]
    const reason = first.stats.count ? '参考 ' + names[first.id] + ' 的 ' + first.stats.count +
      ' 次同类记录后调整了首选。' : '根据历史表现升为首选。'
    ranked[0].why = reason + ranked[0].why
  }
  return ranked
}
