// Disposable owner and two synthetic profiles. No CLI, network or actual login.
import assert from 'node:assert/strict'
import childProcess from 'node:child_process'
import {EventEmitter} from 'node:events'
import {readlinkSync, writeFileSync} from 'node:fs'
import {chmod, link, mkdir, mkdtemp, readdir, realpath, rename, rm, stat, symlink, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {PassThrough} from 'node:stream'
import test from 'node:test'
import {accountHome} from './account-link.mjs'
import {kimiCredentials, kimiProfile} from './kimi-subscription.mjs'
import {kimiStatus, probeKimi} from './kimi.mjs'

const pinned='kimi-code/k3.1-pro', current='kimi-code/kimi-for-coding'
const version='2.11.0', cli='/opt/homebrew/bin/kimi'
const provider='managed:kimi-code  type=kimi  models=2  source=oauth\n'
const listing=provider+'\nDefault model: '+current+'\n'
const sessionId='session_69cb5762-4c75-440b-bd47-d2a31a55ba02'

function catalog(state,file,args,options){
  const {env}=options
  const sent=[]
  state.catalogs.push({file,args,options,sent,
    config:readlinkSync(join(env.KIMI_CODE_HOME,'config.toml')),
    login:readlinkSync(join(env.KIMI_CODE_HOME,'credentials'))})
  const child=Object.assign(new EventEmitter(),{stdin:new PassThrough(),stdout:new PassThrough()})
  let stopped=false
  function close(code){
    if(!stopped)setImmediate(()=>child.emit('close',code))
    stopped=true
  }
  child.kill=()=>close(1)
  child.stdin.on('end',()=>close(state.attack==='exit'?1:0))
  child.stdin.on('data',data=>{
    const request=JSON.parse(data)
    sent.push(request)
    const {id,method}=request
    const emit=message=>JSON.stringify({jsonrpc:'2.0',...message})+'\n'
    if(method==='initialize'){
      const agentInfo={name:'Kimi Code CLI',version:state.attack==='version'?'2.8.1':version}
      return child.stdout.write(emit({id,result:{protocolVersion:1,agentInfo}}))
    }
    if(method!=='session/new')return close(1)
    const model={id:'model',type:'select',currentValue:current,options:state.aliases.map(value=>({value}))}
    const result={sessionId,configOptions:[model]}
    switch(state.attack){
      case 'auth':return child.stdout.write(emit({id,error:{code:-32000,message:'PRIVATE'}}))
      case 'permission':return child.stdout.write(emit({id:99,method:'session/request_permission',params:{}}))
      case 'read':return child.stdout.write(emit({id:99,method:'fs/read_text_file',params:{}}))
      case 'malformed':return child.stdout.write('PRIVATE\n')
      case 'overflow':return child.stdout.write('x'.repeat(256*1024+1))
      case 'no-session':result.sessionId='';break
      case 'wrong-default':model.currentValue=pinned;break
      case 'missing':result.configOptions=[];break
      case 'ambiguous':result.configOptions.push(model);break
      case 'stale':writeFileSync(state.config,'changed during catalog');break
    }
    const update=emit({method:'session/update',params:{sessionId,update:{
      sessionUpdate:'available_commands_update',availableCommands:[]}}})
    const response=emit({id,result})+update
    child.stdout.write(response.slice(0,18))
    child.stdout.write(response.slice(18)+(state.attack==='trailing'?'PRIVATE':''))
  })
  return child
}

async function fixture(t){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-subscription-')))
  const prev=process.env.HOME
  t.after(async()=>{
    if(prev===undefined)delete process.env.HOME
    else process.env.HOME=prev
    await rm(owner,{recursive:true,force:true})
  })
  process.env.HOME=owner
  assert.equal(accountHome(),owner)
  const base=join(owner,'.maoe-independent'),root=join(base,'kimi-subscription')
  const home=join(root,'.kimi-code'),daily=join(owner,'.kimi-code')
  const config=join(home,'config.toml'),credentials=join(home,'credentials')
  await mkdir(credentials,{mode:0o700,recursive:true})
  await mkdir(daily,{mode:0o700})
  for(const path of [config,join(daily,'config.toml')])await writeFile(path,'synthetic',{mode:0o600})
  const state={owner,base,root,home,daily,config,credentials,listing,aliases:[current,pinned],queries:[],catalogs:[]}
  t.mock.method(childProcess,'execFile',(file,args,options,cb)=>{
    state.queries.push({file,args,options})
    const output=args.at(-1)==='-V'?version+'\n':state.listing
    queueMicrotask(()=>cb(null,output,''))
    return {stdin:{end(){}}}
  })
  t.mock.method(childProcess,'spawn',(...args)=>catalog(state,...args))
  // Assert outside callbacks, since the probe deliberately catches all errors.
  t.after(()=>{
    for(const {file,args,options:{cwd,env}} of state.queries){
      assert.equal(file,'/usr/bin/sandbox-exec')
      assert.doesNotMatch(args[5],/LOGIN|credentials|file-write|allow network/)
      if(args.at(-1)==='-V'){
        assert.equal(env.KIMI_CODE_HOME,cwd)
        assert.deepEqual(args.slice(-2),[cli,'-V'])
      }else{
        assert.equal(env.KIMI_CODE_HOME,home)
        assert.deepEqual(args.slice(-3),[cli,'provider','list'])
      }
    }
    for(const row of state.catalogs){
      const {file,args,options:{cwd,env,stdio},sent}=row
      assert.equal(file,'/usr/bin/sandbox-exec')
      assert.equal(env.HOME,cwd)
      assert.equal(env.KIMI_CODE_HOME,join(cwd,'catalog'))
      assert.equal(env.KIMI_CODE_MODEL_CATALOG_REFRESH_ON_START,'0')
      assert.ok(!env.NODE_OPTIONS&&!env.KIMI_API_KEY)
      assert.deepEqual(stdio,['pipe','pipe','ignore'])
      assert.equal(row.config,config)
      assert.equal(row.login,credentials)
      assert.deepEqual(args.slice(0,7),['-D','WORK='+cwd,'-D','CONFIG='+config,'-D','LOGIN='+credentials,'-p'])
      assert.match(args[7],/\(deny default\)/)
      assert.doesNotMatch(args[7],/\(allow network/)
      assert.deepEqual(args[7].split('\n').filter(s=>s.includes('file-write')),
        ['(allow file-write* (subpath (param "WORK")))'])
      assert.deepEqual(args.slice(8),[cli,'acp'])
      const permitted=[
        {id:1,jsonrpc:'2.0',method:'initialize',params:{protocolVersion:1,clientCapabilities:{}}},
        {id:2,jsonrpc:'2.0',method:'session/new',params:{cwd,mcpServers:[]}}]
      assert.deepEqual(sent,permitted.slice(0,sent.length))
    }
  })
  return state
}

test('isolated catalog deadline is local and does not simulate a missing login or retry',async t=>{
  const s=await fixture(t)
  const schedule=globalThis.setTimeout
  t.mock.method(globalThis,'setTimeout',(callback,ms)=>{
    assert.equal(ms,20000)
    queueMicrotask(callback)
    return schedule(()=>{},50)
  })
  assert.deepEqual(await kimiStatus(),{version,code:'CATALOG_TIMEOUT'})
  assert.equal(s.catalogs.length,1)
  assert.ok(s.queries.every(q=>q.options.timeout===15000))
})

test('single dedicated OAuth uses the pinned catalog alias, never an inference prompt',async t=>{
  const s=await fixture(t)
  assert.deepEqual(await kimiProfile(),{dedicated:true,home:s.home})
  assert.equal(await kimiCredentials(),s.credentials)
  assert.deepEqual(await kimiStatus(),{version,code:'CONFIGURED',dedicated:true,managedOAuth:true,
    managedType:'kimi',managedSource:'oauth',otherKimiOAuth:false,defaultModel:current,pinnedListed:true})
  assert.deepEqual(await probeKimi(),{ready:true,model:pinned,via:'Kimi Code CLI · OAuth'})
  assert.equal(s.catalogs.length,2)
  for(const {sent,options} of s.catalogs){
    assert.equal(sent.length,2)
    await assert.rejects(stat(options.cwd),{code:'ENOENT'})
  }
  assert.deepEqual(await readdir(s.credentials),[])
  s.aliases=[current,'PRIVATE']
  const result=await kimiStatus()
  assert.equal(result.code,'MODEL_ABSENT')
  assert.equal(result.pinnedListed,false)
  assert.doesNotMatch(JSON.stringify(result),/PRIVATE|session_|maoe-subscription-/)
  assert.equal((await probeKimi()).ready,false)
})

test('a second provider, non-OAuth or ambiguous list stops before ACP, even with matching default',async t=>{
  const s=await fixture(t)
  for(const sample of [listing.replace('oauth','inline'),listing.replace('type=kimi','type=openai'),
    'alternate  type=kimi  models=1  source=oauth\n'+listing,provider+listing,
    listing.replace('models=2','models=0'),listing+'Default model: PRIVATE\n']){
    s.listing=sample.replace(current,pinned)
    assert.equal((await kimiStatus()).code,'DEDICATED_MISMATCH')
  }
  assert.equal(s.catalogs.length,0)
})

test('ACP failures and ambiguous answers stay unknown without retry or daily fallback',async t=>{
  const s=await fixture(t)
  for(const aliases of [[current],[current,current],[current,123],[current,' '],[pinned,'PRIVATE'],[current,pinned,'PRIVATE']]){
    s.aliases=aliases
    assert.equal((await kimiStatus()).code,'CATALOG_UNKNOWN')
  }
  s.aliases=[current,pinned]
  for(const attack of ['version','auth','permission','read','malformed','overflow','missing','no-session','wrong-default','ambiguous','exit','trailing']){
    const count=s.catalogs.length
    s.attack=attack
    const result=await kimiStatus()
    assert.equal(result.code,'CATALOG_UNKNOWN',attack)
    assert.equal(result.pinnedListed,undefined)
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE|maoe-subscription-|session_/)
    assert.equal(s.catalogs.length,count+1)
  }
  s.attack='stale'
  assert.equal((await kimiStatus()).code,'CONFIG_CHANGED')
})

test('unsafe or incomplete dedicated profiles never silently select the daily account',async t=>{
  const s=await fixture(t)
  for(const path of [s.base,s.root,s.home,s.credentials]){
    await chmod(path,0o755)
    await assert.rejects(kimiCredentials(),{code:'CONFIG_UNSAFE'})
    assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
    await chmod(path,0o700)
  }
  await chmod(s.config,0o644)
  assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
  await chmod(s.config,0o600)
  await link(s.config,s.config+'.copy')
  assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
  await rm(s.config)
  await symlink(join(s.daily,'config.toml'),s.config)
  assert.equal((await kimiStatus()).code,'CONFIG_UNSAFE')
  await rm(s.config)
  assert.equal((await kimiStatus()).code,'CONFIG_ABSENT')
  await rm(s.credentials,{recursive:true})
  await assert.rejects(kimiCredentials(),{code:'ENOENT'})
  await symlink(s.daily,s.credentials,'dir')
  await assert.rejects(kimiCredentials(),{code:'CONFIG_UNSAFE'})
  assert.equal(s.catalogs.length,0)
  assert.ok(s.queries.every(({args})=>args.at(-1)==='-V'))
  await rename(s.root,join(s.owner,'retired'))
  assert.deepEqual(await kimiProfile(),{dedicated:false,home:s.daily})
})
