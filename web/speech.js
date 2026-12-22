'use strict'

const byId = id => document.getElementById(id)
const errors = {
  MISSING_KEY:'请在顶部填写临时签名，或在 Harness 中配置 LipVoice。',
  AUTH:'签名未通过验证，请核对后重新填写。',
  INPUT:'请检查音色 ID、台词长度和模型参数。',
  QUOTA:'授权上限或会员余额不足。请先核对额度。',
  UNCERTAIN:'上次提交结果不明，请先在 LipVoice 核对记录，避免重复扣费。',
  RATE_LIMIT:'请求过于频繁，请稍后再检查。',
  BUSY:'配音服务正在处理其他任务，请稍后再检查。',
  STALE:'用量信息已变化，请重新检查。',
  TIMEOUT:'等待超时，请重新检查是否有可取回的录音。',
  UNAVAILABLE:'服务暂时不可用，请稍后检查。',
  SENSITIVE:'内容可能含敏感信息，请检查台词和音色 ID。',
  CHANGED:'本地录音校验失败，已停止读取。请核对录音文件。',
  STORAGE:'无法访问本地录音，请检查配音目录。',
  OFFLINE:'未连接配音服务，请从 Harness 打开配音台。',
}
const content = byId('content'), speaker = byId('speaker'), model = byId('model')
const action = byId('action'), sign = byId('sign'), limit = byId('limit')
const listen = byId('listen'), listenResult = byId('listenResult')
const listenErrors = {
  QUOTA:'方舟免费额度不足，已停止听审。',
  AUTH:'方舟听审未获授权，请检查 Harness 中的方舟配置。',
  OFFLINE:'暂时无法连接方舟听审服务。',
  PENDING:'上次听审结果尚未确认，请先核对方舟用量。',
}
let busy = false, ready = false, configured = false, quote = null, page = 1, audioUrl

function message(text = '', error = false) {
  byId('message').textContent = text
  byId('message').classList.toggle('error', error)
}

function access(open) {
  byId('access').hidden = !open
  byId('account').setAttribute('aria-expanded', String(open))
}

async function request(body, useSign = true) {
  const headers = {'x-maoe-request':'speech','content-type':'application/json'}
  if (['speakers','render','connect'].includes(body.action)) {
    if (useSign && sign.value.trim()) headers['x-maoe-voice-sign'] = sign.value.trim()
    sign.value = ''
  }
  const response = await fetch('./api/speech', {
    method:'POST', mode:'same-origin', credentials:'same-origin', redirect:'error',
    cache:'no-store', headers, body:JSON.stringify(body),
  })
  const result = await response.json()
  if (!response.ok || result.error) throw new Error(result.error)
  return result
}

function updateAction() {
  const fresh = quote && !quote.cached && !quote.pending && !quote.uncertain
  byId('approval').hidden = !fresh
  action.textContent = !ready ? '重新连接' : !quote ? '检查用量' :
    quote.uncertain ? '重新检查' : fresh ? '确认合成' : '取回录音'
  action.disabled = busy || Boolean(fresh && (!limit.checkValidity() ||
    !Number.isSafeInteger(limit.valueAsNumber) || limit.valueAsNumber < (quote.reserve ?? new TextEncoder().encode(content.value).length)))
}

function clearQuote() {
  quote = null
  limit.value = '0'
  if (audioUrl && !byId('take').textContent.startsWith('上次录音')) {
    byId('take').textContent = '上次录音 · ' + byId('take').textContent
  }
  byId('estimate').textContent = '先检查已有录音和预计用量。'
  updateAction()
}

async function run(label, task) {
  if (busy) return
  busy = true
  for (const node of [byId('settings'), content, limit, sign, action]) node.disabled = true
  message(label)
  try {
    await task()
  } catch (error) {
    if (['MISSING_KEY','AUTH'].includes(error.message)) {
      access(true)
      byId('access').scrollIntoView({block:'nearest'})
    }
    message(errors[error.message] || '未能取得结果，请重新检查录音状态。', true)
  } finally {
    busy = false
    byId('settings').disabled = !ready
    content.disabled = limit.disabled = sign.disabled = false
    updateAction()
  }
}

function options() {
  byId('directionField').hidden = !['5','6'].includes(model.value)
  byId('accentField').hidden = model.value !== '4'
  byId('languageField').hidden = model.value !== '7'
  byId('direction').value = ''
}

async function connect() {
  const status = await request({action:'status'})
  if (!status.models?.length) throw new Error('OFFLINE')
  model.replaceChildren(...status.models.map(m => new Option(m.name, m.style)))
  const accents = status.models.find(m => m.style === '4')?.accents || []
  byId('accent').replaceChildren(...accents.map(name => new Option(name, name)))
  if (status.models.some(m => m.style === '2')) model.value = '2'
  configured = status.configured === true
  byId('connect').hidden = configured
  byId('account').textContent = configured ? '已配置签名' : '填写临时签名'
  ready = true
  options()
  message()
}

function showLibrary(open) {
  byId('library').hidden = !open
  byId('speakers').setAttribute('aria-expanded', String(open))
  byId('speakers').textContent = open ? '收起音色' : '我的音色'
}

function loadVoices(index) {
  run('正在查询音色…', async () => {
    const {list, total} = await request({action:'speakers', page:index, pageSize:10})
    const items = list.map(item => {
      const button = document.createElement('button')
      const name = item.name || String(item.audioId)
      button.disabled = item.auditStatus !== 0
      button.textContent = name + (button.disabled ?
        (item.auditStatus === 1 ? ' · 审核中' : ' · 不可用') : '')
      button.onclick = () => {
        speaker.value = String(item.audioId)
        byId('selected').textContent = name
        byId('selected').hidden = false
        showLibrary(false)
        clearQuote()
        message()
      }
      return button
    })
    byId('list').replaceChildren(...(items.length ? items : ['暂无音色，可直接输入预设音色 ID。']))
    page = index
    byId('page').textContent = page + ' / ' + Math.max(1, Math.ceil(total / 10))
    byId('prev').disabled = page <= 1
    byId('next').disabled = page * 10 >= total
    showLibrary(true)
    message()
  })
}

function params() {
  const voice = {style:model.value, content:content.value, audioId:speaker.value.trim(),
    speed:byId('speed').valueAsNumber}
  const instruction = byId('direction').value.trim()
  if (voice.style === '4') voice.modelParams = {instruct:byId('accent').value}
  if (['5','6'].includes(voice.style) && instruction) voice.modelParams = {instruction}
  if (voice.style === '7') voice.modelParams = {lang:byId('lang').value}
  return voice
}

async function listenTake(media, take) {
  if (listen.disabled || take !== audioUrl) return
  listen.disabled = true
  listenResult.classList.remove('error')
  listenResult.textContent = '豆包正在听审这段录音…'
  try {
    const response = await fetch('./api/media', {
      method:'POST', mode:'same-origin', credentials:'same-origin', redirect:'error',
      cache:'no-store', headers:{'x-maoe-request':'media','content-type':'application/json'},
      body:JSON.stringify({action:'listen', media, confirm:true}),
    })
    const result = await response.json()
    if (take !== audioUrl) return
    if (!response.ok || result.error || typeof result.text !== 'string' || !result.text.trim()) {
      throw new Error(result.error)
    }
    listenResult.textContent = result.text
    listen.textContent = '已完成听审'
  } catch (error) {
    if (take !== audioUrl) return
    listenResult.classList.add('error')
    listenResult.textContent = Object.hasOwn(listenErrors, error.message)
      ? listenErrors[error.message] : '未能取得听审评语，请先核对方舟用量。'
    listen.disabled = error.message === 'PENDING'
  }
}

function playTake(result) {
  const {format, audio, source} = result
  const from = {cache:'本地录音',resume:'已取回',new:'已合成'}[source]
  if (!from || !['wav','mp3'].includes(format) || !audio) throw new Error('PROTOCOL')
  const data = Uint8Array.from(atob(audio), c => c.charCodeAt(0))
  const next = URL.createObjectURL(new Blob([data], {type:format === 'mp3' ? 'audio/mpeg' : 'audio/wav'}))
  if (audioUrl) URL.revokeObjectURL(audioUrl)
  audioUrl = next
  const player = byId('audio'), link = byId('download')
  player.src = link.href = audioUrl
  link.download = 'LipVoice-' + Date.now() + '.' + format
  link.textContent = '下载 ' + format.toUpperCase()
  byId('empty').hidden = true
  player.hidden = link.hidden = false
  byId('take').textContent = model.selectedOptions[0].textContent + ' · ' + result.characters + ' 字符'
  const eligible = format === 'wav' && data.byteLength <= 2 * 1024 * 1024
  byId('listening').hidden = false
  listen.hidden = listen.disabled = !eligible
  listen.textContent = '用方舟听审'
  listen.onclick = eligible ? () => listenTake(audio, next) : null
  byId('listenNote').textContent = eligible
    ? '点击后将本段录音发给豆包 Seed 2.2 Turbo 获取评语，仅使用免费额度。'
    : '方舟听审仅支持不超过 2 MiB 的 WAV 录音。'
  listenResult.textContent = ''
  listenResult.classList.remove('error')
  message(from + '，可试听或下载。')
  if (matchMedia('(max-width:740px)').matches) player.scrollIntoView({block:'nearest'})
}

function submit() {
  if (!ready) return run('正在连接…', connect)
  const input = params()
  if (!input.content.trim()) {
    content.focus()
    return message('请先写下台词。', true)
  }
  if (!input.audioId) {
    speaker.focus()
    return message('请填写或选择音色。', true)
  }
  if (input.style === '4' && !input.modelParams.instruct) {
    byId('accent').focus()
    return message('请选择方言或口音。', true)
  }
  if (input.modelParams?.instruction && [...input.modelParams.instruction].reduce(
    (n,c) => n + (/\p{Script=Han}/u.test(c) ? 2 : 1), 0) > 100) {
    byId('direction').focus()
    return message('提示最多 100 个字符，每个汉字计 2 个字符。', true)
  }
  if (!quote || quote.uncertain) {
    return run('正在检查用量…', async () => {
      quote = await request({action:'quote', ...input})
      byId('estimate').textContent = quote.uncertain ? errors.UNCERTAIN :
        quote.cached ? '已有相同录音，可直接取回。' :
        quote.pending ? '已提交过本段台词，可继续取回录音。' :
        '台词 ' + quote.characters + ' 个字符，按 UTF-8 预留 ' +
          (quote.reserve ?? new TextEncoder().encode(input.content).length) + ' 个计费单位。实际以平台为准。'
      message(!quote.cached && !quote.uncertain && !configured && !sign.value.trim()
        ? '请在页面顶部填写临时签名。' : '')
    })
  }
  const existing = quote.cached || quote.pending
  const useSign = !quote.cached
  if (useSign && !configured && !sign.value.trim()) {
    access(true)
    sign.focus()
    return message('请先填写临时签名。', true)
  }
  const body = {action:'render', ...input, id:quote.id, approvedCharacters:existing ? 0 : limit.valueAsNumber}
  clearQuote()
  run(existing ? '正在取回录音…' : '正在合成，请保持页面打开…', async () => {
    playTake(await request(body, useSign))
  })
}

byId('connect').onclick = () => {
  if (busy || configured) return
  const target = byId('accessStatus')
  if (!sign.value.trim()) {
    target.textContent = '请先输入签名。'
    return sign.focus()
  }
  run('正在检查签名…',async () => {
    target.textContent = '正在查询音色，不合成录音…'
    try {
      const result = await request({action:'connect',saveLocally:true})
      if (!result.configured) throw new Error('STORAGE')
      configured = true
      byId('connect').hidden = true
      byId('account').textContent = '已配置签名'
      target.textContent = '验证通过。签名已保存到本机 Harness。'
      message('签名已就绪，可以选择音色。')
    } catch (e) {
      target.textContent = errors[e.message] || '请刷新后核对连接。'
      throw e
    }
  })
}
byId('account').onclick = () => {
  access(byId('access').hidden)
  if (!byId('access').hidden) sign.focus()
  else sign.value = ''
}
byId('speakers').onclick = () => byId('library').hidden ? loadVoices(1) : showLibrary(false)
byId('prev').onclick = () => loadVoices(page - 1)
byId('next').onclick = () => loadVoices(page + 1)
model.onchange = options
action.onclick = submit
limit.oninput = updateAction
speaker.oninput = () => { byId('selected').hidden = true }
for (const node of [content, byId('settings')]) {
  node.addEventListener('input', () => {
    byId('count').textContent = Array.from(content.value).length.toLocaleString('en-US') + ' / 5,000'
    byId('rate').textContent = byId('speed').valueAsNumber.toFixed(2) + ' ×'
    clearQuote()
    message()
  })
}
window.addEventListener('pagehide', () => { sign.value = '' })
run('正在连接…', connect)
