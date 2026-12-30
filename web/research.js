'use strict'
const $=s=>document.querySelector(s)
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
const names={deepseek:'DeepSeek',kimi:'Kimi',codex:'Codex'}
const phases={blind:'独立判断',challenge:'交叉质疑',synthesis:'综合建议',follow:'回复'}
const states={running:'讨论中',cancelled:'已停止',interrupted:'已中断',complete:'已完成',review:'有待核对',partial:'部分未完成',timeout:'已超时'}
const failure={BUSY:'另一项任务正在运行，请稍后再试。',STALE:'确认已过期，请重新核对。',CHANGED:'讨论已有更新，请刷新后再试。',INPUT:'请检查输入，新需求不超过 14,500 字节，追问不超过 4,500 字节。',MISSING:'没有找到这场讨论。',ROUTES:'所选模型尚未就绪，请检查登录。',STORAGE:'本机读写或资料收集失败，请刷新查看记录。',OFFLINE:'请重新启动已更新的 MAOE。',LOGIN:'请从启动器打开 DeepSeek Harness 并完成本机登录。'}
const fmt=t=>new Date(t).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
const displayTitle=s=>esc(s.replace(/[，,]中文可以理解为(.+?)[。.]?$/,' · $1'))
const glyph=id=>'<span class="monogram '+id+'">'+names[id][0]+'</span>'
const dialog=$('#drawer'), field=$('#message'),submit=$('#submit'),person=$('#person')
let room=null,tab='all',ticket=null,timer,profiles=[],pending=false,view=0,focusPost=null
const current=()=>room?.rounds.at(-1)
const active=()=>current()?.status==='running'
const rows=()=>room.rounds.flatMap(x=>x.rows)
const previousCalls=()=>room.rounds.flatMap(x=>(x.attempts||[]).flatMap(a=>a.rows))
const tokens=list=>list.reduce((v,x)=>v+(x.input||0)+(x.output||0),0)
function notice(text='',err=false){
  $('#notice').textContent=text
  $('#notice').className=err?'err':''
}
async function api(action,payload={}){
  const res=await fetch('api/research',{method:'POST',headers:{'Content-Type':'application/json','X-MAOE-Request':'research'},body:JSON.stringify({action,...payload}),redirect:'error'})
  if([401,403].includes(res.status))throw Error('LOGIN')
  const json=await res.json()
  if(!res.ok)throw Error(json.error)
  return json
}
function problem(e){
  notice(failure[e.message]||'暂时无法连接。重新打开讨论查看状态，避免重复付费。',true)
}
function overlay(title,html){
  $('#heading').textContent=title
  $('#panel').innerHTML=html
  if(!dialog.open)dialog.showModal()
  dialog.scrollTop=0
}
function updateInput(){
  const busy=pending||active()
  field.disabled=submit.disabled=person.disabled=busy||Boolean(room&&!current())
  $('#new').disabled=$('#history').disabled=pending
  person.hidden=!room
  field.placeholder=room?'补充经历、纠正判断，或继续追问…':'粘贴原始需求，仓库和审查文档的完整路径各占一行'
  submit.textContent=pending?'处理中…':active()?'讨论中':room?'核对追问':'查找材料'
  $('#cost').textContent=room?'高推理 · '+(person.value==='all'?3:1)+' 次':'先读材料，确认后调用模型'
}
function modelList(ps){
  return ps.map(p=>'<div class="model">'+glyph(p.id)+'<b>'+names[p.id]+'</b><small>'+esc(p.model)+' · '+(p.ready?'高推理':'未就绪')+'</small></div>').join('')
}
function landing(){
  return '<div class="welcome"><div class="lead">DeepSeek Harness　/　MAOE</div><h1>想一起想清楚什么？</h1><p>把想法连同资料路径一起发来。MAOE 会只读检查获准的仓库和报告，按公开主题查找研究与产品。你可以先看原文节选，再决定是否发给三方。</p>'+modelList(profiles)+'<details><summary>资料范围与隐私</summary>支持本机允许列表中的 Git 仓库根和 Markdown 报告。每条路径单独一行。只读已提交文本，不读未提交改动或执行项目脚本。联网检索仅发送预设的公开主题，提取英文摘要和指定官网节选。请核对脱敏结果。讨论以明文存放在本机，Kimi CLI 的输入对有权限的同机进程可能可见。</details></div>'
}
function source(s){
  const web=s.kind==='web'
  const link=web&&/^https:\/\//i.test(s.url)?'<a href="'+esc(s.url)+'" rel="noreferrer noopener" target="_blank">打开原始页面 ↗</a>':''
  return '<aside id="s-'+esc(s.key)+'"><h4><span class="tag">'+s.key+'</span>'+esc(s.title)+'</h4><small>'+esc(s.locator)+'</small>'+(web?'<p>':'<pre>')+esc(s.excerpt)+(web?'</p>':'</pre>')+link+'</aside>'
}
function evidence(m){
  return '<div class="hint">'+m.notices.map(esc).join('<br>')+'</div><h3>本机与公开资料 · '+m.sources.length+'</h3>'+m.sources.map(source).join('')
}
function handoff(r){
  const parts=r.text.split(/\n\s*\n/).filter(s=>s.trim())
  const options=parts.map((s,i)=>'<option value="'+i+'">'+esc(s.replace(/^[#* ]+/,'').slice(0,43))+'</option>').join('')
  overlay('带入自动交付','<p>保留这次讨论。方案确定后，常规交付使用低推理或关闭思考。你还可以在下一页修改目标，确认前不会调用模型。</p>'+
    '<div class="handoff"><label>从第 '+r.seq+' 条选择段落<select id="part"><option value="">选择一段加入目标</option>'+options+'</select></label>'+
    '<textarea rows="7" aria-label="交付目标" id="goal" placeholder="选择上面的段落，或直接写下你采纳的方案"></textarea>'+
    '<small id="size"></small></div><button class="primary" id="handoff">带入交付草稿</button>')
  const box=$('#goal')
  const validate=()=>{
    const size=box.value.trim().length
    $('#size').textContent=size.toLocaleString()+' / 2,400 · 交付目标长度'+(size>2400?'，请缩减后再带入':'')
    $('#handoff').disabled=!size||size>2400
  }
  $('#part').onchange=e=>{
    if(e.target.value==='')return
    box.value=[box.value,parts[Number(e.target.value)]].filter(Boolean).join('\n\n')
    e.target.value=''
    validate()
  }
  box.oninput=validate
  if(r.text.length<=2400)box.value=r.text
  validate()
}
function body(text,cited){
  // Only escaped text and known citation ids. Never render model HTML or links.
  return esc(text).replace(/^(#{1,5}) +(.+)$/gm,'<h3>$2</h3>')
    .replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>')
    .replace(/(?<!&)#(\d+)\b/g,(s,n)=>rows().some(r=>r.seq===+n)?'<button data-jump="'+n+'">'+s+'</button>':s)
    .replace(/\[([SW]\d+)\]/g,(s,n)=>cited.includes(n)?'<button data-source="'+n+'">'+n+'</button>':s)
}
function targetLink(r){
  if(!r.target)return ''
  const target=rows().find(x=>x.seq===r.target.seq&&x.id===r.target.id)
  const normalize=s=>s.normalize('NFKC').replace(/[\s\p{P}\p{S}]+/gu,'')
  const original=normalize(target?.text||'')
  const match=Array.from((r.text||'').matchAll(/[“「"]([^”」"\n]{6,180})[”」"]/g),x=>x[1])
    .find(q=>normalize(q).length>=6&&original.includes(normalize(q)))
  const note=!r.text?'':match?'短引已匹配对方原文（忽略标点和空白）':'短引未自动匹配，请点开对方发言核对'
  return '<p class="target">回应 <button class="cite" data-jump="'+r.target.seq+'">#'+r.target.seq+' '+names[r.target.id]+'</button> '+note+'</p>'
}
function reply(r){
  const reads=r.reads.map(n=>'#'+n+(r.shortened.includes(n)?' 节选':'')).join('、')||'独立上下文'
  const status=r.state==='waiting'?'正在思考…':r.state==='failed'?'调用未完成 · '+esc(r.code):phases[r.phase]
  const warns=r.warnings.map(m=>'<div class="warn">'+esc(m)+'</div>').join('')
  return '<article id="post-'+r.seq+'"><div class="author">'+glyph(r.id)+'<b>'+names[r.id]+'</b><small>#'+r.seq+'　'+status+'</small><span class="grow"></span>'+(r.text?'<button class="soft" data-ask="'+r.seq+'">追问此条</button>':'')+'</div>'+warns+
    targetLink(r)+
    (r.text?'<div class="prose">'+body(r.text,r.cited)+'</div><div class="line end"><button data-ask="'+r.seq+'">追问此条</button><button data-transfer="'+r.seq+'">带入自动交付 →</button></div>':'')+
    '<details><summary>查看依据和用量 · '+r.cited.length+' 条引用</summary>'+(r.runtime?'<p>'+esc(r.runtime)+'　'+(r.tools||[]).map(t=>esc(t.name)+' · '+esc(t.file)+(t.ok?' ✓':' ×')).join('，')+'</p>':'')+'<p>已读发言　'+reads+'</p><p>请求　'+esc(r.model)+' · '+esc(r.effort)+'<br>通道返回型号　'+esc(r.responseModel||'未单独提供')+'<br>输入 '+(r.input??'未知')+'　输出 '+(r.output??'未知')+' tokens　'+(r.ms?(r.ms/1000).toFixed(1)+' 秒':'')+'</p><p>可见材料　'+r.evidence.map(k=>'<button class="cite" data-source="'+k+'">'+k+'</button>').join(' ')+'</p></details></article>'
}
function roundHtml(r){
  const display=r.rows.filter(x=>tab==='all'||(tab==='ideas'&&['synthesis','follow'].includes(x.phase))||(tab==='debate'&&x.phase==='challenge'))
  if(!display.length&&tab!=='all')return ''
  return (r.transfer?'<div class="request"><small>第 '+r.index+' 轮 · 据此创作</small>\n'+esc(r.question)+'</div>':r.follow?'<div class="request"><small>第 '+r.index+' 轮 · 你的追问</small>\n'+esc(r.question)+'</div>':'')+
    (r.attempts||[]).map(a=>'<details><summary>上次中断 · '+a.rows.length+' 条未完成</summary>'+a.rows.map(x=>esc(names[x.id])+' · '+esc(x.code||'状态未知')+' · '+(x.input&&x.output?tokens([x])+' tokens':'用量未知')).join('<br>')+'</details>').join('')+
    (!['complete','running'].includes(r.status)?'<div class="warn">第 '+r.index+' 轮 · '+states[r.status]+'。'+(r.status==='review'?'请核对发言中的提示。':'请检查全部发言。系统不会自动重发，已发送请求可能计费。')+'</div>':'')+
    display.map(reply).join('')
}
function page(){
  if(!room)return landing()
  if(!current())return '<h1>尚未开始</h1><p>请回到原生聊天卡片核对材料并确认。</p>'
  const list=rows(),last=current(),count=room.sources.filter(s=>s.kind==='web').length
  const progress=active()?'<div class="progress">'+Array.from({length:last.limit},(_,i)=>'<i class="'+(last.rows[i]?.state||'')+'"></i>').join('')+'</div><div class="line"><small>本轮已返回 '+last.rows.filter(x=>x.state!=='waiting').length+' / '+last.limit+' · 可关闭网页，需保持服务运行</small><div class="grow"></div><button id="stop">停止后续调用</button></div>':''
  const billed=[...list,...previousCalls()]
  const totals=tokens(billed).toLocaleString('zh-CN')+' tokens'+(billed.some(r=>!r.input||!r.output)?'（部分未知）':'')
  const retry=['partial','interrupted','timeout','cancelled'].includes(last.status)?'<button id="resume" class="primary">从中断处继续</button>':''
  const navigation=[['ideas','综合与追问'],['all','全部发言 '+list.length],['debate','交叉质疑'],['sources','资料 '+room.sources.length]]
  return '<div class="line"><span class="lead">'+states[last.status]+'</span><small>· '+fmt(room.started)+' · '+room.rounds.length+' 轮 · '+totals+'</small></div><h1>'+displayTitle(room.title)+'</h1><div class="line"><button id="origin">原始需求</button><button data-tab="sources">本机 '+(room.sources.length-count)+' · 联网 '+count+'</button><span class="grow"></span><button id="export">导出讨论</button><button id="more">管理</button></div>'+progress+
    retry+'<nav class="tabs">'+navigation.map(([key,label])=>'<button data-tab="'+key+'" class="'+(tab===key?'active':'')+'">'+label+'</button>').join('')+'<span class="grow"></span><button id="jump">定位</button></nav>'+
    (tab==='sources'?evidence(room):room.rounds.map(roundHtml).join('')||'<p class="hint">此阶段还没有发言。打开全部发言查看进度。</p>')
}
function render(reset=false){
  const reader=$('#reader')
  const before=reader.scrollTop
  const keep=[...document.querySelectorAll('article details[open]')].map(el=>el.closest('article').id)
  $('#content').innerHTML=page()
  for(const id of keep){const el=$('#'+id+' details');if(el)el.open=true}
  reader.scrollTop=reset?0:before
  document.title=(room?room.title:'研究与讨论')+' · MAOE'
  updateInput()
}
async function load(id,reset=true){
  const v=++view
  clearTimeout(timer)
  const result=id?await api('get',{id}):null
  if(v!==view)return
  const old=room?.updated
  room=result
  if(reset){
    field.value=''
    focusPost=null
    $('#quote').hidden=true
    person.value='all'
    tab=room&&!active()&&rows().some(r=>r.text&&r.phase==='synthesis')&&['complete','review'].includes(current().status)?'ideas':'all'
    history.replaceState(null,'',location.pathname+(id?'#'+id:'#new'))
    notice()
  }
  if(reset||room?.updated!==old)render(reset)
  if(active())timer=setTimeout(()=>load(room.id,false).catch(problem),1800)
  else if(!reset)notice('本轮已结束，发言和材料已保存在本机。')
}
async function historyMenu(){
  const {rooms,drafts=[]}=await api('list')
  const posted=rooms.map(r=>'<button class="entry" data-id="'+esc(r.id)+'"><b>'+displayTitle(r.title)+'</b><small>'+fmt(r.updated)+' · '+r.rounds+' 轮 · '+states[r.status]+'</small></button>').join('')
  const unsent=drafts.map(r=>'<div class="line"><a target="_top" href="/#maoe-'+encodeURIComponent(r.id)+'">'+displayTitle(r.title)+'</a><small>'+fmt(r.updated)+'</small><button data-remove="'+esc(r.id)+'">删除草稿</button></div>').join('')
  overlay('历史讨论',(posted||'<p>还没有讨论。</p>')+(unsent?'<h3>原生聊天草稿 · 未发送</h3>'+unsent:''))
}
function preview(p){
  ticket=p.ticket
  const warn=p.profiles.some(x=>!x.ready)
  const info=p.resume?'只补发未完成的部分，保留已经返回的回答。上次请求可能产生费用。':p.follow?'将发送追问、原需求、已选来源和近期对话节选。单方回答也可能在后续对话中对其他参与者可见。本轮不重新检索。':'先独立判断，再定向质疑，最后由 Codex 汇总。模型会获得以下脱敏节选及前序意见。'
  overlay('核对送审内容','<p>'+info+'</p><div class="request">'+esc(p.question)+'</div>'+modelList(p.profiles)+
    (p.abandons?'<p class="warn">继续追问会保留已有发言，但上一轮将不能再补发。要完成上一轮，请先关闭此窗口并选「从中断处继续」。</p>':'')+
    (p.context?'<details><summary>核对上下文和前序发言节选</summary><pre>'+esc(p.context)+'</pre></details>':'')+
    '<p class="warn">最多 '+p.limit+' 次任务派发，工具交互可能额外计费或占用订阅额度。费用以各平台账单为准。'+(p.follow?'':'请展开资料检查是否包含私人信息。')+'</p>'+
    (p.material?'<details><summary>核对 '+p.material.sources.length+' 条资料和读取范围</summary>'+evidence(p.material)+'</details><p class="hint">'+p.material.notices.map(esc).join('<br>')+'</p>':'')+
    '<button class="primary" id="confirm" '+(warn?'disabled':'')+'>'+(warn?'有通道未就绪':'确认发送 · '+p.limit+' 次以内')+'</button>')
}
async function attempt(fn){
  if(pending)return
  pending=true
  updateInput()
  try{await fn()}catch(e){problem(e)}finally{pending=false;updateInput()}
}
$('#composer').onsubmit=e=>{
  e.preventDefault()
  if(active()||!field.value.trim())return
  attempt(async()=>{
    notice(room?'正在核对本轮上下文…':'正在只读检查项目，检索公开资料…')
    const more=room?{id:room.id,version:room.rounds.length,person:person.value,focus:focusPost}:{}
    const p=await api('preview',{text:field.value,...more})
    notice()
    preview(p)
  })
}
person.onchange=updateInput
document.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b)return
  const d=b.dataset
  try{
    if(d.id){dialog.close();await load(d.id);return}
    if(d.remove){
      if(confirm('永久删除这份未发送的草稿和材料？')){
        await api('delete',{id:d.remove,draftOnly:true})
        await historyMenu()
      }
      return
    }
    if(d.transfer){handoff(rows().find(x=>x.seq===+d.transfer));return}
    if(d.jump){
      if(dialog.open)dialog.close()
      tab='all';render(true)
      $('#post-'+d.jump)?.scrollIntoView({block:'start'})
      return
    }
    if(d.tab){tab=d.tab;render(true);return}
    if(d.source){
      const s=room?.sources.find(x=>x.key===d.source)
      if(s)overlay('引用原文',source(s))
      return
    }
    if(d.ask){
      const r=rows().find(x=>x.seq===+d.ask)
      if(active())return notice('当前讨论结束后即可追问。')
      person.value=r.id
      focusPost=r.seq
      $('#quote').innerHTML='追问 #'+r.seq+' · '+names[r.id]+'<button type="button" id="unquote" aria-label="取消引用">×</button>'
      $('#quote').hidden=false
      field.focus();updateInput();return
    }
    switch(b.id){
      case 'handoff':{
        const goal=$('#goal').value.trim()
        if(!goal||goal.length>2400)return
        sessionStorage.setItem('maoe.handoff.v1',JSON.stringify({text:goal,at:Date.now()}))
        window.top.location.assign(new URL('./#delivery',location.href).href)
        break
      }
      case 'unquote':focusPost=null;$('#quote').hidden=true;break
      case 'history':await historyMenu();break
      case 'jump':
        overlay('定位发言',rows().map(r=>'<button class="entry" data-jump="'+r.seq+'"><b>#'+r.seq+'　'+names[r.id]+' · '+phases[r.phase]+'</b><small>'+esc(r.text?.slice(0,80)||r.code||'等待回复')+'</small></button>').join(''))
        break
      case 'resume':await attempt(async()=>preview(await api('preview',{id:room.id,version:room.rounds.length,resume:true})));break
      case 'new':await load(null);field.focus();break
      case 'origin':overlay('原始需求 · 路径已脱敏','<div class="request">'+esc(room.query)+'</div>');break
      case 'close':dialog.close();break
      case 'confirm':
        b.disabled=true;dialog.close()
        await attempt(async()=>{
          const data=await api('start',{ticket})
          ticket=null
          await load(data.id)
          if(room.rounds.length>1)$('#reader').scrollTop=$('#reader').scrollHeight
        });break
      case 'export':{
        const a=document.createElement('a')
        const url=URL.createObjectURL(new Blob([JSON.stringify(room,null,2)],{type:'application/json'}))
        a.download='maoe-'+room.id+'.json';a.href=url;a.click()
        setTimeout(()=>URL.revokeObjectURL(url),1500)
        notice('导出包含原文节选和发言，请妥善保管。');break
      }
      case 'stop':await api('stop',{id:room.id});notice('已请求停止，已发出的调用可能计费。');break
      case 'more':overlay('管理本机记录','<p>本机保存明文材料及讨论。删除后不能恢复，也不会撤回已发给模型的内容。</p><button id="delete" class="warn" '+(active()?'disabled':'')+'>永久删除本场讨论</button>');break
      case 'delete':await api('delete',{id:room.id});dialog.close();await load(null);break
    }
  }catch(err){problem(err)}
})
async function init(){
  const info=await api('list')
  profiles=info.profiles
  const hash=location.hash.slice(1)
  await load(hash==='new'?null:hash||info.rooms[0]?.id)
}
init().catch(problem)
