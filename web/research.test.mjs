// In-memory Jobs, Storage and model receipts. No provider, login or Internet access.
import test from 'node:test'
import assert from 'node:assert/strict'
import {setImmediate as tick} from 'node:timers/promises'
import {createResearch, gather} from './research.mjs'
import {compose, reviewResponse, selectSources} from './dialogue.mjs'

const ids=['deepseek','kimi','codex']
const targets=['@Kimi #2','@Codex #3','@DeepSeek #1']
const goal='请比较两个版本与现实反馈。'
const local={title:'alpha/README.md',kind:'doc',locator:'alpha/README.md:1-8 (01234567)',excerpt:'设计意图是让人回看一个真实片段。'}
const publicItem={title:'Research',kind:'web',locator:'Public study',excerpt:'A group study is not an individual preference.',url:'https://example.invalid/study'}
const material={title:'访谈',query:goal,notices:[],sources:selectSources([local],[publicItem])}

async function setup(t,{change,initial=new Map(),collect,occupied}={}){
  const log=[], writes=[], jobs=[], records=structuredClone(initial)
  const profiles=ids.map(id=>({id,model:'model-'+id,provider:'fixture-'+id,ready:true,deepEffort:'high'}))
  const store={
    async keys(){return [...records.keys()]},
    async read(key){return structuredClone(records.get(key))},
    async write(key,value){
      writes.push(structuredClone(value))
      records.set(key,structuredClone(value))
    },
    async remove(key){records.delete(key)},
    start(title,worker){
      const id='job-'+(jobs.length+1)
      const controller=new AbortController()
      const done=Promise.resolve().then(()=>worker(controller.signal,id))
      const job={id,title,controller,done}
      jobs.push(job)
      return job
    },
    stop(id){jobs.find(job=>job.id===id)?.controller.abort()},
  }
  const engine={profiles,async dispatch(id,prompt,signal,options){
    const n=log.length+1
    log.push({id,prompt,options})
    const target=targets[n-4]||''
    const reply={...profiles.find(p=>p.id===id),text:target+' 观点-'+n+' [S1] [W1]',code:null,
      input:n*100,output:n*10,ms:n*5,responseModel:n===2?'returned-kimi':null}
    return {...reply,...await change?.({n,id,signal})}
  }}
  const f={log,writes,jobs,records,profiles,engine,now:100}
  const api=await createResearch({engine,store,clock:()=>f.now,occupied,
    collect:collect|| (async()=>structuredClone(material))})
  f.api=api
  t.after(()=>api.close())
  f.ask=api.request
  f.preview=(args={})=>api.request({action:'preview',text:goal,...args})
  f.start=({ticket})=>api.request({action:'start',ticket})
  f.get=id=>api.request({action:'get',id})
  f.finish=async id=>{
    await jobs.at(-1).done.catch(()=>{})
    await tick()
    assert.equal(api.busy(),false)
    return f.get(id)
  }
  return f
}

test('未授权路径在公开搜索前剔除，材料、用户补充、模型回复均脱敏',async t=>{
  const marker='/Users/test-secret-person/project'
  const raw='只讨论体验\n'+marker+'\n联系 fixture@example.invalid'
  const leak=/test-secret-person|fixture@example|13900000000|sk-synthetic_value_only/
  const collect=(text,roots,options)=>gather(text,roots,{...options,web:async query=>{
    assert.doesNotMatch(query,leak)
    return {sources:[{...publicItem,excerpt:'待复核\n'+marker}],notices:['fixture@example.invalid']}
  }})
  const f=await setup(t,{collect,change:()=>({text:'建议复核 [W1] 13900000000'})})
  const pre=await f.preview({text:raw})
  assert.equal(pre.material.scanned,0)
  assert.equal(pre.material.fetched,1)
  assert.doesNotMatch(JSON.stringify(pre),leak)
  const {id}=await f.start(pre)
  await f.finish(id)
  await f.start(await f.preview({id,version:1,person:'kimi',text:raw+'\nsk-synthetic_value_only'}))
  await f.finish(id)
  assert.equal(f.log.length,8)
  assert.doesNotMatch(JSON.stringify([f.log,f.writes]),leak)
})

function readers(f,deny){
  const seen=[]
  f.engine.work=async(id,work)=>{
    seen.push({id,work})
    const profile=f.profiles.find(x=>x.id===id)
    const tools=['TASK.md','SOURCES.md'].map(file=>({name:'read',file,ok:true}))
    if(work.artifact)tools.push({name:'save_draft',file:'artifact.md',ok:true})
    return {...profile,tools:deny===id?[]:tools,runtime:'test',input:20,output:10,
      text:(id==='codex'?'草稿':'@Codex #1 复核')+' [S1] '+seen.length}
  }
  return seen
}

test('原生命令保留多行，重开草稿仍要一次性确认。查证缺工具回执，阻断交叉阶段',async t=>{
  const f=await setup(t,{collect:async text=>({...material,query:text})})
  const id=await f.api.command(' inspect 需求\n第二行')
  assert.equal(f.jobs.length,0)
  assert.equal((await f.ask({action:'list'})).rooms.length,0)
  assert.equal((await f.ask({action:'list'})).drafts[0].id,id)
  assert.equal((await f.get(id)).query,'需求\n第二行')
  const second=await setup(t,{initial:f.records})
  const calls=readers(second,'kimi')
  await assert.rejects(second.api.command('recent'),{code:'MISSING'})
  await assert.rejects(second.preview({id,version:0,text:'不接受草稿追问',person:'kimi'}),{code:'CHANGED'})
  const p=await second.preview({draft:id})
  assert.equal(p.limit,7)
  assert.equal(p.mode,'inspect')
  assert.equal(calls.length,0)
  assert.equal((await second.start(p)).id,id)
  const r=await second.finish(id)
  assert.equal(r.rounds[0].status,'partial')
  await assert.rejects(second.ask({action:'delete',id,draftOnly:true}),{code:'CHANGED'})
  assert.equal(r.rounds[0].rows[1].code,'TOOL_DENIED')
  assert.equal(calls.length,3)
  assert.equal(second.log.length,0)
  await assert.rejects(second.start(p),{code:'STALE'})
  assert.equal(await second.api.command('recent'),id)
  assert.equal(await second.api.command('open '+id),id)
  const third=await setup(t,{initial:second.records})
  const missing=readers(third)
  const q=await third.preview({id,version:1,resume:true})
  assert.equal(q.limit,5)
  await third.start(q)
  const end=await third.finish(id)
  assert.deepEqual(missing.map(m=>m.id),['kimi'])
  assert.equal(third.log.length,4)
  assert.equal(end.rounds[0].rows.length,7)
  assert.equal(end.rounds[0].attempts[0].rows.length,1)
})

test('协作创作在隔离环境写初稿、平行复核、修订，审稿互相不可见',async t=>{
  const f=await setup(t)
  const calls=readers(f)
  const id=await f.api.command('build 写一个演示文件')
  const p=await f.preview({draft:id})
  assert.equal(p.limit,4)
  await f.start(p)
  const r=await f.finish(id)
  assert.equal(r.rounds[0].status,'complete')
  assert.deepEqual(calls.map(x=>x.id),['codex','kimi','deepseek','codex'])
  assert.deepEqual(calls.map(x=>x.work.deep),[false,false,false,false])
  assert.deepEqual(calls.map(x=>x.work.artifact),[true,false,false,true])
  assert.deepEqual(r.rounds[0].rows.map(x=>x.reads),[[],[1],[1],[1,2,3]])
  assert.equal(f.log.length,0)
  assert.match(calls[3].work.task,/@Codex #1 复核/)
})

test('长初稿必须在审阅和修订时保留结尾，稿件太长时阻断后续派发',async t=>{
  for(const length of [7000,17500]){
    const f=await setup(t)
    const calls=readers(f)
    const initial=f.engine.work
    f.engine.work=async(id,work)=>{
      const result=await initial(id,work)
      if(calls.length===1)result.text='[S1] '+'文'.repeat(length)+'END OF DRAFT'
      return result
    }
    const id=await f.api.command('build 写长稿')
    await f.start(await f.preview({draft:id}))
    const round=(await f.finish(id)).rounds.at(-1)
    if(length===7000){
      assert.equal(calls.length,4)
      for(const {work} of calls.slice(1))assert.ok(work.task.includes('END OF DRAFT'))
    }else{
      assert.equal(calls.length,1)
      assert.equal(round.rows[1].code,'DRAFT_TOO_LONG')
    }
  }
})

test('下载作品保留原始空白，脱敏副本必须有提示与独立指纹',async t=>{
  const f=await setup(t)
  readers(f)
  const initial=f.engine.work
  f.engine.work=async(id,work)=>{
    const result=await initial(id,work)
    if(work.artifact)result.text=work.task.includes('完整定稿')?'[S1] token = demo\n':'[S1] 原文\n'
    return result
  }
  const id=await f.api.command('build 创作')
  await f.start(await f.preview({draft:id}))
  const round=(await f.finish(id)).rounds.at(-1)
  assert.equal(round.rows[0].text,'[S1] 原文\n')
  assert.equal(round.status,'review')
  assert.equal(round.rows[3].redacted,true)
  assert.equal(round.rows[3].fingerprints['artifact.redacted.md'].length,64)
  assert.doesNotMatch(round.rows[3].text,/demo/)
})

test('已完成发言转创作必须带有效选择，保留新要求、来源和原发言，续聊仍然纯对话',async t=>{
  const f=await setup(t)
  const calls=readers(f)
  const id=await f.api.command('explore 只探索')
  await f.start(await f.preview({draft:id}))
  const r=await f.finish(id)
  assert.equal(calls.length,0)
  const args={id,version:1,text:'新要求',transfer:true,person:'all'}
  await assert.rejects(f.preview(args),{code:'INPUT'})
  const pre=await f.preview({...args,focus:2})
  assert.match(pre.context,/观点-2/)
  assert.doesNotMatch(pre.context,/观点-3/)
  await f.start(pre)
  const after=await f.finish(id)
  assert.deepEqual(r.rounds[0],after.rounds[0])
  assert.deepEqual(after.rounds[1].rows.map(x=>x.reads),[[2],[8,2],[8,2],[8,9,10,2]])
  for(const {work} of calls)assert.match(work.task,/新要求/)
  assert.equal(calls.length,4)
  await f.start(await f.preview({id,version:2,person:'codex',focus:11,text:'下一步？'}))
  await f.finish(id)
  assert.equal(calls.length,4)
  assert.match(f.log.at(-1).prompt,/新要求/)
})


test('显式恢复只补缺失发言，重启时不得把已返回同轮意见喂给独立初判',async t=>{
  for(const failure of [1,2,3,4,5,6,7]){
    const first=await setup(t,{change:({n})=>n===failure?{code:'TIMEOUT',text:null,input:null,output:null}:{}})
    const {id}=await first.start(await first.preview())
    const old=(await first.finish(id)).rounds[0]
    const next=await setup(t,{initial:first.records,change:({n})=>{
      const seq=n===1?failure:old.rows.length+n-1
      return {text:(targets[seq-4]||'')+' 补充-'+seq+' [S1]'}
    }})
    const pre=await next.preview({id,version:1,resume:true})
    const duplicate=await next.preview({id,version:1,resume:true})
    assert.equal(pre.limit,8-old.rows.length)
    await next.start(pre)
    const r=(await next.finish(id)).rounds[0]
    assert.equal(r.status,'complete')
    assert.equal(next.log.length,pre.limit)
    assert.equal(r.attempts[0].rows[0].code,'TIMEOUT')
    assert.equal(r.attempts[0].rows[0].input,null)
    assert.deepEqual(r.rows.map(x=>x.seq),[1,2,3,4,5,6,7])
    assert.deepEqual(r.rows.map(x=>x.reads),[[],[],[],[1,2,3],[1,2,3],[1,2,3],[1,2,3,4,5,6]])
    if(failure<4)assert.ok(!next.log[0].prompt.includes('观点-'))
    await assert.rejects(next.start(duplicate),{code:'CHANGED'})
  }
})

test('一次性票绑定材料和渠道，首次只派发三次独立判断、三次定向质疑和一次汇总',async t=>{
  const f=await setup(t)
  const pre=await f.preview()
  assert.equal(pre.limit,7)
  assert.equal(f.log.length,0)
  pre.material.query='替换材料'
  pre.material.sources[0].excerpt='替换原文'
  const {id}=await f.start(pre)
  await assert.rejects(f.start(pre),{code:'STALE'})
  const room=await f.finish(id)
  const [round]=room.rounds
  assert.equal(room.query,goal)
  assert.equal(round.status,'complete')
  assert.equal(round.jobId,f.jobs[0].id)
  assert.deepEqual(f.log.map(r=>r.id),[...ids,...ids,'codex'])
  assert.deepEqual(round.rows.map(r=>r.phase),['blind','blind','blind','challenge','challenge','challenge','synthesis'])
  assert.deepEqual(round.rows.slice(3,6).map(r=>r.target),[{id:'kimi',seq:2},{id:'codex',seq:3},{id:'deepseek',seq:1}])
  assert.equal(round.rows[0].responseModel,null)
  assert.equal(round.rows[1].responseModel,'returned-kimi')
  for(const [i,r] of round.rows.entries()){
    const {prompt,options}=f.log[i]
    const expected=i<3?[]:i<6?[1,2,3]:[1,2,3,4,5,6]
    assert.deepEqual(r.reads,expected)
    assert.deepEqual(options,{deep:true})
    assert.equal(r.effort,'high')
    assert.equal(r.seq,i+1)
    assert.equal(r.input,r.seq*100)
    assert.equal(r.output,r.seq*10)
    assert.deepEqual(r.cited,['S1','W1'])
    assert.deepEqual(r.warnings,[])
    assert.ok(prompt.includes(goal)&&prompt.includes(local.excerpt)&&prompt.includes(publicItem.excerpt))
    if(r.target)assert.ok(prompt.includes(targets[i-3]))
    for(let n=1;n<=7;n++)assert.equal(prompt.includes('观点-'+n),expected.includes(n))
  }
  assert.ok(f.writes.some(x=>x.rounds[0].rows.length===3&&x.rounds[0].rows.every(r=>r.state==='waiting')))
  assert.equal((await f.ask({action:'list'})).rooms[0].status,'complete')
})

test('缺证据、未见来源、自我质疑、点错对象不能冒充有效会审',async t=>{
  const f=await setup(t,{change:({n})=>({
    1:{text:'提议省略来源'},
    2:{text:'判断 [W1] [S999]'},
    4:{text:'@DeepSeek #1 我同意自己 [S1]'},
    5:{text:'@Kimi #3 错误的接收方 [S1]'},
    6:{text:'@DeepSeek #99 错误的序号 [W1]'},
  })[n]})
  const {id}=await f.start(await f.preview())
  const [r]=(await f.finish(id)).rounds
  assert.equal(r.status,'review')
  assert.equal(r.rows.length,7)
  for(const n of [1,2,4,5,6])assert.ok(r.rows[n-1].warnings.length)
  assert.deepEqual(r.rows[1].cited,['W1'])
  assert.match(r.rows[1].warnings.join(' '),/S999/)
  const target=r.rows[3]
  for(const malformed of ['@KimiOther #2','@Kimi #3 另提 #2','@Kimi #20']){
    assert.ok(reviewResponse(target,malformed+' [S1]').warnings.length)
  }
  assert.ok(reviewResponse(target,'@Kimi #2 请见 #98 [S1]').warnings.length)
  assert.equal(reviewResponse(target,'@Kimi #2 我质疑你的假设 [S1]').warnings.length,0)
  assert.equal(reviewResponse({evidence:['S2'],phase:'follow'},'谢谢').warnings.length,0)
})

test('失败立即阻断后继，无模型替换，未报告的用量保留未知',async t=>{
  for(const failure of [2,5]){
    const f=await setup(t,{change:({n})=>{
      if(n!==failure)return
      if(failure===2)throw Error('sensitive provider diagnostic')
      return {provider:'unexpected',input:0,output:-1,text:'sensitive provider diagnostic'}
    }})
    const {id}=await f.start(await f.preview())
    const [r]=(await f.finish(id)).rounds
    assert.equal(r.status,'partial')
    assert.equal(f.log.length,failure===2?3:6)
    const failed=r.rows[failure-1]
    assert.equal(failed.code,failure===2?'UNAVAILABLE':'PROTOCOL')
    assert.equal(failed.text,null)
    assert.equal(failed.input,null)
    assert.equal(failed.output,null)
    assert.doesNotMatch(JSON.stringify(f.writes),/sensitive provider diagnostic/)
  }
})

test('过期、额外字段、渠道变动、外部作业占用均不得触发派发',async t=>{
  let busy=false
  const f=await setup(t,{occupied:()=>busy})
  const pre=await f.preview()
  f.now=pre.expires
  await assert.rejects(f.start(pre),{code:'STALE'})
  const forged=await f.preview()
  await assert.rejects(f.ask({action:'start',ticket:forged.ticket,text:'替换材料'}),{code:'STALE'})
  const occupied=await f.preview()
  busy=true
  await assert.rejects(f.start(occupied),{code:'BUSY'})
  busy=false
  const model=await f.preview()
  f.profiles[0].model='other'
  await assert.rejects(f.start(model),{code:'ROUTES'})
  f.profiles[1].provider=f.profiles[0].provider
  await assert.rejects(f.preview(),{code:'ROUTES'})
  assert.equal(f.log.length,0)
  assert.equal(f.jobs.length,0)
})

test('停止和重启保留可能扣费的请求，不自动重发',async t=>{
  const entered=Promise.withResolvers()
  const f=await setup(t,{change:({n,signal})=>new Promise(resolve=>{
    if(n===3)entered.resolve()
    signal.addEventListener('abort',()=>resolve({code:'CANCELLED'}),{once:true})
  })})
  const {id}=await f.start(await f.preview())
  await entered.promise
  await assert.rejects(f.preview(),{code:'BUSY'})
  await assert.rejects(f.ask({action:'delete',id}),{code:'BUSY'})
  const restored=await setup(t,{initial:f.records})
  const [interrupted]=(await restored.get(id)).rounds
  assert.equal(interrupted.status,'interrupted')
  assert.equal(interrupted.rows.length,3)
  assert.ok(interrupted.rows.every(row=>row.code==='UNCERTAIN'&&row.state==='failed'))
  assert.equal(restored.log.length,0)
  assert.equal(restored.jobs.length,0)
  await f.ask({action:'stop',id})
  assert.equal((await f.finish(id)).rounds[0].status,'cancelled')
  assert.equal(f.log.length,3)
})

test('跨重启续聊保留问题、先前材料与修正，拒绝过期版本和重复授权',async t=>{
  const f=await setup(t)
  const {id}=await f.start(await f.preview())
  const first=await f.finish(id)
  const next=await setup(t,{initial:f.records,collect:async()=>assert.fail('续聊不可重新读取目录')})
  const q={id,version:1,text:'临时变化其实是我的偏好',person:'kimi'}
  await assert.rejects(next.preview({...q,person:'other'}),{code:'INPUT'})
  const p=await next.preview(q), stale=await next.preview(q)
  assert.equal(p.limit,1)
  await next.start(p)
  await next.finish(id)
  assert.equal(next.log[0].id,'kimi')
  for(const text of [goal,q.text,'观点-7',local.excerpt])assert.ok(next.log[0].prompt.includes(text))
  await assert.rejects(next.start(stale),{code:'CHANGED'})
  await assert.rejects(next.preview(q),{code:'CHANGED'})
  const p3=await next.preview({...q,version:2,text:'继续找反例',person:'all'})
  assert.equal(p3.limit,3)
  await next.start(p3)
  const final=await next.finish(id)
  assert.deepEqual(final.rounds[0],first.rounds[0])
  assert.equal(final.rounds.length,3)
  assert.deepEqual(next.log.map(x=>x.id),['kimi',...ids])
  for(const [i,r] of final.rounds[2].rows.entries()){
    assert.equal(r.seq,9+i)
    assert.equal(r.phase,'follow')
    assert.ok(r.reads.includes(8)&&r.reads.every(n=>n<9))
    assert.ok(next.log[i+1].prompt.includes(q.text))
  }
  await next.ask({action:'delete',id})
  assert.equal(next.records.size,0)
  await assert.rejects(next.get(id),{code:'MISSING'})
})

test('指定早期观点时跨越最近六条，预览与实际可见发言保持一致', async t=>{
  const f=await setup(t)
  const {id}=await f.start(await f.preview())
  await f.finish(id)
  const args={id,version:1,text:'我有不同的经验',person:'deepseek',focus:1}
  await assert.rejects(f.preview({...args,focus:888}),{code:'INPUT'})
  const p=await f.preview(args)
  assert.ok(p.context.includes('观点-1'))
  await f.start(p)
  const final=await f.finish(id)
  assert.equal(f.log.at(-1).prompt,p.context)
  assert.equal(final.rounds[1].rows[0].reads[0],1)
})

test('旧标签的追问票不能在同一轮续跑后带走新发言',async t=>{
  const f=await setup(t,{change:({n})=>n===7?{code:'TIMEOUT',text:null}:null})
  const {id}=await f.start(await f.preview())
  await f.finish(id)
  const stale=await f.preview({id,version:1,text:'原定追问',person:'kimi'})
  assert.equal(stale.abandons,true)
  await f.start(await f.preview({id,version:1,resume:true}))
  await f.finish(id)
  await assert.rejects(f.start(stale),{code:'CHANGED'})
  assert.equal(f.log.length,8)
})

test('长历史按字节裁剪，标明缩短的回复并让引用对齐实际可见片段',()=>{
  const sources=selectSources(Array.from({length:64},(_,i)=>({...local,title:'app/docs/'+i,excerpt:'材料'.repeat(1600)})),
    Array.from({length:8},()=>({...publicItem,excerpt:'资料'.repeat(1600)})))
  const rows=Array.from({length:6},(_,i)=>({id:ids[i%3],phase:i<3?'blind':'challenge',seq:i+1,round:1,text:'[S1] 之前的发言'.repeat(1000)}))
  const round={index:1,rows}
  const {prompt,meta}=compose({rounds:[round],sources,query:'需求'.repeat(1200)},round,'codex',2)
  assert.ok(Buffer.byteLength(prompt)<=49152)
  assert.ok(!prompt.includes('\uFFFD'))
  assert.deepEqual(meta.shortened,[1,2,3,4,5,6])
  assert.ok(meta.evidence.includes('S1'))
  const compact=compose({rounds:[round],sources,query:'最初的完整问题'},round,'deepseek',1,{contextBytes:21000})
  assert.ok(Buffer.byteLength(compact.prompt)<=21000)
  assert.ok(compact.prompt.includes('最初的完整问题'))
  assert.deepEqual(compact.meta.shortened,[1,2,3])
  for(const s of sources)assert.equal(meta.evidence.includes(s.key),prompt.includes('['+s.key+'] '+(s.kind==='web'?s.title:s.locator)))
})
