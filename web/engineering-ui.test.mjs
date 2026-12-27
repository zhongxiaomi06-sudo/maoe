import assert from 'node:assert/strict'
import childProcess,{spawnSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import test from 'node:test'
import {checkUI,validateUI} from './engineering-ui.mjs'

const python=['/opt/homebrew/bin/python3','/usr/local/bin/python3','/usr/bin/python3'].find(existsSync)
const available=process.platform==='darwin'&&python&&
  existsSync('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')&&
  spawnSync(python,['-IB','-c','from playwright.async_api import BrowserContext; BrowserContext.route_web_socket'],
    {env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'},timeout:5000}).status===0
const browser={skip:!available&&'requires macOS, Google Chrome and Playwright with WebSocket routing'}
const entry='index.html'
const visible={action:'visible',selector:'#counter'}
const click={action:'click',selector:'#counter'}
const ui={entry,steps:[visible]}
const page=js=>({[entry]:'<button id="counter">0</button><script>'+js+'</script>'})
const graphic=r=>assert.equal(r.screenshot?.subarray(0,8).toString('hex'),'89504e470d0a1a0a')

test('host failures stop dispatch while a stalled page remains actionable',{skip:!python},async t=>{
  // Exercise the real subprocess protocol without needing a broken installation.
  const spawn=childProcess.spawn
  let reply
  t.mock.method(childProcess,'spawn',(_exe,_args,opts)=>spawn(process.execPath,
    ['-e','process.stdin.resume();process.stdout.write(process.argv[1])',reply],opts))
  for(const value of ['{"code":"DEPENDENCY"}','{"code":"RUNNER"}','not json']){
    reply=value
    const result=await checkUI(page(''),ui)
    assert.equal(result.ok,false)
    assert.equal(result.code,'UI_ENVIRONMENT')
    assert.equal(result.screenshot,undefined)
  }
  for(const code of ['TARGET','POLICY','OK']){
    reply=JSON.stringify({code,view:'desktop',step:1,cleanupFailed:true})
    const item=await checkUI(page(''),ui)
    assert.equal(item.ok,false)
    assert.equal(item.code,'UI_ENVIRONMENT')
    assert.equal(item.screenshot,undefined)
    if(code!=='OK')assert.match(item.report,/关闭验收环境/)
  }
  for(const stage of ['BROWSER_CLOSE','UNTRUSTED_VALUE']){
    reply=JSON.stringify({code:'DEPENDENCY',stage})
    const item=await checkUI(page(''),ui)
    assert.equal(item.code,'UI_ENVIRONMENT')
    assert.equal(item.stage,stage==='BROWSER_CLOSE'?stage:undefined)
    assert.doesNotMatch(item.report,/UNTRUSTED_VALUE/)
  }
  reply='{"code":"TIMEOUT","view":"mobile","step":1}'
  const result=await checkUI(page(''),ui)
  assert.deepEqual(result,{ok:false,report:'窄屏 · 第 1 步 · 验收超时'})
})

test('UI contracts only allow bounded data and require a real assertion',async()=>{
  assert.equal(validateUI(ui,[entry,'src/page.js','sample.test.mjs']),true)
  for(const name of ['/abs.html','../x.html','file:///local.html','./index.html','a\\b.html',
    '.hidden/page.html','https://maoe.invalid/page.html','x.mjs','tests/test.html','index.html?x']){
    assert.throws(()=>validateUI({entry:name,steps:[visible]},[name]),{code:'INPUT'})
  }
  for(const steps of [[],[{action:'click',selector:'#x'}],[{action:'eval',selector:'#x'}],
    [{...visible,selector:'xpath=//input'}],[{...visible,selector:'a >> text=secret'}],
    [{...visible,selector:'input',value:'a'}],[{action:'text',selector:'#x'}],
    [{...visible,selector:'<a>'}],new Array(1),Array(25).fill(visible)]){
    assert.throws(()=>validateUI({entry,steps},[entry]),{code:'INPUT'})
  }
  let touched=false
  const files={get [entry](){touched=true;return 'x'}}
  assert.equal((await checkUI(files,ui)).ok,false)
  assert.equal(touched,false)
})

test('Chrome loads only submitted modules, styles and JSON and actually clicks and fills twice',browser,async()=>{
  const files={
    [entry]:'<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="screen.css">'+
      '<input data-testid="name"><button id="inc">+</button><output id="counter">0</output>'+
      '<script type="module" src="./src/start.mjs"></script>',
    'screen.css':'@media(max-width:500px){body{background:#edf}}',
    'src/start.mjs':'import {one} from "./data.js";const res=await fetch("./sample.json");'+
      'const json=await res.json();document.querySelector("#inc").onclick=()=>{'+
      'document.querySelector("#counter").innerText=document.querySelector("input").value+(json.value+one)}',
    'src/data.js':'export const one=1',
    'sample.json':'{"value":0}',
    'unit.test.mjs':'throw Error("Never expose this file")'
  }
  const result=await checkUI(files,{entry,steps:[
    {action:'fill',selector:'[data-testid="name"]',value:'示例'},
    {action:'click',selector:'#inc'},visible,{action:'text',selector:'#counter',value:'示例1'}
  ]})
  assert.equal(result.ok,true,result.report)
  assert.match(result.report,/桌面和窄屏各通过 4 步/)
  assert.equal(result.interactive,true)
  graphic(result)
})

test('a browser success flag alone cannot upgrade a display check',{skip:!python},async t=>{
  const spawn=childProcess.spawn
  const reply=JSON.stringify({code:'OK',step:2,view:'mobile',interactive:true})
  t.mock.method(childProcess,'spawn',(_exe,_args,opts)=>spawn(process.execPath,
    ['-e','process.stdin.resume();process.stdout.write(process.argv[1])',reply],opts))
  const result=await checkUI(page(''),{entry,steps:[click,visible]})
  assert.equal(result.ok,true)
  assert.equal(result.interactive,false)
})

test('display checks, assertions before clicks and ineffective actions stay display-only',browser,async()=>{
  for(const [script,steps] of [
    ['', [visible]],
    ['counter.onclick=()=>counter.innerText="changed"', [visible,click]],
    ['window.interactive=true;window.changes={desktop:[2],mobile:[2]}',
      [click,{action:'text',selector:'#counter',value:'0'},visible]],
    ['if(innerWidth<500)counter.innerText="1";counter.onclick=()=>counter.innerText="1"',
      [click,{action:'text',selector:'#counter',value:'1'}]],
    ['counter.onpointerenter=()=>counter.innerText="1"',
      [click,{action:'text',selector:'#counter',value:'1'}]],
    ['counter.onclick=()=>counter.innerText="1"',
      [click,click,{action:'text',selector:'#counter',value:'1'}]],
  ]){
    const result=await checkUI(page(script),{entry,steps})
    assert.equal(result.ok,true,result.report)
    assert.equal(result.interactive,false)
    assert.match(result.report,/仅完成显示检查/)
  }
})

test('both viewports must observe the same new assertion after the action',browser,async()=>{
  const files={[entry]:'<button id="counter">+</button><p id="first">A</p><p id="second">B</p>'+
    '<script>document.querySelector(innerWidth<500?"#first":"#second").hidden=true;'+
    'counter.onclick=()=>{first.hidden=false;second.hidden=false}</script>'}
  const result=await checkUI(files,{entry,steps:[click,{action:'visible',selector:'#first'},
    {action:'visible',selector:'#second'}]})
  assert.equal(result.ok,true,result.report)
  assert.equal(result.interactive,false)
})

test('filling a field can newly reveal the asserted element on both viewports',browser,async()=>{
  const files={[entry]:'<input id="name"><p id="counter" hidden>ready</p>'+
    '<script>document.querySelector("input").oninput=()=>counter.hidden=false</script>'}
  const result=await checkUI(files,{entry,steps:[{action:'fill',selector:'#name',value:'sample'},visible]})
  assert.equal(result.ok,true,result.report)
  assert.equal(result.interactive,true)
})

test('inline scripts run with CSP hashes and narrow viewport mismatch stays redacted',browser,async()=>{
  const result=await checkUI(page('counter.innerText=innerWidth<500?"hidden private content":"1"'),
    {entry,steps:[visible,{action:'text',selector:'#counter',value:'1'}]})
  assert.equal(result.ok,false)
  assert.equal(result.report,'窄屏 · 第 2 步 · 可见文本不完全匹配')
  graphic(result)
})

test('policy blocks external requests, a popup, sockets and test imports before acceptance',browser,async()=>{
  for(const source of [
    'fetch("https://external.invalid/x").catch(()=>{})',
    'open("about:blank")',
    'try{new WebSocket("wss://external.invalid")}catch{}',
    'import("./unit.test.mjs").catch(()=>{})',
    'fetch("file:///not-a-real-file").catch(()=>{})',
  ]){
    const result=await checkUI({...page(source),'unit.test.mjs':'export const secret=1'},ui)
    assert.equal(result.ok,false,result.report)
    assert.match(result.report,/拦截|脚本异常/)
    assert.equal(result.screenshot,undefined)
  }
})

test('a stuck step fails closed and cancellation does not expose its reason',browser,async()=>{
  const absent=await checkUI({[entry]:'<p>secret</p>'},ui)
  assert.equal(absent.ok,false)
  assert.match(absent.report,/第 1 步 · 目标元素/)
  const stop=new AbortController()
  const run=checkUI(page(''),ui,stop.signal)
  setTimeout(()=>stop.abort('sensitive'),180)
  assert.deepEqual(await run,{ok:false,report:'已取消验收'})
  assert.deepEqual(await checkUI({},ui,stop.signal),{ok:false,report:'已取消验收'})
})

test('a stalled renderer cannot claim success or block another run',{...browser,timeout:95000},async()=>{
  const result=await checkUI(page('for(;;){}'),ui)
  assert.equal(result.ok,false)
  assert.match(result.report,/超时|页面未能加载/)
  assert.equal(result.screenshot,undefined)
  const next=await checkUI(page(''),ui)
  assert.equal(next.ok,true,next.report)
})
