import assert from 'node:assert/strict'
import test from 'node:test'
import {selectRoute} from './task-routing.mjs'

const profile = (id, overrides = {}) => ({
  id, ready: true, authorized: true, subscription: true, remainingCalls: 3,
  capabilities: ['code', 'review', 'long'], busy: false, ...overrides,
})
const route = (options = {}) => selectRoute({
  phase: 'implement', profiles: [profile('kimi'), profile('codex')], remainingMs: 1000, ...options,
})
const sample = (id, ok, ms, phase = 'implement') => ({id, phase, ok, ms})
const rejects = options => assert.throws(() => route(options), {code: 'NO_ROUTE'})

test('冷启动按能力分工，明确提示缺少耗时依据', () => {
  const result = route({prefer: 'long', remainingMs: 1})
  assert.equal(result.id, 'kimi')
  assert.match(result.reasons.join(''), /尚无成功耗时/)
  assert.equal(route({phase: 'review'}).id, 'codex')
  assert.deepEqual(route({profiles: [profile('codex'), profile('kimi')]}), route())
})

test('拒绝未授权、订阅外、忙碌、未就绪、额度异常和能力不符的候选者', () => {
  for (const invalid of [
    {ready: false}, {authorized: undefined}, {authorized: 'true'}, {subscription: false},
    {subscription: 1}, {busy: true}, {busy: undefined}, {remainingCalls: 0},
    {remainingCalls: -1}, {remainingCalls: 0.5}, {remainingCalls: Infinity},
    {remainingCalls: '1'}, {capabilities: 'code'}, {capabilities: ['review', 'long']},
  ]) {
    const bad = profile('kimi', invalid)
    rejects({profiles: [bad]})
    assert.deepEqual(route({profiles: [bad, profile('codex')]}).ranked.map(p => p.id), ['codex'])
  }
  rejects({phase: 'review', profiles: [profile('codex', {capabilities: ['code']})]})
  rejects({profiles: [null, profile('unknown')]})
  rejects({profiles: [profile('kimi'), profile('kimi', {authorized: false})]})
})

test('格式不合规、无剩余时间或无可用路线时返回 NO_ROUTE', () => {
  assert.throws(() => selectRoute(), {code: 'NO_ROUTE'})
  for (const options of [
    {profiles: []}, {profiles: null}, {history: {}}, {exclude: 'kimi'}, {exclude: [null]},
    {phase: '__proto__'}, {phase: 'other'}, {prefer: 'short'}, {remainingMs: undefined},
    {remainingMs: 0}, {remainingMs: -1}, {remainingMs: NaN}, {remainingMs: Infinity},
  ]) rejects(options)
})

test('复核尊重执行者回避，缺少独立复核者时不回退给本人', () => {
  const options = {phase: 'review', exclude: ['codex']}
  assert.equal(route(options).id, 'kimi')
  rejects({...options, profiles: [profile('codex')]})
  rejects({exclude: ['kimi', 'codex']})
})

test('长上下文是偏好，单一普通上下文模型仍可接单', () => {
  const regular = profile('kimi', {capabilities: ['code']})
  const profiles = [regular, profile('codex')]
  assert.equal(route({profiles}).id, 'kimi')
  assert.equal(route({profiles, prefer: 'long'}).id, 'codex')
  assert.equal(route({profiles: [regular], prefer: 'long'}).id, 'kimi')
})

test('同阶段稳定成功的模型可取代默认分工，即使它更慢', () => {
  for (const [phase, preferred, other] of [['implement', 'kimi', 'codex'], ['review', 'codex', 'kimi']]) {
    const history = Array.from({length: 8}, () => [
      sample(preferred, false, 1, phase), sample(other, true, 900, phase),
    ]).flat()
    const result = route({phase, history})
    assert.equal(result.id, other)
    assert.ok(result.ranked[0].score > result.ranked[1].score)
  }
})

test('仅取最近 24 条同阶段有效结果，不混用其他阶段及畸形记录', () => {
  const recent = Array.from({length: 24}, () => sample('kimi', true, 20))
  const history = [
    sample('kimi', false, 1), ...recent, sample('kimi', false, 3, 'review'),
    sample('kimi', true, -1), sample('codex', 'yes', 1), sample('kimi', false, NaN), null,
  ]
  assert.deepEqual(route({history}), route({history: recent}))
  assert.match(route({history}).reasons.join(''), /24 次实现中成功 24 次/)
})

test('只用成功耗时判断时限，恰好达到第 75 百分位允许调度', () => {
  const history = [10, 300, 20, 900].map(ms => sample('kimi', true, ms))
  history.push(sample('kimi', false, 1), sample('kimi', false, 1))
  const options = {history, profiles: [profile('kimi')]}
  assert.match(route({...options, remainingMs: 300}).reasons.join(''), /300 毫秒/)
  rejects({...options, remainingMs: 299})
  assert.equal(route({history, remainingMs: 299}).id, 'codex')
})

test('相同成功率下时间紧迫会改变优先级，剩余次数只作次要因素', () => {
  const history = [sample('kimi', true, 900), sample('codex', true, 100)]
  assert.equal(route({history, remainingMs: 10000}).id, 'kimi')
  assert.equal(route({history, remainingMs: 1000}).id, 'codex')
  const profiles = [profile('kimi', {remainingCalls: 1}), profile('codex')]
  assert.ok(route({profiles}).ranked[0].score < route().ranked[0].score)
  assert.equal(route({profiles}).id, 'kimi')
})

test('只返回路由字段，输入可冻结，有限的极大时长不会产生无穷分数', () => {
  const metadata = 'NOT_FOR_OUTPUT'
  const profiles = Object.freeze([Object.freeze(profile('kimi', {metadata}))])
  const history = Object.freeze([Object.freeze({...sample('kimi', true, Number.MAX_VALUE), metadata})])
  const result = route({profiles, history, remainingMs: Number.MAX_VALUE})
  assert.deepEqual(Object.keys(result).sort(), ['id', 'ranked', 'reasons'])
  assert.deepEqual(Object.keys(result.ranked[0]).sort(), ['id', 'score'])
  assert.ok(Number.isFinite(result.ranked[0].score))
  assert.ok(!JSON.stringify(result).includes(metadata))
})
