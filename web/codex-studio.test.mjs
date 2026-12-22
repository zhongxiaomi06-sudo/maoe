import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import childProcess from 'node:child_process'
import {existsSync,mkdirSync,copyFileSync,writeFileSync} from 'node:fs'
import {mkdtemp,rm,symlink,writeFile,unlink,link} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {actions,grantFor,nativeMeter,stageDraft,verifyStudio} from './codex-studio.mjs'
import {codexProject,STUDIO_NATIVE,STUDIO_LONG_ORDER,codexProjectLimit} from './codex-work.mjs'

const options={prompt:'离线测试',deep:true,tools:[],invoke:()=>assert.fail(),
  [STUDIO_NATIVE]:{maxTokens:12000,draft:true,files:[{name:'note.md',text:'LOCAL_MAOE'}]}}
test('a native grant is not a web option, path, tool grant or historical timeout',()=>{
  assert.equal(grantFor(JSON.parse('{"STUDIO_NATIVE":true,"deep":true,"harness":"native-v1"}')),undefined)
  assert.equal(codexProjectLimit(options),720000)
  for(const v of [{deep:false},{[STUDIO_LONG_ORDER]:true},
    ...[{maxTokens:0},{maxTokens:60001},{maxTokens:5,shell:true},
      {maxTokens:5,files:[{name:'../other.md',text:'x'}]}].map(c=>({[STUDIO_NATIVE]:c}))])
    assert.throws(()=>codexProjectLimit({...options,...v}),{code:'INPUT'})
})
test('fail closed on a downgraded client, unexpected network access or writable root',()=>{
  const cwd='/work',reply={activePermissionProfile:{id:'maoe-studio',extends:null},
    runtimeWorkspaceRoots:[cwd],reasoningEffort:'high',
    sandbox:{type:'workspaceWrite',writableRoots:[],networkAccess:false,excludeTmpdirEnvVar:true,excludeSlashTmp:true}}
  verifyStudio(reply,cwd)
  for(const change of [{reasoningEffort:'low'},{isolatedDynamicTools:true},{activePermissionProfile:null},
    {runtimeWorkspaceRoots:[cwd,'/']},{sandbox:{...reply.sandbox,networkAccess:true}},
    {sandbox:{...reply.sandbox,writableRoots:['/tmp']}}])
    assert.throws(()=>verifyStudio({...reply,...change},cwd))
})
test('observed tokens are cumulative; failed checks never become passing claims',()=>{
  const m=nativeMeter({maxTokens:100})
  m.budget({inputTokens:80,outputTokens:20})
  m.budget({inputTokens:80,outputTokens:20},true)
  assert.throws(()=>m.budget({inputTokens:81,outputTokens:20}),{code:'LIMIT'})
  for(const [i,type] of ['plan','commandExecution','fileChange','imageView','dynamicToolCall'].entries()){
    const item={type,id:String(i),exitCode:1,status:'completed',success:true}
    m.item(item,false);m.item(item,true)
    assert.throws(()=>m.item(item,true))
  }
  assert.deepEqual(m.evidence().nativeActions,{commands:1,plans:1,views:1,edits:1,tools:1,failed:1})
  assert.ok(actions(m.evidence().nativeActions))
  assert.equal(actions({...m.evidence().nativeActions,private:'x'}),false)
  assert.throws(()=>nativeMeter(options[STUDIO_NATIVE]).budget(null,true),{code:'PROTOCOL'})
})
test('the in-thread submission accepts one local snapshot and rejects soft and hard links',async t=>{
  const dir=await mkdtemp(join(tmpdir(),'maoe-draft-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const draft=join(dir,'MAOE-DRAFT.txt'),source=join(dir,'note')
  await writeFile(source,'source')
  for(const make of [symlink,link]){
    await make(source,draft)
    await assert.rejects(stageDraft(dir))
    await unlink(draft)
  }
  await writeFile(draft,'body')
  assert.equal(await stageDraft(dir),'body')
})

// A real, uncredentialed desktop App Server connected to a scripted localhost
// Responses fixture. No user home, external provider, production order or game.
const desktop='/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'
test('native Mac Codex edits, checks, calls MAOE in-thread and respects its private workspace',
  {skip:!existsSync(desktop),timeout:30000},async t=>{
  const requests=[],events=[],status=[]
  const server=createServer(async(req,res)=>{
    if(req.headers.upgrade){res.writeHead(426);res.end();return}
    if(req.method!=='POST'||!req.url.endsWith('/responses')){res.writeHead(404);res.end();return}
    const chunks=[]
    for await(const part of req)chunks.push(part)
    const body=JSON.parse(Buffer.concat(chunks))
    requests.push(body)
    const i=requests.length,id='r'+i
    const next=[
      {type:'function_call',name:'exec_command',arguments:JSON.stringify({
        cmd:'node -e "console.log(40+2)" && cat note.md && ! cat ../profile/unshared && ! touch ../outside && echo local_result > MAOE-DRAFT.txt'})},
      {type:'function_call',name:'maoe_submit_draft',arguments:'{}'},
      {type:'message',role:'assistant',phase:'final_answer',content:[{type:'output_text',text:'MAOE_SUBMITTED'}]},
    ][i-1]
    if(!next){res.writeHead(400);res.end();return}
    const exec=JSON.stringify(body.input).includes('declare const tools: { exec_command')||
      JSON.stringify(requests[0]).includes('declare const tools: { exec_command')
    const item={id:'item'+i,...(exec&&next.name?{type:'custom_tool_call',name:'exec',namespace:'functions',
      input:'text(await tools.'+next.name+'('+next.arguments+'))'}:next),...(next.name?{call_id:'call'+i}:{})}
    const response={id,object:'response',status:'completed',model:body.model,output:[item],
      usage:{input_tokens:120,output_tokens:10,total_tokens:130}}
    res.writeHead(200,{'content-type':'text/event-stream','cache-control':'no-cache'})
    for(const event of [{type:'response.created',response:{id,status:'in_progress',output:[]}},
      {type:'response.output_item.added',output_index:0,item},
      {type:'response.output_item.done',output_index:0,item},
      {type:'response.completed',response}])res.write('data: '+JSON.stringify(event)+'\n\n')
    res.end()
  })
  await new Promise(ok=>server.listen(0,'127.0.0.1',ok))
  t.after(()=>{server.closeAllConnections();server.close()})
  const url='http://127.0.0.1:'+server.address().port+'/v1'
  const spawn=childProcess.spawn
  t.mock.method(childProcess,'execFileSync',()=> '')
  t.mock.method(childProcess,'spawn',(cli,args,opt)=>{
    if(args.includes('login'))return spawn(process.execPath,['-e','console.error("Logged in using ChatGPT")'],
      {cwd:opt.cwd,env:{},stdio:opt.stdio,detached:true})
    assert.equal(cli,desktop)
    const profile=join(opt.env.HOME,'test-profile')
    mkdirSync(profile)
    copyFileSync(join(opt.env.CODEX_HOME,'config.toml'),join(profile,'config.toml'))
    writeFileSync(join(opt.env.CODEX_HOME,'unshared'),'MUST_NOT_READ')
    const env={...opt.env,CODEX_HOME:profile,OPENAI_API_KEY:'loopback-fixture',
      NO_PROXY:'127.0.0.1,localhost',HTTPS_PROXY:'http://127.0.0.1:1',HTTP_PROXY:'http://127.0.0.1:1'}
    const p=spawn(cli,[...args,'-c','openai_base_url="'+url+'"'],{...opt,env})
    p.stdout.on('data',chunk=>{for(const s of String(chunk).trim().split('\n'))try{
      const msg=JSON.parse(s)
      events.push(msg.params?.error?.message??msg.error?.message??msg.params?.item?.type??msg.method??msg.id)
    }catch{}})
    p.stderr.on('data',s=>status.push(String(s).slice(0,220)))
    return p
  })
  let result
  try{result=await codexProject({...options,signal:AbortSignal.timeout(16000)})}
  catch(e){t.diagnostic(JSON.stringify({events:events.slice(-25),status:status.slice(-3),count:requests.length}));throw e}
  assert.equal(requests.length,3)
  assert.equal(requests[0].reasoning.effort,'high')
  const names=(requests[0].tools??requests[0].input.find(i=>i.type==='additional_tools').tools).flatMap(x=>x.tools??[x]).map(x=>x.name)
  assert.ok(!names.includes('spawn_agent'))
  for(const tool of ['exec_command','apply_patch','view_image','update_plan','maoe_submit_draft'])assert.ok(JSON.stringify(requests[0]).includes(tool),tool)
  const output=JSON.stringify(requests[1].input)
  assert.match(output,/42/)
  assert.match(output,/LOCAL_MAOE/)
  assert.doesNotMatch(output,/MUST_NOT_READ/)
  assert.equal(result.text,'local_result')
  assert.equal(result.harness,'native-v1')
  assert.equal(result.nativeActions.commands,1)
  assert.equal(result.nativeActions.tools,1)
  assert.equal(result.nativeActions.failed,0)
})
