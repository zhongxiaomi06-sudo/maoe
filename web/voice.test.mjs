import assert from 'node:assert/strict'
import test from 'node:test'
import {voiceModels, voicePayload, voiceService} from './voice.mjs'

// Pure transport doubles. No environment lookup, DNS, file download or provider calls.
const origin = 'https://openapi.lipvoice.cn'
const base = origin + '/api/third/tts/'
const asset = origin + '/voices/output.wav'
const bucket = 'dashscope-result-bj.oss-cn-beijing.aliyuncs.com'
const object = '/output/take-01.wav?Expires=9999&OSSAccessKeyId=fixture&Signature=ab%2Bcd%2Fef%3D'
const streaming = Buffer.from('52494646bfffff7f57415645666d7420100000000100010080bb00000077010002001000646174619bffff7f0000ff7f0080', 'hex')
const line = {content: '这是一句测试。', audioId: 'voice-a'}
const noop = () => {}
const encoded = data => Response.json({code: 0, data})
const ready = (voiceUrl = asset) => encoded({status: 2, voiceUrl})
const sound = (data, type = 'audio/wav') => new Response(data, {headers: {'Content-Type': type}})
const wav = Buffer.from('524946462600000057415645666d74201000000001000100401f0000803e00000200100064617461020000000000', 'hex')
const mp3 = Buffer.alloc(417)
mp3.set([0xff, 0xfb, 0x90, 0x00])

function harness(replies, extra = {}) {
  const calls = [], waits = []
  const service = voiceService({
    resolveSecret: async () => 'dummy-sign',
    async fetchImpl(url, options) {
      calls.push({url, ...options})
      const reply = replies.shift()
      return typeof reply === 'function' ? reply(options) : reply
    },
    async delay(ms, signal) { signal.throwIfAborted(); waits.push(ms) },
    ...extra,
  })
  return {calls, waits, ...service}
}

test('all eight styles use a canonical, provider-only create payload and one submission', async () => {
  const samples = [
    {style: '1', srt: 1},
    {style: '2', genre: 1, ext: {surprised: 0.2, happy: 0.8}},
    {style: '3', speed: 0.5},
    {style: '4', modelParams: {instruct: '四川话'}},
    {style: '5', modelParams: {format: 'mp3', sample_rate: 22050, pitch: 1, volume: 50, language_hints: ['zh'], instruction: '平静'}},
    {style: '6', modelParams: {format: 'wav', sample_rate: 24000, pitch: 0.5, volume: 0, language_hints: ['fil']}},
    {style: '7', genre: 3, modelParams: {lang: 'ZH', emo_alpha: 0.29, emo_text: '平静'}},
    {style: '8', speed: 1.5, modelParams: {cfg_value: 2.2, prompt_text: '合成测试'}},
  ]
  assert.deepEqual(voiceModels.map(m => m.style), samples.map(s => s.style))
  assert.equal(new Set(voiceModels.map(m => m.name)).size, 8)
  for (const sample of samples) {
    const input = {...line, ...sample, sign: 'do-not-forward', owner: 'private metadata'}
    const body = voicePayload(input)
    assert.deepEqual(body, {...line, speed: 1, genre: 0, ext: {}, ...sample})
    assert.equal(JSON.stringify(voicePayload(body)), JSON.stringify(body))
    const h = harness([encoded({taskId: 'job'}), ready(), sample.style === '5' ? sound(mp3, 'audio/mpeg') : sound(wav)])
    await h.render(input, undefined, noop)
    assert.equal(h.calls[0].body, JSON.stringify(body))
    assert.equal(h.calls.filter(c => c.method === 'POST').length, 1)
  }
})

test('IndexTTS controls and non-Index models respect exact limits and stable ordering', () => {
  const data = changes => voicePayload({...line, ...changes})
  const {accents} = voiceModels.find(m => m.style === '4')
  assert.equal(new Set(accents).size, 22)
  for (const instruct of accents) assert.equal(data({style: '4', modelParams: {instruct}}).modelParams.instruct, instruct)
  const a = data({genre: 1, ext: {sad: 0.3, angry: 0.1}})
  const b = data({genre: 1, ext: {angry: 0.1, sad: 0.3}})
  assert.equal(JSON.stringify(a), JSON.stringify(b))
  const path = 'voices/take-01.wav?type=reference'
  assert.equal(data({genre: 2, emotionPath: path}).emotionPath, path)
  assert.equal(data({style: '7', genre: 2, emotionPath: path, modelParams: {lang: 'AR', emo_alpha: 0}}).genre, 2)
  assert.equal(data({style: '7', genre: 1, ext: {calm: 1}, modelParams: {lang: 'JA', emo_alpha: 1}}).modelParams.lang, 'JA')
  assert.equal(data({style: '8', content: '字'.repeat(5000)}).content.length, 5000)
  assert.equal(data({style: '5', modelParams: {instruction: '静'.repeat(49) + 'ab'}}).modelParams.instruction.length, 51)
  const hints = ['en']
  const frozen = data({style: '6', modelParams: {language_hints: hints}})
  hints[0] = 'changed'
  assert.deepEqual(frozen.modelParams.language_hints, ['en'])
})

test('malformed or cross-model parameters are rejected before credential resolution or billing', async () => {
  let reads = 0
  const h = harness([], {resolveSecret: () => { reads++; return 'dummy-sign' }})
  const invalid = [
    {style: 1}, {style: '9'}, {content: '字'.repeat(5001)}, {audioId: '../x'},
    {speed: 1.51}, {speed: 0.49}, {srt: true}, {style: '3', srt: 1},
    {genre: 1}, {genre: 1, ext: {happy: -1}}, {genre: 1, ext: {neutral: 1}},
    {genre: 2}, {genre: 2, emotionPath: 'https://example.invalid/voice'},
    {genre: 2, emotionPath: '../../secret'}, {emotionPath: 'a.wav'}, {genre: 3},
    {style: '1', genre: 1, ext: {sad: 1}}, {style: '3', modelParams: {instruct: '四川话'}},
    {style: '4', modelParams: {instruct: '不支持的方言'}}, {style: '5', modelParams: null},
    ...[{volume: 50.5}, {volume: 101}, {pitch: 2.01}, {language_hints: ['zh', 'en']},
      {language_hints: ['xx']}, {format: 'pcm'}, {format: 'opus'}, {sample_rate: 12000},
      {instruction: '汉'.repeat(50) + '!'}, {instruction: 'api_key: private'}, {sign: 'sensitive'},
      JSON.parse('{"__proto__":{}}')].map(modelParams => ({style: '6', modelParams})),
    {style: '7'}, {style: '7', modelParams: {lang: 'zh'}}, {style: '7', modelParams: {lang: 'ZH', emo_alpha: 0.6}},
    {style: '7', genre: 3, modelParams: {lang: 'EN', emo_alpha: 0.256}},
    {style: '7', genre: 1, ext: {afraid: 0.2}, modelParams: {lang: 'EN', emo_text: '轻'}},
    {style: '8', modelParams: {cfg_value: 3.1}}, {style: '8', modelParams: {prompt_text: 'https://example.invalid/'}},
  ]
  for (const fields of invalid) {
    assert.throws(() => voicePayload({...line, ...fields}), {code: 'INPUT'})
    await assert.rejects(h.render({...line, ...fields}, undefined, noop), {code: 'INPUT'})
  }
  assert.equal(reads, 0)
  assert.equal(h.calls.length, 0)
})

test('voice library uses one signed GET and returns only IDs, labels, review status and total', async () => {
  const list = [0, 1, 2].map(auditStatus => ({audioId: 'v-' + auditStatus, name: '角色' + auditStatus, auditStatus}))
  const rows = list.map(item => ({...item, describe: 'do not return', audioPath: 'private?sign=redacted'}))
  const h = harness([encoded({list: rows, total: 23, owner: 'private'}), encoded({list: [], total: 23}), encoded({list: [], total: 0})])
  assert.deepEqual(await h.speakers(), {list, total: 23})
  assert.deepEqual(await h.speakers({page: 3, pageSize: 20}), {list: [], total: 23})
  assert.deepEqual(await h.speakers({page: undefined, pageSize: undefined}), {list: [], total: 0})
  assert.deepEqual(h.calls.map(c => c.url), ['1&pageSize=10', '3&pageSize=20', '1&pageSize=10'].map(
    q => origin + '/api/third/reference/list?page=' + q))
  for (const c of h.calls) {
    assert.equal(c.method, 'GET')
    assert.deepEqual(c.headers, {sign: 'dummy-sign'})
    assert.equal(c.redirect, 'error')
    assert.equal(c.body, undefined)
  }
})

test('speaker pagination, cancellation and malformed or sensitive replies fail without retries', async () => {
  let reads = 0
  const h = harness([], {resolveSecret: () => { reads++; return 'dummy-sign' }})
  for (const input of [null, [], {page: 0}, {page: 1.5}, {page: '2'}, {pageSize: 21}, {pageSize: 0}, {sign: 'ignore'}]) {
    await assert.rejects(h.speakers(input), {code: 'INPUT'})
  }
  await assert.rejects(h.speakers({}, AbortSignal.abort('private')), {code: 'CANCELLED'})
  assert.equal(reads, 0)
  const row = {audioId: 'v-0', name: '角色', auditStatus: 0}
  for (const response of [
    encoded({list: [row], total: 0}), encoded({list: null, total: 0}),
    ...[{auditStatus: 3}, {name: '<b>html</b>'}, {audioId: 'dummy-sign'}, {name: 'x dummy-sign'}]
      .map(fields => encoded({list: [{...row, ...fields}], total: 1})),
    Response.redirect('https://example.invalid/'),
  ]) {
    const svc = harness([response])
    await assert.rejects(svc.speakers(), {code: 'PROTOCOL', message: 'PROTOCOL'})
    assert.equal(svc.calls.length, 1)
  }
  const denied = harness([Response.json({code: 7, msg: 'sign无效或用户未开通API'})])
  await assert.rejects(denied.speakers(), {code: 'AUTH', message: 'AUTH'})
})

test('the signing secret cannot appear in model text, task IDs or persisted provider receipts', async () => {
  const h = harness([encoded({taskId: 'dummy-sign'})])
  await assert.rejects(h.render({...line, style: '8', modelParams: {prompt_text: 'dummy-sign'}}, undefined, noop), {code: 'INPUT'})
  await assert.rejects(h.collect('dummy-sign'), {code: 'INPUT'})
  assert.equal(h.calls.length, 0)
  let saved = false
  await assert.rejects(h.render(line, undefined, () => { saved = true }), {code: 'PROTOCOL'})
  assert.equal(saved, false)
  assert.equal(h.calls.length, 1)
})

test('single signed submission, durable acceptance, bounded polling and unsigned download', async () => {
  let saved = false
  const h = harness([encoded({taskId: 91}), () => {
    assert.equal(saved, true)
    return encoded({status: 1})
  }, ready(), sound(wav)])
  const result = await h.render(line, undefined, async id => {
    assert.equal(id, '91')
    await Promise.resolve()
    saved = true
  })
  assert.deepEqual(result, {bytes: wav, format: 'wav'})
  assert.deepEqual(h.waits, [2500])
  const poll = base + 'result?taskId=91'
  assert.deepEqual(h.calls.map(c => [c.url, c.method]), [
    [base + 'create', 'POST'], [poll, 'GET'], [poll, 'GET'], [asset, 'GET'],
  ])
  for (const c of h.calls) {
    assert.equal(c.redirect, 'error')
    assert.equal(c.credentials, 'omit')
    assert.equal(c.referrerPolicy, 'no-referrer')
    assert.ok(c.signal instanceof AbortSignal)
    assert.equal(new Headers(c.headers).get('sign'), c.url === asset ? null : 'dummy-sign')
  }
  assert.deepEqual(JSON.parse(h.calls[0].body), {...line, speed: 1, style: '2', genre: 0, ext: {}})
  assert.equal(h.calls.at(-1).body, undefined)
})

test('binary media requires a verified format and the specific media host',async()=>{
  const url='https://file.lipvoice.cn/test'
  for(const bytes of [wav,mp3]){
    const h=harness([ready(url),sound(bytes,'application/octet-stream')])
    assert.equal((await h.collect('job')).format,bytes===wav?'wav':'mp3')
  }
  const h=harness([ready(url),sound('not audio','application/octet-stream')])
  await assert.rejects(h.collect('job'),{code:'PROTOCOL'})
})


test('known media host is not an API credential destination',async()=>{
  const h=harness([ready('https://file.lipvoice.cn/fixture.wav'),sound(wav)])
  assert.equal((await h.collect('job')).format,'wav')
  assert.equal(new Headers(h.calls[1].headers).has('sign'),false)
  assert.equal(h.calls[1].redirect,'error')
  for(const url of ['https://file.lipvoice.cn.example.org/a','https://file.lipvoice.cn/a?echo=dummy-sign']){
    const denied=harness([ready(url)])
    await assert.rejects(denied.collect('job'),{code:'PROTOCOL'})
    assert.equal(denied.calls.length,1)
  }
})


test('resuming a known task encodes its id, never submits, and can return MP3', async () => {
  const h = harness([ready(), sound(mp3, 'audio/mpeg')])
  assert.deepEqual(await h.collect('part/a&b'), {format: 'mp3', bytes: mp3})
  assert.equal(h.calls[0].url, base + 'result?taskId=part%2Fa%26b')
  assert.ok(h.calls.every(c => c.method === 'GET'))
})

test('Qwen and CosyVoice upgrade only the result object, preserving its query and exact PCM samples', async () => {
  const fixed = Buffer.from(streaming)
  fixed.writeUInt32LE(fixed.length - 8, 4)
  fixed.writeUInt32LE(fixed.length - 44, 40)
  for (const style of ['5', '6']) {
    const h = harness([encoded({taskId: 'job'}), ready('http://' + bucket + object), sound(streaming, 'audio/x-wav')])
    assert.deepEqual(await h.render({...line, style}, undefined, noop), {format: 'wav', bytes: fixed})
    assert.equal(h.calls.length, 3)
    const download = h.calls.at(-1)
    assert.equal(download.url, 'https://' + bucket + object)
    assert.equal(download.method, 'GET')
    assert.equal(download.headers, undefined)
    assert.equal(download.body, undefined)
    assert.equal(download.redirect, 'error')
    assert.equal(download.credentials, 'omit')
    assert.equal(download.referrerPolicy, 'no-referrer')
  }
  for (const bytes of [fixed, streaming]) {
    const h = harness([ready('https://' + bucket + object), sound(bytes, 'audio/x-wav')])
    assert.deepEqual(await h.collect('job'), {format: 'wav', bytes: fixed})
    assert.deepEqual(h.calls.map(c => c.method), ['GET', 'GET'])
    assert.equal(h.calls[1].headers, undefined)
  }
})

function dashPcm(rate, length = streaming.length, fixed = false) {
  const bytes = Buffer.from(streaming.subarray(0,length))
  bytes.writeUInt32LE(rate,24)
  bytes.writeUInt32LE(rate*2,28)
  if (fixed) {
    bytes.writeUInt32LE(bytes.length-8,4)
    bytes.writeUInt32LE(bytes.length-44,40)
  }
  return bytes
}

test('DashScope 24/48 kHz mono PCM16 keeps original samples, including a single sample and split chunks',async () => {
  for (const rate of [24000,48000]) for (const length of [46,streaming.length]) {
    const expected = dashPcm(rate,length,true)
    for (const fixed of [false,true]) {
      const bytes = dashPcm(rate,length,fixed)
      const stream = new ReadableStream({start(controller) {
        for (const part of [bytes.subarray(0,25),bytes.subarray(25,45),bytes.subarray(45)]) controller.enqueue(part)
        controller.close()
      }})
      const h = harness([ready('https://'+bucket+object),new Response(stream,{
        headers:{'content-type':'audio/x-wav','content-length':String(length)},
      })])
      assert.deepEqual(await h.collect('job'),{format:'wav',bytes:expected})
      assert.deepEqual(h.calls.map(c => c.method),['GET','GET'])
    }
  }
})

test('new 24 kHz takes keep model defaults, and invalid resume styles never resolve the signing secret',async () => {
  for (const style of ['5','6']) {
    const h = harness([encoded({taskId:'job'}),ready('https://'+bucket+object),sound(dashPcm(24000),'audio/x-wav')])
    const take = await h.render({...line,style},undefined,noop)
    assert.deepEqual(take.bytes,dashPcm(24000,streaming.length,true))
    assert.deepEqual(JSON.parse(h.calls[0].body),voicePayload({...line,style}))
    assert.equal(JSON.parse(h.calls[0].body).modelParams,undefined)
    assert.deepEqual(h.calls.map(c => c.method),['POST','GET','GET'])
  }
  let reads = 0
  const h = harness([],{resolveSecret:() => { reads++ }})
  await assert.rejects(h.collect('job',undefined,'other'),{code:'INPUT'})
  assert.equal(reads+h.calls.length,0)
})

test('DashScope requires a matching PCM byte rate, complete transport and an exact length pair',async () => {
  for (const rate of [24000,48000]) {
    const bytes = dashPcm(rate)
    const invalid = [dashPcm(rate,44),dashPcm(rate,45),dashPcm(rate,49)]
    for (const offset of [0,4,8,12,16,20,22,24,28,32,34,36,40]) {
      const damaged = Buffer.from(bytes)
      damaged[offset] ^= 1
      invalid.push(damaged)
    }
    for (const [offset,value] of [[4,bytes.length-8],[40,bytes.length-44],[4,0xffffffff],[40,0],[28,rate === 24000 ? 96000 : 48000]]) {
      const damaged = Buffer.from(bytes)
      damaged.writeUInt32LE(value,offset)
      invalid.push(damaged)
    }
    const wavReply = (headers,status=200) => new Response(bytes,{status,headers:{'content-type':'audio/x-wav',...headers}})
    for (const reply of [
      ...invalid.map(data => sound(data,'audio/x-wav')),
      ...[8000,22050,32000,44100,96000].map(other => sound(dashPcm(other),'audio/x-wav')),
      wavReply({'content-range':'bytes 0-49/50'}),wavReply({'content-length':'52'}),wavReply({},206),
    ]) {
      const h = harness([ready('https://'+bucket+object),reply])
      await assert.rejects(h.collect('job'),{code:'PROTOCOL',message:'PROTOCOL'})
      assert.deepEqual(h.calls.map(c => c.method),['GET','GET'])
    }
  }
})

test('DashScope rejects lookalikes, credentials, non-WAV objects and other model submissions before downloading', async () => {
  for (const host of [bucket + '.invalid', 'evil.' + bucket, bucket + ':8080', 'user:pass@' + bucket,
    bucket + '@example.invalid', '127.0.0.1', 'file.lipvoice.cn', 'dashscope-result.oss-cn-beijing.aliyuncs.com']) {
    const h = harness([ready('http://' + host + object)])
    await assert.rejects(h.collect('job'), {code: 'PROTOCOL'})
    assert.equal(h.calls.length, 1)
  }
  for (const path of ['/x.mp3', '/x?file=a.wav', '/x.wav#test', '/../x.wav', '//other/x.wav',
    '/x.wav?echo=dummy-sign', '/x.wav?echo=dummy%2Dsign']) {
    const h = harness([ready('https://' + bucket + path)])
    await assert.rejects(h.collect('job'), {code: 'PROTOCOL'})
    assert.equal(h.calls.length, 1)
  }
  const h = harness([encoded({taskId: 'job'}), ready('http://' + bucket + object)])
  await assert.rejects(h.render(line, undefined, noop), {code: 'PROTOCOL'})
  assert.equal(h.calls.length, 2)
})

test('DashScope refuses malformed or incomplete PCM, redirects and other formats without broadening WAV repair', async () => {
  const changed = offset => {
    const bytes = Buffer.from(streaming)
    bytes[offset] ^= 1
    return bytes
  }
  for (const reply of [
    Response.redirect('https://example.invalid/'), sound(mp3, 'audio/mpeg'), sound(streaming, 'application/octet-stream'),
    sound(streaming, 'text/html'), sound(wav, 'audio/x-wav'),
    new Response(streaming, {headers: {'content-type': 'audio/x-wav', 'content-length': '1000'}}),
    ...[streaming.subarray(0, 44), streaming.subarray(0, -1), ...[0, 4, 12, 16, 20, 22, 24, 28, 32, 34, 36, 40].map(changed)]
      .map(bytes => sound(bytes, 'audio/x-wav')),
  ]) {
    const h = harness([ready('http://' + bucket + object), reply])
    await assert.rejects(h.collect('job'), {code: 'PROTOCOL', message: 'PROTOCOL'})
    assert.equal(h.calls.length, 2)
  }
  for (const url of [asset, 'https://file.lipvoice.cn/fixture.wav']) {
    const h = harness([ready(url), sound(streaming, 'audio/x-wav')])
    await assert.rejects(h.collect('job'), {code: 'PROTOCOL'})
  }
})

test('reject malformed requests and pre-cancellation before reading the secret', async () => {
  let reads = 0
  const h = harness([], {resolveSecret: () => { reads++ }})
  for (const input of [null, {}, {...line, audioId: ''}, {...line, speed: 0}, {...line, content: '  '},
    {...line, speed: Infinity}, {...line, style: 'other'}]) {
    await assert.rejects(h.render(input, undefined, noop), {code: 'INPUT'})
  }
  await assert.rejects(h.collect(''), {code: 'INPUT'})
  await assert.rejects(h.render(line), {code: 'INPUT'})
  await assert.rejects(h.render(line, AbortSignal.abort('private reason'), noop), {code: 'CANCELLED'})
  assert.equal(reads, 0)
  assert.equal(h.calls.length, 0)
})

test('missing key, API errors and transport exceptions stay opaque and do not retry', async () => {
  const secret = 'private message not for receipts'
  const reject = () => { throw new Error(secret) }
  for (const [response, code, extra] of [
    [null, 'MISSING_KEY', {resolveSecret: reject}],
    [reject, 'NETWORK'],
    [new Response(secret, {status: 401}), 'AUTH'],
    [new Response(secret, {status: 402}), 'QUOTA'],
    [new Response(secret, {status: 429}), 'RATE_LIMIT'],
    [new Response(secret, {status: 503}), 'UNAVAILABLE'],
    [new Response(secret), 'PROTOCOL'],
    [new Response(secret, {headers: {'content-type':'application/json'}}), 'PROTOCOL'],
    [Response.json({code: 4, msg: secret}), 'PROTOCOL'],
    [encoded({}), 'PROTOCOL'],
    [encoded({taskId: 'x'.repeat(65536)}), 'LIMIT'],
  ]) {
    const h = harness([response], extra)
    await assert.rejects(h.render(line, undefined, noop), error =>
      error.code === code && error.message === code && !error.cause && !JSON.stringify(error).includes(secret))
    assert.equal(h.calls.length, extra ? 0 : 1)
  }
})

test('stop after a failed checkpoint or cancellation and never submit twice', async () => {
  const h = harness([encoded({taskId: 'a'})])
  await assert.rejects(h.render(line, undefined, () => {throw Error('hidden')}), {code: 'STORAGE'})
  assert.equal(h.calls.length, 1)
  const abort = new AbortController()
  const h2 = harness([encoded({taskId: 'b'}), encoded({status: 1})], {
    delay: () => abort.abort('private reason'),
  })
  await assert.rejects(h2.render(line, abort.signal, noop), {code: 'CANCELLED'})
  assert.deepEqual(h2.calls.map(c => c.method), ['POST', 'GET'])
})

test('abort while waiting for a non-cancellable host hook never starts a later request', {timeout: 1000}, async () => {
  const abort = new AbortController()
  const pending = Promise.withResolvers()
  const h = harness([], {resolveSecret: () => pending.promise})
  const run = h.render(line, abort.signal, noop)
  await Promise.resolve()
  abort.abort(new Error('private host message'))
  await assert.rejects(run, {code: 'CANCELLED', message: 'CANCELLED'})
  pending.resolve('late')
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(h.calls.length, 0)
})

test('polling stops at terminal, malformed and exhausted states', async () => {
  for (const [data, code] of [[{status:3},'UNAVAILABLE'], [{status:0},'PROTOCOL'], [{status:2},'PROTOCOL']]) {
    const h = harness([encoded(data)])
    await assert.rejects(h.collect('task'), {code})
    assert.equal(h.calls.length, 1)
  }
  const h = harness(Array.from({length: 25}, () => encoded({status: 1})))
  await assert.rejects(h.collect('task'), {code: 'TIMEOUT'})
  assert.equal(h.calls.length, 24)
  assert.equal(h.waits.length, 23)
})

test('audio downloads require exact HTTPS origin without userinfo and no redirects', async () => {
  for (const url of ['http://openapi.lipvoice.cn/a', origin + '.invalid/a', origin + ':8443/a',
    'https://user@openapi.lipvoice.cn/a', 'blob:' + asset, '//other.invalid/a', 'not a URL']) {
    const h = harness([ready(url)])
    await assert.rejects(h.collect('task'), {code: 'PROTOCOL'})
    assert.equal(h.calls.length, 1)
  }
  const h = harness([ready(), Response.redirect('https://example.invalid/elsewhere')])
  await assert.rejects(h.collect('task'), {code: 'PROTOCOL'})
  assert.equal(h.calls.length, 2)
})

test('enforce MIME, container signature, advertised and streamed byte limits', async () => {
  for (const [response, code] of [
    [sound(wav, 'text/html'), 'PROTOCOL'], [sound(wav, 'audio/mpeg'), 'PROTOCOL'],
    [sound(mp3.subarray(0, 100), 'audio/mpeg'), 'PROTOCOL'],
    [sound(mp3), 'PROTOCOL'], [sound(wav.subarray(0, 45)), 'PROTOCOL'],
    [sound(Buffer.alloc(0)), 'PROTOCOL'], [sound(Buffer.from('ID3'), 'audio/mp3'), 'PROTOCOL'],
    [new Response(wav, {headers: {'content-type': 'audio/wav', 'content-length': '12582913'}}), 'LIMIT'],
    [sound(new ReadableStream({start(controller) {
      controller.enqueue(wav)
      controller.enqueue(Buffer.alloc(12 * 1024 * 1024))
      controller.close()
    }})), 'LIMIT'],
  ]) {
    const h = harness([ready(), response])
    await assert.rejects(h.collect('task'), {code})
  }
})
