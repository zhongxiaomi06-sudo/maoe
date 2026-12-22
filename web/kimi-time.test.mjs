import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {mkdtemp, readFile, readdir, realpath, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {installNativeModel} from './native-model.mjs'
import {delegate, routes} from './studio-delegate.mjs'
import {callKimi, STUDIO_CODE_ORDER} from './kimi.mjs'

const model = routes.builder
const prompt = 'synthetic'
const long = 25 * 60_000
const host = long + 30_000

async function folder(t) {
  const dir = await realpath(await mkdtemp(join(tmpdir(), 'maoe-kimi-time-')))
  t.after(() => rm(dir, {recursive:true, force:true}))
  return dir
}

// Capture production limits without starting a CLI or waiting for timers.
function intercept(t) {
  const inner = [], outer = []
  t.mock.method(AbortSignal, 'timeout', ms => {
    outer.push(ms)
    return new AbortController().signal
  })
  t.mock.method(childProcess, 'execFile', (file, args, options, done) => {
    assert.equal(file, '/opt/homebrew/bin/kimi')
    if (args[0] === '-V') {
      assert.equal(options.timeout, 7000)
      done(null, '2.8.1\n', '')
    } else {
      inner.push(options.timeout)
      done(Object.assign(Error('timeout'), {killed:true}), '', 'timeout')
    }
    return {stdin:{end(){}}}
  })
  return {inner, outer}
}

test('only granted Kimi code and snapshot revisions get a longer Studio deadline', async t => {
  const dir = await folder(t)
  const {inner, outer} = intercept(t)
  for (const options of [{node:'author'}, {node:'revision', snapshot:'a'}]) {
    await assert.rejects(delegate({dir, role:'builder', prompt, ...options}), {code:'TIMEOUT'})
  }
  assert.deepEqual(outer, [host, host])
  await assert.rejects(callKimi({model, prompt, deep:true, STUDIO_CODE_ORDER:true}), {code:'TIMEOUT'})
  await assert.rejects(callKimi({model, prompt, [STUDIO_CODE_ORDER]:true}), {code:'TOOL_DENIED'})
  assert.deepEqual(inner, [long, long, 540_000])
})

test('native Kimi project changes both deadlines only with a write tool', async t => {
  const {inner, outer} = intercept(t)
  const engine = await installNativeModel({}, async () => ({}), [
    {id:'kimi', provider:'maoe-kimi', ready:true, model},
  ])
  for (const name of ['read_file','vote','write_file']) {
    const tools = [{name, description:'synthetic', parameters:{type:'object'}}]
    await assert.rejects(engine.project('kimi', {prompt, signal:new AbortController().signal,
      tools, invoke:async () => assert.fail('unexpected tool')}), {code:'TIMEOUT'})
  }
  assert.deepEqual(inner, [540_000,540_000,long])
  assert.deepEqual(outer, [540_000,540_000,host])
  await assert.rejects(engine.project('kimi', {signal:AbortSignal.abort()}), {code:'CANCELLED'})
})

test('cancelled Studio orders do not publish a late result or replay the request', async t => {
  const dir = await folder(t)
  const stop = new AbortController()
  const order = {dir, role:'builder', node:'code', prompt, driver:async ({signal}) => {
    stop.abort(Error('private cancellation reason'))
    assert.ok(signal.aborted)
    return {text:'late', input:7, output:2, model}
  }}
  await assert.rejects(delegate({...order, signal:AbortSignal.abort()}), {code:'CANCELLED'})
  assert.deepEqual(await readdir(dir), [])
  await assert.rejects(delegate({...order, signal:stop.signal}), {code:'CANCELLED'})
  const failure = JSON.parse(await readFile(join(dir,'code.failure.json'), 'utf8'))
  assert.deepEqual([failure.code, failure.input, failure.output], ['CANCELLED',7,2])
  assert.doesNotMatch(JSON.stringify(failure), /private|late/)
  assert.ok(!(await readdir(dir)).some(name => /receipt|\.txt$/.test(name)))
  await assert.rejects(delegate(order), {code:'CHECK_USAGE'})
})

test('Studio distinguishes a deadline from caller cancellation and preserves the director limit', async t => {
  const dir = await folder(t)
  let clock
  const timers = []
  t.mock.method(AbortSignal, 'timeout', ms => {
    timers.push(ms)
    clock = new AbortController()
    return clock.signal
  })
  for (const role of ['director','builder']) {
    const caller = new AbortController()
    const driver = async ({signal}) => {
      clock.abort()
      signal.throwIfAborted()
    }
    await assert.rejects(delegate({dir, role, node:role, prompt, signal:caller.signal, driver}), {code:'TIMEOUT'})
    assert.equal(caller.signal.aborted, false)
  }
  assert.deepEqual(timers, [540_000,host])
})
