// Entirely synthetic inputs. Inspect the output as text and syntax, never run it.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {unit} from './helmet-preload.mjs'
import {scopeFixture} from './helmet-room-scope.test.mjs'
import {linkRoom} from './helmet-room-link.mjs'

const hash=s=>createHash('sha256').update(s).digest('hex')
export function linkFixture(){
  const names=['Walls','Front','Actors']
  const keys=[10,2,2].map((n,i)=>Array.from({length:n},(_,j)=>'item'+([0,10,12][i]+j)))
  const refs=Array.from({length:14},(_,i)=>'https://example.invalid/assets/'+i)
  const origins=refs.map(hash),digests=refs.map((_,i)=>hash('local-'+i))
  const row=i=>'export const '+names[i]+'={'+keys[i].map(key=>
    key+':'+JSON.stringify(refs[Number(key.slice(4))])).join(',')+'} as const;'
  const summary=names.map(n=>'{id:"A",label:"B",files:Object.values('+n+')}').join(',')
  const table=[row(0),row(1),'export const Omit={src:"https://omit.invalid/a"} as const;',
    row(2),'export const Other={src:"https://omit.invalid/b",text:"unused"} as const;',
    'export const Index=['+summary+'] as const;'].join('\n')
  return {scene:scopeFixture({names,keys}),table,origins,digests}
}

if(import.meta.main){
  const {scene,table,origins,digests}=linkFixture()
  const run=(s=scene,t=table,o=origins,d=digests)=>linkRoom(s,t,o,d)
  function reject(...args){
    assert.throws(()=>run(...args),err=>err.constructor===Error&&/^ROOM_LINK_[A-Z_]+$/.test(err.message))
  }
  function insert(s){return scene.replace('const row=',s+';const row=')}

  test('one ESM export, explicit port order, all local paths and original factory first',()=>{
    const code=run(),u=unit(code)
    assert.equal(u.file.statements.length,1)
    assert.equal(run(),code)
    assert.match(code,/^export function make\(openScope,ready,decode\)\{/)
    assert.match(code,/return \[create,state\];\n\}\n$/)
    assert.doesNotMatch(code,/https:|example\.invalid|import |interface |type Info|export const|unused/)
    assert.equal(code.match(/\.\/r\//g).length,14)
    for(const [i,d] of digests.entries())assert.ok(code.includes('./r/'+d+(i<11?'.webp':i===11?'.png':'.glb')))
    assert.match(code,/new base\.Scene\(\)/)
    assert.match(code,/base\.dispose\(\)/)
    assert.match(code,/openScope\(a,/)
    assert.match(code,/return ready\(\)/)
    assert.match(code,/const buffer = decode\(\)/)
  })
  test('projected identities, input syntax and prior scene and scope checks are mandatory',()=>{
    reject(scene,table,origins.slice().reverse())
    reject(scene,table,origins,origins)
    reject(scene,table.replace('item0:', '__proto__:'))
    reject(scene.replace('Walls.item0','Walls.item1'))
    reject(scene.replace('new base.Scene()','new base.Group()'))
    reject(scene.replace('openScope(a,','openScope?.(a,'))
    reject(scene.replace('ready,decode','ready as ready,decode'))
    reject(scene+'\nexport default {}')
    reject(null)
  })
  test('wrapper cannot capture an external symbol or grant another module capability',()=>{
    for(const expr of ['make()','leak()','({leak})','window.x','globalThis.x','this.x',
      'arguments[0]','import.meta.url','import("mod")','require("mod")','eval("x")',
      'Function("x")','a.constructor','b["__proto__"]','setTimeout("x",100)',
      'fetch("remote")','const url="https://example.invalid/forbidden"',
      'function nested(value=unbound){const unbound=0;return value}'])reject(insert(expr))
    reject(scene.replaceAll('openScope','make'))
    reject(scene.replaceAll('openScope','Math'))
    reject(scene.replaceAll('common','make'))
  })
  test('typed inner functions, allowed globals and independent local names survive erasure',()=>{
    const s=insert('const m=new Map<string,number>();const f=(x:number)=>Math.max(x,1);'+
      'console.error(String(f(1)));setTimeout(()=>f(2),10);const ok=undefined;'+
      'const v=Math.min(Math.atan2(0,1),Math.PI*Math.sin(0),Math.sqrt(Math.pow(3,2)));'+
      'function inner(base:number){return base}function angle(){return Math.PI}')
    const code=run(s)
    assert.match(code,/new Map\(\)/)
    assert.match(code,/function inner\(base\)/)
    assert.doesNotMatch(code,/:number|<string,number>/)
  })
  test('only the observed external member and timer shapes pass',()=>{
    for(const s of ['Math.random()','Math.floor(0)','const f=Math.max','Math["max"](0,1)',
      'Math.PI=0','delete (Math.PI)','Math.PI()','console.warn(1)','const f=console.error',
      'setTimeout(f,10)','setTimeout(function(){},10)','setTimeout(v=>v,10)',
      'setTimeout(()=>0,0)','setTimeout(()=>0,-1)','setTimeout(()=>0,1.5)',
      'setTimeout(()=>0,x)','setTimeout(()=>0,1,2)'])reject(insert(s))
  })
}
