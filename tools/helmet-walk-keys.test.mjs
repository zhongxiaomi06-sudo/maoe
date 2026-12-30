// Synthetic component only. Its hook and handlers are never executed.
import assert from 'node:assert/strict'
import test from 'node:test'
import {strideFixture} from './helmet-walk-link.test.mjs'
import {buildStride} from './helmet-walk-link.mjs'
import {traceKeys} from './helmet-walk-keys.mjs'

const effect=`
useEffect(()=>{
  const toggle=(e:KeyboardEvent)=>{
    if(e.type==='keydown')point.keys.add(e.code)
    else point.keys.delete(e.code)
  }
  const reset=()=>{point.keys.clear()}
  window.addEventListener('keydown',toggle)
  window.addEventListener('keyup',toggle)
  window.addEventListener('blur',reset)
  return ()=>{
    window.removeEventListener('keydown',toggle)
    window.removeEventListener('keyup',toggle)
    window.removeEventListener('blur',reset)
  }
},[point,w])
`

export function keysFixture(edit=x=>x,adjust=()=>{}){
  const f=strideFixture(undefined,s=>'import {useEffect} from "react";\n'+
    s.replace('useFrame((',edit(effect)+'useFrame(('),rows=>{
      rows[1]='const current=point;'
      rows[4]='const active=(...keys:string[])=>keys.some(code=>current.keys.has(code))?1:0;'
      rows[6]='const axes=[speed+active("ArrowUp","KeyW")];'
      adjust(rows)
    })
  const {height,bindings,ranges,ports}=f
  return {height,bindings,ranges,ports,proofs:buildStride(f).map(t=>t.summary.proof)}
}

if(import.meta.main){
  const run=edit=>traceKeys(keysFixture(edit))
  const fail=(edit,code)=>assert.throws(()=>run(edit),{message:'KEYS_'+code})
  test('original bound input and cleanup are traced without invoking the hook',()=>{
    const a=run()
    assert.deepEqual(run(),a)
    assert.match(a.proof,/^[0-9a-f]{64}$/)
    const {proof,...counts}=a
    assert.deepEqual(counts,{listeners:3,removals:3,handlers:2,bindings:1,globals:0,shared:1,calls:3})
    assert.doesNotMatch(JSON.stringify(a),/toggle|reset|point|KeyboardEvent|View|useEffect/)
  })
  test('all three listener pairs must belong to their original target',()=>{
    fail(s=>s.replace("window.removeEventListener('keyup',toggle)",''),'SITES')
    fail(s=>s.replace("window.removeEventListener('keyup',toggle)","document.removeEventListener('keyup',toggle)"),'TARGET')
    fail(s=>s.replace("window.addEventListener('blur',reset)","window.addEventListener('blur',reset,true)"),'SITE')
    fail(s=>s.replace("window.addEventListener('blur',reset)","window.addEventListener('blur',reset)\n  window.addEventListener('blur',reset)"),'SITE')
  })
  test('identical spelling cannot substitute a shadowed object or closure',()=>{
    fail(s=>s.replace('const toggle','const window=holder; const toggle'),'TARGET')
    fail(s=>s.replace('return ()=>{','return ()=>{const toggle=reset;'),'CLEANUP')
    fail(s=>s.replaceAll("'keyup',toggle","'keyup',reset"),'PAIR')
  })
  test('an unrelated listener does not supply or hide a key cleanup',()=>{
    const edit=s=>s.replace('window.addEventListener(\'keydown\'',
      'window.addEventListener("resize",reset)\n  window.addEventListener(\'keydown\'')
      .replace('window.removeEventListener(\'keydown\'',
      'window.removeEventListener("resize",reset)\n    window.removeEventListener(\'keydown\'')
    assert.equal(run(edit).removals,3)
    fail(s=>edit(s).replace("window.removeEventListener('keyup',toggle)",''),'SITES')
  })
  test('component registration and teardown have to be paired structurally',()=>{
    fail(s=>s.replace('return ()=>{','const stray=()=>{'),'EFFECT')
    fail(s=>s.replace("window.addEventListener('keyup',toggle)","if(enabled){window.addEventListener('keyup',toggle)}"),'BLOCK')
  })
  test('the same bound collection reaches movement, key release, and window blur',()=>{
    fail(s=>s.replace('point.keys.delete','point.other.delete'),'STATE')
    fail(s=>s.replace('point.keys.clear','point.alt.clear'),'STATE')
    fail(s=>s.replace('point.keys.add','w.keys.add'),'STATE')
    fail(s=>s.replaceAll('e.code','e.key'),'CODE')
    fail(s=>s.replace('point.keys.clear()','point.keys.clear();point.keys.clear()'),'STATE')
    fail(s=>s.replace('useEffect','mockEffect'),'HOOK')
    fail(s=>s.replace('point.keys.clear()','const f=()=>point.keys.clear()'),'NESTED')
    fail(s=>s.replace('point.keys.clear','point.keys?.clear'),'METHOD')
    fail(s=>s.replace('point.keys.clear()','point.keys.clear(true)'),'METHOD')
    fail(s=>s.replace('point.keys.clear()','void 0'),'STATE')
    fail(s=>s.replace('const reset=()=>{point.keys.clear()}',
      'const reset=()=>{const point=holder;point.keys.clear()}'),'STATE')
  })
  test('a different collection, a different alias, or testing a constant cannot stand for live keys',()=>{
    const change=(i,x,y)=>keysFixture(undefined,rows=>{rows[i]=rows[i].replace(x,y)})
    for(const [f,why] of [
      [change(1,'=point','=w'),'ALIAS'],
      [change(4,'current.keys','current.other'),'STATE'],
      [change(4,'has(code)','has("KeyW")'),'POLL'],
      [change(4,'.some(','.every('),'POLL'],
    ])assert.throws(()=>traceKeys(f),{message:'KEYS_'+why})
  })
  test('key mappings and external declarations are covered by the proof',()=>{
    const a=run(),b=run(s=>s.replace("e.type==='keydown'","e.type!=='keyup'"))
    assert.notEqual(a.proof,b.proof)
    const c=run(s=>s.replace('if(e.type','if(document.hidden)return; if(e.type'))
    assert.equal(c.globals,1)
    assert.notEqual(a.proof,c.proof)
  })
  test('a proof binds both slices in order, without leaking the input',()=>{
    const f=keysFixture()
    assert.notEqual(traceKeys(f).proof,traceKeys({...f,proofs:f.proofs.slice().reverse()}).proof)
    for(const proofs of [[],[f.proofs[0],f.proofs[0]],['x','y']])
      assert.throws(()=>traceKeys({...f,proofs}),{message:'KEYS_PROOFS'})
    for(const ports of [[1,1],[999],[-1],['1']])
      assert.throws(()=>traceKeys({...f,ports}),{message:'KEYS_PORTS'})
    assert.throws(()=>traceKeys({...f,other:'private'}),{message:'KEYS_INPUT'})
  })
}
