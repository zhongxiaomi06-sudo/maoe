import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile} from 'node:fs/promises'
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

test('engineering keeps a closed CLI failure stage without stderr, prompts or inferred usage',async t=>{
  const dir=await folder(t)
  let current
  const mock=t.mock.method(childProcess,'execFile',(_file,_args,_opts,cb)=>{
    const error=current.error&&Object.assign(Error('PRIVATE_MESSAGE'),current.error)
    queueMicrotask(()=>cb(error,current.stdout??'',current.stderr??'PRIVATE_STDERR'))
    return {stdin:{end(){}}}
  })
  const cases=[
    {stage:'START',error:{code:'ENOENT'}},
    {stage:'EXIT',error:{code:1}},
    {stage:'SIGNAL',error:{signal:'SIGTERM'}},
    {stage:'TIMEOUT',code:'TIMEOUT',error:{signal:'SIGKILL',killed:true}},
    {stage:'CANCELLED',code:'TIMEOUT',error:{name:'AbortError'}},
    {stage:'BUFFER',code:'LIMIT',error:{code:'ERR_CHILD_PROCESS_STDIO_MAXBUFFER'}},
    {stage:'REMOTE',error:{code:1},stderr:'HTTP 503 PRIVATE_RESPONSE'},
    {stage:'STREAM',stdout:'PRIVATE_STDOUT'}
  ]
  for(const [i,item] of cases.entries()){
    current=item
    const node='implement-'+(i+1)
    const args={dir,node,prompt:'PRIVATE_REQUEST',role:'builder'}
    await assert.rejects(delegate(args),{code:item.code??(item.stage==='STREAM'?'PROTOCOL':'UNAVAILABLE')})
    const data=await readFile(join(dir,node+'.failure.json'),'utf8')
    assert.doesNotMatch(data,/PRIVATE|session|path|token|prompt/i)
    const failure=JSON.parse(data)
    assert.equal(failure.stage,item.stage)
    assert.equal(failure.journal,'ABSENT')
    assert.ok(Number.isSafeInteger(failure.elapsedMs)&&failure.elapsedMs>=0)
    assert.equal(failure.input,undefined)
    assert.equal(failure.output,undefined)
    await assert.rejects(delegate(args),{code:'CHECK_USAGE'})
  }
  assert.equal(mock.mock.callCount(),cases.length)
})

test('a failed author with a journal keeps only structural signals and never infers usage or retries',async t=>{
  const dir=await folder(t)
  let rows=[]
  const mock=t.mock.method(childProcess,'execFile',(_file,_args,opts,cb)=>{
    const unit=join(opts.env.KIMI_CODE_HOME,'sessions','one','agents','main')
    mkdir(unit,{recursive:true}).then(()=>writeFile(join(unit,'wire.jsonl'),
      rows.map(r=>JSON.stringify({...r,detail:'PRIVATE_DETAIL'})).join('\n'))).then(()=>
      cb(Object.assign(Error('PRIVATE_ERROR'),{code:1}),'PRIVATE_BODY','PRIVATE_STDERR'))
    return {stdin:{end(){}}}
  })
  const end=rawFinishReason=>({type:'context.append_loop_event',event:{type:'step.end',rawFinishReason}})
  const samples=[
    [[{type:'profile.bind'}],'OPEN'],
    [[{type:'PRIVATE_TYPE',event:{type:'step.end',rawFinishReason:'length'}}],'OPEN'],
    [[{type:'turn.step.retrying'}],'RETRY'],
    [[end('tool_calls')],'TOOL'],
    [[end('length'),{type:'turn.ended',reason:'failed'}],'TRUNCATED'],
    [[end('stop')],'STEP_END'],
    [[{type:'turn.ended',reason:'PRIVATE_REASON'}],'OTHER_END'],
    [[{type:'turn.ended',reason:'failed'}],'FAILED'],
    [[{type:'turn.ended',reason:'completed'}],'COMPLETED'],
    [[{type:'turn.ended',agentId:'PRIVATE_SECONDARY',reason:'completed'}],undefined],
  ]
  for(const [i,[events,hint]] of samples.entries()){
    rows=events
    const node='implement-'+(i+1),args={dir,node,role:'builder',prompt:'PRIVATE_REQUEST'}
    await assert.rejects(delegate(args),{code:'UNAVAILABLE'})
    const data=await readFile(join(dir,node+'.failure.json'),'utf8')
    assert.doesNotMatch(data,/PRIVATE|session|path|token|prompt/i)
    const report=JSON.parse(data)
    assert.equal(report.stage,'EXIT')
    assert.equal(report.journal,'PRESENT')
    assert.equal(report.journalHint,hint)
    assert.equal(report.input,undefined)
    assert.equal(report.output,undefined)
    await assert.rejects(delegate(args),{code:'CHECK_USAGE'})
  }
  assert.equal(mock.mock.callCount(),samples.length)
})

test('024 native failed turns remain failures even with plausible stdout and keep only closed reasons',async t=>{
  const dir=await folder(t)
  const samples=[
    [{code:'provider.connection_error',name:'APITimeoutError'},'UPSTREAM_TIMEOUT'],
    [{code:'provider.connection_error'},'CONNECTION'],
    [{code:'provider.rate_limit'},'RATE_LIMIT'],
    [{code:'provider.api_error',name:'APIProviderQuotaExhaustedError'},'QUOTA'],
    [{code:'provider.api_error',details:{statusCode:503}},'SERVER_ERROR'],
    [{code:'provider.overloaded'},'OVERLOADED'],
    [{code:'provider.filtered'},'FILTERED'],
    [{code:'provider.auth_error'},'AUTH'],
    [{code:'context.overflow'},'CONTEXT'],
    [{code:'loop.max_steps_exceeded'},'STEPS'],
    [{code:'provider.api_error',message:'The API stream ended without a finish event. PRIVATE'},'INCOMPLETE_STREAM'],
    [{code:'provider.api_error',message:'The API returned a response containing only thinking content without any text or tool calls. PRIVATE'},'NO_VISIBLE_OUTPUT'],
    [{code:'provider.api_error',name:'APIEmptyResponseError',details:{rawFinishReason:'length'}},'OUTPUT_LIMIT'],
    [{code:'provider.api_error',name:'APIEmptyResponseError'},'EMPTY_RESPONSE'],
    [{code:'provider.api_error',details:{statusCode:429}},'API_ERROR'],
    [{code:'PRIVATE',message:'provider.rate_limit: PRIVATE'},undefined],
    [{code:'toString'},undefined],
  ]
  let current
  const mock=t.mock.method(childProcess,'execFile',(_file,_args,opts,cb)=>{
    const unit=join(opts.env.KIMI_CODE_HOME,'sessions','one','agents','main')
    const row={type:'turn.ended',agentId:'main',reason:'failed',error:{message:'PRIVATE',...current}}
    mkdir(unit,{recursive:true}).then(()=>writeFile(join(unit,'wire.jsonl'),JSON.stringify(row))).then(()=>
      cb(Object.assign(Error('PRIVATE'),{code:1}),JSON.stringify({role:'assistant',content:'PRIVATE'}),'PRIVATE'))
    return {stdin:{end(){}}}
  })
  for(const [i,[error,expected]] of samples.entries()){
    current=error
    const node='implement-'+(i+1),args={dir,node,role:'builder',prompt:'PRIVATE'}
    await assert.rejects(delegate(args),{code:'UNAVAILABLE'})
    const raw=await readFile(join(dir,node+'.failure.json'),'utf8')
    const failure=JSON.parse(raw)
    assert.equal(failure.stage,'EXIT')
    assert.equal(failure.journalHint,'FAILED')
    assert.equal(failure.turnFailure,expected)
    assert.doesNotMatch(raw,/PRIVATE|provider\.|message|details|session/)
    // A timestamp can legitimately contain .503 or .429. Check fields, not digits.
    assert.deepEqual(Object.keys(failure).sort(),['at','code','elapsedMs','journal','journalHint','stage',
      ...(expected?['turnFailure']:[])])
    assert.ok(!(await readdir(dir)).some(p=>[node+'.txt',node+'.receipt.json'].includes(p)))
    await assert.rejects(delegate(args),{code:'CHECK_USAGE'})
  }
  assert.equal(mock.mock.callCount(),samples.length)
})

test('024 author rejects truncated, incomplete and duplicate terminal receipts before saving a deliverable',async t=>{
  const dir=await folder(t)
  let rows,output
  const end={type:'turn.ended',agentId:'main',reason:'completed',turnId:1,replyModel:{model:'k3.1-pro'}}
  const usage={type:'usage.record',agentId:'main',usageScope:'turn',model,turnId:1,usage:{inputOther:10,output:4}}
  const event=details=>({type:'context.append_loop_event',event:{type:'step.end',...details}})
  const mock=t.mock.method(childProcess,'execFile',(_file,_args,opts,cb)=>{
    const unit=join(opts.env.KIMI_CODE_HOME,'sessions','one','agents','main')
    mkdir(unit,{recursive:true}).then(()=>writeFile(join(unit,'wire.jsonl'),rows.map(v=>JSON.stringify(v)).join('\n'))).then(()=>
      cb(null,JSON.stringify({role:'assistant',content:'PRIVATE',...output}),''))
    return {stdin:{end(){}}}
  })
  const cases=[
    [[usage,end],{finish_reason:'length'},'STREAM','LIMIT'],
    [[usage,end,event({finishReason:'max_tokens'})],{},'RECEIPT','LIMIT'],
    [[usage,end,event({providerFinishReason:'truncated'})],{},'RECEIPT','LIMIT'],
    [[usage,end,end],{},'RECEIPT','PROTOCOL'],
    [[usage,{...end,turnId:2}],{},'RECEIPT','PROTOCOL'],
    [[usage],{},'RECEIPT','NO_RECEIPT'],
    [[end],{},'RECEIPT','NO_RECEIPT'],
    [[usage,{...end,reason:'failed'}],{},'RECEIPT','PROTOCOL'],
  ]
  for(const [i,[wire,meta,stage,code]] of cases.entries()){
    rows=wire;output=meta
    const node='implement-'+(i+1)
    await assert.rejects(delegate({dir,node,role:'builder',prompt}),{code})
    const failure=JSON.parse(await readFile(join(dir,node+'.failure.json'),'utf8'))
    assert.equal(failure.stage,stage)
    assert.ok(!(await readdir(dir)).some(p=>[node+'.txt',node+'.receipt.json'].includes(p)))
  }
  rows=[usage,end];output={}
  assert.equal(await delegate({dir,node:'implement-20',role:'builder',prompt}),'PRIVATE')
  assert.equal(mock.mock.callCount(),cases.length+1)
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
