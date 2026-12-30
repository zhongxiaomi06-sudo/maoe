// All names, modules, values and property keys are synthetic.
import test from 'node:test'
import assert from 'node:assert/strict'
import {inspectRoom} from './helmet-room-scene.mjs'

const names=['tiles','panels','meshes']
const keys=[10,2,2].map(size=>Array.from({length:size},(_,i)=>'k'+i))
const counts=[1,2,2,3,2,3,1,3,3,2,2,0,1,1]
const table={names,keys,get data(){throw Error('data must not be read')}}
const expected={imports:6,resources:counts,methods:15,exports:2,scopes:1,decoders:2}
export function sceneFixture({names,keys}){
  const values=names.flatMap((name,i)=>keys[i].map(key=>name+'.'+key))
  const reads=values.flatMap((v,i)=>Array(counts[i]).fill(v)).join(',')
  return `import {type View,openScope,type Root} from '@example/runtime'
import {${names.join(',')}} from '../artgroup/garden-picks/colour'
import {ready,decode} from './loader'
interface A {} interface B {} interface C {} interface D {} export interface E {}
type Info=string
type Size=number
type Callback=(arg:View)=>void
export const state:A={first:0,next:1,last:2}
const defaults:B={q:0,w:1,e:2,r:3,t:4}
function common(){return ready()}
export function create(a:View,b:Root){
  const left=0,top=0,width=2,height=3
  const base=openScope(a,{b,rect:{left,top,width,height}})
  const row=[${reads}]
  const buffer=decode()
  const label={tiles:0,ready:1,decode:2}
  const z=label.tiles+label.decode
  return {base,row,buffer,label,z,a,b,common,
    w:()=>0,x:()=>1,y:()=>2,v:()=>3,p:common,q:common,t:()=>4}
}`
}

// Reuse the fixture in integration tests without registering this suite twice.
if(import.meta.main){
  const src=sceneFixture(table)
  function edit(from,to){
    assert.ok(src.includes(from))
    return src.replace(from,to)
  }
  function reject(s,t=table){
    assert.throws(()=>inspectRoom(s,t),e=>e.constructor===Error&&/^ROOM_SCENE_[A-Z_]+$/.test(e.message))
  }
  function insert(text){return edit('const z=',text+';const z=')}

  test('reports aggregate counts only, never touches data, never executes source',()=>{
    assert.deepEqual(inspectRoom(src,table),expected)
    assert.deepEqual(inspectRoom(insert("throw Error('not executed')"),table),expected)
    assert.deepEqual(inspectRoom(insert('function f(tiles,ready){return [tiles.k0,ready()]}'),table),expected)
    assert.deepEqual(inspectRoom(insert('const f=()=>{const decode=()=>0;return decode()}'),table),expected)
    assert.deepEqual(inspectRoom(insert('type X<panels>={x:panels}'),table),expected)
    assert.deepEqual(inspectRoom(edit('b,rect:{left,top,width,height}','rect:{left,top,width,height},b'),table),expected)
    const alt={names:['Walls','Front','Actors'],keys:keys.map(row=>row.map(k=>'item'+k.slice(1)))}
    assert.deepEqual(inspectRoom(sceneFixture(alt),alt),expected)
    assert.deepEqual(inspectRoom(insert('const o={tiles:0,panels:1,meshes:2}'),table),expected)
  })
  test('resource import only accepts the verified four-part grammar, with no decoding',()=>{
    const path='../artgroup/garden-picks/colour'
    assert.deepEqual(inspectRoom(edit(path,'../examples/paint-layers/raster'),table),expected)
    for(const other of [
      '../resources/palette','../artgroup/colour','../../artgroup/garden-picks/colour',
      './artgroup/garden-picks/colour','../artgroup/../colour','../artgroup//colour',
      '../artgroup/garden-picks/colour.ts','../artgroup/garden-picks/new.ts',
      '../artgroup/garden-picks/colour/','../artgroup/garden-picks/co?our',
      '../artgroup/........-.../colour','../artgroup/garden.picks/colour',
      '../artgroup/garden_picks/colour','../artgroup/garden-picks/colouR1',
      '../artgroup/garden-picks/颜色','../artgroup/garden-picks/col%2F',
      '../artgroup/garden-picks/\\u0063olour','../artgroup/garden-picks\\x2fcolour',
      '../artgroup/garden-picks/col\\x6fur','../artgroup/garden-picks/col#ur',
      'https://example.invalid/garden-picks/colour',
    ])assert.throws(()=>inspectRoom(edit(path,other),table),{message:'ROOM_SCENE_IMPORT'})
  })
  test('import syntax, table dimensions and ordering are bound',()=>{
    for(const [from,to] of [
      ['type Root','Root'],['openScope,type','type openScope,type'],['@example/runtime','./runtime'],
      ['@example/runtime','pkg/../escape'],['@example/runtime','bad name'],
      ['../artgroup/garden-picks/colour','pkg'],['./loader','https://bad.invalid'],
      ['../artgroup/garden-picks/colour','../resources'],['../artgroup/garden-picks/colour','./resources/palette'],
      ['../artgroup/garden-picks/colour','../resources/palette.ts'],['./loader','../loader'],['./loader','./loader.js'],['tiles,panels','panels,tiles'],
      ['{tiles,panels,meshes}','{tiles as tiles,panels,meshes}'],['{ready,decode}','* as loader'],
      ['{ready,decode}','{ready,type decode}'],['{ready,decode}','{ready,ready}'],
      ['{ready,decode}','d,{ready,decode}'],['{ready,decode}','{ready as wait,decode}'],
      ['{ready,decode}','{ready,tiles}'],['import {tiles','import type {tiles'],
    ])reject(edit(from,to))
    reject(src,{names,keys:[keys[0],keys[1],['k0','k0']]})
    reject(src,{names,keys:[keys[0].slice(1),...keys.slice(1)]})
    reject(src,{names:names.slice().reverse(),keys})
    reject(src,{names,keys:[keys[0].slice().reverse(),...keys.slice(1)]})
    reject(src,null)
    reject(null)
    reject('incorrect syntax near PRIVATE_TOKEN ???')
  })
  test('local names and type references never supply missing runtime references',()=>{
    for(const [from,to] of [
      ['tiles.k0,','((tiles)=>tiles.k0)(v),'],
      ['tiles.k0,','0 as typeof tiles.k0,'],
      ['tiles.k0,','something.tiles.k0,'],
      ['tiles.k0,','tiles.k6,'],
      ['tiles.k0,','tiles.k12,'],
      ['panels.k0,','panels.k1,'],
      ['meshes.k1','(() => {return meshes.k1;const meshes={}})()'],
      ['return ready()','function ready(){};return ready()'],
      ['const buffer=decode()','const buffer=1 as typeof decode'],
      ['const base=openScope','const openScope=(a,b)=>0;const base=openScope'],
    ])reject(edit(from,to))
    for(const s of ['panels.k1','tiles.k0','View()','const x=decode','ready()','decode()',
      'const x={tiles}','const x={decode}','use(openScope)','const x={x:meshes}',
      'const {k0}=panels','const x=[...meshes]','class Local extends tiles.k0 {}',
      'const x=ready<number>','type T=typeof panels.k1','type T=typeof openScope',
      'type T=typeof decode','type T=tiles','type T={p:typeof ready}',
      'const x=obj?.other','f?.()', "import {tiles} from './other'","import('./other')"])reject(insert(s))
  })
  test('only direct, nonoptional resource reads are counted',()=>{
    for(const expression of ['tiles["k0"]','tiles?.k0','(tiles).k0','tiles!.k0',
      'delete tiles.k0','delete (tiles.k0 as any)','++tiles.k0','tiles.k0--','tiles.k0 += 1',
      '(tiles.k0 as any)=x','[tiles.k0]=x','({k:tiles.k0}=x)','tiles.k0()','tiles.k0?.()',
      'tiles.k0.x','tiles.k0[key]','new tiles.k0()','tiles.k0`a`'])reject(edit('tiles.k0,',expression+','))
    reject(edit('tiles.k0,','').replace('const z=', 'for(tiles.k0 of vals){};const z='))
  })
  test('factory and decoder calls must have exact arity and direct binding',()=>{
    for(const [from,to] of [
      ['openScope(a,{b,rect:{left,top,width,height}})','openScope(...a,b)'],['openScope(a,{b,rect:{left,top,width,height}})','openScope(a)'],
      ['openScope(a,{b,rect:{left,top,width,height}})','openScope?.(a,b)'],['openScope(a,{b,rect:{left,top,width,height}})','(openScope)(a,b)'],
      ['openScope(a,{b,rect:{left,top,width,height}})','()=>openScope(a,{b,rect:{left,top,width,height}})'],['openScope(a,{b,rect:{left,top,width,height}})','openScope.call(null,a,b)'],
      ['const base=openScope(a,{b,rect:{left,top,width,height}})','{const base=openScope(a,{b,rect:{left,top,width,height}})}'],
      ['const base=openScope(a,{b,rect:{left,top,width,height}})','const {base}=openScope(a,{b,rect:{left,top,width,height}})'],
      ['const base=openScope(a,{b,rect:{left,top,width,height}})','let base;base=openScope(a,{b,rect:{left,top,width,height}})'],
      ['left,top,width,height','left,top,width'],['left,top,width,height','left,top,width,width'],
      ['left,top,width,height','left,top,width,height:0'],['b,rect:','b:b,rect:'],
      ['b,rect:','b,a,rect:'],['openScope(a,{','openScope(data.a,{'],['openScope(a,{','openScope(a,{...base,'],
      ['return ready()','return ready?.()'],['return ready()','return ready(0)'],
      ['decode()','new decode()'],['decode()','decode.apply(null,[])'],
    ])reject(edit(from,to))
  })
  test('top-level shape, exports, declaration types and ordered method slots',()=>{
    for(const [from,to] of [
      ['interface C {}',''],['type Size=number','type Second=number;type Size=number'],
      ['export const state','const state'],['state:A','state'],['state:A={first:0','state:A={...f'],
      ['last:2','last:2,more:3'],['const defaults','let defaults'],['t:4','t:4,h:5'],
      ['function common()','function common(x)'],['function common','export function common'],
      ['function create','async function create'],['function create','function* create'],
      ['b:Root','b:Root,c:Root'],['return {base','return {base:base'],['row,buffer','row,row'],
      ['w:()=>0','w:common'],['x:()=>1','[x]:()=>1'],['q:common','q:()=>1'],
      ['t:()=>4','t:common'],['t:()=>4','t:()=>4,o:common'],
    ])reject(edit(from,to))
    reject(insert('return null'))
    reject(edit('t:()=>4}', 't:()=>4};void 0'))
    reject(src+'\nconst extra=0')
  })
}
