// DSH's Web client loads the ./client export as a classic combo script.
// Use its module loader and existing React runtime, with no separate build.
window.__ModuleLoader__.load({
  id: 'maoe-dsh',
  factory(require) {
    const { createElement: h, useEffect, useRef, useState } = require('react')
    const { MarkdownText, MarkdownDelegateProvider } = require('@deepseek-ai/dsh-client-ui-primitives/client')
    const panel = 'maoe'
    const destination = '/maoe/#delivery'
    const handoff = 'maoe.handoff.v1'

    function Icon({ size = 16 }) {
      return h('svg', {
        viewBox: '0 0 24 24', width: size, height: size, fill: 'none',
        stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round',
        'aria-hidden': true,
      },
      h('path', { d: 'M5 16V8m2 0 4 5m2 0 4-5m2 0v8' }),
      h('circle', { cx: 5, cy: 6, r: 2 }),
      h('circle', { cx: 19, cy: 6, r: 2 }),
      h('circle', { cx: 12, cy: 15, r: 2 }),
      h('path', { d: 'M3 19h4m10 0h4' }))
    }

    function OpenDelivery({ open }) {
      const entered = useRef(false)
      useEffect(() => {
        if (entered.current) return
        entered.current = true
        open()
      }, [open])
      return h('a', { href: destination }, '打开 MAOE 自动交付')
    }

    function ReplyAction({ messageId, readReply }) {
      const [error, setError] = useState('')
      function transfer() {
        try {
          const reply = readReply(messageId)
          if (!reply) return setError('此回复没有可带入的正文')
          if (reply.length > 2400 && !window.confirm('这条回复超过目标长度限制。只带入开头 2,400 字供你修改吗？')) return
          const text = reply.slice(0, 2400).toWellFormed()
          window.sessionStorage.setItem(handoff, JSON.stringify({ text, at: Date.now() }))
          window.location.assign(destination)
        } catch {
          setError('无法带入，请复制正文并从侧栏打开 MAOE')
        }
      }
      return h('button', {
        type: 'button', onClick: transfer, title: '将这条回复带入 MAOE 草稿，确认前不调用模型',
        'aria-label': '带入 MAOE 自动交付',
        style: { display: 'inline-flex', alignItems: 'center', gap: 4, padding: '3px 6px',
          cursor: 'pointer', color: 'inherit', fontSize: 12, background: 'transparent', border: 0 },
      }, h(Icon, { size: 14 }), error ? h('span', { role: 'status' }, error) : 'MAOE')
    }

    const modes = {
      explore: ['创意探索', '给一个模糊的想法。三方分别构思、互相质疑，再整理值得试的方向。'],
      inspect: ['原生查证', '给出问题和项目路径。三方用各自的工具核对材料副本，互相质疑，再整理分歧。'],
      build: ['协作创作', '描述你要的文案或代码。先写草稿，再查证、复核和修订。不会写入项目。'],
    }
    const primary = '#3363cf'
    const line = '1px solid color-mix(in srgb, currentColor 16%, transparent)'
    const row = {display:'flex', alignItems:'center', flexWrap:'wrap', gap:8}
    const muted = {fontSize:12, opacity:0.76, lineHeight:1.65}
    const copyStyle = {whiteSpace:'pre-wrap', overflowWrap:'anywhere', lineHeight:1.75, userSelect:'text'}
    function button(label, onClick, active=false, extra={}) {
      return h('button', {type:'button', onClick, ...extra,
        style:{display:'inline-flex', alignItems:'center', justifyContent:'center', gap:5,
          background:active?primary:'transparent', fontSize:13, lineHeight:1.5, fontWeight:500,
          color:active?'white':'inherit', padding:'5px 10px', borderRadius:9,
          cursor:extra.disabled?'not-allowed':'pointer', opacity:extra.disabled?0.56:1,
          border:active?'1px solid transparent':line, ...extra.style}},label)
    }

    // Resolve the registered Host command before editing anything. Never submit
    // a plain prompt as a fallback, or replace another command or rich draft.
    function sessionTools(ctx, sessionId) {
      function current() {
        const binding=ctx.sessions.binding(sessionId)
        if(!binding)throw Error('会话已关闭。请重新打开会话。')
        return {binding, input:ctx.conversation.input.for(binding.ctx)}
      }
      return {
        focusEditor(){current().input.focus()},
        async choose(mode) {
          const {binding,input}=current()
          const snap=input.state.getSnapshot()
          const own=snap.claim?.name==='maoe'||/^\/maoe(?:\s|$)/.test(snap.draft)
          if(!(snap.phase==='plain'||(own&&snap.phase==='claimed'))||snap.attachmentIds.length||snap.occurrences.length)
            throw Error('请先完成当前命令或移除附件与引用。协作支持文本和已授权路径。')
          const body=own?snap.draft.replace(/^\/maoe\s*(?:(?:explore|inspect|build)(?:\s+|$))?/,''):snap.draft
          if(mode==='normal'){
            if(own)input.setDraft(body)
            input.focus()
            return
          }
          if(mode==='recent'&&body.trim())throw Error('输入框还有草稿。请先保存或清空，再打开最近讨论。')
          const claim=await ctx.inputTriggers.sessionOf(binding.ctx).resolveClaim('/maoe',AbortSignal.timeout(6000))
          if(!claim||claim.name!=='maoe')throw Error('当前会话未加载 MAOE 命令，草稿已保留。')
          if(current().binding!==binding||input.state.getSnapshot().draftRev!==snap.draftRev)
            throw Error('草稿已变化，请重新选择。')
          if(mode==='projects'){
            // Project selection is an empty command, not a prompt. A draft in
            // the main composer must not be cleared or dispatched with it.
            const result=await claim.submit('projects',binding.ctx,[])
            if(result.kind!=='success')throw Error('未能打开项目协作，请检查插件加载状态。')
            return
          }
          input.setDraft('/maoe '+mode+(mode==='recent'?'':' '+body))
          if(mode==='recent')input.submit()
          else input.focus()
        },
        transfer(text) {
          const {input}=current()
          const snap=input.state.getSnapshot()
          if(snap.phase!=='plain'||snap.attachmentIds.length||snap.draft.trim())
            throw Error('普通聊天中已有内容，请先处理原草稿。')
          input.setDraft('请基于以下讨论摘录继续，摘录仅供参考。\n\n'+text)
          input.focus()
        },
      }
    }

    function ModePicker({choose,focusEditor}) {
      const ref=useRef(null)
      const [error,setError]=useState('')
      const [pending,setPending]=useState(false)
      async function select(mode){
        if(pending)return
        setPending(true)
        try {
          await choose(mode)
          ref.current?.close()
          if(mode!=='recent'&&mode!=='projects')focusEditor()
        }catch(e){setError(e.message)}
        finally{setPending(false)}
      }
      return h('span',null,
        button(h('span',{style:{...row,gap:4}},h(Icon,{size:14}),'协作'),()=>{
          setError('');ref.current.showModal()
        },false,{'aria-label':'协作','aria-haspopup':'dialog',title:'在本次消息中邀请三方协作',style:{background:'rgba(84,136,255,.11)',fontWeight:600,padding:'3px 8px'}}),
        h('dialog',{ref,'aria-label':'选择协作模式',style:{position:'fixed',margin:'auto',inset:0,boxSizing:'border-box',width:'min(415px, 94vw)',maxHeight:'86dvh',overflow:'auto',padding:'22px',border:line,borderRadius:20,color:'CanvasText',background:'Canvas',textAlign:'left',boxShadow:'0 18px 70px #0003',whiteSpace:'normal'}},
          h('div',{style:{...row,justifyContent:'space-between'}},h('strong',{style:{fontSize:18}},'这次怎样一起做？'),button('关闭',()=>ref.current.close())),
          button(h('span',null,
            h('strong',{style:{display:'block',fontSize:15,marginBottom:3}},'项目协作'),
            '选一个已授权项目。三方一起读资料、讨论方案，经你确认后在副本里修改和测试。'),
          ()=>select('projects'),true,{'aria-label':'项目协作',disabled:pending,
            style:{display:'block',width:'100%',textAlign:'left',padding:13,marginTop:16,lineHeight:1.6}}),
          h('p',{style:{...muted,margin:'8px 0 15px'}},'只对这条消息生效。发送后先核对材料，确认才会调用模型。可粘贴已授权项目路径，每个路径单独一行。'),
          ...Object.entries(modes).map(([id,[name,desc]])=>button(
            h('span',null,h('strong',{style:{display:'block',fontSize:15,marginBottom:3}},name),desc),
            ()=>select(id),false,{key:id,'aria-label':name,disabled:pending,
              style:{display:'block',width:'100%',textAlign:'left',padding:12,marginBottom:9,lineHeight:1.6}})),
          h('div',{style:{...row,marginTop:14}},button('打开最近讨论',()=>select('recent'),true,{disabled:pending}),
            button('普通对话',()=>select('normal'),false,{disabled:pending}),
            h('a',{href:'/maoe/speech.html',target:'_blank',rel:'noopener noreferrer',
              style:{color:primary,fontSize:13,padding:6},title:'用 LipVoice 直接试听、合成并下载录音'},'独立配音')),
          error?h('p',{role:'alert',style:muted},error):null))
    }


    // Project runs remain in the owner-only project API. The native command log
    // holds only an opaque id; draft edits in this card never enter normal chat.
    const projectState={
      studying:'三方查证中',voting:'核对方案中',ready:'等你批准',disputed:'尚未达成共识',
      editing:'副本执行中',complete:'自动检查结束',failed:'未完成',interrupted:'已中断',stopped:'已停止',
    }
    const jobPhase={study:'查证',vote:'表决',edit:'执行',test:'独立测试'}
    const projectPhaseName=x=>x.ticket?'故障 '+x.ticket+' · '+(x.phase==='test'?'独立测试':'修改'):
      x.phase==='edit'&&x.feedback?'纠错':jobPhase[x.phase]||x.phase
    const projectGrid={display:'grid',gridTemplateColumns:'minmax(0,1fr)',gap:10,minWidth:0}
    const inset={...projectGrid,padding:13,border:line,borderRadius:13}
    const endRow={...row,justifyContent:'space-between'}
    const blockTitle={margin:0,fontSize:16,fontWeight:620,lineHeight:1.45}
    const tag={display:'inline-block',borderRadius:7,padding:'3px 8px',fontSize:12,fontWeight:550,
      background:'rgba(75,123,217,.12)',overflowWrap:'anywhere'}
    const shortHash=hash=>String(hash||'').slice(0,9)
    const projectName=(data,key)=>data?.projects.find(p=>p.id===key)?.name||key
    const badge=text=>h('span',{style:tag},text)
    const recentRound=run=>run?.rounds?.at(-1)
    // The host appends attempts and never retries a returned task. Keep every
    // receipt for accounting; only one attempt per phase and provider is current.
    function latestAttempts(round){
      const last=new Map()
      for(const x of round?.rows||[]){
        // Keep the failed receipt in history once the author takes it over.
        if(x.failureAttempt)for(const [key,old] of last){
          if(old.phase==='edit'&&old.state==='failed'&&old.code==='TEST_FAILED')last.delete(key)
        }
        last.set(x.phase+' '+x.id+' '+(x.ticket??''),x)
      }
      return [...last.values()]
    }
    function ballots(run){
      const latest=latestAttempts(recentRound(run))
      return latest.filter(x=>x.phase==='vote'&&x.state==='returned'&&
        run?.plan?.hash&&x.hash===run.plan.hash&&Object.hasOwn(people,x.id))
    }
    const projectBusy=run=>['studying','voting','editing'].includes(run?.status)
    const projectErrors={
      UNBOUND:'请先在 MAOE 主控登记项目，核对 GitHub 绑定和写权限后重试。',
      INPUT:'请检查项目和需求是否有效。',MISSING:'记录或项目暂时不可用。',BUSY:'另有任务在运行，稍后再试。',
      CHANGED:'记录已更新，请刷新并核对最新方案。',STALE:'项目或方案有变化，请刷新后再确认。',
      ROUTES:'三方通道尚未就绪，请先检查登录。',LOGIN:'请从启动器进入已登录的 DeepSeek Harness。',
      TOOL_DENIED:'缺少所需工具回执，或工具超出授权范围。',LIMIT:'超出本轮限制。',TIMEOUT:'调用超时，用量需核对。',
      NETWORK:'网络请求未完成。',AUTH:'登录授权不可用。',QUOTA:'通道额度不足。',CANCELLED:'本次调用已取消。',
      UNCERTAIN:'服务中断，无法确认上次结果。',PROTOCOL:'返回内容未通过校验。',CONFLICT:'副本与原批准方案不一致。',
      NO_EVIDENCE:'没有成功读取所需源码。',NO_EDIT:'缺少获批文件的写入回执。',TEST_FAILED:'检查未通过，请查看工具输出。',
      NO_VOTE:'未收到明确表决。',NO_PLAN:'未收到可执行方案。',STORAGE:'保存记录时发生错误。',DEPENDENCY:'前置任务未完成。',
      USAGE_UNKNOWN:'用量回执不全，已停止后续付费派发。',REPEATED:'同一问题返工后仍未解决，已停发。',
      SENSITIVE:'需求中含敏感信息，请去除后重试。',MISSING_KEY:'缺少通道授权。',RATE_LIMIT:'通道限流，请稍后再试。',
      UNAVAILABLE:'当前通道不可用。',OFFLINE:'本机服务尚未就绪。',
    }
    const reason=code=>projectErrors[code]?projectErrors[code]+' ('+code+')':code||'没有返回错误码'
    async function projectAPI(payload,signal){
      const response=await fetch('/maoe/api/projects',{method:'POST',redirect:'error',signal,
        headers:{'Content-Type':'application/json','X-MAOE-Request':'projects'},body:JSON.stringify(payload)})
      if([401,403].includes(response.status))throw Error('LOGIN')
      const data=await response.json()
      if(!response.ok)throw Error(data.error)
      return data
    }
    function ProjectList({data,project,change,open,locked,pick}){
      const [filter,setFilter]=useState('')
      const runs=data.runs.filter(r=>!filter||r.project===filter)
      return h('div',{style:projectGrid},
        data.projects.length?h('div',{style:projectGrid},
          h('b',null,'这次想推进哪个项目？'),
          h('select',{'aria-label':'选择已授权项目',style:field,value:project,onChange:e=>change(e.target.value),disabled:locked},
            h('option',{value:''},'选择已授权项目'),
            ...data.projects.map(p=>h('option',{key:p.id,value:p.id},p.name+' · '+shortHash(p.head)))),
          project?null:note('选好项目，直接描述想做的事。之后可随时回到这里切换项目。')):
          note(data.picker===true?'还没有已授权的项目。请选择一个本机 Git 仓库。':
            '还没有已授权的项目。请先在本机配置允许读取的项目目录，再重启服务。'),
        data.picker===true?h('div',{style:projectGrid},
          button('从 Mac 选择项目',pick,false,{disabled:locked,style:{justifySelf:'start'}}),
          note('所选 Git 仓库会加入本机项目列表。确认调查后，三方会收到过滤过的 HEAD 提交源码节选。')):null,
        !project&&data.runs.length?h('div',{style:{...projectGrid,borderTop:line,paddingTop:13}},
          h('div',{style:endRow},h('b',null,'继续已有任务'),
            h('select',{'aria-label':'筛选任务所属项目',style:{...field,width:'auto',maxWidth:'65%'},value:filter,
              onChange:e=>setFilter(e.target.value),disabled:locked},h('option',{value:''},'全部项目'),
            ...Array.from(new Set(data.runs.map(r=>r.project)),key=>h('option',{key,value:key},projectName(data,key))))),
          h('div',{style:{...projectGrid,maxHeight:'37dvh',overflowY:'auto'}},
            ...runs.map(run=>button(h('div',{style:{...projectGrid,width:'100%',gap:5}},
              h('div',{style:endRow},note(projectName(data,run.project)),badge(projectState[run.status]||run.status)),
              h('strong',{style:{fontSize:14,lineHeight:1.5,overflowWrap:'anywhere'}},run.title),
              note(new Date(run.updated).toLocaleString('zh-CN'))),()=>open(run.id),false,{
                key:run.id,disabled:locked,style:{textAlign:'left',display:'block',padding:12}})))):
          null)
    }
    const invalidPath=f=>/(?:^|[./_-])(?:__tests__|tests?|specs?)(?:$|[./_-])/i.test(f)||
      /[\\:]/.test(f)||f.normalize()!==f||f.split('/').some(s=>!s||s.startsWith('.'))
    const isSHA256=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value)
    const maintenanceRoles='Kimi 为故障 1 写测试，Codex 独立为故障 2 写测试。冻结这两份测试后，DeepSeek 逐项修复，宿主复跑原测试。'
    function MaintenanceForm({project,draft,update,inspect,pending,enabled}){
      const paths=draft?.paths||''
      const issues=draft?.issues||['','']
      const files=paths.split('\n').map(s=>s.trim()).filter(Boolean)
      const goals=issues.map(s=>s.trim())
      const invalid=files.length>4?'最多选 4 个文件。':
        new Set(files).size!==files.length?'请移除重复的路径。':
        files.some(f=>!/\.[cm]?js$/.test(f)||invalidPath(f))?'请填仓库内的相对路径，限 JS 实现文件，不含测试。':
        goals[0]&&goals[0]===goals[1]?'请输入两个不同的故障。':
        goals.some(s=>s.length>1500)?'每条故障最多 1,500 字。':''
      return h('div',{style:projectGrid},
        note(maintenanceRoles+' 仅在已提交版本的副本中操作，未提交改动不会带入。'),
        h('label',{style:projectGrid},'已提交的 JS 文件 · 1 至 4 个，每行一个',
          note('支持 .js、.mjs、.cjs，合计最多 40,000 字节。请包含必要的依赖文件。'),
          h('textarea',{rows:3,style:field,'aria-label':'已提交 JS 路径',value:paths,disabled:pending,
            placeholder:'例如 src/format.js',onChange:e=>update({paths:e.target.value,issues})})),
        ...issues.map((issue,i)=>h('label',{key:i,style:projectGrid},'故障 '+(i+1),
          h('textarea',{rows:2,style:field,'aria-label':'故障 '+(i+1),value:issue,disabled:pending,
            placeholder:'给出一组输入、实际结果和预期结果。',
            onChange:e=>update({paths,issues:issues.map((v,j)=>j===i?e.target.value:v)})}))),
        invalid?alerts(invalid):null,
        h('div',{style:endRow},note('核对文件、两项故障和费用后再授权。'),
          button('核对修复范围',()=>inspect({action:'maintain',project:project.id,head:project.head,files,goals}),true,
            {disabled:pending||!enabled||!project?.head||!!invalid||!files.length||goals.some(g=>!g)})))
    }
    function MaintenanceScope({data}){
      return h('div',{style:inset},
        h('b',null,'允许修改的副本文件'),
        ...data.files.map(file=>h('code',{key:file,style:copyStyle},file)),
        ...data.goals.map((g,i)=>h('div',{key:i,style:copyStyle},h('b',null,'故障 '+(i+1)+'　'),g)))
    }
    function MaintenanceReport({run}){
      const round=recentRound(run),rows=round.rows
      const stages={before:'修改前',after:'修改后',replay:'回归',final:'最终复验'}
      const last=run.checks?.at(-1)
      const completed=run.status==='complete'&&last?.stage==='final'&&last.ok===true
      return h('div',{style:projectGrid},
        h('h4',{style:blockTitle},run.title),
        h('div',{style:row},badge('云端修复'),badge(projectState[run.status]||run.status),
          note('版本 '+shortHash(run.head)+' · '+rows.length+' 次派发 · '+total(rows)+' tokens'+
            (rows.some(x=>!x.input||!x.output)?'（部分未知）':''))),
        h('div',{role:'status'},projectBusy(run)?'正在副本中处理。停止后，已发出的调用仍可能计费。':
          completed?'副本最终复验通过。原仓库未修改，也未发布。':'未确认最终复验通过。已保留记录，不会自动重试。'),
        run.code?alerts(reason(run.code)):null,
        h(MaintenanceScope,{data:run}),
        run.authorization?more('副本授权记录',note('提交版本　'+run.authorization.head),
          note('初始副本指纹　'+run.authorization.base),note(new Date(run.authorization.at).toLocaleString('zh-CN'))):null,
        ...(run.checks||[]).map((c,i)=>h('details',{key:i},
          h('summary',{style:heading},(c.stage==='final'?'两项故障 · ':c.ticket?'故障 '+c.ticket+' · ':'')+(stages[c.stage]||c.stage)+
            (c.ok===true?' · 通过':c.ok===false?' · 未通过':' · 未知')),
          h('div',{style:pane},c.output||'暂无检查输出'),
          c.hashes?more('本次复验文件指纹',...Object.entries(c.hashes).map(([file,hash])=>
            h('div',{key:file,style:pane},file+'　'+hash))):null)),
        run.folder?note('本机副本　'+run.folder):null,
        run.changes?.length?note('已变更　'+[...new Set(run.changes.map(x=>x.file))].join('、')):null,
        h('b',null,'分工与用量'),note(maintenanceRoles),h(ProjectRound,{round,hideGoal:true}))
    }
    function Plan({plan}){
      return h('div',{style:{...inset,background:'rgba(83,134,233,.05)'}},
        h('h4',{style:blockTitle},'本轮方案'),
        h('div',{style:copyStyle},plan.goal),
        plan.acceptance?.length?h('div',null,h('b',null,'验收要求'),
          h('ol',{style:{margin:'6px 0 0',paddingLeft:22}},...plan.acceptance.map((s,i)=>h('li',{key:i},s)))):null,
        h('div',null,h('b',null,'文件与分工'),
          plan.files?.length?plan.files.map(file=>h('div',{key:file,style:{...endRow,paddingTop:5}},
            h('code',{style:{...copyStyle,fontSize:13}},file),
            badge(people[plan.owners?.[file]]||'未分配'))):note('未指定')),
        h('div',null,h('b',null,'计划检查'),note(plan.test||'未指定')),
        plan.hash?more('方案标识 · '+shortHash(plan.hash),note(plan.hash)):null)
    }
    function SourceLink({source:s}){
      const locator=s.locator||s.url||''
      const openAlex=/^OpenAlex (W[0-9]+) /.exec(locator)
      const site=/^官网正文节选 · ([a-z0-9.-]+)$/.exec(locator)
      const link=/^https:\/\/[a-z0-9.-]+\//i.test(s.url)?s.url:
        openAlex?'https://openalex.org/'+openAlex[1]:site?'https://'+site[1]+'/':null
      return link?h('a',{href:link,target:'_blank',rel:'noopener noreferrer',style:muted},locator+' ↗'):note(locator)
    }
    function Receipt({tool:t}){
      return h('div',{style:{...projectGrid,gap:5,padding:'7px 0',borderTop:line}},
        h('div',{style:muted},(t.ok===true?'成功':t.ok===false?'失败':'待核对')+' · '+t.name+(t.file?' · '+t.file:'')+
          (t.start?' · 第 '+t.start+' 行起':'')),
        t.sha?more('文件指纹 · '+shortHash(t.sha),note(t.sha)):null,
        ...(t.sources||[]).map((s,i)=>h('details',{key:i},h('summary',{style:heading},s.title),
          h(SourceLink,{source:s}),h('div',{style:copyStyle},s.excerpt))),
        t.notices?.length?note(t.notices.join('\n')):null,
        t.output?more('工具检查输出',h('div',{style:copyStyle},t.output)):null)
    }
    function ProjectRound({round,hideGoal=false}){
      const rows=round.rows||[]
      const latest=latestAttempts(round)
      return h('div',{style:projectGrid},
        hideGoal?null:note(round.goal),
        ...rows.map((x,i)=>{
          const tools=x.tools||[]
          const result=x.state==='waiting'?'进行中':x.state==='failed'?'未完成':
            x.phase==='vote'?x.agree===true?'同意':x.agree===false?'有异议':'未确认':'已返回'
          return h('details',{key:i,style:{borderTop:line,paddingTop:4}},
            h('summary',{style:heading},(latest.includes(x)?'':'历史尝试 · ')+(people[x.id]||x.id)+' · '+projectPhaseName(x)+' · '+result+
              (tools.length?' · '+tools.length+' 条工具记录':'')),
            x.code?alerts('本次未完成 · '+reason(x.code)):null,
            x.file?note('文件　'+x.file):null,
            x.sources?.length&&x.file?more(x.sources.some(s=>s.boundOnly)?'图片对应版本与实发资料':'本次收到的参考资料',...x.sources.map(s=>
              h('div',{key:s.file,style:copyStyle},s.file+' · '+(s.boundOnly?'仅核对版本，未发送源码':s.complete?'完整':'节选')+' · '+shortHash(s.sha)+
                (Number.isSafeInteger(s.bytes)&&isSHA256(s.excerpt)?' · 实发 '+s.bytes+' 字节 · '+shortHash(s.excerpt):'')))):null,
            x.failureEvidence?more('退回时的测试证据 · 第 '+x.failureAttempt+' 次',
              h('div',{style:pane},x.failureEvidence)):null,
            x.rejected?note('未保存正文 · '+({empty:'没有正文',private:'未通过隐私或字符检查',
              shape:'文件结构或修改内容不符合要求',size:'超出文件大小限制'}[x.rejected]||'校验未通过')):null,
            x.phase==='edit'&&x.feedback?h('div',{style:pane},h('strong',null,'反馈的失败现象'),h('div',{style:copyStyle},x.feedback)):null,
            x.reason?h('div',{style:pane},h('strong',null,'表决理由'),h('div',null,x.reason)):null,
            x.hash?note('表决方案 · '+x.hash):null,
            x.text?h('div',{style:pane},h(Reading,{text:x.text})):null,
            x.model?note('请求 '+x.model+' · 回执 '+(x.responseModel||'未单独提供')):null,
            note('输入 '+(x.input??'未知')+'　输出 '+(x.output??'未知')+' tokens'+
              (x.ms?' · '+(x.ms/1000).toFixed(1)+' 秒':'')),
            tools.length?more('查阅工具回执',h('div',{style:pane},...tools.map((t,n)=>h(Receipt,{tool:t,key:n})))):null)
        }))
    }
    function ProjectReport({run}){
      const latest=recentRound(run)
      const rows=run.rounds.flatMap(r=>r.rows||[])
      const attempts=latestAttempts(latest)
      const votes=ballots(run)
      const agree=votes.filter(x=>x.agree===true)
      const issues=votes.filter(x=>x.agree!==true)
      const failed=attempts.filter(x=>x.state==='failed')
      const editing=(latest?.rows||[]).some(x=>x.phase==='edit')
      const subtitle={
        studying:'各自查阅项目材料和源码。',voting:'三方正在核对同一份方案。',
        ready:agree.length===3?'三方同意同一方案。请核对方案，批准后才会在副本中写入。':'三方表决尚未核实。',
        disputed:'仍有异议。请查看意见并补充要求，本轮无法批准执行。',
        editing:'正在已批准的副本中执行，原项目不变。',
        complete:run.test?.ok?'副本自动检查通过。界面和实际操作仍需验证。':'请核对副本中的变更和未验证项，界面和实际操作仍需验证。',
        failed:'已停止后续派发，请检查下面的失败记录。',stopped:'已停止。已发出的调用仍可能产生费用。',
        interrupted:'本轮中断，未完成的请求不会自动重发。',
      }
      return h('div',{style:projectGrid},
        h('h4',{style:blockTitle},run.title),
        h('div',{style:row},badge('第 '+run.rounds.length+' 轮'),badge(projectState[run.status]||run.status),
          note('版本 '+shortHash(run.head)+' · '+total(rows)+' tokens'+(rows.some(x=>!x.input||!x.output)?'（部分未知）':''))),
        h('div',{role:'status'},subtitle[run.status]),
        latest?.studyRound?note('本轮沿用第 '+latest.studyRound+' 轮调查，按更新后的验收要求重新表决。'):null,
        projectBusy(run)?h('div',{style:row},...attempts.filter(x=>x.state==='waiting')
          .map((x,i)=>h('span',{style:tag,key:i},(people[x.id]||x.id)+' · '+projectPhaseName(x)))):null,
        run.code||failed.length?alerts([run.code&&reason(run.code),...failed.map(x=>
          (people[x.id]||x.id)+' '+projectPhaseName(x)+' · '+reason(x.code))].filter(Boolean).join(' · ')):null,
        votes.length?h('div',{style:row},
          h('b',null,'同意 '+agree.length+' / 3'),...votes.map(x=>h('span',{key:x.id,style:tag},
            (people[x.id]||x.id)+(x.agree===true?' 同意':' 有异议')))):null,
        ...issues.filter(x=>x.reason||x.text).map(x=>h('div',{key:x.id,style:pane},h('b',null,people[x.id]+' 的异议'),
          h(Reading,{text:x.reason||x.text}))),
        run.plan?h(Plan,{plan:run.plan}):null,
        editing||run.test?h('div',{style:inset},
          h('b',null,'副本与验收结果'),
          run.folder?h('div',null,note('本机位置'),h('code',{style:copyStyle},run.folder)):null,
          run.changes?.length?h('div',{style:pane},note('整份文件替换前后的总行数，非逐行差异。'),
            ...run.changes.map((x,i)=>h('div',{key:i,style:endRow},
            h('span',null,x.file),h('code',null,x.removed+' 行 → '+x.added+' 行')))):note('暂未记录文件变更。'),
          run.test?h('div',null,h('strong',null,run.test.ok===true?'自动检查通过':'自动检查未通过'),
            run.test.output?more('查看检查输出',h('div',{style:pane},run.test.output)):null):note('暂无检查结果。')):null,
        latest?more('本轮证据与三方发言 · '+latest.rows.length,
          run.folder&&!editing&&!run.test?note('本机副本 · '+run.folder):null,h(ProjectRound,{round:latest})):null,
        run.rounds.length>1?more('查看前 '+(run.rounds.length-1)+' 轮',
          ...run.rounds.slice(0,-1).map((r,i)=>h('details',{key:i},h('summary',{style:heading},'第 '+(i+1)+' 轮 · '+r.goal),
            r.studyRound?note('沿用第 '+r.studyRound+' 轮调查'):null,
            r.plan?h(Plan,{plan:r.plan}):null,
            r.test?more(r.test.ok?'本轮检查通过':'本轮检查未通过',h('div',{style:pane},r.test.output)):null,
            h(ProjectRound,{round:r})))):null)
    }
    function AuditComparison({comparison}){
      const labels={parallel:'并行审核',serial:'串行审核',compact:'精简审核'}
      const {caseCount,plans,recommended,localReplay}=comparison
      if(!Array.isArray(plans)||!Number.isSafeInteger(caseCount)||caseCount<=0)return null
      const measured=plans.filter(p=>p&&Object.hasOwn(labels,p.id))
      if(!measured.length)return null
      const count=value=>Number.isSafeInteger(value)&&value>=0?value.toLocaleString('zh-CN'):'未知'
      const elapsed=ms=>Number.isFinite(ms)&&ms>=0?(ms/1000).toLocaleString('zh-CN')+' 秒':'未知'
      return more('同一批问题，怎样审核更省',
        h('div',{style:projectGrid},
          note('实测同一批 '+count(caseCount)+' 个已知检查项。误放指有问题却通过，误退指通过标准已满足却被退回。'),
          ...measured.map(plan=>h('div',{key:plan.id,style:{...projectGrid,gap:4,borderTop:line,paddingTop:8}},
            h('div',{style:row},h('strong',null,labels[plan.id]),recommended===plan.id?badge('本批推荐'):null),
            note((plan.models?.map(id=>people[id]||id).join('、')||'模型未知')+' · 调用 '+count(plan.calls)+' 次'),
            h('div',null,'正确 '+count(plan.correct)+' / '+count(caseCount)+' · 误放 '+count(plan.falsePass)+
              ' · 误退 '+count(plan.falseReject)+' · 未判定 '+count(plan.unknown)),
            plan.readerUnknown?note('初审另有 '+count(plan.readerUnknown)+' 次未判定，不参与用量排名。'):null,
            h('div',null,'Token '+count(plan.tokens)+' · 实际耗时 '+elapsed(plan.wallMs)))),
          !recommended?note('没有两种方案同时满足全对、全程有判断且计量完整，暂不推荐更省的方案。'):null,
          localReplay?note('事后按规则重算，'+count(localReplay.matched)+' / '+count(caseCount)+
            ' 项与实测一致，未判定 '+count(localReplay.unknown)+' 项。只核对可量化的操作，不参与云端排名。'):null,
          note('耗时从开始计到结束。Token 是用量，实际费用取决于模型和套餐。比较结果只适用于相同的已知检查项，不会替代独立验收。')))
    }
    function Projects({initial}){
      const [list,setList]=useState(null)
      const [project,setProject]=useState('')
      const [run,setRun]=useState(null)
      const [review,setReview]=useState(null)
      const [pending,setPending]=useState(false)
      const [error,setError]=useState('')
      const [drafts,setDrafts]=useState({})
      const [changeRequest,setChangeRequest]=useState('')
      const [assignee,setAssignee]=useState({})
      const [modeKey,setModeKey]=useState('')
      const mark=useRef(0)
      const lock=useRef(false)
      const current=useRef(initial)
      const approved=run?.plan?.hash&&run.approved?.hash===run.plan.hash
      const failure=approved&&run.status==='failed'&&run.failureRepair?.remaining>0&&run.failureRepair.evidence&&
        !run.failureRepairExhausted?run.failureRepair:null
      const scope=failure?'return-'+run.id+'-'+run.revision:
        approved&&run.status==='complete'?'repair-'+run.id+'-'+run.plan.hash:''
      const amendment=run?.status==='disputed'&&!run.approved&&run.canAmend===true&&run.plan?.hash?
        'amend-'+run.id+'-'+run.plan.hash:''
      const amend=!!amendment&&changeRequest===amendment
      const filesFor=id=>(run?.plan?.files||[]).filter(file=>run.plan.owners?.[file]===id)
      const owners=scope?Object.keys(people).filter(id=>filesFor(id).length&&
        (!failure||(id!=='kimi'&&failure.owners.includes(id)))):[]
      const repair=owners.length>0&&scope!==changeRequest
      const suggested=owners.includes(failure?.suggestedOwner)?failure.suggestedOwner:''
      const selected=assignee.scope===scope?assignee.id:suggested
      const owner=owners.includes(selected)?selected:''
      const key=amend?amendment:repair?scope:run?'run-'+run.id:'project-'+project
      const text=drafts[key]??(repair&&failure?'请根据失败证据修正原实现，保留原测试并重新检查。':'')
      const amendmentError=amend&&(text.trim().length>650?'请把新增验收要求缩短到 650 字以内。':
        run.plan.acceptance?.includes(text.trim())?'原方案已有这条验收要求，请补充不同的内容。':'')
      const active=projectBusy(run)
      const maintenance=run?.mode==='maintenance'
      const ordinary=!maintenance
      const projectId=run?.project||project
      const chosen=list?.projects.find(p=>p.id===projectId)
      const maintenanceKey='maintain-'+projectId+'-'+chosen?.head
      const maintain=!run&&!!chosen&&modeKey===maintenanceKey
      const connected=id=>list?.profiles.some(p=>p.id===id&&p.ready)
      const enabled=Object.keys(people).every(connected)
      const editing=!!run?.approved
      const ready=run?.status==='ready'&&ballots(run).filter(x=>x.agree===true).length===3
      const recoverable=ordinary&&['interrupted','failed','stopped'].includes(run?.status)&&
        !run.failureRepairLocked&&!run.failureRepairExhausted&&!run.failureRepair
      const showError=e=>setError(projectErrors[e.message]||'暂时无法获取最新信息，请刷新核对记录。已发送的操作可能计费。')
      async function read(id,updateList=true){
        const seq=++mark.current
        current.current=id
        const [record,data]=await Promise.all([
          id?projectAPI({action:'get',id}):null,updateList?projectAPI({action:'list'}):null,
        ])
        if(seq!==mark.current)return
        if(record&&record.id!==id)throw Error('CHANGED')
        // Keep records from other workflows out of the general project controls.
        if(record?.mode!=null&&record.mode!=='maintenance')throw Error('MISSING')
        if(data)setList(data)
        setRun(record)
        return data
      }
      useEffect(()=>{
        read(initial).catch(showError)
        return ()=>{mark.current++}
      },[initial])
      useEffect(()=>{
        if(!active||pending||error)return
        const timer=setTimeout(()=>read(run.id,false).catch(showError),2400)
        return ()=>clearTimeout(timer)
      },[run,pending,error])
      async function attempt(fn){
        if(lock.current)return
        lock.current=true
        mark.current++
        setPending(true)
        setError('')
        setReview(null)
        try{await fn()}catch(e){showError(e)}
        finally{lock.current=false;setPending(false)}
      }
      function go(id){
        attempt(async()=>{
          setProject('')
          setRun(null)
          await read(id)
        })
      }
      function pick(){
        if(list?.picker!==true||review||run)return
        attempt(async()=>{
          try{
            // Only the owner-side Mac chooser receives a filesystem path.
            const {project:id}=await projectAPI({action:'pick'})
            if(id===null)return
            const updated=await read(null)
            if(!updated?.projects.some(p=>p.id===id))throw Error('MISSING')
            setProject(id)
          }catch(e){
            if(e.message!=='MISSING')throw e
            setError('所选文件夹不是受支持的 Git 仓库，或没有可用的已提交文件。请重新选择。')
          }
        })
      }
      function decide(action){
        // Snapshot the exact scope before asking for confirmation. Never
        // substitute another revision, plan, or draft in an in-flight click.
        if(action==='repair'&&(!repair||!owner||!text.trim()))return
        if(action==='amend'&&(!amend||!text.trim()||amendmentError))return
        const payload=action==='start'?{action,project,head:chosen.head,text:text.trim()}:
          {action,id:run.id,revision:run.revision,...(['approve','repair','amend'].includes(action)?{hash:run.plan.hash}:{}),
            ...(action==='repair'?{owner}:{}),...(['continue','repair','amend'].includes(action)?{text:text.trim()}:{})}
        setReview(payload)
      }
      function confirm(){
        const payload=review
        if(!payload||pending||!enabled)return
        attempt(async()=>{
          const explicit=payload.action==='maintain'
          const result=await projectAPI(explicit?{...payload,confirm:true}:payload)
          const id=payload.id||result.id
          if(!id)throw Error('MISSING')
          if(explicit){
            setDrafts(old=>({...old,[maintenanceKey]:undefined}))
            setModeKey('')
          }else if(payload.text)setDrafts(old=>({...old,[key]:''}))
          if(!run)setProject('')
          await read(id)
        })
      }
      function stop(){
        attempt(async()=>{
          await projectAPI({action:'stop',id:run.id})
          await read(run.id)
        })
      }
      const retryFix=review?.action==='retry'&&editing?run.repair:null
      const fixOwner=review?.action==='repair'?review.owner:retryFix?.owner
      const write=!!fixOwner||review?.action==='approve'||(review?.action==='retry'&&editing)
      const studyRound=recentRound(run)?.studyRound
      const revote=review?.action==='amend'||(review?.action==='retry'&&!editing&&studyRound)
      const price=review?.action==='maintain'?
        '最多 5 次云端任务派发。一次任务可能包含多次底层模型请求。':
        fixOwner?'只向 '+people[fixOwner]+' 派发最多 1 次纠错任务，随后重新运行自动检查。':
        revote?'沿用第 '+(studyRound||run.rounds.length)+' 轮调查，最多 3 次表决。三方同意后仍需你批准新方案才能修改副本。':
        write?'执行最多派发 3 次任务，操作仅限本机副本。':'最多派发 6 次任务，包括 3 次调查和 3 次表决。未经你批准不会修改副本。'
      const agreeLabel={start:'确认开始调查',continue:'确认继续调查',approve:'确认在副本中执行',retry:'确认恢复',
        repair:'确认纠错并复验',amend:'确认补充并重新表决',maintain:'确认授权副本修复'}
      const nextAction=amend?'amend':repair?'repair':run?'continue':'start'
      const nextLabel={amend:'核对补充验收',repair:'核对纠错范围',continue:'核对下一轮',start:'核对调查范围'}
      const compose=projectId&&ordinary&&!active&&!review&&!error
      return h('section',{'aria-label':'MAOE 项目协作',style:{...inset,width:'100%',boxSizing:'border-box',
          padding:'clamp(12px, 2vw, 20px)',borderRadius:18,textAlign:'left',fontSize:14,lineHeight:1.6,overflowWrap:'anywhere'}},
        h('div',{style:endRow},
          h('strong',{style:{fontSize:17}},'项目协作'),
          h('div',{style:row},
            run||project?button('全部项目',()=>go(null),false,{disabled:pending}):null,
            button('刷新项目',()=>attempt(()=>read(current.current)),false,{disabled:pending}))),
        error?alerts(error):null,
        pending?note('正在更新记录…'):null,
        !list&&!error&&!pending?note('正在加载项目…'):null,
        run?h('div',{style:endRow},badge(projectName(list,run.project)),
          h('a',{href:'/#maoe-project-'+run.id,target:'_blank',rel:'noopener noreferrer',style:muted},'独立打开记录 ↗')):null,
        !run&&list?h(ProjectList,{data:list,project,open:go,pick,change:id=>{setError('');setProject(id)},locked:pending||!!review}):null,
        run?.auditComparison?h(AuditComparison,{key:run.id,comparison:run.auditComparison}):null,
        maintenance?h(MaintenanceReport,{run}):run?h(ProjectReport,{run}):null,
        failure&&repair?h('div',{style:inset},
          h('strong',null,'退回原作者 · 还可退回 '+failure.remaining+' 次'),
          h('div',{'aria-label':'失败证据',style:pane},failure.evidence),
          note('将附上以上失败证据。原测试文件保持不变，修正后由宿主重新检查全部获批文件。')):null,
        !active&&run?.failureRepairLocked&&!failure?note(
          (run.failureRepairExhausted?'本轮退回次数已用完。':'原测试已锁定，当前记录无法继续退回。')+
          '请核对失败记录，必要时补充新要求，重新表决。'):null,
        active?button('停止后续任务',stop,false,{disabled:pending,style:{justifySelf:'start'}}):null,
        !active&&projectId&&list?h('div',{style:row},...list.profiles.map(p=>h('span',{key:p.id,style:muted,title:p.model},
          (people[p.id]||p.id)+' '+(p.ready?'就绪':'未就绪')))):null,
        !active&&projectId&&!enabled?note('需要三方均已登录后才能开始协作。'):null,
        ordinary&&!review&&!error&&run?.status==='ready'?(ready?button('批准方案',()=>decide('approve'),true,{disabled:pending||!enabled,
          style:{justifySelf:'start'}}):alerts('缺少方案标识或三方同意记录，不能批准。')):null,
        !review&&!error&&recoverable?button('从中断处恢复',()=>decide('retry'),true,{disabled:pending||!enabled,
          style:{justifySelf:'start'}}):null,
        compose&&!run&&chosen?h('div',{style:row},
          button('三方讨论',()=>setModeKey(''),!maintain,{'aria-pressed':!maintain,disabled:pending}),
          button('云端修复',()=>setModeKey(maintenanceKey),maintain,{'aria-pressed':maintain,disabled:pending})):null,
        compose&&maintain?h(MaintenanceForm,{project:chosen,draft:drafts[maintenanceKey],pending,enabled,
          update:draft=>setDrafts(old=>({...old,[maintenanceKey]:draft})),inspect:setReview}):
        compose?h('div',{style:{...projectGrid,borderTop:line,paddingTop:10}},
          amendment?h('div',{style:row},
            button('补充新要求',()=>setChangeRequest(''),!amend,{'aria-pressed':!amend,disabled:pending}),
            button('补充验收',()=>setChangeRequest(amendment),amend,{'aria-pressed':amend,disabled:pending})):null,
          owners.length?h('div',{style:row},
            button(failure?'退回原作者':'按原方案纠错',()=>setChangeRequest(''),repair,{'aria-pressed':repair,disabled:pending}),
            button('补充新要求',()=>setChangeRequest(scope),!repair,{'aria-pressed':!repair,disabled:pending})):null,
          repair?h('div',{style:projectGrid},
            note('仅处理原方案里没做对的地方。新增功能或改动其他文件，请选「补充新要求」重新进行三方表决。'),
            suggested?note('根据失败记录中的文件路径，建议退回 '+people[suggested]+'。可改选其他负责人，确认后才会派发。'):null,
            h('select',{style:field,'aria-label':'选择原负责人',value:owner,disabled:pending,
              onChange:e=>setAssignee({scope,id:e.target.value})},
              h('option',{value:''},'选择原负责人'),
              ...owners.map(id=>h('option',{key:id,value:id},people[id]+' · '+filesFor(id).length+' 个文件'))),
            owner?note('可修改的副本文件　'+filesFor(owner).join('、')):null):
            amend?note('只追加一条验收要求，保留目标、文件与分工。三方沿用原调查重新表决。'):
            run?note('补充新要求会基于原有副本重新调查和三方表决，原记录会保留。'):
            note('当前提交 '+shortHash(chosen?.head)+' · '+(chosen?.files??'未知')+' 个文件'),
          h('textarea',{rows:3,style:field,value:text,disabled:pending,
            'aria-label':amend?'新增验收要求':repair?'失败现象':run?'下一轮要求':'项目需求',
            placeholder:amend?'回应这条异议，怎样才算通过？':repair?'做了什么操作？实际发生了什么？按原方案应当怎样？':
              run?'你对当前方案或执行结果有什么补充？':'想解决什么问题？可以从一个还没想清楚的想法开始。',
            onChange:e=>setDrafts({...drafts,[key]:e.target.value})}),
          amend?(amendmentError?alerts(amendmentError):note(text.trim().length+' / 650 字')):null,
          h('div',{style:endRow},note('先核对范围和费用，确认后再派发。'),
            button(nextLabel[nextAction],()=>decide(nextAction),!run||!ready,
              {disabled:pending||!enabled||!text.trim()||!!amendmentError||(repair&&!owner)||(!run&&!chosen?.head)}))):null,
        review?h('div',{style:{...inset,background:'rgba(83,134,233,.065)'}},
          h('strong',null,projectName(list,projectId)),
          note('项目提交版本　'+(review.head||run.head)),
          review.action==='maintain'?h('div',{style:projectGrid},
            h(MaintenanceScope,{data:review}),
            note(maintenanceRoles),
            note('所选文件的完整源码将交给云端模型。请确认文件内容可以发送，且不含隐私或凭据。'),
            h('strong',null,'确认后直接授权云端修复副本，跳过方案表决。不会覆盖原仓库或发布。')):null,
          write&&run?.plan?.hash?note('已核对方案　'+run.plan.hash):null,
          review.action==='amend'?note('原方案标识　'+review.hash):null,
          review.action==='amend'?h('b',null,'仅追加以下验收要求，目标、文件与分工不变'):null,
          fixOwner?h('div',{style:projectGrid,'aria-label':'纠错文件范围'},
            h('b',null,people[fixOwner]+' 仅可修改以下副本文件'),
            ...filesFor(fixOwner).filter(file=>!retryFix?.patches||retryFix.patches.some(p=>p.path===file))
              .map(file=>h('code',{key:file,style:copyStyle},file)),
            retryFix?.text?h('div',{style:pane},retryFix.text):null,
            note('复验　'+(run.plan.test||'计划中的自动检查'))):null,
          review.text?h('div',{style:pane},review.text):null,
          write?note('按方案 '+shortHash(run.plan?.hash)+' 在本机副本内修改和检查，不会覆盖原始仓库。'):null,
          h('div',null,price),
          note((fixOwner?'仅向所选负责人发送失败现象和项目资料。':'将向三方发送需求和项目资料。')+
            '模型调用可能计费或消耗套餐额度，工具工作期间可能追加推理。'+
            (review.action==='retry'?'上一次未完成的请求也可能计费。':'')),
          h('div',{style:row},
            button(agreeLabel[review.action],confirm,true,{disabled:pending||!enabled}),
            button('取消确认',()=>setReview(null),false,{disabled:pending}))):null)
    }

    function CommandCard({node,transfer}) {
      const match=/^MAOE ([0-9a-f-]{36})$/.exec(node.outcome?.text||'')
      if(!node.outcome)return h('p',{role:'status'},'正在收集协作资料…')
      if(node.outcome.kind==='success'){
        if(node.outcome.text==='MAOE projects')return h(Projects)
        const project=/^MAOE project ([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$/.exec(node.outcome.text||'')
        if(project)return h(Projects,{key:project[1],initial:project[1]})
      }
      if(node.outcome.kind!=='success'||!match)return h('p',{role:'alert'},node.outcome.text||'未取得协作记录。')
      return h(Room,{key:match[1],id:match[1],transfer})
    }

    // A deep link is a local read, not a submission. Keep the user's ordinary
    // conversation and composer untouched until they explicitly transfer text.
    function Dock({input,transfer,choose}){
      const read=()=>/^#maoe-((?:project-)?[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$/.exec(location.hash)?.[1]
      const [id,setId]=useState(read)
      const [message,setMessage]=useState('')
      useEffect(()=>{
        const sync=()=>setId(read())
        window.addEventListener('hashchange',sync)
        return ()=>window.removeEventListener('hashchange',sync)
      },[])
      const mode=/^\/maoe\s+(explore|build|inspect)\b/.exec(input.draft)?.[1]
      function close(){
        if(read()===id)history.replaceState(history.state,'',location.pathname+location.search)
        setId(null)
      }
      if(!id&&!mode)return null
      return h('div',{style:{width:'calc(100% - 36px)',margin:'0 auto',maxHeight:'53dvh',overflowY:'auto',
          flexShrink:0,background:'var(--dsw-alias-bg-base,Canvas)',color:'var(--dsw-alias-label-primary,CanvasText)',borderRadius:12}},
        id?h('div',null,
          h('div',{style:{...row,justifyContent:'space-between',marginBottom:6,position:'sticky',top:0,zIndex:1,background:'var(--dsw-alias-bg-base,Canvas)'}},
            note(id.startsWith('project-')?'项目协作 · 本机记录':'本机协作记录 · 仅在此处查看'),button('关闭记录',close)),
          id.startsWith('project-')?h(Projects,{key:id,initial:id.slice(8)}):
            h(Room,{id,key:id,transfer:text=>{transfer(text);close()}})):null,
        mode?h('div',{style:{...row,padding:'5px 0'}},h('strong',null,modes[mode][0]),
          note('本次消息 · 确认后才调用模型'),
          button('切回普通对话',()=>choose('normal').catch(e=>setMessage(e.message))),
          message?alerts(message):null):null)
    }

    const people={deepseek:'DeepSeek',kimi:'Kimi',codex:'Codex'}
    const stage={blind:'独立判断',challenge:'交叉质疑',synthesis:'综合建议',follow:'追问回复'}
    function phaseName(item,room){
      if((room.mode==='build'||room.rounds.find(r=>r.index===item.round)?.transfer)&&item.phase!=='follow'){
        return {blind:'初稿',challenge:'审稿',synthesis:'修订稿'}[item.phase]||item.phase
      }
      return stage[item.phase]||item.phase
    }
    const statusText={running:'进行中',cancelled:'已停止',interrupted:'已中断',complete:'已完成',review:'待核对',partial:'部分未完成',timeout:'已超时'}
    const messages={
      BUSY:'另一项任务正在运行，稍后再试。',STALE:'确认已过期，请重新核对。',CHANGED:'讨论已更新，请刷新这条记录。',
      MISSING:'找不到记录，可能已被删除。',INPUT:'请检查追问，最多 4,500 字节。',ROUTES:'有通道未就绪，请检查登录。',
      STORAGE:'材料或记录暂时不可用。',LOGIN:'请从启动器打开已登录的 DeepSeek Harness。',
    }
    const field={width:'100%',minWidth:0,border:line,borderRadius:10,padding:'8px 10px',
      font:'inherit',lineHeight:1.6,background:'transparent',color:'inherit',boxSizing:'border-box'}
    const pane={maxHeight:'min(38dvh,390px)',overflowY:'auto',padding:'4px 6px 4px 0',...copyStyle}
    const heading={cursor:'pointer',fontWeight:550,fontSize:13,padding:'5px 0'}
    const note=text=>h('div',{style:{...muted,...copyStyle}},text)
    const alerts=text=>h('p',{role:'alert',style:{fontSize:13,lineHeight:1.55,color:'var(--dsw-alias-label-primary,inherit)'}},text)
    const more=(label,...content)=>h('details',null,h('summary',{style:heading},label),...content)
    const total=rows=>rows.reduce((n,x)=>n+(x.input||0)+(x.output||0),0).toLocaleString('zh-CN')
    function download(name,text,type='text/markdown'){
      saveBlob(name,new Blob([text],{type:type+';charset=utf-8'}))
    }
    function saveBlob(name,blob){
      const url=URL.createObjectURL(blob)
      const a=document.createElement('a')
      a.href=url
      a.download=name
      try{a.click()}finally{setTimeout(()=>URL.revokeObjectURL(url),2500)}
    }
    function materials(room,keys=null){
      const sources=keys?room.sources.filter(s=>keys.includes(s.key)):room.sources
      return more((keys?'本条可见材料':'核对资料和读取范围')+' · '+sources.length,
        h('div',{style:pane},
          ...sources.map(x=>h('details',{key:x.key},
            h('summary',{style:heading},x.key+'  '+x.title),
            note(x.locator),h('div',{style:copyStyle},x.excerpt),
            x.kind==='web'&&/^https:\/\//i.test(x.url)?h('a',{target:'_blank',href:x.url,rel:'noreferrer noopener'},'打开原文 ↗'):null))))
    }
    function Preview({data,confirm,back,pending}){
      const missing=data.profiles.some(p=>!p.ready)
      return h('div',{style:{display:'grid',gap:8,minWidth:0}},
        h('strong',null,'请核对本轮协作'),
        data.transfer?h('strong',null,'据此协作创作 · 隔离初稿、复核和修订'):null,
        data.follow||data.transfer?h('div',{style:pane},data.question):null,
        h('div',null,...data.profiles.map(p=>h('div',{style:row,key:p.id},h('b',null,people[p.id]),note(p.model+' · '+(p.ready?'已连接':'未就绪'))))),
        data.context?more('本次上下文与发言节选',h('div',{style:pane},data.context)):null,
        note(data.resume?'只补发未完成的任务。先前调用可能计费。':data.follow?'追问会带入原问题、资料和近期发言节选。单方回复可能进入后续三方对话。':'将发送脱敏问题和材料节选。请先核对私人信息。后续任务会带入前序发言节选。'),
        data.abandons?alerts('追问会关闭上一轮的补发入口。'):null,
        h('div',{style:{fontSize:13,lineHeight:1.6}},
          '最多 '+data.limit+' 次任务派发。可能扣费或消耗订阅额度。',
          data.transfer||(!data.follow&&['inspect','build'].includes(data.mode))?'原生工具可能产生额外推理和费用。':''),
        h('div',{style:row},
          button(missing?'有通道未就绪':'确认协作',confirm,true,{disabled:pending||missing}),
          button('返回',back,false,{disabled:pending})))
    }

    // DSH understands untrusted Markdown but normally activates links and
    // fetches remote images. Give the parser only a non-navigable subset.
    // No delegated file, code, preview or network capabilities in this tree.
    const labels={code:{copyLabel:'复制代码',copiedLabel:'已复制'},footnotes:'脚注'}
    function literal(text){
      // Permit the project's inert [S1] and [W2] references, except when
      // used as labels, definitions, or images. Exclude GFM autolinks,
      // angle brackets, entities, TeX, escapes and URI-bearing inline code.
      return /[<@\\$]|&(?:#|[a-z])|www\.|(?:https?|ftp):|!\[|\]\s*[:(]/i.test(text)
        ||text.replace(/\[[SW]\d+\]/g,'').includes('[')
        ||/^(?:[ \t]*>){40}/m.test(text)
    }
    function Reading({text}){
      // Keep fenced examples intact even when some lines are unsafe. A
      // literal paragraph must never be parsed together with another one.
      const pieces=literal(text)&&!/(?:```|~~~)/.test(text)?text.split(/\n[ \t]*\n+/):[text]
      if(pieces.length>320)return h('div',{style:copyStyle},text)
      return h(MarkdownDelegateProvider,null,
        h('div',{style:{whiteSpace:'normal',display:'grid',gridTemplateColumns:'minmax(0,1fr)',gap:'0.85em'}},
          ...pieces.map((part,key)=>literal(part)?h('div',{key,style:copyStyle},part):
            h(MarkdownText,{key,text:part,labels,omitHtml:true}))))
    }
    function Post({item,room,ask,transfer,disabled,select}){
      const [draft,setDraft]=useState(null)
      const [raw,setRaw]=useState(false)
      const [error,setError]=useState('')
      const prose=useRef(null)
      const tools=item.tools||[]
      const round=room.rounds.find(r=>r.index===item.round)
      const artifact=tools.some(t=>t.name==='save_draft'&&t.file==='artifact.md'&&t.ok===true)
      const filtered=artifact&&item.redacted===true
      const rows=room.rounds.flatMap(r=>r.rows)
      const target=item.target&&rows.find(x=>x.seq===item.target.seq&&x.text)
      const response=rows.find(x=>x.target?.seq===item.seq&&x.text)
      const read=(item.reads||[]).map(n=>'#'+n+((item.shortened||[]).includes(n)?' 节选':'')).join('、')
      function edit(){
        select(item.seq)
        const sel=window.getSelection()
        const partial=sel?.rangeCount&&prose.current?.contains(sel.getRangeAt(0).commonAncestorContainer)?sel.toString():''
        setDraft(partial.trim()||item.text)
        setError('')
      }
      function carry(){
        try{transfer(draft.trim());setDraft(null)}
        catch(e){setError(e.message)}
      }
      return h('div',{style:{display:'grid',gap:9,minWidth:0}},
        h('div',{style:row},
          h('strong',null,'#'+item.seq+'  '+people[item.id]),note(phaseName(item,room)),
          target?button('对照 #'+target.seq+' '+people[target.id],()=>select(target.seq)):null,
          response?button('查看 #'+response.seq+' '+people[response.id]+' 的质疑',()=>select(response.seq)):null,
          item.text?note(total([item])+' tokens'+(!item.input||!item.output?'（部分未知）':'')):null,
          item.text?button(raw?'阅读排版':'显示原文',()=>setRaw(!raw),false,{style:{marginLeft:'auto',fontSize:12,padding:'3px 7px'}}):null),
        round?.transfer?note('本轮创作要求　'+round.question):item.phase==='follow'?note('你的追问　'+round?.question):null,
        item.warnings?.length?alerts(item.warnings.join(' · ')):null,
        target?more('展开被回应的原文 · #'+target.seq,h('div',{style:pane},h(Reading,{text:target.text}))):null,
        item.text?h('div',{ref:prose,style:{...pane,fontSize:15},tabIndex:0,'aria-label':'发言全文'},
          raw?item.text:h(Reading,{text:item.text})):
          note(item.state==='waiting'?'正在处理…':'任务未完成 · '+(item.code||'用量未知')),
        more('查看工具、上下文和用量'+(tools.length?' · '+tools.length+' 条工具记录':''),
          note([item.model,item.effort,item.runtime].filter(Boolean).join(' · ')),
          note('通道回执型号　'+(item.responseModel||'未单独提供')),
          note('输入 '+(item.input??'未知')+'　输出 '+(item.output??'未知')+' tokens'+(item.ms?'　'+(item.ms/1000).toFixed(1)+' 秒':'')),
          note('已读发言　'+(read||'无前文')),
          note('引用编号　'+(item.cited?.join(' · ')||'无')),
          ...tools.map((t,i)=>h('div',{style:muted,key:i},(t.ok?'成功':'失败')+' · '+t.name+' · '+t.file)),
          materials(room,item.evidence||[])),
        filtered?note('本机隐私过滤已修改正文。记录与下载均为脱敏副本，未修改你的项目。'):
          artifact?note('已在隔离目录保存 artifact.md，内容保存在此记录中。未修改你的项目。'):null,
        item.text?h('div',{style:row},
          button('追问此条',()=>ask(item),true,{disabled}),
          button('带回普通聊天',edit,false,{onMouseDown:e=>e.preventDefault()}),
          button(filtered?'另存脱敏副本':artifact?'另存 artifact.md':'下载全文',
            ()=>download(filtered?'artifact.redacted.md':artifact?'artifact.md':'maoe-'+item.id+'-'+item.seq+'.md',item.text))):null,
        draft===null?null:h('div',{style:{display:'grid',gap:6}},note('选取或编辑希望保留的段落。仅放入原生输入框，不自动发送。'),
          h('textarea',{'aria-label':'带回普通聊天的内容',style:field,rows:5,value:draft,onChange:e=>setDraft(e.target.value)}),
          error?alerts(error):null,h('div',{style:row},button('放入聊天草稿',carry,true,{disabled:!draft.trim()}),button('取消',()=>setDraft(null)))))
    }
    async function research(action,payload,signal){
      const result=await fetch('/maoe/api/research',{method:'POST',redirect:'error',signal,
        headers:{'Content-Type':'application/json','X-MAOE-Request':'research'},body:JSON.stringify({action,...payload})})
      if(result.status===401||result.status===403)throw Error('LOGIN')
      const data=await result.json()
      if(!result.ok)throw Error(data.error)
      return data
    }
    function errorText(e){
      return messages[e.message]||'暂时无法连接，请刷新记录核对状态。已经发送的请求可能计费。'
    }
    function Room({id,transfer}){
      const [room,setRoom]=useState(null)
      const [deleted,setDeleted]=useState(false)
      const [preview,setPreview]=useState(null)
      const [pending,setPending]=useState(false)
      const [error,setError]=useState('')
      const [selection,setSelection]=useState(null)
      const [person,setPerson]=useState('all')
      const [focus,setFocus]=useState(null)
      const [question,setQuestion]=useState('')
      const [asking,setAsking]=useState(false)
      const box=useRef(null)
      const cycle=useRef(0)
      const lock=useRef(false)
      const current=room?.rounds.at(-1)
      const active=current?.status==='running'
      const waiting=active||pending
      const rows=room?.rounds.flatMap(r=>r.rows)||[]
      const attempts=room?.rounds.flatMap(r=>(r.attempts||[]).flatMap(a=>a.rows))||[]
      const rowShown=rows.find(r=>r.seq===selection)||rows.findLast(r=>r.text)||rows.at(-1)
      const canResume=['cancelled','timeout','partial','interrupted'].includes(current?.status)
      const info=modes[current?.mode||room?.mode]||modes.explore
      const common={id,version:room?.rounds.length}
      const showError=e=>setError(errorText(e))
      const refresh=async()=>{
        const token=++cycle.current
        const data=await research('get',{id})
        if(token===cycle.current)setRoom(data)
      }
      useEffect(()=>{
        refresh().catch(showError)
        return ()=>{cycle.current++}
      },[id])
      useEffect(()=>{
        if(!active||pending)return
        const timer=setTimeout(()=>refresh().catch(showError),2000)
        return ()=>clearTimeout(timer)
      },[room,pending])
      async function attempt(fn){
        if(lock.current)return
        lock.current=true
        setError('')
        setPending(true)
        try{await fn()}catch(e){showError(e)}
        finally{lock.current=false;setPending(false)}
      }
      const reload=()=>attempt(async()=>{
        setPreview(null)
        await refresh()
      })
      const prepare=payload=>attempt(async()=>setPreview(await research('preview',payload)))
      const start=()=>attempt(async()=>{
        const ticket=preview.ticket
        setPreview(null)
        await research('start',{ticket})
        setSelection(null)
        setFocus(null)
        setQuestion('')
        setAsking(false)
        await refresh()
      })
      const stop=()=>attempt(async()=>{
        await research('stop',{id})
        await refresh()
      })
      const discard=()=>{
        if(current||!window.confirm('永久删除这份本机协作草稿和已收集的材料？原始项目文件不会改动。'))return
        attempt(async()=>{
          await research('delete',{id,draftOnly:true})
          cycle.current++
          setPreview(null)
          setRoom(null)
          setDeleted(true)
        })
      }
      function ask(item){
        setPerson(item?.id||'all')
        setFocus(item?.seq||null)
        setAsking(true)
        setTimeout(()=>box.current?.focus(),0)
      }
      const retry=h('div',{style:row},alerts(error),button('刷新记录',reload,false,{disabled:pending}))
      if(deleted)return h('section',{'aria-label':'MAOE 协作'},
        h('span',{role:'status'},'协作草稿已删除。没有调用模型或发送聊天消息。'))
      if(!room)return error?retry:note('正在打开本机协作记录…')
      const billed=[...rows,...attempts]
      const showNotes=room.notices?.join('\n')
      const creating=person==='create'&&Boolean(focus)
      const questionControls=h('div',{style:{display:'grid',gap:7}},
        h('div',{style:row},
          h('b',null,focus?'追问 #'+focus:'接着讨论'),
          h('select',{style:{...field,width:'auto'},'aria-label':'选择回应者',value:person,onChange:e=>setPerson(e.target.value),disabled:waiting},
            ...Object.entries({all:'三方分别回应',...people,...(focus?{create:'据此协作创作'}:{})}).map(([id,label])=>h('option',{value:id,key:id},label)))),
        creating?note('优先参考 #'+focus+' 和已有材料，起草、复核并修订一份作品。不会写入原项目。'):null,
        h('textarea',{'aria-label':'继续讨论',placeholder:creating?'希望做出什么？请写下内容、格式和验收要求…':'补充你的想法，或指定新的回答格式…',style:field,
          rows:3,value:question,ref:box,onChange:e=>setQuestion(e.target.value),disabled:waiting}),
        h('div',{style:row},
          button(creating?'核对创作要求':'核对追问',()=>prepare({...common,focus,text:question,
            ...(creating?{person:'all',transfer:true}:{person})}),true,{disabled:waiting||!question.trim()}),
          button('收起',()=>setAsking(false),false,{disabled:waiting})))
      return h('section',{'aria-label':'MAOE 协作',style:{width:'100%',boxSizing:'border-box',
          display:'grid',gap:11,gridTemplateColumns:'minmax(0,1fr)',border:line,padding:'clamp(12px, 2vw, 20px)',
          borderRadius:18,textAlign:'left',fontSize:14,lineHeight:1.6,overflowWrap:'anywhere',marginBottom:10}},
        h('div',{style:{...row,justifyContent:'space-between'}},
          h('div',{style:row},h('strong',{style:{fontSize:17}},info[0]),
            h('span',{role:'status',style:{fontSize:12,fontWeight:500,background:'rgba(90,135,246,.11)',borderRadius:7,padding:'2px 7px'}},
              current?statusText[current.status]:'草稿 · 未调用模型')),
          current?note(total(billed)+' tokens'+(billed.some(r=>!r.input||!r.output)?'（部分未知）':'')):null),
        current?more(room.title+' · 原问题与材料',h('div',{style:pane},room.query),note(showNotes),materials(room)):
          h('div',null,h('div',{style:{...pane,maxHeight:'19dvh'}},room.query),note(showNotes),materials(room)),
        !current&&!preview?h('div',null,note(info[1]),note('仅使用当前需求和资料。普通对话历史不会自动发给三方。')):null,
        !current&&!preview?h('div',{style:row},
          button('核对本轮',()=>prepare({draft:id}),true,{disabled:waiting}),
          button('删除草稿',discard,false,{disabled:waiting})):null,
        active?h('div',{style:row},
          h('span',null,'本轮已返回 '+current.rows.filter(r=>r.state==='returned').length+' / '+current.limit),
          button('停止后续调用',stop,false,{disabled:pending}),
          note('保持本机服务运行。已发出的调用可能计费。')):null,
        attempts.length?more('中断记录 · '+attempts.length,note(attempts.map(a=>people[a.id]+'  '+(a.code||'调用未完成')+' · '+
          (a.input&&a.output?total([a])+' tokens':'用量未知')).join('\n'))):null,
        rows.length?h('div',{style:{...row,gap:6,maxHeight:'145px',overflow:'auto'}},
          ...rows.map(x=>button('#'+x.seq+' '+people[x.id]+' · '+(x.state==='waiting'?'进行中':x.state==='failed'?'失败':phaseName(x,room)),
            ()=>setSelection(x.seq),x===rowShown,{key:x.seq,'aria-pressed':x===rowShown,style:{fontSize:12,padding:'5px 8px'}}))):null,
        rowShown?h(Post,{key:rowShown.seq,item:rowShown,room,ask,transfer,select:setSelection,disabled:waiting||!!preview}):null,
        preview?h(Preview,{data:preview,confirm:start,back:()=>setPreview(null),pending}):null,
        current&&!active&&!preview?h('div',{style:row},
          !asking?button('接着讨论',()=>ask(null),false,{disabled:pending}):null,
          canResume?button('从中断处继续',()=>prepare({...common,resume:true}),false,{disabled:pending}):null,
          button('导出完整记录',()=>download('maoe-'+id+'.json',JSON.stringify(room,null,2),'application/json')),
          button('刷新',reload,false,{disabled:pending})):null,
        asking&&!preview&&!active?questionControls:null,
        error?retry:null)
    }

    return {
      inject: ['slots', 'layout', 'sessions', 'uiConversation', 'conversation', 'inputTriggers'],
      apply(ctx) {
        const inject=sessionId=>sessionTools(ctx,sessionId)
        // Ordinary command receipts alone don't open the transcript in a
        // blank Session. Project a heading from the same event, like /goal.
        // Raw arguments stay out of the log and the default model history.
        ctx.uiConversation.events.register({
          kind:'maoe-action', target:'chat',
          match:event=>event.type==='command/run'&&event.data.name==='maoe'
            ?{id:String(event.data.commandId),role:'start'}:null,
          start:(_,match)=>({time:match.event.time,seq:match.event.seq}),
          update:ctx=>ctx.state,
          buildViewNode:ctx=>!ctx.state?null:{
            key:ctx.key,kind:'maoe-action',id:ctx.id,target:'chat',anchorSeq:ctx.state.seq-0.1,
            location:ctx.start?.location||{kind:'unresolved'},visibility:'visible',data:ctx.state,
          },
        })
        ctx.slots.inject('conversation.chat.node',()=>ctx.slots.register({
          name:'conversation.chat.node',key:'maoe-action',
        },({node})=>h('div',{style:{...row,marginTop:12}},
          h(Icon),h('b',null,'MAOE · 协作'),h('time',{style:muted},
            new Date(node.data.time).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})))))
        ctx.slots.inject('conversation.input.left',()=>ctx.slots.register({
          name:'conversation.input.left',id:'maoe-mode',order:5,inject,
        },ModePicker))
        ctx.slots.inject('conversation.input.dock',()=>ctx.slots.register({
          name:'conversation.input.dock',id:'maoe-link',order:5,inject,
        },Dock))
        ctx.slots.inject('conversation.chat.commandview',()=>ctx.slots.register({
          name:'conversation.chat.commandview',key:'maoe',inject,
        },CommandCard))
        const research = 'maoe-research'
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: research, order: 9, label: 'MAOE · 研究与讨论',
        }, Icon))
        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main', key: research,
        }, function Research() {
          return h('iframe', {title: 'MAOE 研究与讨论', src: '/maoe/research.html',
            style: {display:'block', width:'100%', height:'100%', border:0, flex:1, minHeight:0}})
        }))
        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main', key: panel,
          inject: () => ({
            open() {
              // Back navigation should restore the conversation, not redirect again.
              ctx.layout.selectPanel(null)
              try { window.sessionStorage.removeItem(handoff) } catch {}
              window.location.assign(destination)
            },
          }),
        }, OpenDelivery))
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: panel, order: 10, label: 'MAOE · 自动交付',
        }, Icon))
        const projects = 'maoe-projects'
        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main', key: projects,
          inject: () => ({open() {
            ctx.layout.selectPanel(null)
            window.location.assign('/maoe/projects.html')
          }}),
        }, OpenDelivery))
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: projects, order: 8, label: 'MAOE · 项目调度',
        }, Icon))
        const replies = 'conversation.chat.assistant-actions'
        ctx.slots.inject(replies, () => ctx.slots.register({
          name: replies, id: 'maoe-handoff', order: 20,
          inject: sessionId => ({
            // Read only on a user's click. Mirror DSH's Copy action: a settled
            // turn's visible text blocks, never reasoning, tool calls or history.
            readReply(messageId) {
              const binding = ctx.sessions.binding(sessionId)
              if (!binding || messageId == null) return ''
              const chat = ctx.uiConversation.binding(binding).target('chat').getSnapshot()
              const tail = chat?.nodes.values().find(node =>
                node.kind === 'turn-tail' && node.data.closing?.finalNode.messageId === messageId)
              return tail?.data.closing.blocks.filter(b => b.kind === 'text')
                .map(b => b.text).join('').trim() || ''
            },
          }),
        }, ReplyAction))
      },
    }
  },
});
