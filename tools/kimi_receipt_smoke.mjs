// Opt-in macOS integration test. No login or external service. The installed
// CLI runs with a synthetic home, no child processes and exactly one loopback
// destination. A missing sandbox, mismatched CLI or extra request fails closed.
import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {existsSync,readFileSync,readlinkSync,realpathSync,writeFileSync} from 'node:fs'
import {mkdtemp,readFile,realpath,rm} from 'node:fs/promises'
import {createServer} from 'node:http'
import {tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {fileURLToPath} from 'node:url'
import test from 'node:test'

function serve(mode,res){
  if(mode==='503'||mode==='429'){
    res.writeHead(Number(mode),{'content-type':'application/json'})
    return res.end(JSON.stringify({error:{type:'test',message:'synthetic service failure'}}))
  }
  res.writeHead(200,{'content-type':'text/event-stream'})
  function send(delta,finish_reason=null,usage){
    const data={id:'chatcmpl-synthetic',object:'chat.completion.chunk',created:1,model:'k3.1-pro',
      choices:[{index:0,delta,finish_reason}],usage}
    res.write('data: '+JSON.stringify(data)+'\n\n')
  }
  send({role:'assistant',content:'{"files":{"src/a.mjs":"export const n=1"}}'})
  if(mode==='broken')return res.end()
  send({},mode==='cut'?'length':'stop',{prompt_tokens:7,completion_tokens:3,total_tokens:10})
  res.end('data: [DONE]\n\n')
}

test('installed Kimi 2.8.1 → local mock → MAOE, no credential or outbound network', {timeout:95000},async t=>{
  const node=fileURLToPath(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node',import.meta.url))
  const cli='/opt/homebrew/lib/node_modules/@moonshot-ai/kimi-code/dist/main.mjs'
  const pkg=dirname(dirname(cli))
  assert.equal(process.platform,'darwin')
  assert.equal(realpathSync('/opt/homebrew/bin/kimi'),cli)
  assert.equal(realpathSync(node),node)
  assert.equal(JSON.parse(await readFile(join(pkg,'package.json'),'utf8')).version,'2.8.1')
  const base=await mkdtemp(join(await realpath(tmpdir()),'maoe-local-cli-'))
  const original={HOME:process.env.HOME,TMPDIR:process.env.TMPDIR}
  t.after(async()=>{
    for(const [k,v] of Object.entries(original))if(v===undefined)delete process.env[k];else process.env[k]=v
    await rm(base,{recursive:true,force:true})
  })
  process.env.HOME=base
  process.env.TMPDIR=base
  const {delegate}=await import('../web/studio-delegate.mjs')
  const {SHORT_IMPLEMENTATION}=await import('../web/kimi.mjs')
  const wire=[]
  let mode,hits=0,attempts=0,assistant=false
  const server=createServer((req,res)=>{
    hits++
    if(req.method!=='POST'||req.url!=='/v1/chat/completions')return res.writeHead(404).end()
    let body=''
    req.setEncoding('utf8')
    req.on('data',s=>{body+=s})
    req.on('end',()=>{
      const {model,thinking,max_completion_tokens}=JSON.parse(body)
      wire.push([model,thinking?.effort,max_completion_tokens])
      serve(mode,res)
    })
  })
  await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const {port}=server.address()
  const exec=childProcess.execFile
  t.mock.method(childProcess,'execFile',(program,args,options,done)=>{
    assert.equal(program,'/opt/homebrew/bin/kimi')
    assert.equal(args[0],'--skills-dir')
    const home=realpathSync(options.env.KIMI_CODE_HOME)
    const unit=dirname(home)
    assert.equal(dirname(unit),base)
    assert.equal(readlinkSync(join(home,'credentials')),join(base,'.kimi-code','credentials'))
    const config=join(home,'config.toml')
    const source=readFileSync(config,'utf8')
    assert.match(source,/max_context_size = 65536/)
    const model=source.indexOf('[models.')
    assert.ok(model>0)
    writeFileSync(config,'default_model = "kimi-code/k3.1-pro"\n[providers.fixture]\ntype = "kimi"\n'+
      'base_url = "http://127.0.0.1:'+port+'/v1"\napi_key = "inert-test-placeholder"\n'+
      source.slice(model).replace('managed:kimi-code','fixture'))
    const sandbox=`(version 1)
      (deny default)
      (import "dyld-support.sb")
      (allow process-exec (literal (param "NODE")))
      (allow file-read* (literal (param "NODE")) (subpath (param "SESSION")) (subpath (param "CLI"))
        (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share") (literal "/dev/null") (literal "/dev/urandom"))
      (allow file-write* (subpath (param "SESSION")) (literal "/dev/null"))
      (allow file-read-metadata file-test-existence (path-ancestors (param "SESSION"))
        (path-ancestors (param "PROGRAM")) (path-ancestors (param "NODE")))
      (allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "kern.os")
        (sysctl-name "kern.version" "kern.hostname" "kern.maxfilesperproc" "kern.boottime"))
      (allow network-outbound (remote ip "localhost:${port}"))`
    attempts++
    assert.equal(options.env.KIMI_CODE_WATCH,'0')
    const env={...options.env,TMPDIR:unit}
    return exec('/usr/bin/sandbox-exec',['-D','NODE='+node,'-D','CLI='+pkg,'-D','PROGRAM='+cli,
      '-D','SESSION='+unit,'-p',sandbox,node,cli,...args],{...options,timeout:15000,env},(err,out,stderr)=>{
      assistant=out.includes('"assistant"')
      done(err,out,stderr)
    })
  })
  for(const [i,[scenario,expected]] of [['ok','VALID'],['broken','INCOMPLETE_STREAM'],
    ['cut','TRUNCATED'],['503','SERVER_ERROR'],['429','RATE_LIMIT']].entries()){
    mode=scenario
    assistant=false
    const node='implement-'+(i+1),dir=join(base,'orders'),prefix=join(dir,node)
    const request={dir,node,role:'builder',prompt:'IMPLEMENT synthetic'}
    if(scenario==='ok'){
      const result=await delegate(request)
      assert.equal(JSON.parse(result).files['src/a.mjs'],'export const n=1')
      const row=JSON.parse(await readFile(prefix+'.receipt.json','utf8'))
      assert.deepEqual([row.input,row.output],[7,3])
    }else{
      await assert.rejects(delegate(request))
      const failure=JSON.parse(await readFile(prefix+'.failure.json','utf8'))
      assert.equal(failure.turnFailure??failure.journalHint,expected)
      if(scenario==='broken'){
        assert.equal(assistant,true)
        assert.equal(failure.input,undefined)
        assert.equal(failure.output,undefined)
      }
      assert.ok(!existsSync(prefix+'.receipt.json')&&!existsSync(prefix+'.txt'))
      await assert.rejects(delegate(request),{code:'CHECK_USAGE'})
    }
    assert.equal(attempts,i+1)
    assert.equal(hits,i+1)
    assert.deepEqual(wire[i],['k3.1-pro','high',16384])
    t.diagnostic(scenario+' '+expected+' · one local request')
  }
  mode='ok'
  const dir=join(base,'short')
  const short={dir,node:'implement-3',role:'builder',prompt:'IMPLEMENT synthetic',[SHORT_IMPLEMENTATION]:true}
  await assert.rejects(delegate({...short,node:'review-3'}),{code:'INVALID_JOB'})
  await delegate(short)
  assert.equal(hits,6)
  assert.deepEqual(wire[5],['k3.1-pro','low',16384])
  const receipt=JSON.parse(await readFile(join(dir,'implement-3.receipt.json'),'utf8'))
  assert.equal(receipt.effort,'low')
  assert.deepEqual([receipt.input,receipt.output],[7,3])
  t.diagnostic('short · k3.1-pro low 16384 · one local request')
  await delegate({...short,node:'implement-2'})
  assert.equal(hits,7)
  assert.deepEqual(wire[6],['k3.1-pro','low',16384])
  t.diagnostic('new low effort contract · one local request')
})
