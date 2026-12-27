// All byte strings below are synthetic. No fixture is ever executed.
import assert from 'node:assert/strict'
import test from 'node:test'
import {localImportPath,validateLocalImport,localImportIssue} from './local-imports.mjs'

const page='src/config/layout/index.ts'
const data='src/config/layout/colors.json'
const codec='src/lib/vendor/decoder.js'
const edge=(from,path)=>({from,path,sha256:'a'.repeat(64)})
const allowed=(path,text,entries)=>validateLocalImport(path,Buffer.from(text),entries)

test('only exact surface, depth, type and public labels',()=>{
  for(const path of [page,data,'src/config/colors.json','src/config/data.json','opencard/'+page,
    'opencard/src/config/tiles.json','opencard/'+data,codec,'src/lib/vendor/bit-reader.js'])
    assert.equal(localImportPath(path),true,path)
  for(const path of [null,{},'','/'+page,page+'\n',page+'?raw','./'+page,'server/'+page,
    'opencard/'+codec,'src/config/index.ts','src/config/layout/colors.ts','src/config/layout/index.js',
    'src/config/layout/nested/i.json','src/config/../safe.json','src/config/%2E%2E/z.json',
    'src/config/x\\y.json','src/config/.local.json','src/config/Ａ.json','src/config/authKeys.json',
    'src/config/contacts.json','src/config/userPhone.json','src/config/package.json',
    'src/config/vite/index.ts','src/config/tsconfig.json','src/config/secret.json',
    'src/lib/vendor/test.js','src/lib/vendor/sub/decode.js','src/lib/vendor/decode.min.js',
    'src/lib/vendor/password.js','src/lib/vendor/bootstrap.mjs','src/lib/vendor/decoder.js\0'])
    assert.equal(localImportPath(path),false,String(path))
})

test('literal tables, sibling JSON and typed static exports only',async()=>{
  for(const text of [
    'import palette from "./colors.json"; export default {palette, size: 12, offset: -2} as const',
    'import list from "./items.json"; export const ITEMS = list; export {list as original}',
    'export {default as colors} from "./colors.json"',
    'export const colors: string[] = ["红色", "#333"]; export default colors',
    'export default {paper:true,items:[{title:"纸船",count:1}]}',
  ]){
    const entries=[...text.matchAll(/from "\.\/([\w-]+\.json)"/g)]
      .map(([,name])=>edge(page,'src/config/layout/'+name))
    assert.equal(await allowed(page,text,entries),true,text)
  }
  for(const text of [
    'import "./colors.json"; export default {}','import x from "../other.json";export default x',
    'export {default} from "./secret.json"','export * from "./colors.json"',
    'import x from "./other.js"; export default x','import x from "./colors.json?x";export default x',
    'import x from "./co\\u006cors.json"; export default x','export default process.env',
    'export default {get x(){return 1}}','export default {["a"]:1}','export default {...unknown}',
    'export default require("./colors.json")','export const a = import("./colors.json")',
    'export default {port:80,baseURL:"https://static.example.invalid/a.png"}',
    'export const value = (()=>42)()','export default {run: ()=>true}',
    'globalThis.fixtureRan=true; export default {}','export default {a:1,"a":2}',
    'export default {x: 1 as import("fs").X}','/// <reference path="../extra.d.ts"/>\nexport default {}',
    'export default {token:"abc"}','export const x =','', '/* only */',
  ])assert.equal(await allowed(page,text),false,text)
  assert.equal(globalThis.fixtureRan,undefined)
})

test('every sibling JSON dependency must be explicitly bound to this importer',async()=>{
  const text='import a from "./colors.json"; export {default as sizes} from "./sizes.json"; export default a'
  const first=edge(page,data),second=edge(page,'src/config/layout/sizes.json')
  const parent=edge('src/page.ts',page)
  assert.equal(await allowed(page,text,[parent,second,first]),true)
  assert.equal(await allowed(page,'import a from "./colors.json"; export {default as b} from "./colors.json"; export default a',[first]),true)
  for(const entries of [undefined,null,[],[first],[second],[parent,first],[first,first],
    [first,second,second],[first,{...second,from:'opencard/'+page}],
    [first,{...second,path:'src/config/layout/Sizes.json'}],
    [first,{...second,sha256:'invalid'}],[first,second,edge(page,'src/config/layout/other.json')]])
    assert.equal(await allowed(page,text,entries),false)
  const mirror=[first,second].map(row=>edge('opencard/'+page,'opencard/'+row.path))
  assert.equal(await allowed('opencard/'+page,text,mirror),true)
  assert.equal(await allowed('opencard/'+page,text,[first,second]),false)
})

test('strict JSON checks every decoded string and key, including duplicates',async()=>{
  const safe='[{"id":"one","path":"assets/tiles.png","name":"方格","v":[0,-1,1.25,null]}]'
  assert.equal(await allowed(data,safe),true)
  assert.equal(await allowed('opencard/'+data,'{"art":"https://static.example.invalid/img/a.png"}'),true)
  for(const text of [
    '42','"ok"','//x\n{}','{"p":1,}','{"a":1,"\\u0061":2}','{"x":1e400}',
    '{"\\u005f_proto__":1}','{"constructor":0}','{"a":{"prototype":{}}}',
    '{"a":"hello@example.invalid"}','{"s":"\\u0061piKey"}','{"a":"\\u002e\\u002e/keys"}',
    '{"a":"\\u0031'+'3800000000"}','{"联系手机":1}','{"accessToken":"value"}',
    '{"a":"\\u0000"}','{"a":"\\ud800"}','{"a":"<script>x</script>"}','{"a":"a/b/../../other"}',
    '{"a":"javascript:alert(0)"}','{"x":"data:image/png;base64,AAA"}',
    ...['//static.invalid/i.png','file:///etc/example','http://static.invalid/a.png',
      'https://u:p@static.invalid/a.png','https://static.invalid/a.png?a=b',
      'https://static.invalid/a.png#x','https://localhost/a.png','https://127.0.0.1/a.png',
      'https://static.invalid/../a.png','https://static.invalid/a.js','https://static.invalid/a%2fb.png',
      'https://static.invalid:443/i.jpg','https://static.invalid/secret/key.png'].map(url=>JSON.stringify({url})),
  ])assert.equal(await allowed(data,text),false,text)
})

test('bounded local decoder modules, no dependencies or host capabilities',async()=>{
  const body='function decode(bytes){const out=new Uint8Array(bytes.length);'+
    'for(let n=0;n<out.length;n++)out[n]=bytes[n]^1;return out}'
  for(const text of ['export '+body,body+';module.exports={decode}',body+';exports.decode=decode',
    'export default function decode(input){return input.slice(1)}',
    '/*'+'decoder '.repeat(3100)+'*/\nexport '+body])
    assert.equal(await allowed(codec,text),true)
  for(const text of [
    'export default 123','import x from "zlib";export '+body,'export * from "./other"',
    'export function decode(){return import("./other.js")}',
    'require("fs"); module.exports={decode:()=>1}','export function decode(){return eval("0")}',
    'export function decode(x){return x.constructor("x")()}',
    'export function decode(x){return x};const warmup=decode([])',
    'const decode=1;export default decode',
    'export function decode(input){return input["con"+"structor"]}',
    'export function decode(input){const f=input[0];return f()}',
    'export function decode(x){return Object.getPrototypeOf(x)}',
    'export function decode(){return module}',
    'const decode=()=>0;module.exports=decode()',
    'export function decode(){};export const x=class{static{decode()}}',
    'export function decode(x){return x["con"+"structor"]("x")()}',
    'export function decode(){return Function("return 1")()}',
    'export function decode(){return \\u0066etch("foo")}',
    'export function decode(){return window.location}','export function decode(){return localStorage}',
    'export function decode(){return process.env}', 'export function decode(){return tt.request({})}',
    'export function decode(){return unknownHost()}','globalThis.fixtureRan=true; export '+body,
    'export function decode(x){return x["__proto__"]}','export function decode(x){return x[location]}',
    'export function decode(){return "hello@example.invalid"}','/* cookie: x */ export '+body,
    'export function decode(x){return "file:///home/demo"}','export function decode( => 2',
  ])assert.equal(await allowed(codec,text),false,text)
  assert.equal(globalThis.fixtureRan,undefined)
})

test('fail closed on invalid bytes, oversize files and unsupported paths',async()=>{
  for(const bytes of [null,'{}',new Uint8Array(),Buffer.of(0xff),Buffer.alloc(0),Buffer.from('\ufeff{}')])
    assert.equal(await validateLocalImport(data,bytes),false)
  assert.equal(await allowed(data,' '.repeat(161*1024)+'{}'),false)
  assert.equal(await allowed(codec,' '.repeat(33*1024)+'export function decode(x){return x}'),false)
  assert.equal(await allowed('src/config/index.ts','export default {}'),false)
})

const issue=(path,text,entries)=>localImportIssue(path,Buffer.from(text),entries)
const seven=Array.from({length:7},(_,i)=>edge(page,'src/config/layout/part'+i+'.json'))
const tables=seven.map((_,i)=>'import data'+i+' from "./part'+i+'.json"').join('\n')
const typed='import type { Row, Layout as Sheet } from "../../shared/types"\n'
const query=tables+'\n'+typed+[
  'const sheets = [data0, data1, data2, data3, data4, data5, data6] as Sheet[]',
  'export const ids = sheets.map(s => s.id)',
  'export function rows(id: string): Row[] {',
  '  const sheet = sheets.find((entry: Sheet) => entry.id === id)',
  '  return sheet?.rows?.map((r, i) => ({id:r.id, rank:i, text:r.title ?? "",',
  '    fields: r.fields.map(f => ({name:f.name, hints:[f.text]}))})) ?? []',
  '}',
  'export function first(id: string){',
  '  return data0.items.find(r=>{ const key = r.id; return key === id })?.notes?.[0] ?? null',
  '}',
  'export const list = (sel: Row) => data1?.items?.find(item=>item.id === sel.id) ?? {}',
].join('\n')

test('static queries on seven pinned JSON tables with erased same-surface types',async()=>{
  const text='/*'+'layout '.repeat(175)+'*/\n'+query
  assert.ok(Buffer.byteLength(text)>1900)
  assert.equal(await issue(page,text,seven),null)
  assert.equal(await allowed(page,text,seven),true)
  assert.equal(await issue(page,text,seven.slice(1)),'IMPORT_SET')
  const mirror=seven.map(e=>edge('opencard/'+page,'opencard/'+e.path))
  assert.equal(await issue('opencard/'+page,text,mirror),null)
  for(const specifier of ['../types','../../types/index.ts','./row.d.ts'])
    assert.equal(await issue(page,query.replace('../../shared/types',specifier),seven),null)
})

test('type imports stay lexical, scoped, erased, and never become values',async()=>{
  for(const target of ['../../../types','../../../src/types','../../a/../b','../../node_modules/abc',
    '../../types?raw','../../secrets','../../env','../../private/types','../../assets/a.json',
    '/tmp/types','node:fs','@/types','typescript','./x/../../hidden','..//types',
    '../../shared/\\u0074ypes','../../types.ts#x','../../types.js','..\\types'])
    assert.equal(await allowed(page,query.replace('../../shared/types',target),seven),false,target)
  for(const bad of [
    'import { type Row } from "../../shared/types"; export default []',
    'import type {Row} from "../../shared/types"; export default Row',
    'import type Alias = require("../../shared/types"); export default []',
    typed+'export function leak(){return Sheet.value}',
    typed+'export {Row}',typed+'export default {} as import("../../shared/types").Row',
  ])assert.equal(await allowed(page,bad),false,bad)
})

test('queries refuse assignments, loops, host capabilities, prototype and arbitrary calls',async()=>{
  const intro='import rows from "./colors.json"; '
  for(const expression of [
    'rows.map(x => x.id = 2)','rows.map(x => ++x.id)','rows.map(x=>delete x.id)',
    'rows.filter(x=>x.id)','rows.find(callback)','rows.find(async x=>x.ok)',
    'rows.map(x=>{while(true){};return x})','rows.map(x=>fetch(x))',
    'rows.map(x=>x.run())','rows.map(x=>globalThis)','rows.map(x=>this.x)',
    'rows.map(x=>x["constructor"])','rows.map(x=>x.__proto__)',
    'rows.map(x=>x.valueOf)','rows.map(x=>x[key])','rows.map(x=>x["pro"+"totype"])',
    'rows.map(x=>{return x.id}).reverse()','rows.map(x=>rows.map(y=>y.id))',
    'rows.map(x=>x.id, globalThis)','rows.map(()=>1)','rows.map(x=>()=>x)',
    'rows.push(1)','rows.find(x=>x.id===id).constructor','rows.map?.(x=>x)',
    'id.map(x=>x)','get(id)','(()=>1)()','import("x")','Object.keys(rows)',
  ])assert.equal(await allowed(page,intro+'export function get(id:string){return '+expression+'}',[edge(page,data)]),false,expression)
  for(const bad of [
    'export function f(x = fetch("x")) {return x}',
    'export function f() {for(;;){} return []}',
    'export async function f() {return []}',
    'export function f() {let r=1; return r}',
    'export function f() {const x=1; x=2; return x}',
    'export function f(a){return f(a)}',
    'export function f(){return 1} export default f',
    'export function f({foo}) {return foo}',
  ])assert.equal(await allowed(page,bad),false,bad)
})

test('rejections use closed reason codes, without arbitrary source strings',async()=>{
  for(const [path,source,reason] of [
    ['src/config/../bad.json','{}','PATH'],[data,' '.repeat(129*1024),'SIZE'],
    [data,'{"secret":"hidden"}','DATA_SENSITIVE'],[page,'export const v =','TABLE_SYNTAX'],
    [page,'export default fetch("hidden")','TABLE_POLICY'],
    [codec,'export default (()=>42)()','DECODER_POLICY'],
    [codec,'export function decode(){return new Worker("x")}','BINARY_WORKER'],
    [codec,'export function decode(){return WebAssembly.instantiate(x)}','BINARY_WORKER'],
    [codec,'\0asm','BINARY_WORKER'],
  ]){
    assert.equal(await issue(path,source),reason)
    assert.equal(await allowed(path,source),false)
  }
})

test('eight nested tables keep the same privacy boundary and give closed diagnostics',async()=>{
  const nested=item=>JSON.stringify({rows:[{groups:[{items:[item]}]},null]})
  const clean={title:'风景',colors:['#eee','#f6d'],art:'https://static.example.invalid/art/sky.webp'}
  const rows=[
    [{art:'https://static.example.invalid/art/sky.webp?v=1'},'DATA_URL_QUERY'],
    [{art:'https://static.example.invalid/art/sky.webp#label'},'DATA_URL_QUERY'],
    [{art:'http://static.example.invalid/art/sky.webp'},'DATA_URL'],
    [{art:'../../resources/sky.webp'},'DATA_PATH'],
    [{title:'sample@example.invalid'},'DATA_SENSITIVE'],
    [{headers:{color:'red'}},'DATA_RESERVED'],
    [{title:'a'.repeat(48)},'DATA_OPAQUE'],
    [{text:'<script>anything</script>'},'DATA_EXECUTABLE'],
  ]
  for(const [i,[item,expected]] of rows.entries()){
    const file='src/config/layout/layer'+i+'.json'
    assert.equal(await issue(file,nested(clean)),null)
    const rejected=nested({...item,marker:'NEVER_REVEAL_THIS'})
    assert.equal(await issue(file,rejected),expected)
    assert.equal(await allowed(file,rejected),false)
  }
})

test('malformed, ambiguous and encoded tables are refused before assembly',async()=>{
  assert.equal(await localImportIssue(data,Buffer.of(255)),'DATA_ENCODING')
  for(const [source,expected] of [
    ['\ufeff{}','DATA_ENCODING'],['{"x":"\\u0000"}','DATA_ENCODING'],
    ['{"k":"\\ud800"}','DATA_ENCODING'],
    ['{"a":[0,]}','DATA_SYNTAX'],['null','DATA_STRUCTURE'],['[1e400]','DATA_STRUCTURE'],
    ['{"a":{"k":1,"\\u006b":2}}','DATA_DUPLICATE'],
    ['{"a":{"\\u0063onstructor":1}}','DATA_RESERVED'],
    ['{"a":{"\\u0074oken":"x"}}','DATA_SENSITIVE'],
    ['{"a":"\\u002e\\u002e/file"}','DATA_PATH'],
    [JSON.stringify(['a'.repeat(4097)]),'DATA_LIMIT'],
    ['['.repeat(50)+'0'+']'.repeat(50),'DATA_LIMIT'],
    ['['.repeat(5000)+'0'+']'.repeat(5000),'DATA_LIMIT'],
  ]){
    assert.equal(await issue(data,source),expected)
    assert.equal(await allowed(data,source),false)
  }
})

test('erased types never cross a surface or re-enter it from the parent',async()=>{
  for(const base of ['','opencard/']){
    const file=base+page
    const entries=seven.map(e=>edge(file,base+e.path))
    for(const target of ['../../../shared/types','../../../opencard/src/types',
      '../../../src/types','../../../../src/types']){
      const altered=query.replace('../../shared/types',target)
      assert.equal(await issue(file,altered,entries),'TYPE_SCOPE')
      assert.equal(await allowed(file,altered,entries),false)
    }
    for(const target of ['../../types?x','@/types','../../types/../types','../../types.js'])
      assert.equal(await issue(file,query.replace('../../shared/types',target),entries),'TYPE_PATH')
    assert.equal(await issue(file,query,entries),null)
  }
})
