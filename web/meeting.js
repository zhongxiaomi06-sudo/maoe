
// Full discussions are local browser records. The example is an immutable,
// separately labelled capture of one completed synthetic provider trial.
let meetingIndex=null,meetingExample=null,meetingActive=null;
const names={deepseek:'DeepSeek',kimi:'Kimi',codex:'Codex'};
const labels={blind:'独立判断',challenge:'交叉质疑',revision:'修订稿'};
const problem={AUTH:'登录或授权不可用',TIMEOUT:'请求超时',NETWORK:'网络未连通',UNAVAILABLE:'入口不可用',PROTOCOL:'未收到可核验的完整回答',TOOL_DENIED:'出现未授权操作，已阻止',LIMIT:'达到额度或输出上限',QUOTA:'余额或额度不足',RATE_LIMIT:'限流',CANCELLED:'已停止'};
const councilHeaders={'X-MAOE-Request':'council'};
function markProvider(id){
  return `<span class="vendor ${id}">${({deepseek:'D',kimi:'K',codex:'C'})[id]}</span>`;
}
function providerStrip(){
  return Object.keys(names).map(id=>`<span class="brandItem">${markProvider(id)}${names[id]}</span>`).join('');
}
function meetingChip(){
  return `<button type="button" class="meetingChip" data-do="tab:council">
    <b>${I('network',16)}三方会审</b><span>DeepSeek · Kimi · Codex ${I('chevron-right',14)}</span></button>`;
}
function activeRecord(){
  return meetingActive || (meetingIndex===-1?meetingExample:p.events[meetingIndex]?.council)
}
function listMeetings(){
  return p.events.map((e,i)=>e.council?{e,i}:null).filter(Boolean).reverse();
}
function meetingTab(){
  return `<div class="meetingTitle"><h1>三方会审</h1>${meetingActive?btn('cancel','停止后续调用','','line'):btn('meet','发起会审','plus','primary')}</div>
    <div class="switches">${btn('records','本项目记录 '+listMeetings().length,'history','link')}
    ${meetingExample?btn('sample','回看实测案例','play','link'):''}</div>`;
}
function meetingRow(r,profiles){
  const profile=profiles.find(x=>x.id===r.id);
  const line=r.input!=null&&r.output!=null?r.input+' 输入 · '+r.output+' 输出':'用量未知';
  const reads=r.reads.length?'读取了 '+r.reads.map(n=>'#'+n).join('、'):'未看到其他回答';
  const details=`${esc(profile?.via)} · 请求 ${esc(r.model||profile?.model)}<br>${r.responseModel?esc(r.id==='kimi'?'客户端记录 '+r.responseModel:'回执 '+r.responseModel):'没有单独的响应型号'}<br>${line} token · ${r.ms!=null?(r.ms/1000).toFixed(2)+' 秒':'用时未知'}<br>${reads}<br>${r.childId?'DSH 会话 '+esc(r.childId):'独立请求 · 未记录子会话'}`;
  return `<div class="opinion ${r.phase}"><div class="by">${markProvider(r.id)}<b>${names[r.id]}</b>
    <small>#${r.sequence}</small><span class="grow"></span><small>${r.waiting?'等待返回':r.code?'未完成':labels[r.phase]}</small></div>
    ${r.waiting?'<div class="loadingBar"></div>':`<p>${esc(r.code?(problem[r.code]||r.code):r.text)}</p><details><summary>调用详情</summary><div class="receipt">${details}</div></details>`}</div>`;
}
function meetingPage(){
  const rec=activeRecord();
  if(!rec)return meetingTab()+`<div class="meetingIntro">${providerStrip()}</div><p>选一段原文，交给三个独立会话。三方先各自判断，再由两方查漏和反驳，最后一方参考所有意见给出修订稿。</p>
  <div class="notice">查看案例和历史不会发起调用。只有确认送审才会使用云端。</div><br>${btn('new','用自己的想法新建项目','plus','line')}`;
  const {input,profiles,complete}=rec;
  const sample=rec===meetingExample, running=rec===meetingActive;
  const head=sample?'实测案例 · 只读回放':running?'会审进行中':complete.status==='complete'?'会审结束':complete.status==='cancelled'?'已停止':'会审未完成';
  return meetingTab()+`<div class="metaLine"><b>${head}</b><span>${sample?'合成案例 · 不计新费用':esc(rec.target)}</span></div>
    <div class="subject"><strong>${esc(input.request)}</strong><p>${esc(input.text)}</p></div>
    ${sample?`<div class="sampleNote"><b>14 ÷ 20，为什么从 80% 改成了 70%？</b><p>DeepSeek 首轮算错，Kimi 和 Codex 分别指出错误。第三轮改稿保留了原始数字。你可以逐条核对。</p></div>`:''}
    ${Object.entries(labels).map(([key,title],index)=>{
      const rows=complete.rows.filter(r=>r.phase===key);
      if(!rows.length)return '';
      return `<div class="stageHeading"><span>${index+1}</span>${title}<small>${['互不可见','引用第一轮','综合前五份意见'][index]}</small></div>
      ${rows.map(row=>meetingRow(row,profiles)).join('')}`;
    }).join('')}
    ${running?`<div class="notice">正在等待本轮结果${btn('cancel','停止后续调用','','link')}</div>`:''}
    ${rec.redactions?`<p class="tiny">${esc(rec.redactions)}</p>`:''}
    <div class="receipt">DSH · ${esc(rec.host.version)} · ${esc(complete.run||'正在分配会话')}</div>
    ${!sample&&p.pending&&p.pending.run===complete.run?btn('diff','对照修改','diff','primary'):''}`;
}
function meetingSide(){
  const rec=activeRecord(),sample=rec===meetingExample&&!!rec;
  const rows=rec?.complete.rows||[],ready=rows.filter(r=>r.text&&!r.code),errors=rows.filter(r=>r.code);
  const total=rows.reduce((v,r)=>v+(r.input||0)+(r.output||0),0);
  const known=rows.filter(r=>r.input!=null||r.output!=null);
  const master=rec?.complete.lead;
  const owner=master?.id;
  const complete=rec?.complete.status==='complete';
  const pending=!!p.pending?.run&&p.pending.run===rec?.complete.run;
  const next=meetingActive?'停止后续调用':pending?'对照原文与修订稿':p.pending?'先确认待定改稿':sample?'用我的段落发起会审':rec?'选择下一段':'选择送审段落';
  const outcome=sample?'两方分别指出了同一个计算错误。最终改稿用了 70%，也保留了对效率的质疑。':complete?'三份独立意见、两条质疑和一份修订稿已返回。':meetingActive?'各方内容会按阶段出现。':rec?'未能收齐各方答复，未自动替换任何模型。':'本次只处理你选择的一段。';
  return `<div class="sideInner"><div class="meetingIntro">${providerStrip()}</div>
    <h3>${sample?'这次发生了什么':'会审进度'}</h3><p>${outcome}</p>
    ${rec?`<div class="meter">${Array.from({length:6},(_,i)=>`<i class="${!rows[i]?'':rows[i].waiting?'waiting':rows[i].code?'miss':'pass'}"></i>`).join('')}</div>
    <div class="metaLine"><b>${ready.length} / 6 已返回</b><small>${rec.complete.elapsed?(rec.complete.elapsed/1000).toFixed(1)+' 秒':'独立会话'}</small></div>
    <p class="tiny">${known.length?total.toLocaleString()+' 个已记录 token':'用量待确认'}${ready.some(r=>r.input==null||r.output==null)||errors.length?'，部分用量未知':''} · 金额以各平台账单为准</p>`:''}
    ${master?`<h3>由 ${names[owner]} 执笔</h3><p>${esc(master.why)}</p>`:''}
    <h3>${sample?'你可以检查什么':'待你判断'}</h3>
    <p>${sample?'两组人数不同，按时交稿人数更多，足以说明效率更高吗？':meetingActive?'原稿保留。停止后，已提交的调用仍可能计费。':complete?'对照各方引用和你自己的要求，再决定采用哪一版。':rec?'请查看未完成的调用和已记录的用量。原文仍然保留。':'先选一段，再写下最想让他们质疑的判断。'}</p>
    <div class="next"><div class="nextLabel">${I('corner-down-right',15)}下一步 · 你来做</div>
    ${btn(meetingActive?'cancel':p.pending?'diff':'meet',next+I('arrow-right',16),'','forward')}</div>
    ${rec&&!meetingActive?btn('downloadReview','下载本轮记录','download','link'):''}</div>`;
}
function meetingHistory(){
  const all=listMeetings();
  dialog('本项目的会审记录',all.length?all.map(({i,e})=>btn('record:'+i,`<span>v${e.version} · ${esc(e.council.target)}<small>${esc(C.clip(e.prompt))}</small><small>${stamp(e.at)} · ${e.council.complete.status==='complete'?'已返回':'未完成'}</small></span>`,'messages-square','option')).join(''):'<p>这个项目尚未送审。回看实测案例不会产生费用。</p>');
}
function downloadReview(){
  const record=activeRecord(); if(!record||meetingActive)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='maoe-'+record.complete.run+'.json';
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
}

function readyToReview(){
  if(save())return true;
  renderBar();
  dialog('暂未送审','<p>当前项目无法安全保存，可能已在其他页面更改。请先导出本页修改，再刷新核对。未发出云端请求。</p>');
  return false;
}
async function prepareMeeting(question=''){
  if(busy)return;
  if(p.pending)return diff();
  if(!status.council)return dialog('会审未启用','<p>请使用项目根目录的“启动 MAOE.command”打开。需要本机已安装的 DeepSeek Harness 和三个可用入口。未调用任何云端模型。</p>');
  if(question.length>450)return dialog('审阅要求太长','<p>最多 450 字。请回到输入框缩短要求，原文已保留，没有发出请求。</p>');
  if(!readyToReview())return;
  dialog('预览送审内容','<p>正在读取本机入口状态…</p>');
  const loading=modal.querySelector('.inside');
  let info;
  try{
    const response=await fetch('./api/council',{headers:councilHeaders,signal:AbortSignal.timeout(12000)});
    if(!response.ok)throw Error();
    info=await response.json();
  }catch{if(!loading.isConnected||!modal.open)return;return dialog('会审不可用','<p>没有成功加载三方入口，本次未发出。</p>')}
  if(!modal.open||!loading.isConnected)return;
  const ok=info.profiles.length===3&&info.profiles.every(r=>r.ready);
  const options=here().map((s,i)=>`<option value="${i}" ${i===p.selected?'selected':''}>${esc(s.title)}</option>`).join('');
  dialog('发起三方会审',`<form id="councilForm">
    <label>送审段落 · ${esc(p.name)} v${ver()}<select id="scope">${options}</select></label>
    <div id="scopeText" class="subject"></div>
    <label>请他们重点核查什么<textarea id="reviewAsk" rows="3" maxlength="450" required>${esc(question||'检查这段的依据、遗漏和可执行性。请互相质疑，并给出可以替换原文的版本。')}</textarea></label>
    ${info.profiles.map(r=>`<div class="access">${markProvider(r.id)}<span>${r.name}<small>${esc(r.via)} · ${esc(r.model)}</small></span><small>${r.ready?'已配置':'未就绪'}</small></div>`).join('')}
    <p class="consent">三方先分别阅读上面的原文和要求，再由两方交叉质疑，一方执笔。各条意见最多转交前 420 字。不会自动附加项目的其他段落、资料或本地聊天。Kimi 命令行参数在运行期间可能对本机有权限的进程可见。</p>
    <div class="notice warn">三轮最多派发 6 次，可能计费或消耗订阅额度。不会自动重试整轮。金额以各平台账单为准。</div>
    <div class="modalFoot">${btn('close','取消','','line')}<button type="submit" class="primary" ${ok?'':'disabled'}>${ok?'确认发送并开始':'三方未就绪'}</button></div></form>`,true);
  const scope=$('#scope');
  function preview(){
    const text=here()[Number(scope.value)].text;
    $('#scopeText').textContent=text;
    $('#councilForm [type=submit]').disabled=!ok||text.length>3000;
    if(text.length>3000)$('#scopeText').prepend('超过 3000 字，请先缩短这段。');
  }
  preview();scope.onchange=preview;
  $('#councilForm').onsubmit=event=>{
    event.preventDefault();
    const index=Number(scope.value),request=$('#reviewAsk').value.trim();
    if(!ok||!request||busy||p.pending||!readyToReview())return;
    modal.close();
    runMeeting(info,index,request,question);
  };
}
function renderMeeting(){
  if(tab==='council'){
    paper();thread();
  }else{thread()}
}
async function runMeeting(info,index,request,question){
  const source=here()[index],controller=new AbortController();
  const data={input:{text:source.text,request},profiles:info.profiles,host:{host:status.host,version:status.version},when:new Date().toISOString(),target:source.title,
    complete:{rows:[],status:'running'}};
  let done=false,note='';
  const rowMap=new Map();
  busy={controller,prompt:request,step:'三方会审'};meetingActive=data;
  studio=true;activate('council');
  try{
    const res=await fetch('./api/council',{method:'POST',headers:{...councilHeaders,'Content-Type':'application/json','X-MAOE-Ticket':info.ticket},
      body:JSON.stringify(data.input),signal:controller.signal});
    if(!res.ok)throw new Error('request');
    let buf='';
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    while(true){
      const chunk=await reader.read();
      if(chunk.done)break;
      buf+=chunk.value;
      const lines=buf.split('\n');buf=lines.pop();
      for(const line of lines){
        const msg=JSON.parse(line);
        if(msg.event==='round'){data.complete.run=msg.run;data.complete.lead=msg.lead}
        if(msg.event==='start')rowMap.set(msg.sequence,{...msg,waiting:true});
        if(msg.event==='result')rowMap.set(msg.row.sequence,msg.row);
        if(msg.event==='complete'){data.complete=msg;done=true}
        if(!done)data.complete.rows=Array.from(rowMap.values());
      }
      renderMeeting();
    }
  }catch{
    note=controller.signal.aborted?'已停止等待。':'连接中断或授权已失效。';
  }finally{
    if(!done){
      data.complete.status=controller.signal.aborted?'cancelled':'incomplete';
      data.complete.rows=data.complete.rows.map(r=>r.waiting?{...r,waiting:false,code:'CANCELLED'}:r);
    }
    const {rows,status:outcome,run}=data.complete;
    const accepted=rows.filter(r=>!!r.text&&!r.code);
    const final=accepted.find(r=>r.phase==='revision');
    const ok=outcome==='complete'&&accepted.length===6&&!!final;
    let revised=ok&&data.complete.changed;
    if(revised){
      const doc=here().map(s=>({...s}));doc[index].text=final.text;
      try{
        const proposal=C.propose(p,doc,'三方会审 · '+source.title,'根据三方意见修订「'+source.title+'」。');
        p.pending={...proposal,run,warning:C.check(source.text,final.text)+' 请再核对事实和分歧。'};
      }catch{
        revised=false;
        note='修订稿超出限制或不完整，正文保持原样。可在本轮记录中查看。';
      }
    }
    const reply=C.reply(ok?'收到三份独立判断、两份质疑和一份修订稿。'+(revised?'尚未采纳。':note||'正文没有变化。'):
        note+'仅收到 '+accepted.length+' 份完整回复。保留原稿，没有替补或自动重试。',
      'v'+ver()+' · '+source.title,revised?'请对照各方依据，再决定是否采用。':ok?'是否有尚未解决的分歧？':'请查看失败项和可能已发生的用量。',
      revised?'对照修改':'查看会审记录',revised?'diff':'record:'+p.events.length);
    meetingIndex=p.events.push({...reply,council:data,version:ver(),idx:index,at:Date.now(),prompt:request,mode:'三方会审'})-1;
    if(question&&draft.trim()===question)draft='';
    busy=null;meetingActive=null;const saved=save();render();
    if(tab==='council')$('#paper').scrollTop=0;
    if(!saved){
      activate('council');
      dialog('会审记录仅在本页',`<p>浏览器未能保存这次会审，可能已在其他窗口更改项目。请在刷新前下载本轮记录，已派发的调用可能计费。</p>${btn('downloadReview','下载本轮记录','download','primary')}`);
    }else if(!ok)toast('会审未完成，原文已保留。');
    else if(note)toast(note);
  }
}
function loadMeetingExample(){
  if(location.protocol!=='http:')return;
  fetch('./meeting-proof.json').then(r=>r.ok?r.json():null).then(data=>{
    if(!data?.complete?.rows?.length)return;
    meetingExample=data;
    if(tab==='council'&&!busy)renderMeeting();
  }).catch(()=>{});
}
