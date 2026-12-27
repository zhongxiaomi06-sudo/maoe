import test from 'node:test'
import assert from 'node:assert/strict'
import {adapter} from './acceptance.mjs'
import {createHash} from 'node:crypto'

const inspect=(text,extra={})=>adapter.inspect({files:new Map(Object.entries({
  'feed/feed-card.json':'{"title":"fixture"}',
  'config/card-routing.json':'{"server_deploy_mode":"none"}',
  'src/index.tsx':text,'opencard/src/index.tsx':'export default 1',...extra
}).map(([name,body])=>[name,Buffer.from(body)]))})

test('a pinned offline catalog requires one root, complete original image evidence and exact file fields',async()=>{
  const hash=b=>createHash('sha256').update(b).digest('hex')
  const name='src/config/album/list.json',root='src/assets/print'
  const a='images/first.jpg',b='art/other.png'
  const sheet=JSON.stringify({backupRoot:'raw',archiveRoot:'original',imageRoot:root,
    rows:[{file:a}],pictures:[{file:b}]})
  function trial({text=sheet,mutate=()=>{},offline=true}={}){
    const files=new Map(Object.entries({
      'feed/feed-card.json':'{"title":"fixture"}',
      'config/card-routing.json':'{"server_deploy_mode":"none"}',
      'src/index.tsx':'export default 1','opencard/src/index.tsx':'export default 1',
      [name]:text,[root+'/'+a]:'one',[root+'/'+b]:'two'
    }).map(([k,v])=>[k,Buffer.from(v)]))
    const pins={imports:new Map([[name,hash(files.get(name))]]),
      indexed:new Map([...files].filter(([k])=>k!==name).map(([k,v])=>[k,hash(v)]))}
    mutate(files,pins)
    return adapter.inspect({files,offline:offline?pins:undefined})
  }
  const ok=await trial()
  assert.equal(ok.ok,true)
  assert.deepEqual([ok.assets,ok.external,ok.verified,ok.device],[2,0,false,false])
  assert.doesNotMatch(JSON.stringify(ok),/first\.jpg|print|album/)
  for(const opts of [
    {offline:false},{mutate:(_,p)=>p.imports.clear()},
    {mutate:(f,p)=>p.indexed.delete(root+'/'+a)},
    {mutate:f=>f.set(root+'/'+b,Buffer.from('changed'))},
    {mutate:f=>f.set('raw/'+b,Buffer.from('ambiguous'))},
    {mutate:f=>f.set('src/config/album/'+b,Buffer.from('collision'))},
    {mutate:f=>f.delete(root+'/'+a)},
    {text:sheet.replace('imageRoot','name')},
    {text:sheet.replace('imageRoot','backupImageRoot').replace('raw','src/assets/live')},
    {text:sheet.replace(b,'art/missing.p\\u006eg')},
    {text:sheet.replace('rows":','preview":"art/missing.p\\u006eg","rows":')},
    {text:sheet.replace(root,'src/assets/../assets/print')},
    {text:sheet.replace('file','src')},
    {text:sheet.replace('file":"','file":"bad","file":"')},
    {text:sheet.replace(a,'../'+a)},
    {text:sheet.replace('rows":','preview":"'+a+'","rows":')},
    {text:sheet.replace('pictures":','other":{"file":"'+b+'"},"pictures":')},
  ])assert.equal((await trial(opts)).ok,false)
})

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

const noCatalog={catalogs:0,references:0,uniqueAssets:0}
const album='src/config/pictures.json',folder='src/assets/gallery'
const pictures=Array.from({length:16},(_,i)=>({file:'series/'+i+(i%2?'.png':'.jpg')}))
const sheet=JSON.stringify({imageRoot:folder,rows:pictures})
function catalogFixture(text=sheet){
  const hash=b=>createHash('sha256').update(b).digest('hex')
  const files=new Map(Object.entries({
    'feed/feed-card.json':'{"title":"fixture"}',
    'config/card-routing.json':'{"server_deploy_mode":"none"}',
    'src/index.tsx':"import list from './config/pictures.json';export default list",
    'opencard/src/index.tsx':'export default 1',
    [album]:text,
    ...Object.fromEntries(pictures.map(({file})=>[folder+'/'+file,file]))
  }).map(([k,v])=>[k,Buffer.from(v)]))
  const offline={imports:new Map([[album,hash(files.get(album))]]),
    indexed:new Map([...files].filter(([k])=>k!==album).map(([k,v])=>[k,hash(v)]))}
  return {files,offline}
}

test('asset audit counts proven catalog occurrences and distinct targets without changing either inspection',async()=>{
  const input=catalogFixture(),{files,offline}=input
  const strict=await adapter.inspect({files}),local=await adapter.inspect(input)
  assert.equal(strict.code,'ASSET_UNRESOLVED')
  assert.equal(local.assets,16)
  const before=structuredClone({files,offline})
  assert.deepEqual(await adapter.auditAssets(input),{catalogs:1,references:16,uniqueAssets:16})
  assert.deepEqual(structuredClone(input),before)
  assert.deepEqual(await adapter.inspect({files}),strict)
  assert.deepEqual(await adapter.inspect(input),local)
  const second='src/config/more.json'
  const bytes=Buffer.from(JSON.stringify({imageRoot:folder,items:[pictures[0],pictures[0]]}))
  files.set(second,bytes)
  offline.imports.set(second,createHash('sha256').update(bytes).digest('hex'))
  files.set('src/index.tsx',Buffer.from("import './config/more.json';import './config/pictures.json'"))
  assert.deepEqual(await adapter.auditAssets(input),{catalogs:2,references:18,uniqueAssets:16})
  files.delete(second)
  assert.deepEqual(await adapter.auditAssets(input),noCatalog)
})

test('asset audit is all or nothing for omitted, ambiguous, stale and encoded catalog evidence',async()=>{
  const path=folder+'/'+pictures.at(-1).file
  for(const change of [
    ({files})=>files.delete(path),
    ({files})=>files.set(path,Buffer.alloc(0)),
    ({files})=>files.set(path,Buffer.from('changed')),
    ({files})=>files.set(album,Buffer.from(sheet+' ')),
    ({offline})=>offline.indexed.delete(path),
    ({offline})=>offline.imports.clear(),
    ({files})=>files.set('src/config/'+pictures[0].file,Buffer.from('ambiguous')),
    ({files})=>files.set('src/other.ts',Buffer.from('export const logo="./missing.png"')),
    ({files})=>files.set('opencard/src/theme.css',Buffer.from('a {background:url(missing.png)}')),
    ({files})=>files.set('src/extra.ts',Buffer.from('const img=dir+"file.jpg"'))
  ]){
    const input=catalogFixture()
    change(input)
    assert.deepEqual(await adapter.auditAssets(input),noCatalog)
  }
  for(const text of [
    sheet.replace('{','{"backupRoot":"src/assets/other",'),
    sheet.replace('"file":','"file":"other/a.jpg","file":'),
    sheet.replace('{','{"extra":"series/no.png",'),
    sheet.replace('{','{"extra":"series/no.p\\u006eg",'),
    sheet.replace('series/0','series\\/0'),
    sheet.replace('series/0','series/\\u0030')
  ])assert.deepEqual(await adapter.auditAssets(catalogFixture(text)),noCatalog)
})

test('asset audit refuses partial coverage when the literal scanner misses a catalog offset',async()=>{
  const input=catalogFixture(JSON.stringify({imageRoot:folder,rows:[
    pictures[0],{note:"picture's caption",...pictures[1]}
  ]}))
  const local=await adapter.inspect(input)
  assert.equal(local.assets,1)
  assert.deepEqual(await adapter.auditAssets(input),noCatalog)
  const extra=catalogFixture(JSON.stringify({imageRoot:folder,rows:[pictures[0]],
    note:"picture's caption",other:"missing.png"}))
  assert.deepEqual(await adapter.auditAssets(extra),noCatalog)
})

test('asset audit excludes direct paths, script literals, remote dictionaries and unpinned data',async()=>{
  const {files,offline}=catalogFixture()
  assert.deepEqual(await adapter.auditAssets({files}),noCatalog)
  files.delete(album)
  offline.imports.clear()
  files.set('src/index.tsx',Buffer.from(view+'\nconst logo="@/assets/gallery/series/0.jpg"'))
  for(const [name,source] of Object.entries(bound))files.set(name,Buffer.from(source))
  const local=await adapter.inspect({files,offline})
  assert.deepEqual([local.assets,local.external,local.mapped],[1,1,1])
  assert.deepEqual(await adapter.auditAssets({files,offline}),noCatalog)
  for(const path of ['src/config/list.ts','opencard/src/config/list.json','src/data/list.json']){
    const input=catalogFixture()
    input.files.set(path,input.files.get(album))
    input.files.delete(album)
    input.offline.imports=new Map([[path,input.offline.imports.get(album)]])
    assert.deepEqual(await adapter.auditAssets(input),noCatalog)
  }
})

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
