import test from 'node:test'
import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {EventEmitter} from 'node:events'
import {existsSync, readdirSync} from 'node:fs'
import {mkdtemp, rm, readFile, stat, writeFile, symlink, unlink} from 'node:fs/promises'
import {PassThrough} from 'node:stream'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {codexWork,codexProject,codexFailureStage,STUDIO_LONG_ORDER,STUDIO_NATIVE} from './codex-work.mjs'
import {installNativeModel} from './native-model.mjs'

const model = 'gpt-6.3-astra'
const assignment = '测试用的任务正文'
const source = '测试用的资料正文'
const key = {threadId:'thread',turnId:'turn'}
const answer = {type:'agentMessage',phase:'final_answer',text:'  已完成  '}
const completed = {method:'turn/completed',params:{threadId:'thread',turn:{id:'turn',status:'completed'}}}
const usage = (inputTokens,outputTokens,details={}) => ({method:'thread/tokenUsage/updated',
  params:{...key,tokenUsage:{total:{inputTokens,outputTokens,...details}}}})
const item = value => ({method:'item/completed',params:{...key,item:value}})
const call = (id,file) => ({id,method:'item/tool/call',params:{
  ...key, namespace:null,tool:'read_material',arguments:{file},callId:'call-'+id,
}})
const confirm = (id,file) => item({type:'dynamicToolCall',tool:'read_material',arguments:{file},
  id:'call-'+id,success:true,status:'completed'})
const draft = '# 非 ASCII\n\n咖啡与松鼠 🌳\n'
const save = (params={text:draft},id=52) => ({id,method:'item/tool/call',params:{
  ...key,namespace:null,tool:'save_draft',arguments:params,callId:'call-'+id,
}})
const saved = (text=draft) => item({type:'dynamicToolCall',tool:'save_draft',arguments:{text},
  id:'call-52',success:true,status:'completed'})

// Exercise the stdio protocol using the captured event shapes. No running CLI,
// login, inference, or credential reads. Both processes are replaced here.
async function fixture(t) {
  t.mock.method(childProcess,'execFileSync',()=> '') // never inspect the local proxy
  const dir = await mkdtemp(join(tmpdir(),'maoe-test-codex-'))
  t.after(() => rm(dir,{recursive:true,force:true}))
  await writeFile(join(dir,'TASK.md'),assignment)
  await writeFile(join(dir,'SOURCES.md'),source)
  const f = {
    options:{dir,prompt:'读取两个文件，完成任务。',deep:true},requests:[],stopped:0,calls:0,
    handshake:{isolatedDynamicTools:true,sandbox:{type:'readOnly',networkAccess:false},
      approvalPolicy:'never',instructionSources:[],modelProvider:'openai',model,thread:{id:'thread'}},
    events:[
      usage(15,3),call(50,'TASK.md'),confirm(50,'TASK.md'),
      call(51,'SOURCES.md'),confirm(51,'SOURCES.md'),
      item({type:'reasoning',text:'private'}),item(answer),usage(80,12),completed,
    ],
  }
  t.mock.method(childProcess,'spawn',(_cli,args,options) => {
    f.calls++
    const child = Object.assign(new EventEmitter(),{
      stdin:new PassThrough(),stdout:new PassThrough(),stderr:new PassThrough(),
      kill(){ f.stopped++; f.onStop?.(); queueMicrotask(() => child.emit('close',null)) },
    })
    if (args.includes('login')) {
      child.stdin.on('finish',() => {
        child.stderr.write(f.status ?? 'Logged in using ChatGPT\n')
        child.emit('close',0)
      })
      return child
    }
    if (f.spawnError) throw f.spawnError
    f.command = {args,options,files:readdirSync(options.cwd)}
    function emit(...messages) {
      const bytes = Buffer.from(messages.map(m=>JSON.stringify(m)+'\n').join(''))
      for(let i=0;i<bytes.length;i+=13) child.stdout.write(bytes.subarray(i,i+13))
    }
    child.stdin.on('data',chunk => {
      const msg = JSON.parse(chunk.toString())
      f.requests.push(msg)
      queueMicrotask(() => {
        if (msg.method && msg.method===f.intercept) return f.interrupt(child,emit)
        if (msg.method === 'initialize') emit({id:msg.id,result:{}})
        if (msg.method === 'thread/start') emit({id:msg.id,result:{cwd:options.cwd,
          ...(f.native?{runtimeWorkspaceRoots:[options.cwd]}:{}),...f.handshake}})
        if (msg.method === 'turn/start') {
          if (f.abort) return f.abort()
          if (f.error) return emit({id:msg.id,error:{message:f.error}})
          emit({id:msg.id,result:{turn:{id:'turn'}}},...f.events)
        }
        if (msg.result) f.onResult?.(msg,emit)
      })
    })
    return child
  })
  return f
}

function failsAt(code,stage) {
  return error => {
    assert.equal(error.code,code)
    assert.equal(error.observed.failureStage,stage)
    assert.equal(codexFailureStage(stage),true)
    assert.doesNotMatch(JSON.stringify(error)+error.message,/sensitive|private|已完成|\/tmp\/|\.json|SECRET/)
    return true
  }
}

test('setup and spawn failures expose only their host phase, without trusting injected observations',async t=>{
  const f=await fixture(t)
  for(const value of [null,undefined,false,1,'','unknown','TURN\n','exit','constructor','__proto__',['EXIT'],{toString:()=>'INIT'}])
    assert.equal(codexFailureStage(value),false)
  await assert.rejects(codexProject({...visual,[STUDIO_NATIVE]:{maxTokens:0}}),failsAt('INPUT','SETUP'))
  assert.equal(f.calls,0)
  f.status='sensitive'
  await assert.rejects(codexWork(f.options),failsAt('AUTH','SETUP'))
  assert.equal(f.calls,1)
  delete f.status
  f.spawnError=Object.assign(Error('private'),{observed:{failureStage:'RECEIPT',partialInput:17,detail:'SECRET'}})
  await assert.rejects(codexWork(f.options),error=>{
    assert.deepEqual(error.observed,{failureStage:'SPAWN'})
    return failsAt('UNAVAILABLE','SPAWN')(error)
  })
  assert.equal(f.calls,3)
  assert.equal(f.stopped,0)
})

test('classify app-server startup, protocol, exit and timeout at the first observed failure',async t=>{
  const f=await fixture(t)
  for (const [intercept,code,stage,interrupt] of [
    ['initialize','UNAVAILABLE','SPAWN',child=>child.emit('error',Error('private'))],
    ['initialize','UNAVAILABLE','INIT',child=>{child.emit('spawn');child.emit('error',Error('private'))}],
    ['initialize','UNAVAILABLE','INIT',(_,emit)=>emit({id:1,error:{message:'private'}})],
    ['thread/start','NETWORK','THREAD',(_,emit)=>emit({id:2,error:{message:'network private'}})],
    ['thread/start','TOOL_DENIED','THREAD',(_,emit)=>emit({id:2,result:{approvalPolicy:'sensitive'}})],
    ['turn/start','UNAVAILABLE','TURN',(_,emit)=>emit({id:3,error:{message:'private'}})],
    ['initialize','PROTOCOL','STREAM',child=>child.stdout.write('private\n')],
    ['thread/start','PROTOCOL','STREAM',child=>child.stdin.emit('error',Error('private'))],
    ['turn/start','UNAVAILABLE','EXIT',(child,emit)=>{
      emit({id:3,result:{turn:{id:'turn'}}},usage(31,7),item(answer))
      child.stderr.write('private 429 auth')
      child.emit('close',1)
    }],
    ['initialize','UNAVAILABLE','EXIT',child=>child.emit('close',0)],
    ['initialize','TIMEOUT','INIT'],['thread/start','TIMEOUT','THREAD'],['turn/start','TIMEOUT','TURN'],
  ]) {
    const ctl=new AbortController(),calls=f.calls,stops=f.stopped
    f.intercept=intercept
    f.interrupt=interrupt??(()=>ctl.abort('private'))
    await assert.rejects(codexWork({...f.options,signal:ctl.signal}),e=>{
      if(stage==='EXIT'&&intercept==='turn/start')
        assert.deepEqual([e.observed.partialInput,e.observed.partialOutput],[31,7])
      return failsAt(code,stage)(e)
    })
    assert.equal(f.calls,calls+2)
    assert.equal(f.stopped,stops+1)
  }
})

test('a matching completed native turn with invalid final usage is a receipt failure only',async t=>{
  const f=await fixture(t)
  f.native=true
  f.handshake={...f.handshake,isolatedDynamicTools:false,reasoningEffort:'high',
    activePermissionProfile:{id:'maoe-studio',extends:null},
    sandbox:{type:'workspaceWrite',networkAccess:false,writableRoots:[],excludeTmpdirEnvVar:true,excludeSlashTmp:true}}
  const options={prompt:'test',deep:true,tools:[],invoke:()=>assert.fail(),[STUDIO_NATIVE]:{maxTokens:500}}
  const ending=change=>({method:'turn/completed',params:{threadId:'thread',turn:{...completed.params.turn,...change}}})
  for(const [events,code,stage] of [
    [[item(answer),completed],'PROTOCOL','RECEIPT'],
    [[usage(90,0),item(answer),completed],'PROTOCOL','RECEIPT'],
    [[usage(90,3),completed],'PROTOCOL','RECEIPT'],
    [[usage(90,3),item(answer),ending({id:'other'})],'PROTOCOL','TURN'],
    [[usage(90,3),item(answer),ending({status:'failed',error:{message:'private'}})],'UNAVAILABLE','TURN'],
    [[usage(90,3),item(answer),ending({status:'failed',error:{message:'429 sensitive'}})],'LIMIT','TURN'],
    [[request(70,'sensitive')],'TOOL_DENIED','TOOL'],
    [[usage(501,1)],'LIMIT','TURN'],
  ]){
    f.events=events
    await assert.rejects(codexProject(options),e=>{
      assert.equal(e.observed.harness,'native-v1')
      if(events[0].method==='thread/tokenUsage/updated')assert.equal(e.observed.partialInput,events[0].params.tokenUsage.total.inputTokens)
      return failsAt(code,stage)(e)
    })
  }
  f.events=[usage(90,3),item(answer),completed]
  const success=await codexProject(options)
  assert.equal(success.text,'已完成')
  assert.ok(!('failureStage' in success || 'observed' in success))
})

test('isolated Codex app server reads the two fixed snapshots only upon dynamic calls',async t => {
  const f = await fixture(t)
  const {ms,...result} = await codexWork(f.options)
  assert.ok(Number.isFinite(ms))
  assert.deepEqual(result,{text:'已完成',model,responseModel:null,input:80,output:12,
    threadModel:model,threadEffort:null,rerouted:false,cachedInput:null,reasoningOutput:null,
    tools:['TASK.md','SOURCES.md'].map(file=>({name:'read_material',file,ok:true}))})
  const {args,options,files} = f.command
  assert.ok(args.includes('app-server') && args.includes('--stdio') && args.includes('--strict-config'))
  assert.equal(options.shell,false)
  assert.ok(Object.keys(options.env).every(k=>['PATH','HOME','CODEX_HOME','HTTPS_PROXY'].includes(k)))
  assert.deepEqual(files,[])
  assert.equal(existsSync(options.cwd),false)
  assert.equal(existsSync(options.env.CODEX_HOME),false)
  assert.equal(f.stopped,1)
  const [init, initialized, start, turn, first, second] = f.requests
  assert.equal(init.params.capabilities.experimentalApi,true)
  assert.equal(initialized.method,'initialized')
  assert.equal(start.params.ephemeral,true)
  assert.equal(start.params.isolatedDynamicTools,true)
  assert.deepEqual(start.params.environments,[])
  assert.equal(start.params.sandbox,'read-only')
  assert.equal(start.params.dynamicTools.length,1)
  assert.deepEqual(start.params.dynamicTools[0].inputSchema.properties.file.enum,['TASK.md','SOURCES.md'])
  assert.equal(turn.params.effort,'high')
  assert.ok(!JSON.stringify([start,turn]).includes(assignment))
  assert.ok(!JSON.stringify([start,turn]).includes(source))
  assert.equal(first.result.contentItems[0].text,assignment)
  assert.equal(second.result.contentItems[0].text,source)
})

test('refuse to supply even the prompt if the host ignores isolation or reroutes the model',async t => {
  const f = await fixture(t)
  for (const [change,code] of [
    [{isolatedDynamicTools:false},'TOOL_DENIED'],
    [{sandbox:{type:'readOnly',networkAccess:true}},'TOOL_DENIED'],
    [{model:'other'},'ROUTES'],
  ]) {
    const before = f.handshake
    f.handshake = {...before,...change}
    await assert.rejects(codexWork(f.options),{code})
    f.handshake = before
  }
  assert.ok(!f.requests.some(r=>r.method==='turn/start'))
})

test('tool claims, incomplete receipts, unsafe arguments and unapproved requests fail closed',async t => {
  const f = await fixture(t)
  for (const bad of [
    [], [call(50,'TASK.md'),confirm(50,'TASK.md')],
    [call(50,'TASK.md'),confirm(50,'SOURCES.md')], [call(50,'../../secrets')],
    [call(50,'TASK.md'),call(50,'SOURCES.md')], [confirm(50,'TASK.md')],
    [call(50,'TASK.md'),confirm(50,'TASK.md'),call(51,'TASK.md')],
    [{id:82,method:'item/commandExecution/requestApproval',params:key}],
    [item({type:'commandExecution'})],
  ]) {
    f.events = [...bad,item(answer),completed]
    await assert.rejects(codexWork(f.options),{code:'TOOL_DENIED'})
  }
  assert.ok(!JSON.stringify(f.requests).includes(source))
})

test('no partial output on cancellation, no billing inference or leaked diagnostics',async t => {
  const f = await fixture(t)
  f.options.deep = false
  f.events = f.events.filter(e=>e.method!=='thread/tokenUsage/updated')
  const res = await codexWork(f.options)
  assert.equal(res.input,null)
  assert.equal(res.output,null)
  assert.equal(f.requests.find(r=>r.method==='turn/start').params.effort,'low')
  f.error = '429 secret'
  await assert.rejects(codexWork(f.options),e=>e.code==='LIMIT'&&!e.message.includes('secret'))
  const ctl = new AbortController()
  f.abort = () => ctl.abort()
  await assert.rejects(codexWork({...f.options,signal:ctl.signal}),{code:'TIMEOUT'})
  assert.equal(f.stopped,3)
})

test('material symlinks and oversized prompts rejected before any process launch',async t => {
  const f = await fixture(t)
  const path = join(f.options.dir,'SOURCES.md')
  await unlink(path)
  await symlink('TASK.md',path)
  await assert.rejects(codexWork(f.options),{code:'TOOL_DENIED'})
  await assert.rejects(codexWork({...f.options,prompt:'x'.repeat(12001)}),{code:'LIMIT'})
  assert.equal(f.calls,0)
})

test('build mode creates one verified file and returns its exact UTF-8 instead of chat prose',async t => {
  const f = await fixture(t)
  f.events.splice(5,0,save(),saved())
  const result = await codexWork({...f.options,artifact:true})
  const path = join(f.options.dir,'artifact.md')
  assert.equal(result.text,draft)
  assert.equal(await readFile(path,'utf8'),draft)
  assert.equal((await stat(path)).mode & 0o777,0o600)
  assert.equal(result.tools.length,3)
  assert.deepEqual(result.tools.at(-1),{name:'save_draft',file:'artifact.md',ok:true})
  const defs = f.requests.find(m=>m.method==='thread/start').params.dynamicTools
  assert.deepEqual(defs.map(d=>d.name),['read_material','save_draft'])
  assert.deepEqual(Object.keys(defs[1].inputSchema.properties),['text'])
  assert.ok(!JSON.stringify(f.requests.find(r=>r.id===52)).includes(draft))
  const calls = f.calls
  await assert.rejects(codexWork({...f.options,artifact:true}),{code:'TOOL_DENIED'})
  assert.equal(f.calls,calls)
  assert.equal(await readFile(path,'utf8'),draft)
})

test('save requires explicit build mode, both prior reads, a bounded draft and no path argument',async t => {
  const f = await fixture(t)
  const reads = f.events.slice(0,5)
  for (const [artifact,events,code] of [
    [false,[...reads,save()]], [true,[save()]], [true,reads],
    [true,[...reads,save({text:draft,path:'other.md'})]], [true,[...reads,save({text:' '})]],
    [true,[...reads,save({text:'a'.repeat(20001)})],'LIMIT'],
  ]) {
    f.events = [...events,item(answer),completed]
    await assert.rejects(codexWork({...f.options,artifact}),{code:code??'TOOL_DENIED'})
    assert.deepEqual(readdirSync(f.options.dir).sort(),['SOURCES.md','TASK.md'])
  }
})

test('missing or mismatched save receipts and duplicate writes never count as completed',async t => {
  const f = await fixture(t)
  const reads = f.events.slice(0,5)
  const path = join(f.options.dir,'artifact.md')
  for (const after of [[],[saved('different')],[saved(),save({text:'different'},53)]]) {
    f.events = [...reads,save(),...after,item(answer),completed]
    await assert.rejects(codexWork({...f.options,artifact:true}),{code:'TOOL_DENIED'})
    assert.equal(await readFile(path,'utf8'),draft)
    await unlink(path)
  }
  await symlink('TASK.md',path)
  await assert.rejects(codexWork({...f.options,artifact:true}),{code:'TOOL_DENIED'})
  assert.equal(await readFile(join(f.options.dir,'TASK.md'),'utf8'),assignment)
})

const projectTool = {
  name:'project_read', description:'Read an approved project entry',
  parameters:{type:'object',properties:{path:{type:'string'}},required:['path'],additionalProperties:false},
}

// Minimal single-component JPEG fixture. Optional COM segments exercise exact
// byte limits without reading any local files or requiring an image library.
const jpeg = Buffer.from('ffd8ffdb004300'+'01'.repeat(64)+'ffc0000b080001000101011100'+
  'ffc400260001'+'00'.repeat(16)+'1001'+'00'.repeat(16)+'ffda0008010100003f003fffd9','hex')
function padded(size) {
  const segments = [jpeg.subarray(0,2)]
  for (let remaining = size - jpeg.length; remaining > 0;) {
    const segment = Buffer.alloc(Math.min(remaining,60000))
    segment.writeUInt16BE(0xfffe)
    segment.writeUInt16BE(segment.length-2,2)
    segments.push(segment)
    remaining -= segment.length
  }
  return Buffer.concat([...segments,jpeg.subarray(2)])
}
const visual = {prompt:'核对缩略图',tools:[projectTool],invoke:()=>assert.fail()}

test('project JPEG snapshots go inline only after isolation, with exact byte limits',async t=>{
  const f = await fixture(t)
  f.events = [item(answer),usage(92,7),completed]
  const images = [padded(160*1024),padded(153*1024),padded(71*1024)]
  const expected = images.map(b=>({type:'image',url:'data:image/jpeg;base64,'+b.toString('base64')}))
  const pending = codexProject({...visual,images})
  images[0].fill(0)
  const result = await pending
  const turn = f.requests.find(m=>m.method==='turn/start')
  assert.deepEqual(turn.params.input,[{type:'text',text:visual.prompt},...expected])
  assert.equal(result.input,92)
  assert.deepEqual(f.command.files,[])
  assert.doesNotMatch(JSON.stringify([result,f.command,f.requests.filter(m=>m!==turn)]),/data:image/)
  f.requests.length = 0
  f.handshake.isolatedDynamicTools = false
  await assert.rejects(codexProject({...visual,images:[jpeg]}),{code:'TOOL_DENIED'})
  assert.doesNotMatch(JSON.stringify(f.requests),/data:image/)
})

test('project rejects paths, URLs, broken JPEGs and excessive input before probing login',async t=>{
  const f = await fixture(t)
  for (const images of [null,[],jpeg,new Array(1),['/tmp/sample.jpg'],['https://example.invalid/a.jpg'],
    ['data:image/jpeg;base64,'+jpeg.toString('base64')],[{type:'localImage',path:'a.jpg'}],
    [new Uint8Array(jpeg)],[Buffer.alloc(0)],[Buffer.from('ffd800ffd9','hex')],[jpeg.subarray(0,-1)],
    [Buffer.concat([jpeg,Buffer.from('extra')])],[Buffer.from('ffd8ffdbffff00ffd9','hex')]]) {
    await assert.rejects(codexProject({...visual,images}),{code:'INPUT'})
  }
  for (const images of [[jpeg,jpeg,jpeg,jpeg],[padded(160*1024+1)],
    [padded(128*1024),padded(128*1024),padded(128*1024+1)]]) {
    await assert.rejects(codexProject({...visual,images}),{code:'LIMIT'})
  }
  assert.equal(f.calls,0)
})

test('supplying images to a non-project task does not attach them',async t=>{
  const f = await fixture(t)
  await codexWork({...f.options,images:[jpeg]})
  const turn = f.requests.find(m=>m.method==='turn/start')
  assert.deepEqual(turn.params.input,[{type:'text',text:f.options.prompt}])
})

function request(id,path,tool=projectTool.name) {
  return {id,method:'item/tool/call',params:{...key,tool,arguments:{path},callId:'req-'+id}}
}
function receipt(request,success=true) {
  const {tool,arguments:args,callId} = request.params
  return item({type:'dynamicToolCall',tool,arguments:args,id:callId,
    status:success?'completed':'failed',success})
}

test('project adapter maps the granted schema and correlates parallel calls returned out of order',async t=>{
  const f = await fixture(t)
  const a = request(91,'first'), b = request(92,'second'), c = request(93,'third')
  f.events = [a,b]
  const started = [], replies = []
  let unblock
  f.onResult = (message,emit) => {
    replies.push(message.id)
    if (message.id === b.id) {
      emit(receipt(b))
      unblock('A')
    } else if (message.id === a.id) emit(receipt(a),c)
    else emit(receipt(c),usage(1010,60),item(answer),completed)
  }
  const response = await codexProject({prompt:'审核材料',tools:[projectTool],deep:true,
    async invoke(name,args) {
      started.push([name,args.path])
      if (args.path === 'first') return new Promise(resolve => {unblock=resolve})
      return args.path === 'second'?'B':'C'
    }})
  assert.deepEqual(started,['first','second','third'].map(s=>[projectTool.name,s]))
  assert.deepEqual(replies,[92,91,93])
  assert.deepEqual(f.requests.filter(m=>m.result).map(m=>m.result.contentItems[0].text),['B','A','C'])
  const thread = f.requests.find(m=>m.method==='thread/start').params
  assert.ok(thread.isolatedDynamicTools && thread.ephemeral)
  assert.deepEqual(thread.dynamicTools,[{name:projectTool.name,type:'function',deferLoading:false,
    description:projectTool.description,inputSchema:projectTool.parameters}])
  assert.equal(f.requests.find(m=>m.method==='turn/start').params.effort,'high')
  assert.equal(response.text,'已完成')
  assert.equal(response.input,1010)
  assert.equal(response.output,60)
  assert.equal(response.model,model)
  assert.equal(response.responseModel,null)
  assert.ok(response.ms>=0)
  assert.equal(existsSync(f.command.options.cwd),false)
})

test('project reply without tools does not invent usage or a tool receipt',async t=>{
  const f = await fixture(t)
  f.events = [item(answer),completed]
  const res = await codexProject({prompt:'答疑',tools:[projectTool],invoke:()=>assert.fail()})
  assert.equal(res.text,'已完成')
  assert.equal(res.output,null)
  assert.equal(res.cachedInput,null)
  assert.equal(res.reasoningOutput,null)
  assert.ok(!('tools' in res))
  assert.equal(f.requests.find(m=>m.method==='turn/start').params.effort,'low')
})

async function projectHost(t) {
  const f=await fixture(t)
  const timers=[]
  t.mock.method(AbortSignal,'timeout',ms=>{
    const controller=new AbortController()
    timers.push({ms,controller})
    return controller.signal
  })
  const engine=await installNativeModel({},async()=>({}),[
    {id:'codex',model,provider:'mock-codex',ready:true},
  ])
  const options={tools:[],invoke:()=>assert.fail(),prompt:'test',signal:new AbortController().signal}
  f.events=[item(answer),usage(100,21,{cachedInputTokens:48,reasoningOutputTokens:11}),completed]
  return {f,timers,options,project:extra=>engine.project('codex',{...options,...extra})}
}

test('only a private host capability extends both Codex project limits, never model input',async t=>{
  const {f,timers,project}=await projectHost(t)
  const attempt=async (extra,limit)=>{
    timers.length=0
    assert.equal((await project(extra)).text,'已完成')
    assert.deepEqual(timers.map(x=>x.ms),[limit,5000,limit])
  }
  await attempt({...JSON.parse('{"timeoutMs":720000,"STUDIO_LONG_ORDER":true,"studio-long-order":true}'),
    [Symbol.for('studio-long-order')]:true},540_000)
  for(const deep of [false,true])await attempt({deep,[STUDIO_LONG_ORDER]:true},720_000)
  await attempt({},540_000)
  const calls=f.calls
  for(const bad of [{tools:[projectTool]},{images:[jpeg]},{[STUDIO_LONG_ORDER]:900_000}])
    await assert.rejects(project({[STUDIO_LONG_ORDER]:true,...bad}),{code:'INPUT'})
  assert.equal(f.calls,calls)
  assert.doesNotMatch(JSON.stringify(f.requests),/studio-long-order|timeoutMs|720000/)
})

test('late Codex completion keeps observed usage only, with cancellation taking precedence',async t=>{
  const {f,timers,project}=await projectHost(t)
  for(const cancel of [false,true]){
    const ctl=new AbortController()
    timers.length=0
    f.onStop=()=>{
      timers[0].controller.abort()
      if(cancel)ctl.abort(new Error('private reason'))
    }
    await assert.rejects(project({signal:ctl.signal,[STUDIO_LONG_ORDER]:true}),e=>{
      assert.equal(e.code,cancel?'CANCELLED':'TIMEOUT')
      assert.deepEqual(e.observed,{partialInput:100,partialOutput:21,threadModel:model,
        threadEffort:null,rerouted:false,cachedInput:48,reasoningOutput:11})
      assert.doesNotMatch(JSON.stringify(e),/已完成|private reason/)
      return true
    })
  }
  const untrusted=Object.assign(Error('private'),{observed:{partialInput:500}})
  await assert.rejects(project({signal:AbortSignal.abort(untrusted)}),
    e=>e.code==='CANCELLED'&&e.observed===undefined)
  assert.equal(f.stopped,2)
})

test('cancellation mid-tool preserves Codex partial meter and drops late output',async t=>{
  const {f,project}=await projectHost(t)
  const ctl=new AbortController()
  f.events=[usage(29,7),request(90,'abort')]
  await assert.rejects(project({tools:[projectTool],signal:ctl.signal,invoke(){
    ctl.abort('private reason')
    return 'private output'
  }}),e=>{
    assert.equal(e.code,'CANCELLED')
    assert.deepEqual([e.observed.partialInput,e.observed.partialOutput],[29,7])
    assert.doesNotMatch(JSON.stringify(e),/private/)
    return true
  })
  assert.equal(f.stopped,1)
  assert.ok(!f.requests.some(r=>r.result))
})

test('timeout keeps the last valid meter per direction, including only its own subsets',async t=>{
  const {f,timers,project}=await projectHost(t)
  f.events=[usage(29,7,{cachedInputTokens:11,reasoningOutputTokens:5}),
    usage(36,0,{reasoningOutputTokens:0}),usage(null,12,{cachedInputTokens:0,reasoningOutputTokens:3}),
    usage(-1,'99'),{method:'thread/tokenUsage/updated',params:key},request(90,'expire')]
  await assert.rejects(project({tools:[projectTool],invoke(){
    timers[0].controller.abort()
    return 'private output'
  }}),e=>{
    assert.equal(e.code,'TIMEOUT')
    const o=e.observed
    assert.deepEqual([o.partialInput,o.partialOutput,o.cachedInput,o.reasoningOutput],[36,12,null,3])
    assert.doesNotMatch(JSON.stringify(e),/private/)
    return true
  })
})

test('a successful turn never substitutes earlier bounds for its latest totals',async t=>{
  const {f,project}=await projectHost(t)
  for(const [last,expected] of [
    [usage(undefined,12,{reasoningOutputTokens:2}),[null,12,null,2]],
    [{method:'thread/tokenUsage/updated',params:key},[null,null,null,null]],
  ]){
    f.events=[usage(29,7,{cachedInputTokens:11,reasoningOutputTokens:5}),last,item(answer),completed]
    const r=await project()
    assert.deepEqual([r.input,r.output,r.cachedInput,r.reasoningOutput],expected)
    assert.ok(!('partialInput' in r || 'partialOutput' in r))
  }
})

test('the native thread default, requested effort and response identity are separate evidence',async t=>{
  const f=await fixture(t)
  f.handshake.reasoningEffort='medium'
  const latest=usage(100,20,{cachedInputTokens:61,reasoningOutputTokens:7})
  latest.params.tokenUsage.last={inputTokens:8,outputTokens:4,cachedInputTokens:0}
  f.events=[usage(50,12,{cachedInputTokens:44,reasoningOutputTokens:3}),latest,item(answer),completed]
  const result=await codexProject({...visual,deep:true})
  assert.equal(f.requests.find(r=>r.method==='turn/start').params.effort,'high')
  assert.equal(result.threadModel,model)
  assert.equal(result.threadEffort,'medium')
  assert.equal(result.responseModel,null)
  assert.equal(result.rerouted,false)
  assert.deepEqual([result.input,result.output,result.cachedInput,result.reasoningOutput],[100,20,61,7])
})

test('subcounts require the corresponding totals and do not mistake missing data for a true zero',async t=>{
  const f=await fixture(t)
  f.handshake.reasoningEffort='unknown-value'
  for(const [input,output,cache,reasoning,expected] of [
    [20,3,0,0,[0,0]], [20,3,20,3,[20,3]], [20,3,21,4,[null,null]],
    [20,3,-1,2.5,[null,null]], [null,3,0,1,[null,1]], [20,0,2,0,[2,null]],
  ]){
    f.events=[item(answer),usage(input,output,{cachedInputTokens:cache,reasoningOutputTokens:reasoning}),completed]
    const r=await codexProject(visual)
    assert.deepEqual([r.cachedInput,r.reasoningOutput],expected)
    assert.equal(r.threadEffort,null)
  }
})

test('only a matching reroute is identified and rejected, preserving the last observed partial usage',async t=>{
  const f=await fixture(t)
  for(const turnId of ['turn','other']){
    f.events=[usage(15,4,{cachedInputTokens:8,reasoningOutputTokens:0}),
      {method:'model/rerouted',params:{...key,turnId,fromModel:model,toModel:'other-model'}},
      item(answer),completed]
    await assert.rejects(codexProject(visual),err=>{
      assert.equal(err.code,'ROUTES')
      const o=err.observed
      assert.equal(o.threadModel,model)
      assert.equal(o.rerouted,turnId==='turn'?true:null)
      assert.deepEqual([o.partialInput,o.partialOutput,o.cachedInput,o.reasoningOutput],[15,4,8,0])
      assert.ok(!JSON.stringify(o).includes('other-model'))
      return true
    })
  }
})

test('project agent cannot invoke ungranted tools, malformed requests, duplicate or pending callbacks',async t=>{
  const f = await fixture(t)
  const calls = []
  const options = {prompt:'查证',tools:[projectTool],invoke:async(name,args)=>{
    calls.push([name,args])
    return 'ok'
  }}
  const first = request(88,'first')
  for (const invalid of [
    [request(88,'first','save_draft')], [request(88,'first','shell')],
    [request(88,'first','toString')],
    [{...first,params:{...first.params,threadId:'other'}}],
    [{...first,params:{...first.params,arguments:{path:'a',extra:true}}}],
    [{...first,params:{...first.params,arguments:{}}}],
    [first,{...first,id:89}], [first,{...first,params:{...first.params,callId:'new'}}],
    [first,receipt(first)], [first,item(answer),completed],
  ]) {
    f.events = invalid
    await assert.rejects(codexProject(options),failsAt('TOOL_DENIED','TOOL'))
  }
  assert.equal(calls.length,0)
  const prior = f.calls
  await assert.rejects(codexProject({...options,tools:[projectTool,projectTool]}),{code:'INPUT'})
  assert.equal(prior,f.calls)
})

test('a rejected host tool returns an opaque failure, never its stack, message or raw arguments',async t=>{
  const f = await fixture(t)
  const req = request(70,'unavailable')
  f.events = [req]
  f.onResult = (_,emit) => emit(receipt(req,false),item(answer),completed)
  const r = await codexProject({prompt:'查证',tools:[projectTool],
    async invoke() { throw Error('private diagnostic /private/example') }})
  const reply = f.requests.find(m=>m.id===req.id)
  assert.equal(reply.result.success,false)
  assert.doesNotMatch(JSON.stringify([reply,r]),/private|unavailable/)
})

test('project abort suppresses a late tool result and kills the server once',async t=>{
  const f = await fixture(t)
  const controller = new AbortController()
  f.events = [request(70,'cancel')]
  await assert.rejects(codexProject({prompt:'查证',tools:[projectTool],signal:controller.signal,
    async invoke() { controller.abort(); return 'late output' }}),{code:'TIMEOUT'})
  assert.equal(f.stopped,1)
  assert.ok(!f.requests.some(m=>m.result))
})
