import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {atlas} from './helmet-atlas.mjs'

const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
const keys=Array.from({length:21},(_,i)=>'sprite'+i)
const refs=[...keys.map(k=>'../../插图/春 日/'+k+'.png'),'./雲/空.png','./page/left.jpg','../right.jpeg']
const lines=refs.map((ref,i)=>'import '+[...keys,'sky','left','right'][i]+' from '+JSON.stringify(ref)+';')
const source=[
  ...lines.slice().reverse(),
  'export type Tag=keyof typeof frames;',
  'interface Ready { ok:boolean }',
  'export const frames={'+keys.join(',')+',} as const;',
  'export const page={"front":left,back:right,air:sky,sprite7};',
  'export async function load(tag:Tag){throw Error("not executed")}',
].join('\n')
const rows=refs.slice(0,22).map((v,i)=>[hash(v),hash('synthetic-'+i),i+1])
const run=(text=source,list=rows)=>atlas(text,hash(text),list)
function fail(text=source,list=rows,sha=hash(text)){
  assert.throws(()=>atlas(text,sha,list),e=>e instanceof Error&&/^ATLAS_[A-Z_]+$/.test(e.message))
}
function change(a,b){
  const out=source.replace(a,b)
  assert.notEqual(out,source)
  return out
}

test('decoded paths, not declaration order, pin both ordered maps without running the loader',()=>{
  const result=run()
  assert.deepEqual(result.keys,keys)
  assert.equal(Object.isFrozen(result),true)
  assert.equal(Object.isFrozen(result.keys),true)
  assert.match(result.proof,/^[a-f0-9]{64}$/)
  assert.deepEqual(Object.keys(result),['keys','proof'])
  assert.deepEqual(run(),result)
  const alias=run(change('雲','\\u96F2'))
  assert.deepEqual(alias.keys,keys)
  assert.notEqual(alias.proof,result.proof)
  const changed=structuredClone(rows)
  changed[0][1]=hash('different')
  assert.notEqual(run(source,changed).proof,result.proof)
  assert.notEqual(run(change('air:sky,sprite7','air:sky,sprite9')).proof,result.proof)
})

test('hash, count, shape, uniqueness, order and byte limits are strict',()=>{
  fail(source,rows,hash(source+' '))
  fail(source,rows,hash(source).toUpperCase())
  fail(source,rows.slice(1))
  fail(source,[...rows,rows[0]])
  fail(source,rows.slice().reverse())
  fail(source,rows.slice(0,21).concat([[hash(refs[23]),hash('replacement'),1]]))
  fail(source,[...rows.slice(0,21),[...rows[21],0]])
  for(const [index,value] of [[0,rows[1][0]],[1,rows[1][1]],[0,'0'.repeat(63)],
    [1,hash('hex').toUpperCase()],[2,0],[2,-1],[2,0.5],[2,Infinity],[2,5*1024*1024+1]]){
    const list=structuredClone(rows)
    list[0][index]=value
    fail(source,list)
  }
  const list=structuredClone(rows)
  list.forEach((row,i)=>row[2]=i<3?5*1024*1024:i===3?1024*1024-18:1)
  run(source,list)
  list[3][2]++
  fail(source,list)
})

test('no hidden imports, extra images, protocols, ambiguous or noncanonical relative paths',()=>{
  for(const invalid of ['../right.jpeg','../RIGHT.jpeg','../../a/../b.jpg','././x.jpg','./images//x.jpg',
    '/x.jpg','image.jpg','https://example.test/x.jpg','./x.jpg?v=2','./x.jpg#fragment',
    './%2e%2e/x.jpg','./a\\b.jpg','./node_modules/x.jpg','./.hidden/x.jpg','./aux.jpg',
    './test.bmp','./x.png']){
    fail(change(JSON.stringify(refs[22]),JSON.stringify(invalid)))
  }
  for(const extra of [
    'import "./a.png";','import pic from "./extra.png";','import type {T} from "./types";',
    'export type T=import("./types").T;','function f(){return import("./extra.png")}',
    'async function f(){return require("./extra")}', 'export * from "./extra";',
    'function f(){return "./extra.jpg"}','export const alias=sky;','let newName=left;',
    'function f(){import x from "./extra"}','//\nexport const unfinished=',
  ])fail(source+'\n'+extra)
  for(const variant of ['import type left','import {left}','import * as left','import left,{x}','import sky'])
    fail(change('import left',variant))
  fail(change('"./page/left.jpg";','"./page/left.jpg" with {type:"json"};'))
})

test('only direct, distinct default imports under unambiguous keys',()=>{
  for(const [a,b] of [
    ['sprite1,sprite2,','sprite2,sprite1,'],['sprite1,sprite2,','sprite2,sprite2,'],
    ['sprite1,sprite2,','alias:sprite1,sprite2,'],['sprite1,sprite2,','...sprite1,sprite2,'],
    ['sprite1,sprite2,','unknown,sprite2,'],['sprite1,sprite2,','sprite1=left,sprite2,'],
    ['back:right','back:left'],['back:right','[right]:right'],['back:right','Front:right'],
    ['back:right','__proto__:right'],['back:right','"constructor":right'],
    ['back:right','get back(){return right}'],['back:right','back:(right)'],
    ['air:sky,sprite7','air:sprite6,sprite7'],['air:sky,sprite7','air:sky,icon:sprite7'],
    ['"front":left','left'],['"front":left','"front":left()'],['} as const;','};'],
    ['sprite7};','sprite7} as const;'],['export const page','const page'],
    ['export const frames','export let frames'],['export const frames','export const hidden=1,frames'],
  ])fail(change(a,b))
  fail(source.replaceAll('sprite1','constructor'))
  fail(source.replaceAll('sprite1','yield'))
})

test('malformed caller data is refused anonymously',()=>{
  fail('untrusted\ud800')
  fail(source,null)
  fail(source,[null,...rows.slice(1)])
  fail(source,rows,null)
  assert.throws(()=>atlas(null,null,null),/^Error: ATLAS_SOURCE$/)
})
