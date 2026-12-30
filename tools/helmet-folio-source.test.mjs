// Bind every synthetic change, including negative controls, to fresh statement
// digests and six independently recomputed proofs. No scene is executed.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {example} from './helmet-folio-fixture.mjs'
import {link} from './helmet-folio.mjs'

test('five projected reads and one metadata assignment keep the pinned bytes',()=>{
  const data=example(),linked=link(data)
  assert.equal(linked.lockValue,'yes')
  assert.equal(linked.requireArrival,true)
  assert.equal(data.proofs.length,6)
  assert.match(linked.text,/\.children\[count-1\]\.classList\.add/)
  assert.match(linked.text,/box\.dataset\.src=key/)
  assert.match(linked.text,/__maoeBind\(el/)
  assert.deepEqual(linked.foreground,['a6.png','a7.png','a8.png'])
})

test('the single lock write must use exactly the press guard literal',()=>{
  const before='el.dataset.locked="yes"'
  for(const after of [
    'el.dataset.locked="no"', 'el.dataset.locked="y"+"es"',
    'el.dataset.other="yes"', 'el.dataset.locked=true',
    'el.dataset.locked="yes";el.dataset.locked="yes"',
  ]){
    const data=example(before,after)
    assert.throws(()=>link(data),/FOLIO_LOCK/,after)
  }
})

test('front aliases follow verified syntax order and leave literal spelling in the input',()=>{
  const data=example('"a6.png"',"'leaf/\\u0061.png'")
  data.foreground[0]=createHash('sha256').update('leaf/a.png').digest('hex')
  const pinned=data.input.source,r=link(data)
  assert.deepEqual(r.foreground,['leaf/a.png','a7.png','a8.png'])
  assert.ok(r.text.includes('position("a6.png",10,90,12,{})'))
  assert.equal(r.text.includes('leaf/'),false)
  assert.equal(data.input.source,pinned)
})

test('all three items must resolve to own chapter image keys, including the last',()=>{
  const data=example()
  for(const replace of [
    c=>{c.actor.src='a6.png'},
    c=>{c.items[2].src='../a5.webp'},
    c=>{c.items[1].src='https://invalid.test/asset.png'},
    c=>{c.items[2]=Object.create({src:'a5.webp'})},
    c=>{c.goal=Object.create({src:'a1.png'})},
    c=>{c.items.pop()},
    c=>{c.items.push({src:'a1.png'})},
  ]){
    const chapter=structuredClone(data.chapter)
    replace(chapter)
    assert.throws(()=>link({...data,chapter}),/FOLIO_/)
  }
})

test('freshly pinned scripts cannot redirect the metadata assignment',()=>{
  for(const [before,after] of [
    ['box.dataset.src=key','box.src=key'],
    ['box.dataset.src=key','box.style.src=key'],
    ['box.dataset.src=key','box.dataset.src=opt'],
    ['box.dataset.src=key','box.dataset.src+=key'],
    ['box.dataset.src=key','box.dataset["src"]=key'],
    ['node("div"','node("img"'],
    ['image(key,','image(opt,'],
    ['box.appendChild','opt.appendChild'],
  ]){
    const data=example(before,after)
    assert.throws(()=>link(data),/FOLIO_/,after)
  }
})

test('source reads must keep their lexical receiver, direct use and projection path',()=>{
  for(const [before,after] of [
    ['chapter.goal.src','chapter.goal?.src'],
    ['chapter.actor.src','chapter["actor"].src'],
    ['chapter.actor.src','chapter.actor["src"]'],
    ['item.src,50','item.src+"",50'],
    ['item.src.replace','item.src.toString'],
    ['item.src,50','box.src,50'],
    ['play.append(position','const item={src:"other.png"}; play.append(position'],
    ['el.dataset.locked','el.src=item.src; el.dataset.locked'],
  ]){
    const data=example(before,after)
    assert.throws(()=>link(data),/FOLIO_/,after)
  }
})

test('the single computed access stays on a local meter child',()=>{
  for(const [before,after] of [
    ['mark.children','basket.children'],
    ['mark.children','mark.dataset'],
    ['count-1','"src"'],
    ['count-1','count+1'],
    ['classList.add','classList.remove'],
    ['count++;','count++; el["src"]="a1.png";'],
  ]){
    const data=example(before,after)
    assert.throws(()=>link(data),/FOLIO_/,after)
  }
})
