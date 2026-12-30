// All source in these tests belongs to the synthetic fixture. Parse, never evaluate.
import test from 'node:test'
import assert from 'node:assert/strict'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {linkFixture,hash} from './helmet-finale-fixture.mjs'
import {analyze} from './helmet-finale.mjs'
import {link} from './helmet-finale-link.mjs'
import {analyze as gesture,analyzeHold,analyzeHoldSources,analyzeHoldIsolation,
  linkCollection} from './helmet-gesture.mjs'
import {analyze as orbit} from './helmet-orbit.mjs'
import {unit} from './helmet-preload.mjs'

function sample(edit){
  const data=linkFixture(edit)
  return {...data,proof:analyze(data.scope).proof}
}
const valid=sample()
// The shared backdrop is pinned by the first chapter. A different signature
// must be re-proved from the very first hash before exercising this linker.
function backdropSample(first,slot='plan.back'){
  const request=sample(s=>s.replace('backdrop(stage,plan.back)',
    first?'backdrop(plan,stage)':'backdrop(stage,plan)'))
  const {scope}=request,{original,hold}=scope.scope.data
  const old=original.source.match(/function backdrop\([^]*?\n}/)[0]
  assert.equal(hash(old),original.display.background)
  const next=old.replace('(root,key)',first?'(plan,root)':'(root,plan)').replace('image(key,','image('+slot+',')
  original.source=original.source.replace(old,()=>next)
  original.display.background=hash(next)
  return proveAgain(request)
}
function proveAgain(request){
  const {scope}=request,{original,hold}=scope.scope.data
  original.sha256=hash(original.source)
  const r=gesture(original,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(item=>item.proof)
  const data={original,proofs,hold}
  data.history=analyzeHold(data).proof
  data.sources=analyzeHoldSources(data).proof
  scope.scope.data=data
  scope.scope.isolation=analyzeHoldIsolation(data).proof
  scope.proof=orbit(scope.scope).proof
  request.proof=analyze(scope).proof
  return request
}
const rejected=/^Error: FINALE_LINK_[A-Z_]+$/
const deny=req=>assert.throws(()=>link(req),rejected)
function pressSample(name,anchor='held=e.pointerId;'){
  const request=sample(),{original}=request.scope.scope.data
  const [collect,drag]=['sampleTable.collect=function','function attach('].map((prefix,i)=>{
    const fn=unit(original.source).file.statements[0].expression.expression.expression
    const s=fn.body.statements.find(n=>n.getText().startsWith(prefix))
    assert.equal(hash(s.getText()),original.pins[i])
    return s.getText()
  })
  const adjusted=[collect.replace('sound.miss();return','return'),
    drag.replace(anchor,anchor+'sound.'+name+'();')]
  for(const [i,old] of [collect,drag].entries()){
    original.source=original.source.replace(old,()=>adjusted[i])
    original.pins[i]=hash(adjusted[i])
  }
  return proveAgain(request)
}

test('press feedback is bound independently of the two accepted chapter effects',()=>{
  for(const name of ['press','done']){
    const req=pressSample(name)
    const {sound,text}=link(req)
    assert.deepEqual(sound,name==='press'?['hit','done','press']:['hit','done'])
    const u=unit(text),root=u.file.statements[0]
    assert.equal(u.refs(root.parameters[3]).length,3)
    assert.ok(text.includes('sound.'+name+'()'))
  }
  const release=pressSample('press','held=null;')
  assert.throws(()=>link(release),/FINALE_LINK_PRESS_AUDIO/)
})
function changed(before,after){
  return sample(s=>{
    assert.ok(s.includes(before),'missing synthetic anchor: '+before)
    return s.replace(before,()=>after)
  })
}
function body(text){
  const {file}=unit(text)
  assert.equal(file.statements.length,1)
  const first=file.statements[0]
  assert.ok(ts.isFunctionDeclaration(first))
  return first.body.statements.map(n=>n.getText(file))
}

test('one original fourth registration and the trusted gesture adapter, without the launcher',()=>{
  const before=JSON.stringify(valid)
  const out=link(valid)
  assert.equal(JSON.stringify(valid),before)
  assert.deepEqual(link(valid),out)
  const {text,...meta}=out
  assert.deepEqual(meta,{ctx:['chapter','stage','book','index'],style:['--angle','--scale'],
    sound:['hit','done'],fx:['flash'],hint:'early1'})
  assert.ok(text.startsWith('function __maoeFinale(node,image,makePulse,sound,complete,setTimeout,'+
    '__maoeSession,__maoeDispose,displayTip,readLabel,__maoeFrame,__maoeMove){'))
  assert.doesNotMatch(text,/DISCARDED_|NO_TIP|NO_LOOKUP|\.addEventListener\(|\.\/icons\/|sampleTable\.(collect|orbit|hold)/)
  const {original,proofs}=valid.scope.scope.data
  const old=body(linkCollection(original,proofs))
  const now=body(text)
  const adapter=old.find(s=>s.startsWith('function __maoeBind('))
  assert.ok(adapter&&now.includes(adapter))
  const fixed=['registry','background','layer','position','meter','ambience']
    .map(k=>original.display[k]).concat(original.pins[2])
  assert.deepEqual(now.map(hash).filter(h=>fixed.includes(h)),fixed)
  assert.equal(now.at(-1),'return sampleTable.finishPage')
  const stmt=now.find(s=>s.startsWith('sampleTable.finishPage='))
  assert.equal(stmt.match(/__maoeBind\(/g).length,2)
  const raw=stmt.replaceAll('__maoeBind(','attach(')
    .replace('__maoeFrame(img,layers,Math.min(layers.length-1,i));',
      'img.src="./icons/"+layers[Math.min(layers.length-1,i)];')
    .replace('__maoeMove(a,','a.addEventListener("pointermove",')
  assert.equal(hash(raw),valid.scope.finale)
})

test('independent history, fourth proof and local identities are required',()=>{
  const decorated=structuredClone(valid)
  decorated.chapter.color='rgba(132,82,24,0.5)'
  assert.equal(link(decorated).text,link(valid).text)
  for(const edit of [
    r=>{r.proof=r.scope.proof},r=>{r.scope.proof=r.proof},
    r=>{r.scope.scope.data.original.source+=' '},r=>{r.scope.notice=r.scope.phrase},
    r=>{r.local.reverse()},r=>{r.local[7]='d7.webp'},
    r=>{r.chapter.target.frames.reverse()},r=>{r.chapter.target.frames.pop()},
    r=>{r.chapter.target.frames[0]='../d2.png'},
    r=>{r.chapter.target.filters=['url(//invalid.example)']},
    r=>{r.chapter.color='rgba(0,0,0,.5) url(//invalid.example)'},
    r=>{Object.defineProperty(r.chapter,'lookup',{get(){throw Error('UNREADABLE')}})},
    r=>{r.chapter.badge='d6.png'},r=>{r.chapter.extra='d6.png'},
    r=>{r.chapter.badge='https://invalid.example/missing.png'},
    r=>{[r.chapter.left,r.chapter.right]=[r.chapter.right,r.chapter.left]},
    r=>{r.extra=true},
  ]){
    const bad=structuredClone(valid)
    edit(bad)
    deny(bad)
  }
})

test('re-proved changes cannot substitute another node, asset or index',()=>{
  for(const [before,after] of [
    ['plan.target.frames[0]','plan.target.frames[1]'],
    ['backdrop(stage,plan.back)','backdrop(stage,plan.badge)'],
    ['"./icons/"','"https://invalid.example/"'],
    ['"./icons/"','"../"'],
    ['const layers=plan.target.frames','const layers=plan.other'],
    ['img.src=','frame.src='],
    ['plan.target.src','plan.right.src'],
    ['marks.children[1]','marks.children[2]'],
    ['frame.style.opacity=','frame.style.backgroundImage='],
    ['pulse.flash("dot"','pulse.other("dot"'],
    ['plan.left.src','plan.right.src'],
    ['node("div","cover")','node("iframe","cover")'],
    ['plan.target.src,"",""','plan.target.src,"x",""'],
  ])deny(changed(before,after))
})

test('the image port takes the chapter field from the matching parameter in either order',()=>{
  for(const first of [false,true]){
    const good=backdropSample(first)
    assert.ok(link(good).text.includes('image(plan.back,'))
    deny(backdropSample(first,'root.back'))
    deny(backdropSample(first,'plan.badge'))
  }
})

test('only a fixed class query on this stage can remove its own result',()=>{
  const query='stage.querySelector(".tip-only")'
  const add=code=>changed('sound.hit();',code+'sound.hit();')
  const lookup='const tip='+query+';'
  assert.ok(link(add(lookup+'if(tip)tip.remove();')).text.includes(query))
  assert.ok(link(add(query+'.remove();')).text.includes(query))
  for(const code of [
    'panel.querySelector(".tip-only").remove();',
    'stage.querySelector(plan.selector).remove();',
    'stage.querySelector(".tip-only, div").remove();',
    lookup+'stage.remove();',lookup+'tip.remove(1);',
    lookup+'tip.remove();tip.remove();',lookup+'tip.remove();stage.appendChild(tip);',
    'frame.remove();',
  ])deny(add(code))
})

test('ambient escapes and external effects stay blocked even with a new proof',()=>{
  for(const [before,after] of [
    ['sound.hit();','stage.ownerDocument; sound.hit();'],
    ['sound.hit();','stage.constructor; sound.hit();'],
    ['sound.hit();','stage.click(); sound.hit();'],
    ['sound.hit();','stage.click(); sound.click();'],
    ['sound.hit();','stage.setAttribute("src","x"); sound.hit();'],
    ['sound.hit();','stage.__proto__; sound.hit();'],
    ['sound.hit();','const action=stage.click;action();sound.hit();'],
    ['"item"','"url(//invalid.example)"'],
    ['"item"','"https://invalid.example"'],
  ])deny(changed(before,after))
})
