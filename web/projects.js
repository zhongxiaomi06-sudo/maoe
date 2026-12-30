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
  if(p.tool){
    const messages={
      local:'本窗口只绑定这个项目。调试 MAOE 请使用本项目的工具副本。',
      none:'尚未绑定工具副本。在主仓执行 python3 -B tools/lab.py create '+p.id,
      unknown:'副本登记需要核对，请先在主仓检查绑定。',
      bound:'工具基线 '+(p.tool.base||'').slice(0,10)+' · '+(p.tool.aligned?'副本索引已对齐':'请核对副本索引')+
        '。在主仓启动 python3 -B tools/lab.py run '+p.id
    }
    if(messages[p.tool.mode])facts.append(el('p',messages[p.tool.mode]))
  }
  if(p.previous)facts.append(el('p','上一版 '+p.previous.slice(0,12)))
  if(p.skipped.large||p.skipped.linked)facts.append(el('p','已略过大文件 '+p.skipped.large+'，链接 '+p.skipped.linked+'。'))
  detail.append(facts,el('h3','项目边界'),el('p',p.rules))
  if(p.ready){
    const prompt=el('p',p.prompt,'note')
    const row=el('div',undefined,'row'),copy=el('button','复制交接说明','primary')
    copy.addEventListener('click',async()=>{
      if(selected()!==p.id||epoch!==serial)return
      try{await navigator.clipboard.writeText(p.prompt);copy.textContent='已复制，请自行打开新窗口'}
      catch{const sel=window.getSelection();sel.selectAllChildren(prompt);copy.textContent='已选中，请手动复制'}
    })
    row.append(copy,el('p','只复制，不开窗。'))
    detail.append(el('h3','接到独立窗口'),prompt,row)
  }
  if(p.inbox.length){
    const ul=el('ul')
    for(const r of p.inbox)ul.append(el('li',p.questions[r.topic]+' · '+r.key.slice(0,8)+' · '+r.at.slice(0,10)))
    detail.append(el('h3','引擎待复核'),el('p','先用隔离样例复现。确认是通用问题后，再单独决定是否修改引擎。'),ul)
  }
  if(p.issues.length){
    const ul=el('ul')
    for(const r of p.issues){
      const li=el('li',r.note)
      li.append(el('p',p.questions[r.topic]+' · '+p.channel[r.to]+' · '+r.key.slice(0,8)+' · 版本 '+r.version.slice(0,8)))
      ul.append(li)
    }
    detail.append(el('h3','本项目反馈'),ul)
  }
  if(p.tests.length){
    const ul=el('ul')
    for(const t of p.tests){
      const scope=t.version===p.version&&p.ready?'当前结构':'历史结构'
      ul.append(el('li',scope+' · '+t.version.slice(0,10)+' · '+t.stage+' · '+
        (t.valid?t.result:'证据缺失或变动，待核对')+' · '+t.at.slice(0,10)))
    }
    detail.append(el('h3','独立窗口提交的测试记录'),el('p','仅核对报告文件是否变化，未代替独立验收。'),ul)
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
