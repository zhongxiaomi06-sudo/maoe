import {legacyBin} from './legacy-bin.mjs'
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdtemp,rm,readFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {test} from 'node:test'
import {startServer} from './server.mjs'
import {verifyCode} from './engineering.mjs'
import {selectKind} from './skills.mjs'

const dshBin=legacyBin
const local={skip:!existsSync(dshBin)&&'需要本机 DSH 发行包'}
const input={kind:'auto',goal:'给我一个产品方案',context:'',repair:true,review:false}
const space=randomUUID(),project=randomUUID()
function fake(t){
  let calls=0
  const gate=Promise.withResolvers()
  t.after(()=>gate.resolve())
  const fixture=['deepseek','kimi','codex'].map(id=>({
    id,name:id,provider:'fake-'+id,model:'fake-'+id,ready:true,via:'test',
    async call(){
      calls++
      await gate.promise
      return {text:'这是本机测试文档。',input:98,output:20}
    },
  }))
  return {fixture,gate,count:()=>calls}
}
async function setup(t){
  const dir=await mkdtemp(join(tmpdir(),'maoe-route-'))
  const f=fake(t)
  const start=()=>startServer({port:0,dshBin,fixture:f.fixture,paid:true,deliveryDir:dir})
  const server=await start()
  t.after(async()=>{f.gate.resolve();await server.close();await rm(dir,{recursive:true,force:true})})
  assert.equal(server.status.delivery,true)
  const path=new URL('/api/delivery',server.url)
  const headers={'x-maoe-request':'delivery','content-type':'application/json',origin:server.url.origin}
  const send=(v,extra={})=>fetch(path,{method:'POST',body:JSON.stringify({space,project,...v}),headers:{...headers,...extra}})
  return {server,start,send,path,headers,...f}
}

test('交付接口要求同源与显式票据，不接受未知字段和敏感文本',local,async t=>{
  const {send,path,count}=await setup(t)
  const p={action:'preview',input}
  assert.equal((await fetch(path)).status,403)
  assert.equal((await send(p,{origin:'https://example.invalid'})).status,403)
  assert.equal((await send(p,{'x-maoe-request':'council'})).status,403)
  assert.equal((await send(p,{'content-type':'text/plain'})).status,415)
  assert.equal((await send({...p,input:{...input,credential:'forbidden'}})).status,400)
  assert.equal((await send({...p,input:{...input,goal:'a'.repeat(33000)}})).status,413)
  assert.equal((await send({...p,input:{...input,context:'api_key=example00000'}})).status,400)
  const {ticket}=await (await send(p)).json()
  assert.equal((await send({action:'start',ticket,space:randomUUID()})).status,409)
  assert.equal((await send({action:'start',ticket,input})).status,409)
  assert.equal((await send({action:'start',ticket})).status,409)
  assert.equal(count(),0)
})

test('两个 DSH 宿主不能同时写入同一交付库',local,async t=>{
  const {start}=await setup(t)
  const second=await start()
  try{assert.equal(second.status.delivery,false)}
  finally{await second.close()}
})

test('交付运行时同一宿主拒绝会审并发占用，不重复计费',local,async t=>{
  const {send,server,count,gate}=await setup(t)
  const {ticket}=await (await send({action:'preview',input})).json()
  const {id}=await (await send({action:'start',ticket})).json()
  assert.ok(id)
  assert.equal((await send({action:'start',ticket})).status,409)
  const council=new URL('/api/council',server.url)
  const headers={'x-maoe-request':'council',origin:server.url.origin,'content-type':'application/json'}
  const token=await (await fetch(council,{headers})).json()
  const res=await fetch(council,{method:'POST',headers:{...headers,'x-maoe-ticket':token.ticket},
    body:JSON.stringify({text:'测试段落',request:'复查'})})
  assert.equal(res.status,429)
  gate.resolve()
  assert.ok(count()<=1)
})

test('用户意图分流，代码、离线记录工具和文档分别处理',()=>{
  assert.equal(selectKind('写一个函数计算平均值'),'code')
  assert.equal(selectKind('做一个阅读记录工具'),'app')
  assert.equal(selectKind('先写一个打卡应用的调研方案'),'document')
  assert.equal(selectKind('我还没有想清楚'),'document')
})

test('归档的两次独立交付可以复验，留出用例与出题模型的输入没有重叠',async()=>{
  const read=p=>readFile(new URL('../docs/evidence/delivery/'+p,import.meta.url),'utf8')
  const code=JSON.parse(await read('5157cf90-5299-4368-88ad-c20fcc4f84c9.json'))
  const {run,independent}=code
  assert.equal(run.status,'complete')
  assert.deepEqual(run.log.map(r=>r.route?.id),['deepseek','codex',undefined])
  assert.equal(run.log.reduce((n,x)=>n+(x.input??0)+(x.output??0),0),4943)
  assert.equal(run.work.cases.length,5)
  assert.equal(independent.cases.length,4)
  for(const a of run.work.cases)for(const b of independent.cases)assert.notDeepEqual(a.input,b.input)
  for(const cases of [run.work.cases,independent.cases])
    assert.equal((await verifyCode(run.work.files[0].content,cases)).ok,true)
  const app='095de43b-fd2b-4835-acc7-749751892d63/'
  const r=JSON.parse(await read(app+'run.json'))
  assert.equal(r.status,'complete')
  assert.equal(r.log[0].route.id,'deepseek')
  assert.equal(r.log[0].input+r.log[0].output,385)
  assert.equal(r.work.files[0].content,await read(app+'index.html'))
})
