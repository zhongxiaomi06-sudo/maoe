// Only synthetic source. Rebuild the inherited proofs before checking a changed sibling.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {fixture} from './helmet-finale-fixture.mjs'
import {analyze} from './helmet-finale.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const original=fixture()
const other='0'.repeat(64)
const refused=/^Error: FINALE_[A-Z_]+$/
function deny(request,pattern=refused){
  assert.throws(()=>analyze(request),pattern)
}
function altered(before,after){
  return fixture(source=>{
    assert.ok(source.includes(before),'missing synthetic mutation target: '+before)
    return source.replace(before,()=>after)
  })
}

test('static summary is reproducible, anonymous and bound to the entire request',()=>{
  const before=JSON.stringify(original)
  const {proof,finale,notice,phrase}=original
  const expected={status:'static',executed:false,accepted:false,statements:19,
    registrations:4,restored:true,inputs:4,known:[1,1,1,2,1,1,1,2,1,3,1,2,2,1,1],
    environment:[3,2,10,1,2],drags:2,areas:2,moves:1,notice:1,
    computedReads:4,styleWrites:21,imageWrites:1,timers:2,completionMs:320}
  const digest=sha(JSON.stringify(['finale/1',proof,finale,notice,phrase,expected]))
  assert.deepEqual(analyze(original),{...expected,proof:digest})
  assert.deepEqual(analyze(original),{...expected,proof:digest})
  assert.equal(JSON.stringify(original),before)
})

test('rechecks all ten inherited proofs, the complete source and the new pins',()=>{
  for(const change of [
    ...Array.from({length:6},(_,i)=>r=>{r.scope.data.proofs[i]=other}),
    r=>{r.scope.data.history=other},r=>{r.scope.data.sources=other},
    r=>{r.scope.isolation=other},r=>{r.proof=other},
    r=>{r.scope.data.original.source+=' '},
  ]){
    const request=structuredClone(original)
    change(request)
    deny(request,/^Error: FINALE_HISTORY$/)
  }
  for(const k of ['finale','notice','phrase'])deny({...original,[k]:other})
  deny({...original,extra:true},/^Error: FINALE_INPUT$/)
  deny({...original,phrase:original.notice},/^Error: FINALE_PIN$/)
  deny({...original,finale:original.scope.orbit},/^Error: FINALE_PIN$/)
  deny({...original,notice:original.phrase,phrase:original.notice})
})

test('a new full-statement pin preserves internal UTF-8 and the terminating semicolon',()=>{
  const fresh=altered('function(ctx){','function(ctx){/* 四 🍂 */')
  assert.notEqual(fresh.finale,original.finale)
  assert.notEqual(analyze(fresh).proof,analyze(original).proof)
  deny({...fresh,finale:original.finale})
  const source=fresh.scope.data.original.source
  const start=source.indexOf('sampleTable.finishPage=')
  const end=source.indexOf('\n};',start)+3
  const text=source.slice(start,end)
  assert.equal(sha(text),fresh.finale)
  deny({...fresh,finale:sha(text.slice(0,-1))})
})

test('only four writes to one table and stable helper declarations are allowed',()=>{
  const dispatcher='function dispatch(key){return sampleTable[key]}'
  assert.equal(analyze(fixture(undefined,dispatcher)).registrations,4)
  deny(fixture(undefined,'sampleTable.extra=function(x){};'),/^Error: FINALE_REGISTRY$/)
  deny(altered('sampleTable.finishPage=', 'anotherTable.finishPage='))
  for(const write of ['displayTip=readLabel;', 'readLabel=displayTip;']){
    deny(fixture(undefined,write))
  }
})

test('the two hint helpers keep their ordinary positional signatures',()=>{
  for(const helpers of [
    {notice:'function displayTip(stage,...labels){throw "NO_TIP"}'},
    {notice:'function displayTip(stage,label=""){throw "NO_TIP"}'},
    {phrase:'function readLabel(book,key){throw "NO_LOOKUP"}'},
    {phrase:'function readLabel(book,{index},key){throw "NO_LOOKUP"}'},
  ])deny(fixture(undefined,'',helpers),/^Error: FINALE_FUNCTION$/)
})

test('the same context must supply distinct direct reads and the delayed completion',()=>{
  for(const [before,after] of [
    ['complete(ctx)','complete(plan)'],
    ['ctx.index','ctx.book'],
    ['ctx.book','plan.book'],
    ['const stage=ctx.stage;', 'const dummy=0;const stage=ctx.stage;'],
    ['const stage=ctx.stage;', 'const stage=ctx.stage; const copy=ctx;'],
    ['j*90','j*91'],
    ['j<16','j<17'],
    ['},320);','},321);'],
    ['},320);','},160+160);'],
    ['function(){complete(ctx)}','function(){function later(){complete(ctx)}}'],
  ])deny(altered(before,after))
})

test('early feedback belongs to the second drop with a nested lookup and a literal key',()=>{
  const tip='displayTip(stage,readLabel(ctx.book,ctx.index,"early1"));'
  for(const [before,after] of [
    ['displayTip(stage,','displayTip(panel,'],
    ['ctx.index,"early1"','ctx.index,plan.label'],
    ['"early1"','"early"'],
    [tip,'const label=readLabel(ctx.book,ctx.index,"early1");displayTip(stage,label);'],
  ])deny(altered(before,after),/^Error: FINALE_NOTICE$/)
  const misplaced=fixture(s=>s.replace(tip,'').replace('sound.hit();',tip+'sound.hit();'))
  deny(misplaced,/^Error: FINALE_NOTICE$/)
})

test('one movement listener separates two ordinary drops with their own hit tests',()=>{
  const hit='overlap(box,frame.getBoundingClientRect())'
  for(const [before,after] of [
    ['"pointermove"','"pointerup"'],
    ['a.addEventListener','b.addEventListener'],
    ['attach(a,function(box)','attach(a,function(...box)'],
    ['attach(b,function(box)','attach(b,function(box=frame)'],
    [hit,'overlap(a,frame.getBoundingClientRect())'],
    [hit,'overlap(frame.getBoundingClientRect(),box)'],
    ['>0.02','>=0.02'],
    ['>0.02','>0.03'],
  ])deny(altered(before,after))
  // Keep the two lexical uses, but put both inside the same callback.
  const condition='if('+hit+'>0.02)'
  const unpaired=fixture(s=>s.replace(condition,'').replace('sound.done();',condition+'{sound.done();}'))
  deny(unpaired,/^Error: FINALE_AREA$/)
})

test('local shadows do not count as pinned calls or ambient uses',()=>{
  for(const [before,after] of [
    ['attach(a,function(box){','attach(a,function(box){function overlap(){}'],
    ['String(i);','const String=()=>0;String(i);'],
    ['Math.random();','Date.now();'],
    ['Math.min(1,2)','Math.max(1,2)'],
    ['Math.floor(1)','Math.floor(1,2)'],
    ['sound.done();','sound.hit();'],
    ['sound.hit();','sound.hit();extra();'],
  ])deny(altered(before,after))
})

test('the frame rewrite and indexed reads retain the prescribed shape',()=>{
  for(const [before,after] of [
    ['img.src="./icons/"+layers[','img.src=layers['],
    ['Math.min(layers.length-1,i)','Math.min(layers.length-2,i)'],
    ['marks.children[0]', 'marks.children.first'],
    ['frame.style.opacity=', 'frame.opacity='],
  ])deny(altered(before,after))
})
