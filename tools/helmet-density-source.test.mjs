// Synthetic TS only. The static graph has the same three roots and two
// shared units as the audited host, but no runtime or private input.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {densitySource} from './helmet-density-source.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const hashes=files=>Object.fromEntries(Object.entries(files).map(([k,v])=>[k,sha(v)]))
const defs={
  eye:'const eye=1.5;',
  call:'w.grid.query(point.pos.x,point.pos.y,point.pos.z,0,-1,0,eye+2)',
  threshold:'eye+0.25',
  field:'readonly grid=new Grid();',
  method:'query(a:number,b:number,c:number,d:number,e:number,f:number,g:number){return 1}',
  setup:'constructor(first:number,second=0){}',
  importLine:'import {Grid} from "./grid";',
  root:'w:World',
}
export function densityFixture(changes={}){
  const d={...defs,...changes}
  const {eye,call,threshold,field,method}=d
  const world='export class World{'+field+d.setup+'}'
  const grid='export class Grid{'+method+'}'
  const other=Array.from({length:8},(_,i)=>
    'w.grid.query(x,y,z,'+(i<2?'0,-1,0':'1,0,0')+','+(i+1)+');').join('\n')
  const caller=['// 合成 🍃','const icon=<aside/>;',eye,'throw Error("unreachable");',
    'function tick('+d.root+',point:Point,x:number,y:number,z:number){',
    'const hit='+call+';',other,'return hit<'+threshold+';}'].join('\n')
  const entry='src/entry.ts',mesh='src/mesh.ts',detail='src/details.ts'
  const vendor='import * as Lib from "three/webgpu";'
  const files={
    [entry]:[vendor,d.importLine,world,'export function start(){return new World(0)}',
      'new Worker(new URL("./mesh.ts",import.meta.url));',
      'new Worker(new URL("./details.ts",import.meta.url));'].join('\n'),
    'src/grid.ts':'import {seed} from "./const";\n'+grid,
    'src/const.ts':'export const seed=1;',
    [mesh]:'import {Grid} from "./grid"; class Auxiliary{'+field+'}',
    [detail]:'import {item} from "./a";',
    'src/a.ts':vendor+'import {b} from "./b";export const item=b;',
    'src/b.ts':vendor+'import {c} from "./c";export const b=c;',
    'src/c.ts':'import {Grid} from "./grid";class Other{'+field+'} export const c=0;',
  }
  const bindings=[call,eye,threshold,world,field,grid,method].map(sha)
  const pins=Array.from({length:19},(_,i)=>sha('fixture'+i))
  pins[1]=bindings[1]
  pins[10]=pins[8]
  pins[12]=pins[9]
  const original={entry,mesh,detail,files,sha256:hashes(files)}
  const height={caller,name:'src/View.tsx',sha256:sha(caller),pins,host:{original}}
  return {height,bindings}
}

if(import.meta.main){
  const run=({height,bindings})=>densitySource(height,bindings)
  const reject=f=>assert.throws(()=>run(f),e=>e.constructor===Error&&/^DENSITY_[A-Z_]+$/.test(e.message))
  const expected={field:'grid',method:'query',eye:1.5,limit:3.5,threshold:1.75}
  function changeCaller(edit){
    const f=densityFixture(),h=f.height
    h.caller=edit(h.caller)
    h.sha256=sha(h.caller)
    return f
  }
  test('seven UTF-8 spans select the world field despite identical worker declarations',()=>{
    const f=densityFixture()
    const before=JSON.stringify(f)
    assert.deepEqual(run(f),expected)
    assert.equal(JSON.stringify(f),before)
    assert.deepEqual(run(densityFixture({call:defs.call.replaceAll('.pos.','.origin.')})),expected)
  })
  test('a pinned field can also occur inside two top-level statements',()=>{
    const field='grid=new Grid();'
    const f=densityFixture({field})
    const {files}=f.height.host.original
    const update=()=>{
      f.height.host.original.sha256=hashes(files)
      assert.deepEqual(run(f),expected)
    }
    for(const path of ['src/mesh.ts','src/c.ts']){
      files[path]=files[path].replace(/class (Auxiliary|Other)\{[^}]+\}/,'const '+field)
      update()
    }
    files['src/c.ts']+='\n// '+field
    update()
    const duplicate=densityFixture({field,setup:field+defs.setup})
    assert.throws(()=>run(duplicate),/DENSITY_FIELD_DUPLICATE/)
    const moved=densityFixture({field})
    const root=moved.height.host.original
    root.files[root.entry]=root.files[root.entry].replace(field,'')
    root.sha256=hashes(root.files)
    moved.bindings[3]=sha('export class World{'+defs.setup+'}')
    assert.throws(()=>run(moved),/DENSITY_FIELD_OWNER/)
  })
  test('pins, original bytes, class ownership and field identity are mandatory',()=>{
    for(let i=0;i<7;i++){
      const f=densityFixture()
      f.bindings[i]=sha('changed')
      reject(f)
    }
    const f=densityFixture()
    f.height.pins[1]=sha('other')
    reject(f)
    const bad=densityFixture()
    bad.height.host.original.files['src/grid.ts']+=' '
    reject(bad)
    const swapped=densityFixture()
    ;[swapped.bindings[3],swapped.bindings[5]]=[swapped.bindings[5],swapped.bindings[3]]
    reject(swapped)
    reject(changeCaller(s=>s+'\nconst duplicate='+defs.call+';'))
    reject(changeCaller(s=>s+'\nconst duplicate='+defs.threshold+';'))
    reject(densityFixture({field:'grid=new Different();'}))
    reject(densityFixture({field:'static grid=new Grid();'}))
    reject(densityFixture({field:'grid=Grid();'}))
    reject(densityFixture({field:'grid=new Grid(1);'}))
    reject(densityFixture({field:'grid=new Alias();',importLine:'import {Grid as Alias} from "./grid";'}))
    reject(densityFixture({setup:'constructor(a:number,b:number){}'}))
  })
  test('no caller shadow can supply the tracked eye or a new range',()=>{
    for(const eye of ['let eye=1.5;','const eye=-1;','const eye=0;','const eye=+1.5;'])
      reject(densityFixture({eye}))
    reject(changeCaller(s=>s.replace('tick(w:', 'tick(eye:number,w:')))
    reject(changeCaller(s=>s.replace('return hit<','const other=(eye:number)=>hit<')))
    for(const threshold of ['eye+2','eye+3','eye+0','0.25+eye','eye-0.25','eye+offset'])
      reject(densityFixture({threshold}))
    for(const [from,to] of [['.grid','.other'],['.query','.alter'],['.query','?.query'],
      ['.grid','["grid"]'],['0,-1,0','0,1,0'],['0,-1,0','1,-1,0'],['eye+2','eye+1+1'],
      ['eye+2','eye+offset'],['point.pos.x','getX()'],['point.pos.x','point[key]'],
      ['point.pos.y','point.pos.x'],['point.pos.z','point.other.z'],['point.pos.x','x']])
      reject(densityFixture({call:defs.call.replace(from,to)}))
  })
  test('nine calls share the local receiver; just one downward eye ray uses the tracked origin and eye limit',()=>{
    const site='w.grid.query(x,y,z,0,-1,0,1);'
    const mixed=site.replace('0,1);','0,eye+4);')
    const sameOrigin=defs.call.replace('eye+2','eye+4')+';'
    for(const other of [mixed,sameOrigin.replaceAll('.pos.','.backup.'),
      '((point)=>{'+sameOrigin+'})(point);']){
      assert.deepEqual(run(changeCaller(s=>s.replace(site,other))),expected)
    }
    for(const replacement of ['',site+site,site.replace('-1','1'),sameOrigin,
      '((w)=>{'+site+'})(w);'])reject(changeCaller(s=>s.replace(site,replacement)))
    assert.deepEqual(run(changeCaller(s=>s.replace(site,site+'((w)=>{'+site+'})(w);'))),expected)
  })
  test('only the numeric, synchronous and direct instance method is selected',()=>{
    for(const method of ['static '+defs.method,'async '+defs.method,'*'+defs.method,
      defs.method.replace('g:number','g?:number'),defs.method.replace('g:number','g:number=0'),
      defs.method.replace('a:number','a:string'),defs.method.replace('){','):number{'),
      defs.method.replace(',g:number','')])reject(densityFixture({method}))
    for(const key of ['constructor','__proto__','prototype','then','非英文'])
      reject(densityFixture({field:defs.field.replace('grid',key),call:defs.call.replace('grid',key)}))
  })
}
