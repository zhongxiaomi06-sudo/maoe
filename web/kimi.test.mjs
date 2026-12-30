import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {link, mkdir, mkdtemp, realpath, rm, symlink, readdir, readFile, readlink, stat, writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import test from 'node:test'
import {accountHome} from './account-link.mjs'
import {callKimi, kimiStatus, probeKimi, STUDIO_TEST_ORDER, STUDIO_CODE_ORDER, SHORT_IMPLEMENTATION,
  ENGINEERING_INPUT, DESKTOP_PAGE_OUTPUT, kimiFailureLabel} from './kimi.mjs'

const model = 'kimi-code/k3.1-pro'
const prompt = '--auto $(id) ; "不许读取文件"'
const lines = (...rows) => rows.map(x => JSON.stringify(x)).join('\n') + '\n'
const answer = lines(
  {role: 'meta', type: 'system.version', version: '2.8.1'},
  {role: 'assistant', content: '  请核对截止时间。\n'},
  {role: 'meta', type: 'session.resume_hint', content: 'private session id'},
)

// Model tests intercept every invocation. They never call a provider or read a login.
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

async function profile(t) {
  const home = await realpath(await mkdtemp(join(tmpdir(),'maoe-probe-')))
  const previous = process.env.HOME
  t.after(async () => {
    if (previous === undefined) delete process.env.HOME
    else process.env.HOME = previous
    await rm(home, {recursive:true, force:true})
  })
  process.env.HOME = home
  assert.equal(accountHome(),home)
  const dir = join(home,'.kimi-code')
  await mkdir(dir)
  return join(dir,'config.toml')
}

function simulateProbe(t, respond) {
  return t.mock.method(childProcess,'execFile',(file,args,{cwd,env,timeout,maxBuffer},done) => {
    assert.equal(file,'/usr/bin/sandbox-exec')
    assert.deepEqual(args.slice(0,5),['-D','WORK='+cwd,'-D','CONFIG='+join(env.KIMI_CODE_HOME,'config.toml'),'-p'])
    assert.match(args[5],/\(deny default\)/)
    assert.doesNotMatch(args[5],/allow (network|file-write)|credentials/)
    assert.equal(args[6],'/opt/homebrew/bin/kimi')
    assert.ok(timeout>0 && maxBuffer>0 && env.HOME===cwd)
    assert.equal(env.KIMI_CODE_MODEL_CATALOG_REFRESH_ON_START,'0')
    assert.ok(!env.KIMI_API_KEY && !env.KIMI_MODEL_NAME && !env.NODE_OPTIONS)
    const argv = args.slice(7)
    if (argv[0]==='-V') assert.equal(cwd,env.KIMI_CODE_HOME)
    else {
      assert.deepEqual(argv,['provider','list'])
      assert.equal(env.KIMI_CODE_HOME,join(process.env.HOME,'.kimi-code'))
    }
    Promise.resolve().then(()=>respond(argv)).then(
      out=>done(null,out,''), error=>done(error,'',error.message))
    return {stdin:{end(){}}}
  })
}

test('probe requires an audited CLI before checking the managed OAuth provider and pinned alias', async t => {
  const file = await profile(t)
  await writeFile(file,'synthetic')
  let version='2.8.1', providers=0
  const record = 'managed:kimi-code  type=kimi  models=3  source=oauth\n'
  const original = record + '\nDefault model: ' + model + '\n'
  let line = original
  simulateProbe(t, args => {
    if (args[0]==='-V') return version+'\n'
    providers++
    if (line===null) throw Error('PRIVATE')
    return line
  })
  assert.deepEqual(await probeKimi(), {ready: true, model, via: 'Kimi Code CLI · OAuth'})
  version='2.11.1'
  assert.equal((await kimiStatus()).code,'CLI_UNSUPPORTED')
  assert.equal((await probeKimi()).ready,false)
  assert.equal(providers,1)
  version='2.11.0'
  line = original.replaceAll('\n','\r\n')
  assert.equal((await probeKimi()).ready,true)
  for (const [sample,code] of [
    ['No providers configured.\n','PROVIDER_ABSENT'],
    [original.replace('oauth','inline'),'OAUTH_MISMATCH'],
    [original.replace('oauth','apiJson(PRIVATE)'),'OAUTH_MISMATCH'],
    [original.replace('type=kimi','type=openai'),'OAUTH_MISMATCH'],
    [original.replace('managed:','PRIVATE:'),'MANAGED_ABSENT'],
    [original.replace('models=3','models=0'),'MODELS_ABSENT'],
    [record,'DEFAULT_MODEL_MISMATCH'],
    [original.replace('k3.1-pro','PRIVATE'),'DEFAULT_MODEL_MISMATCH'],
    [record + original,'LIST_FORMAT'],
    [original + 'Default model: PRIVATE\n','LIST_FORMAT'],
    ['PRIVATE\n'+original,'LIST_FORMAT'],
    ['','LIST_FORMAT'], [null,'LIST_FAILED'],
  ]) {
    line = sample
    const status = await kimiStatus()
    assert.equal(status.code,code)
    assert.doesNotMatch(JSON.stringify(status),/PRIVATE|maoe-probe-/)
    assert.equal((await probeKimi()).ready,false)
  }
  line = original.replace('k3.1-pro','k3')
  assert.deepEqual(await kimiStatus(), {version, code:'DEFAULT_MODEL_MISMATCH',managedType:'kimi',
    managedOAuth:true, managedSource:'oauth', otherKimiOAuth:false, defaultModel:'kimi-code/k3'})
  assert.equal((await probeKimi()).ready,false)
  line = record.replace('managed:','PRIVATE:') + line.replace('oauth','inline')
  assert.deepEqual(await kimiStatus(), {version,code:'OAUTH_MISMATCH',managedType:'kimi',
    managedOAuth:false, managedSource:'inline', otherKimiOAuth:true, defaultModel:'kimi-code/k3'})
  assert.equal((await probeKimi()).ready,false)
})

test('probe never initializes an absent profile or follows links, refuses changed configuration', async t => {
  const file = await profile(t)
  let lists = 0
  simulateProbe(t, async args => {
    if (args[0]==='-V') return '2.11.0'
    lists++
    await writeFile(file,'changed')
    return 'managed:kimi-code  type=kimi  models=1  source=oauth\n\nDefault model: '+model+'\n'
  })
  assert.equal((await kimiStatus()).code,'CONFIG_ABSENT')
  assert.deepEqual(await readdir(join(process.env.HOME,'.kimi-code')),[])
  await symlink('missing',file)
  assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
  await rm(file)
  await writeFile(file,'test')
  await link(file,file+'.duplicate')
  assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
  assert.equal(lists,0)
  await rm(file+'.duplicate')
  assert.equal((await kimiStatus()).code,'CONFIG_CHANGED')
  assert.equal(lists,1)
})

// Only the version and plain provider commands reach the installed CLI. The
// synthetic account has no login, credentials, projects or external access.
test('real sandboxed CLI distinguishes managed OAuth and inline even without credentials', {
  skip:process.platform!=='darwin' || !existsSync('/usr/bin/sandbox-exec') || !existsSync('/opt/homebrew/bin/kimi')
}, async t => {
  const file = await profile(t)
  const dir = join(process.env.HOME,'.kimi-code')
  const aliases = ['k3','k3.1-pro'].map(id => `
[models."kimi-code/${id}"]
provider = "managed:kimi-code"
model = "${id}"
max_context_size = 32768
`).join('')
  for (const [alias,oauth,code] of [
    ['k3',true,'DEFAULT_MODEL_MISMATCH'],
    ['k3',false,'OAUTH_MISMATCH'],
    ['k3.1-pro',true,'CONFIGURED'],
  ]) {
    const sample = `default_model = "kimi-code/${alias}"
[providers."managed:kimi-code"]
type = "kimi"
base_url = "https://api.kimi.com/coding/v1"
api_key = ""
${oauth ? 'oauth = { storage = "file", key = "oauth/kimi-code" }' : ''}
${aliases}`
    await writeFile(file,sample)
    const result = await kimiStatus()
    assert.equal(result.code,code)
    assert.equal(result.defaultModel,'kimi-code/'+alias)
    assert.equal(result.managedOAuth,oauth)
    assert.equal(result.managedSource,oauth ? 'oauth' : 'inline')
    assert.equal(result.otherKimiOAuth,false)
    assert.deepEqual(await readdir(dir),['config.toml'])
    assert.equal(await readFile(file,'utf8'),sample)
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

const pageOrder = {model, prompt:'IMPLEMENT synthetic', deep:true,
  [STUDIO_CODE_ORDER]:true, [ENGINEERING_INPUT]:true, [DESKTOP_PAGE_OUTPUT]:true}
const completed = {type:'turn.ended',agentId:'main',reason:'completed',replyModel:{model:'k3.1-pro'}}
function pageBytes(n){
  const files={'src/desktop/index.html':'<main>示例</main>','src/desktop/style.css':'body{}',
    'src/desktop/game.js':'/* synthetic */'}
  const size=n-Buffer.byteLength(JSON.stringify({files}))
  const js=Math.min(size,40000)
  const pad=length=>length?'/*'+'p'.repeat(length-4)+'*/':''
  files['src/desktop/game.js']+=pad(js)
  files['src/desktop/style.css']+=pad(size-js)
  const text=JSON.stringify({files})
  assert.equal(Buffer.byteLength(text),n)
  return text
}

test('desktop page transport uses UTF-8 bytes, keeps token limits and requires a complete metered turn',async t=>{
  let text,effort
  const mock=stub(t,async (_, {env,timeout,maxBuffer})=>{
    const config=await readFile(join(env.KIMI_CODE_HOME,'config.toml'),'utf8')
    assert.match(config,/max_context_size = 65536/)
    assert.ok(config.includes('default_effort = "'+effort+'"\nmax_output_size = 16384'))
    assert.equal(timeout,25*60_000)
    assert.equal(maxBuffer,128*1024)
    assert.equal(env.KIMI_CODE_WATCH,'0')
    assert.equal(env.KIMI_LOOP_MAX_ATTEMPTS_PER_STEP,'1')
    assert.equal(env.KIMI_LOOP_MAX_STEPS_PER_TURN,'1')
    await journal(env.KIMI_CODE_HOME,{type:'profile.bind',thinkingEffort:effort},metered,completed)
    return lines({role:'assistant',content:text})
  })
  for(const low of [false,true]){
    effort=low?'low':'high'
    const opts={...pageOrder,[SHORT_IMPLEMENTATION]:low}
    for(const n of [20005,48000,72000]){
      text=pageBytes(n)
      const result=await callKimi(opts)
      assert.ok(result.text===text)
      assert.deepEqual([result.input,result.output,result.model],[15,72,'k3.1-pro'])
    }
    text=pageBytes(72001)
    assert.ok(text.length<72000)
    await assert.rejects(callKimi(opts),e=>{
      assert.deepEqual([e.code,e.stage,e.journalHint],['LIMIT','OUTPUT_BYTES','COMPLETED'])
      assert.ok(kimiFailureLabel(e.stage))
      assert.deepEqual(e.observed,{partialInput:15,partialOutput:72})
      assert.doesNotMatch(JSON.stringify(e),/synthetic|desktop|\.html|\.js|示例/)
      return true
    })
  }
  assert.equal(mock.mock.callCount(),8)
})

test('desktop page delegate retains exact transport evidence separately from file and frozen suite checks',async t=>{
  const {delegate}=await import('./studio-delegate.mjs')
  const {readKimiReceipt}=await import('./engineering-receipts.mjs')
  const {mergeFiles}=await import('./engineering-contract.mjs')
  const {caps}=await import('./engineering-policy.mjs')
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-page-receipt-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const testPath='src/desktop/maoe.test.mjs'
  const frozen={[testPath]:'import test from "node:test"\nimport assert from "node:assert/strict"\n'}
  const sample=JSON.parse(pageBytes(30000)).files
  const spec={files:Object.keys(sample)}
  const overhead=Buffer.byteLength(JSON.stringify({...frozen,...sample}))-30000
  let output
  const mock=stub(t,async(_, {env})=>{
    await journal(env.KIMI_CODE_HOME,{type:'profile.bind',thinkingEffort:'low'},metered,completed)
    return lines({role:'assistant',content:output})
  })
  const args={dir,role:'builder',prompt:pageOrder.prompt,[SHORT_IMPLEMENTATION]:true,[DESKTOP_PAGE_OUTPUT]:true}
  const step={node:'implement-2',id:'kimi',phase:'implement',effort:'low'}
  output=pageBytes(caps.assembled-overhead)
  assert.ok(await delegate({...args,node:step.node})===output)
  const {text,receipt}=await readKimiReceipt(dir,step,args.prompt)
  assert.ok(text===output)
  assert.deepEqual([receipt.input,receipt.output],[15,72])
  const files=mergeFiles(frozen,JSON.parse(text).files,spec)
  assert.equal(files[testPath],frozen[testPath])
  assert.equal(Buffer.byteLength(JSON.stringify(files)),caps.assembled)
  const extra=JSON.parse(pageBytes(caps.assembled-overhead+1)).files
  assert.throws(()=>mergeFiles(frozen,extra,spec),{code:'LIMIT'})
  assert.throws(()=>mergeFiles(frozen,{...sample,[spec.files[0]]:'x'.repeat(caps.file+1)},spec),{code:'SCOPE'})
  assert.throws(()=>mergeFiles(frozen,{...sample,...frozen},spec),{code:'SCOPE'})
  for(const [node,grant,size,stage] of [
    ['implement-3',false,30000,'OUTPUT_CHARS'],['implement-4',true,caps.assembled+1,'OUTPUT_BYTES']
  ]){
    output=pageBytes(size)
    const job={...args,node,[DESKTOP_PAGE_OUTPUT]:grant}
    await assert.rejects(delegate(job),{code:'LIMIT'})
    const data=await readFile(join(dir,node+'.failure.json'),'utf8')
    assert.doesNotMatch(data,/synthetic|desktop|\.html|\.js|示例/)
    const failure=JSON.parse(data)
    assert.deepEqual([failure.stage,failure.journalHint,failure.input,failure.output],[stage,'COMPLETED',15,72])
    assert.ok(!(await readdir(dir)).some(file=>[node+'.txt',node+'.receipt.json'].includes(file)))
    await assert.rejects(delegate(job),{code:'CHECK_USAGE'})
  }
  assert.equal(mock.mock.callCount(),3)
})

test('desktop page budget cannot be opted into by ordinary tasks, prompt text, JSON or an unrelated symbol',async t=>{
  let text='x'.repeat(20001)
  const mock=stub(t,async (_, {env})=>{
    await journal(env.KIMI_CODE_HOME,metered,completed)
    return lines({role:'assistant',content:text})
  })
  for(const change of [{deep:false},{images:[]},{prompt:'REVIEW synthetic'},{prompt:'TEST synthetic'},
    {[STUDIO_CODE_ORDER]:false},{[ENGINEERING_INPUT]:false},{[STUDIO_TEST_ORDER]:true},
    {[DESKTOP_PAGE_OUTPUT]:1},{[DESKTOP_PAGE_OUTPUT]:72000}])
    await assert.rejects(callKimi({...pageOrder,...change}),{code:'TOOL_DENIED'})
  assert.equal(mock.mock.callCount(),0)
  const {[DESKTOP_PAGE_OUTPUT]:unused,...engineering}=pageOrder
  const forged={...engineering,...JSON.parse('{"DESKTOP_PAGE_OUTPUT":true}'),
    [Symbol.for('bounded desktop implementation response')]:true}
  await assert.rejects(callKimi(forged),{code:'LIMIT',stage:'OUTPUT_CHARS',journalHint:'COMPLETED'})
  assert.ok(kimiFailureLabel('OUTPUT_CHARS'))
  await assert.rejects(callKimi({...pageOrder,[DESKTOP_PAGE_OUTPUT]:false}),{code:'LIMIT'})
  await assert.rejects(callKimi({model,prompt:pageOrder.prompt,deep:true}),{code:'LIMIT'})
  text='x'.repeat(20000)
  assert.ok((await callKimi(engineering)).text===text)
  assert.equal(mock.mock.callCount(),4)
})

test('desktop page transport never recovers truncated or unmetered output from a completed journal hint',async t=>{
  let rows,extra
  const mock=stub(t,async (_, {env})=>{
    await journal(env.KIMI_CODE_HOME,...rows)
    return lines({role:'assistant',content:pageBytes(25000),...extra})
  })
  const end=fields=>({type:'context.append_loop_event',event:{type:'step.end',...fields}})
  const scenarios=[
    [[metered,completed],{finish_reason:'length'},'STREAM','LIMIT','COMPLETED'],
    [[metered,completed],{finish_reason:'max_tokens'},'STREAM','LIMIT','COMPLETED'],
    [[metered,completed],{finish_reason:'truncated'},'STREAM','LIMIT','COMPLETED'],
    [[metered,end({rawFinishReason:'length'}),completed],{},'RECEIPT','LIMIT','TRUNCATED'],
    [[metered,end({providerFinishReason:'max_tokens'}),completed],{},'RECEIPT','LIMIT','TRUNCATED'],
    [[metered,end({finishReason:'length'}),completed],{},'RECEIPT','LIMIT','TRUNCATED'],
    [[metered,{...completed,rawFinishReason:'truncated'}],{},'RECEIPT','LIMIT','TRUNCATED'],
    [[metered,completed],{tool_calls:[{}]},'STREAM','TOOL_DENIED','COMPLETED'],
    [[completed],{},'RECEIPT','NO_RECEIPT','COMPLETED'],
    [[metered,metered,completed],{},'RECEIPT','PROTOCOL','COMPLETED'],
    [[metered],{},'RECEIPT','NO_RECEIPT','OPEN'],
  ]
  for(const [events,meta,stage,code,journalHint] of scenarios){
    rows=events
    extra=meta
    await assert.rejects(callKimi(pageOrder),e=>{
      assert.deepEqual([e.code,e.stage,e.journalHint],[code,stage,journalHint])
      assert.doesNotMatch(JSON.stringify(e),/synthetic|desktop|\.html|\.js|示例/)
      return true
    })
  }
  assert.equal(mock.mock.callCount(),scenarios.length)
})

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
