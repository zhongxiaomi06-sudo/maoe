import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {mkdir, readdir, readFile, readlink, stat, writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import test from 'node:test'
import {callKimi, probeKimi, STUDIO_TEST_ORDER} from './kimi.mjs'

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

test('probe requires an audited CLI before checking the managed OAuth provider and pinned alias', async t => {
  let version='2.8.1',providers=0
  let line = 'managed:kimi-code  type=kimi  models=3  source=oauth\n\nDefault model: ' + model + '\n'
  stub(t, (args,{cwd,env}) => {
    if (args[0]==='-V') {
      assert.equal(cwd,env.KIMI_CODE_HOME)
      return version+'\n'
    }
    providers++
    assert.deepEqual(args, ['provider', 'list'])
    return line
  })
  assert.deepEqual(await probeKimi(), {ready: true, model, via: 'Kimi Code CLI · OAuth'})
  version='2.11.1'
  assert.equal((await probeKimi()).ready,false)
  assert.equal(providers,1)
  version='2.11.0'
  assert.equal((await probeKimi()).ready,true)
  const original = line
  for (const [from, to] of [['oauth', 'inline'], ['managed:', 'custom:'], ['k3.1-pro', 'other']]) {
    line = original.replace(from, to)
    assert.equal((await probeKimi()).ready, false)
  }
})

test('unknown or conflicting CLI metadata cannot prove completion', async t => {
  let output=answer.replace('2.8.1','3.0.0')
  stub(t,()=>output)
  await assert.rejects(callKimi({model,prompt}),{code:'PROTOCOL'})
  output=lines({role:'meta',type:'system.version',version:'2.11.0'})+answer
  await assert.rejects(callKimi({model,prompt}),{code:'PROTOCOL'})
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
    assert.match(await readFile(join(home, 'config.toml'), 'utf8'), /default_effort = "low"\nmax_output_size = 2048/)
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

test('deep research raises Kimi effort and output budget in the disposable profile only', async t => {
  const text = '答'.repeat(6000)
  const spy = stub(t, async (args, {env, timeout}) => {
    const config = await readFile(join(env.KIMI_CODE_HOME, 'config.toml'), 'utf8')
    assert.match(config, /max_context_size = 65536/)
    assert.match(config, /default_effort = "high"\nmax_output_size = 16384/)
    assert.equal(timeout, 540000)
    assert.equal(args.at(-1), '--prompt=' + '读'.repeat(16384))
    return lines({role:'assistant', content:text})
  })
  await assert.rejects(callKimi({model, prompt, deep:'high'}), {code:'PROTOCOL'})
  await assert.rejects(callKimi({model, prompt:'读'.repeat(16385), deep:true}), {code:'LIMIT'})
  assert.equal(spy.mock.callCount(), 0)
  const result = await callKimi({model, prompt:'读'.repeat(16384), deep:true})
  assert.equal(result.text, text)
})

test('missing provider telemetry stays unknown', async t => {
  stub(t, () => answer)
  assert.deepEqual(await callKimi({prompt, model}), {
    text: '请核对截止时间。', model: null, input: null, output: null,
  })
})

const testOrder = {model, prompt, deep:false, [STUDIO_TEST_ORDER]:true}
const metered = {
  type:'usage.record', agentId:'main', usageScope:'turn', model,
  usage:{inputOther:9, inputCacheRead:5, inputCacheCreation:1, output:72},
}

test('Studio test author has one bounded, low-effort, tool-free text response only', async t => {
  const calls = []
  stub(t, async (args, {env, timeout}) => {
    const config = await readFile(join(env.KIMI_CODE_HOME, 'config.toml'), 'utf8')
    assert.match(config, /default_effort = "low"/)
    assert.doesNotMatch(config, /image_in/)
    assert.match(await readFile(args[3], 'utf8'), /tools: \[\]\nsubagents: \[\]/)
    assert.equal(env.KIMI_LOOP_MAX_ATTEMPTS_PER_STEP, '1')
    assert.equal(env.KIMI_LOOP_MAX_STEPS_PER_TURN, '1')
    calls.push([Number(config.match(/max_output_size = (\d+)/)[1]), timeout])
    await journal(env.KIMI_CODE_HOME, metered)
    return lines({role:'assistant', content:'a'.repeat(10000)})
  })
  for (const bad of [{deep:true}, {images:[]}, {images:null}, {prompt:' /help'},
    {[STUDIO_TEST_ORDER]:1}, {[STUDIO_TEST_ORDER]:false}]) {
    await assert.rejects(callKimi({...testOrder, ...bad}), {code:'TOOL_DENIED'})
  }
  const reply = await callKimi(testOrder)
  assert.deepEqual([reply.text.length,reply.input,reply.output],[10000,15,72])
  await assert.rejects(callKimi({prompt,model,STUDIO_TEST_ORDER:true}), {code:'LIMIT'})
  assert.deepEqual(calls, [[6144,180000],[2048,90000]])
})

test('Studio failures retain only the measured counters before cleanup and never retry', async t => {
  let entry, stdout, home
  const spy = stub(t, async (_, {env}) => {
    home = env.KIMI_CODE_HOME
    await journal(home, metered, entry || {type:'private',text:'private-journal'})
    if (stdout === null) throw Error('401 credential private-error')
    return stdout
  })
  let calls = 0
  for (const [raw, event, code] of [
    [lines({role:'assistant',content:'a'.repeat(10001)}),null,'LIMIT'],
    [lines({role:'assistant',content:'private-answer',finish_reason:'length'}),null,'LIMIT'],
    [answer,{type:'context.append_loop_event',event:{type:'step.end',rawFinishReason:'max_tokens'}},'LIMIT'],
    [answer,{type:'context.append_loop_event',event:{type:'tool.call'}},'TOOL_DENIED'],
    [answer,{type:'profile.bind',thinkingEffort:'high'},'PROTOCOL'],
    [answer,{type:'turn.ended',reason:'failed'},'PROTOCOL'],
    [lines({role:'meta',type:'turn.step.retrying'})+answer,null,'NETWORK'],
    ['private-invalid',null,'PROTOCOL'], [null,null,'AUTH'],
  ]) {
    entry=event
    stdout=raw
    await assert.rejects(callKimi(testOrder), err => {
      assert.equal(err.code,code)
      assert.deepEqual(err.observed,{partialInput:15,partialOutput:72})
      assert.doesNotMatch(JSON.stringify(err),/private|session_1|maoe-kimi-/)
      return true
    })
    await assert.rejects(stat(home), {code:'ENOENT'})
    assert.equal(spy.mock.callCount(), ++calls)
  }
})

test('untrusted or missing counters never get estimated from a failed Studio reply', async t => {
  let rows
  stub(t, async (_, {env}) => {
    await journal(env.KIMI_CODE_HOME,...rows)
    return 'invalid'
  })
  for (const [events, expected] of [
    [[metered,metered],undefined], [[{...metered,model:'other'}],undefined],
    [[{...metered,usage:{inputOther:0,output:0}}],undefined],
    [[{...metered,usage:{inputOther:'private',output:2}}],{partialOutput:2}],
  ]) {
    rows=events
    await assert.rejects(callKimi(testOrder), err => {
      assert.equal(err.code,'PROTOCOL')
      assert.deepEqual(err.observed,expected)
      return true
    })
  }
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
