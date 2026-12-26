import test from 'node:test'
import assert from 'node:assert/strict'
import {adapter} from './acceptance.mjs'

const inspect=(text,extra={})=>adapter.inspect({files:new Map(Object.entries({
  'feed/feed-card.json':'{"title":"fixture"}',
  'config/card-routing.json':'{"server_deploy_mode":"none"}',
  'src/index.tsx':text,'opencard/src/index.tsx':'export default 1',...extra
}).map(([name,body])=>[name,Buffer.from(body)]))})

test('comments, metadata keys and export names never read local files',async()=>{
  const r=await inspect([
    '/** "old/a.png" */ // "../old.jpg"',
    'const ratios={"a.webp":4,"x.png":2};',
    'link.download="preview-"+index+".png"',
    'export default ()=><Image src="./ok.png"/>'
  ].join('\n'),{'src/ok.png':'fixture'})
  assert.equal(r.ok,true)
  assert.deepEqual([r.assets,r.external,r.mapped],[1,0,0])
  for(const source of ['const x={"x.png":"missing.png"}','const x="./missing.png"',
    'img.src=link.download="missing.png"',
    '/* "ok.png" */ import x from "./bad.png"', 'link.href="missing.png"',
    'const download="missing.png"',String.raw`const x="miss\u0069ng.png"`, 'const theme="url(./bad.svg)"']){
    assert.equal((await inspect(source)).code,'ASSET_UNRESOLVED')
  }
})

test('literal prefix resolves local and HTTPS paths only with unambiguous evidence',async()=>{
  const r=await inspect('const root="https://fixture.invalid/art/";const keys=[root+"a.webp",root+"b.png"]')
  assert.equal(r.ok,true)
  assert.equal(r.external,2)
  assert.equal(r.verified,false)
  assert.doesNotMatch(JSON.stringify(r),/fixture|webp|art\//)
  assert.equal((await inspect('const a="./dir/";const x=a+"x.png"',{'src/dir/x.png':'ok'})).assets,1)
  for(const s of ['let p="https://fixture.invalid/"; const img=p+"x.png"',
    'const p="https://fixture.invalid/";const img=p+"x.png"+"?v=1"',
    'const img=("https://fixture.invalid/x.png"+"?v=1")',
    'const raw="https://fixture.invalid/x.png";const img=raw+"?v=1"',
    'const raw="https://fixture.invalid/x.png";const img=(raw as string)+query',
    'const raw="https://fixture.invalid/"+"x.png";const copy=raw;const img=copy+"?v=1"',
    'const p="https://fixture.invalid/?v=";const img=p+"x.png"',
    'const p="https://fixture.invalid/";const img=p+"x.png"+query',
    'const p="https://fixture.invalid/";function f(p){return p+"x.png"}',
    'const p="https://fixture.invalid/";const img=p+"x.png?secret=1"',
    'const p="https://me@fixture.invalid/";const img=p+"x.png"',
    'const p="./dir/";const img=p+"x.png"']){
    assert.equal((await inspect(s)).ok,false)
  }
})

const table='export const files={"test.png":"https://fixture.invalid/pic.png"}'
const lookup="export function resolve(name){return Object.keys(dict).find(k=>dict[k]===name)||''}"
const helper="let dict={}; export function bind(data){dict=data} "+lookup
const view=[
  "import {resolve as byName,bind} from './lookup';bind(payload.names)",
  "const pieces={idle:[{src:'test.png'}]}",
  'export const view=pieces[action].map(item=><Image key={item.src} spec={{...item,src:byName(item.src)}}/>)'
].join('\n')
const bound={'server/pics.ts':table,'src/lookup.ts':helper}

test('a proven reverse map records a runtime dependency without promising remote availability',async()=>{
  const r=await inspect(view,bound)
  assert.equal(r.ok,true)
  assert.deepEqual([r.assets,r.external,r.mapped,r.verified],[0,1,1,false])
  assert.doesNotMatch(JSON.stringify(r),/fixture|test\.png|lookup/)
  const standalone=view.replace(',bind','').replace(';bind(payload.names)','')
  const bootstrap="import {bind} from './lookup';bind(model.resources)"
  assert.equal((await inspect(standalone,{...bound,'src/main.ts':bootstrap})).mapped,1)
  assert.equal((await inspect(standalone,{...bound,'opencard/src/main.ts':bootstrap})).ok,false)
  for(const [text,extra] of [
    [view,{}],[view,{'server/pics.ts':table}],[view,{'src/lookup.ts':helper}],
    [view,{...bound,'src/lookup.ts':'export function resolve(x){return x}'}],
    [view,{...bound,'src/lookup.ts':'const dict={};'+lookup}],
    [view,{...bound,'src/lookup.ts':helper.replace('bind(data){dict=data}', 'bind(dict){dict=dict}')}],
    [view,{...bound,'src/lookup.ts':helper.replace('dict=data','let dict;dict=data')}],
    [view,{...bound,'src/lookup.ts':helper.replace('let dict','const dict')}],
    [view.replace('const pieces','export const pieces'),bound],
    [view.replace('bind(payload.names)',''),bound],
    [view.replace('export const view=', 'export const view=byName=>'),bound],
    [view,{...bound,'server/two.ts':table.replace('pic.png','other.png')}],
    [view,{...bound,'server/pics.ts':table.replace('pic.png','pic.png?private=1')}],
    [view.replace('byName(item.src)','item.src'),bound],
    [view+'\nconst also=pieces[action][0].src',bound],
    [view.replace("src:'test.png'","src:'./test.png'"),bound],
    [view+'\nconst img="test.png"',bound],
    [view+'\nconst img=<Image src="test.png"/>',bound]
  ]){
    const bad=await inspect(text,extra)
    assert.equal(bad.ok,false)
    assert.doesNotMatch(JSON.stringify(bad),/test\.png|lookup|fixture/)
  }
})
