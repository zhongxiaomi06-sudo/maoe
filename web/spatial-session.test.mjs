import test from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,rm,readFile,writeFile,realpath} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {once} from 'node:events'
import {request} from 'node:http'
import {delegate,digest,applyLines} from './studio-delegate.mjs'
import {assembleScripts,sessionServer,loadRelease} from './spatial-session.mjs'
import {reviewImages} from './kimi-acp.mjs'
import {PassThrough} from 'node:stream'
import {EventEmitter} from 'node:events'
import childProcess from 'node:child_process'

const folder=async t=>{
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-order-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  return dir
}
test('local revisions only touch the selected original lines, even when an edit spans many lines',()=>{
  const input='a\nb\nc\nd'
  assert.equal(applyLines(input,'@@ 2\nX\nY\n@@ 4\nZ',[2,4]),'a\nX\nY\nc\nZ')
  for(const patch of ['@@ 3\nX','@@ 2\nX\n@@ 2\nY','comment\n@@ 2\nY','@@ 0\nD','a']){
    assert.throws(()=>applyLines(input,patch,[2]))
  }
})
test('verified deliveries reuse exact inputs only and cannot be overwritten or silently replayed',async t=>{
  const dir=await folder(t)
  let calls=0
  const driver=async({model})=>{calls++;return {text:'body',input:1,output:1,model}}
  const args={dir,role:'builder',node:'test',prompt:'one',driver}
  assert.equal(await delegate(args),'body')
  assert.equal(await delegate(args),'body')
  await assert.rejects(delegate({...args,prompt:'two'}),{code:'STALE'})
  await writeFile(join(dir,'test.txt'),'other')
  await assert.rejects(delegate(args),{code:'STALE'})
  assert.equal(calls,1)
  await assert.rejects(delegate({...args,node:'../test'}),{code:'INVALID_JOB'})
})
test('unknown usage, substitutions, cancellations and pending orders fail closed',async t=>{
  const dir=await folder(t)
  for(const [i,driver] of [async()=>({model:'k3.1-pro',text:'ok'}),async()=>({model:'unknown',text:'ok',input:1,output:1}),async()=>{throw Error('private data')}].entries()){
    const args={dir,prompt:'test',role:'builder',node:'step-'+i,driver}
    await assert.rejects(delegate(args))
    await assert.rejects(delegate(args),{code:'CHECK_USAGE'})
    assert.doesNotMatch(await readFile(join(dir,args.node+'.failure.json'),'utf8'),/private data/)
  }
})
test('director revision reserves a distinct allowance, not the planning budget',async t=>{
  const dir=await folder(t)
  const driver=async({model})=>({text:'ok',model,threadModel:model,harness:'native-v1',rerouted:false,input:2000,output:200})
  for(const [node,expected] of [['lead',24000],['space-r2',40000],['review',24000]]){
    await delegate({driver,dir,prompt:'test',role:'director',node})
    const order=JSON.parse(await readFile(join(dir,node+'.request.json')))
    assert.equal(order.maxTokens,expected)
  }
})
test('CSP host permits only specific local requests, validates caller, never serves private files',async t=>{
  const results=[]
  const app=sessionServer({resources:()=>new Map([['/','page'],['/scene.js','1'],['/source/story.txt','example']]),health:async()=>{},progress:async()=>'<p>ok</p>',dialogue:async v=>{results.push(v);return 'ok'}})
  app.listen(0,'127.0.0.1')
  await once(app,'listening')
  t.after(()=>app.close())
  const port=app.address().port
  const http=(path,body='',headers={})=>new Promise((resolve,reject)=>{
    const opts={host:'127.0.0.1',port,path,method:body?'POST':'GET',headers:{host:'127.0.0.1:4833',origin:'http://127.0.0.1:4833','content-type':'application/json','x-maoe-request':'local-dialogue',...headers}}
    const call=request(opts,res=>{
      let text=''
      res.on('data',chunk=>text+=chunk)
      res.on('end',()=>resolve({code:res.statusCode,text,csp:res.headers['content-security-policy']}))
    })
    call.on('error',reject)
    call.end(body)
  })
  const payload=JSON.stringify({context:'x',messages:[{role:'user',content:'y'}]})
  assert.match((await http('/')).csp,/script-src 'sha256-/)
  assert.equal((await http('/progress')).code,200)
  assert.equal((await http('/health')).code,200)
  assert.equal((await http('/../secret')).code,404)
  assert.equal((await http('/source/story.txt')).code,403)
  assert.equal((await http('/source/story.txt','',{'sec-fetch-site':'same-origin'})).text,'example')
  assert.equal((await http('/','',{host:'invalid'})).code,403)
  assert.equal((await http('/dialogue',payload,{origin:'https://unknown.test'})).code,403)
  assert.equal((await http('/dialogue',payload,{'x-maoe-request':'x'})).code,403)
  assert.equal((await http('/dialogue','{}')).code,400)
  assert.equal((await http('/dialogue','x'.repeat(33000))).code,413)
  assert.equal((await http('/dialogue',payload)).code,200)
  assert.equal(results.length,1)
  assert.notEqual(results[0].system,'x')
})
test('bundler does not evaluate author code, refuses network, validates every local asset',async t=>{
  for(const text of ['fetch("a")','document.cookie','import x from "x"','window.location="x"','new WebSocket("x")']){
    await assert.rejects(assembleScripts({files:[text],launch:''}),{code:'DRAFT_DENIED'})
  }
  const p=await assembleScripts({files:['throw Error("only browser")'],bindings:{},launch:''})
  assert.match(p.html,/integrity="sha256-/)
  const dir=await folder(t)
  const hashes={}
  for(const name of ['index.html','scene.js','asset.glb','backdrop.png','line.mp3']){
    await writeFile(join(dir,name),name);hashes[name]=digest(name)
  }
  await writeFile(join(dir,'manifest.json'),JSON.stringify({hashes}))
  assert.equal((await loadRelease(dir)).size,5)
  await writeFile(join(dir,'asset.glb'),'substitute')
  await assert.rejects(loadRelease(dir),{code:'ASSET_CHANGED'})
})
test('author transport accepts many bounded ACP envelopes without relaxing the review ceiling',async t=>{
  const sessionId='session_00000000-0000-0000-0000-000000000000'
  t.mock.method(childProcess,'spawn',()=>{
    const child=Object.assign(new EventEmitter(),{stdout:new PassThrough(),stdin:new PassThrough(),stderr:new PassThrough()})
    child.kill=()=>queueMicrotask(()=>child.emit('close',1))
    child.stdin.on('end',()=>queueMicrotask(()=>child.emit('close',0)))
    child.stdin.on('data',d=>{
      const {id}=JSON.parse(d)
      const send=row=>child.stdout.write(JSON.stringify({jsonrpc:'2.0',...row})+'\n')
      const update=u=>send({method:'session/update',params:{sessionId,update:u}})
      if(id===1)send({id,result:{protocolVersion:1,agentInfo:{name:'Kimi Code CLI',version:'2.8.1'},agentCapabilities:{promptCapabilities:{image:true}}}})
      if(id===2)send({id,result:{sessionId,configOptions:[{id:'model',currentValue:'m'},{id:'thinking',currentValue:'high'}]}})
      if(id===3){
        for(let i=0;i<17;i++)update({sessionUpdate:'agent_thought_chunk',content:{type:'text',text:'x'.repeat(65536)}})
        update({sessionUpdate:'agent_message_chunk',content:{type:'text',text:'ok'}})
        send({id,result:{stopReason:'end_turn'}})
      }
    })
    return child
  })
  const run=author=>reviewImages('fixture',{cwd:'.',env:{},timeout:3000,blocks:[],model:'m',effort:'high',bind:()=>{},limit:4000,author})
  await assert.rejects(run(false),{code:'LIMIT'})
  assert.equal(await run(true),'ok')
})
