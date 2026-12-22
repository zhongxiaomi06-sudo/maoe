// Entirely synthetic. No listener, account, local preferences or provider needed.
import assert from 'node:assert/strict'
import {mkdtemp, readFile, readdir, rm, writeFile} from 'node:fs/promises'
import {registerHooks} from 'node:module'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {Readable} from 'node:stream'
import test from 'node:test'

const privateNames = new URL('./private-names.mjs', import.meta.url).href
const hook = registerHooks({load(url, context, next) {
  if (url === privateNames) return {format: 'module', shortCircuit: true,
    source: 'export const redactNames = text => text.replaceAll("测试私名", "〔称呼已隐去〕")'}
  return next(url, context)
}})
const {createSpeech} = await import('./speech.mjs')
const {createHandler} = await import('./http.mjs')
hook.deregister()

const line = {audioId: 'voice-01', content: '测试🌊。', style: 'auto'}
const wav = Buffer.from('524946462600000057415645666d74201000000001000100401f0000803e00000200100064617461020000000000', 'hex')
const oneTime = 'only-this-request'
const credential = 'fixture-host-only'
const mediaUrl = 'https://file.lipvoice.cn/fixture.wav?temporary=opaque'
const json = data => () => Response.json({code: 0, data})
const accepted = json({taskId: 'fixture-task'})
const ready = json({status: 2, voiceUrl: mediaUrl})
const audio = () => new Response(wav, {headers: {'content-type': 'audio/wav'}})
const lost = () => { throw new Error('private provider failure') }

async function fixture(t, configured = true) {
  const dir = await mkdtemp(join(tmpdir(), 'maoe-speech-'))
  const f = {dir, calls: [], queue: [], reads: 0, statusChecks: 0}
  f.restart = () => {
    f.speech?.close()
    f.speech = createSpeech({
      dir,
      async isConfigured() { f.statusChecks++; return configured },
      async saveSecret(value) { assert.equal(value,oneTime);configured=true;f.saved=true },
      async resolveSecret() { f.reads++; return configured ? credential : undefined },
      async fetchImpl(url, options) {
        f.calls.push({url, method: options.method, sign: new Headers(options.headers).get('sign'), body: options.body})
        return f.queue.shift()()
      },
      async delay() {},
    })
  }
  f.restart()
  t.after(async () => { f.speech.close(); await rm(dir, {recursive: true, force: true}) })
  f.request = data => f.speech.request(data)
  f.quote = (values = {}) => f.request({action: 'quote', ...line, ...values})
  f.take = (q, values = {}) => f.request({action: 'render', ...line, id: q.id, approvedCharacters: q.reserve, ...values})
  return f
}

// Exercise the real request parser, prefix, host/origin checks and JSON response.
function endpoint(f) {
  const origin = new URL('http://127.0.0.1:18080')
  const handler = createHandler({}, origin, null, null, null, {speech: f.speech}, '/maoe')
  return async (body, headers = {}, method = 'POST') => {
    const req = Object.assign(Readable.from([Buffer.from(JSON.stringify(body))]), {
      url: '/maoe/api/speech', method, setTimeout() {},
      headers: {host: origin.host, origin: origin.origin, 'content-type': 'application/json',
        'x-maoe-request': 'speech', ...headers},
    })
    const out = {}
    await handler(req, {
      writeHead(status, h) { out.status = status; out.headers = h },
      end(text) { out.body = JSON.parse(text) },
    })
    for (const secret of [credential, oneTime, mediaUrl, 'fixture-task', f.dir]) {
      assert.ok(!JSON.stringify(out).includes(secret))
    }
    return out
  }
}

test('preview needs no key, counts Unicode characters and binds approval to the exact take', async t => {
  const f = await fixture(t, false)
  const status = await f.request({action: 'status'})
  assert.equal(status.configured, false)
  assert.equal(status.models.length, 8)
  assert.equal(f.statusChecks, 1)
  const q = await f.quote()
  assert.equal(q.characters, 4)
  assert.equal(q.reserve, 13)
  assert.equal(q.style, '2')
  assert.equal(q.cached || q.pending || q.uncertain, false)
  for (const approvedCharacters of [undefined, 0, 3, 4, 12, '4', 4.5]) {
    await assert.rejects(f.take(q, {approvedCharacters}), {code: 'QUOTA'})
  }
  for (const changes of [{content: '替换'}, {audioId: 'voice-02'}, {style: '1'}, {speed: 1.1}]) {
    await assert.rejects(f.take(q, changes), {code: 'STALE'})
  }
  assert.equal(f.reads, 0)
  await assert.rejects(f.take(q), {code: 'MISSING_KEY'})
  assert.equal(f.reads, 1)
  assert.deepEqual(await readdir(f.dir), [])
  assert.equal(f.calls.length, 0)
})

test('automatic routing and manual equivalents share a quote, unsafe text is rejected locally', async t => {
  const f = await fixture(t)
  for (const [style, modelParams] of [
    ['2', {}], ['4', {instruct: '四川话'}], ['5', {instruction: '平和'}],
    ['7', {lang: 'ZH'}], ['8', {cfg_value: 1.7}], ['8', {prompt_text: '原音'}],
  ]) {
    const q = await f.quote({modelParams})
    assert.equal(q.style, style)
    assert.equal(q.id, (await f.quote({style, modelParams})).id)
  }
  for (const bad of [{style: '4'}, {style: '7'}, {content: '测试私名'}, {sign: oneTime},
    {modelParams: {instruction: '测试私名'}}, {modelParams: {prompt_text: '测试私名'}},
    {modelParams: {instruct: '四川话', lang: 'ZH'}}]) {
    await assert.rejects(f.quote(bad), {code: 'INPUT'})
  }
  assert.equal(f.reads + f.calls.length, 0)
})

test('owner endpoint rejects cross-origin traffic, incorrect headers and sign in JSON before dispatch', async t => {
  const f = await fixture(t)
  const post = endpoint(f)
  const status = {action: 'status'}
  for (const headers of [{host: 'example.invalid'}, {origin: undefined}, {origin: 'https://example.invalid'},
    {'sec-fetch-site': 'same-site'}, {'sec-fetch-site': 'cross-site'}, {'x-maoe-request': 'voice'}]) {
    assert.equal((await post(status, headers)).status, 403)
  }
  assert.equal((await post(status, {}, 'GET')).status, 403)
  assert.equal((await post(status, {'content-type': 'text/plain'})).status, 415)
  assert.equal((await post({...status, sign: oneTime})).status, 400)
  assert.equal((await post(status, {'x-maoe-voice-sign': oneTime})).status, 400)
  assert.equal((await post({action: 'quote', ...line, content: 'x'.repeat(32100)})).status, 413)
  assert.equal(f.reads + f.statusChecks + f.calls.length, 0)
})

test('one-off signature works for speaker selection and synthesis but is not reused or persisted', async t => {
  const f = await fixture(t, false)
  const post = endpoint(f)
  const header = {'x-maoe-voice-sign': oneTime}
  const speaker = {audioId: line.audioId, name: '测试音色', auditStatus: 0}
  f.queue.push(json({list: [{...speaker, audioPath: 'hidden', describe: 'hidden'}], total: 1}), accepted, ready, audio)
  const status = await post({action: 'status'})
  assert.equal(status.status, 200)
  assert.equal(status.body.configured, false)
  assert.equal(status.headers['Cache-Control'], 'no-store')
  assert.deepEqual((await post({action: 'speakers'}, header)).body, {list: [speaker], total: 1})
  const q = (await post({action: 'quote', ...line})).body
  const input = {action: 'render', ...line, id: q.id}
  assert.deepEqual((await post(input, header)).body, {error: 'QUOTA'})
  const result = await post({...input, approvedCharacters: q.reserve}, header)
  assert.equal(result.status, 200)
  assert.deepEqual(result.body, {format: 'wav', source: 'new', characters: 4, audio: wav.toString('base64')})
  assert.deepEqual(f.calls.map(c => [c.method, c.sign]), [['GET', oneTime], ['POST', oneTime], ['GET', oneTime], ['GET', null]])
  assert.equal(f.reads, 0)
  assert.deepEqual((await post({action: 'speakers'})).body, {error: 'MISSING_KEY'})
  assert.equal((await post(input)).body.source, 'cache')
  assert.equal(f.reads, 1)
  assert.equal(f.calls.length, 4)
  for (const file of await readdir(f.dir)) {
    const data = await readFile(join(f.dir, file))
    for (const value of [oneTime, line.content, mediaUrl, 'fixture-task']) assert.ok(!data.includes(value))
  }
})

test('cache is shared with Studio, survives restart and isolates models, direction and speed', async t => {
  const f = await fixture(t)
  const params = {modelParams: {instruction: '自然', volume: 60}}
  const q = await f.quote(params)
  f.queue.push(accepted, ready, audio, accepted, ready, audio)
  assert.equal((await f.take(q, params)).source, 'new')
  f.restart()
  const explicit = {style: '5', modelParams: {volume: 60, instruction: '自然'}}
  assert.equal((await f.quote(explicit)).cached, true)
  assert.equal((await f.take(q, {...explicit, approvedCharacters: undefined})).source, 'cache')
  assert.equal((await f.speech.studioTake({...line, ...explicit})).cached, true)
  for (const variant of [{...explicit, speed: 1.1}, {modelParams: {instruction: '庄重', volume: 60}}, {...explicit, style: '6'}]) {
    const other = await f.quote(variant)
    assert.notEqual(other.id, q.id)
    assert.equal(other.cached, false)
  }
  const second = {...explicit, style: '6'}
  assert.equal((await f.take(await f.quote(second), second)).source, 'new')
  assert.deepEqual(f.calls.filter(c => c.method === 'POST').map(c => JSON.parse(c.body).style), ['5', '6'])
  assert.equal(f.reads, 2)
  await writeFile(join(f.dir, q.id + '.wav'), 'altered')
  await assert.rejects(f.quote(params), {code: 'CHANGED'})
  await assert.rejects(f.take(q, params), {code: 'CHANGED'})
  assert.equal(f.calls.length, 6)
})

test('accepted jobs resume using GET only, unacknowledged jobs never silently resubmit', async t => {
  const f = await fixture(t)
  const q = await f.quote()
  f.queue.push(accepted, lost, ready, audio, lost)
  await assert.rejects(f.take(q), {code: 'NETWORK'})
  f.restart()
  assert.equal((await f.quote()).pending, true)
  assert.equal((await f.quote({style: '1'})).pending, false)
  assert.equal((await f.take(q, {approvedCharacters: undefined})).source, 'resume')
  assert.equal((await f.quote()).cached, true)
  assert.deepEqual(f.calls.map(c => c.method), ['POST', 'GET', 'GET', 'GET'])
  assert.equal(f.calls[1].url, f.calls[2].url)
  const other = await f.quote({style: '1'})
  await assert.rejects(f.take(other, {style: '1'}), {code: 'NETWORK'})
  f.restart()
  assert.equal((await f.quote({style: '1'})).uncertain, true)
  await assert.rejects(f.take(other, {style: '1'}), {code: 'UNCERTAIN'})
  assert.equal(f.calls.length, 5)
})

const dashURL = 'https://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/output/test.wav?temporary=fixture'
const dashReady = json({status:2,voiceUrl:dashURL})
function streamAudio(rate,corrupt=false) {
  const data = Buffer.from(wav)
  data.writeUInt32LE(0x7fffffbf,4)
  data.writeUInt32LE(rate,24)
  data.writeUInt32LE(rate*2+(corrupt ? 1 : 0),28)
  data.writeUInt32LE(0x7fffff9b,40)
  data.writeInt16LE(-1234,44)
  return () => new Response(data,{headers:{'content-type':'audio/x-wav'}})
}

test('24/48 kHz completed takes recover via the same task after restart and malformed media without rebilling',async t => {
  for (const [style,rate] of [['5',24000],['6',48000]]) {
    const f = await fixture(t)
    const input = {style,modelParams:{format:'wav'}}
    const q = await f.quote(input)
    f.queue.push(accepted,lost,dashReady,streamAudio(rate,true),dashReady,streamAudio(rate))
    await assert.rejects(f.take(q,input),{code:'NETWORK'})
    f.restart()
    assert.equal((await f.quote(input)).pending,true)
    await assert.rejects(f.take(q,{...input,approvedCharacters:0}),{code:'PROTOCOL'})
    assert.deepEqual(await readdir(f.dir),[q.id+'.json'])
    f.restart()
    assert.equal((await f.quote(input)).pending,true)
    const body = {action:'render',...line,...input,id:q.id,approvedCharacters:0}
    const resumed = await endpoint(f)(body)
    assert.equal(resumed.body.source,'resume')
    assert.equal(resumed.body.format,'wav')
    const buffer = Buffer.from(resumed.body.audio,'base64')
    assert.equal(buffer.readUInt32LE(4),buffer.length-8)
    assert.equal(buffer.readUInt32LE(24),rate)
    assert.equal(buffer.readUInt32LE(28),rate*2)
    assert.equal(buffer.readUInt32LE(40),buffer.length-44)
    assert.equal(buffer.readInt16LE(44),-1234)
    f.restart()
    assert.equal((await f.quote(input)).cached,true)
    const cached = await endpoint(f)(body)
    assert.equal(cached.body.source,'cache')
    assert.equal(cached.body.audio,resumed.body.audio)
    assert.equal((await f.speech.studioTake({...line,...input})).cached,true)
    assert.deepEqual(f.calls.map(c => c.method),['POST','GET','GET','GET','GET','GET'])
    assert.deepEqual(JSON.parse(f.calls[0].body).modelParams,input.modelParams)
    for (const index of [1,2,4]) assert.equal(f.calls[index].url,f.calls[1].url)
    for (const index of [3,5]) assert.equal(f.calls[index].sign,null)
  }
})

test('a persisted task cannot bypass the model restriction on a DashScope download',async t => {
  const f = await fixture(t)
  const q = await f.quote()
  f.queue.push(accepted,dashReady,dashReady,streamAudio(48000))
  await assert.rejects(f.take(q),{code:'PROTOCOL'})
  f.restart()
  await assert.rejects(f.take(q,{approvedCharacters:0}),{code:'PROTOCOL'})
  assert.deepEqual(f.calls.map(c => c.method),['POST','GET','GET'])
  assert.equal((await f.quote()).pending,true)
})

test('an interrupted download with whole PCM samples is not cached and can be retried without another POST',async t => {
  const f = await fixture(t)
  const input = {style:'5'}
  const q = await f.quote(input)
  const first = new Uint8Array(await streamAudio(24000)().arrayBuffer())
  let sent = false
  const interrupted = () => new Response(new ReadableStream({pull(controller) {
    if (sent) controller.error(Error('synthetic transport failure'))
    else { sent = true; controller.enqueue(first) }
  }}),{headers:{'content-type':'audio/x-wav'}})
  f.queue.push(accepted,dashReady,interrupted,dashReady,streamAudio(24000))
  await assert.rejects(f.take(q,input),{code:'NETWORK',message:'NETWORK'})
  assert.deepEqual(await readdir(f.dir),[q.id+'.json'])
  f.restart()
  assert.equal((await f.take(q,{...input,approvedCharacters:0})).source,'resume')
  assert.deepEqual(f.calls.map(c => c.method),['POST','GET','GET','GET','GET'])
  assert.equal(f.calls[1].url,f.calls[3].url)
})

test('local enrollment requires consent and valid library access, never overwrites credentials',async t=>{
  const f=await fixture(t,false)
  const connect={action:'connect',saveLocally:true,sign:oneTime}
  await assert.rejects(f.request({...connect,saveLocally:false}),{code:'INPUT'})
  await assert.rejects(f.request({action:'speakers',pageSize:99}),{code:'INPUT'})
  assert.equal(f.reads,0)
  assert.equal(f.calls.length,0)
  f.queue.push(()=>new Response('',{status:403}),json({list:[],total:0}))
  await assert.rejects(f.request(connect),{code:'AUTH'})
  assert.equal(f.saved,undefined)
  assert.deepEqual(await f.request(connect),{configured:true})
  await assert.rejects(f.request(connect),{code:'STALE'})
  assert.equal(f.saved,true)
  assert.deepEqual(f.calls.map(x=>x.method),['GET','GET'])
  assert.deepEqual(await readdir(f.dir),[])
  assert.equal((await f.quote({modelParams:{pitch:0.9}})).style,'5')
})

test('two simultaneous renders cannot both submit', async t => {
  const f = await fixture(t)
  const q = await f.quote()
  f.queue.push(accepted, ready, audio)
  const results = await Promise.allSettled([f.take(q), f.take(q)])
  assert.deepEqual(results.map(r => r.value?.source ?? r.reason.code).sort(), ['BUSY', 'new'])
  assert.equal(f.calls.filter(c => c.method === 'POST').length, 1)
})
