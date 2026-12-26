// Synthetic ACP and per-invocation journals. No real account or provider.
import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {createHash} from 'node:crypto'
import {EventEmitter} from 'node:events'
import {existsSync, lstatSync, readFileSync, unlinkSync, writeFileSync} from 'node:fs'
import {mkdir, readFile, stat, writeFile} from 'node:fs/promises'
import {createServer} from 'node:http'
import {join} from 'node:path'
import {PassThrough} from 'node:stream'
import test from 'node:test'
import {callKimi, ENGINEERING_INPUT, SHORT_IMPLEMENTATION, STUDIO_CODE_ORDER} from './kimi.mjs'

const model = 'kimi-code/k3.1-pro', prompt = '只看截图与分镜。'
const jpeg = Buffer.from('ffd8ffdb004300'+'01'.repeat(64)+'ffc0000b080001000101011100'+
  'ffc400260001'+'00'.repeat(16)+'1001'+'00'.repeat(16)+'ffda0008010100003f003fffd9','hex')
const image = () => {
  const value = Buffer.from(jpeg)
  value[7] = 3
  return value
}
const hash = b => createHash('sha256').update(b).digest('hex')
const sessionId = 'session_d9e4461f-d6ca-4cd4-997b-18c1630c638c'

function stub(t) {
  const state = {calls: 0, sent: [], attack: null}
  const legacy = t.mock.method(childProcess, 'execFile', (file, args, opts, cb) => {
    queueMicrotask(() => cb(Error('must not fall back'), '', ''))
  })
  t.after(() => assert.equal(legacy.mock.callCount(), 0))
  t.mock.method(childProcess, 'spawn', (file, args, opts) => {
    state.calls++
    const {cwd, env} = opts
    state.home = env.KIMI_CODE_HOME
    assert.equal(file, '/opt/homebrew/bin/kimi')
    assert.deepEqual(args, ['acp'])
    assert.ok(!opts.shell && !env.NODE_OPTIONS && !env.KIMI_API_KEY)
    assert.equal(env.HOME, cwd)
    assert.equal(env.KIMI_LOOP_MAX_STEPS_PER_TURN, '1')
    const child = Object.assign(new EventEmitter(), {
      stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(),
    })
    const emit = obj => child.stdout.write(JSON.stringify({jsonrpc:'2.0', ...obj}) + '\n')
    let stopped = false
    const stop = code => {
      if (stopped) return
      stopped = true
      setImmediate(() => child.emit('close', code))
    }
    child.kill = () => stop(1)
    child.stdin.on('end', () => stop(0))
    child.stdin.on('data', async b => {
      const {id, method, params} = JSON.parse(b)
      const send = result => emit({id,result})
      const update = u => emit({method:'session/update', params:{sessionId,update:u}})
      const attack = state.attack
      if (method === 'initialize') {
        assert.deepEqual(params.clientCapabilities, {})
        return send({protocolVersion:1,agentInfo:{name:'Kimi Code CLI',version:attack==='cli'?'9':attack==='upload'?'2.11.0':'2.8.1'},
          agentCapabilities:{promptCapabilities:{image:attack!=='unsupported'}}})
      }
      if (method === 'session/new') {
        assert.deepEqual(params, {cwd,mcpServers:[]})
        assert.match(await readFile(join(state.home,'agents','agent.md'),'utf8'),
          /name: agent\noverride: true\n.*\ntools: \[\]\nsubagents: \[\]\n/)
        assert.match(await readFile(join(state.home,'config.toml'),'utf8'),/"image_in"/)
        return send({sessionId,configOptions:[{id:'model',currentValue:attack==='changed'?'other':model},
          {id:'thinking',currentValue:'low'}]})
      }
      assert.equal(method, 'session/prompt')
      state.sent.push(params)
      if (attack === 'tool') return emit({id:99,method:'fs/read_text_file',params:{}})
      if (attack === 'permission') return emit({id:99,method:'session/request_permission',params:{}})
      if (attack === 'invalid') return child.stdout.write('login secret\n')
      if (attack === 'cross') return emit({method:'session/update',params:{sessionId:'other',update:{}}})
      if (attack === 'oversize') return child.stdout.write('x'.repeat(2*1024*1024))
      const content = params.prompt.map(x => x.type === 'text' ? x :
        {type:'image_url',imageUrl:{url:'data:image/jpeg;base64,' + x.data}})
      if (attack === 'swapped') [content[1],content[2]] = [content[2],content[1]]
      if (attack === 'text') content.length = 1
      const rows = [
        {type:'profile.bind',agentId:'main',modelAlias:model,profileName:'agent',thinkingEffort:'low',
          activeToolNames:[],subagents:[]},
        {type:'turn.prompt',agentId:'main',input:content},
        {type:'context.append_message',agentId:'main',message:{role:'user',content:attack==='omitted'?[]:content}},
        {type:'llm.tools_snapshot',agentId:'main',tools:attack==='tools'?[{}]:[]},
        {type:'usage.record',usageScope:'turn',agentId:'main',model,usage:{inputOther:41,inputCacheRead:4,output:11}},
        {type:'turn.ended',agentId:'main',reason:'completed',replyModel:{model:'k3.1-pro'}},
      ]
      if (attack === 'repeat') rows.push(rows[1])
      const main = join(state.home,'sessions','wd_work_1',sessionId,'agents','main')
      if (attack !== 'missing') {
        await mkdir(main,{recursive:true})
        await writeFile(join(main,'wire.jsonl'),rows.map(r => JSON.stringify(r)).join('\n')+'\n')
      }
      update({sessionUpdate:'agent_thought_chunk',content:{type:'text',text:'discard'}})
      update({sessionUpdate:'agent_message_chunk',content:{type:'text',text:'审'}})
      update({sessionUpdate:'agent_message_chunk',content:{type:'text',text:'核'}})
      send({stopReason:attack==='partial'?'max_tokens':'end_turn'})
      update({sessionUpdate:'usage_update',used:4091,size:32768})
    })
    return child
  })
  return state
}

test('native Kimi image turn binds both JPEGs, one isolated profile and actual usage', async t => {
  const state = stub(t)
  const images = [Buffer.from(jpeg),image()]
  const run = callKimi({prompt,model,images})
  images[0].fill(0)
  assert.deepEqual(await run,{text:'审核',model:'k3.1-pro',input:45,output:11,imageSha256:[hash(jpeg),hash(image())]})
  assert.deepEqual(state.sent,[{sessionId,prompt:[{type:'text',text:prompt},...[jpeg,image()].map(b =>
    ({type:'image',mimeType:'image/jpeg',data:b.toString('base64')}))]}])
  assert.equal(state.calls,1)
  await assert.rejects(stat(state.home),{code:'ENOENT'})
})

test('rejects invalid images, metadata, oversized thumbnails and ACP slash commands before spawning', async t => {
  const state = stub(t)
  const big = Buffer.from(jpeg)
  big.writeUInt16BE(2001,76)
  const comment = Buffer.concat([jpeg.subarray(0,2),Buffer.from('fffe000301','hex'),jpeg.subarray(2)])
  for (const images of [[],null,[null],new Array(1),['photo.jpg'],[new Uint8Array(jpeg)],[big],[comment],
    [jpeg.subarray(0,-1)],[Buffer.alloc(161*1024)],[jpeg,jpeg,jpeg]]) {
    await assert.rejects(callKimi({model,prompt,images}))
  }
  await assert.rejects(callKimi({model,prompt:' /status',images:[jpeg]}))
  assert.equal(state.calls,0)
})

test('never sends image bytes after an unproven version, route or capability', async t => {
  const state = stub(t)
  for (const attack of ['cli','changed','unsupported']) {
    state.attack = attack
    await assert.rejects(callKimi({model,prompt,images:[jpeg]}))
  }
  assert.equal(state.calls,3)
  state.attack='upload'
  await assert.rejects(callKimi({model,prompt,images:[jpeg]}),{code:'INLINE_REQUIRED'})
  assert.deepEqual(state.sent,[])
})

test('rejects omitted, swapped or unverifiable turns without repurchasing or claiming receipt', async t => {
  const state = stub(t)
  for (const attack of ['tool','permission','invalid','cross','oversize','swapped','text','omitted','tools','repeat','missing','partial']) {
    state.attack = attack
    await assert.rejects(callKimi({model,prompt,images:[jpeg,image()]}), err => {
      assert.equal(err.message,'Kimi Code 调用未完成')
      if (['swapped','partial','tools'].includes(attack))
        assert.deepEqual(err.observed,{partialInput:45,partialOutput:11})
      return true
    })
    await assert.rejects(stat(state.home),{code:'ENOENT'})
  }
  assert.equal(state.calls,12)
  assert.equal(state.sent.length,12)
})

// Real CLI, synthetic loopback endpoint. Strip the temporary login link and
// replace the generated profile before the executable can access either one.
const cli = '/opt/homebrew/bin/kimi'
async function localEndpoint(t) {
  const calls = []
  const api = createServer(async (req, res) => {
    let body = ''
    for await (const chunk of req) body += chunk
    if (req.url !== '/v1/chat/completions' || !req.headers['content-type']?.startsWith('application/json')) {
      calls.push({unexpected:true})
      res.writeHead(400).end()
      return
    }
    calls.push(JSON.parse(body))
    res.writeHead(200, {'Content-Type':'text/event-stream'})
    function send(delta, finish_reason, usage) {
      res.write('data: '+JSON.stringify({
        id:'fixture', object:'chat.completion.chunk', created:100, model:'k3.1-pro',
        choices:[{index:0,delta,finish_reason}], usage,
      })+'\n\n')
    }
    send({role:'assistant',content:'本地模拟'}, null)
    send({}, 'stop', {prompt_tokens:10,completion_tokens:4,total_tokens:14})
    res.end('data: [DONE]\n\n')
  })
  await new Promise(resolve => api.listen(0,'127.0.0.1',resolve))
  t.after(() => api.close())
  function isolate(opts){
    const home = opts.env.KIMI_CODE_HOME
    assert.equal(home,join(opts.cwd,'..','kimi'))
    assert.match(home,/\/maoe-kimi-[a-zA-Z0-9]+\/kimi$/)
    const link = join(home,'credentials')
    assert.ok(lstatSync(link).isSymbolicLink())
    unlinkSync(link)
    const path = join(home,'config.toml')
    const config = readFileSync(path,'utf8')
      .replaceAll('managed:kimi-code','test')
      .replace('https://api.kimi.com/coding/v1','http://127.0.0.1:'+api.address().port+'/v1')
      .replace('api_key = ""','api_key = "fixture"')
      .replace(/^oauth = .*$/m,'')
    assert.doesNotMatch(config,/oauth|https:|managed:/)
    assert.match(config,/http:\/\/127\.0\.0\.1:/)
    writeFileSync(path,config)
  }
  return {calls,isolate}
}

if (existsSync(cli)) test('native ACP requires inline-only transport, denies upload-capable 2.11 before session creation', async t => {
  const {calls,isolate}=await localEndpoint(t)
  const spawn = childProcess.spawn
  const methods=[]
  let version
  t.mock.method(childProcess, 'execFile', () => { throw Error('no text route') })
  t.mock.method(childProcess, 'spawn', (file,args,opts) => {
    assert.equal(file,cli)
    assert.deepEqual(args,['acp'])
    isolate(opts)
    const child=spawn(file,args,{...opts,timeout:15000,killSignal:'SIGKILL'})
    let first=''
    child.stdout.on('data',chunk=>{
      if(version!==undefined)return
      first+=chunk
      if(first.includes('\n'))version=JSON.parse(first.split('\n')[0]).result?.agentInfo?.version
    })
    const write=child.stdin.write.bind(child.stdin)
    child.stdin.write=(line,...rest)=>{
      methods.push(JSON.parse(line).method)
      return write(line,...rest)
    }
    return child
  })
  const images = [jpeg,image()]
  let reply
  try {reply = await callKimi({model,prompt,images})}
  catch(e) {
    assert.equal(version,'2.11.0')
    assert.equal(e.code,'INLINE_REQUIRED')
    assert.deepEqual(methods,['initialize'])
    assert.equal(calls.length,0)
    return
  }
  assert.equal(version,'2.8.1')
  assert.equal(calls.length,1)
  assert.equal(calls[0].tools?.length || 0,0)
  const observed = calls[0].messages.flatMap(m=>m.content).filter(p=>p.type==='image_url')
  assert.deepEqual(observed.map(p=>p.image_url.url),images.map(b=>'data:image/jpeg;base64,'+b.toString('base64')))
  assert.deepEqual(reply,{text:'本地模拟',model:'k3.1-pro',input:10,output:4,imageSha256:images.map(hash)})
})

if (existsSync(cli)) test('native engineering turn sends one text-only request and records a complete usage receipt',async t=>{
  const {calls,isolate}=await localEndpoint(t)
  const exec=childProcess.execFile
  t.mock.method(childProcess,'execFile',(file,args,opts,cb)=>{
    assert.equal(file,cli)
    isolate(opts)
    return exec(file,args,{...opts,timeout:15000,killSignal:'SIGKILL'},cb)
  })
  const result=await callKimi({model,prompt:'IMPLEMENT Synthetic',deep:true,
    [ENGINEERING_INPUT]:true,[STUDIO_CODE_ORDER]:true,[SHORT_IMPLEMENTATION]:true})
  assert.equal(calls.length,1)
  assert.equal(calls[0].unexpected,undefined)
  assert.equal(calls[0].tools?.length||0,0)
  assert.deepEqual(result,{text:'本地模拟',model:'k3.1-pro',input:10,output:4})
})
