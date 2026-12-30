// Synthetic static linking only. The linked text is never evaluated.
import test from 'node:test'
import assert from 'node:assert/strict'
import {example} from './helmet-orbit-fixture.mjs'
import {analyze,link} from './helmet-orbit.mjs'

const original=example()
const valid=analyze(original.scope)
const blocked=/^Error: ORBIT_[A-Z_]+$/
const other='0'.repeat(64)

test('the original proof chain admits only the synthetic sibling and the five named ports',()=>{
  const before=JSON.stringify(original)
  assert.equal(valid.status,'static')
  assert.equal(valid.executed,false)
  assert.equal(valid.accepted,false)
  assert.match(valid.proof,/^[0-9a-f]{64}$/)
  const out=link({...original,proof:valid.proof})
  assert.equal(typeof out.text,'string')
  assert.deepEqual(out.ctx,['chapter','stage'])
  assert.deepEqual(out.style,['--angle','--scale'])
  assert.deepEqual(new Set(out.sound),new Set(['hit','done']))
  assert.deepEqual(new Set(out.fx),new Set(['flash','wisp']))
  assert.doesNotMatch(out.text,/DISCARDED_|sampleTable\.(?:hold|collect)|tiles\//)
  for(const i of [7,8,9])assert.ok(out.text.includes(original.local[i]))
  assert.equal(JSON.stringify(original),before)
})

test('source, prior proofs, the new statement and the link proof are independent pins',()=>{
  for(const alter of [
    s=>{s.data.original.source+=' '}, s=>{s.data.proofs[0]=other},
    s=>{s.data.history=other}, s=>{s.data.sources=other},
    s=>{s.isolation=other}, s=>{s.orbit=other},
  ]){
    const scope=structuredClone(original.scope)
    alter(scope)
    assert.throws(()=>analyze(scope),blocked)
  }
  assert.throws(()=>link({...original,proof:other}),blocked)
})

test('the local filenames and all three literal digests must be bound',()=>{
  for(const alter of [
    x=>{x.local.pop()}, x=>{x.local[7]='../outside.png'},
    x=>{x.local[8]=x.local[9]}, x=>{x.fixed.reverse()},
    ...[0,1,2].map(i=>x=>{x.fixed[i]=other}),
    x=>{x.chapter.hand=x.local[0]}, x=>{x.chapter.items[0].src='missing.png'},
  ]){
    const req=structuredClone(original)
    alter(req)
    assert.throws(()=>link({...req,proof:valid.proof}),blocked)
  }
})

test('a freshly sealed sibling cannot add ambient effects or change the handoff',()=>{
  for(const [from,to] of [
    ['stage.addEventListener("pointerup",stop)','stage.addEventListener("pointerup",press)'],
    ['"pointercancel"','"pointerdown"'],
    ['function move(event)','function move(event,second)'],
    ['complete(ctx)','complete(chapter)'],
    ['sound.done()','sound.done(ctx)'],
    ['Math.random()','Date.now()'],
    ['held=true;','held=true;setTimeout(stop,10);'],
  ]){
    const sample=example(text=>{
      assert.ok(text.includes(from))
      return text.replace(from,to)
    })
    assert.throws(()=>{
      const {proof}=analyze(sample.scope)
      link({...sample,proof})
    },blocked)
  }
})
