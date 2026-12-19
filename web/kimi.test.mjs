import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {mkdir, readdir, readFile, readlink, stat, writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import test from 'node:test'
import {callKimi, probeKimi} from './kimi.mjs'

const model = 'kimi-code/k3.1-pro'
const prompt = '--auto $(id) ; "不许读取文件"'
const lines = (...rows) => rows.map(x => JSON.stringify(x)).join('\n') + '\n'
const answer = lines(
  {role: 'meta', type: 'system.version', version: '2.8.1'},
  {role: 'assistant', content: '  请核对截止时间。\n'},
  {role: 'meta', type: 'session.resume_hint', content: 'private session id'},
)

// Intercept every invocation. Tests never launch the CLI or read a login.
function stub(t, respond) {
  return t.mock.method(childProcess, 'execFile', (file, args, options, cb) => {
    assert.equal(file, '/opt/homebrew/bin/kimi')
    assert.ok(!options.shell && options.timeout > 0 && options.maxBuffer > 0)
    Promise.resolve().then(() => respond(args, options)).then(
      stdout => cb(null, stdout, ''), err => cb(err, '', err.message),
    )
    return {stdin: {end() {}}}
  })
}

async function journal(home, ...events) {
  const main = join(home, 'sessions', 'wd_work_1', 'session_1', 'agents', 'main')
  await mkdir(main, {recursive: true})
  await writeFile(join(main, 'wire.jsonl'), lines(...events))
}

test('probe allows only a managed OAuth provider and the pinned default alias', async t => {
  let line = 'managed:kimi-code  type=kimi  models=3  source=oauth\n\nDefault model: ' + model + '\n'
  stub(t, args => {
    assert.deepEqual(args, ['provider', 'list'])
    return line
  })
  assert.deepEqual(await probeKimi(), {ready: true, model, via: 'Kimi Code CLI · OAuth'})
  const original = line
  for (const [from, to] of [['oauth', 'inline'], ['managed:', 'custom:'], ['k3.1-pro', 'other']]) {
    line = original.replace(from, to)
    assert.equal((await probeKimi()).ready, false)
  }
})

test('isolates the CLI and reads only the final text and this invocation’s usage', async t => {
  let home
  stub(t, async (args, {cwd, env}) => {
    home = env.KIMI_CODE_HOME
    assert.ok(!env.KIMI_API_KEY && !env.KIMI_CODE_BASE_URL && !env.NODE_OPTIONS)
    assert.equal(env.KIMI_DISABLE_TELEMETRY, '1')
    assert.equal(env.KIMI_LOOP_MAX_ATTEMPTS_PER_STEP, '1')
    assert.match(await readlink(join(home, 'credentials')), /\/\.kimi-code\/credentials$/)
    assert.match(await readFile(join(home, 'config.toml'), 'utf8'), /https:\/\/api\.kimi\.com\/coding\/v1/)
    assert.deepEqual(await readdir(cwd), [])
    assert.deepEqual(await readdir(args[1]), [])
    const agent = await readFile(args[3], 'utf8')
    assert.match(agent, /\ntools: \[\]\nsubagents: \[\]\n/)
    assert.deepEqual(args, ['--skills-dir', args[1], '--agent-file', args[3],
      '--model', model, '--output-format', 'stream-json', '--prompt=' + prompt])
    await journal(home,
      {type: 'llm.tools_snapshot', tools: []},
      {type: 'usage.record', agentId: 'main', usageScope: 'turn', model,
        usage: {inputOther: 17, inputCacheRead: 5, inputCacheCreation: 1, output: 77}},
      {type: 'context.append_loop_event', event: {type: 'step.end', usage: {output: 77}}},
      {type: 'turn.ended', reason: 'completed', replyModel: {model: 'k3.1-pro'}},
    )
    return answer
  })
  assert.deepEqual(await callKimi({prompt, model}), {
    text: '请核对截止时间。', model: 'k3.1-pro', input: 23, output: 77,
  })
  await assert.rejects(stat(home), {code: 'ENOENT'})
})

test('missing provider telemetry stays unknown', async t => {
  stub(t, () => answer)
  assert.deepEqual(await callKimi({prompt, model}), {
    text: '请核对截止时间。', model: null, input: null, output: null,
  })
})

test('the CLI zero-fills missing usage even for a non-empty reply', async t => {
  stub(t, async (_, {env}) => {
    await journal(env.KIMI_CODE_HOME, {
      type: 'usage.record', agentId: 'main', usageScope: 'turn', model,
      usage: {inputOther: 0, output: 0},
    })
    return answer
  })
  assert.deepEqual(await callKimi({prompt, model}), {
    text: '请核对截止时间。', model: null, input: null, output: null,
  })
})

test('rejects unsafe dispatches before starting a process', async t => {
  const spy = stub(t, () => answer)
  for (const [overrides, code] of [
    [{model: 'other'}, 'UNAVAILABLE'], [{prompt: ' /goal do more'}, 'TOOL_DENIED'],
    [{prompt: '私'.repeat(16001)}, 'LIMIT'], [{prompt: '\0'}, 'PROTOCOL'],
    [{signal: AbortSignal.abort()}, 'TIMEOUT'],
  ]) await assert.rejects(callKimi({prompt, model, ...overrides}), {code})
  assert.equal(spy.mock.callCount(), 0)
})

test('rejects tools, partial answers, oversized or invalid messages', async t => {
  let response
  stub(t, () => response)
  for (const [raw, code] of [
    [lines({role: 'assistant', tool_calls: [{id: 'a'}]}), 'TOOL_DENIED'],
    [lines({role: 'tool', content: 'do not return'}), 'TOOL_DENIED'],
    [answer + answer, 'PROTOCOL'], ['Not JSON', 'PROTOCOL'], ['{}', 'PROTOCOL'],
    [lines({role: 'assistant', content: '文'.repeat(4501)}), 'LIMIT'],
  ]) {
    response = raw
    await assert.rejects(callKimi({prompt, model}), {code})
  }
})

test('checks the wire for unexpected tool exposure or incomplete generations', async t => {
  let event
  stub(t, async (_, {env}) => {
    await journal(env.KIMI_CODE_HOME, event)
    return answer
  })
  for (const [row, code] of [
    [{type: 'llm.tools_snapshot', tools: [{name: 'shell'}]}, 'TOOL_DENIED'],
    [{type: 'context.append_loop_event', event: {type: 'step.end', rawFinishReason: 'length'}}, 'LIMIT'],
    [{type: 'turn.ended', reason: 'failed'}, 'PROTOCOL'],
    [{type: 'turn.ended', reason: 'completed', replyModel: {model: 'other'}}, 'PROTOCOL'],
  ]) {
    event = row
    await assert.rejects(callKimi({prompt, model}), {code})
  }
})

test('does not propagate credentials, account information, stderr or subprocess arguments', async t => {
  let dir
  stub(t, (_, {env}) => {
    dir = env.KIMI_CODE_HOME
    throw new Error('401 credential fake-secret ' + prompt)
  })
  await assert.rejects(callKimi({prompt, model}), {code: 'AUTH', message: 'Kimi Code 调用未完成'})
  await assert.rejects(stat(dir), {code: 'ENOENT'})
})
