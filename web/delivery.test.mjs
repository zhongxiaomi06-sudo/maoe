import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {copyFile, mkdir, mkdtemp, readFile, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {test} from 'node:test'
import {setTimeout as delay} from 'node:timers/promises'
import {loadHarness} from './harness.mjs'
import {createDelivery} from './delivery.mjs'

const bin = process.env.DSH_BIN || '/opt/homebrew/bin/dsh'
const integration = {skip: !existsSync(bin) && '需要本机 DSH 发行包', timeout: 15000}
const doc = {goal:'写一份读书会说明书',kind:'auto',context:'约定周六见。',review:false,repair:false}
const task = {...doc,goal:'实现函数，输入对象的 value 翻倍加一',context:'',repair:true}
const article = '# 周六读书会\n请带一本书。'
const review = '请在报名之前补充具体地点。'
const cases = [7,-2,0].map(value=>({input:{value},expected:2*value+1}))
const spec = JSON.stringify(cases)
const wrong = 'function solve(input) { return input.value * 2 }'
const fixed = 'function solve(input) { return input.value * 2 + 1 }'

// Use the installed Cordis, DSH jobs, skill registry and JSON storage. The only
// dispatch implementation is this script of in-memory receipts. No providers.
async function fixture(t) {
  const {Context,load} = await loadHarness(bin)
  const dir = await mkdtemp(join(tmpdir(),'maoe-delivery-'))
  const scope = {space:randomUUID(),project:randomUUID()}
  const profiles = ['deepseek','kimi','codex'].map(id=>({
    id,model:'stub-'+id,provider:'fixture-'+id,via:'in-memory',name:id,ready:true,
  }))
  const calls = [], replies = [], gates = []
  const engine = {
    profiles,
    async dispatch(id,prompt,signal){
      const profile = profiles.find(p=>p.id===id)
      const call = {id,prompt,signal,body:JSON.parse(prompt.split('\n').at(-1))}
      calls.push(call)
      if (!replies.length) throw Error('unexpected dispatch')
      const answer = replies.shift()
      const result = typeof answer === 'function' ? await answer(call) : answer
      return {id,model:profile.model,provider:profile.provider,responseModel:null,childId:randomUUID(),
        input:40,output:10,ms:5,code:null,...(typeof result==='string'?{text:result}:result)}
    },
  }
  const f = {dir,profiles,calls,replies,scope,now:1_900_000_000_000,busy:false}
  async function close() {
    if (!f.root) return
    try {await f.api.close()} finally {await f.root.fiber.dispose();f.root=null}
  }
  t.after(async()=>{
    for (const gate of gates) gate.resolve({code:'CANCELLED'})
    try {await close()} finally {await rm(dir,{recursive:true,force:true})}
  })
  f.reopen = async(path=dir)=>{
    await close()
    f.root = new Context()
    f.api = await createDelivery({root:f.root,load,engine,dir:path,
      clock:()=>f.now,isCouncilBusy:()=>f.busy})
  }
  f.ask = (action,fields={})=>f.api.request({...scope,action,...fields})
  f.preview = (input=doc)=>f.ask('preview',{input})
  f.start = async(input=doc)=>{
    const {ticket}=await f.preview(input)
    return (await f.ask('start',{ticket})).id
  }
  f.wait = async(id)=>{
    const deadline=Date.now()+8000
    while (f.api.busy() && Date.now()<deadline) await delay(4)
    assert.equal(f.api.busy(),false,'DSH job did not settle')
    return f.ask('get',{id})
  }
  f.run = async(input,...answers)=>{
    replies.push(...answers)
    return f.wait(await f.start(input))
  }
  f.gate = ()=>{
    const started=Promise.withResolvers(), end=Promise.withResolvers()
    gates.push(end)
    replies.push(call=>{
      started.resolve(call)
      call.signal.addEventListener('abort',()=>end.resolve({code:'CANCELLED',text:null,input:null,output:null}),{once:true})
      return end.promise
    })
    return {started:started.promise,release:end.resolve}
  }
  await f.reopen()
  return f
}

test('文档仅在确认后生成，单次票据、私有作用域、反馈与忘记跨重启生效',integration,async t=>{
  const f=await fixture(t)
  const {ticket,plan,input}=await f.preview()
  assert.equal(input.kind,'document')
  assert.equal(plan.limit,1)
  assert.equal(f.calls.length,0)
  const others=[{project:randomUUID()},{space:randomUUID()}]
  for (const other of others) await assert.rejects(f.ask('start',{ticket,...other}),{code:'STALE'})
  f.replies.push(article)
  const {id}=await f.ask('start',{ticket})
  await assert.rejects(f.ask('start',{ticket}),{code:'STALE'})
  const run=await f.wait(id)
  assert.equal(run.status,'complete')
  assert.equal(f.root.jobs.get(run.jobId).status,'completed')
  assert.deepEqual(run.work.files,[{name:'delivery.md',content:article}])
  assert.deepEqual(f.calls.map(c=>c.body),[{goal:doc.goal,context:doc.context}])
  assert.ok(run.log.every(x=>x.state==='done'&&x.skillVersion))
  assert.equal(run.log[0].responseModel,null)
  for (const other of others) {
    assert.deepEqual((await f.ask('list',other)).runs,[])
    for (const action of ['get','stop','delete','feedback']) {
      await assert.rejects(f.ask(action,{id,feedback:'down',...other}),{code:'MISSING'})
    }
  }
  await f.ask('feedback',{id,feedback:'up'})
  await f.reopen()
  assert.equal((await f.ask('get',{id})).feedback,'up')
  assert.equal((await f.ask('list')).samples,1)
  const before=await f.preview()
  assert.match(before.plan.pipeline[0].route.why,/好评 1/)
  await f.ask('forget')
  await assert.rejects(f.ask('start',{ticket:before.ticket}),{code:'STALE'})
  await f.reopen()
  assert.equal((await f.ask('list')).samples,0)
  const kept=await f.ask('get',{id})
  assert.equal(kept.feedback,null)
  assert.deepEqual(kept.work.files,run.work.files)
  await f.ask('purge')
  await f.reopen()
  assert.deepEqual((await f.ask('list')).runs,[])
  assert.equal(f.calls.length,1)
})

test('独立出题和实现，QuickJS 查出错误后按证据修复、复验、独立复核',integration,async t=>{
  const f=await fixture(t)
  const r=await f.run({...task,review:true},spec,wrong,fixed,review)
  assert.equal(r.status,'complete',r.code)
  const paid=r.log.filter(row=>row.route)
  assert.deepEqual(paid.map(row=>row.stage),['spec','implement','repair','review'])
  assert.equal(f.calls.length,r.plan.limit)
  assert.equal(new Set(paid.map(x=>x.childId)).size,4)
  for(const attr of ['id','model','provider']){
    assert.notEqual(paid[0].route[attr],paid[1].route[attr])
    assert.notEqual(paid[0].route[attr],paid[2].route[attr])
    assert.notEqual(paid[2].route[attr],paid[3].route[attr])
  }
  assert.deepEqual(f.calls[1].body,{goal:task.goal,context:'',inputExamples:cases.map(c=>c.input)})
  assert.equal(f.calls[2].body.original,wrong)
  assert.match(f.calls[2].body.report,/QuickJS.*15.*14/)
  assert.equal(f.calls[3].body.result,fixed)
  assert.deepEqual(paid.slice(1,3).map(row=>row.verified),[false,true])
  assert.deepEqual(r.log.filter(x=>x.skill==='run-cases').map(x=>x.state),['failed','done'])
  assert.equal(r.work.review,review)
  assert.match(r.work.report,/3\/3/)
  assert.equal(r.work.files[0].content,'export '+fixed+'\n')
  assert.deepEqual(JSON.parse(r.work.files[1].content),cases)
})

test('首轮通过不触发可选修复，拒绝错误用例、未授权修复和超限重试',integration,async t=>{
  const f=await fixture(t)
  const good=await f.run(task,spec,fixed)
  assert.equal(good.status,'complete')
  assert.equal(good.log.filter(x=>x.route).length,2)
  assert.equal(good.plan.limit,3)
  for(const [input,answers,code] of [
    [task,['[]'],'INVALID_CASES'],
    [{...task,repair:false},[spec,wrong],'VERIFY'],
    [task,[spec,wrong,wrong],'VERIFY'],
  ]) {
    const count=f.calls.length
    const r=await f.run(input,...answers)
    assert.equal(r.status,'blocked')
    assert.equal(r.code,code)
    assert.equal(f.calls.length-count,answers.length)
    assert.ok(!r.work.files?.length)
  }
})

test('未知、非法或已达阈值的用量不会继续扣费，异常身份和故障不得冒充成功',integration,async t=>{
  const f=await fixture(t)
  for(const [payload,code] of [
    [{input:null},'USAGE'],[{output:-1},'USAGE'],[{input:0.5},'USAGE'],
    [{input:15999,output:1},'LIMIT'],[{provider:'unexpected'},'PROTOCOL'],
    [{code:'NETWORK'},'NETWORK'],[{code:'untrusted-detail'},'UNAVAILABLE'],
  ]) {
    const before=f.calls.length
    const r=await f.run({...doc,review:true},{text:article,...payload})
    assert.equal(r.status,'blocked')
    assert.equal(r.code,code)
    assert.equal(f.calls.length,before+1)
    assert.doesNotMatch(JSON.stringify(r),/untrusted-detail/)
    if (code==='USAGE') assert.ok(r.log[0].input===null||r.log[0].output===null)
  }
  // A valid local artifact cannot settle a missing receipt, even with no
  // further paid step left in the plan.
  const last=await f.run(doc,{text:article,output:null})
  assert.equal(last.log[0].output,null)
  assert.equal(last.status,'blocked')
  assert.equal(last.code,'USAGE')
  await assert.rejects(f.ask('feedback',{id:last.id,feedback:'up'}),{code:'INPUT'})
})

test('过期授权、渠道更换、会审冲突与执行中取消均不会追加派发',integration,async t=>{
  const f=await fixture(t)
  const expired=await f.preview()
  f.now+=300001
  await assert.rejects(f.ask('start',{ticket:expired.ticket}),{code:'STALE'})
  const changed=await f.preview()
  f.profiles.find(x=>x.id===changed.plan.pipeline[0].route.id).model+='-updated'
  await assert.rejects(f.ask('start',{ticket:changed.ticket}),{code:'CHANGED'})
  f.busy=true
  await assert.rejects(f.start(),{code:'BUSY'})
  f.busy=false
  assert.equal(f.calls.length,0)
  const gate=f.gate()
  const id=await f.start({...doc,review:true})
  const {signal}=await gate.started
  await assert.rejects(f.start(),{code:'BUSY'})
  await assert.rejects(f.ask('forget'),{code:'BUSY'})
  await f.ask('stop',{id})
  const r=await f.wait(id)
  assert.ok(signal.aborted)
  assert.equal(r.status,'cancelled')
  assert.equal(r.code,'CANCELLED')
  assert.equal((await f.ask('list')).samples,0)
  assert.equal(f.calls.length,1)
})

test('正常关机收下在途回执，重开后仅恢复未派发的步骤',integration,async t=>{
  const f=await fixture(t)
  const gate=f.gate()
  const id=await f.start({...doc,review:true})
  await gate.started
  const close=f.api.close()
  gate.release({text:article})
  await close
  assert.equal(f.calls.length,1)
  const paused=await f.ask('get',{id})
  assert.equal(paused.status,'running')
  assert.equal(paused.log.at(-1).state,'done')
  f.replies.push(review)
  await f.reopen()
  const r=await f.wait(id)
  assert.equal(r.status,'complete',r.code)
  assert.equal(r.resumed,1)
  assert.equal(r.work.review,review)
  assert.equal(r.log[0].childId,paused.log[0].childId)
  assert.equal(f.calls.length,2)
  assert.equal(f.calls[1].body.result,article)
})

test('复制在途真实 DSH 检查点模拟断电，未知扣费跨两次重启均禁止重放',integration,async t=>{
  const f=await fixture(t)
  const gate=f.gate()
  const id=await f.start({...doc,review:true})
  await gate.started
  const crash=join(f.dir,'interrupted')
  await mkdir(crash,{mode:0o700})
  const path=join(crash,'maoe.json')
  await copyFile(join(f.dir,'maoe.json'),path)
  const pending=JSON.parse(await readFile(path,'utf8')).tables.records[id]
  assert.equal(pending.log[0].state,'working')
  assert.ok(pending.log[0].route)
  const close=f.api.close()
  gate.release({text:article})
  await close
  for(let i=0;i<2;i++){
    await f.reopen(crash)
    const r=await f.wait(id)
    assert.equal(r.status,'blocked')
    assert.equal(r.code,'UNCERTAIN')
    assert.equal(r.log[0].state,'uncertain')
    assert.equal((await f.ask('list')).samples,0)
    assert.equal(f.calls.length,1)
  }
})

test('授权内容和渠道列表都是快照，调用者修改响应不能改变已批准的请求',integration,async t=>{
  const f=await fixture(t)
  const approved=await f.preview()
  const listing=await f.ask('list')
  listing.profiles[0].ready=false
  assert.ok((await f.ask('list')).profiles[0].ready)
  approved.input.goal='未批准的新请求'
  approved.plan.limit=40
  approved.plan.pipeline.push(approved.plan.pipeline[0])
  f.replies.push(article)
  const {id}=await f.ask('start',{ticket:approved.ticket})
  const r=await f.wait(id)
  assert.equal(r.status,'complete')
  assert.equal(r.request.goal,doc.goal)
  assert.equal(r.plan.limit,1)
  assert.equal(f.calls.length,1)
  assert.equal(f.calls[0].body.goal,doc.goal)
})

test('正常检查点超过授权时限或渠道不一致时，不再发起未完成的复核',integration,async t=>{
  const f=await fixture(t)
  for(const code of ['TIMEOUT','CHANGED']){
    const before=f.calls.length
    const gate=f.gate()
    const id=await f.start({...doc,review:true})
    await gate.started
    const close=f.api.close()
    gate.release({text:article})
    await close
    if(code==='TIMEOUT')f.now+=15*60*1000
    else for(const p of f.profiles)p.via='changed'
    await f.reopen()
    const r=await f.wait(id)
    assert.equal(r.status,'blocked')
    assert.equal(r.code,code)
    assert.equal(f.calls.length,before+1)
  }
})

test('同一模型或供应商不可扮演独立出题方和实现方，未获准的字段不能进入预览',integration,async t=>{
  const f=await fixture(t)
  await assert.rejects(f.preview({...doc,extra:'other'}),{code:'INPUT'})
  await assert.rejects(f.preview({...doc,context:'password=synthetic'}),{code:'SENSITIVE'})
  f.profiles[2].ready=false
  for(const key of ['model','provider']){
    const old=f.profiles[1][key]
    f.profiles[1][key]=f.profiles[0][key]
    await assert.rejects(f.preview(task),{code:'ROUTES'})
    f.profiles[1][key]=old
  }
  assert.equal(f.calls.length,0)
})

test('离线工具从已核验的字段定义打包，拒绝模型给出的额外脚本',integration,async t=>{
  const f=await fixture(t)
  const input={...doc,goal:'做一个图书借阅登记工具'}
  const blueprint={title:'借阅登记',purpose:'记录书目和归还日',fields:[
    {type:'text',label:'书名'},{type:'date',label:'归还日'},
  ]}
  const valid=await f.run(input,JSON.stringify(blueprint))
  assert.equal(valid.status,'complete')
  assert.equal(valid.request.kind,'app')
  assert.deepEqual(valid.work.files.map(x=>x.name),['index.html','fields.json'])
  assert.deepEqual(JSON.parse(valid.work.files[1].content),blueprint)
  const bad=await f.run(input,JSON.stringify({...blueprint,script:'unexpected'}))
  assert.equal(bad.code,'VERIFY')
  assert.equal(bad.status,'blocked')
  assert.ok(!bad.work.files?.length)
  assert.equal(f.calls.length,2)
})
