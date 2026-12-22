
'use strict';
const $=s=>document.querySelector(s), I=window.icon, C=window.collab;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const key='maoe.workspace.3';
const seed=()=>({active:0,projects:[C.project('MAOE 个人空间','希望从一个模糊的想法开始，和 AI 反复打磨。换了模型，隔了几天，也能知道该从哪一步继续。',true)]});
let stored,saveState='本机已保存',locked=false;
function loadState(){
  try{
    stored=localStorage.getItem(key);
    if(!stored)return seed();
    const data=JSON.parse(stored);
    if(!data.projects[data.active]||data.projects.some(p=>!p.events?.length||!p.versions?.length||
        !p.versions.every(v=>[3,4].includes(v.doc.length)&&v.doc.every(s=>typeof s.text==='string'))||!p.notes))throw Error();
    return data;
  }catch{
    locked=true;saveState='存储不可用 · 仅此页面';return seed();
  }
}
let state=loadState(),p=state.projects[state.active];
let tab='doc',entry='auto',draft='',busy=null,status={host:'file',local:false},modelOff=false,focus=p.selected>0;
let toastTimer,collapsed=innerWidth<1090,studio=true,phonePanel='',flash=-1;
const modal=$('#modal'),small=()=>innerWidth<=800;
const here=()=>C.current(p), ver=()=>p.versions.length, live=()=>status.local&&!modelOff;
const stamp=n=>n?new Date(n).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'示例初稿';
const book=()=>p.demo?'产品构想':'项目构想';
const pages=()=>({doc:book(),delivery:'自动交付',council:'三方会审',tasks:'实施清单',notes:'资料与知识',versions:'版本历史',log:'决策记录'});
function toast(message){
  $('#toast').textContent=message;$('#toast').classList.add('show');clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),3600);
}
function save(){
  if(locked)return;
  try{
    if(localStorage.getItem(key)!==stored){
      locked=true;saveState='多窗口冲突 · 仅此页面';toast('其他页面已更新项目。请先导出这里的修改，再刷新。');return;
    }
    const s=JSON.stringify(state);
    localStorage.setItem(key,s);stored=s;saveState='本机已保存';return true;
  }catch{
    saveState='未保存 · 请导出';toast('浏览器无法保存，请先导出成果。');
  }
}
const btn=(action,text,ic,cls='',size=17)=>`<button type="button" class="${cls}" data-do="${esc(action)}">${ic?I(ic,size):''}${text}</button>`;
const tool=(action,ic,label,cls='')=>`<button type="button" class="tool ${cls}" data-do="${esc(action)}" aria-label="${label}" title="${label}">${I(ic)}</button>`;
function face(i=0){
  const [bg,fg,eyes]=[['#ffdcac','#a35e21','M8 12h1m5 0h1'],['#c8e3fb','#2e6194','M7 12q1-2 2 0m4 0q1-2 2 0'],['#d4d0f8','#585298','M7 12h2m4 0h2']][i%3];
  return `<svg class="face" aria-hidden="true" viewBox="0 0 24 24"><rect width="24" height="24" rx="12" fill="${bg}"/><path fill="${fg}" d="${['M4 16Q1 6 11 4Q20 2 20 16V22H5Z','M5 21V9Q6 2 12 6Q18 3 20 9V21Z','M4 19V8L6 4L11 7L18 4L20 12V20Z'][i%3]}"/><rect x="5" y="9" width="13" height="8" rx="4" fill="#fffef1"/><path d="${eyes}" stroke="${fg}" fill="none" stroke-linecap="round" stroke-width="1.7"/></svg>`;
}
function dialog(title,content,wide=false){
  modal.innerHTML=`<div class="modalTop"><h2 id="modal-title">${esc(title)}</h2>${tool('close','x','关闭')}</div><div class="inside">${content}</div>`;
  modal.classList.toggle('wide',wide);if(!modal.open)modal.showModal();
  modal.querySelector('[autofocus]')?.focus();
}
function layout(){
  $('#app').className=[collapsed?'narrow':'',studio?'':'quiet',phonePanel?'mobile-'+phonePanel:''].join(' ');
}
function renderNav(){
  const item=(name,ic,badge='')=>btn('tab:'+name,`<span>${pages()[name]}</span>${badge?`<small>${badge}</small>`:''}`,ic,'navitem '+(name===tab?'on':''),18);
  $('#nav').innerHTML=`<div class="brand"><img src="logo.svg" alt="">MAOE${tool('side','panel-left','收起项目栏')}</div>
    <div class="navMain">
    ${status.native?'<a href="/" class="navitem" style="text-decoration:none">← 返回 DeepSeek Harness</a>':''}
    ${status.research?'<a href="research.html" class="navitem" style="text-decoration:none">'+I('network',17)+' 研究与讨论</a>':''}
    ${status.speech?'<a href="speech.html" class="navitem" style="text-decoration:none">'+I('mic',17)+' 独立配音</a>':''}
    ${btn('new','新建项目','plus','new',18)}
    ${btn('search','搜索<kbd>⌘ K</kbd>','search','navitem search',18)}
    <div class="label">当前项目</div>
    ${btn('projects',`<span class="projIcon">${I('layers',17)}</span><b>${esc(p.name)}</b>${I('chevrons-up-down',16)}`,'','project')}
    <div class="tree">${item('doc','file-text',p.pending?'待定':'')}${item('delivery','boxes')}${item('council','network')}${btn('deliver',`<span>交付稿</span>${here()[3]?I('check',14):''}`,'feather','navitem',18)}${item('tasks','list-checks',p.tasks?`${p.tasks.items.filter(i=>i.done).length}/${p.tasks.items.length}`:'')}${item('notes','library',p.notes.length||'')}</div>
    <div class="label">项目记录</div>
    ${item('versions','history')}${item('log','git-branch')}
    </div>
    <div class="foot">${btn('settings','协作设置','settings-2','navitem')}${btn('help','使用指南','circle-help','navitem')}
    ${btn('privacy',`<span class="avatar">我</span><span><b>我的账户</b><small>${I('lock-keyhole',11)} 个人空间</small></span>${I('ellipsis')}`,'','account')}</div>`;
}
function renderBar(){
  $('#bar').innerHTML=`${tool('side','panel-left','打开项目栏','openNav')}
    ${btn('projects',esc(p.name),'folder','crumb',16)}${I('chevron-right',14)}
    <b>${pages()[tab]}</b><span class="grow"></span>
    <span class="saved ${saveState==='本机已保存'?'':'error'}">${I(saveState==='本机已保存'?'circle-check':'triangle-alert',14)}${saveState}</span>
    ${tool('tab:versions','history','查看版本历史','versionsBtn')}
    ${btn('export','导出','download','line compact',15)}${tool('studio','panel-right','打开 AI 协作','openStudio')}`;
}
function section(s,i){
  const active=p.selected===i && focus;
  const pending=p.pending?.doc[i].text!==s.text&&p.pending;
  return `<section id="part${i}" class="section ${active?'selected':''} ${pending?'changed':''} ${flash===i?'flash':''}">
    <div class="partHead"><button data-do="select:${i}"><h2>${esc(s.title)}</h2></button><div class="row">${tool('write:'+i,'pencil','编辑第'+(i+1)+'段')}${tool('ask:'+i,'message-circle','讨论第'+(i+1)+'段')}</div></div>
    <button class="textBlock" data-do="select:${i}">${esc(s.text)}</button>
    ${pending?`<div class="proposal"><strong>${I('git-compare',15)} 建议改为</strong><p>${esc(p.pending.doc[i].text)}</p>${btn('diff','对照修改','diff','line')}</div>`:''}
    </section>`;
}
function showDoc(){
  return `<div class="cover"><img src="landscape.svg" alt="群山与湖面上的一只帆船"></div>
    <div class="titleRow"><h1>${esc(p.demo?'MAOE 产品构想':p.name)}</h1>${btn('tab:versions',`v${ver()} ${I('chevron-down',12)}`,'','version')}</div>
    <div class="metadata">${btn('origin',p.demo?'产品设计':'项目文档','file-text','link',15)}<i></i>${btn('tab:log',p.pending?'建议待确认':ver()>1?'已采纳修改':'构思中','circle-dot','link phase',14)}<i></i>${btn('origin','原始想法','quote','link',15)}</div>
    ${p.pending?`<div class="notice">${I('git-compare')}有修改待确认，原文已保留。${btn('diff','去确认','', 'link')}</div>`:''}
    ${here().map(section).join('')}
    <div class="actions">${status.delivery?btn('tab:delivery','自动交付','boxes','primary'):''}${!p.demo&&ver()===1&&!p.pending?btn('draft','整理成完整初稿','wand-sparkles','line'):''}</div>
    ${ver()>1?`<div class="actions">${btn('composeDeliver',here()[3]?'再写一版交付稿':'撰写交付稿','feather','line')}${btn('tab:tasks','实施清单','list-checks','link')}</div>`:''}
    <div class="docFoot">${I('mouse-pointer-2',14)} 点击段落，让 AI 针对这一段协作</div>`;
}
function taskPage(){
  const t=p.tasks;
  return `<h1>实施清单</h1><p class="explain">把构想拆成具体行动。勾选表示你已亲自确认完成。</p>
    ${t?`<div class="notice ${t.version!==ver()?'warn':''}">基于 v${t.version}${t.version!==ver()?' · 正文已有变化，请重新核对':''}<span class="grow"></span>已完成 ${t.items.filter(x=>x.done).length} / ${t.items.length}</div>
    ${t.items.map((x,i)=>`<div class="task">${btn('tick:'+i,esc(x.text),x.done?'square-check':'square',x.done?'done':'')}${tool('item:'+i,'pencil','编辑任务 '+(i+1))}</div>`).join('')}`:''}
    <div class="actions">${btn('plan',t?'重新生成':'生成实施清单','list-checks','primary')}${btn('item','添加任务','plus','line')}</div>
    ${t?`<div class="actions">${btn('deliver','打开交付稿','feather','line')}${btn('tab:doc','回到正文继续打磨','arrow-left','link')}${btn('export','导出带清单的成果','download','link')}</div>`:''}`;
}
function notesPage(){
  return `<h1>资料与知识</h1><p class="explain">把当前项目的文字放在这里。本机模型只接收节选，不会读取其他项目。</p>
    <div class="actions">${btn('note','添加资料','plus','primary')}${btn('origin','原始想法','quote','line')}</div>
    ${p.notes.map((n,i)=>`<div class="entry">${btn('note:'+i,esc(n.name),'notebook-text','entryTitle')}<p>${esc(C.clip(n.body,130))}</p></div>`).join('')}
    ${p.demo?`<div class="entry"><h3>MAOE 已经能做什么？</h3><p>在仓库的离线替身实验中，90 次任务有 81 次执行完成，72 次答案正确。完成与正确需要分开确认。</p><p class="tiny">来自项目 docs/validation.md · 0.2 的存档，未测试云端模型</p></div>`:''}${knowledgePanel()}`;
}
function versionPage(){
  return `<h1>版本历史</h1><p class="explain">只有你采纳的修改才会形成新版本。恢复会保留后来的记录。</p>
    ${p.versions.map((v,i)=>`<div class="entry">${btn('version:'+i,`v${i+1}　${esc(v.label)} ${i===ver()-1?'<small>当前</small>':''}`,'file-clock','entryTitle')}<p>${esc(v.why)}</p><span class="tiny">${stamp(v.at)}</span></div>`).reverse().join('')}`;
}
function logPage(){
  return `<h1>决策记录</h1><p class="explain">回到每次对话的现场，查看当时的依据、未决问题和下一步。</p>
    ${p.events.map((e,i)=>`<div class="entry">${btn('event:'+i,esc(C.clip(e.prompt||e.body,70)),'message-circle','entryTitle')}<p>${esc(e.body)}</p><span class="tiny">v${e.version} · ${stamp(e.at)} · ${esc(e.mode)}</span></div>`).reverse().join('')}`;
}
function paper(reset=false){
  const box=$('#paper'),pos=box.scrollTop;
  box.innerHTML=`<article class="${tab}">${({doc:showDoc,delivery:deliveryPage,council:meetingPage,tasks:taskPage,notes:notesPage,versions:versionPage,log:logPage})[tab]()}</article>`;
  box.scrollTop=reset?0:pos;
}
function renderChatHeader(){
  if(tab==='delivery'){
    $('#chatbar').innerHTML=`<span class="spark">${I('workflow',19)}</span><h2>自动分工</h2><span class="grow"></span>${btn('settings','DeepSeek Harness','','link')}${tool('studio','panel-right','收起 AI 协作')}`;return
  }
  if(tab==='council'){
    $('#chatbar').innerHTML=`<span class="spark">${I('network',19)}</span><h2>三方协作</h2><span class="grow"></span>${btn('settings',status.host==='dsh'?'DeepSeek Harness':'离线','', 'link')}${tool('studio','panel-right','收起 AI 协作')}`;
    return;
  }
  $('#chatbar').innerHTML=`<span class="spark">${I('sparkles',18)}</span><h2>AI 协作</h2>${btn('settings','<i></i>'+(live()?'本机模型':'规则模式'),'','live')}
    <span class="grow"></span>${tool('transcript','messages-square','全部对话')}${tool('studio','panel-right','收起 AI 协作')}`;
}
function roles(e,n){
  if(e.council)return btn('record:'+n,'查看三方原话','network','link');
  if(!e.roles.length)return '';
  return btn('event:'+n,`<span class="stack">${e.roles.map((_,i)=>face(i)).join('')}</span>${e.roles.length} 个角色${e.mode.includes('规则')?' · 规则分析':' · 查看分工'}${I('chevron-right',14)}`,'','participants');
}
function message(e,n,active){
  return `<div class="turn">${e.prompt?`<div class="user">${esc(C.clip(e.prompt,300))}</div>`:''}
    <div class="agentName"><img src="logo.svg" alt="">MAOE <span>${esc(e.mode)}</span></div>
    <p class="answer">${esc(e.body)}</p>${roles(e,n)}
    <div class="proof"><div>${I('bookmark',14)}<b>依据</b>${btn('event:'+n,esc(e.basis),'','link')}</div>
    <div>${I('circle-dot',14)}<b>待确认</b><span>${esc(e.open)}</span></div></div>
    ${active?`<div class="next"><div class="nextLabel">${I('corner-down-right',15)}下一步 · ${esc(e.who)}来做</div>
      ${btn('next',esc(e.next)+I('arrow-right',16),'','forward')}</div>`:`<small class="tiny">当时的下一步 · ${esc(e.next)}</small>`}</div>`;
}
function thread(){
  renderChatHeader();
  if(tab==='delivery'){$('#thread').innerHTML=deliverySide();return}
  if(tab==='council'){$('#thread').innerHTML=meetingSide();return}
  const n=p.events.length-1,e=p.events[n];
  $('#thread').innerHTML=`${status.council&&!busy?meetingChip():''}${n?btn('transcript','查看之前的 '+n+' 轮记录','history','earlier',14):
    `<div class="context">${I('quote',16)}<div>${esc(C.clip(p.source,115))}</div></div>`}
    ${busy?`<div class="user">${esc(C.clip(busy.prompt,240))}</div><div class="processing">${I('loader')}<span>${esc(busy.step)}…</span>${btn('cancel','停止','','line')}</div><div class="tiny">${meetingActive?'正在调用三方。':'仅本机运行。'}完成前保留原文。</div>`:message(e,n,true)}`;
  $('#thread').scrollTop=0;
}
const modes={auto:'自动分工',discuss:'讨论想法',review:'独立审阅',edit:'改写段落'};
function compose(){
  if(tab==='delivery'){
    $('#compose').innerHTML=`<div class="meetingExit">${btn('tab:doc','回到正文','arrow-left','line')}${btn('tab:notes','资料与知识','book-open','link')}</div>`;return
  }
  if(tab==='council'){
    $('#compose').innerHTML=`<div class="meetingExit">${btn('tab:doc','回到正文','arrow-left','line')}${btn('records','会审记录','history','link')}</div>`;return
  }
  $('#compose').innerHTML=`${p.pending?`<div class="notice">${I('git-compare')}先处理这次改稿${btn('diff','对照修改','','link')}</div>`:''}
    <div class="composer">
    ${focus?btn('unfocus',I('text-select',13)+esc(here()[p.selected].title)+I('x',13),'','targetTag'):''}
    <textarea id="say" rows="2" maxlength="600" ${busy||p.pending?'disabled':''} aria-label="和 MAOE 对话" placeholder="${p.pending?'采纳或退回后继续…':entry==='edit'?'告诉我这段要怎么改…':'说说你的想法，或指出想改的地方…'}">${esc(draft)}</textarea>
    <div class="inputRow">${tool('attach','paperclip','添加项目资料')}${btn('modes',esc(modes[entry])+I('chevron-down',13),'','choose')}<span class="grow"></span>${tool('send','arrow-up','发送','send')}</div></div>
    <div class="fine">${live()?'Qwen 2.5 · 7B 在本机运行':'离线规则 · 未调用模型'}<i></i>${btn('settings','查看分工','','link')}</div>`;
}
function render(reset=false){
  layout();renderNav();renderBar();paper(reset);thread();compose();
}

function activate(name,highlight=-1){
  if(tab==='delivery'||name==='delivery')endDeliveryView()
  if(location.protocol==='http:'&&(['council','delivery'].includes(name)||['#council','#sample','#delivery'].includes(location.hash))) {
    history.replaceState(null,'',location.pathname+location.search+(name==='delivery'?'#delivery':name==='council'?'#council':''));
  }
  if(name==='council'){meetingIndex=listMeetings()[0]?.i??null;studio=true}
  if(name==='delivery')studio=true;
  tab=name;if(innerWidth<=1089)collapsed=true;phonePanel='';flash=highlight;modal.close();render(true);
  if(name==='delivery')loadDelivery(undefined,true)
}
function locate(i,chat=false){
  p.selected=i;focus=true;activate('doc');save();
  $('#part'+i).scrollIntoView({block:'center'});
  if(chat){studio=true;phonePanel='chat';layout();$('#say').focus()}
}
function eventData(e) {
  return `<p class="tiny">${stamp(e.at)} · v${e.version} · ${esc(e.mode)}</p><p>${esc(e.prompt||p.source)}</p><h3>这一轮</h3><p>${esc(e.body)}</p>
    ${e.roles.map((r,i)=>`<div class="role"><b>${face(i)}${esc(r.name)}</b><p>${esc(r.text)}</p></div>`).join('')}
    ${e.context?`<details><summary>本轮引用的项目上下文</summary><p>${esc(e.context)}</p></details>`:''}
    ${e.usage?.length?`<div class="notice">${e.usage.map(u=>esc(u.role)+'　'+u.tokens+' token · '+(u.ms/1000).toFixed(1)+' 秒').join('<br>')}</div>`:''}
    <h3>依据</h3>${btn('version:'+(e.version-1),esc(e.basis),'file-text','link')}
    <h3>待确认</h3><p>${esc(e.open)}</p><h3>当时的下一步</h3><p>${esc(e.who)} · ${esc(e.next)}</p>`;
}
function diffView(doc,original,proposal=false) {
  const removed=original.slice(doc.length).map(s=>`<div class="comparison"><h3>${esc(s.title)} · 此版没有这段</h3><p class="old">${esc(s.text)}</p><p>恢复后当前正文将移除这段，仍可从 v${ver()} 找回。</p></div>`).join('');
  return removed+doc.map((s,i)=>{
    const old=original[i]?.text||'（尚无交付稿）', changed=s.text!==old;
    if(!changed&&proposal)return '';
    return `<div class="comparison"><h3>${esc(s.title)}</h3>${changed?`<small>当前正文</small><p class="old">${esc(old)}</p>`:''}
      <small>${proposal?'建议修改':changed?'所选版本':'与当前相同'}</small><p class="${changed?'fresh':''}">${esc(s.text)}</p>
      ${proposal?btn('adjust:'+i,'自己改一下','pencil','link'):''}</div>`;
  }).join('');
}
function diff(){
  if(!p.pending)return toast('当前没有待确认的改稿。');
  dialog('对照修改',`<p>v${ver()} → v${ver()+1} · ${esc(p.pending.label)}</p>
    ${diffView(p.pending.doc,here(),true)}${p.pending.warning?`<h3>采纳前核对</h3><p>${esc(p.pending.warning)}</p>`:''}<div class="modalFoot">
    ${btn('reject','保留原文','undo-2','line')}${btn('accept','采纳修改','check','primary')}</div>`,true);
}
function pushEvent(r,label,mode='本机记录'){
  p.events.push({...r,at:Date.now(),prompt:label,version:ver(),idx:p.selected,mode});
}
function applyVersion(v,restored=false) {
  if((restored&&p.pending)||(!restored&&v.base!==ver()))return toast('请先处理当前版本的改稿。');
  let changed=v.doc.findIndex((s,i)=>s.text!==here()[i]?.text);
  if(changed===-1 && v.doc.length!==here().length)changed=0;
  if(changed===-1)return toast('内容与当前版本相同。');
  p.versions.push({doc:v.doc,label:v.label,why:v.why,at:Date.now()});
  p.pending=null;p.selected=changed;focus=true;flash=changed;
  if(changed===3)pushEvent(C.reply('交付稿已经存入 v'+ver()+'，可以在正文继续修改或直接带走。','v'+ver()+' · 交付稿','请核对事实、受众和对外使用范围。','下载交付稿','download:txt'),'采纳交付稿');
  else pushEvent(C.reply('v'+ver()+' 已采用。'+v.label+'，上一版仍可恢复。','v'+(ver()-1)+' → v'+ver(),p.tasks?'实施清单基于较早版本，需要重新核对。':'还需要把正文拆成具体行动。',p.tasks?'核对实施清单':'生成实施清单',p.tasks?'tasks':'plan',[],p.tasks?'你':'AI'),restored?'恢复历史版本':'采纳修改');
  const saved=save();activate('doc',changed);
  $('#part'+changed).scrollIntoView({block:'center'});toast(saved?'已保存 v'+ver()+' · '+v.label:'当前修改仅在此页，请在刷新前导出。');
}
function showProjects(){
  dialog('切换项目',state.projects.map((pr,i)=>btn('switch:'+i,`<span>${esc(pr.name)}</span><small>v${pr.versions.length}</small>${p===pr?I('check'):''}`,'folder','option')).join('')+
    `<div class="actions">${btn('new','新建项目','plus','primary')}</div>`);
}
function openSearch(){
  dialog('搜索当前项目',`<input id="query" autofocus placeholder="查找段落、历史版本、对话或资料" aria-label="搜索关键词"><div id="results"></div>`);
  const rows=[...here().map((s,i)=>['select:'+i,s.title,s.text]),
    ...p.notes.map((n,i)=>['note:'+i,n.name,n.body]),
    ...p.events.map((e,i)=>['event:'+i,'v'+e.version+' · 协作记录',[e.prompt,e.body,e.basis,e.open,e.next,...e.roles.map(r=>r.text)].join(' ')]).reverse(),
    ...p.versions.map((v,i)=>['version:'+i,'v'+(i+1)+' · '+v.label,v.doc.map(s=>s.text).join(' ')]).reverse(),
    ...(p.tasks?.items||[]).map((x,i)=>['item:'+i,'实施任务',x.text])];
  const search=()=>{
    const q=$('#query').value.trim().toLowerCase();
    $('#results').innerHTML=rows.filter(([,title,body])=>(title+body).toLowerCase().includes(q)).slice(0,60).map(([action,title,body])=>
      btn(action,`<span>${esc(title)}<small>${esc(C.clip(body.slice(Math.max(0,body.toLowerCase().indexOf(q)-12)),65))}</small></span>`,'search','option')).join('')||'<p>没有匹配的记录。</p>';
  };
  $('#query').oninput=search;search();
}
function showSettings(){
  const host=status.host==='dsh'?'DeepSeek Harness · '+status.version:status.host==='node'?'Node 本机服务':'本地文件';
  dialog('协作设置',`<h3>${esc(host)}</h3><p>${status.council?'会审向 DeepSeek、Kimi Code 与 Codex 分别派发独立请求。按轮确认后才会外发并可能消耗费用或订阅额度。':'当前未开启付费三方会审。'}</p>
    ${status.delivery?'<p>自动交付通过 DSH 的技能、后台任务和存储运行。任务开始前可以查看模型选择理由，完成后可以下载文件、复验或反馈。</p>':''}
    ${btn('toggle',`<span>本机 Qwen 2.5 · 7B<small>${status.local?'点此'+(live()?'切到离线规则':'启用本机推理'):'请用「启动 MAOE.command」打开'}</small></span>${live()?I('check'):''}`,'bot','option')}
    <h3>本地模式的工作分配</h3><p>讨论或规划只用一次本机推理。改稿会先交给独立会话审阅，再将意见给编辑，最后由程序对照数字。不同角色共用一个模型。只改文字也可以手动编辑。</p>
    <p>规则模式可以直接编辑、核对、导出，使用固定规则与模板。样例中的三个角色是独立规则检查。</p>
    <h3>本机调用记录</h3><p>${p.events.flatMap(e=>e.usage||[]).length} 次已记录调用 · ${p.events.flatMap(e=>e.usage||[]).reduce((a,u)=>a+u.tokens,0)} token。仅含成功返回用量的步骤，不含电费。停止的请求可能仍在本机计算。</p>
    ${btn('privacy','查看数据范围','lock','link')}`);
}
function askForm(title,fields,submit,label='确定',extra='') {
  dialog(title,`<form id="form">${fields.map(([name,desc,value,len,area],i)=>`<label>${esc(desc)}${area?`<textarea name="${name}" rows="${area}" maxlength="${len}" required ${!i?'autofocus':''}>${esc(value)}</textarea>`:`<input name="${name}" value="${esc(value)}" maxlength="${len}" required ${!i?'autofocus':''}>`}</label>`).join('')}
    ${extra}<div class="modalFoot">${btn('close','取消','','line')}<button type="submit" class="primary">${esc(label)}</button></div></form>`);
  $('#form').onsubmit=event=>{
    event.preventDefault();
    const values=Object.fromEntries(new FormData(event.target).entries());
    for(const field of fields){values[field[0]]=values[field[0]].trim();if(!values[field[0]])return;}
    modal.close();submit(values);
  }
}
function createProject(){
  askForm('新建项目',[['name','项目名称','',48],['source','先说说你的想法，零散一点也没关系','',900,5]],({name,source})=>{
    p=C.project(name,source);state.active=state.projects.push(p)-1;draft='';focus=false;entry='auto';save();activate('doc');
    studio=true;phonePanel='chat';layout();
  },'开始梳理','<p class="tiny">保存在当前浏览器。你可以先讨论，也可以直接让 AI 起草。</p>');
}
function noteForm(i){
  const n=p.notes[i];
  askForm(n?'修改参考资料':'添加参考资料',[['name','资料名称',n?.name||'',80],['body','粘贴文字，或导入 TXT、Markdown 文件',n?.body||'',20000,7]],value=>{
    if(n)p.notes[i]=value;else p.notes.push(value);
    save();render();toast('已保存到当前项目，后续推理会参考开头的节选。');
  },'保存资料',`<input aria-label="导入文件" type="file" id="file" accept=".txt,.md,text/plain,text/markdown">
    <p class="tiny">资料全文本机保存。每次推理最多使用全部资料的前 440 字，按份均分。请勿录入敏感信息。</p>${n?btn('remove:'+i,'移除此资料','','link'):''}`);
  $('#file').onchange=async e=>{
    const f=e.target.files[0];if(!f)return;
    const form=$('#form');
    try{
      const body=f.size<=80000?await f.text():'';
      if(!/\.(txt|md)$/i.test(f.name)||!body||body.length>20000)throw Error();
      form.elements.namedItem('name').value=f.name.slice(0,80);
      form.elements.namedItem('body').value=body;
    }catch{dialog('无法导入','<p>请使用不超过两万字的文本或 Markdown 文件。</p>')}
  };
}
function taskForm(i){
  const item=p.tasks?.items[i];
  askForm(item?'编辑任务':'添加任务',[['text','具体要做什么',item?.text||'',1500,4]],({text})=>{
    if(item){item.text=text;item.done=false;}
    else {p.tasks??={version:ver(),items:[]};p.tasks.items.push({text,done:false})}
    save();activate('tasks');
  },'保存任务',item?btn('deleteItem:'+i,'删除任务','','link'):'');
}
function download(type){
  const text=type==='txt'?here()[3].text:type==='html'?window.packProject(p):window.markdownProject(p);
  const url=URL.createObjectURL(new Blob([text],{type:type==='html'?'text/html;charset=utf-8':type==='txt'?'text/plain;charset=utf-8':'text/markdown;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=p.name.replace(/[\\/:*?"<>|]/g,'-')+'-v'+ver()+'.'+type;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);modal.close();
}
function goPlan(){
  if(p.pending)return diff();
  if(p.tasks?.items.length)return dialog('重新生成实施清单',`<p>成功后将替换现有 ${p.tasks.items.length} 项任务与勾选状态。要继续吗？</p><div class="modalFoot">${btn('close','取消','','line')}${btn('replan','确认重新生成','','primary')}</div>`);
  return execute('plan','按当前版本生成实施清单');
}
async function execute(kind,prompt,idx=p.selected){
  if(busy)return;
  if(p.pending)return diff();
  modal.close();studio=true;phonePanel='chat';layout();
  const controller=new AbortController();
  busy={controller,prompt,step:'准备协作'};thread();compose();
  try{
    const result=await C.run(p,kind,prompt,idx,live(),controller.signal,step=>{busy.step=step;thread()});
    if(controller.signal.aborted)return;
    p.events.push(result.event);
    if(result.tasks){p.tasks=result.tasks;tab='tasks';phonePanel=''}
    if(result.pending){p.pending=result.pending;tab='doc';phonePanel=''}
    if(draft.trim()===prompt)draft='';
  }catch(e){
    const stopped=controller.signal.aborted;
    pushEvent(C.reply(stopped?'已停止等待，原文没变。':'这轮没有完成，已保留原文。',book()+' · v'+ver(),
      stopped?'已发出的计算可能仍在本机结束。':C.clip(e.message,135),'返回输入框','compose'),prompt,'未交付');
    if(kind==='manual'){focus=true;p.selected=idx}
  }finally{
    busy=null;save();render();
    if(p.pending)diff();
    else if(tab==='tasks')$('#paper').scrollTop=0;
  }
}
function send(){
  const q=$('#say').value.trim();
  if(!q||busy)return;
  if(p.pending)return diff();
  let kind=entry;
  if(status.delivery&&kind==='auto'&&/^(请)?(自动交付|开始交付|帮我实现|帮我做一个|写一个函数)/.test(q)){
    activate('delivery');deliveryGoal=q;loadDelivery(null,true);return
  }
  if(status.council && (kind==='council'||(kind==='auto'&&/三方|多模型|交叉质疑|互相质疑|联合审阅|会审/i.test(q))))return prepareMeeting(q);
  if(kind==='auto'){
    if(/^(?:生成|列出|拆成)(?:一份)?(?:实施|任务|行动)清单[。！]?$/.test(q)){draft='';return goPlan()}
    kind=/改写|改成|改为|润色|缩短|精简|重写|删掉|写得|加上|扩写|补上/.test(q)?'edit':/审阅|找出问题|挑刺|漏洞|盲点|质疑|审核/.test(q)?'review':'discuss';
  }
  execute(kind,q);
}

function doAction(value) {
  const [cmd,arg]=value.split(':'),i=Number(arg),last=p.events.at(-1);
  if(busy&&!['close','cancel','studio','side','tab','version','event','help','transcript','settings','privacy','export','download'].includes(cmd)){
    toast('协作进行中，请先停止或等这一轮完成。');return;
  }
  if(cmd==='ship')return shipAction(arg).catch(e=>toast(deliveryError(e)))
  if(cmd==='knowledge')return knowledgeAction(arg)
  switch(cmd){
    case 'close':modal.close();break;
    case 'side':if(small())phonePanel=phonePanel==='nav'?'':'nav';else collapsed=!collapsed;layout();break;
    case 'studio':if(small())phonePanel=phonePanel==='chat'?'':'chat';else studio=!studio;layout();break;
    case 'tab':activate(arg);break;
    case 'meet':prepareMeeting();break;
    case 'records':meetingHistory();break;
    case 'record':case 'sample':
      activate('council');meetingIndex=cmd==='sample'?-1:i;
      if(cmd==='sample'&&location.protocol==='http:')history.replaceState(null,'','#sample');
      render(true);break;
    case 'downloadReview':downloadReview();break;
    case 'new':createProject();break;
    case 'projects':showProjects();break;
    case 'switch':state.active=i;p=state.projects[i];entry='auto';focus=p.selected>0;draft='';save();activate('doc');break;
    case 'search':openSearch();break;
    case 'origin':dialog('原始想法',`<p>${esc(p.source)}</p><p class="tiny">${p.demo?'由这次产品讨论整理的示例，可直接在上面修改。':'创建项目时保存的想法。'}</p>${btn('version:0','查看初稿','file-text','link')}`);break;
    case 'select':case 'ask':locate(i,cmd==='ask');break;
    case 'unfocus':focus=false;p.selected=0;save();render();break;
    case 'next':doAction(last.action);break;
    case 'example':execute('example','帮我补上一个可验证的使用场景',2);break;
    case 'deliver':if(here()[3]){locate(3);break}doAction('composeDeliver');break;
    case 'composeDeliver':{
      if(p.pending)return diff();
      const automatic=live();
      askForm(automatic?'撰写交付稿':'手动填写交付稿',
        [['text',automatic?'希望交付给谁？要写什么，保留哪些信息？':'交付正文',automatic?'':here()[3]?.text||'',automatic?450:3000,5]],
        ({text})=>execute(automatic?'deliver':'hand',text,here()[3]?3:0),automatic?'撰写并审阅':'对照修改',
        '<p class="tiny">'+(automatic?'以当前构想为依据，先撰写一份短文，再让独立会话核对。示例：给首次参加读书会的新同学写一份邀请。':'离线时可以手写正文。使用本机服务可让 AI 起草。')+'</p>');break;
    }
    case 'draft':execute('draft','根据已有想法整理一份完整初稿');break;
    case 'writePlan':doAction('write:1');break;
    case 'manual':doAction('write:'+p.selected);break;
    case 'review':execute('review','独立审阅这份构想，指出最重要的缺口');break;
    case 'revise':
      execute('edit','请参考刚才的讨论改写这段。'+C.clip(last.body,250),last.idx??p.selected);break;
    case 'compose':if(['delivery','council'].includes(tab))activate('doc');modal.close();studio=true;phonePanel='chat';layout();$('#say').focus();break;
    case 'diff':diff();break;
    case 'write':
      if(p.pending)return diff();
      askForm('编辑「'+here()[i].title+'」',[['text','这段的正文',here()[i].text,3000,7]],({text})=>execute('manual',text,i),'预览修改');break;
    case 'adjust':
      askForm('调整改稿',[['text','建议正文',p.pending.doc[i].text,3000,7]],({text})=>{
        p.pending.doc[i].text=text;
        if(p.pending.doc.every((s,k)=>s.text===here()[k]?.text))return doAction('reject');
        p.pending.why+=' · 人工调整';p.pending.warning='你已手动调整建议，之前的审阅仅适用于调整前的内容。';save();render();diff();
      },'更新对照');break;
    case 'accept':if(p.pending)applyVersion(p.pending);break;
    case 'reject':
      if(last.action==='diff')last.discarded=true;
      pushEvent(C.reply('保留了当前正文，没有生成新版本。',p.pending.label,'可以说明哪一点需要重做。','继续讨论','compose'),'退回改稿');
      p.pending=null;modal.close();save();render();break;
    case 'version':{
      const v=p.versions[i];
      dialog('v'+(i+1)+' · '+v.label,`<p>${esc(v.why)}</p>${diffView(v.doc,here())}
        <div class="modalFoot">${btn('close','关闭','','line')}${i<ver()-1?btn('restore:'+i,'恢复此版本','rotate-ccw','primary'):''}</div>`,true);break;
    }
    case 'restore':
      if(p.pending)return diff();
      applyVersion({...p.versions[i],label:'恢复 v'+(i+1),why:'保留 v'+ver()+' 的历史记录，重新采用 v'+(i+1)+' 正文。'},true);
      break;
    case 'note':case 'attach':
      if(!p.notes[i]&&p.notes.length>=10)return toast('本项目已有 10 份资料，请先移除一份。');
      noteForm(i);break;
    case 'remove':
      dialog('移除资料',`<p>将移除「${esc(p.notes[i].name)}」。历史正文与讨论会保留。</p><div class="modalFoot">${btn('close','取消','','line')}${btn('removeNow:'+i,'确认移除','','primary')}</div>`);break;
    case 'removeNow':p.notes.splice(i,1);save();activate('notes');break;
    case 'event':if(p.events[i].council)return doAction('record:'+i);dialog('协作详情',eventData(p.events[i]));break;
    case 'transcript':dialog('全部对话',p.events.map((e,n)=>message(e,n,false)).reverse().join('<hr>'),true);break;
    case 'tasks':activate('tasks');break;
    case 'plan':goPlan();break;
    case 'replan':execute('plan','按当前版本重新生成清单');break;
    case 'item':taskForm(i);break;
    case 'deleteItem':p.tasks.items.splice(i,1);save();activate('tasks');break;
    case 'tick':{
      const item=p.tasks.items[i];item.done=!item.done;save();render();break;
    }
    case 'send':send();break;
    case 'cancel':busy?.controller.abort();break;
    case 'modes':
      dialog('这次怎么协作',Object.entries(modes).map(([k,v],j)=>btn('set:'+k,`<span>${v}<small>${['根据措辞在讨论、审阅和改稿间选择','聊清楚想法，保留原文','独立找问题，不产生新版本','先审阅再改写，等你确认'][j]}</small></span>${entry===k?I('check'):''}`,['workflow','messages-square','scan-eye','pencil'][j],'option')).join('')+
        `${status.council?btn('meet','DeepSeek、Kimi、Codex 三方会审','network','option'):''}<h3>聚焦段落</h3>${here().map((s,k)=>btn('ask:'+k,esc(s.title)+(k===p.selected?I('check'):''),'file-text','option')).join('')}`);break;
    case 'set':entry=arg;focus=entry==='edit'||focus;modal.close();render();$('#say').focus();break;
    case 'settings':showSettings();break;
    case 'toggle':if(status.local){modelOff=!modelOff;render();showSettings()}else dialog('离线使用','<p>双击仓库中的「启动 MAOE.command」可启用本机模型。文件版仍可以编辑、保存、查看历史和导出。</p>');break;
    case 'export':
      dialog('导出成果 · v'+ver(),`<p>包含已采用的正文、任务进度、原始想法、参考资料名称和版本说明。不含对话全文与待定改稿。</p>
        ${here()[3]?btn('download:txt','<span>仅交付稿<small>纯文本，不含内部讨论、原始想法或版本记录</small></span>','feather','option'):''}
        ${btn('download:html','<span>独立网页<small>可打开、勾选、打印或另存为 PDF</small></span>','file-text','option')}
        ${btn('download:md','<span>Markdown 文档<small>适合继续编辑和交接</small></span>','notebook-text','option')}`);break;
    case 'download':download(arg);break;
    case 'privacy':
      dialog('个人空间',`<p>项目、个人知识和会审意见以明文保存在当前浏览器。自动交付的输入、文件与回执另存于本机服务，换浏览器、地址或清理数据后无法自动找回。请及时导出重要成果，不要粘贴密钥或私人敏感资料。</p><p>普通讨论用本机模型。确认自动交付后，预览中的内容会发给列出的云端入口。另选三方会审并确认时，选定原文和审阅要求会发给三方，意见会相互传递。已送出的内容无法通过本机删除撤回。请避免提交私人和生产资料。</p>
        ${btn('export','导出当前成果','download','line')} ${btn('deleteProject','删除当前项目','','link')}`);break;
    case 'deleteProject':
      dialog('删除当前项目',`<p>将清除该项目的版本、对话、资料和本机交付记录。跨项目知识与变更历史会保留。最后一个项目删除后恢复原始示例。</p>
        <div class="modalFoot">${btn('close','取消','','line')}${btn('deleteNow','确定删除','','primary')}</div>`);break;
    case 'deleteNow':{
      if(!save())return
      const project=p
      const remove=()=>{
        if(p!==project||locked)return
        state.projects.splice(state.active,1)
        if(!state.projects.length)state.projects=seed().projects
        doAction('switch:0')
      }
      if(!p.deliveryId)return remove()
      if(!status.delivery)return toast('本机交付服务离线，暂时无法完整删除项目。')
      return deliveryAPI('purge').then(remove).catch(e=>toast(deliveryError(e)))
    }
    case 'help':
      dialog('使用指南',`<h3>从一份构想开始</h3><p>新建项目，写下想法。普通对话留在本机。点正文中的一段，可以让 AI 聚焦这一段。想听不同意见时，在「三方会审」选择段落，确认后发送给三个服务。</p><h3>拿到一份成果</h3><p>进入「自动交付」，写下想要的文档、离线记录工具或独立函数。点「查看方案」可先看分工和外发内容，确认后才调用云端。保留启动窗口，关掉网页也能继续。回来后在同一项目下载成果或继续打磨。</p><h3>每一轮都有下一步</h3><p>查看依据、待确认点和建议动作。自动分工可切换讨论、审阅和改写。输入“把这段改得口语一点”可触发改稿。按 Enter 发送，Shift + Enter 换行。</p>
        <h3>你决定是否采用</h3><p>对照后采纳才会更新。版本历史可以恢复。完整对话在协作栏顶部。随时从已采用版本生成清单、导出网页或 Markdown。</p><p>打开交付稿，输入受众与要求，即可让本机模型先撰写短文，再独立核对。核对通过后可单独导出纯文本。</p><p>按 ⌘ K 或 Ctrl K 搜索本项目。</p>${btn('new','新建项目','plus','primary')}`);break;
  }
}
document.addEventListener('click',e=>{
  if(e.target===modal){if(!modal.querySelector('.inside').contains(e.target))modal.close();return}
  const b=e.target.closest('[data-do]');if(b)doAction(b.dataset.do);
});
document.addEventListener('input',e=>{
  if(e.target.id==='say'){
    draft=e.target.value;e.target.style.height='auto';e.target.style.height=Math.min(e.target.scrollHeight,124)+'px';
  }
});
document.addEventListener('keydown',e=>{
  if(e.isComposing||e.keyCode===229)return;
  if(!modal.open&&e.key.toLowerCase()==='k'&&(e.metaKey||e.ctrlKey)){e.preventDefault();doAction('search')}
  if(e.target.id==='say'&&e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}
  if(e.key==='Escape'&&!modal.open&&phonePanel){phonePanel='';layout()}
});
window.addEventListener('storage',e=>{
  if(e.key===key&&e.newValue!==stored){locked=true;saveState='其他窗口已变更 · 请刷新';renderBar();}
});
save();render(true);loadMeetingExample();
function followCouncilLink(){
  if(busy||modal.open)return;
  if(location.hash==='#delivery')activate('delivery');
  else if(location.hash==='#sample')doAction('sample');
  else if(location.hash==='#council')activate('council');
}
followCouncilLink();
window.addEventListener('hashchange',followCouncilLink);
if(location.protocol==='http:'){
  fetch('./api/status').then(r=>r.json()).then(r=>{
    status=r;renderNav();
    if(tab==='delivery'){
      // The native client stages one explicitly selected answer, never a thread.
      let incoming=''
      if(status.native){
        try{
          const slot='maoe.handoff.v1'
          const raw=sessionStorage.getItem(slot)
          sessionStorage.removeItem(slot)
          const transfer=raw&&JSON.parse(raw)
          const age=Date.now()-transfer?.at
          if(age>=0&&age<60000&&typeof transfer?.text==='string'&&transfer.text.length<=2400)
            incoming=transfer.text.trim()
        }catch{}
      }
      if(incoming)deliveryGoal=incoming
      paper();loadDelivery(incoming?null:undefined,true)
      if(incoming)toast('已带入所选回复，可编辑。确认前不会发送给模型。')
    }
    else if(tab==='doc')paper()
    thread();if(!draft&&!busy&&document.activeElement!==$('#say'))compose();
  }).catch(()=>{toast('未连接本机服务，仍可离线编辑。')});
}
