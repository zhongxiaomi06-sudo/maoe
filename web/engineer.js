'use strict'
const $ = id => document.getElementById(id)
function el(tag,text,cls) {
  const node = document.createElement(tag)
  if (text !== undefined) node.textContent = text
  if (cls) node.className = cls
  return node
}
const names = {kimi:'Kimi Code',codex:'Codex'}
const phases = {types:'类型检查',structure:'工程结构',test:'编写测试',tests:'功能测试',implement:'实现',review:'独立复核',ui:'页面验收',package:'打包',accept:'验收复检'}
const states = {
  preview:['待你授权','请核对下方外发范围和调用上限。执行只使用本单列出的原订阅。'],
  running:['执行中','将自动更新进展。停止后，已发出的调用仍可能计入订阅。'],
  stopped:['已停止','本单不会自动重新派发。'],
  failed:['未通过','请查看失败证据，再决定是否调整目标和范围。'],
  check_usage:['用量待核对','调用结果不明确。请核对订阅记录，系统不会自动重发。'],
  interrupted:['执行中断','继续会沿用本单的授权范围、已核实结果和剩余额度。'],
  needs_review:['待你验收','请核对交付目录中的版本。验收只记录本机确认，不修改原仓或推送 GitHub。'],
  accepted:['已验收','已记录本机确认。请从交付目录取用独立版本。'],
}
const issues = {
  WITHDRAWN:'本单已关闭，历史和用量保留。', PROJECT_INCOMPLETE:'缺少工程或平台证据，请核对交付范围。', MISSING:'请确认本机核验路径已经登记且文件存在。',
  FEEDBACK:'未找到本项目有效的反馈。请从项目接入页的原记录创建工单。',
  FEEDBACK_BUSY:'该反馈已有关联工单，请从原回执继续或核对用量，不能重复派发。',
  LOCK_UNAVAILABLE:'项目保护锁不可用。请核对本机权限和系统 Python，未开始派发。',
  TEST_TARGET:'需要可导入的实现模块，或带交互验收的 HTML、CSS。仅材料和语法检查无法验收功能。',
  TEST_EVIDENCE:'冻结测试缺少断言或实现加载证据。请核对每个用例内直接使用的 node:assert 断言和本单模块，重新预览。',
  TEST_ENVIRONMENT:'隔离检查超时或测试环境不可用，未派发返工。请检查测试是否卡住以及本机依赖是否齐全。',
  UI_ENVIRONMENT:'浏览器环境或验收进程不可用。已暂停自动返工，请先检查本机 Chrome 和 Playwright。',
  CLOUD_AUTH:'GitHub 账号与登记不符或需要重新登录。', CLOUD_UNREACHABLE:'GitHub 远端暂不可达，请重新核验。',
  CLOUD_UNAVAILABLE:'GitHub 仓库暂时无法检查。', CLOUD_ORIGIN:'请核对项目的 origin 配置。',
  INPUT:'请检查目标、相对路径、测试步骤和授权上限。',
  NO_CHANGE:'没有产生可交付的改动。', CHANGED:'版本或授权范围已变动，请重新核对并预览。',
  SCOPE:'请核对项目与文件范围。涉及已有文件时，需明确允许发送所选源码。', NOT_LINKED:'请先关联本项目的主控账号。',
  NO_ROUTE:'当前订阅、用量或剩余时间无法满足任务要求。', BUSY:'该项目正在其他窗口运行或受测试保护。请核对记录后再试。',
  BUDGET:'本单剩余时间或调用次数不足，请核对独立出题与复核额度。',
  REMOTE:'请核对已登记项目的 GitHub 远端。', APPROVAL:'授权摘要已失效，请重新预览。',
  CLOUD_REQUIRED:'请先为本项目关联可验证的 GitHub 仓库。', CLOUD_MISMATCH:'GitHub 仓库已变更，请重新核对。',
  MISSING:'请检查只读文件是否存在。', LIMIT:'本单超出可发送的文件大小或调用上限。',
  REVIEW_BUDGET:'剩余次数不足以完成独立复核。', REPAIR_LIMIT:'已达到本单返工上限。', STALE:'状态已变化，请重新查询。',
  RECHECK:'验收复检未通过，请核对交付目录。', TIMEOUT:'已达到总时限。',
}
const validApproval = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value)
const paths = id => $(id).value.split(/\r?\n/).map(s => s.trim()).filter(Boolean)
const count = id => $(id).valueAsNumber
const scoped = () => $('draft').elements.source.value === 'scoped'
const message = text => { $('notice').textContent = text; $('notice').hidden = !text }
let project, active, ready = false, available = false, busy = false, serial = 0, timer

async function api(body) {
  const response = await fetch('./api/engineer',{method:'POST',cache:'no-store',redirect:'error',
    headers:{'Content-Type':'application/json','X-MAOE-Request':'engineer'},
    body:JSON.stringify(body),signal:AbortSignal.timeout(body.action === 'accept' ? 130000 : 65000)})
  const data = await response.json()
  if (!response.ok || data.error) throw Object.assign(Error(),{code:data.error || data.code})
  return data
}

function stepRow() {
  const row = el('div',undefined,'step')
  const kind = el('select'), selector = el('input'), value = el('input'), remove = el('button','移除')
  kind.setAttribute('aria-label','验收动作')
  for (const [key,label] of Object.entries({visible:'检查可见',click:'点击',fill:'填写',text:'检查文本'})) {
    kind.add(new Option(label,key))
  }
  selector.setAttribute('aria-label','CSS 选择器')
  selector.placeholder = '#value'
  selector.maxLength = 128
  value.setAttribute('aria-label','填写或预期文本')
  value.placeholder = '完整文本'
  value.maxLength = 1024
  value.hidden = true
  kind.onchange = () => { value.hidden = !['fill','text'].includes(kind.value) }
  remove.type = 'button'
  remove.onclick = () => { row.remove(); $('add').disabled = false }
  row.append(kind,selector,value,remove)
  $('steps').append(row)
  $('add').disabled = $('steps').childElementCount >= 24
}

function draft() {
  const files = paths('files'), context = scoped() ? paths('context') : []
  const all = [...files,...context]
  const input = {project,goal:$('goal').value.trim(),sourceMode:scoped() ? 'scoped' : 'contract',files,context,
    subscriptions:{kimi:count('kimi'),codex:count('codex')},maxRepairs:count('repairs'),timeoutMs:count('minutes')*60000}
  if (!input.goal || !files.length || all.length !== new Set(all.map(s => s.toLowerCase())).size ||
      all.some(s => /(^|\/)\.{0,2}(\/|$)|[\\:]/.test(s))) throw Error('请填写目标和互不重复的项目相对路径。')
  if (files.some(s => s.endsWith('.test.mjs'))) throw Error('测试请放入只读清单，不能授权修改。')
  if (document.querySelector('[name="acceptance"]:checked')?.value==='project') input.acceptance='project'
  if (document.querySelector('[name="implementation"]:checked')?.value==='low') {
    if (input.subscriptions.codex<2&&!context.some(s=>s.endsWith('.test.mjs'))) throw Error('短实现需要给 Codex 各留一次出题和复核。')
    input.implementationEffort='low'
  }
  if ($('local').value.trim()) input.local=paths('local')
  if ($('feedback').value.trim()) input.feedbackId = $('feedback').value.trim()
  if (input.subscriptions.kimi+input.subscriptions.codex < 3 && !context.some(s => s.endsWith('.test.mjs'))) {
    $('limits').open = true
    throw Error('未提供测试，需要为出题、实现和复核共预留至少 3 次调用。')
  }
  const entry = $('entry').value.trim()
  if (entry || all.some(s => /\.html?$/i.test(s))) {
    $('ui').open = true
    const steps = [...$('steps').children].map(row => {
      const [kind,target,value] = row.children
      const step = {action:kind.value,selector:target.value.trim()}
      if (!value.hidden) step.value = value.value
      return step
    })
    if (!all.includes(entry) || !entry.endsWith('.html') || steps.some(s => !s.selector) ||
        !steps.some(s => ['visible','text'].includes(s.action))) throw Error('请指定清单里的 HTML 入口、每一步的选择器和至少一项验收检查。')
    input.ui = {entry,steps}
  }
  return input
}

function allowance(order) {
  const block = $('allowance')
  block.replaceChildren()
  for (const [id,name] of Object.entries(names)) {
    const limit = order ? order.subscriptions?.[id] : count(id)
    const used = order?.steps?.filter(s => s.id === id).length || 0
    const row = el('div',undefined,'allocation')
    const ticks = el('div',undefined,'ticks')
    ticks.setAttribute('aria-hidden','true')
    for (let i=0;i<6;i++) ticks.append(el('i',undefined,i<used ? 'used' : i<limit ? 'on' : ''))
    row.append(el('span',name),el('strong',(order ? used+' / ' : '')+(limit || '—')+' 次'),ticks)
    block.append(row)
  }
  const repairs = order ? order.maxRepairs : count('repairs')
  const minutes = order ? order.timeoutMs/60000 : count('minutes')
  block.append(el('small','最多返工 '+(repairs ?? '—')+' 次　·　时限 '+(minutes || '—')+' 分钟'))
  if (order ? order.implementationEffort==='low' : document.querySelector('[name="implementation"]:checked')?.value==='low')
    block.append(el('small','Kimi 低推理实现 · Codex 独立复核'))
  if (order?.continuation) block.append(el('small','说明文档已重新核验，沿用原测试与全部计量。续作凭据 '+order.continuation.seal.slice(0,12)))
  if (order?.reservedRetry?.shortRepair) block.append(el('small','首次实现截断，仅本次恢复使用低推理。'))
  if (order?.usageIncomplete || order?.status==='check_usage') {
    const countText = Number.isSafeInteger(order.incompleteCalls) ? order.incompleteCalls+' 次' : '部分'
    block.append(el('small',countText+'调用的用量待核对。已保留占用，统计只含已知用量。'))
  }
  if (order?.reservedRetry?.extraRepair) {
    const {extraMs,deadline}=order.reservedRetry
    block.append(el('small','单独授权补 1 次返工 · 限 '+Math.floor(extraMs/1000)+' 秒 · 截止 '+
      new Date(deadline).toLocaleString('zh-CN',{hour12:false})))
  }
  if (order?.reservedRetry?.creditMs) {
    const {creditMs,originalDeadline,deadline}=order.reservedRetry
    const time=value=>new Date(value).toLocaleString('zh-CN',{hour12:false})
    block.append(el('small','等待补时 '+Math.floor(creditMs/1000)+' 秒 · 原截止 '+time(originalDeadline)+' · 本次截止 '+time(deadline)))
  }
}

function updateDraft() {
  $('reference').hidden = !scoped()
  $('filesLabel').textContent = scoped() ? '允许修改或新建' : '新建文件'
  $('disclosure').className = scoped() ? 'warn' : ''
  $('disclosure').textContent = scoped()
    ? '执行时，下列可写和只读文件的源码都会发送给外部模型。请逐个核对，不要加入私密资料。'
    : '向两家模型发送任务要求、相对路径和本单生成的内容。已有文件不参与。'
  allowance()
}

function facts(rows) {
  const list = el('dl')
  for (const [name,value] of rows) {
    const cell = el('dd')
    if (value instanceof Node) cell.append(value)
    else cell.textContent = value ?? '—'
    list.append(el('dt',name),cell)
  }
  return list
}
function button(label,handler,cls) {
  const b = el('button',label,cls)
  b.type = 'button'
  b.onclick = handler
  return b
}
function render(order) {
  active = order
  const {approval,status,goal,files,context,bundle,folder} = order
  $('draft').hidden = true
  $('receipt').hidden = false
  $('status').textContent = states[status][0]
  $('hint').textContent = states[status][1]+(order.code ? '　'+(issues[order.code] || order.code) : '')
  const actions = $('actions')
  actions.replaceChildren()
  const add = (name,action,cls) => actions.append(button(name,() => submit(action,approval),cls))
  const complete = Array.isArray(files) && files.length && Array.isArray(context) && goal && order.remote &&
    order.subscriptions?.kimi && order.subscriptions?.codex && ['scoped','contract'].includes(order.sourceMode)
  if (status === 'preview' && !complete) $('hint').textContent = '外发范围或 GitHub 信息不完整，请重新预览。'
  if (status === 'preview' && ready && complete) add('授权本单并执行','run','primary')
  if (status === 'running') add('停止本单','stop','stop')
  if (status === 'interrupted' && ready) add('继续本单','resume','primary')
  if (status==='accepted'&&order.acceptance!=='project') $('hint').textContent='仅本单局部交付通过。整项目与平台未验收。'
  if (status==='needs_review'&&order.evidence?.canAccept===false) {
    $('status').textContent='工程证据不全'
    $('hint').textContent='已保留候选。请核对缺失项，不能验收整项目。'
  }
  if (status === 'needs_review' && order.evidence?.canAccept!==false && bundle?.commit && folder) add('验收此版本','accept','primary')
  if (order.withdrawable && ready) {
    actions.append(button('关闭本单并保留记录',()=>{
      if(window.confirm('关闭后不能继续这份审批。历史、产物和用量保留。确定关闭吗？'))submit('withdraw',approval)
    }))
  }
  add('查询状态','status')
  const mode = order.sourceMode === 'scoped' ? '允许向模型发送以下文件源码和任务要求' :
    order.sourceMode === 'contract' ? '只发任务要求、相对路径和本单生成内容' : '范围未记录'
  const rows = [['目标',goal],['项目',project],['GitHub',order.remote],['源版本',order.head ?? '尚无提交'],
    ['外发范围',mode],['可写',files?.join('\n')],['只读',context?.join('\n') || '无'],
    ['原订阅','Kimi Code '+(order.subscriptions?.kimi ?? '—')+' 次 · Codex '+(order.subscriptions?.codex ?? '—')+' 次'],
    ['本单上限',(order.maxRepairs ?? '—')+' 次返工 · '+(order.timeoutMs/60000 || '—')+' 分钟']]
  rows.push(['交付范围',order.acceptance==='project'?'登记范围内的工程候选':'仅本单局部补丁'])
  if(status==='preview'&&order.coverage?.scope==='BODY'){
    const required=order.coverage.requires==='FRAMEWORK_HOST'?
      '还需在原框架页面验证完整模块和实际交互。':'还需验证完整模块及其调用方。'
    rows.push(['测试范围','本单只验证函数体。'+required])
  }
  if (order.binding) rows.push(['版本证明',order.binding.count+' 个文件 · '+order.binding.version],
    ['适配器',order.binding.adapter||'独立模块与静态网页'])
  if (order.local?.length) rows.push(['仅本机核对',order.local.join('\n')])
  if (order.staticOnly?.length) rows.push(['需另验运行效果',order.staticOnly.join('\n')])
  if (order.localReplay) rows.push(['实际模块复放', (order.localReplay.ok?'通过 · ':'未通过 · ')+order.localReplay.report])
  if (order.evidence){
    const result={passed:'通过',not_requested:'未要求',not_applicable:'不适用',unverified:'未验证'}
    const proof=order.nativeAcceptance
    const native=order.status==='accepted'&&proof?.ok&&proof.candidate===order.evidence.candidate&&
      proof.build&&proof.interaction&&proof.platform&&proof.device
    for (const stage of order.evidence.levels) rows.push([stage.id+' '+stage.label,
      native&&['L3','L4','L5'].includes(stage.id)?'同版原生复检通过（历史）':result[stage.status]])
    if(native) rows.push(['真机回执',proof.receipt],['已验证动作',String(proof.actions)])
    if(order.evidence.semantic) rows.push(['类型检查',order.evidence.semantic])
    if(order.evidence.reasons.length) rows.push([native?'原生复检前记录':'验收范围与缺口',order.evidence.reasons.join('\n')])
    if(order.assembled) rows.push(['本机候选目录',order.assembled],['候选摘要',order.evidence.candidate])
  }
  if (order.ui?.steps) rows.push(['页面验收',[order.ui.entry,...order.ui.steps.map(s =>
    [s.action,s.selector,s.value].filter(v => v !== undefined).join(' '))].join('\n')])
  if (order.tests?.length) rows.push(['冻结测试',order.tests.join('\n')])
  if (order.implementationEffort==='low') rows.push(['实现方式','Kimi 低推理实现与返工，Codex 原强度出题和复核'])
  if (order.feedbackId) rows.push(['反馈编号',order.feedbackId],['已返工',(order.repairs||0)+' 次'])
  if (order.continuation) rows.push(['原版本证明',order.continuation.previousVersion],
    ['单次续作凭据',el('code',order.continuation.seal)])
  rows.push(['审批摘要',el('code',approval)])
  $('scope').replaceChildren(el('h3','本单范围'),facts(rows))
  $('progress').replaceChildren()
  if (order.steps?.length) {
    const log = el('ol')
    for (const step of order.steps) {
      const label = step.unconfirmed ? '保留占用，用量未知' :
        step.id && step.ms === undefined ? status==='check_usage'?'用量待核对':'等待回执' :
        step.ok === true ? '通过' : step.ok === false ? '未通过' : '等待结果'
      const item = el('li',(phases[String(step.phase).toLowerCase()] || step.phase)+' · '+(names[step.id] || step.id || '本机')+' · '+label)
      const values = []
      if (step.model) values.push(step.model)
      if (step.effort==='low') values.push('低推理短实现')
      if (Number.isFinite(step.ms)) values.push((step.ms/1000).toFixed(1)+' 秒')
      if (Number.isFinite(step.input)) values.push('输入 '+step.input+' Token')
      if (Number.isFinite(step.output)) values.push('输出 '+step.output+' Token')
      if (values.length) item.append(el('small',values.join(' · ')))
      if (step.report) item.append(el('p',step.report,'report'))
      if (Array.isArray(step.reasons) && step.reasons.length) {
        const reasons = el('details')
        reasons.append(el('summary','为什么交给它'),el('p',step.reasons.join(' ')))
        item.append(reasons)
      }
      log.append(item)
    }
    $('progress').append(el('h3','执行记录'),log)
  }
  const target = $('delivery')
  target.replaceChildren()
  if (bundle) {
    const data = [['提交',bundle.commit],['改动',bundle.changed?.join('\n')]]
    for (const file of [bundle.zip,bundle.patch,bundle.manifest]) {
      if (file?.path) data.push([file.path,el('code','SHA-256 '+file.sha256)])
    }
    target.append(el('h3','本机交付'),facts(data))
    if (typeof folder === 'string' && folder) {
      const path = el('code',folder)
      path.id = 'folder'
      const copy = button('复制交付路径',async () => {
        try { await navigator.clipboard.writeText(folder); copy.textContent = '路径已复制' }
        catch { window.getSelection().selectAllChildren(path); copy.textContent = '已选中，请手动复制' }
      })
      copy.id = 'copy'
      target.append(path,copy)
    }
  }
  allowance(order)
}

async function historyList() {
  const {runs} = await api({action:'history'})
  const history = $('history')
  history.replaceChildren()
  for (const run of runs) {
    if (!validApproval(run.approval) || (run.project && run.project !== project) || !Object.hasOwn(states,run.status)) continue
    const item = button(run.goal || '查看记录',() => submit('status',run.approval))
    if (active?.approval === run.approval) item.setAttribute('aria-current','true')
    item.append(el('small',states[run.status][0]+'　'+run.approval.slice(0,10)))
    history.append(item)
  }
  if (!history.childElementCount) history.append(el('p','尚无记录。预览后可在这里找回本单。'))
}
function lock(value) {
  busy = value
  $('editor').disabled = value || !available
  for (const button of document.querySelectorAll('#actions button,#back,#refresh,#history button')) button.disabled = value || !available
}
async function submit(action,approval,input,poll=false) {
  if (!available || busy && !poll) return
  const ticket = ++serial
  clearTimeout(timer)
  if (!poll) { lock(true); message('') }
  try {
    const result = await api(action === 'preview' ? {action,input} : {action,approval})
    if (ticket !== serial) return
    if (result.project !== project || !validApproval(result.approval) || approval && approval !== result.approval ||
        !Object.hasOwn(states,result.status)) throw Error()
    render(result)
    if (action === 'stop' && result.status === 'running') $('hint').textContent = '停止请求已送出，正在等待确认。'
    if (!poll) $('status').focus()
    if (ticket === serial && result.status === 'running') {
      timer = setTimeout(() => submit('status',result.approval,undefined,true),2000)
    }
    if (!poll || result.status !== 'running') historyList().catch(() => message('暂时无法刷新项目记录。'))
  } catch (e) {
    if (ticket !== serial) return
    message(issues[e.code] || '本次请求未能确认。请查询项目记录核对状态，不要重复派发。')
    if (['run','resume','accept'].includes(action)) $('actions').replaceChildren(button('查询状态',() => submit('status',approval)))
  } finally {
    if (!poll && ticket === serial) lock(false)
  }
}

$('back').onclick = () => {
  clearTimeout(timer)
  serial++
  active = null
  $('draft').hidden = false
  $('receipt').hidden = true
  message('')
  updateDraft()
  $('goal').focus()
}
$('draft').oninput = updateDraft
$('draft').onsubmit = event => {
  event.preventDefault()
  try { submit('preview',undefined,draft()) }
  catch (e) { message(e.message); $('notice').scrollIntoView({block:'nearest'}) }
}
$('add').onclick = stepRow
$('refresh').onclick = () => historyList().catch(() => message('无法刷新记录，请核对登录状态。'))
stepRow()
updateDraft()
async function init() {
  try {
    const response = await fetch('./api/status',{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(8000)})
    if (!response.ok) throw Error()
    const info = await response.json()
    project = info.lab ?? 'maoe'
    if (typeof project !== 'string' || !/^[a-z][a-z0-9_-]{1,60}$/.test(project) || !Array.isArray(info.profiles)) throw Error()
    $('project').textContent = (info.lab ? '项目 · ' : '主控 · ')+project
    available = info.engineering === true && info.linked === true
    ready = Object.keys(names).every(id => info.profiles.some(p => p?.id === id && p.ready === true))
    $('connection').textContent = !available ? '当前窗口未关联工程交付' :
      ready ? 'Kimi Code 与 Codex 已就绪' : '需要 Kimi Code 和 Codex 均已登录才能执行'
    $('connection').dataset.ready = String(available && ready)
    if (!available) {
      $('history').replaceChildren(el('p','请从已关联主控账号的项目窗口进入。'))
      return
    }
    lock(false)
    await historyList().catch(() => message('暂时无法读取本项目记录。'))
    const target = new URLSearchParams(location.hash.slice(1))
    if (target.has('order') || target.has('feedback')) {
      if (target.get('project') !== project) return message('该反馈属于其他窗口。请从对应项目进入。')
      const key = target.get('feedback')
      if (validApproval(target.get('order'))) return submit('status',target.get('order'))
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(key))
        return message('反馈编号无效，请返回项目接入重新选择。')
      $('limits').open = true
      $('feedback').value = key
      message('已关联反馈 '+key.slice(0,8)+'，未带入正文。请填写可复现的步骤、预期结果和文件范围。预览后仍需单独授权。')
    }
  } catch {
    $('connection').textContent = '无法核对当前项目'
    $('history').replaceChildren(el('p','请登录 DeepSeek Harness 后刷新。'))
  }
}
init()
