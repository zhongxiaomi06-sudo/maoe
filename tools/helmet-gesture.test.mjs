import {strict as assert} from 'node:assert'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
import {runInNewContext} from 'node:vm'
import * as gestureTools from './helmet-gesture.mjs'
import {fixtureInput} from './helmet-gesture-fixture.mjs'

const {analyze,syntheticMount,analyzeHold,analyzeHoldSources,linkCollection,linkHold}=gestureTools
const sha=s=>createHash('sha256').update(s).digest('hex')
const a=`pool.stage = function(root){
  put(root, function(box, distance){
    if(area(box,root.rect)>0) setTimeout(done,12);
  })
};`
const b=`function put(el, onEnd){
  let held = null
  function end(e){
    if(e.pointerId!==held)return;
    held=null;
    onEnd(el.getBoundingClientRect(), 42)
  }
  el.addEventListener("pointerdown", function(e){ held=e.pointerId })
  el.addEventListener("pointermove", function(e){ if(held===e.pointerId)el.style.left=e.clientX+"px" })
  el.addEventListener("pointerup", end)
  el.addEventListener("pointercancel", end)
}`
const c='function area(box, target){return Math.min(box.width, target.width)}'
const pre='/* 冬天🧊 */(function(){const pool={};function done(){}'
const post='throw new Error("never run")})()'
function input(collect=a,drag=b,area=c,extra=''){
  const source=[pre,extra,area,'/* trailing */',collect,'// boundary',drag,post].join('\r\n')
  return {source,sha256:sha(source),pins:[collect,drag,area].map(sha)}
}
test('pinned source, order-independent statements, shared handler and two transfers',()=>{
  const proof=analyze(input())
  assert.deepEqual({...proof,proof:undefined},{status:'static',executed:false,accepted:false,
    blocks:3,directCounts:[5,0,1],internal:2,outer:2,globals:2,
    listeners:4,handlers:3,sharedEnd:true,releaseArguments:2,
    proof:undefined,next:'SEPARATE_CANCEL'})
  assert.match(proof.proof,/^[a-f0-9]{64}$/)
  assert.deepEqual(analyze(input()),proof)
  assert.notEqual(analyze(input(a,b,c,'// unrelated')).proof,proof.proof)
  const annotated=a.replace('function(root){','function(root){/* 注释 */')
  assert.notEqual(analyze(input(annotated)).proof,proof.proof)
  assert.throws(()=>analyze({...input(annotated),pins:input().pins}),/GESTURE_PIN/)
  assert.doesNotMatch(JSON.stringify(proof),/held|onEnd|put|never run|pool|target/)
})
test('opaque checks fail on incorrect pins, duplicate ranges, changed source and invalid text',()=>{
  const normal=input()
  for(const bad of [
    {...normal,sha256:'0'.repeat(64)}, {...normal,source:normal.source.replace('🧊','')},
    {...normal,pins:[sha(a.slice(0,-1)),sha(b),sha(c)]},input(a,b,c,a),
    {...normal,pins:normal.pins.toReversed()}, {...normal,script:true},input(a,b,c,'eval("x");'),
    {...normal,source:'\ud800',sha256:sha('\ud800')},
  ])assert.throws(()=>analyze(bad),/GESTURE_/)
})
test('separate targets, shadowed listener, aliases and extra paths cannot pass',()=>{
  for(const drag of [
    b.replace('pointermove','pointercancel'),
    b.replace('"pointerup", end','"pointerup", end, true'),
    b.replace('"pointercancel", end','"pointercancel", function(e){end(e)}'),
    b.replace('el.addEventListener("pointermove"', 'other.addEventListener("pointermove"'),
    b.replace('held=null;', 'held=null;end(e);'),
    b.replace('  let held','  const other=onEnd;let held'),
    b.replace('(), 42)','(), 42, e)'),
    b.replace('(), 42)','(), 42);held=null;'),
    b.replace('  el.addEventListener("pointercancel", end)', '  {function end(){} el.addEventListener("pointercancel",end)}'),
  ])assert.throws(()=>analyze(input(a,drag)),/GESTURE_/)
})
test('direct geometry and handoff calls are verified by lexical identity',()=>{
  for(const collect of [
    a.replace('if(area','function area(){};if(area'),
    a.replace('put(root','function put(){};put(root'),
    a.replace('area(box,root.rect)','(()=>area(box,root.rect))()'),
    a.replace('if(area','area(box,root.rect);if(area'),
    a.replace('setTimeout(done,12)','globalThis.store(done)'),
    a.replace('pool.stage','pool["stage"]'),
  ])assert.throws(()=>analyze(input(collect)),/GESTURE_/)
})
test('writes anywhere in the binding scope break the chain, other readers do not',()=>{
  for(const write of ['put = function(){};','area++;','({area}=foo);','({k:area}=foo);',
    '[put]=foo;','for (put of list){}','for(area in stuff){}','function mutate(){put ||= x}']){
    assert.throws(()=>analyze(input(a,b,c,write)),/GESTURE_REBOUND/,write)
  }
  assert.throws(()=>analyze(input(a,b.replace('let held','el=other;let held'))),/GESTURE_REBOUND/)
  assert.equal(analyze(input(a,b,c,'function another(put){put=0;area();}put();')).status,'static')
})
test('session proof leaves source intact and exposes no derivative code',()=>{
  const source=input(),baseline=analyze(source),{session,...old}=analyze(source,true)
  assert.deepEqual(old,baseline)
  assert.deepEqual(source,input())
  assert.equal(session.sites,4)
  assert.equal(session.restored,true)
  assert.equal(session.compatible,true)
  assert.equal(session.boxReads,1)
  assert.equal(session.boxTransferred,true)
  assert.equal(session.unknownTargetUses,0)
  assert.equal(session.measureBeforeTransfer,0)
  assert.match(session.proof,/^[a-f0-9]{64}$/)
  assert.doesNotMatch(JSON.stringify(session),/addEventListener|onEnd|put|pool|listener/i)
  const deferred=b.replace('onEnd(el.getBoundingClientRect(), 42)',
    'const box=el.getBoundingClientRect();onEnd(box, 42)')
  assert.equal(analyze(input(a,deferred),true).session.measureBeforeTransfer,1)
  assert.equal(analyze(input(a,deferred),true).session.compatible,true)
})
test('geometry must reach release and unclassified target access blocks direct wiring',()=>{
  for(const body of [
    'onEnd(null,42)',
    'el.getBoundingClientRect();onEnd(false,42)',
    'let box=el.getBoundingClientRect();box=null;onEnd(box,42)',
    'let box=el.getBoundingClientRect();box.width=0;onEnd(box,42)',
  ]){
    const drag=b.replace('onEnd(el.getBoundingClientRect(), 42)',body)
    const {session}=analyze(input(a,drag),true)
    assert.equal(session.compatible,false)
    assert.equal(session.boxTransferred,false)
  }
  for(const extra of [
    "el['addEventListener']('pointerdown',function(){})",
    "const alt=el;alt['releasePointerCapture'](4)",
    "el.onpointerup=()=>{}",
  ]){
    const drag=b.replace('let held',extra+';let held')
    const {session}=analyze(input(a,drag),true)
    assert.equal(session.compatible,false)
    assert.equal(session.unknownTargetUses,1)
  }
})
test('unused return values, signature and receiver assumptions stay visible',()=>{
  for(const item of [
    input(a.replace('put(root','return put(root')),
    input(a.replace('if(area','this.x=2;if(area')),
    input(a.replace('if(area','(()=>this.x)();if(area')),
    input(a,b.replace('el, onEnd','el, onEnd, config')),
    input(a,b.replace('let held = null','if(!el)return false;let held = null')),
  ])assert.equal(analyze(item,true).session.compatible,false)
  const collision=b.replace('let held','const __maoeLocalGestureListener = 1; let held')
  assert.throws(()=>analyze(input(a,collision),true),/GESTURE_COLLISION/)
})
const lock='if(el.dataset.locked==="1")return;'
const inert=b.replace('held=e.pointerId',lock+'held=e.pointerId').replace(/\n}$/, '\n  return el;\n}')
test('one read-only down guard and an ignored return of the same target preserve all sites',()=>{
  for(const guard of [lock,'if(el.dataset.flag==="yes"||held!==null){return;}']){
    const data=input(a,inert.replace(lock,guard))
    const {session,...base}=analyze(data,true)
    assert.deepEqual(analyze(data),base)
    assert.equal(session.compatible,true)
    assert.equal(session.hasReturn,true)
    assert.equal(session.returnsTarget,true)
    assert.equal(session.lockReads,1)
    assert.equal(session.unknownTargetUses,0)
    assert.equal(session.restored,true)
  }
})
test('an ignored result does not allow a disposer, wrapper, early return or alias',()=>{
  for(const code of ['return function(){}','return (held=null,el)','return el.cloneNode()',
    'const other=el;return other','if(held)return;return el','return el;held=null']){
    const data=input(a,inert.replace('return el;',code))
    assert.equal(analyze(data,true).session.compatible,false)
  }
  assert.equal(analyze(input(a.replace('put(root','const handler=put(root'),inert),true)
    .session.compatible,false)
})
test('computed, duplicated or non-guard reads cannot become trusted lock markers',()=>{
  for(const guard of [lock+lock,lock.replace('.locked','["locked"]'),
    lock.replace('===','=='),lock.replace('===','='),lock.replace('"1"','held'),
    lock.replace('return;','held=null;'),lock.replace('locked','constructor'),
    'const data=el.dataset;if(data.locked==="1")return;', 'el.dataset.locked="1";']){
    const {session}=analyze(input(a,inert.replace(lock,guard)),true)
    assert.equal(session.compatible,false)
    assert.ok(session.unknownTargetUses>0)
  }
  const move=inert.replace(lock,'').replace('if(held===e.pointerId)',lock+'if(held===e.pointerId)')
  assert.equal(analyze(input(a,move),true).session.compatible,false)
})
test('CLI consumes only stdin and prints no payload on parse failure',()=>{
  const run=(raw,...args)=>spawnSync(process.execPath,[fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),...args],
    {input:raw,encoding:'utf8',timeout:10000,env:{}})
  const good=run(JSON.stringify(input()))
  assert.equal(good.status,0)
  assert.deepEqual(JSON.parse(good.stdout),analyze(input()))
  const session=run(JSON.stringify(input()),'--session-proof')
  assert.equal(session.status,0)
  assert.deepEqual(JSON.parse(session.stdout),analyze(input(),true))
  const badFlag=run(JSON.stringify(input()),'--session-proof','--run')
  assert.equal(badFlag.status,2)
  assert.deepEqual(JSON.parse(badFlag.stdout),{code:'GESTURE_INPUT'})
  for(const text of ['!not-source',Buffer.from([0xff,0xfe]),JSON.stringify(input(a,b,c,'<invalid>'))]){
    const bad=run(text)
    assert.equal(bad.status,2)
    assert.equal(bad.stderr,'')
    assert.match(bad.stdout,/^\{"code":"GESTURE_[A-Z]+"\}\n$/)
  }
})

// A display proof is about lexical connections only. Preserve source trivia
// inside each statement, including the semicolons of both const declarations.
const displayParts={
  registry:'const gallery={};',
  background:'function paintBackdrop(root,src){makeShelf(root);loadPrint(root,src,1)}',
  layer:'function makeShelf(root){return buildPiece(root,1)}',
  position:'function placePrint(root,src,x,y,w=0){buildPiece(root,x);loadPrint(root,src,y)}',
  meter:'function drawCount(root,n,total){buildPiece(root,n);buildPiece(root)}',
  ambience:'function addLight(root){makeShelf(root);makeShelf(root);makeShelf(root)}',
  particles:'function scatter(root){}',
  audio:'const chime={play(){}};',
  finish:'function confirmPage(root){}',
  node:'function buildPiece(root,x,y){return root}',
  image:'function loadPrint(root,src,size=""){return src}',
}
const displayRegistration=`gallery.stage = function(root){
  paintBackdrop(root,root.src);
  makeShelf(root);
  makeShelf(root);
  placePrint(root,root.src,2,3);
  ${Array.from({length:6},(_,i)=>'placePrint(root,root.src,2,3,'+i+');').join('\n  ')}
  drawCount(root,1,3);
  addLight(root);
  put(root,function(box,distance){
    if(area(box,root.rect)>Math.max(distance,0)){
      scatter(root);
      chime.play();
      setTimeout(function(){confirmPage(root)},12);
    }
  })
};`
function displayInput(changes={},extra='',registration=displayRegistration){
  const declarations={...displayParts,...changes}
  const source=['/* 🌱 */(function(){',...Object.values(declarations),extra,
    c,registration,b,'throw Error("SENTINEL_NEVER_EXECUTE")})()'].join('\r\n')
  const display=Object.fromEntries(Object.entries(declarations).map(([k,s])=>[k,sha(s)]))
  return {source,sha256:sha(source),pins:[registration,b,c].map(sha),display}
}
function displayRefusal(data){
  assert.throws(()=>analyze(data,true,true),/GESTURE_/)
}

test('display proof preserves both prior proofs and covers the ten constructor calls',()=>{
  const input=displayInput(),original=structuredClone(input)
  const {display:pinMap,...legacy}=input
  const {display,...prior}=analyze(input,true,true)
  assert.deepEqual(prior,analyze(legacy,true))
  const {session,...root}=prior
  assert.deepEqual(root,analyze(legacy))
  assert.equal(session.compatible,true)
  assert.equal(root.outer,9)
  assert.equal(root.executed,false)
  assert.equal(root.accepted,false)
  assert.match(display.proof,/^[a-f0-9]{64}$/)
  assert.equal(display.blocks,11)
  assert.equal(display.constructors,5)
  assert.equal(display.helpers,2)
  assert.equal(display.entryCalls,12)
  assert.equal(display.calls,10)
  assert.equal(display.closed,true)
  assert.deepEqual(input,original)
  const reordered=Object.fromEntries(Object.entries(pinMap).reverse())
  assert.deepEqual(analyze({...input,display:reordered},true,true).display,display)
  assert.throws(()=>analyze(input,true),/GESTURE_/)
  displayRefusal(legacy)
})

test('display pins bind roles, unique declarations and exact interior bytes',()=>{
  const {display,...base}=displayInput()
  for(const [a,b] of [['background','meter'],['layer','ambience'],['node','image']]){
    displayRefusal({...base,display:{...display,[a]:display[b],[b]:display[a]}})
  }
  const missing={...display}
  delete missing.audio
  for(const invalid of [missing,null,[],{...display,other:sha('extra')},
    {...display,node:display.image},{...display,registry:sha('const gallery={}')}]){
    displayRefusal({...base,display:invalid})
  }
  const annotated=displayInput({layer:displayParts.layer.replace('{','{/* 春 */')})
  displayRefusal({...annotated,display})
  assert.notEqual(analyze(annotated,true,true).display.proof,
    analyze(displayInput(),true,true).display.proof)
})

test('display requires its own empty dispatch table and exact same-body declarations',()=>{
  for(const registry of ['const gallery={stage:null};','const gallery={},other={};']){
    displayRefusal(displayInput({registry}))
  }
  const alt='const secondGallery={};'
  displayRefusal(displayInput({},alt,displayRegistration.replace('gallery.stage','secondGallery.stage')))
  // A digest hit nested in an unrelated function does not pin the active binding.
  const moved=displayInput({node:'function buildPiece(root){return 42}'},
    'function unrelated(){'+displayParts.node+'}')
  moved.display.node=sha(displayParts.node)
  displayRefusal(moved)
})

test('direct calls exclude optional dispatch, aliases, shadowing and substituted edges',()=>{
  for(const layer of [
    'function makeShelf(root){return buildPiece?.(root,1)}',
    'function makeShelf(root){const via=buildPiece;return via(root,1)}',
    'function makeShelf(root){function buildPiece(x){return x}return buildPiece(root,1)}',
    'function makeShelf(root){return loadPrint(root)}',
    'function makeShelf(root,extra){return buildPiece(root)}',
  ])displayRefusal(displayInput({layer}))
  displayRefusal(displayInput({ambience:'function addLight(root){makeShelf(root);makeShelf(root)}'}))
  // Preserve ten calls and both helper totals but change their callers.
  displayRefusal(displayInput({
    layer:'function makeShelf(root){return loadPrint(root,root,1)}',
    position:'function placePrint(root,src,x,y,w=0){buildPiece(root,1);buildPiece(src,2)}',
  }))
})

test('display constructors cannot reach isolated feedback, commits or extra dependencies',()=>{
  const extra='function otherHost(){}'
  for(const ref of ['scatter(root)','chime.play()','confirmPage(root)','otherHost(root)',
    'function nested(){otherHost(root)}']){
    displayRefusal(displayInput({layer:'function makeShelf(root){'+ref+';return buildPiece(root,1)}'},extra))
  }
  displayRefusal(displayInput({},extra,displayRegistration.replace('scatter(root)','otherHost(root)')))
})

test('only the last position argument can allocate a fresh empty options bag',()=>{
  const input=displayInput({position:displayParts.position.replace('w=0','w={/* local */}')})
  assert.equal(analyze(input,true,true).display.closed,true)
  displayRefusal(displayInput({image:displayParts.image.replace('size=""','size={}')}))
  displayRefusal(displayInput({position:displayParts.position.replace('x,y','x={},y')}))
})

test('check defaults and arities even when helper references do not change',()=>{
  for(const value of ['root.x','buildPiece(root,1)','(()=>42)()','[]','{n:1}','{...root}',
    '{__proto__:null}','{[root]:0}','{get x(){return 0}}','{x(){}}','{root}']){
    displayRefusal(displayInput({position:displayParts.position.replace('w=0','w='+value)}))
    displayRefusal(displayInput({image:displayParts.image.replace('size=""','size='+value)}))
  }
  displayRefusal(displayInput({meter:displayParts.meter.replace('root,n);','root);')}))
  displayRefusal(displayInput({},'',displayRegistration.replace('2,3);','2,3,4);')))
  displayRefusal(displayInput({},'',displayRegistration.replace('drawCount(root','drawCount?.(root')))
  displayRefusal(displayInput({},'',displayRegistration.replace('makeShelf(root);','')))
  displayRefusal(displayInput({layer:displayParts.layer.replace('root,1','root,this.x')}))
  displayRefusal(displayInput({layer:displayParts.layer.replace('root,1','root,arguments[0]')}))
})

test('hidden reassignment of a pinned constructor or helper breaks the display proof',()=>{
  for(const write of ['buildPiece=loadPrint','({x:paintBackdrop}=bag)','[loadPrint]=bag',
    'for(makeShelf of bag){}','drawCount ||= loadPrint']){
    displayRefusal(displayInput({},'function later(bag){'+write+'}'))
  }
})

test('nine isolated statements bind to host ports without retaining old helpers or writes',()=>{
  const data=displayInput({
    position:displayParts.position.replace('w=0','w={}'),
    finish:'function confirmPage(){throw Error("Do not start old storage")}',
    image:'function loadPrint(root,src,size=""){return historyImage(root,src,size)}',
  },'function historyImage(){throw Error("Do not load")};gallery.other=()=>0;')
  const before=structuredClone(data)
  const {isolation:iso,...previous}=analyze(data,true,true,true)
  assert.deepEqual(data,before)
  assert.deepEqual(previous,analyze(data,true,true))
  assert.deepEqual({...iso,proof:undefined},{proof:undefined,statements:9,unchanged:7,
    redirected:2,ports:8,listenerSites:4,restored:true,ambientMath:2,clockUses:1,
    portUses:[4,2,1,1,1]})
  assert.match(iso.proof,/^[a-f0-9]{64}$/)
  assert.deepEqual(iso,analyze(data,true,true,true).isolation)
  assert.throws(()=>analyze(data,true,false,true),/GESTURE_INPUT/)
})

test('a preserved listener, prototype slot, hidden clock or shared dispatch cannot leak in',()=>{
  const isolated=(data)=>analyze(data,true,true,true)
  for(const name of ['__proto__','prototype','constructor'])
    assert.throws(()=>isolated(displayInput({},'',displayRegistration.replace('gallery.stage','gallery.'+name))),
      /GESTURE_ISOLATION_REGISTRY/)
  for(const extra of ['let __maoeBind=1;','function __maoeSession(){}','const __maoeDispose=0;'])
    assert.throws(()=>isolated(displayInput({},extra)),/GESTURE_ISOLATION_COLLISION/)
  const bad=displayRegistration.replace('addLight(root);','addLight(root);gallery.other(root);')
  assert.throws(()=>isolated(displayInput({},'',bad)),/GESTURE_ISOLATION_REGISTRY/)
  const shadow=displayRegistration.replace('addLight(root);','addLight(root);{let setTimeout=1;}')
  assert.throws(()=>isolated(displayInput({},'',shadow)),/GESTURE_ISOLATION_CLOCK/)
})

test('isolation CLI emits proof only and never runs the input',()=>{
  const data=displayInput()
  const result=spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--isolation-proof'],
    {input:JSON.stringify(data),encoding:'utf8',timeout:10000,env:{}})
  assert.equal(result.status,0,result.stdout)
  assert.equal(result.stderr,'')
  assert.deepEqual(JSON.parse(result.stdout),analyze(data,true,true,true))
  assert.doesNotMatch(result.stdout,/SENTINEL|function|makeShelf|chime|confirmPage|__maoe/)
})

test('display CLI never echoes source, identifiers or input digests even on refusal',()=>{
  const cli=(data,...args)=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--display-proof',...args],
    {input:JSON.stringify(data),encoding:'utf8',timeout:10000,env:{}})
  const data=displayInput(),good=cli(data)
  assert.equal(good.status,0)
  assert.equal(good.stderr,'')
  assert.deepEqual(JSON.parse(good.stdout),analyze(data,true,true))
  assert.doesNotMatch(good.stdout,/SENTINEL_NEVER_EXECUTE|gallery|chime|makeShelf|buildPiece|loadPrint|confirmPage/)
  for(const digest of [data.sha256,...data.pins,...Object.values(data.display)]){
    assert.equal(good.stdout.includes(digest),false)
  }
  for(const bad of [cli({...data,display:{...data.display,node:'SENTINEL_BAD_PIN'}}),
    cli(data,'--session-proof')]){
    assert.equal(bad.status,2)
    assert.equal(bad.stderr,'')
    assert.match(bad.stdout,/^\{"code":"GESTURE_[A-Z_]+"\}\n$/)
  }
})

const hostRegistration=displayRegistration.replace('function(root){','function(tag,index,settings,root){')
  .replace('},12);','},620);')
const hostInput=(registration=hostRegistration,changes={},extra='')=>displayInput(changes,extra,registration)
const inspectPorts=data=>analyze(data,true,true,true,true)
test('port diagnostics reuse the isolated envelope and preserve all prior proofs',()=>{
  const data=hostInput(hostRegistration,{
    // These statements are pinned, but they are not among the nine selected.
    particles:'function scatter(root){chime.play();confirmPage(root)}',
    audio:'const chime={play(){setTimeout(function(){},1)}};',
  },'function ignored(){scatter();setTimeout(confirmPage,10)}')
  const before=structuredClone(data)
  const {ports,...old}=inspectPorts(data)
  assert.deepEqual(data,before)
  assert.deepEqual(old,analyze(data,true,true,true))
  assert.deepEqual(inspectPorts(data).ports,ports)
  assert.equal(ports.closed,true)
  assert.equal(ports.parameters,4)
  assert.match(ports.proof,/^[0-9a-f]{64}$/)
  assert.notEqual(ports.proof,old.isolation.proof)
  assert.notEqual(ports.proof,inspectPorts(hostInput()).ports.proof)
  assert.throws(()=>analyze(data,true,true,false,true),/GESTURE_INPUT/)
  assert.throws(()=>inspectPorts({...data,display:{...data.display,audio:'0'.repeat(64)}}),
    /GESTURE_DISPLAY_PIN/)
  for(const [index,name] of ['node','image','particles','audio','finish','clock'].entries()){
    const port=ports[name]
    assert.equal(port.uses,index===5?old.isolation.clockUses:old.isolation.portUses[index])
    assert.equal(port.calls,port.uses)
    assert.equal(port.sites.length,port.calls)
    assert.equal(port.closed,true)
    assert.equal(port.truncated,false)
    assert.equal(port.forwarded,0)
    assert.equal(port.computed,0)
    for(const site of port.sites){
      assert.equal(site.arity,site.args.length)
      assert.equal(site.optional,false)
      assert.equal(site.receiver,name==='audio'?'member':'direct')
    }
  }
  assert.deepEqual(ports.node.sites.map(s=>s.arity),[2,2,2,1])
  assert.deepEqual(ports.image.sites.map(s=>s.arity),[3,3])
  assert.equal(ports.audio.methods,1)
  assert.deepEqual(ports.clock.sites,[{receiver:'direct',optional:false,arity:2,
    args:['callback','literal'],firstCallback:true,delay620:true}])
})

test('only free lexical references are counted, and call arguments have fixed syntax labels',()=>{
  const site='scatter("PRIVATE_WORD",tag,root.src,()=>true,function(){},-7,true,null,{},[],index+1);'
  const registration=hostRegistration.replace('scatter(root);',
    '{const scatter=()=>{};scatter(root)}'+site)
    .replace('chime.play();','(chime.play)(index);chime.play();chime.secretSound(root.src);')
  const {ports}=inspectPorts(hostInput(registration))
  assert.equal(ports.closed,true)
  assert.equal(ports.particles.uses,1)
  assert.deepEqual(ports.particles.sites[0].args,['literal','identifier','property','arrow',
    'callback','literal','literal','literal','object','array','binary'])
  assert.equal(ports.audio.methods,2)
  assert.equal(ports.audio.uses,3)
  assert.deepEqual(ports.audio.sites.map(s=>s.arity),[1,0,1])
  assert.doesNotMatch(JSON.stringify(ports),/PRIVATE_WORD|secretSound|scatter|root|chime/)
})

test('computed, optional, detached and forwarded calls stay diagnostic without closing ports',()=>{
  for(const [replacement,computed,forwarded] of [
    ['chime["play"]();',1,0],['chime[tag]();',1,0],
    ['chime?.play();',0,0],['chime.play?.();',0,0],
    ['const via=chime.play;via();',0,1],['const via=chime;via.play();',0,1],
    ['const {play}=chime;play();',0,1],['chime.play.call(root);',0,1],
    ['chime.play.apply(root,[]);',0,1],['chime.play.bind(root)();',0,1],
    ['chime.constructor();',0,1],['chime();',0,0],
  ]){
    const data=hostInput(hostRegistration.replace('chime.play();',replacement))
    const {ports,...old}=inspectPorts(data)
    assert.deepEqual(old,analyze(data,true,true,true))
    assert.equal(ports.closed,false,replacement)
    assert.equal(ports.audio.closed,false,replacement)
    assert.equal(ports.audio.computed,computed,replacement)
    assert.equal(ports.audio.forwarded,forwarded,replacement)
  }
  for(const replacement of ['scatter(...settings);','scatter?.(root);','scatter(root[tag]);',
    'scatter(new tag());','scatter.call(null,root);','const send=scatter;send(root);']){
    const {ports}=inspectPorts(hostInput(hostRegistration.replace('scatter(root);',replacement)))
    assert.equal(ports.closed,false,replacement)
    assert.equal(ports.particles.closed,false,replacement)
  }
})

test('timer shape reports a direct ordinary callback and a literal final delay independently',()=>{
  const full='setTimeout(function(){confirmPage(root)},620);'
  for(const [replacement,first,delay] of [
    [full.replace('620','621'),true,false],
    [full.replace('620','"620"'),true,false],
    [full.replace('620','600+20'),true,false],
    [full.replace('620','root,620'),true,true],
    [full.replace('function()','()=>'),false,true],
    [full.replace('function()','async function()'),false,true],
    ['setTimeout(confirmPage,620);',false,true],
  ]){
    const {ports}=inspectPorts(hostInput(hostRegistration.replace(full,replacement)))
    assert.equal(ports.closed,false)
    assert.equal(ports.clock.closed,false)
    assert.equal(ports.clock.sites[0].firstCallback,first)
    assert.equal(ports.clock.sites[0].delay620,delay)
  }
  const {ports}=inspectPorts(hostInput(hostRegistration.replace(full,
    'const later=setTimeout;later(function(){confirmPage(root)},620);')))
  assert.equal(ports.closed,false)
  assert.equal(ports.clock.calls,0)
  assert.equal(ports.clock.forwarded,1)
  assert.equal(ports.clock.sites.length,0)
})

test('diagnostic size limits never silently close a partial call list',()=>{
  const bulk='scatter('+Array(33).fill('tag').join(',')+');'+'scatter(root);'.repeat(64)
  const {ports}=inspectPorts(hostInput(hostRegistration.replace('scatter(root);',bulk)))
  assert.equal(ports.closed,false)
  assert.equal(ports.particles.calls,65)
  assert.equal(ports.particles.truncated,true)
  assert.equal(ports.particles.sites.length,64)
  assert.equal(ports.particles.sites[0].args.length,32)
  assert.equal(ports.particles.sites[0].arity,33)
})

test('ports CLI only reports syntax, including on ambiguous input, without executing a payload',()=>{
  const cli=(data,...args)=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--ports-proof',...args],
    {input:JSON.stringify(data),encoding:'utf8',timeout:10000,env:{}})
  const data=hostInput(hostRegistration.replace('chime.play();',
    'chime["PRIVATE_SELECTOR"]("PRIVATE_VALUE",123456789);'))
  const result=cli(data)
  assert.equal(result.status,0)
  assert.equal(result.stderr,'')
  const report=JSON.parse(result.stdout)
  assert.deepEqual(report,inspectPorts(data))
  assert.equal(report.ports.closed,false)
  assert.equal(report.executed,false)
  assert.equal(report.accepted,false)
  assert.doesNotMatch(result.stdout,/SENTINEL|PRIVATE_|123456789|scatter|gallery|chime|confirmPage|__maoe/)
  for(const digest of [data.sha256,...data.pins,...Object.values(data.display)])
    assert.equal(result.stdout.includes(digest),false)
  for(const failure of [cli({...data,pins:[]}),cli(data,'--run')]){
    assert.equal(failure.status,2)
    assert.equal(failure.stderr,'')
    assert.match(failure.stdout,/^\{"code":"GESTURE_[A-Z_]+"\}\n$/)
  }
})

const contextInput=(reg,overrides={})=>hostInput(reg,{
  layer:displayParts.layer.replace('buildPiece(root','buildPiece("div"'),
  position:displayParts.position.replace('buildPiece(root','buildPiece("i"'),
  meter:displayParts.meter.replace('buildPiece(root,n)','buildPiece("span",n)')
    .replace('buildPiece(root)','buildPiece("PRIVATE_NODE")'),
  ...overrides
})
const singleRegistration=displayRegistration.replace('},12);','},620);')
  .replace('scatter(root);','const emitter=scatter(root);emitter.PRIVATE_EMIT(root.src,22);')
const inspectContext=data=>analyze(data,true,true,true,true,true)
test('context pins the single lexical parameter, timer, tag buckets and static receivers',()=>{
  const data=contextInput(singleRegistration),prior=inspectPorts(data)
  const {context,...old}=inspectContext(data)
  assert.deepEqual(old,prior)
  assert.equal(old.executed,false)
  assert.equal(old.accepted,false)
  assert.match(context.proof,/^[a-f0-9]{64}$/)
  assert.equal(context.input.single,true)
  assert.equal(context.input.distinct,2)
  assert.equal(context.input.reads,10)
  assert.equal(context.input.nestedReads,2)
  assert.equal(context.input.aliases,0)
  assert.deepEqual(context.completion,{delay620:true,inside:true,sameParameter:true})
  assert.deepEqual(context.tags,{div:1,span:1,i:1,b:0,em:0,other:1})
  assert.deepEqual(context.particles.arities,[2])
  assert.equal(context.particles.direct,true)
  assert.deepEqual(context.audio.arities,[0])
  assert.equal(context.audio.direct,true)
  assert.throws(()=>analyze(data,true,true,true,false,true),/GESTURE_INPUT/)
})
test('context cannot infer handoff from aliases, shadowing, extra calls or wrong frame',()=>{
  for(const [replace,inside] of [
    ['const x=root;confirmPage(x)',true],
    ['{let root={};confirmPage(root)}',true],
    ['confirmPage(root.src)',true],
    ['confirmPage(root,root)',true],
    ['function later(){confirmPage(root)}later()',false],
    ['confirmPage(root);confirmPage(root)',false],
    ['root={};confirmPage(root)',true],
  ]){
    const reg=singleRegistration.replace('confirmPage(root)',replace)
    const {context}=inspectContext(contextInput(reg))
    assert.equal(context.completion.inside,inside,replace)
    assert.equal(context.completion.sameParameter,false,replace)
    if(replace.startsWith('const'))assert.equal(context.input.aliases,1)
  }
  for(const reg of [singleRegistration.replace('620','621'),singleRegistration.replace(
    'scatter(root);','scatter(root);setTimeout(function(){},620);')]){
    assert.equal(inspectContext(contextInput(reg)).context.completion.delay620,false)
  }
  const multi=inspectContext(contextInput(hostRegistration)).context
  assert.equal(multi.input.single,false)
  assert.equal(multi.completion.sameParameter,false)
})
test('particle receivers count direct method calls, without inferring aliases or computed paths',()=>{
  const base=displayRegistration.replace('},12);','},620);')
  for(const [body,ok] of [
    ['scatter(root).emit(1,2);',true],
    ['let p=scatter(root);p.fire(1,2);',false],
    ['const p=scatter(root);p["hidden"](1,2);',false],
    ['const p=scatter(root);let x=p;x.fire(1,2);',false],
    ['const p=scatter(root);p.fire(...root.items);',false],
    ['const p=scatter(root);p.fire?.(1,2);',false],
    ['const p=scatter(root);{const p={};p.fire(1,2)}',false],
  ]){
    const reg=base.replace('scatter(root);',body)
    const {particles}=inspectContext(contextInput(reg)).context
    assert.equal(particles.direct,ok,body)
    assert.deepEqual(particles.arities,ok?[2]:[])
  }
})
test('context CLI discloses neither names nor values, never runs statements or accepts other flags',()=>{
  const data=contextInput(singleRegistration)
  const cli=(value,...args)=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--context-proof',...args],
    {input:JSON.stringify(value),encoding:'utf8',timeout:10000,env:{}})
  const result=cli(data)
  assert.equal(result.status,0)
  assert.equal(result.stderr,'')
  assert.deepEqual(JSON.parse(result.stdout),inspectContext(data))
  assert.doesNotMatch(result.stdout,/SENTINEL|PRIVATE_|emitter|scatter|gallery|chime|confirmPage|__maoe/)
  for(const failure of [cli({...data,source:data.source+' '}),cli(data,'--run')]){
    assert.equal(failure.status,2)
    assert.equal(failure.stderr,'')
    assert.match(failure.stdout,/^\{"code":"GESTURE_[A-Z_]+"\}\n$/)
  }
})

// Insert a second, inert registration beside the built-in synthetic collection.
const held=`sampleTable.PRIVATE_HOLD=function(ctx){
  backdrop(ctx.stage,"PRIVATE_IMAGE");
  layer(ctx.stage);
  position(ctx.stage,"piece",1,2);
  meter(ctx.stage,0,4);
  light(ctx.stage);
  makePulse(ctx.stage);
  sound.miss();
  element("div");
  const img=picture(ctx.stage,"item",1);
  const tick=setInterval(function(){img.src=ctx.frames[0]},260);
  clearInterval(tick);
  setTimeout(function(){complete(ctx)},700);
  PRIVATE_ENV(PRIVATE_OUTER,987654321);
};`
function heldInput(statement=held,region=statement){
  const original=fixtureInput()
  original.source=original.source.replace('throw "DISCARDED_START"',
    ()=>'const PRIVATE_OUTER=0;\n'+region+'\nthrow "DISCARDED_START"')
  original.sha256=sha(original.source)
  const r=inspectContext(original)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof)
  return {original,proofs,hold:sha(statement)}
}
test('hold proof binds the original declaration identities without changing collection output',()=>{
  const data=heldInput(),before=structuredClone(data)
  const prior=inspectContext(data.original)
  const r=analyzeHold(data)
  assert.equal(r.status,'static')
  assert.equal(r.executed,false)
  assert.equal(r.accepted,false)
  assert.equal(r.original,14)
  assert.deepEqual(r.known,Array(11).fill(1))
  assert.deepEqual(r.external,{bindings:1,uses:1})
  assert.deepEqual(r.environment,{names:4,uses:4,other:1})
  assert.equal(r.unknown,0)
  assert.deepEqual(r.timers,{interval:1,timeout:1,clearInterval:1,clearTimeout:0,
    interval260:1,timeout260:0,timeout700:1,inline:2,unknown:0})
  assert.deepEqual(r.finish,{calls:1,sameContext:1,inside700:1,unknown:0})
  assert.deepEqual(r.source,{writes:1,metadata:0,computed:0,other:0,
    receivers:{identifier:1},values:{computed:1}})
  assert.match(r.proof,/^[a-f0-9]{64}$/)
  assert.deepEqual(analyzeHold(data),r)
  assert.deepEqual(data,before)
  assert.deepEqual(inspectContext(data.original),prior)
  const base=heldInput(held,held+'\n/*extra*/')
  assert.notEqual(analyzeHold(base).proof,r.proof)
  assert.equal(linkCollection(data.original,data.proofs),linkCollection(base.original,base.proofs))
  assert.doesNotMatch(linkCollection(data.original,data.proofs),/PRIVATE_|987654321/)
})
test('hold rejects changed or ambiguous ranges, mismatched history and registration substitution',()=>{
  const data=heldInput()
  for(const k of data.proofs.keys()){
    const altered=structuredClone(data)
    altered.proofs[k]='0'.repeat(64)
    assert.throws(()=>analyzeHold(altered),/GESTURE_HISTORY/)
  }
  for(const invalid of [
    {...data,hold:sha(held.slice(0,-1))},{...data,hold:data.original.pins[0]},
    {...data,other:1},{...data,proofs:data.proofs.slice(1)},
    {...data,original:{...data.original,source:data.original.source+' '}},
    heldInput(held,held+held),heldInput(held,'{ const sampleTable={};'+held+'}'),
    heldInput(held,'function unrelated(){'+held+'}'),
    heldInput(held,held+'sampleTable.PRIVATE_HOLD=function(d){};'),
    heldInput(held,held+'(sampleTable).PRIVATE_HOLD=function(d){};'),
    heldInput(held,held+'sampleTable["PRIVATE_HOLD"]=null;'),
    ...['sampleTable.collect','sampleTable.constructor','sampleTable["PRIVATE_HOLD"]',
      'sound.PRIVATE_HOLD'].map(s=>heldInput(held.replace('sampleTable.PRIVATE_HOLD',s))),
    ...['function()','function(a,b)','function named(ctx)','async function(ctx)',
      'function(ctx=1)','function(...ctx)','function({ctx})','ctx=>'].map(s=>
      heldInput(held.replace('function(ctx)',s))),
  ])assert.throws(()=>analyzeHold(invalid),/GESTURE_/)
})
test('hold separates shadowed references, unknown shapes, nested callbacks and metadata writes',()=>{
  const alternate=`sampleTable.other=function(ctx){
    const setInterval=()=>1;
    setInterval(()=>{},260);
    function alias(complete){complete(ctx)}
    const another=complete;
    const wait=setTimeout;
    wait(function(){complete(ctx)},700);
    setTimeout(function(){function late(){complete(ctx)}},700);
    clearTimeout(x);
    setTimeout?.(job,987654321);
    ctx.el.dataset.src="PRIVATE_METADATA";
    ctx.el["src"]=other;
    ctx.el.src+=1;
    ctx.el.src=external();
  };`
  const r=analyzeHold(heldInput(alternate))
  assert.equal(r.timers.interval,0)
  assert.equal(r.timers.unknown,2)
  assert.equal(r.timers.timeout700,1)
  assert.equal(r.timers.clearTimeout,1)
  assert.deepEqual(r.finish,{calls:2,sameContext:2,inside700:0,unknown:1})
  assert.deepEqual(r.source,{writes:1,metadata:1,computed:1,other:1,
    receivers:{property:1},values:{call:1}})
  for(const replacement of ['{const ctx={};complete(ctx)}','ctx={};complete(ctx)','complete({...ctx})']){
    const report=analyzeHold(heldInput(held.replace('complete(ctx)',replacement)))
    assert.equal(report.finish.sameContext,0)
    assert.equal(report.finish.inside700,0)
  }
})
test('hold CLI returns anonymous counters only and no derivative scripts or input digests',()=>{
  const d=heldInput()
  const cli=(value,...args)=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--hold-proof',...args],
    {input:JSON.stringify(value),encoding:'utf8',timeout:10000,env:{}})
  const ok=cli(d)
  assert.equal(ok.status,0)
  assert.equal(ok.stderr,'')
  assert.deepEqual(JSON.parse(ok.stdout),analyzeHold(d))
  assert.doesNotMatch(ok.stdout,/PRIVATE_|DISCARDED_|sampleTable|987654321|__maoe|complete|ctx|frames/)
  for(const pin of [d.hold,...d.proofs,d.original.sha256,...d.original.pins,...Object.values(d.original.display)])
    assert.equal(ok.stdout.includes(pin),false)
  for(const bad of [cli({...d,hold:'PRIVATE_HOLD'}),cli(d,'--run')]){
    assert.equal(bad.status,2)
    assert.equal(bad.stderr,'')
    assert.match(bad.stdout,/^\{"code":"GESTURE_[A-Z_]+"\}\n$/)
  }
})

const switched=`sampleTable.hold=function(ctx){
  const options=ctx.sheet;
  let slot=null;
  let page=1;
  let timer=null;
  if(options.wrapper){
    const mount=element("div");
    slot=picture(options.wrapper.start,"","");
    mount.appendChild(slot);
  }
  function paint(){
    if(options.art&&slot)slot.src="./tiles/"+options.art[page-1];
    if(options.filters&&slot){
      slot.style.transition="none";
      slot.style.filter=options.filters[page-1];
    }
  }
  function tick(){
    if(page>=4)return;
    page+=1;
    paint();
    if(page===4)setTimeout(()=>{complete(ctx)},700);
  }
  function start(){timer=setInterval(function(){tick()},260)}
  function pause(){clearInterval(timer);timer=null}
  paint();
};`
function switchingInput(body=switched){
  const d=heldInput(body)
  return {...d,history:analyzeHold(d).proof}
}
// A derived proof is intentionally a static operation even for the fixture.
function isolatedInput(s=switched){
  const d=switchingInput(s)
  return {...d,sources:analyzeHoldSources(d).proof}
}
test('hold isolation binds only the verified frame expression and original timer slots',()=>{
  const d=isolatedInput(),before=structuredClone(d)
  const r=gestureTools.analyzeHoldIsolation(d)
  assert.equal(r.status,'static')
  assert.deepEqual([r.executed,r.accepted,r.restored],[false,false,true])
  assert.deepEqual([r.statements,r.unchanged,r.redirected,r.ports],[7,6,1,9])
  assert.deepEqual(r.uses,[5,3,0,0,1,1,1,1,1])
  assert.deepEqual(d,before)
  assert.deepEqual(gestureTools.analyzeHoldIsolation(d),r)
  assert.match(r.proof,/^[a-f0-9]{64}$/)
  assert.throws(()=>gestureTools.analyzeHoldIsolation({...d,sources:'0'.repeat(64)}),/GESTURE_HOLD_SOURCES/)
  assert.throws(()=>gestureTools.analyzeHoldIsolation({...d,run:true}),/GESTURE_INPUT/)
  const other=isolatedInput(switched.replace('./tiles/','./other/'))
  assert.notEqual(gestureTools.analyzeHoldIsolation(other).proof,r.proof)
  assert.throws(()=>gestureTools.analyzeHoldIsolation({...other,sources:d.sources}),/GESTURE_HOLD_SOURCES/)
})
test('internal hold link returns exactly the proven text and the three checked data paths',()=>{
  for(const [script,ctxKey,frameKey,initial] of [
    [switched,'sheet','art',['wrapper','start']],
    [switched.replace('ctx.sheet','ctx.section').replaceAll('options.art','options.frames')
      .replaceAll('options.wrapper','options.box').replace('box.start','box.src'),
    'section','frames',['box','src']]
  ]){
    const data=isolatedInput(script),before=structuredClone(data)
    const {proof,...stats}=gestureTools.analyzeHoldIsolation(data)
    const {text,...paths}=linkHold(data,proof)
    assert.deepEqual(paths,{ctxKey,frameKey,initial})
    assert.match(text,/^function __maoePress\(/)
    assert.ok(text.includes(script.replace('slot.src="./tiles/"+options.'+frameKey+'[page-1]',
      '__maoeFrame(slot,options.'+frameKey+',page-1)')))
    assert.doesNotMatch(text,/DISCARDED_|PRIVATE_|__maoeMount|sampleTable\.collect|\.\/tiles|slot\.src/)
    assert.equal(sha(JSON.stringify(['hold-isolation',1,data.sources,sha(text),stats])),proof)
    assert.deepEqual(data,before)
    assert.deepEqual(gestureTools.analyzeHoldIsolation(data),{...stats,proof})
  }
})
test('internal hold link requires every proof, rejects substitutions and cannot take a request sink',()=>{
  const d=isolatedInput(),proof=gestureTools.analyzeHoldIsolation(d).proof
  const other=isolatedInput(switched.replace('./tiles/','./other/'))
  const wrong='0'.repeat(64),sink={}
  for(const i of d.proofs.keys()){
    const changed=structuredClone(d)
    changed.proofs[i]=wrong
    assert.throws(()=>linkHold(changed,proof),/GESTURE_HISTORY/)
  }
  assert.throws(()=>linkHold({...d,hold:wrong},proof),/GESTURE_HOLD_PIN/)
  assert.throws(()=>linkHold({...d,history:wrong},proof),/GESTURE_HOLD_HISTORY/)
  assert.throws(()=>linkHold({...d,sources:wrong},proof),/GESTURE_HOLD_SOURCES/)
  assert.throws(()=>linkHold(d,wrong),/GESTURE_HOLD_ISOLATION/)
  assert.throws(()=>linkHold(other,proof),/GESTURE_HOLD_ISOLATION/)
  assert.throws(()=>linkHold({...d,original:{...d.original,source:d.original.source+' '}},proof),
    /GESTURE_SOURCE/)
  for(const args of [[d],[d,undefined],[d,{}],[d,''],[d,proof,sink],[{...d,sink},proof]]){
    assert.throws(()=>linkHold(...args),/GESTURE_INPUT/)
  }
  assert.throws(()=>gestureTools.analyzeHoldIsolation({...d,isolation:proof}),/GESTURE_INPUT/)
  assert.throws(()=>gestureTools.analyzeHoldIsolation(d,proof),/GESTURE_INPUT/)
  assert.deepEqual(sink,{})
})
test('unbound imports, aliases, extra URL writes and frame port capture cannot hide in the hold',()=>{
  for(const extra of [
    'const __maoeFrame=()=>{};',
    'function later(setInterval){}',
    'const alias=picture;',
    'const value=element.call(null,"div");',
    'slot.style.backgroundImage="url(elsewhere)";',
    'const t=globalThis["set"+"Interval"];',
    'const value=PRIVATE_OUTER;',
    'const key=options.source;const f=options[key];',
    'const s=options.src="new";',
    'const x=eval("1+1");',
  ]){
    const s=switched.replace('function tick(){',()=>extra+'\n  function tick(){')
    assert.throws(()=>gestureTools.analyzeHoldIsolation(isolatedInput(s)),/GESTURE_/,extra)
  }
})
test('hold isolation CLI emits only anonymous statistics and one new proof',()=>{
  const d=isolatedInput()
  const cli=(v,option='--hold-isolation')=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),option],
    {input:JSON.stringify(v),encoding:'utf8'})
  const ok=cli(d)
  assert.equal(ok.status,0,ok.stdout)
  assert.equal(ok.stderr,'')
  assert.deepEqual(JSON.parse(ok.stdout),gestureTools.analyzeHoldIsolation(d))
  assert.doesNotMatch(ok.stdout,/PRIVATE|slot|complete\(|__maoe|picture|wrapper|\.\/tiles|sampleTable/)
  for(const pin of [...d.proofs,d.sources,d.hold,d.history,d.original.sha256])assert(!ok.stdout.includes(pin))
  const failed=cli({...d,sources:'0'.repeat(64)})
  assert.equal(failed.status,2)
  assert.equal(failed.stderr,'')
  assert.deepEqual(JSON.parse(failed.stdout),{code:'GESTURE_HOLD_SOURCES'})
  const isolation=JSON.parse(ok.stdout).proof
  for(const denied of [cli({...d,isolation}),cli({...d,sink:{}}),cli(d,'--link-hold')]){
    assert.equal(denied.status,2)
    assert.equal(denied.stderr,'')
    assert.deepEqual(JSON.parse(denied.stdout),{code:'GESTURE_INPUT'})
  }
})
test('hold isolation reconnects the five host roles and only classified ambient uses',()=>{
  const full=switched.replace('wrapper.start','wrapper.src')
    .replace('function tick(){',`
    const container=ctx.stage;
    const box=element("div");
    backdrop(container,options);
    layer(container);layer(container);
    position(container,"test",1,2,3);meter(container,0,4);light(container);
    const flag=element("div");element("div");element("div");
    picture(options.test?options.detail.src:"other","","");
    makePulse(container);
    sound.hit();sound.miss();sound.hit(1);sound.miss(0);
    box.style.background=options.decor.shades[0];
    box.style.background=options.decor.shades[page-1];
    flag.style.opacity=String(page/4);
    Array.prototype.forEach.call(box.children,function(a,b){a.value=b});
    const count=Math.random()+Math.random()+Math.random()+Math.random()+Math.random();
    function tick(){`)
  const r=gestureTools.analyzeHoldIsolation(isolatedInput(full))
  assert.deepEqual(r.uses,[9,4,1,4,1,1,1,1,1])
  assert.deepEqual(r.ambient,[5,1,1])
  assert.deepEqual([r.reads,r.indices],[2,3])
  for(const [a,b] of [
    ['String(page/4)','Number(page/4)'],['Math.random()','Math.random(3)'],
    ['Math.random()','Math.cos()'],['box.children','box.other'],
    ['shades[page-1]','shades[page+1]'],['box.style.background','box.style.filter'],
    ['options.detail.src','ctx.detail.src'],['sound.hit()','sound.hit.call(box)'],
    ['makePulse(container)','const leaked=makePulse'],
  ])assert.throws(()=>gestureTools.analyzeHoldIsolation(isolatedInput(full.replace(a,b))),/GESTURE_/,b)
})
test('hold sources bind both uses of the image to the same local and pin prior evidence',()=>{
  const d=switchingInput(),before=structuredClone(d)
  const {proof,...stats}=analyzeHoldSources(d)
  assert.equal(stats.status,'static')
  assert.equal(stats.executed,false)
  assert.equal(stats.accepted,false)
  assert.deepEqual(stats.image,{helpers:1,appends:1,writes:1,guards:1,indexBase:1})
  assert.deepEqual(stats.timers,{interval260:1,clearSame:1,timeout700:1,complete:1})
  assert.equal(proof,sha(JSON.stringify(['hold-sources',1,d.history,stats])))
  assert.deepEqual(d,before)
  assert.equal(analyzeHold(heldInput(switched)).proof,d.history)
  assert.throws(()=>analyzeHoldSources({...d,history:'0'.repeat(64)}),/GESTURE_HOLD_HISTORY/)
  assert.throws(()=>analyzeHoldSources({...d,proofs:d.proofs.toReversed()}),/GESTURE_HISTORY/)
  assert.throws(()=>analyzeHoldSources({...d,extra:1}),/GESTURE_INPUT/)
  assert.throws(()=>analyzeHold(d),/GESTURE_INPUT/)
})
test('hold sources reject switched receivers, unbound image origins and index changes',()=>{
  for(const [from,to] of [
    ['const options=ctx.sheet','const options=ctx["sheet"]'],
    ['const options=ctx.sheet','const options=ctx?.sheet'],
    ['let slot=null','let slot=ctx.slot'],
    ['slot=picture','slot=element'],
    ['slot=picture','const picture=element;slot=picture'],
    ['options.wrapper.start','ctx.wrapper.start'],
    ['mount.appendChild(slot)','mount.appendChild(ctx.slot)'],
    ['mount.appendChild(slot)','options.appendChild(slot)'],
    ['mount.appendChild(slot)','mount.appendChild(slot);const leak=ctx&&slot'],
    ['mount.appendChild(slot)','mount.appendChild(slot);mount.setAttribute("src","")'],
    ['mount.appendChild(slot)','mount.appendChild(slot);slot=null'],
    ['mount.appendChild(slot)','mount.appendChild(slot);const alias=slot'],
    ['if(options.art','const slot={};if(options.art'],
    ['if(options.art','if(options.other'],
    ['slot.src=','slot["src"]='],
    ['"./tiles/"+','"./tiles/"-'],
    ['"./tiles/"','"../tiles/"'],
    ['"./tiles/"','"//cdn.net/"'],
    ['"./tiles/"','"./a/b/"'],
    ['"./tiles/"','ctx.where'],
    ['page-1','page-0'],
    ['page-1','page--'],
    ['page=1','page=0'],
    ['page+=1','page+=2'],
    ['page+=1','++page'],
    ['options.art[','options.art?.['],
    ['function paint(){','function paint(){let page=1;'],
  ]){
    const alt=switched.replace(from,to)
    assert.notEqual(alt,switched)
    const d=switchingInput(alt)
    assert.throws(()=>analyzeHoldSources(d),/GESTURE_HOLD_/,to)
  }
})
test('hold sources disallow mixed handles, untracked timers and redirected completion',()=>{
  for(const [from,to] of [
    ['clearInterval(timer)','clearInterval(page)'],
    ['let timer=null','let timer=0'],
    ['clearInterval(timer)','let timer;clearInterval(timer)'],
    ['timer=setInterval','const setInterval=()=>0;timer=setInterval'],
    ['timer=setInterval','setInterval'],
    ['timer=null}','timer=page}'],
    ['260','261'],['700','699'],
    ['complete(ctx)','complete(ctx.sheet)'],
    ['complete(ctx)','function extra(){complete(ctx)}'],
    ['complete(ctx)','complete(ctx);complete(ctx)'],
    ['timer=null}','timer=null;setTimeout(tick,700)}'],
    ['function start(){','function start(){ctx.setInterval(tick,260);'],
    ['function start(){','function start(){ctx["setTimeout"](tick,700);'],
    ['function start(){','function start(){const another=timer;'],
  ]){
    const alt=switched.replace(from,to)
    assert.notEqual(alt,switched)
    const d=switchingInput(alt)
    assert.throws(()=>analyzeHoldSources(d),/GESTURE_HOLD_/,to)
  }
})
test('hold sources CLI never returns field names, paths, code or old hashes',()=>{
  const d=switchingInput()
  const cli=arg=>spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--hold-sources'],
    {input:JSON.stringify(arg),encoding:'utf8',timeout:10000,env:{}})
  const valid=cli(d),invalid=cli({...d,history:'x'.repeat(64)})
  assert.equal(valid.status,0)
  assert.equal(valid.stderr,'')
  assert.deepEqual(JSON.parse(valid.stdout),analyzeHoldSources(d))
  assert.doesNotMatch(valid.stdout,/sampleTable|options|wrapper|tiles|slot|art|src|ctx|sheet|DISCARDED/)
  for(const pin of [d.history,d.hold,...d.proofs])assert(!valid.stdout.includes(pin))
  assert.equal(invalid.status,2)
  assert.equal(invalid.stderr,'')
  assert.match(invalid.stdout,/^\{"code":"GESTURE_[A-Z_]+"\}\n$/)
})

test('the zero-argument fixture alone assembles a reversible synthetic mount',async()=>{
  const input=fixtureInput()
  const {report,script}=await syntheticMount()
  assert.deepEqual(report,inspectContext(input))
  assert.deepEqual(report.context.input,{parameters:1,single:true,uses:3,reads:2,distinct:2,
    nested:1,nestedReads:0,aliases:0,computed:0,writes:0,forwarded:1,other:0})
  assert.deepEqual(report.context.tags,{div:3,span:0,i:1,b:0,em:0,other:0})
  assert.deepEqual(report.context.particles.arities,[3])
  assert.deepEqual(report.context.audio.arities,[0,0])
  assert.equal(report.context.audio.methods,2)
  assert.equal(report.context.completion.sameParameter,true)
  assert.equal(report.session.capture,1)
  assert.equal(report.session.lockReads,1)
  assert.equal(report.isolation.unchanged,7)
  assert.equal(report.isolation.redirected,2)
  assert.doesNotMatch(script,/DISCARDED_|addEventListener/)
  assert.match(script,/function __maoeMount\(/)
  assert.equal((script.match(/__maoeLocalGestureListener\(/g)??[]).length,4)
  await assert.rejects(syntheticMount(input),/GESTURE_FIXTURE/)
  await assert.rejects(syntheticMount(undefined),/GESTURE_FIXTURE/)
  const sink={}
  const normal=analyze(input,true,true,true,true,true,sink)
  assert.deepEqual(sink,{})
  assert.deepEqual(normal,report)
  assert.doesNotMatch(JSON.stringify(normal),/__maoeMount|DISCARDED_|sampleTable/)
  const cli=spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-gesture.mjs',import.meta.url)),'--synthetic-mount'],
    {input:JSON.stringify(input),encoding:'utf8',timeout:10000,env:{}})
  assert.equal(cli.status,2)
  assert.deepEqual(JSON.parse(cli.stdout),{code:'GESTURE_INPUT'})
})

test('synthetic piece factories wire the original overlap and delayed completion, without DOM',async()=>{
  const {script}=await syntheticMount()
  const mount=runInNewContext(script+'\n__maoeMount',{},
    {timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  const sessions=[],cleanups=[],jobs=[],scene={stage:{},plan:{background:'sky'}}
  let misses=0,hits=0,pulses=0,completed=0
  const element=()=>({append(){},style:{},dataset:{}})
  const image=(node,key)=>{
    if(key==='goal')node.getBoundingClientRect=()=>({top:150,bottom:270,left:400,right:560})
  }
  // Exercise the receiver of a measured pair here. Genuine event, capture
  // and cleanup assertions live in the browser test.
  function session(node,install,submit,own){
    const listeners=new Map()
    assert.equal(own,true)
    install((type,fn)=>listeners.set(type,fn),()=>assert.fail('unexpected transfer'))
    assert.equal(listeners.size,4)
    assert.equal(listeners.get('pointercancel'),listeners.get('pointerup'))
    sessions.push({node,submit})
    return ()=>listeners.clear()
  }
  const register=mount(element,image,()=>({flash(el,n,dist){
    assert.equal(el.dataset.locked,'yes');assert.equal(n,++pulses);assert.equal(dist,42)
  }}),{miss(){misses++},hit(){hits++}},ctx=>{assert.equal(ctx,scene);completed++},
  (fn,ms)=>{assert.equal(ms,620);jobs.push(fn)},session,fn=>cleanups.push(fn))
  register(scene)
  assert.equal(sessions.length,3)
  assert.equal(cleanups.length,3)
  const at=left=>({left,right:left+100,top:160,bottom:260,width:100,height:100})
  sessions[0].submit(at(316),42)
  assert.equal(misses,1)
  assert.equal(hits,0)
  for(const {submit} of sessions){assert.equal(jobs.length,0);submit(at(317),42)}
  assert.deepEqual([pulses,hits,jobs.length,completed],[3,3,1,0])
  jobs[0]()
  assert.equal(completed,1)
  cleanups.forEach(fn=>fn())
})
