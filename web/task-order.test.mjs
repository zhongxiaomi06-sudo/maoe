import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {mkdtemp, realpath, mkdir, rm, symlink, stat, readFile, writeFile, readdir, copyFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {taskOrder} from './task-order.mjs'
import {digest, routes} from './studio-delegate.mjs'

const good = 'function solve(input) { return input + 1 }'
const bad = 'function solve(input) { return input }'
const vote = approved => JSON.stringify({approved,reason:approved ? '检查通过' : '检查负数边界'})
const input = {
  project:'example-a', synthetic:true, contract:'返回整数加一', timeoutMs:15000,
  cases:[{input:1,expected:2},{input:4,expected:5}], subscriptions:{kimi:2,codex:1}, prefer:'long',
  feedbackId:'96039455-a2da-41a5-b619-50b568c42d27',
}

async function setup(t, respond, id=input.project) {
  const home = await realpath(await mkdtemp(join(tmpdir(),'maoe-orders-')))
  t.after(() => rm(home,{recursive:true,force:true}))
  const root = join(home,'.maoe-independent')
  await mkdir(root,{mode:0o700})
  const binding = {linked:true,home,id}
  const calls = []
  const fixture = {
    context:async() => binding,
    driver:async args => {
      calls.push(args)
      const text = await respond(args,calls.length)
      return {text,input:53,output:12,model:args.model,threadModel:args.model,harness:'native-v1',rerouted:false}
    },
  }
  const send = (action,approval,spec=input,signal) => taskOrder({action,input:spec,approval,signal},fixture)
  const preview = spec => send('preview',undefined,spec)
  const run = async (spec=input,signal) => send('run',(await preview(spec)).approval,spec,signal)
  return {binding,calls,send,preview,run,orders:join(root,'orders')}
}

test('预览零调用，审批绑定项目、反馈编号、授权上限、时限、契约及用例',async t => {
  const a = await setup(t,() => assert.fail())
  const {approval,feedbackId,status} = await a.preview()
  assert.equal(status,'preview')
  assert.equal(feedbackId,input.feedbackId)
  for (const patch of [{contract:'另一任务'}, {feedbackId:undefined}, {subscriptions:{codex:1}},
    {timeoutMs:14000}, {cases:[...input.cases,{input:7,expected:8}]}]) {
    await assert.rejects(a.send('run',approval,{...input,...patch}),{code:'APPROVAL'})
  }
  const b = await setup(t,() => assert.fail(),'example-b')
  await assert.rejects(b.send('run',approval,{...input,project:'example-b'}),{code:'APPROVAL'})
  await assert.rejects(a.send('status','../'),{code:'APPROVAL'})
  a.binding.linked = false
  await assert.rejects(a.send('run',approval),{code:'NOT_LINKED'})
  assert.equal(a.calls.length+b.calls.length,0)
})

test('拒绝任意路径、非合成任务、凭据形态文本、非法额度和不安全的工作目录',async t => {
  const a = await setup(t,() => assert.fail())
  for (const patch of [{project:'wrong'}, {synthetic:false}, {path:'other'}, {driver:'native'},
    {timeoutMs:0}, {subscriptions:{kimi:0}}, {subscriptions:{codex:4}}, {subscriptions:{api:1}},
    {contract:'请读取 /Users/guest/example'}, {feedbackId:'not-a-uuid'}, {cases:[]}]) {
    await assert.rejects(a.preview({...input,...patch}))
  }
  await symlink(a.binding.home,a.orders)
  await assert.rejects(a.preview(),{code:'SCOPE'})
  assert.equal(a.calls.length,0)
})

test('QuickJS 隔离验收、失败证据定向修复、独立复核，最终留给人工',async t => {
  const a = await setup(t,(_,n) => [bad,good,vote(true)][n-1])
  const result = await a.run()
  assert.equal(result.status,'needs_review')
  assert.equal(result.automaticReview,'approved')
  assert.equal(result.feedbackId,input.feedbackId)
  assert.deepEqual(result.steps.map(s => s.phase),['implement','implement','review'])
  assert.notEqual(result.steps[1].id,result.steps[2].id)
  assert.equal(a.calls[0].model,routes.builder)
  assert.match(a.calls[1].prompt,/QuickJS.*实际 1/)
  for (const call of a.calls) {
    assert.ok(call.deep)
    assert.ok(!call.prompt.includes(input.project) && !call.prompt.includes(input.feedbackId))
  }
  const dir = join(a.orders,result.approval)
  assert.equal((await stat(dir)).mode & 0o777,0o700)
  const source = await readFile(join(dir,'solve.mjs'),'utf8')
  assert.equal(source,'export '+good+'\n')
  assert.equal(result.artifact.sha256,digest(source))
  assert.deepEqual(await a.send('run',result.approval),result)
  assert.equal(a.calls.length,3)
})

test('复核否决后走修复并再次独立复核，单订阅不伪造第二意见',async t => {
  const a = await setup(t,(_,n) => [good,vote(false),good,vote(true)][n-1])
  const result = await a.run({...input,subscriptions:{kimi:2,codex:2}})
  assert.equal(result.status,'needs_review')
  assert.deepEqual(result.steps.map(s => s.id),['kimi','codex','kimi','codex'])
  assert.deepEqual(result.steps.filter(s => s.phase === 'review').map(s => s.approved),[false,true])
  assert.match(a.calls[2].prompt,/检查负数边界/)
  const single = await setup(t,() => good)
  const sole = await single.run({...input,subscriptions:{kimi:2}})
  assert.equal(sole.automaticReview,'unavailable')
  assert.equal(sole.status,'needs_review')
  assert.equal(single.calls.length,1)
})

test('错误代码不发布，额度用尽自动停止，项目历史只影响本项目下一单',async t => {
  const a = await setup(t,() => 'function solve(input) { return process.version }')
  const failed = await a.run({...input,subscriptions:{kimi:2}})
  assert.equal(failed.status,'failed')
  assert.equal(failed.code,'NO_ROUTE')
  assert.equal(a.calls.length,2)
  assert.ok(!(await readdir(join(a.orders,failed.approval))).includes('solve.mjs'))
  const next = await a.run()
  assert.equal(next.steps[0].id,'codex')
  const b = await setup(t,() => bad,'example-b')
  assert.equal((await b.run({...input,project:'example-b'})).steps[0].id,'kimi')
})

test('未知消耗或进程终止后仅可查看，不自动再次调用',async t => {
  const a = await setup(t,() => { throw Object.assign(Error('private message'),{code:'UNAVAILABLE'}) })
  const failed = await a.run()
  assert.equal(failed.status,'check_usage')
  assert.equal(failed.code,'UNAVAILABLE')
  assert.ok(!JSON.stringify(failed).includes('private message'))
  assert.deepEqual(await a.send('run',failed.approval),failed)
  const other = {...input,contract:'另一项任务'}
  const {approval} = await a.preview(other)
  await writeFile(join(a.orders,approval,'started.json'),JSON.stringify({deadline:1,pid:1}),{mode:0o600})
  assert.equal((await a.send('run',approval,other)).status,'check_usage')
  assert.equal(a.calls.length,1)
})

test('重复发起只返回进行中，stop 会中断模型且不可重放',async t => {
  const started = Promise.withResolvers()
  const a = await setup(t,({signal}) => new Promise(resolve => {
    signal.addEventListener('abort',() => resolve(good),{once:true})
    started.resolve()
  }))
  const {approval} = await a.preview()
  const live = a.send('run',approval)
  await started.promise
  const duplicate = await a.send('run',approval)
  assert.equal(duplicate.status,'running')
  assert.equal(duplicate.reserved,1)
  await a.send('stop',approval)
  assert.equal((await live).status,'stopped')
  assert.equal((await a.send('run',approval)).status,'stopped')
  assert.equal(a.calls.length,1)
})

test('超时与提前中断均不发布，绑定变更禁止后续派发',async t => {
  const a = await setup(t,({signal}) => new Promise(resolve =>
    signal.addEventListener('abort',() => resolve(good),{once:true})))
  assert.equal((await a.run({...input,timeoutMs:1000})).status,'timeout')
  assert.equal((await a.run(input,AbortSignal.abort())).status,'stopped')
  assert.equal(a.calls.length,1)
  const b = await setup(t,() => { b.binding.linked = false; return good })
  const changed = await b.run()
  assert.equal(changed.code,'SCOPE')
  assert.equal(b.calls.length,1)
  assert.equal(changed.artifact,undefined)
})

test('命令行 stdin 到独立进程回执，每次仅一份 JSON，不启用真实账户',async t => {
  const {binding:{home}} = await setup(t,() => assert.fail())
  // Exercise the unmodified CLI with only its relative import wired to a test
  // driver. The actual order, subscription receipts and WASM verifier still run.
  await mkdir(join(home,'tools'))
  await mkdir(join(home,'web'))
  await copyFile(new URL('../tools/order.mjs',import.meta.url),join(home,'tools/order.mjs'))
  await writeFile(join(home,'web/task-order.mjs'),`
    import {taskOrder as run} from ${JSON.stringify(new URL('./task-order.mjs',import.meta.url).href)}
    export const taskOrder = options => run(options,{
      context:async() => ({id:'example-a',home:process.env.HOME,linked:true}),
      driver:async({model}) => ({text:'function solve(input){return input+1}',model,input:10,output:6})
    })
  `)
  const cli = (action,approval,spec,expected=0) => {
    const child = spawnSync(process.execPath,['tools/order.mjs',action,...(approval ? [approval] : [])],{
      cwd:home,env:{HOME:home,MAOE_TEST_HOME:home},input:JSON.stringify(spec),encoding:'utf8',timeout:10000,
    })
    assert.equal(child.status,expected)
    assert.equal(child.stdout.trim().split('\n').length,1)
    return JSON.parse(child.stdout)
  }
  const spec = {...input,subscriptions:{kimi:1}}
  const {approval} = cli('preview',null,spec)
  assert.match(approval,/^[a-f0-9]{64}$/)
  assert.equal(cli('run',approval,{...spec,timeoutMs:17000},1).code,'APPROVAL')
  const done = cli('run',approval,spec)
  assert.equal(done.status,'needs_review')
  assert.deepEqual(cli('status',approval),done)
  const other = {...spec,contract:'第二份任务'}
  const second = cli('preview',null,other)
  assert.equal(cli('stop',second.approval).status,'stopped')
  assert.equal(cli('run',second.approval,other,1).status,'stopped')
})
