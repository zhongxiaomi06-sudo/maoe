// Pure selection only. The caller owns the project-scoped history, remaining
// time, atomic quota reservation, execution timeout and independent reviewer.
const providers = ['kimi', 'codex']
const names = {kimi: 'Kimi', codex: 'Codex'}
const phases = {
  test: {capability: 'review', label: '出题', preferred: 'codex'},
  implement: {capability: 'code', label: '实现', preferred: 'kimi'},
  review: {capability: 'review', label: '复核', preferred: 'codex'},
}
const noRoute = () => {
  throw Object.assign(new Error('本轮没有符合条件的模型。'), {code: 'NO_ROUTE'})
}

// History is chronological. Failures count against reliability but a quick
// failure must not make a provider look faster at completing work.
export function observations(id, phase, history) {
  const durations = []
  let count = 0, success = 0, seen = 0
  for (let i = history.length - 1; i >= 0 && seen < 24; i--) {
    const row = history[i]
    if (row?.id !== id || row.phase !== phase || typeof row.ok !== 'boolean' ||
        !Number.isFinite(row.ms) || row.ms < 0) continue
    seen++
    if (row.ok) durations.push(row.ms)
    if (row.latencyOnly) continue
    count++
    if (row.ok) success++
  }
  durations.sort((a, b) => a - b)
  return {count, success, p75: durations.length ? durations[Math.ceil(durations.length * 0.75) - 1] : null}
}

/** Rank eligible subscription routes. Scores are policy points, not price or quality estimates. */
export function selectRoute(input) {
  const {phase, profiles, history = [], remainingMs, prefer = null, exclude = []} = input ?? {}
  if (typeof phase !== 'string' || !Object.hasOwn(phases, phase) ||
      !Array.isArray(profiles) || !Array.isArray(history) || !Array.isArray(exclude) ||
      !exclude.every(id => typeof id === 'string') || ![null, 'long'].includes(prefer) ||
      !Number.isFinite(remainingMs) || remainingMs <= 0) noRoute()

  const {capability, label, preferred} = phases[phase]
  const ranked = []
  for (const id of providers) {
    if (exclude.includes(id)) continue
    const matches = profiles.filter(p => p?.id === id)
    if (matches.length !== 1) continue
    const p = matches[0]
    if (p.ready !== true || p.authorized !== true || p.subscription !== true || p.busy !== false ||
        ![undefined,'ok','degraded'].includes(p.health) ||
        !Number.isSafeInteger(p.remainingCalls) || p.remainingCalls < 1 ||
        !Array.isArray(p.capabilities) || !p.capabilities.includes(capability)) continue

    const {count, success, p75} = observations(id, phase, history)
    if (p75 !== null && p75 > remainingMs) continue
    // Smooth small samples toward neutral. Specialty, time pressure and spare
    // capacity are secondary to a consistent record of successful outcomes.
    const reliability = 72 * (success + 2) / (count + 4)
    const long = prefer === 'long' && p.capabilities.includes('long')
    const fit = (id === preferred ? 4 : 0) + (long ? 6 : 0)
    const pressure = p75 === null ? 4 : Math.max(success ? 0 : 4, 12 * (p75 / remainingMs))
    const reserve = p.remainingCalls > 1 ? 1 : 0
    const health = p.health === 'degraded' ? 24 : 0
    const score = Math.round((reliability + fit + reserve - pressure - health) * 100) / 100
    const reasons = [
      names[id] + ' 已获订阅授权，剩余 ' + p.remainingCalls + ' 次。',
      count ? '近 ' + count + ' 次' + label + '中成功 ' + success + ' 次。' :
        '尚无同类记录，按能力和分工选择。',
      p75 === null ? '尚无成功耗时记录，无法判断能否按时完成。' :
        (success?'成功耗时':'历史执行耗时')+'的第 75 百分位为 ' + p75 + ' 毫秒，剩余 ' + remainingMs + ' 毫秒。',
    ]
    if (long) reasons.push('支持本轮偏好的长上下文。')
    if (health) reasons.push('宿主标记服务降级，已调低优先级。')
    if (id === preferred) reasons.push('默认优先承担' + label + '。')
    ranked.push({id, score, reasons})
  }
  if (!ranked.length) noRoute()
  // Provider order is fixed above, so ties are stable even if discovery order varies.
  ranked.sort((a, b) => b.score - a.score)
  const {id, reasons} = ranked[0]
  return {id, reasons, ranked: ranked.map(({id, score}) => ({id, score}))}
}
