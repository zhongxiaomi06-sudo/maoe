import assert from 'node:assert/strict'
import {once} from 'node:events'
import {createServer,request} from 'node:http'
import test from 'node:test'
import {setImmediate as tick} from 'node:timers/promises'
import {engineeringService} from './engineering-service.mjs'
import {createHandler} from './http.mjs'

const approval = 'a'.repeat(64)
const order = action => ({action,approval})
const preview = {action:'preview',input:{project:'demo',goal:'合成任务'}}
const history = {action:'history'}
test('owner-only recovery and local composition cannot be invoked by web clients',async()=>{
  const service=engineeringService({execute:async()=>assert.fail('owner action reached executor')})
  for(const action of ['verifyFace','verifyHost','composeNative','probeTest','auditNative','auditEngineering'])
    await assert.rejects(service.request(order(action)),{code:'INPUT'})
  for(const action of ['retryReserved','retryAfterWait','retryFailedRepair','retryReviewedRepair','retryTruncated','retryTruncatedAfterWait','compose','planContinuation','continueOnce','auditReceipts','auditBaseline','auditFailures','auditDrift'])await assert.rejects(service.request(order(action)),{code:'INPUT'})
})
const fail = code => { throw Object.assign(Error('synthetic private diagnostic'),{code}) }

// Loopback transport only. The handler receives a synthetic engineer, never a
// production context, model adapter, credential, business project or real order.
async function host(t,gate,engine) {
  let handler
  const server = createServer((req,res) => handler(req,res))
  server.listen(0,'127.0.0.1')
  await once(server,'listening')
  t.after(() => new Promise(resolve => server.close(resolve)))
  const origin = new URL('http://127.0.0.1:'+server.address().port)
  handler = createHandler({engineering:!!gate.engineer},origin,new URL('./',import.meta.url),
    undefined,engine,gate,'/maoe')
  return (data,{path='/maoe/api/engineer',method='POST',extra={},raw}={}) => new Promise((resolve,reject) => {
    const headers = {host:origin.host,origin:origin.origin,'sec-fetch-site':'same-origin',
      'x-maoe-request':'engineer','content-type':'application/json',...extra}
    for (const key of Object.keys(headers)) if (headers[key] === null) delete headers[key]
    const req = request({hostname:'127.0.0.1',port:origin.port,agent:false,method,path,headers},res => {
      const chunks = []
      res.on('data',data => chunks.push(data))
      res.on('error',reject)
      res.on('end',() => {
        const text = Buffer.concat(chunks).toString()
        const json = res.headers['content-type']?.startsWith('application/json') ? JSON.parse(text) : null
        resolve({status:res.statusCode,headers:res.headers,json})
      })
    })
    req.setTimeout(4000,() => req.destroy(Error('test timeout')))
    req.on('error',reject)
    req.end(raw ?? JSON.stringify(data))
  })
}

test('只有白名单动作、固定字段与有效审批摘要进入执行器',async () => {
  const seen = []
  const service = engineeringService({execute:async args => { seen.push(args); return {ok:true} }})
  for (const body of [null,[],{},order('unknown'),{action:'run'},{action:'status',approval:'../'},
    {action:'resume',approval:['a'.repeat(64)]},{action:'accept',approval:'a'.repeat(63)},
    {...history,approval},{...preview,signal:true},{...order('run'),input:{}},{...order('stop'),path:'x'}]) {
    await assert.rejects(service.request(body),{code:'INPUT'})
  }
  assert.equal(seen.length,0)
  for (const body of [preview,history,order('status'),order('stop')]) await service.request(body)
  assert.deepEqual(seen.map(x => x.action),['preview','history','status','stop'])
  assert.ok(seen.every(x => !x.signal && !x.onStart))
  assert.equal(service.busy(),false)
  await service.close()
})

test('未确认首次检查点不返回运行中，开始后仍互斥，允许查看和停止',async t => {
  const entry = Promise.withResolvers(), finish = Promise.withResolvers()
  const calls = []
  let occupied = true
  const service = engineeringService({occupied:() => occupied,execute:async job => {
    calls.push(job.action)
    if (job.action === 'run') { entry.resolve(job); return finish.promise }
    if (job.action === 'stop') finish.resolve({status:'stopped'})
    return {status:job.action}
  }})
  t.after(async () => { finish.resolve(); await service.close() })
  const send = await host(t,{engineer:service})
  for (const action of ['run','resume','accept']) assert.equal((await send(order(action))).status,409)
  assert.deepEqual(calls,[])
  occupied = false
  let answered = false
  const first = send(order('run')).then(value => { answered = true; return value })
  const job = await entry.promise
  assert.ok(job.signal instanceof AbortSignal)
  assert.ok(service.busy())
  assert.deepEqual((await send(order('run'))).json,{error:'BUSY'})
  assert.equal(answered,false)
  job.onStart({status:'running',approval})
  assert.deepEqual((await first).json,{status:'running',approval})
  for (const action of ['run','resume','accept']) {
    assert.equal((await send({action,approval:'b'.repeat(64)})).status,409)
  }
  for (const body of [history,order('status'),order('stop')]) assert.equal((await send(body)).status,200)
  assert.deepEqual(calls,['run','history','status','stop'])
  assert.equal(service.busy(),false)
})

test('复检等待实际完成；关闭会中断在途任务并等待清理，关闭后拒绝新请求',async () => {
  const finish = Promise.withResolvers(), entered = Promise.withResolvers()
  const service = engineeringService({execute:async job => { entered.resolve(job); return finish.promise }})
  const pending = service.request(order('accept'))
  const job = await entered.promise
  assert.equal(job.onStart,undefined)
  await assert.rejects(service.request(order('run')),{code:'BUSY'})
  let closed = false
  const closing = service.close().then(() => { closed = true })
  await tick()
  assert.equal(job.signal.aborted,true)
  assert.equal(closed,false)
  await assert.rejects(service.request(history),{code:'CLOSED'})
  finish.reject(Object.assign(Error(),{code:'CANCELLED'}))
  await assert.rejects(pending,{code:'CANCELLED'})
  await closing
  assert.equal(service.busy(),false)
  await assert.rejects(service.request(order('resume')),{code:'CLOSED'})
  await service.close()
})

test('已返回 running 的恢复仍可被关闭中断，后台异常不会遗留忙碌状态',async () => {
  let cancelled = false
  const service = engineeringService({execute:async job => {
    job.onStart({status:'running'})
    await once(job.signal,'abort')
    cancelled = true
    fail('CANCELLED')
  }})
  assert.deepEqual(await service.request(order('resume')),{status:'running'})
  assert.ok(service.busy())
  await service.close()
  assert.equal(cancelled,true)
  assert.equal(service.busy(),false)
})

test('HTTP 仅允许指定前缀的同源 JSON POST，拒绝异常头、过大输入和畸形字节',async t => {
  let calls = 0
  const service = engineeringService({execute:async () => { calls++; return {status:'preview'} }})
  const send = await host(t,{engineer:service})
  for (const opts of [
    {method:'GET'}, {method:'OPTIONS'}, {method:'PUT'}, {extra:{origin:null}}, {extra:{host:'example.invalid'}},
    {extra:{origin:'https://example.invalid'}}, {extra:{'x-maoe-request':null}}, {extra:{'x-maoe-request':'delivery'}},
    {extra:{'sec-fetch-site':'same-site'}}, {extra:{'sec-fetch-site':'cross-site'}},
  ]) assert.equal((await send(opts.method ? undefined : preview,opts)).status,403)
  assert.equal((await send(preview,{path:'/else/api/engineer'})).status,404)
  assert.equal((await send(preview,{extra:{'content-type':'text/plain'}})).status,415)
  for (const raw of ['{',Buffer.from([0xff,0xab])]) assert.equal((await send(null,{raw})).status,400)
  assert.equal((await send({...preview,input:{goal:'字'.repeat(11000)}})).status,413)
  assert.equal((await send({...order('run'),driver:'injected'})).status,400)
  assert.equal(calls,0)
  const result = await send(preview)
  assert.equal(result.status,200)
  assert.equal(result.headers['cache-control'],'no-store')
  assert.equal(result.headers['cross-origin-resource-policy'],'same-origin')
  assert.equal(result.headers['x-content-type-options'],'nosniff')
  assert.equal(calls,1)
  for (const ext of ['html','css','js']) {
    const page = await send(undefined,{method:'GET',path:'/maoe/engineer.'+ext})
    assert.equal(page.status,200)
    if (ext === 'html') {
      assert.equal(page.headers['x-frame-options'],'SAMEORIGIN')
      assert.match(page.headers['content-security-policy'],/frame-ancestors 'self'/)
    }
  }
  assert.equal(calls,1)
  await service.close()
})

test('HTTP 关闭、撤销、变更和异常均不会回显内部诊断，失败释放互斥',async t => {
  const disabled = await host(t,{})
  assert.equal((await disabled(history)).status,503)
  let failure
  const service = engineeringService({execute:async () => fail(failure)})
  const send = await host(t,{engineer:service})
  for (const code of ['NOT_LINKED','SCOPE','STALE','CHANGED','BUSY','unexpected diagnostic']) {
    failure = code
    const response = await send(order('run'))
    assert.equal(response.status,['STALE','CHANGED','BUSY'].includes(code) ? 409 : 400)
    assert.deepEqual(response.json,{error:code.includes(' ') ? 'UNAVAILABLE' : code})
    assert.equal(service.busy(),false)
  }
  await service.close()
  assert.deepEqual((await send(history)).json,{error:'CLOSED'})
})

test('工程与会审双向互斥，会审读请求体前后均重新检查工程占用',async t => {
  const gate = {council:true}
  let started = 0, dispatched = 0
  const service = engineeringService({occupied:() => gate.council,execute:async () => { started++ }})
  gate.engineer = service
  const engine = {profiles:[{id:'synthetic',ready:true}],dispatch:async () => { dispatched++ }}
  const send = await host(t,gate,engine)
  assert.equal((await send(order('run'))).status,409)
  assert.equal(started,0)
  gate.council = false
  const path = '/maoe/api/council', extra = {'x-maoe-request':'council'}
  for (const busyAt of [1,2]) {
    let reads = 0
    gate.engineer = {busy:() => ++reads >= busyAt}
    const {ticket} = (await send(undefined,{method:'GET',path,extra})).json
    const result = await send({text:'合成片段',request:'复核'},{path,extra:{...extra,'x-maoe-ticket':ticket}})
    assert.equal(result.status,429)
    assert.equal(reads,busyAt)
  }
  assert.equal(dispatched,0)
  await service.close()
})
