import {setTimeout as sleep} from 'node:timers/promises'

const origin = 'https://openapi.lipvoice.cn'
const assets = new Set([origin, 'https://file.lipvoice.cn'])
const dashHost = 'dashscope-result-bj.oss-cn-beijing.aliyuncs.com'
const endpoint = origin + '/api/third/tts/'
const jsonLimit = 64 * 1024
const audioLimit = 12 * 1024 * 1024
const polls = 24
const wavTypes = ['audio/wav', 'audio/x-wav', 'audio/wave']
const audioTypes = [...wavTypes, 'audio/mpeg', 'audio/mp3']
const references = origin + '/api/third/reference/list'

// LipVoice, POST /api/third/tts/create, Apifox 388117077e0.
const accents = Object.freeze([
  '河南话', '陕西话', '四川话', '贵州话', '云南话', '桂林话', '济南话', '石家庄话', '甘肃话', '宁夏话', '青岛话', '东北话',
  'American Accent', 'Australian Accent', 'British Accent', 'Chinese Accent', 'Canadian Accent',
  'Indian Accent', 'Korean Accent', 'Portuguese Accent', 'Russian Accent', 'Japanese Accent',
])
export const voiceModels = Object.freeze([
  {style: '1', name: 'IndexTTS 1.5'},
  {style: '2', name: 'IndexTTS 2'},
  {style: '3', name: 'OmniVoice（多语种）'},
  {style: '4', name: 'OmniVoice（方言）', accents},
  {style: '5', name: 'Qwen3-TTS'},
  {style: '6', name: 'CosyVoice 3.5'},
  {style: '7', name: 'IndexTTS 2.5'},
  {style: '8', name: 'VoxCPM2'},
].map(Object.freeze))

const hints = new Set('zh en fr de ja ko ru pt th id vi es it ms fil ar'.split(' '))
const emotions = ['happy', 'angry', 'sad', 'afraid', 'disgusted', 'melancholic', 'surprised', 'calm']
const inRange = (n, min, max) => Number.isFinite(n) && n >= min && n <= max
const publicText = s => typeof s === 'string' && s.length <= 10000 && s.trim() && [...s].length <= 5000 &&
  !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|\b(?:https?|file):\/\/|(?:sign|api[_ -]?key|authorization|token|密码|密钥)\s*[:=：]|\bBearer\s+|\bsk-[\w-]{10,}|[\w.+-]+@[\w.-]+\.[a-z]{2,}/iu.test(s)
const speakerId = id => typeof id === 'string' && /^[\w-]{1,256}$/.test(id)
const instruction = s => publicText(s) && [...s].reduce((n, c) => n + (/\p{Script=Han}/u.test(c) ? 2 : 1), 0) <= 100
const voiceControls = {
  // The studio verifies and stores WAV or MP3. Avoid paying for unplayable PCM/Opus.
  format: value => ['mp3', 'wav'].includes(value),
  sample_rate: n => [8000, 16000, 22050, 24000, 44100, 48000].includes(n),
  volume: n => Number.isInteger(n) && inRange(n, 0, 100),
  pitch: n => inRange(n, 0.5, 2),
  language_hints: values => Array.isArray(values) && values.length <= 1 && (!values.length || hints.has(values[0])),
  instruction,
}

// Never expose provider messages, signed URLs, abort reasons or request details.
class VoiceError extends Error {
  constructor(code) { super(code); this.code = code }
}
function fail(code) { throw new VoiceError(code) }
function check(value, code = 'PROTOCOL') { if (!value) fail(code) }
const identifier = value => typeof value === 'number' ? Number.isSafeInteger(value) && value >= 0 :
  typeof value === 'string' && value.length <= 256 && value.trim() && !/[\x00-\x1f\x7f]/.test(value)

// Validate model-specific fields before resolving a credential or creating a
// checkpoint. Canonical property order also makes equivalent cache keys stable.
function parameters(values, schema) {
  check(values && [Object.prototype, null].includes(Object.getPrototypeOf(values)) &&
    Object.keys(values).every(k => Object.hasOwn(schema, k)), 'INPUT')
  const result = {}
  for (const [key, valid] of Object.entries(schema)) {
    if (!Object.hasOwn(values, key)) continue
    const value = values[key]
    check(valid(value), 'INPUT')
    result[key] = Array.isArray(value) ? (value.length ? [value[0]] : []) : value
  }
  return result
}

export function voicePayload(input) {
  const {content, audioId, speed = 1, style = '2', genre = 0, ext = {}, srt,
    emotionPath, modelParams = {}} = input ?? {}
  check(publicText(content) && (speakerId(audioId) || (Number.isSafeInteger(audioId) && audioId >= 0)) &&
    inRange(speed, 0.5, 1.5) && voiceModels.some(m => m.style === style), 'INPUT')
  const expressive = style === '2' || style === '7'
  check(genre === 0 || (expressive && [1, 2].includes(genre)) || (style === '7' && genre === 3), 'INPUT')
  const controls = parameters(ext, genre === 1 ? Object.fromEntries(emotions.map(k => [k, n => inRange(n, 0, 1)])) : {})
  check(genre !== 1 || Object.keys(controls).length, 'INPUT')
  const body = {content, audioId: String(audioId), speed, style, genre, ext: controls}
  if (srt !== undefined) {
    check([0, 1].includes(srt) && (style === '1' || expressive), 'INPUT')
    body.srt = srt
  }
  if (genre === 2) {
    // Accept only reference identifiers/paths. Never send a signed URL or a local file.
    check(typeof emotionPath === 'string' && emotionPath.length <= 512 &&
      /^(?:[\w-]+\/)*[\w-]+(?:\.[\w-]+)?(?:\?type=reference)?$/.test(emotionPath), 'INPUT')
    body.emotionPath = emotionPath
  } else check(emotionPath === undefined, 'INPUT')
  const schema = {
    '4': {instruct: s => accents.includes(s)},
    '5': voiceControls,
    '6': voiceControls,
    '7': {
      lang: s => ['ZH', 'EN', 'JA', 'AR', 'ES'].includes(s),
      emo_alpha: n => genre !== 0 && inRange(n, 0, 1) && Number(n.toFixed(2)) === n,
      emo_text: s => genre === 3 && publicText(s),
    },
    '8': {cfg_value: n => inRange(n, 1, 3), prompt_text: publicText},
  }[style] ?? {}
  const params = parameters(modelParams, schema)
  check(style !== '7' || Object.hasOwn(params, 'lang'), 'INPUT')
  if (Object.keys(params).length) body.modelParams = params
  check(Buffer.byteLength(JSON.stringify(body)) <= jsonLimit, 'LIMIT')
  return body
}

export function audioType(bytes, type) {
  if (wavTypes.includes(type)) {
    check(bytes.length > 44 && bytes.toString('latin1', 0, 4) === 'RIFF' &&
      bytes.toString('latin1', 8, 12) === 'WAVE')
    let fmt = false
    for (let i = 12; i + 8 <= bytes.length;) {
      const name = bytes.toString('latin1', i, i + 4)
      const size = bytes.readUInt32LE(i + 4)
      check(i + 8 + size <= bytes.length)
      if (name === 'fmt ' && size >= 16) fmt = true
      if (name === 'data' && size && fmt) return 'wav'
      i += 8 + size + (size % 2)
    }
    fail('PROTOCOL')
  }

  let start = 0
  if (bytes.toString('latin1', 0, 3) === 'ID3') {
    check(bytes.length >= 10)
    for (const octet of bytes.subarray(6, 10)) {
      check(octet < 128)
      start = start * 128 + octet
    }
    start += 10 + (bytes[3] === 4 && (bytes[5] & 16) ? 10 : 0)
  }
  // MPEG layer III sync word, version, bit rate and sample rate.
  const flags = bytes[start + 1], rate = bytes[start + 2]
  check(start + 4 < bytes.length && bytes[start] === 0xff && (flags & 0xe6) === 0xe2 &&
    (flags & 0x18) !== 8 && (rate & 12) !== 12)
  const version = (flags >> 3) & 3
  const bitrates = version === 3 ? [0,32,40,48,56,64,80,96,112,128,160,192,224,256,320]
    : [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160]
  const frequency = [44100,48000,32000][(rate >> 2) & 3] / (version === 3 ? 1 : version === 2 ? 2 : 4)
  const length = Math.floor((version === 3 ? 144000 : 72000) * bitrates[rate >> 4] / frequency)
  check(length > 0 && start + length + ((rate >> 1) & 1) <= bytes.length)
  return 'mp3'
}

async function readLimited(response, limit, signal) {
  check(response.body)
  const chunks = []
  let size = 0
  for await (const chunk of response.body) {
    signal.throwIfAborted()
    size += chunk.byteLength
    check(size <= limit, 'LIMIT')
    chunks.push(chunk)
  }
  check(size > 0)
  return Buffer.concat(chunks, size)
}

const wait = (ms, signal) => sleep(ms, undefined, {signal})

function downloadURL(value, sign, style) {
  check(typeof value === 'string' && URL.canParse(value))
  const url = new URL(value)
  check(!url.username && !url.password && !url.href.includes(sign) && !decodeURIComponent(url.href).includes(sign))
  if (url.hostname === dashHost) {
    // Standalone task lookup may lack a style. A stored take supplies its
    // original model on resume. Preserve the signed query byte for byte.
    check(style === undefined || style === '5' || style === '6')
    check(['http:', 'https:'].includes(url.protocol) && !url.port && value === url.href &&
      !value.includes('#') && /^\/(?:[\w.-]+\/)*[\w.-]+\.wav$/.test(url.pathname))
    url.protocol = 'https:'
  } else check(url.protocol === 'https:' && assets.has(url.origin))
  return url.href
}

// DashScope's 24/48 kHz mono PCM16 output can retain both streaming length
// markers. Only repair this exact pair after receiving complete samples.
function finalizeDashWav(bytes, headers) {
  const length = headers.get('content-length')
  check(!headers.has('content-range') && (length === null || length === String(bytes.length)))
  check(bytes.length > 44 && bytes.length % 2 === 0)
  const rate = bytes.readUInt32LE(24)
  check((rate === 24000 || rate === 48000) && bytes.toString('latin1', 0, 4) === 'RIFF' &&
    bytes.toString('latin1', 8, 16) === 'WAVEfmt ' && bytes.readUInt32LE(16) === 16 &&
    bytes.readUInt16LE(20) === 1 && bytes.readUInt16LE(22) === 1 &&
    bytes.readUInt32LE(28) === rate * 2 && bytes.readUInt16LE(32) === 2 && bytes.readUInt16LE(34) === 16 &&
    bytes.toString('latin1', 36, 40) === 'data')
  const riff = bytes.readUInt32LE(4), data = bytes.readUInt32LE(40)
  if (riff === bytes.length - 8 && data === bytes.length - 44) return
  check(riff === 0x7fffffbf && data === 0x7fffff9b)
  bytes.writeUInt32LE(bytes.length - 8, 4)
  bytes.writeUInt32LE(bytes.length - 44, 40)
}

// Secrets and storage hooks may not implement cancellation. Check the signal
// between steps too, so late completions cannot trigger a submit or a poll.
async function bounded(signal, operation) {
  signal.throwIfAborted()
  let abort
  const stopped = new Promise((_, reject) => {
    abort = () => reject(new VoiceError('CANCELLED'))
    signal.addEventListener('abort', abort, {once: true})
  })
  try {
    const result = Promise.resolve().then(() => { signal.throwIfAborted(); return operation() })
    return await Promise.race([result, stopped])
  } finally {
    signal.removeEventListener('abort', abort)
  }
}

export function voiceService({resolveSecret, fetchImpl = fetch, delay = wait}) {
  async function request(url, options, signal, download = false) {
    const limit = download ? audioLimit : jsonLimit
    const timeout = AbortSignal.timeout(download ? 30000 : 15000)
    const stop = AbortSignal.any([signal, timeout])
    let response
    try {
      response = await bounded(stop, () => fetchImpl(url, {
        ...options, signal: stop, redirect: 'error', credentials: 'omit',
        referrerPolicy: 'no-referrer', cache: 'no-store',
      }))
      check(!response.redirected)
      if (response.status === 401 || response.status === 403) fail('AUTH')
      if (response.status === 429) fail('RATE_LIMIT')
      if (response.status === 402) fail('QUOTA')
      if (response.status >= 500) fail('UNAVAILABLE')
      check(response.status === 200)
      check(!(Number(response.headers.get('content-length')) > limit), 'LIMIT')
      const type = (response.headers.get('content-type') || '').split(';')[0].trim().toLowerCase()
      const source = download && new URL(url).origin
      const dash = source === 'https://' + dashHost
      const binary = source === 'https://file.lipvoice.cn' && type === 'application/octet-stream'
      if (dash) check(type === 'audio/x-wav')
      else if (download) check(binary || audioTypes.includes(type))
      else check(type === 'application/json')
      const bytes = await bounded(stop, () => readLimited(response, limit, stop))
      if (download) {
        if (dash) finalizeDashWav(bytes, response.headers)
        const mime=binary?(bytes.toString('latin1',0,4)==='RIFF'?'audio/wav':'audio/mpeg'):type
        return {bytes, format: audioType(bytes, mime)}
      }
      let json
      try { json = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes)) }
      catch { fail('PROTOCOL') }
      if(json?.code!==0){
        // Classify known denials without echoing raw messages, URLs, task IDs or headers.
        const reason=String(json?.msg??json?.message??'').slice(0,300)
        if(/签名|鉴权|无权|未登录|unauthori[sz]ed|invalid sign|sign无效|未开通API/i.test(reason))fail('AUTH')
        if(/额度|余额|剩余字符|欠费|字符不足|quota/i.test(reason))fail('QUOTA')
        if(/频繁|并发|稍后再试|限流/i.test(reason))fail('RATE_LIMIT')
        if(/音色|语速|参数|非法字符|长度|格式/i.test(reason))fail('INPUT')
      }
      check(json?.code === 0 && json.data && typeof json.data === 'object')
      return json.data
    } catch (error) {
      if (response?.body && !response.body.locked) response.body.cancel().catch(() => {})
      if (timeout.aborted) fail('TIMEOUT')
      if (error instanceof VoiceError) throw error
      fail('NETWORK')
    }
  }

  async function poll(taskId, sign, signal, style) {
    const url = endpoint + 'result?taskId=' + encodeURIComponent(taskId)
    for (let i = 0; i < polls; i++) {
      if (i) await bounded(signal, () => delay(2500, signal))
      const data = await request(url, {method: 'GET', headers: {sign}}, signal)
      if (data.status === 1) continue
      if (data.status === 3) fail('UNAVAILABLE')
      check(data.status === 2)
      // Only the fixed provider API endpoints receive the signing header.
      return request(downloadURL(data.voiceUrl, sign, style), {method: 'GET'}, signal, true)
    }
    fail('TIMEOUT')
  }

  async function listSpeakers({page, pageSize}, sign, signal) {
    const url = references + '?page=' + page + '&pageSize=' + pageSize
    const data = await request(url, {method: 'GET', headers: {sign}}, signal)
    check(Array.isArray(data.list) && data.list.length <= pageSize &&
      Number.isSafeInteger(data.total) && data.total >= data.list.length)
    const list = data.list.map(row => {
      const {audioId, name, auditStatus} = row ?? {}
      check(speakerId(audioId) && !audioId.includes(sign) && publicText(name) && name.length <= 256 &&
        !/[\r\n\t<>]/.test(name) && !name.includes(sign) && [0, 1, 2].includes(auditStatus))
      return {audioId, name, auditStatus}
    })
    return {list, total: data.total}
  }

  async function run(mode, input, external, onAccepted, resumeStyle) {
    const timeout = AbortSignal.timeout(90000)
    try {
      const signal = external ? AbortSignal.any([external, timeout]) : timeout
      signal.throwIfAborted()
      let body, style, pagination
      if (mode === 'collect') check(identifier(input) &&
        (resumeStyle === undefined || voiceModels.some(m => m.style === resumeStyle)), 'INPUT')
      else if (mode === 'speakers') {
        const {page = 1, pageSize = 10} = parameters(input, {
          page: n => n === undefined || (Number.isSafeInteger(n) && n > 0),
          pageSize: n => n === undefined || (Number.isInteger(n) && inRange(n, 1, 20)),
        })
        pagination = {page, pageSize}
      } else {
        check(typeof onAccepted === 'function', 'INPUT')
        const payload = voicePayload(input)
        style = payload.style
        body = JSON.stringify(payload)
      }
      let sign
      try { sign = await bounded(signal, () => resolveSecret()) } catch { fail('MISSING_KEY') }
      check(typeof sign === 'string' && /^[\x21-\x7e]+$/.test(sign), 'MISSING_KEY')
      if (mode === 'speakers') return await listSpeakers(pagination, sign, signal)
      if (mode === 'collect') {
        check(!String(input).includes(sign), 'INPUT')
        return await poll(input, sign, signal, resumeStyle)
      }
      check(!body.includes(JSON.stringify(sign).slice(1, -1)), 'INPUT')

      // Exactly one potentially chargeable POST. Always checkpoint before the
      // first poll so a caller can resume without another billable submission.
      const data = await request(endpoint + 'create', {
        method: 'POST', headers: {sign, 'Content-Type': 'application/json'}, body,
      }, signal)
      check(identifier(data.taskId) && !String(data.taskId).includes(sign))
      const taskId = String(data.taskId)
      try { await bounded(signal, () => onAccepted(taskId)) } catch { fail('STORAGE') }
      return await poll(taskId, sign, signal, style)
    } catch (error) {
      if (external?.aborted) fail('CANCELLED')
      if (timeout.aborted) fail('TIMEOUT')
      if (error instanceof VoiceError) throw error
      fail('PROTOCOL')
    }
  }
  return {
    render: (input, signal, onAccepted) => run('render', input, signal, onAccepted),
    collect: (taskId, signal, style) => run('collect', taskId, signal, undefined, style),
    speakers: (input = {}, signal) => run('speakers', input, signal),
  }
}
