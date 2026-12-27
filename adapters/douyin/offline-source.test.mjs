import {test} from 'node:test'
import assert from 'node:assert/strict'
import {ordinary} from '../../web/doc-index.mjs'
import {allowed} from '../../web/project-files.mjs'
import {offlineSourcePath,offlineSourceIssue} from './offline-source.mjs'

const panel='src/components/cherry-cookie-panel.tsx',drawing='src/drawing/cookie-drawing.ts'
const issue=(path,text)=>offlineSourceIssue(path,Buffer.from(text))
test('only local lower-kebab food modules pass the path filter; public inventory stays closed',()=>{
  for(const path of [panel,drawing,'src/cookie-panel.tsx','opencard/src/ui/cherry-cookie-shape.ts']){
    assert.equal(offlineSourcePath(path),true,path)
    assert.equal(ordinary(path.split('/').at(-1)),false)
    assert.equal(allowed(path),false)
  }
  for(const path of [null,'cookie-drawing.ts','/src/cookie-art.ts','api/src/cookie-art.ts',
    'src/cookie.ts','src/apple.ts','src/cookie--drawing.ts','src/cookies-art.ts','src/red-Cookie-art.ts',
    'src/red_cookie-art.ts','src/cookie-art.js','src/cookie-art.d.ts','src/cookie-cookied.ts',
    'src/cookie-cookie.ts','src/cookie-art.ts?x','src/cookie-art.ts\n','src/.hidden/cookie-art.ts',
    'src/node_modules/cookie-art.ts','src/userProfile/cookie-art.ts','src/cookie/cookie-art.ts',
    'src/../src/cookie-art.ts','src/opencard/src/cookie-art.ts','opencard/src/../cookie-art.ts',
    'src//cookie-art.ts','src/arts\\cookie-art.ts','src/ｃookie-art.ts','src/cookie-secret.ts',
    'src/cookie-store.ts','src/get-cookie.ts','src/cookie-session.ts','src/cookie-server.ts',
    'src/closed-domain-server/cookie-art.ts','src/server/cookie-art.ts','src/auth/cookie-art.ts'])
    assert.equal(offlineSourcePath(path),false,String(path))
})

test('synthetic UI and renderer imports stay within their respective source roots',async()=>{
  const ui=[
    "import React, {useEffect} from 'react'",
    "import {Canvas, View} from '@tarojs/components'",
    "import Taro from '@tarojs/taro'",
    "import {drawCookie} from '../drawing/cookie-drawing'",
    "import {palette} from '@/foo'",
    "import './panel.scss'",
    "export function CherryCookiePanel(){",
    "  useEffect(()=>{Taro.createSelectorQuery().select('#board').node(drawCookie).exec()}, [])",
    '  return <View className="cookie-panel"><Canvas id="board" type="webgl" /></View>',
    '}',
  ].join('\n')
  const renderer=[
    "import * as THREE from 'three'",
    "import {OrbitControls} from 'three/addons/controls/OrbitControls.js'",
    "import {paints} from '@/components/paints'",
    "export function drawCookie(canvas: HTMLCanvasElement){",
    "  const renderer=new THREE.WebGLRenderer({canvas,alpha:true})",
    "  const cookies=paints.map((color:string)=>new THREE.MeshBasicMaterial({color}))",
    "  const selected=cookies[cookies.length%10]",
    "  renderer.setPixelRatio(window.devicePixelRatio)",
    "  const sheet=document.createElement('canvas')",
    "  const ctx=sheet.getContext('2d')",
    "  ctx?.fillText('饼干 🍪',0,2)",
    "  return window.requestAnimationFrame(()=>renderer.render(new THREE.Scene(),new THREE.Camera()))",
    "}",
  ].join('\n')
  for(const prefix of ['','opencard/']){
    assert.equal(await issue(prefix+panel,ui),null)
    assert.equal(await issue(prefix+panel,ui.replace('../drawing/','@/drawing/')),null)
    assert.equal(await issue(prefix+drawing,renderer.padEnd(30*1024)),null)
    assert.equal(await issue(prefix+drawing,"export {CherryCookiePanel} from '@/components/cherry-cookie-panel'"),null)
  }
})

test('invalid or hidden inputs and redaction candidates return a single fixed reason',async()=>{
  const ok='export const color=1'
  assert.equal(await issue(drawing,ok.padEnd(65536)),null)
  assert.equal(await issue('src/server/cookie-drawing.ts',ok),'SOURCE_POLICY')
  for(const bad of [null,ok,Buffer.alloc(0),Buffer.from([0xff,0xc0,0x80]),Buffer.from(ok.padEnd(65537)),
    ...['   ','/* text */','export function bad(){', '\uFEFF'+ok,ok+'\0',ok+'// \u200d',
      ok+'// \u202e',ok+'// \u{e0061}',ok+'// \uFE0F',ok+'// hello@example.invalid',
      ok+'// cookie: private',ok+'// bearer abcdefg',ok+'// auth=abc',
      ok+'// '+('x'.repeat(48)),ok+'// https://example.invalid',
      "export const x='\\x63ookie'","export const x='\\u0063ookie'",
      "export const x='%63ookie'","export const x='&#99;ookie'",
      "export const x='data:text/plain,hi'"].map(s=>Buffer.from(s))]){
    assert.equal(await offlineSourceIssue(drawing,bad),'SOURCE_POLICY')
  }
})

test('same filename never admits cookie APIs, credentials, dangerous properties or server access',async()=>{
  for(const expression of [
    'document.cookie','document?.cookie','document["coo"+"kie"]',
    'document[dynamicName]','window.document.cookie','navigator.cookieEnabled','cookieStore.getAll()',
    'globalThis["cookieStore"]','getCookie()','setCookie(value)','new CookieJar()',
    'row["cookies"]','row.Cookie','row["Ｃｏｏｋｉｅ"]','({cookie: "value"})','({["coo"+"kie"]:1})',
    '({password:"x"})','row.apiKey','state.accessToken','state.userId','row["Authorization"]',
    'state.sessionId','state.sessionid','state.accesstoken','row["x-api-key"]','row.secretKey',
    'row.httpOnly','Taro.getStorageSync("value")','(({cookies:x})=>x)(row)',
    'Taro.request({})','fetch("/path")','new XMLHttpRequest()','new WebSocket(url)','process.env',
    'document.createElement("script")','window.location','document.querySelector("x").innerHTML',
    'Reflect.get(row,key)','atob(data)','eval(code)','require("./panel")','import("./drawing")',
  ]){
    assert.equal(await issue(drawing,'export const value=()=>'+expression),'SOURCE_POLICY',expression)
  }
})

test('aliases and relative paths cannot switch surfaces or name server/configuration modules',async()=>{
  for(const path of [panel,'opencard/'+panel]){
    for(const spec of ['@/../drawing','@/foo/../../other','@/opencard/src/card','@/src/foo',
      '@/secret','@/server/app','@/config/key','@/foo?raw','../../outside','../foo/../bar',
      '/src/drawing','../opencard/src/foo','./server','./api','./.env','./foo.json',
      'node:fs','fs','third-party','three/../../file','three/examples/jsm/../../escape']){
      assert.equal(await issue(path,"import x from '"+spec+"';export default x"),'SOURCE_POLICY',spec)
    }
  }
})

const sdk="import {createScopedThreejs,type TaroApi} from '@open-dy/threejs'\n"
const taro="import Taro from '@tarojs/taro'\n"
test('node data/type positions and the exact UI and drawing imports do not grant URI or API access',async()=>{
  const text=taro+"import type {TaroApi} from '@open-dy/threejs'\n"+
    "import Button from '@open-dy/vibecoding-sdk-taro/ui/button'\n"+
    "type Bounds={node:unknown,width:number}\n"+
    "export function Panel(node:unknown){ const {node:canvas}={node:node};"+
    " const query={node:true, size:true};const lib=Taro as unknown as TaroApi;return <Button/> }"
  assert.equal(await issue(panel,text),null)
  const use=sdk+'export function start(api:TaroApi){ const query=(api as any).createSelectorQuery();'+
    'return createScopedThreejs(query,{api}) }'
  for(const prefix of ['','opencard/'])assert.equal(await issue(prefix+drawing,use),null)
  for(const bad of [
    text.replace('ui/button','ui/buttons'),text.replace('ui/button','ui/button/extra'),
    text.replace('@open-dy/threejs','@open-dy/threejs/internal'),
    text+'\nconst url="node:fs"',text+'\nimport net from "node:net"',
    text+'\nconst secret={api:1}',text+'\nconst obj={api:1}',
    use.replace('createSelectorQuery','request'),use.replace('createSelectorQuery','send'),
    use.replace('api:TaroApi','api:any'),use.replace('{api}','{api:window}'),
    use.replaceAll('TaroApi','AuthApi'),use.replace('createScopedThreejs(query,{api})','{api}'),
  ])assert.equal(await issue(panel,bad),'SOURCE_POLICY')
})

test('graphics metadata permits static fields and plain marker records only',async()=>{
  const draw=sdk+'export function mark(mesh:any,scene:any,hits:any[]){\n'+
    'mesh.userData={part:1}; scene.userData.color=4;\n'+
    'scene.traverse((child:any)=>{if(child.userData.active) child.userData.level=1});\n'+
    'let cursor=hits[0].object;while(cursor&&!cursor.userData.part)cursor=cursor.parent;\n'+
    'return cursor?.userData.part }'
  assert.equal(await issue(drawing,draw),null)
  for(const bad of [draw.slice(sdk.length),draw.replace('mesh.userData={part:1}','log(mesh.userData)'),
    draw.replace('mesh.userData={part:1}','mesh.userData=other'),
    draw.replace('part:1','...payload'),draw.replace('part:1','email:1'),
    draw.replace('level=1','userId=1'),draw.replace('level=1','token=1'),
    draw.replace('level=1','phone=1'),draw.replace('cursor?.userData.part','cursor.userData[key]'),
    draw+'\nconst other={userData:{}}',draw+'\nconst s="userData"',
    sdk+'export function read(record:any){return record.userData.level}']){
    assert.equal(await issue(drawing,bad),'SOURCE_POLICY')
  }
})

test('only a dynamic stringify used for local comparison and retention may be a signature',async()=>{
  const text='export function scene(){let lastSignature="";return (view:any)=>{\n'+
    'const signature=JSON.stringify({tint:view.tint,scale:view.scale});\n'+
    'if(signature===lastSignature)return;\nlastSignature=signature;\nrebuild(view)}}'
  assert.equal(await issue(drawing,text),null)
  for(const bad of [
    text.replace('JSON.stringify({tint:view.tint,scale:view.scale})','"fixed"'),
    text.replace('{tint:view.tint,scale:view.scale}','{tint:"red"}'),
    text.replace('view.tint','view.password'),text.replace('view.tint','document.cookie'),
    text.replace('lastSignature=signature','send(signature)'),
    text.replace('rebuild(view)','rebuild(signature)'),text.replace('return;','notify(signature);'),
    text.replace('scene()','scene(JSON:any)'),text.replace('lastSignature=signature','state.signature=signature'),
    text.replaceAll('lastSignature','authSignature'),
    text.replace('lastSignature=signature','lastSignature=signature;return signature')
  ])assert.equal(await issue(drawing,bad),'SOURCE_POLICY')
})

test('one static QA fault read, strict hit, and immediate same-key removal with no value forwarding',async()=>{
  const key="'dessert_qa_fail_once'"
  const test=taro+'const FLAG='+key+';\nexport function retry(){'+
    'if(Taro.getStorageSync(FLAG)==="1"){Taro.removeStorageSync(FLAG);return false}return true}'
  assert.equal(await issue(panel,test),null)
  assert.equal(await issue(panel,test.replace('const FLAG='+key+';','').replaceAll('FLAG',key)),null)
  assert.equal(await issue(panel,test.replace(key,"'__QA_RENDER_FAILURE__'")),null)
  for(const bad of [
    test.slice(taro.length),test.replace('retry()','retry(Taro:any)'),
    test.replace("const FLAG","let FLAG"),test.replace(key,'getFlag()'),
    test.replace(key,"'qa_active'"),test.replace(key,"'generic_fail'"),
    test.replace(key,"'qa_session_fail'"),test.replace(key,"'qa_user_fail'"),test.replace(key,"'qa_authz_fail'"),
    test.replace('if(Taro','while(active)if(Taro'),test+'\n(Taro as any)[method](FLAG)',
    test.replace('===','=='),test.replace('===','!=='),test.replace('==="1"','===expected'),
    test.replace('getStorageSync(FLAG)','getStorageSync(FLAG,other)'),
    test.replace('removeStorageSync(FLAG)',"removeStorageSync('qa_other_fail')"),
    test.replace('Taro.removeStorageSync(FLAG);',''),
    test.replace('Taro.removeStorageSync','send(1);Taro.removeStorageSync'),
    test.replace('Taro.removeStorageSync','Taro.setStorageSync'),
    test+'\nconst copy=Taro.getStorageSync(FLAG)',test+'\nTaro.removeStorageSync(FLAG)',
    test+'\nTaro.getStorage({})',test+'\nfetch("/send")',test+'\nTaro.request({})',
    test+'\nconst leaked=document.cookie',
  ])assert.equal(await issue(panel,bad),'SOURCE_POLICY')
})

test('one short storage warning is local to the immediately cleared fault branch',async()=>{
  const warn="console.warn('[QA] storage fault');"
  const text=taro+"const KEY='demo_qa_fail'; export function once(){"+
    "if(Taro.getStorageSync(KEY)==='yes'){Taro.removeStorageSync(KEY);"+warn+'return false}return true}'
  assert.equal(await issue(panel,text),null)
  assert.equal(await issue(panel,text.replace('[QA] storage fault','qa_storage_fault')),null)
  assert.equal(await issue(panel,'/** QA storage 故障模拟 */\n'+text),null)
  for(const prefix of ['/** storage token */\n','/** storage https://example.invalid */\n',
    '/** storage and document.cookie */\n','// QA storage\n','const note="/** storage */";\n',
    '/** storage */\nconst read=window.localStorage;\n']){
    assert.equal(await issue(panel,prefix+text),'SOURCE_POLICY')
  }
  assert.equal(await issue(panel,'/** storage */\nexport const test=false'),'SOURCE_POLICY')
  for(const bad of [text.replace(warn,'')+warn,text.replace(warn,'draw();'+warn),text.replace(warn,warn+warn),
    text.replace('console.warn','console.log'),text.replace('once()','once(console:any)'),
    text.replace("fault'","fault',KEY"),text.replace("fault'","fault'+KEY"),
    text.replace('storage fault','storage account'),text.replace('storage fault','storage https://example.invalid'),
    text.replace('storage fault','storage bearer abcdef'),text.replace("==='yes'","!=='yes'"),
    text.replace('removeStorageSync(KEY)',"removeStorageSync('other_qa_fail')")]){
    assert.equal(await issue(panel,bad),'SOURCE_POLICY')
  }
})

test('unnamed mutable graphics locals may write one static marker selected from lowercase labels',async()=>{
  const text=sdk+'export function paint(on:boolean){let a:any,b:any,c:any;\n'+
    "a.userData.kind=on?'plum-tart':'plain'; b.userData.kind=on?'plum-side':'plum-top';"+
    "c.userData.kind=on?'fruit-jam':'fruit-crust'}"
  assert.equal(await issue(drawing,text),null)
  for(const bad of [text.slice(sdk.length),text.replace('let a:any','const a:any'),
    text.replace("?'plum-tart'",'?other'),text.replace('plum-side','private-token'),
    text.replace('plum-top','Mix3'),text.replace("on?'plum-tart':'plain'","'plain'"),
    text.replace('a.userData.kind','a.userData.userId'),text.replace('a.userData.kind','a.userData.nested.kind'),
    text.replace('a.userData.kind','a.userData[field]'),text.replace('fruit-crust','fruit--crust'),
    text.replace(":'plain';",":'plain'; send(a.userData.kind);")]){
    assert.equal(await issue(drawing,bad),'SOURCE_POLICY')
  }
})

test('only proven erased type imports from one card subdirectory can reach its sibling data root',async()=>{
  const path='opencard/src/draw/cookie-drawing.ts',target='opencard/data/types.ts'
  const text="import type {Row,Color as Tint} from '../../data/types'\nexport const hue=(r:Row):Tint=>r.tint"
  const calls=[]
  const ctx={offlineBuild:true,provenType:p=>{calls.push(p);return p===target}}
  const inspect=(p=path,s=text,c=ctx)=>offlineSourceIssue(p,Buffer.from(s),c)
  assert.equal(await inspect(),null)
  assert.deepEqual(calls,[target])
  assert.equal(await inspect(path,text.replace('data/types','data/types.ts')),null)
  for(const context of [null,{}, {...ctx,offlineBuild:false},{offlineBuild:true,provenType:()=>false},
    {offlineBuild:true,provenType:()=>1},{offlineBuild:true,provenType:async()=>true}])
    assert.equal(await inspect(path,text,context),'SOURCE_POLICY')
  calls.length=0
  for(const p of [path.slice('opencard/'.length),path+'x',path.replace('draw/',''),path.replace('draw/','a/b/')])
    assert.equal(await inspect(p),'SOURCE_POLICY')
  for(const bad of [text.replace('import type','import'),text.replace('import type','export type'),
    text.replace('import type {Row,Color','import {type Row,type Color'),text+'\nexport default Row',
    text.replace('../../','../../../'),text.replace('data/types','data/types/index'),
    text.replace('data/types','data/types.js'),text.replace('data/types','server/types'),
    text.replace('data/types','opencard/types'),text.replace('data/types','src/types'),
    text.replace('data/types','references/types')])
    assert.equal(await inspect(path,bad),'SOURCE_POLICY')
  assert.deepEqual(calls,[])
})
