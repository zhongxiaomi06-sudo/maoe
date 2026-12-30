// The parser sees fixture strings only. No fixtures are imported or evaluated.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'
import {shape} from './helmet-decoder-shape.mjs'

const tree=(s,type='module')=>parse(s,{sourceType:type,ecmaVersion:'latest'})
function inspect(source,type){
  const root=tree(source,type),before=JSON.stringify(root),r=shape(root)
  assert.equal(JSON.stringify(root),before)
  assert.deepEqual(shape(root),r)
  const values=obj=>{
    for(const value of Object.values(obj)){
      if(typeof value==='boolean')continue
      if(value&&typeof value==='object'){values(value);continue}
      assert.ok(Number.isSafeInteger(value)&&value>=0)
    }
  }
  values(r)
  assert.doesNotMatch(JSON.stringify(r),/PRIVATE|DO_NOT_EXECUTE|\.js|https?:|AGFzbQ/)
  assert.equal(r.workerPolicy.keepBlocked,true)
  assert.equal(r.workerPolicy.loadWithoutWorkerProven,false)
  return r
}

test('program, nested immediately invoked closures and later branches are distinct',()=>{
  const r=inspect([
    'throw Error("DO_NOT_EXECUTE");',
    'new Worker("PRIVATE.js");',
    '(function(){',
    '  if(false) new self["Worker"]("");',
    '  (()=>{new Worker(""); new WebAssembly.Module(null)})();',
    '  function later(){',
    '    new Worker(URL["createObjectURL"](new Blob([])));',
    '    const a=new globalThis.WebAssembly.Instance(null);',
    '    Worker("");',
    '    (()=>new Worker(""))()',
    '  }',
    '  return later;',
    '})();',
  ].join('\n'))
  const w=r.worker
  assert.deepEqual([w.top,w.immediate,w.nested,w.directIife,w.underIife],[1,2,3,3,5])
  assert.deepEqual([w.owners,w.declarations,w.expressions,w.arrows],[4,2,1,2])
  assert.deepEqual([w.calls,w.constructs,w.depthMin,w.depthMax,w.conditional],[1,5,0,3,1])
  assert.ok(w.scopeMax>w.depthMax)
  assert.deepEqual([r.wasm.immediate,r.wasm.nested,r.blob.nested,r.objectUrl.nested],[1,1,1,1])
  const p=r.workerPolicy
  assert.deepEqual([p.loadCandidates,p.withBlob,p.withObjectUrl,p.withWasm],[3,1,1,2])
  assert.equal(p.otherReferences,0)
})

test('a factory argument can run synchronously even without a direct load candidate',()=>{
  const r=inspect([
    '(function(root,factory){',
    ' if(typeof module==="object")module.exports=factory();else root.PRIVATE=factory();',
    '})(this,function(){',
    ' const cache={},input="PRIVATE";',
    ' const module1=WebAssembly["instantiate"](input);',
    ' new globalThis.Worker("");',
    ' function helper(){return cache}',
    ' return {later(){helper();new self.SharedWorker("");return input}}',
    '})',
  ].join('\n'),'script')
  assert.deepEqual([r.worker.inlineFactory,r.worker.nested,r.worker.directIife],[1,1,0])
  assert.deepEqual([r.wasm.calls,r.wasm.inlineFactory,r.sharedWorker.nested],[1,1,1])
  assert.equal(r.workerPolicy.loadCandidates,0)
  assert.equal(r.functions.inlineFactories,1)
  assert.equal(r.commonjs.moduleExports,1)
  assert.equal(r.commonjs.calls,1)
  assert.deepEqual(r.captures,{references:3,bindings:3,closures:2,functionReferences:1,programReferences:0})
})

test('lexical shadows, destructuring, scoped writes and untracked dynamic names',()=>{
  const r=inspect([
    'const PRIVATE=1;',
    'function f({Worker},self){',
    '  new Worker("");new self.Worker("");',
    '  const cb=()=>PRIVATE;',
    '  {new Worker("");let Worker;}',
    '  self.x=2; window.y=1; let window; cb();',
    '}',
    'globalThis.PRIVATE=1;self["PRIVATE"]++;this.x=2;PRIVATE=0;',
    '({x:missing}=obj);',
    'const alias=Worker;new alias("");const other=globalThis.Worker;',
    'new self[key]("");',
    'if(typeof SharedWorker!=="undefined") new SharedWorker("");',
    'const decoy={Worker:1,WebAssembly:0,Blob:0};',
    '/* new Worker() */',
  ].join('\n'),'script')
  assert.equal(r.worker.shadowed,3)
  assert.equal(r.sharedWorker.shadowed,0)
  assert.deepEqual(r.globals,{hostWrites:2,unboundWrites:1,topThisWrites:1})
  assert.equal(r.captures.programReferences,1)
  const p=r.workerPolicy
  assert.deepEqual([p.mentions,p.otherReferences,p.dynamicAccess,p.otherConstructors],[7,3,1,2])
})

test('default exports, assignments and optional host calls are counted by form',()=>{
  const r=inspect([
    'module["exports"]={default:PRIVATE};',
    'module.exports.default=PRIVATE;',
    'exports["default"]=function(){};',
    'exports.named=1;',
    'Object.defineProperty(module.exports,"default",{value:1});',
    'new globalThis["Blob"]([]); self.URL.createObjectURL(1);',
    'self.WebAssembly?.instantiateStreaming(null);(0,Worker)();',
  ].join('\n'))
  assert.deepEqual(r.commonjs,{moduleExports:1,moduleDefault:1,exportsDefault:1,named:1,
    functions:1,identifiers:1,objects:1,defaultInObject:1,calls:0,other:0,definedDefault:1})
  assert.deepEqual([r.wasm.conditional,r.blob.top,r.objectUrl.top,r.worker.calls],[1,1,1,1])
})

test('long strings and maximal literal + trees are summarized without payload text',()=>{
  const half='x'.repeat(2048),big='AGFzbQ'+'!'.repeat(4090)
  const r=inspect([
    'const p="'+half+'"+"'+half+'"+"x";',
    'const a="'+big+'";',
    'const b=`'+big+'`;',
    'const c=`'+big+'${PRIVATE}`;',
    'const mixed="a"+PRIVATE+"'+half+'"+"'+half+'";',
    'const small="one"+"two"; const sum=1+2;',
  ].join('\n'))
  assert.deepEqual(r.strings,{threshold:4096,longLiterals:2,longChunks:1,longest:4096,
    concatenations:2,longConcatenations:1,mixed:1,longMixed:1})
})

test('no positive runtime inference, including zero visible calls, generators or aliases',()=>{
  const r=inspect('const w=globalThis.Worker;function go(){return new w("")}go()')
  assert.deepEqual([r.worker.constructs,r.workerPolicy.mentions,r.workerPolicy.otherReferences],[0,1,1])
  const g=inspect('(function*(){new Worker("")})()')
  assert.deepEqual([g.worker.immediate,g.worker.nested],[0,1])
  for(const bad of [null,{},'PRIVATE.js','new Worker()',tree('x').body[0]])
    assert.throws(()=>shape(bad),/DECODER_TREE/)
  assert.throws(()=>shape(tree('x'),'PRIVATE.js'),/DECODER_TREE/)
})

test('direct uses of worker-owning functions are separate from exposed methods or aliases',()=>{
  const r=inspect([
    'const api=(function(){',
    '  boot();',
    '  function boot(){new Worker("");new Worker("")}',
    '  function later(){new Worker(""); boot()}',
    '  const pool=()=>new SharedWorker("");',
    '  const alias=later; alias();',
    '  {const boot=()=>0;boot()}',
    '  return {later,pool,other:boot,indirect(){new Worker("")}}',
    '})();',
  ].join('\n'))
  const p=r.workerPolicy
  assert.equal(p.loadCandidates,0)
  assert.equal(p.loadOwnerCalls,1)
  assert.equal(p.nestedOwnerCalls,1)
  assert.equal(p.ownerPropertyValues,4)
  assert.equal(p.otherOwnerReferences,1)
})
