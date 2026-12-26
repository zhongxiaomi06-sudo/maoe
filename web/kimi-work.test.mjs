import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {existsSync} from 'node:fs'
import {link, mkdir, mkdtemp, readdir, readFile, rename, rm, symlink, writeFile} from 'node:fs/promises'
import {createServer} from 'node:http'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {promisify} from 'node:util'
import {kimiWork, kimiProject} from './kimi-work.mjs'
import {openProjectTools} from './kimi-project.mjs'

const model = 'kimi-code/k3.1-pro'
const prompt = '请查证后交付。'
const cli = '/opt/homebrew/bin/kimi'
const files = ['TASK.md', 'SOURCES.md']
const source = ['任务', '证据']

async function fixture(t) {
  const dir = await mkdtemp(join(tmpdir(), 'maoe-kimi-unit-'))
  t.after(() => rm(dir, {recursive: true, force: true}))
  for (const [i, name] of files.entries()) await writeFile(join(dir, name), source[i] + '\n')
  return dir
}

function stub(t, handle, version = '2.8.1') {
  return t.mock.method(childProcess, 'execFile', (path, args, opts, done) => {
    assert.equal(path, cli)
    if (args[0] === '-V') done(null, version+'\n', '')
    else handle(args, opts).then(value => done(null, value, ''), err => done(err, '', err.message))
    return {stdin: {end() {}}}
  })
}

// Real Kimi Code CLI and genuine file tools against a synthetic, local-only LLM.
// The second home has no login link. Never connect the CLI to a real provider.
if (existsSync(cli)) test('Kimi CLI confines native Read to the two snapshots, denying a third file and an external file', async t => {
  const run = promisify(childProcess.execFile)
  const dir = await fixture(t)
  const {stdout:version} = await run(cli, ['-V'], {cwd:dir,timeout:7000,
    env:{HOME:dir,KIMI_CODE_HOME:dir,PATH:'/opt/homebrew/bin:/usr/bin:/bin',
      KIMI_DISABLE_TELEMETRY:'1', KIMI_DISABLE_CRON:'1', KIMI_CODE_NO_AUTO_UPDATE:'1',
      KIMI_CODE_MODEL_CATALOG_REFRESH_ON_START:'0'}})
  let extra = false, project = false, reply, exposed
  const api = createServer(async (req, res) => {
    let body = ''
    for await (const chunk of req) body += chunk
    const data = JSON.parse(body)
    exposed = data.tools.map(x => x.function.name)
    const first = data.messages.at(-1).role === 'user'
    if (!first) reply = data.messages.filter(x => x.role === 'tool').map(x => x.content)
    const paths = project ? ['read_file', 'vote'] : extra ? [...files, 'unapproved.md', join(dir, 'other.md')] : files
    const calls = paths.map((path, index) => ({
      index, type: 'function', id: 'call_' + index,
      function: {name: project ? 'mcp__maoe__' + path : 'Read', arguments: JSON.stringify({path})},
    }))
    res.writeHead(200, {'Content-Type': 'text/event-stream'})
    function send(delta, finish_reason, usage) {
      res.write('data: ' + JSON.stringify({
        id: 'fake', object: 'chat.completion.chunk', created: Date.now(), model: 'k3.1-pro',
        choices: [{index: 0, delta, finish_reason}], usage,
      }) + '\n\n')
    }
    send(first ? {role: 'assistant', tool_calls: calls} : {role: 'assistant', content: '查证完成'}, null)
    send({}, first ? 'tool_calls' : 'stop', {prompt_tokens: 11, completion_tokens: 7, total_tokens: 18})
    res.end('data: [DONE]\n\n')
  })
  await new Promise(resolve => api.listen(0, '127.0.0.1', resolve))
  t.after(() => api.close())
  await writeFile(join(dir, 'other.md'), 'outside')
  // Exercise a full-sized excerpt including blank lines, Unicode, and literal tabs.
  const large = ('[S1]\t原文\n\n' + 'a'.repeat(825) + '\n').repeat(57)
  await writeFile(join(dir, 'SOURCES.md'), large)
  stub(t, async (args, opts) => {
    const home = opts.env.KIMI_CODE_HOME
    const test = await mkdtemp(join(dir, 'local-'))
    const config = (await readFile(join(home, 'config.toml'), 'utf8'))
      .replaceAll('managed:kimi-code', 'test')
      .replace('type = "kimi"', 'type = "openai"')
      .replace('https://api.kimi.com/coding/v1', 'http://127.0.0.1:' + api.address().port + '/v1')
      .replace('api_key = ""', 'api_key = "fixture"')
      .replace(/^oauth = .*$/m, '')
    assert.doesNotMatch(config, /oauth|https:/)
    await writeFile(join(test, 'config.toml'), config)
    if (project) await writeFile(join(test, 'mcp.json'), await readFile(join(home, 'mcp.json')))
    opts.env.KIMI_CODE_HOME = test
    if (extra) await writeFile(join(opts.cwd, 'unapproved.md'), 'third file')
    const {stdout} = await run(cli, args, {...opts, timeout: 15000})
    await rename(join(test, 'sessions'), join(home, 'sessions'))
    return stdout
  }, version.trim())
  const result = await kimiWork({dir, prompt, deep: true})
  assert.deepEqual(exposed, ['Read'])
  assert.equal(reply[1].split('\n').map(line => line.replace(/^\d+\t/, '')).join('\n') + '\n', large)
  assert.equal(result.input, 22)
  assert.equal(result.output, 14)
  assert.equal(result.text, '查证完成')
  assert.deepEqual(result.tools.map(x => x.file).sort(), [...files].sort())
  extra = true
  await assert.rejects(kimiWork({dir, prompt, deep: false}), {code: 'TOOL_DENIED'})
  assert.equal(reply.length, 4)
  for (const answer of reply.slice(2)) assert.match(answer, /denied by permission rule/)
  assert.doesNotMatch(reply.join(''), /third file|outside/)
  project = true
  extra = false
  const calls = []
  const check = await kimiProject({tools: publicTools, prompt, invoke: async (name, args) => {
    calls.push([name, args])
    return name === 'read_file' ? '示例文件内容。\n' + '中'.repeat(4000) : '{"vote":true}'
  }})
  assert.deepEqual(exposed.sort(), publicTools.map(t => 'mcp__maoe__' + t.name).sort())
  assert.deepEqual(calls.sort(), [['read_file', {path: 'read_file'}], ['vote', {path: 'vote'}]])
  assert.equal(check.text, '查证完成')
  assert.equal(check.input, 22)
  assert.equal(check.output, 14)
  assert.deepEqual(Object.keys(check).sort(), ['input', 'model', 'ms', 'output', 'responseModel', 'text'])
  assert.match(reply[0], /示例文件内容/)
})

const encode = rows => rows.map(row => JSON.stringify(row)).join('\n') + '\n'
const answer = encode([{role: 'meta', type: 'system.version', version: '2.8.1'}, {role: 'assistant', content: '已查证'}])
test('unverified CLI never starts a turn, known but changed runtime never supplies a receipt',async t=>{
  const dir=await fixture(t)
  let attempts=0
  const first=stub(t,async()=>{attempts++;return answer},'2.11.1')
  await assert.rejects(kimiWork({dir,prompt}),{code:'UNAVAILABLE'})
  assert.equal(attempts,0)
  first.mock.restore()
  stub(t,async()=>{attempts++;return answer},'2.11.0')
  await assert.rejects(kimiWork({dir,prompt}),{code:'PROTOCOL'})
  assert.equal(attempts,1)
})
const event = data => ({type: 'context.append_loop_event', agentId: 'main', event: data})
const usage = {type: 'usage.record', usageScope: 'turn', agentId: 'main', model,
  usage: {inputOther: 8, inputCacheRead: 4, inputCacheCreation: 1, output: 6}}
function journal(cwd, deep = true) {
  return [
    {type: 'profile.bind', modelAlias: model, activeToolNames: ['Read'], thinkingEffort: deep ? 'high' : 'low'},
    {type: 'llm.tools_snapshot', tools: [{name: 'Read'}]},
    ...files.flatMap((file, i) => [
      event({type: 'tool.call', name: 'Read', uuid: 'u' + i, toolCallId: 'call' + i,
        display: {operation: 'read', path: join(cwd, file)}}),
      event({type: 'tool.result', parentUuid: 'u' + i, toolCallId: 'call' + i,
        result: {output: '1\t' + source[i]}}),
    ]),
    usage, event({type: 'step.end', rawFinishReason: 'tool_calls'}),
    usage, event({type: 'step.end', rawFinishReason: 'stop'}),
    {type: 'turn.ended', reason: 'completed', replyModel: {model: 'k3.1-pro'}},
  ]
}
async function save(home, rows) {
  const dir = join(home, 'sessions', 'test', 'agents', 'main')
  await mkdir(dir, {recursive: true})
  await writeFile(join(dir, 'wire.jsonl'), encode(rows))
}

test('pins profile, request, limits, and telemetry, leaves no private session behind', async t => {
  const dir = await fixture(t)
  let privateHome
  stub(t, async (args, {cwd, env, signal, timeout}) => {
    privateHome = env.KIMI_CODE_HOME
    assert.notEqual(cwd, dir)
    assert.deepEqual((await readdir(cwd)).sort(), [...files].sort())
    assert.deepEqual(await readdir(args[1]), [])
    assert.equal(args.at(-1), '--prompt=' + prompt)
    assert.equal(env.HOME, cwd)
    assert.equal(env.KIMI_LOOP_MAX_STEPS_PER_TURN, '3')
    assert.equal(env.KIMI_LOOP_MAX_ATTEMPTS_PER_STEP, '1')
    assert.equal(signal.aborted, false)
    assert.equal(timeout, 540000)
    const settings = await readFile(join(privateHome, 'config.toml'), 'utf8')
    assert.match(settings, /default_effort = "high"/)
    assert.match(settings, /decision = "deny"/)
    assert.ok(settings.includes('Read(!' + cwd + '/{TASK.md,SOURCES.md})'))
    assert.match(await readFile(args[3], 'utf8'), /tools: \[Read\]\nsubagents: \[\]/)
    await save(privateHome, journal(cwd))
    return answer
  })
  const {ms, ...result} = await kimiWork({dir, prompt, signal: new AbortController().signal, deep: true})
  assert.ok(Number.isFinite(ms))
  assert.deepEqual(result, {text: '已查证', model, input: 26, output: 12, responseModel: 'k3.1-pro',
    tools: files.map(file => ({name: 'Read', file, ok: true}))})
  assert.equal(existsSync(privateHome), false)
})

test('tool intent, unsuccessful reads, wrong text and missing receipts never count', async t => {
  const dir = await fixture(t)
  let change
  stub(t, async (_, {cwd, env}) => {
    const rows = journal(cwd, false)
    change(rows)
    await save(env.KIMI_CODE_HOME, rows)
    return answer
  })
  for (const [mutate, code] of [
    [rows => rows.splice(2, 4), 'TOOL_DENIED'],
    [rows => rows.splice(5, 1), 'TOOL_DENIED'],
    [rows => { rows[5].event.result.output = '1\t证' }, 'TOOL_DENIED'],
    [rows => { rows[4].event.display.path = rows[2].event.display.path }, 'TOOL_DENIED'],
    [rows => { rows[4].event.display.path = '/other/TASK.md' }, 'TOOL_DENIED'],
    [rows => { rows[5].event.result.isError = true }, 'TOOL_DENIED'],
    [rows => { rows[5].event.parentUuid = 'u0' }, 'TOOL_DENIED'],
    [rows => { rows[1].tools.push({name: 'Bash'}) }, 'TOOL_DENIED'],
    [rows => { rows[2].event.name = 'Edit' }, 'TOOL_DENIED'],
    [rows => { rows[9].event.rawFinishReason = 'length' }, 'LIMIT'],
    [rows => { rows[10].replyModel.model = 'other' }, 'PROTOCOL'],
    [rows => rows.splice(6, 1), 'PROTOCOL'],
  ]) {
    change = mutate
    await assert.rejects(kimiWork({dir, prompt}), {code})
  }
})

test('invalid, oversized, aborted and linked inputs are rejected before any call', async t => {
  const dir = await fixture(t)
  const spy = stub(t, async () => answer)
  await assert.rejects(kimiWork({dir, prompt, model: 'other'}), {code: 'ROUTES'})
  await assert.rejects(kimiWork({dir, prompt: '/goal unsafe'}), {code: 'TOOL_DENIED'})
  await assert.rejects(kimiWork({dir, prompt, signal: AbortSignal.abort()}), {code: 'TIMEOUT'})
  await assert.rejects(kimiWork({dir, prompt: 'x'.repeat(8193)}), {code: 'LIMIT'})
  await writeFile(join(dir, 'TASK.md'), 'x'.repeat(50000))
  await assert.rejects(kimiWork({dir, prompt}), {code: 'LIMIT'})
  const linked = await mkdtemp(join(dir, 'links-'))
  await symlink(join(dir, 'SOURCES.md'), join(linked, 'TASK.md'))
  await assert.rejects(kimiWork({dir: linked, prompt}), {code: 'TOOL_DENIED'})
  const hardlinked = await mkdtemp(join(dir, 'hardlinks-'))
  await link(join(dir, 'SOURCES.md'), join(hardlinked, 'TASK.md'))
  await assert.rejects(kimiWork({dir: hardlinked, prompt}), {code: 'TOOL_DENIED'})
  assert.equal(spy.mock.callCount(), 0)
})

test('do not leak subprocess arguments or errors', async t => {
  const dir = await fixture(t)
  stub(t, async () => { throw Error('401 credential example-value') })
  await assert.rejects(kimiWork({dir, prompt}), {code: 'AUTH', message: 'Kimi Code 原生查证未完成'})
})

const publicTools = ['list_files', 'read_file', 'search_code', 'research', 'write_file', 'test_project',
  'read_history', 'propose', 'vote']
  .map(name => ({name, description: name + ' test', parameters: {
    type: 'object', properties: {path: {type: 'string'}}, required: ['path'], additionalProperties: false,
  }}))

test('Kimi project rejects unregistered commands, abort, route changes and missing callbacks', async t => {
  const spy = stub(t, async () => answer)
  const opts = {tools: publicTools, prompt, invoke: async () => 'hello'}
  for (const name of ['Read', 'Bash', 'write_file, Bash', 'mcp__maoe__vote']) {
    await assert.rejects(kimiProject({...opts, tools: [{...publicTools[0], name}]}), {code: 'TOOL_DENIED'})
  }
  await assert.rejects(kimiProject({...opts, tools: []}), {code: 'TOOL_DENIED'})
  await assert.rejects(kimiProject({...opts, signal: AbortSignal.abort()}), {code: 'TIMEOUT'})
  await assert.rejects(kimiProject({...opts, prompt: '/goal test'}), {code: 'TOOL_DENIED'})
  await assert.rejects(kimiProject({...opts, model: 'other'}), {code: 'ROUTES'})
  await assert.rejects(kimiProject({...opts, invoke: null}), {code: 'PROTOCOL'})
  assert.equal(spy.mock.callCount(), 0)
})

test('per-task MCP requires local capability, rejects web origins, and binds one vote to the actual callback', async t => {
  const calls = []
  const project = await openProjectTools({tools: [publicTools.at(-1)], invoke: async (name, args) => {
    calls.push([name, args])
    return 'received'
  }})
  t.after(() => project.close())
  const {url, headers} = project.settings.mcpServers.maoe
  const args = {path: 'a'}
  const vote = (id, extra) => fetch(url, {
    method: 'POST', headers: {'Content-Type': 'application/json', ...headers, ...extra},
    body: JSON.stringify({jsonrpc: '2.0', id, method: 'tools/call', params: {name: 'vote', arguments: args}}),
  })
  assert.equal((await vote(1, {'x-maoe-run': 'other'})).status, 403)
  assert.equal((await vote(2, {Origin: 'https://example.org'})).status, 403)
  assert.equal((await (await vote(3)).json()).result.content[0].text, 'received')
  assert.throws(() => project.verify([]), {code: 'TOOL_DENIED'})
  const record = {name: 'mcp__maoe__vote', args, output: 'received'}
  assert.throws(() => project.verify([{...record, output: 'forged'}]), {code: 'TOOL_DENIED'})
  project.verify([record])
  assert.equal((await (await vote(4)).json()).error.code, -32602)
  assert.deepEqual(calls, [['vote', args]])
})
