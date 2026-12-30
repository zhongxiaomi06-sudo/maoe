import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import childProcess from 'node:child_process'
import {syncBuiltinESMExports} from 'node:module'
import {join} from 'node:path'
import {observeDesktopOnce} from './project-tests.mjs'
import {mergeFiles} from './engineering-contract.mjs'

const game='src/desktop/game.js',suite='src/desktop/maoe.test.mjs'
const entry='src/desktop/index.html',style='src/desktop/style.css'
const spec={files:[entry,game,style],tests:[suite]}
const source='// 合成帧\r\nlet epoch=0; function restart(){ epoch++; const token = epoch; return () => token !== epoch; }\r\nmodule.exports=restart;\r\n'
const reply={files:{[game]:source}}
const imports="import test from 'node:test';import assert from 'node:assert/strict';"
const loaded=imports+"import restart from './game.js';"
const frozen=loaded+"test('current',()=>assert.equal(restart()(),false));\r\n"+
  "test('old',()=>{const stale=restart();restart();assert.equal(stale(),true)})\r\n"
const parent={[entry]:'<main></main>',[style]:'main{}',[game]:'module.exports=null',[suite]:frozen}
const skip=process.platform!=='darwin'||process.arch!=='arm64'||!existsSync('/usr/bin/sandbox-exec')||
  !existsSync(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node',import.meta.url))

test('one actual sandbox run uses exact JS and frozen bytes, without a control pass or acceptance', {skip},async t=>{
  const original=childProcess.spawn
  const executions=[]
  // Observe launch without replacing the sandbox, program, arguments or input.
  const watch=t.mock.method(childProcess,'spawn',(program,args,options)=>{
    if(args.some(arg=>arg.startsWith('--test-reporter='))){
      executions.push({program,js:readFileSync(join(options.cwd,game)),test:readFileSync(join(options.cwd,suite)),
        extra:existsSync(join(options.cwd,entry))||existsSync(join(options.cwd,style))})
    }
    return original(program,args,options)
  })
  syncBuiltinESMExports()
  t.after(()=>{watch.mock.restore();syncBuiltinESMExports()})
  const before=JSON.stringify({parent,reply,spec})
  assert.deepEqual(await observeDesktopOnce(parent,reply,spec),{ok:true,tests:2,failures:0})
  assert.deepEqual(executions,[{program:'/usr/bin/sandbox-exec',js:Buffer.from(source),test:Buffer.from(frozen),extra:false}])
  assert.equal(JSON.stringify({parent,reply,spec}),before)
  assert.throws(()=>mergeFiles(parent,reply.files,spec),{code:'SCOPE'})
})

test('assertions return counts only and require the real target even on failure',{skip},async()=>{
  const {[style]:ignored,...noStyle}=parent
  const probe=content=>observeDesktopOnce({...noStyle,[suite]:content},reply,{files:[game,entry],tests:[suite]})
  assert.deepEqual(await probe(frozen+";test('private example',()=>assert.fail('diagnostic text'))"),
    {ok:false,tests:3,failures:1})
  for(const assertion of ['assert.ok(true)','assert.fail("private message")']){
    assert.deepEqual(await probe(imports+"test('ignored',()=>"+assertion+")"),{ok:false,issue:'PROBE_NOT_LOADED'})
  }
  assert.deepEqual(await probe(loaded+"test('runtime',()=>{throw new Error('private message')})"),
    {ok:false,issue:'PROBE_RUNTIME'})
  assert.deepEqual(await probe(loaded+"test.skip('skipped',()=>assert.ok(true))"),
    {ok:false,issue:'PROBE_INCOMPLETE'})
})

test('refuses other paths, ordinary scripts, dirty parents, extra credentials and cancellation',async()=>{
  for(const [current,answer,input] of [[parent,{files:{...reply.files,[entry]:'<b/>'}},spec],
    [parent,{...reply,extra:true},spec],[parent,{files:{[suite]:frozen}},spec],
    [parent,reply,{...spec,tests:[suite,'other.test.mjs']}],[parent,reply,{...spec,files:[game]}],
    [{...parent,'extra.js':'void 0'},reply,spec]]){
    assert.deepEqual(await observeDesktopOnce(current,answer,input),{ok:false,issue:'PROBE_SCOPE'})
  }
  for(const key of Object.keys(parent)){
    assert.deepEqual(await observeDesktopOnce({...parent,[key]:parent[key]+' // password=synthetic'},reply,spec),
      {ok:false,issue:'PROBE_POLICY'})
  }
  for(const text of [source.replaceAll('token','frame'),source+'const secret="synthetic";',
    source.replace('epoch++','epoch=input'),source.replace('token = epoch','token = "synthetic"')]){
    assert.deepEqual(await observeDesktopOnce(parent,{files:{[game]:text}},spec),{ok:false,issue:'PROBE_POLICY'})
  }
  assert.deepEqual(await observeDesktopOnce(parent,reply,spec,AbortSignal.abort()),
    {ok:false,issue:'PROBE_INTERRUPTED'})
})
