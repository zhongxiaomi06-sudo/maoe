'use strict'
// Drafts and knowledge stay in this browser until submission. A run is kept by
// DSH under opaque per-workspace and per-project IDs rather than the tab.
const deliveryTypes={auto:'自动判断',document:'Markdown 文档',app:'离线记录工具',code:'JS 纯函数与测试'}
const deliveryStates={running:'后台处理中',blocked:'需要核对',complete:'已交付',cancelled:'已停止'}
const deliveryExamples=[
  '我想把每周读过的论文整理成可复用的笔记，先给我一份容易坚持的阅读模板。',
  '做一个实习投递记录工具，记录公司、职位、投递日期、面试阶段和下一步。',
  '写一个 JavaScript 函数 solve(input)，输入为数组，返回其中正整数的个数。不转换字符串或布尔值，空数组返回 0。'
]
const deliveryIssues={
  ...problem,OFFLINE:'交付服务未连接。请使用「启动 MAOE.command」打开。',
  DEPENDENCY:'项目缺少隔离验证器依赖，请按交付文档安装后重试。',
  STORAGE:'本机交付记录读写失败，请保留页面并检查存储。',USAGE:'有调用未取得完整用量，已停止继续派发。请核对账单。',
  INPUT:'请核对目标、材料长度和提交范围。',SENSITIVE:'材料可能含有密钥，请先移除敏感内容。',
  ROUTES:'可用渠道不足，无法满足当前任务的独立分工。请检查登录状态。',STALE:'预览已过期或用过，请重新核对。',
  BUSY:'还有一轮会审或交付在运行。完成后可继续。',VERIFY:'本地验证未通过，未发布未通过的文件。',
  LIMIT:'已达调用、用量或输出限制。',UNCERTAIN:'之前的调用中断，费用未知，已阻止自动重发。',
  CHANGED:'服务或技能版本已变，原授权未重放。',MISSING:'找不到记录，请刷新项目。',
  INVALID_CASES:'测试样例格式不合格，开发未启动。',CONTEXT:'输入和阶段材料过长，已停止。',
  TIMEOUT:'超过执行时限，未继续调用。',SKILL:'技能未加载，任务已停止。'
}
let deliveryData=null,deliveryRun=null,deliveryTimer,deliveryEpoch=0,deliveryGoal='',deliveryFault='',deliverySending=false,priorFile=''
function dispatchScope(){
  if(!state.space||!p.deliveryId){
    state.space??=crypto.randomUUID()
    p.deliveryId??=crypto.randomUUID()
    if(!save())throw Error('STORAGE')
  }
  return {space:state.space,project:p.deliveryId}
}
async function deliveryAPI(action,args={},scope=dispatchScope()){
  const r=await fetch('./api/delivery',{method:'POST',headers:{'Content-Type':'application/json','X-MAOE-Request':'delivery'},
    body:JSON.stringify({...scope,action,...args}),signal:AbortSignal.timeout(12000),redirect:'error'})
  const obj=await r.json()
  if(!r.ok)throw Error(obj.error)
  return obj
}
function deliveryError(e){return deliveryIssues[e.message]||'连接中断。请先查看交付记录，确认是否已经发送。'}
function endDeliveryView(){
  clearTimeout(deliveryTimer);deliveryEpoch++;deliveryRun=null;deliveryData=null
  deliveryGoal='';priorFile='';deliveryFault=''
}
async function loadDelivery(id,first=false){
  clearTimeout(deliveryTimer)
  const tag=++deliveryEpoch
  if(tab!=='delivery'||!status.delivery)return
  try{
    const scope=dispatchScope()
    const info=await deliveryAPI('list',{},scope)
    if(tag!==deliveryEpoch)return
    if(first&&id===undefined)id=info.runs[0]?.id
    const run=id?await deliveryAPI('get',{id},scope):null
    if(tag!==deliveryEpoch)return
    deliveryData=info;deliveryRun=run;deliveryFault=''
    paper(first);thread()
    if(run?.status==='running')deliveryTimer=setTimeout(()=>loadDelivery(run.id),1600)
  }catch(e){
    if(tag!==deliveryEpoch)return
    deliveryFault=deliveryError(e);paper();thread()
  }
}
function displayUsage(log){
  const attempts=log.filter(x=>x.route)
  const unknown=attempts.some(x=>x.input==null||x.output==null)
  const count=attempts.reduce((n,x)=>n+(x.input??0)+(x.output??0),0)
  return attempts.length+' 次派发 · '+(count?count.toLocaleString()+' token':'暂无计量')+(unknown?'，部分用量未知':'')
}
function deliverySteps(plan,log=[]){
  return plan.pipeline.map((s,i)=>{
    const row=log.find(x=>x.skill===s.skill&&x.optional===s.optional)
    const label=row?({working:'进行中',done:'完成',failed:'失败',uncertain:'待核实'})[row.state]:s.optional?'仅失败时':''
    return `<div class="stepLine"><span class="stepNo">${i+1}</span><div><b>${esc(s.label)}</b>
      <small>${s.route?esc(s.route.name)+' · '+esc(s.route.via):'本机执行 · 不调用模型'}</small></div><small>${label}</small></div>`
  }).join('')
}
function deliverySide(){
  const d=deliveryRun
  if(!status.delivery)return '<p>等待本机 DeepSeek Harness 交付服务。</p>'
  const routes=deliveryData?.profiles||[]
  const latest=deliveryData?.runs||[]
  return `<div class="deliveryRail">
    ${d?`<h3>${d.status==='running'?'系统正在处理':'这次怎样分工'}</h3>${deliverySteps(d.plan,d.log)}
    <p class="tiny">${displayUsage(d.log)}<br>金额以各平台账单为准</p>`:
    `<h3>可用的模型入口</h3>${routes.map(r=>`<div class="access">${markProvider(r.id)}<span>${esc(r.name)}<small>${esc(r.via)}</small></span><small>${r.ready?'已配置':'未就绪'}</small></div>`).join('')}
    <p class="tiny">按任务、历史验收和反馈选择入口。确认前可以查看请求型号和选择理由。</p>`}
    <div class="railHeading"><h3>本项目的交付</h3>${btn('ship:refresh','刷新','', 'link')}</div>
    ${latest.map(r=>btn('ship:view-'+r.id,`<span>${esc(C.clip(r.title,38))}<small>${stamp(r.started)} · ${deliveryStates[r.status]}</small></span>`,'file-clock','option'+(d?.id===r.id?' selectedRun':''))).join('')||'<p class="tiny">第一次交付完成后，文件和验收记录会留在这里。</p>'}
    <div class="railHeading"><h3>派发经验</h3></div>
    <p class="tiny">本空间累计 ${deliveryData?.samples||0} 次可参考的派发。跨项目只用执行统计，不传递正文。</p>
    ${deliveryData?.samples?btn('ship:forget','清除派发经验','','link'):''}
    </div>`
}
function deliveryPage(){
  if(!status.delivery)return `<h1>自动交付</h1><p class="explain">${status.host==='file'?'正在检查本机服务。文件版请通过启动脚本进入。':deliveryIssues.OFFLINE}</p>`
  const d=deliveryRun
  const title=`<div class="meetingTitle"><h1>自动交付</h1>${d?btn('ship:new','新任务','plus','line'):btn('tab:notes','知识库','book-open','link')}</div>`
  if(deliveryFault)return title+`<p class="notice warn">${esc(deliveryFault)}</p>${btn('ship:refresh','查找记录','history','line')}`
  if(!deliveryData)return title+'<p class="explain">正在找回项目记录…</p>'
  if(d)return title+deliveryOutcome(d)
  const seed=deliveryGoal||(!p.demo?C.clip(here()[p.selected]?.text||'',2398):'')||''
  const choices=deliveryContext(seed)
  return title+`<p class="explain">给出一个目标，系统会选择执行者和验收方式。先看方案，再决定是否调用。</p>
    <div class="deliveryBox">
    <label for="deliveryGoal">这次想拿到什么？</label>
    <textarea id="deliveryGoal" rows="5" placeholder="哪怕只有一句模糊的想法，也可以从这里开始。" maxlength="2400">${esc(seed)}</textarea>
    <div class="workOptions"><select id="deliveryType" aria-label="交付类型">${Object.entries(deliveryTypes).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
      ${btn('ship:preview','查看方案','arrow-right','primary')}</div>
    </div>
    <div class="checkline"><label><input type="checkbox" id="reviewExtra"> 增加独立复核</label>
    <label><input type="checkbox" id="repairExtra" checked> 代码未通过时允许修复一次</label></div>
    <details class="contextList" ${priorFile?'open':''}><summary>选用项目材料与经验（可选）</summary>
      <p class="tiny">只发送选中的节选，合计最多 2,700 字。已批准的个人经验按相关性排列。</p>
      <div id="materials">${choices}</div>
      ${btn('tab:notes','管理资料和经验','library','link')}</details>
    <div class="sampleTasks"><p class="tiny">点一下试填，看看会如何安排</p>
    ${deliveryExamples.map((v,i)=>btn('ship:example-'+i,`<span>${['一页文档','离线小工具','独立函数'][i]}<small>${esc(v)}</small></span>`,['file-text','boxes','code-xml'][i],'option')).join('')}</div>
    <p class="tiny">暂不改写已有代码仓库或上线服务。目标超出支持范围时，可先交付实现方案。</p>`
}
// Refresh suggestions as the goal changes. Never reset selected handoffs.
document.addEventListener('input',event=>{
  if(event.target.id!=='deliveryGoal'||priorFile)return
  const panel=$('#materials')
  if(panel&&!panel.querySelector('.attachDelivery:checked')){
    panel.innerHTML=deliveryContext(event.target.value.trim())
  }
})
function deliveryContext(seed){
  const choices=[
    ...(priorFile?[{name:'上一版成果',body:priorFile}]:[]),
    ...here().filter(s=>s.text!==seed&&!s.text.startsWith('待明确')).map(s=>({name:'正文 · '+s.title,body:s.text})),
    ...p.notes.map(s=>({name:'资料 · '+s.name,body:s.body})),
    ...knowledgeMatches(seed).map(s=>({name:'经验 · '+s.name,body:s.body}))
  ]
  return choices.map((x,i)=>{
    const cap=priorFile&&i===0?2400:800
    return `<label><input type="checkbox" class="attachDelivery" ${priorFile&&i===0?'checked':''}><span><b>${esc(x.name)}</b>${x.body.length>cap?'（节选）':''}<small>${esc(x.body.slice(0,cap))}</small></span></label>`
  }).join('')||'<p>暂无资料。</p>'
}
function deliveryOutcome(d){
  const active=d.status==='running',good=d.status==='complete'
  const files=d.work.files||[]
  const msg={code:'样例通过只说明覆盖的输入正确。可用自己的边界值再测一次。',document:'请检查文中的事实和约束，尤其是尚未确定的内容。',app:'下载 index.html 后在浏览器中打开。试录一条记录，刷新检查是否保留。'}[d.request.kind]
  return `<div class="metaLine"><b>${deliveryStates[d.status]} · ${esc(d.plan.title)}</b><small>${stamp(d.started)}</small></div>
  <p class="subject">${esc(d.request.goal)}</p>
  ${active?`<div class="notice"><span>${esc(d.log.at(-1)?.label||'正在启动')} · 可以关掉此页，请保留本机服务。</span>${btn('ship:stop','停止','','link')}</div><div class="loadingBar"></div>`:''}
  ${d.code?`<div class="notice warn">${esc(deliveryIssues[d.code]||d.code)}</div>`:''}
  ${d.work.report?`<div class="notice ${d.work.retry?'warn':''}">${I('badge-check')}${esc(d.work.report)}</div>`:''}
  ${files.length?`<div class="actions">${files.map((file,i)=>btn('ship:file-'+i,esc(file.name),'download',i===0?'primary':'line')).join('')}</div>
  <pre class="fileView">${esc(files[d.request.kind==='app'?1:0].content)}</pre>
  <p class="explain">${msg}</p>`:''}
  ${d.work.review?`<h3>独立复核</h3><p class="subject">${esc(d.work.review)}</p>`:''}
  ${good?`<div class="actions">${d.request.kind==='document'?btn('ship:adopt','采纳为交付稿','check','line'):d.request.kind==='code'?btn('ship:check','本机复验','badge-check','line'):''}${btn('ship:iterate','继续打磨','pencil','line')}${btn('ship:remember','提炼经验','bookmark','link')}</div>
  <div class="workFeedback">这版能用吗？ ${btn('ship:up','能用','check',d.feedback==='up'?'primary':'line')} ${btn('ship:down','还要改','pencil',d.feedback==='down'?'primary':'line')}</div>`:''}
  <div class="receipt">${displayUsage(d.log)} · ${((d.updated-d.started)/1000).toFixed(1)} 秒 · DSH ${esc(d.jobId)}${d.resumed?' · 已从检查点恢复':''}</div>
  <details class="deliveryTrace"><summary>分工、用量与验收证据</summary>
    ${d.request.context?`<p>${esc(d.request.context)}</p>`:''}
    ${d.log.map(x=>`<div class="entry"><b>${esc(x.label)} · ${esc(x.route?.name||'本机')}</b><small>${esc(x.skill)} / ${esc(x.skillVersion)}</small>
    ${x.route?`<p class="tiny">${esc(x.route.why)}<br>${esc(x.route.via)} · 请求 ${esc(x.route.model)} · ${x.responseModel?'客户端记录 '+esc(x.responseModel):'无独立响应型号'}<br>${x.input??'未知'} 输入 / ${x.output??'未知'} 输出 · ${x.ms??'未知'} ms<br>${x.childId?'子会话 '+esc(x.childId):'独立请求 · 未记录子会话'}</p>`:''}
    <p>${esc(x.text||deliveryIssues[x.code]||'等待回执')}</p></div>`).join('')}
    <small>运行编号 ${esc(d.id)}</small></details>
  ${!active?`<div class="actions">${btn('ship:record','下载记录（含原文）','download','link')}${btn('ship:delete','删除本次记录','','link')}</div>`:''}`
}
async function previewDelivery(){
  if(deliverySending||!save())return
  const goal=$('#deliveryGoal').value.trim()
  if(!goal)return $('#deliveryGoal').focus()
  const context=Array.from(document.querySelectorAll('.attachDelivery:checked')).map(el=>{
    const row=el.nextElementSibling
    return row.querySelector('b').textContent+'\n'+row.querySelector('small').textContent
  }).join('\n\n')
  if(context.length>2700)return toast('已选材料超过 2,700 字，请减少材料。')
  const input={goal,context,kind:$('#deliveryType').value,review:$('#reviewExtra').checked,repair:$('#repairExtra').checked}
  const epoch=deliveryEpoch
  const preview=await deliveryAPI('preview',{input})
  if(epoch!==deliveryEpoch||tab!=='delivery')return
  const {ticket,plan,reuse}=preview
  dialog('确认交付范围',`<h3>${esc(plan.title)}</h3>
  ${reuse?`<div class="notice">相同要求已有成果 · ${stamp(reuse.started)}${btn('ship:reuse-'+reuse.id,'直接取回，免调用','history','link')}</div>`:''}
  <div class="notice warn">最多派发 ${plan.limit} 次 · 可能计费或消耗订阅额度</div>
  <div class="subject">${esc(goal)}${context?'\n\n'+esc(context):''}</div>
  ${deliverySteps(plan)}
  <details><summary>为什么选这些模型</summary>${plan.pipeline.filter(s=>s.route).map(s=>`<p>${esc(s.label)} · ${esc(s.route.model)}<br>${esc(s.route.why)}</p>`).join('')}</details>
  <p class="consent">上面的目标和材料将交给列出的云端服务。实现方会看到测试输入，修复方还会看到失败信息，复核方收到生成稿。Kimi 运行时命令行参数可能对本机有权限的进程可见。原文、产物和反馈在本机明文留存。</p>
  <div class="notice warn">限时 ${preview.minutes} 分钟。累计用量达到 ${preview.cutoff.toLocaleString()} token 后停止后续派发。单次仍可能超出，费用以各平台账单为准。</div>
  <div class="modalFoot">${btn('close','返回修改','','line')}${btn('ship:start',reuse?'重新生成并计费':'确认并开始','arrow-right','primary')}</div>`,true)
  const button=modal.querySelector('[data-do="ship:start"]')
  button.onclick=async ev=>{
    ev.stopPropagation()
    if(deliverySending||epoch!==deliveryEpoch||!save())return
    deliverySending=true;button.disabled=true
    try{
      const result=await deliveryAPI('start',{ticket})
      if(epoch!==deliveryEpoch)return
      modal.close();deliveryGoal='';priorFile=''
      await loadDelivery(result.id,true)
    }catch(e){if(epoch===deliveryEpoch){modal.close();toast(deliveryError(e));await loadDelivery(undefined,true)}}
    finally{deliverySending=false}
  }
}
function saveFile(file){
  const url=URL.createObjectURL(new Blob([file.content],{type:'application/octet-stream'}))
  const a=document.createElement('a')
  a.href=url;a.download=file.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),5000)
}
async function shipAction(arg){
  const [cmd,...parts]=arg.split('-'),value=parts.join('-'),d=deliveryRun
  const id=d?.id
  const tag=deliveryEpoch
  if(cmd==='reuse'){modal.close();return loadDelivery(value,true)}
  if(cmd==='view'){phonePanel='';layout();return loadDelivery(value,true)}
  if(cmd==='refresh')return loadDelivery(undefined,true)
  if(cmd==='preview')return previewDelivery()
  if(cmd==='example'){
    const text=deliveryExamples[Number(value)]
    $('#deliveryGoal').value=text;$('#deliveryType').value='auto';priorFile=''
    $('#materials').innerHTML=deliveryContext(text)
    $('#deliveryGoal').focus();return
  }
  if(cmd==='new'||cmd==='iterate'){
    clearTimeout(deliveryTimer);deliveryEpoch++
    deliveryGoal=cmd==='iterate'?d.request.goal+'\n本次调整：':''
    priorFile=cmd==='iterate'?d.work.files[d.request.kind==='app'?1:0].content:''
    deliveryRun=null;phonePanel='';render(true)
    if(priorFile)$('#deliveryType').value=d.request.kind
    $('#deliveryGoal')?.focus()
    return
  }
  if(cmd==='remember')return knowledgePropose({name:'交付复盘',body:d.work.review||d.work.report||'',source:p.name+' · '+stamp(d.started)+' · '+d.id.slice(0,8)})
  if(cmd==='adopt'){
    if(p.pending)return diff()
    const doc=here().map(x=>({...x}))
    doc[3]={title:'交付稿',text:d.work.files[0].content}
    try{
      p.pending={...C.propose(p,doc,'自动交付 · 文稿','从已交付文稿中选用。'),warning:'核对事实、引用和可外发范围。'}
    }catch{return toast('内容一致或超过当前文稿长度限制。')}
    if(!save()){p.pending=null;return}
    activate('doc');return diff()
  }
  if(cmd==='check'){
    askForm('用自己的样例复验',[['tests','2 至 8 个不同的 JSON 样例',JSON.stringify(d.work.cases,null,2),8000,10]],async({tests})=>{
      const scope=dispatchScope()
      dialog('本机复验','<p>正在隔离环境运行…</p>')
      const loading=modal.querySelector('.inside')
      try{
        const result=await deliveryAPI('check',{id,cases:tests},scope)
        if(loading.isConnected&&modal.open)dialog('本机复验',`<p>${esc(result.report)}</p><p>仅检查本轮输入，没有调用云端或修改已有验收记录。</p>`)
      }catch(e){
        if(loading.isConnected&&modal.open)dialog('本机复验',`<p>${e.message==='INPUT'?'请检查 JSON 和样例格式，每项只含 input、expected。':esc(deliveryError(e))}</p>`)
      }
    },'本机验证','<p class="tiny">不会交给模型。原验收记录不变。</p>')
    return
  }
  if(cmd==='file')return saveFile(d.work.files[Number(value)])
  if(cmd==='record')return saveFile({name:'delivery-'+id+'.json',content:JSON.stringify(d,null,2)})
  if(cmd==='delete'||cmd==='forget'){
    const action=cmd==='forget'?'清除本空间派发经验':'删除这次交付'
    return dialog(action,`<p>${cmd==='forget'?'停止将目前所有项目的旧交付用于排序，清除相关好评和差评。保留文件与原始回执。':'将从本机服务移除本轮的文件、输入、派发记录和反馈。已发出的内容无法撤回。'}</p>
    <div class="modalFoot">${btn('close','取消','','line')}${btn('ship:confirm-'+cmd,'确认'+action,'','primary')}</div>`)
  }
  if(cmd==='confirm'){
    await deliveryAPI(value,{id})
    if(tag!==deliveryEpoch)return
    modal.close();return loadDelivery(undefined,true)
  }
  if(cmd==='stop')await deliveryAPI('stop',{id})
  if(cmd==='up'||cmd==='down')await deliveryAPI('feedback',{id,feedback:d.feedback===cmd?null:cmd})
  if(tag===deliveryEpoch)await loadDelivery(id)
}
