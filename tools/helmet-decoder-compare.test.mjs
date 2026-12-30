// All inputs are synthetic strings. The child receives no paths or project data.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

const cli=fileURLToPath(new URL('./helmet-decoder-compare.mjs',import.meta.url))
const pin=source=>({source,sha256:createHash('sha256').update(source,'utf8').digest('hex')})
const request=(a,b=a)=>({reference:pin(a),candidate:pin(b)})
function invoke(value,code,args=[]){
  const input=typeof value==='string'||Buffer.isBuffer(value)?value:JSON.stringify(value)
  const p=spawnSync(process.execPath,['--max-old-space-size=384',cli,...args],{
    input,encoding:'utf8',timeout:12000,maxBuffer:65536,
    env:{HOME:'/dev/null',PATH:'/opt/homebrew/bin:/usr/bin:/bin',TMPDIR:process.env.TMPDIR},
  })
  assert.ifError(p.error)
  assert.equal(p.stderr,'')
  assert.equal(p.status,code?2:0,p.stdout)
  assert.doesNotMatch(p.stdout,/NEVER_RUN|PRIVATE_MARK|\.mjs|https?:|"source"|stack/)
  const result=JSON.parse(p.stdout)
  if(code){assert.deepEqual(result,{code:'DECODER_COMPARE_'+code});return}
  const {status,sha256,version,executed,decoded,accepted,runnable,diagnosticSha256,loopsSha256,...facts}=result
  if(args.includes('--bindings')||args.includes('--loops')){
    assert.equal(diagnosticSha256,createHash('sha256').update(
      JSON.stringify(['decoder-bindings-v1',sha256,facts.diagnostic])).digest('hex'))
  }else assert.equal(diagnosticSha256,undefined)
  if(args.includes('--loops')){
    assert.equal(loopsSha256,createHash('sha256').update(
      JSON.stringify(['decoder-loops-v1',sha256,diagnosticSha256,facts.loops])).digest('hex'))
  }else{
    assert.equal(loopsSha256,undefined)
    assert.equal(facts.loops,undefined)
  }
  assert.deepEqual([status,version,executed,decoded,accepted,runnable],['static',1,false,false,false,false])
  assert.match(sha256,/^[a-f0-9]{64}$/)
  function counts(x){
    if(typeof x==='boolean')return
    if(x&&typeof x==='object')return Object.values(x).forEach(counts)
    assert.ok(Number.isSafeInteger(x)&&x>=0)
  }
  counts(facts)
  return result
}
const compare=(a,b)=>invoke(request(a,b))
const detailed=(a,b)=>invoke(request(a,b),null,['--bindings'])
const loops=(a,b)=>invoke(request(a,b),null,['--loops'])

test('two for-counter splits explain twenty positions, including nine unrenamed uses',()=>{
  const first='function f(){for(var i=0;i<5;i++)use(i,i);'
  const second='function g(){for(var j=0;j<7;j++)use(j);'
  const ref=first+'for(var i=1;i<5;i++)use(i,i)}'+second+'for(var j=0;j<3;j++)use(j,j,j++)}'
  const candidate=first+'for(var a=1;a<5;a++)use(a,a)}'+second+'for(var b=0;b<3;b++)use(b,b,b++)}'
  const {loops:r,loopsSha256,...prior}=loops(ref,candidate)
  assert.deepEqual(prior,detailed(ref,candidate))
  assert.deepEqual([prior.changes.tokens,prior.changes.bindings,prior.diagnostic.covered],[11,20,20])
  assert.ok(r.loopSplitsOnly&&!r.truncated)
  assert.deepEqual(r.groups,[
    {declarations:2,reads:6,writes:0,updates:2,changed:5,unchanged:5},
    {declarations:2,reads:5,writes:0,updates:3,changed:6,unchanged:4},
  ])
  assert.equal(loops(ref,candidate).loopsSha256,loopsSha256)
  assert.notEqual(loops(ref,candidate+'/*PRIVATE_MARK*/').loopsSha256,loopsSha256)
  assert.equal(loops(candidate,ref).loops.loopSplitsOnly,false)
})

test('loop evidence excludes non-loop partitions, partial splits and unrelated differences',()=>{
  const prefix='function f(){for(var i=0;i<4;i++)use(i);'
  const a=prefix+'for(var i=2;i<5;i++)use(i);}'
  const b=prefix+'for(var j=2;j<5;j++)use(j);}'
  for(const [ref,other] of [
    [a,a],[a,b.replace('i<4','j<4').replace('j<5','i<5')],
    [a,b.replace('j<5','j<6')],[a,b.replace('use(j)','other(j)')],
    [a+'function g(a){return a}',b+'function g(x){return x}'],
    [prefix+'var i=1;return i}',prefix+'var j=1;return j}'],
    [a.slice(0,-1)+'for(var i=3;i<7;i++)use(i)}',b.slice(0,-1)+'for(var j=3;j<7;j++)use(j)}'],
    [a.replace('i=2','i=i'),b.replace('j=2','j=j')],
    [a.replace('i<5','(()=>i)()<5'),b.replace('j<5','(()=>j)()<5')],
    [a.replace('i=2','i=2,k=1'),b.replace('j=2','j=2,k=1')],
    [a.replace('use(i);}', 'use({i});}'),b.replace('use(j);}', 'use({j});}')],
    [a.slice(0,-1)+'return i}',b.slice(0,-1)+'return j}'],
    [a.replace('i<5','i<5&&f()'),b],
  ])assert.equal(loops(ref,other).loops.loopSplitsOnly,false,other)
  invoke(request(a,b),'INPUT',['--loops','--bindings'])
  invoke(request(a,b),'INPUT',['--loops','PRIVATE_MARK'])
  invoke({...request(a,b),candidate:{source:b,sha256:'0'.repeat(64)}},'HASH',['--loops'])
})

test('loop summaries are bounded, even when a later group is inconsistent',()=>{
  const many=name=>Array.from({length:33},(_,i)=>
    'function f'+i+'(){for(var x=0;x<2;x++)x=1;for(var '+name+'=0;'+name+'<3;'+name+'++){}}'
  ).join('')
  const a=many('x'),b=many('y')
  const {loops:r,diagnostic:d}=loops(a,b)
  assert.deepEqual([r.loopSplitsOnly,r.truncated,r.groups.length,d.splits,d.writes],[true,true,32,33,33])
  assert.equal(r.groups[0].writes,1)
  assert.equal(loops(a,b.replace(/y\+\+\)\{\}\}$/,'x++){}}')).loops.loopSplitsOnly,false)
})

test('unresolved shorthand, deferred class field and destructuring writes stay unproven',()=>{
  const code=(name,body)=>'function f(){for(var i=0;i<4;i++)use(i);'+
    'for(var '+name+'=2;'+name+'<5;'+name+'++){'+body+'}}'
  const pairs=[
    ['use({i})','use({i})'],
    ['class C{value=i}','class C{value=j}'],
    ['for([i] of items){}','for([j] of items){}'],
    ['eval("i")','eval("i")'],
  ]
  assert.deepEqual(pairs.map(([a,b])=>loops(code('i',a),code('j',b)).loops.loopSplitsOnly),
    pairs.map(()=>false))
})

test('var partition distinguishes the same eleven changes and counts unchanged binding slots',()=>{
  const ref='function f(){var i=1;use(i,i,i,i,i,i,i,i);var i=2;return [i,i,i,i,i,i,i,i,i,i]}'
  const split='function f(){var i=1;use(i,i,i,i,i,i,i,i);var j=2;return [j,j,j,j,j,j,j,j,j,j]}'
  const cross='function f(){var i=1;use(j,i,i,i,i,i,i,i);var j=2;return [i,j,j,j,j,j,j,j,j,j]}'
  const old=compare(ref,split)
  const {diagnostic:d,diagnosticSha256,...v1}=detailed(ref,split)
  assert.deepEqual(v1,old)
  const other=detailed(ref,cross)
  assert.deepEqual(other.changes,old.changes)
  assert.deepEqual([old.changes.tokens,old.changes.bindings,old.changes.roles],[11,20,20])
  assert.deepEqual([d.splits,d.changed.gained,d.unchanged.gained,d.reads,d.covered],[1,11,9,18,20])
  assert.ok(d.regionBound&&!old.localsOnly)
  assert.ok(other.diagnostic.interleaved&&!other.diagnostic.regionBound)
  assert.equal(other.diagnostic.crossReads,2)
  assert.notEqual(other.diagnosticSha256,diagnosticSha256)
  assert.equal(detailed(split,ref).diagnostic.merges,1)
})

test('var partition rejects ambiguous uses, exposing cross-region writes and updates',()=>{
  const a='function f(){var i=1;i++;var i=2;i=3;return i}'
  const b='function f(){var i=1;j++;var j=2;i=3;return j}'
  const d=detailed(a,b).diagnostic
  assert.deepEqual([d.crossWrites,d.crossUpdates,d.interleaved],[1,1,true])
  for(const s of ['var i=1;var i=i;return i','var i=1;let g=()=>i;var i=2;return i',
    'var i=1;if(x)var i=2;return i','var i=1;var i=2;return {i}',
    'var i=1;var i=2;eval("i")','var i=1;var i;return i']){
    const source='function f(){'+s+'}',pos=source.lastIndexOf('var i')
    const other=source.slice(0,pos)+source.slice(pos).replaceAll('i','j')
    const row=detailed(source,other).diagnostic
    assert.ok(row.undetermined&&!row.regionBound,s)
  }
  const loops='function f(){for(var i=0;i<3;i++){}for(var i=0;i<4;i++){}}'
  const next=loops.replace('i=0;i<4;i','j=0;j<4;j')
  assert.ok(detailed(loops,next).diagnostic.regionBound)
})

test('proof checks bytes in order, with differences in whitespace and comments separated',()=>{
  const original='throw Error("NEVER_RUN");',withNotes=' // PRIVATE_MARK\nthrow  Error("NEVER_RUN");'
  const exact=compare(original,original)
  assert.ok(exact.sameBytes&&!exact.triviaOnly&&!exact.localsOnly)
  const next=compare(original,withNotes)
  assert.ok(next.triviaOnly&&!next.sameBytes&&!next.localsOnly)
  assert.equal(next.candidate.comments,1)
  assert.notEqual(next.sha256,exact.sha256)
  assert.notEqual(next.sha256,compare(withNotes,original).sha256)
  assert.deepEqual(next,compare(original,withNotes))
})

test('synthetic wrapper counts changed function scopes and preserves captured references',()=>{
  function wrapper(arg,left,right){
    return '(function(){const '+arg+'=1;return {'+
      'first:function('+left+'){return '+left+'+'+arg+'},'+
      'second:function('+right+'){const fixed='+right+';return fixed+'+arg+'}'+
      '}})();'
  }
  const row=compare(wrapper('base','x','y'),wrapper('base','a','b'))
  assert.ok(row.localsOnly&&row.sameShape&&!row.triviaOnly)
  assert.equal(row.changes.local,4)
  assert.equal(row.localFunctions,2)
  assert.equal(row.changes.bindings,0)
  assert.ok(row.reference.resolved&&row.candidate.resolved)
  const closed=compare(wrapper('base','x','y'),wrapper('other','x','y'))
  assert.ok(closed.localsOnly)
  assert.equal(closed.changes.local,3)
})

test('property, export, shorthand, labels and globals cannot turn into local renames',()=>{
  for(const [fragment,kind] of [
    ['return a.value','property'],['return {value:a}','property'],
    ['return {value}','shorthand'],['value:while (a) break value','label'],
    ['return value(a)','external'],['return "value"','literal'],
    ['return a["value"]','literal'],
  ]){
    const s='function run(a){'+fragment+'}'
    const row=compare(s,s.replaceAll('value','other'))
    assert.ok(!row.localsOnly&&!row.triviaOnly&&row.changes[kind]>0,fragment)
  }
  for(const s of [
    'export function value(a){return a}',
    'const value=1; export {value}',
    'import {value} from "mock"; value()',
    'function f(value){return {value}}',
    'function f(value){return {value:value}}',
    'function f(value){return "value"+value}',
    'function f(value){return eval("1")+value}',
    'function f(value){return value.value}',
    'function f({value}){return value}',
  ])assert.equal(compare(s,s.replaceAll('value','other')).localsOnly,false,s)
})

test('slot changes, capture and shadowing stay distinct from spellings',()=>{
  const a='function f(x,y){return x}'
  const changed=compare(a,'function f(y,x){return x}')
  assert.ok(changed.changes.bindings>0&&!changed.localsOnly)
  for(const [left,right] of [
    ['function f(x){return g=>x+g}','function f(x){return x=>x+x}'],
    ['function f(x){return g=>g}','function f(x){return x=>x}'],
    ['function f(x){return g=>x}','function f(y){return g=>x}'],
    ['function f(x){{let a=1;return a}}','function f(x){{let x=1;return x}}'],
    ['function f(x){return a}','function f(a){return a}'],
  ])assert.equal(compare(left,right).localsOnly,false,right)
})

test('operators, branches, grammar and inserted statements are not trivia',()=>{
  const asi=compare('function f(x){return x;}','function f(x){return\nx;}')
  assert.ok(!asi.sameShape&&!asi.localsOnly&&!asi.triviaOnly&&asi.sameLength)
  assert.equal(asi.changes.tokens,0)
  const op=compare('function f(x){return x+1}','function f(y){return y-1}')
  assert.ok(op.changes.operator&&!op.localsOnly)
  const flow=compare('function f(x){return x}','function f(y){throw y}')
  assert.ok(flow.changes.control&&!flow.localsOnly)
  const added=compare('function f(x){return x}','function f(x){x();return x}')
  assert.ok(!added.sameLength&&!added.sameShape&&!added.localsOnly&&added.changes.unpaired)
})

test('input cannot substitute a path, malformed envelope, missing binding or duplicate field',()=>{
  const good=request('function f(){}'),raw=JSON.stringify(good)
  for(const bad of [null,{},[],{...good,extra:0},{reference:good.reference},
    {...good,candidate:{...good.candidate,name:'extra'}},
    raw.replace('"source":','"sour\\u0063e":"PRIVATE_MARK","source":'),
    raw.replace('"reference":','"reference":null,"reference":'),
    request('../PRIVATE_MARK.mjs'),request('file:///mock/path.mjs'),request('C:\\mock\\x.js'),
    request('  '),request('\udfff'),Buffer.from([0xff,0xfe]),
  ])invoke(bad,'INPUT')
  invoke(good,'INPUT',['--load'])
  invoke({...good,candidate:{...good.candidate,sha256:'0'.repeat(64)}},'HASH')
  invoke(request('function {'),'SYNTAX')
  invoke(request('/*'+'界'.repeat(88000)+'*/f()'),'LIMIT')
  invoke(request('f();'.repeat(14000)),'LIMIT')
})
