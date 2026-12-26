'use strict'
const byId=id=>document.getElementById(id)
const el=(tag,text,cls)=>{
  const n=document.createElement(tag)
  if(text!==undefined)n.textContent=text
  if(cls)n.className=cls
  return n
}
let projects=[],serial=0
const selected=()=>location.hash.slice(1)
const detail=byId('detail')
const validId=id=>typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)
async function modelBar(){
  const title=byId('modelTitle'),profiles=byId('profiles'),note=byId('modelNote')
  try{
    const response=await fetch('./api/status',{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(6000)})
    if(!response.ok)throw Error()
    const info=await response.json()
    if(!Array.isArray(info.profiles)||(info.lab!==undefined&&!validId(info.lab)))throw Error()
    const local=!!info.lab,offline=local&&info.models!==true
    byId('scope').textContent=local?'项目副本':'主控窗口'
    title.textContent=!local?(info.linked===true?'主控窗口 · 已关联账号':'主控窗口 · 独立配置'):
      offline?'项目副本 · 离线模式':info.linked===true?'项目副本 · 已关联主控账号':'项目副本 · 独立账号模式'
    if(offline){
      note.textContent='此窗口未启用模型和配音。可以查看项目版本、交接说明和反馈。'
      return info
    }
    const providers=['deepseek','kimi','codex'].map(id=>info.profiles.find(p=>p?.id===id))
    function item(name,state,description,on){
      const cell=el('div'),label=el('strong',name)
      label.append(el('span',state,on?'configured':''))
      cell.append(label,el('small',description))
      profiles.append(cell)
    }
    for(const p of providers){
      if(!p)continue
      const ready=p.ready===true
      item(p.name||p.id,ready?'已配置':'未就绪',[p.model,p.via].filter(Boolean).join(' · '),ready)
    }
    const voice=info.speech===true,configured=voice&&info.speechConfigured===true
    item('配音',!voice?'未启用':configured?'已配置':'待配置',
      info.media===true?'方舟多媒体审核已启用':'方舟多媒体审核未启用',configured)
    profiles.hidden=false
    function link(label,href){
      const a=el('a',label)
      a.href=href
      byId('services').append(a)
    }
    if(info.engineering===true&&info.linked===true)link('工程交付','./engineer.html')
    if(info.research===true)link('研究与讨论','./research.html#new')
    if(info.council===true&&providers.every(p=>p?.ready===true))link('三方会审','./#council')
    if(voice)link('配音台','./speech.html')
    note.textContent='已配置仅表示已登录或已设置凭据。未验证余额、调用结果或推理质量。'+
      (local?'':'这里的入口在主控窗口打开，项目协作请在对应副本中进行。')
    return info
  }catch{
    title.textContent='无法核对本窗口的模型配置'
    byId('services').replaceChildren()
    profiles.hidden=true
    note.textContent='请检查 Harness 登录状态后刷新。仍可查看已加载的项目资料。'
    return null
  }
}
const host=modelBar()
const errors={SENSITIVE:'请移除凭据、路径、外部链接或过长编号。',STALE:'版本已变更，请刷新项目后再记录。',
  BUSY:'这个项目正在保存，请稍后再试。',PARKED:'项目已暂停登记。',INPUT:'请检查输入。'}
async function request(body){
  const response=await fetch('./api/intake',{method:'POST',headers:{'Content-Type':'application/json',
    'X-MAOE-Request':'intake'},body:JSON.stringify(body),redirect:'error',cache:'no-store'})
  const data=await response.json()
  if(!response.ok)throw Error(errors[data.error]||'无法读取，请核对本机登记和登录状态。')
  return data
}
function menu(){
  const list=byId('groups')
  list.replaceChildren()
  const filter=byId('filter').value.trim().toLowerCase()
  const groups=new Map()
  for(const p of projects){
    if(!(p.name+' '+p.group).toLowerCase().includes(filter))continue
    if(!groups.has(p.group))groups.set(p.group,[])
    groups.get(p.group).push(p)
  }
  for(const [group,items] of [...groups].sort((a,b)=>b[1].length-a[1].length)){
    const box=el('details')
    box.open=true
    box.append(el('summary',group+'  ·  '+items.length))
    for(const p of items){
      const a=el('a',p.name)
      a.href='#'+p.id
      if(p.id===selected())a.setAttribute('aria-current','page')
      a.append(el('small',p.origin))
      box.append(a)
    }
    list.append(box)
  }
  if(!groups.size)list.append(el('p',projects.length?'未找到匹配的项目。':'暂无登记。'))
}
function picker(form,label,id,values){
  const l=el('label',label),s=el('select')
  l.htmlFor=s.id=id
  for(const [k,v] of Object.entries(values))s.add(new Option(v,k))
  form.append(l,s)
  return s
}
function followUp(p,row,li,engine){
  const receipt=p.receipts?.[row.key]
  const status={running:'已派单',interrupted:'已中断',stopped:'已停止',check_usage:'待核对用量',
    failed:'执行失败',needs_review:'待终验',accepted:'复检通过 · 已关闭',unavailable:'回执不可用'}
  if(receipt){
    const evidence=Number.isInteger(receipt.calls)?
      ' · 调用 '+receipt.calls+' 次 · 测试 '+receipt.tests+' 轮 · 返工 '+receipt.repairs+' 次 · 复核 '+receipt.reviews+' 轮':''
    li.append(el('p',(status[receipt.status]||'待核对')+evidence))
    if(receipt.usageIncomplete||receipt.status==='check_usage'){
      const countText=Number.isSafeInteger(receipt.incompleteCalls)?receipt.incompleteCalls+' 次':'部分'
      li.append(el('p',countText+'调用的用量待核对。已保留占用，请勿重复派单。'))
    }
  }
  if(engine&&p.id!=='maoe')return
  if(p.id!=='maoe'&&p.tool?.mode!=='local')return
  const link=(title,key,value)=>{
    const a=el('a',title)
    a.href='./engineer.html#'+new URLSearchParams({project:p.id,[key]:value})
    li.append(a,document.createTextNode('  '))
  }
  if(receipt?.approval)link('查看工单与复检记录','order',receipt.approval)
  if(!receipt||!receipt.usageIncomplete&&['failed','stopped'].includes(receipt.status))
    link(receipt?'拟定新工单':'起草工程单','feedback',row.key)
}
function feedback(p,epoch){
  const form=el('form'),box=el('details')
  form.append(box)
  box.append(el('summary','记录本项目的体验问题'))
  const topic=picker(box,'遇到了什么','topic',p.questions)
  const to=picker(box,'记录去向','to',p.channel)
  const label=el('label','操作、预期和实际结果（仅本项目可见）')
  const note=el('textarea')
  note.required=true
  note.id=label.htmlFor='note'
  note.rows=3
  note.maxLength=360
  note.placeholder='用一句话描述，勿粘贴私密内容、链接或凭据。'
  const save=el('button','保存记录','primary'),message=el('span')
  message.id='feedback'
  message.setAttribute('role','status')
  const row=el('div',undefined,'row')
  row.append(save,message)
  box.append(label,note,el('p','引擎只收到分类、编号和时间。记录不会触发改码或模型调用。'),row)
  form.addEventListener('submit',async e=>{
    e.preventDefault()
    if(epoch!==serial||selected()!==p.id||save.disabled)return
    save.disabled=true
    try{
      const result=await request({action:'report',id:p.id,version:p.version,topic:topic.value,
        to:to.value,note:note.value.trim().replace(/\s+/g,' ')})
      if(epoch===serial&&selected()===p.id)await show('记录已保存 · '+result.key.slice(0,8))
    }catch(err){message.textContent=err.message;save.disabled=false}
  })
  return form
}
function copyButton(p,epoch,label,source,success){
  const button=el('button',label,'primary')
  button.addEventListener('click',async()=>{
    if(selected()!==p.id||epoch!==serial)return
    try{await navigator.clipboard.writeText(source.textContent);button.textContent=success}
    catch{
      if(epoch!==serial||selected()!==p.id)return
      window.getSelection().selectAllChildren(source)
      button.textContent='已选中，请手动复制'
    }
  })
  return button
}
function startup(p,epoch){
  const box=el('div',undefined,'startup')
  if(p.id==='maoe')box.append(el('p','这是 MAOE 主控项目，无需另开副本。'))
  else if(p.tool?.mode==='local')box.append(el('p','你已在此项目的独立窗口中，记录与其他项目分开保存。'))
  else if(p.tool?.mode==='none')box.append(el('p','尚未创建项目副本。请先在主控关联项目。'))
  else if(p.tool?.mode!=='bound'||!validId(p.id))box.append(el('p','暂时无法确认副本绑定，请在主控核对项目登记。'))
  else if(p.tool.linked!==true)box.append(el('p','副本已登记，尚未确认关联主控账号。'))
  else host.then(info=>{
    if(epoch!==serial||selected()!==p.id)return
    if(!info||info.lab){
      box.append(el('p','请从主控窗口核对项目后启动副本。'))
      return
    }
    const command=el('code','python3 -IB "$HOME/MAOE/tools/lab.py" run '+p.id)
    const row=el('div',undefined,'row')
    row.append(command,copyButton(p,epoch,'复制启动命令',command,'已复制，请在终端运行'))
    box.append(el('strong','已关联主控账号 · 启动项目副本'),row,
      el('p','在终端运行以上命令，或双击 ~/.maoe-labs/'+p.id+'/启动.command。复制不会启动服务。'))
  })
  return box
}
function draw(p,epoch,notice){
  const heading=el('div',undefined,'project-heading')
  heading.append(el('h2',p.name),el('span',p.origin,'tag'))
  detail.replaceChildren(heading,el('p',p.focus))
  if(notice)detail.append(el('p',notice,'tag'))
  if(!p.ready)detail.append(el('p',p.changed?'已登记文件发生变化，请先核对版本。':'目录已移动或不可用。请先重新核对登记。','warning'))
  const facts=el('div',undefined,'facts')
  facts.append(el('b','结构版本 '+p.version.slice(0,12)+'　·　'+p.count+' 份索引文件'),
    el('p','基线登记于 '+new Date(p.checked).toLocaleString('zh-CN')+'。接入时不运行产品测试。'),
    el('p',p.areas.join('　/　')))
  detail.append(startup(p,epoch))
  if(p.tool?.mode==='bound')facts.append(el('p','工具基线 '+(p.tool.base||'').slice(0,10)+' · '+
    (p.tool.aligned?'副本索引已对齐':'请核对副本索引')))
  if(p.previous)facts.append(el('p','上一版 '+p.previous.slice(0,12)))
  if(p.skipped.large||p.skipped.linked)facts.append(el('p','已略过大文件 '+p.skipped.large+'，链接 '+p.skipped.linked+'。'))
  detail.append(facts,el('h3','项目边界'),el('p',p.rules),
    el('p','项目研究、修改与维护会核对主控登记和 GitHub 写权限。浏览、停止和查看记录无需联网。'))
  if(p.ready){
    const prompt=el('p',p.prompt,'note')
    const row=el('div',undefined,'row'),copy=copyButton(p,epoch,'复制交接说明',prompt,'已复制，请自行打开新窗口')
    row.append(copy,el('p','只复制，不开窗。'))
    detail.append(el('h3','接到独立窗口'),prompt,row)
  }
  if(p.inbox.length){
    const ul=el('ul')
    for(const r of p.inbox){
      const li=el('li',p.questions[r.topic]+' · '+r.key.slice(0,8)+' · '+r.at.slice(0,10))
      li.append(el('br'))
      followUp(p,r,li,true)
      ul.append(li)
    }
    detail.append(el('h3','引擎待复核与回执'),el('p','只带入匿名编号。请先用合成样例确定复现条件，再核准范围和预算。刷新可查看最新回执。'),ul)
  }
  if(p.issues.length){
    const ul=el('ul')
    for(const r of p.issues){
      const li=el('li',r.note)
      li.append(el('p',p.questions[r.topic]+' · '+p.channel[r.to]+' · '+r.key.slice(0,8)+' · 版本 '+r.version.slice(0,8)))
      if(r.to!=='engine'||p.id!=='maoe')followUp(p,r,li,r.to==='engine')
      ul.append(li)
    }
    detail.append(el('h3','本项目反馈'),ul)
  }
  if(p.tests.length){
    const ul=el('ul')
    for(const t of p.tests){
      const scope=t.version!==p.version||!p.ready?'历史结构':t.git==='current'?'当前结构':
        t.git==='changed'?'历史记录 · Git 基线已变化':'历史记录 · Git 基线未核实'
      ul.append(el('li',scope+' · '+t.version.slice(0,10)+' · '+t.stage+' · '+
        (t.valid?t.result:'证据缺失或变动，待核对')+' · '+t.at.slice(0,10)))
    }
    detail.append(el('h3','独立窗口提交的测试记录'),el('p','核对报告、登记版本和 Git 基线。历史记录不能证明当前版本通过。'),ul)
  }
  if(p.ready)detail.append(feedback(p,epoch))
}
async function show(notice){
  const epoch=++serial
  const id=selected()
  document.title='MAOE · 项目接入'
  menu()
  detail.replaceChildren()
  if(!id){
    detail.append(el('h2',projects.length?'从一个项目开始':'还没有接入项目'),
      el('p',projects.length?'左侧选定项目后，这里只显示该项目的交接资料。':'在本机登记目录后刷新此页。'),
      el('h3','接入范围'),el('p','每个项目有独立的目录、规则、结构版本和反馈。每张兴趣卡单独登记。'),
      el('h3','开始下一轮'),el('p','复制交接说明，粘贴到你自己开的新窗口。具体任务和开发权限由你在新窗口给出。'))
    return
  }
  if(!projects.some(p=>p.id===id)){detail.append(el('p','该项目未登记或已停用。','warning'));return}
  detail.append(el('p','正在核对本机项目…'))
  try{
    const p=await request({action:'open',id})
    if(epoch!==serial||id!==p.id||selected()!==id)return
    document.title=p.name+' · MAOE'
    draw(p,epoch,notice)
  }catch(e){if(epoch===serial)detail.replaceChildren(el('p',e.message,'warning'))}
}
byId('filter').addEventListener('input',menu)
window.addEventListener('hashchange',()=>show())
request({action:'catalog'}).then(data=>{
  projects=data.projects
  if(data.unavailable){
    byId('error').hidden=false
    byId('error').textContent=data.unavailable+' 个项目的登记损坏，已暂停读取。其他项目可继续查看。'
  }
  byId('total').textContent=new Set(projects.map(p=>p.group)).size+' 组 · '+projects.length+' 项'
  return show()
}).catch(()=>{detail.textContent='目录暂不可用。请从独立版 DeepSeek Harness 的项目调度重新进入。'})
