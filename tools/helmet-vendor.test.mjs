import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'
import {inventory} from './helmet-vendor.mjs'

const hash=t=>createHash('sha256').update(t).digest('hex')
const file=(key,text)=>[key,hash(text),text]
function pkg(name,files,extra={}){
  const manifest=JSON.stringify({name,version:'2.1.0',...extra})
  return [name,'2.1.0',[file('package.json',manifest),...Object.entries(files).map(v=>file(...v))]]
}
function sample(){
  return [['stage','side/leaf'],[
    pkg('stage',{
      'index.js':'import item from "left";export * from "side/leaf";throw Error("never")',
    }),
    pkg('left',{
      'index.js':'if(process.env.NODE_ENV==="production")module.exports=require("./prod.cjs");else module.exports=require("./dev.js")',
      'prod.cjs':'module.exports=require("./index.js")',
      'dev.js':'module.exports=42',
    }),
    pkg('side',{'esm/item.mjs':'export const demo=5','native.js':'this will never parse'},
      {exports:{'./leaf':{browser:'./esm/item.mjs',default:'./native.js'}}}),
  ]]
}
const run=data=>inventory(JSON.stringify(data))
const load='require("@demo/check")'
const wrapped='try { install('+load+'.default) } catch {}'
const peer={
  peerDependencies:{'@demo/check':'*'},
  peerDependenciesMeta:{'@demo/check':{optional:true}},
}
const rawPeer=(source=wrapped,meta=peer,more=[])=>JSON.stringify([['stage'],[
  pkg('stage',{'index.js':source},meta),...more,
]])
const fallbackOf=raw=>inventory(raw,false,true).fallback
const command=raw=>spawnSync(process.execPath,[
  fileURLToPath(new URL('./helmet-vendor.mjs',import.meta.url)),'--fallback',
],{input:raw,encoding:'utf8',timeout:10000})
test('fallback extends only the proof, preserving the missing edge and exit code',()=>{
  const raw=rawPeer(),original=inventory(raw)
  const {fallback,fallbackProof,...prior}=inventory(raw,false,true)
  assert.deepEqual(prior,original)
  assert.equal(original.stats.unresolved,1)
  assert.deepEqual(original.issues,{VENDOR_PACKAGE:1})
  assert.deepEqual(fallback,{version:1,others:0,sites:[{
    owner:0,file:1,site:0,optional:true,wildcard:true,conflict:false,
    directOnly:true,guard:'DEFAULT_ARG',candidate:true,
  }]})
  assert.equal(fallbackProof,hash(JSON.stringify([prior.proof,fallback])))
  assert.doesNotMatch(JSON.stringify(fallback),/demo|install|index\.js|stage|check/)
  assert.ok(!prior.runnable&&!prior.executed&&!prior.accepted)
  const cli=command(raw)
  assert.equal(cli.status,2,cli.stderr)
  assert.deepEqual(JSON.parse(cli.stdout),{...prior,fallback,fallbackProof})
})
test('no fallback for resolved graphs, diagnostic proof covers even unused input bytes',()=>{
  const raw=JSON.stringify(sample()),cli=command(raw)
  assert.equal(cli.status,0,cli.stderr)
  const {fallback,fallbackProof,...prior}=JSON.parse(cli.stdout)
  assert.deepEqual(prior,inventory(raw))
  assert.deepEqual(fallback,{version:1,others:0,sites:[]})
  assert.equal(fallbackProof,inventory(raw,false,true).fallbackProof)
  const changed=sample()
  changed[1][0][2].push(file('unused.js','throw Error("unreachable")'))
  assert.notEqual(fallbackProof,inventory(JSON.stringify(changed),false,true).fallbackProof)
})
test('only direct top-level loads in a single statement with an empty catch qualify',()=>{
  for(const [body,guard] of [[load,'DIRECT'],['install('+load+')','ARG']]){
    const {sites:[s]}=fallbackOf(rawPeer('try{'+body+'} catch(e){}'))
    assert.deepEqual([s.guard,s.candidate],[guard,true])
  }
  for(const src of [
    load,'try {} catch { '+load+' }',wrapped+' finally {}',wrapped.slice(0,-2)+'{throw Error()}',
    'try {'+load+'} catch({a}){}','try {other();'+load+'}catch{}',
    'try {queue(()=>'+load+')}catch{}','try {function nested(){'+load+'}}catch{}',
    'try {install('+load+'["default"])}catch{}','try {install?.('+load+')}catch{}',
    'try {install(...'+load+')}catch{}','function nested(){'+wrapped+'}',
    'try {}finally{'+load+'}', 'try {install('+load+',extra)}catch{}',
    'try {if (flag) '+load+'}catch{}', 'try {install('+load+'.other)}catch{}',
  ])assert.equal(fallbackOf(rawPeer(src)).sites[0].candidate,false,src)
})
test('reject loader shadowing, aliases, dynamic scope and conflicting metadata',()=>{
  for(const src of [
    'const require=someFn;'+wrapped,wrapped+';var require',
    'const {a:require}=obj;'+wrapped,'import {x as require} from "stage";'+wrapped,
    'function require(){};'+wrapped,'const alias=require;'+wrapped,
    'require=other;'+wrapped,'eval(s);'+wrapped,'with(obj){};'+wrapped,
    'function nested(require){'+wrapped+'}',
  ]){
    const {sites:[s]}=fallbackOf(rawPeer(src))
    assert.deepEqual([s.directOnly,s.candidate],[false,false],src)
  }
  for(const extra of [
    {peerDependencies:{}},{peerDependencies:{'@demo/check':'^1'}},{peerDependenciesMeta:{}},
    {peerDependenciesMeta:{'@demo/check':{optional:'true'}}},
    {peerDependenciesMeta:{'@demo/check':{optional:false}}},
    {dependencies:{'@demo/check':'*'}},{optionalDependencies:{'@demo/check':'*'}},
    {dependencies:[]},
  ])assert.equal(fallbackOf(rawPeer(wrapped,{...peer,...extra})).sites[0].candidate,false)
  const sub=wrapped.replace('demo/check','demo/check/deep')
  assert.equal(fallbackOf(rawPeer(sub)).sites[0].candidate,false)
})
test('classify each missing peer site independently, bound output and preserve other refusals',()=>{
  const mixed=fallbackOf(rawPeer(wrapped+';'+load+';import "@demo/check";require(variable);require("node:fs")'))
  assert.deepEqual(mixed.sites.map(x=>x.candidate).sort(),[false,true])
  assert.equal(new Set(mixed.sites.map(x=>x.site)).size,2)
  assert.equal(mixed.others,3)
  const many=fallbackOf(rawPeer(wrapped.repeat(50)))
  assert.deepEqual([many.sites.length,many.others],[32,18])
  const ignored=fallbackOf(rawPeer('require?.("@demo/check");require(variable);import("@demo/check")'))
  assert.deepEqual(ignored,{version:1,others:3,sites:[]})
  for(const [meta,n] of [[{main:'missing.js'},1],[{exports:null},1],[{},0]]){
    const raw=rawPeer(wrapped,peer,[pkg('@demo/check',{'index.js':'throw Error("never")'},meta)])
    assert.deepEqual(fallbackOf(raw),{version:1,others:n,sites:[]})
    assert.equal(inventory(raw).stats.unresolved,n)
  }
  const bad=JSON.parse(rawPeer())
  bad[1][0][2][1][1]='0'.repeat(64)
  assert.equal(inventory(JSON.stringify(bad),false,true).code,'VENDOR_HASH')
})
test('handwritten synthetic loader keeps the local predicate on a synchronous miss',()=>{
  // No source text from inventory is executed here.
  const local=()=>false,external=()=>true
  function exercise(require){
    let predicate=local,installs=0
    function install(next){installs++;predicate=next}
    try { install(require('@demo/check').default) } catch {}
    return [predicate,installs]
  }
  assert.deepEqual(exercise(()=>{throw Error('missing')}),[local,0])
  assert.deepEqual(exercise(()=>({default:external})),[external,1])
})
test('optional issues return bound positions and declaration classes, never names',()=>{
  const raw=JSON.stringify([['stage','omitted'],[pkg('stage',
    {'index.js':'import "@extra/x/start";require(inp)'},
    {peerDependencies:{'@extra/x':'^1.0'}})]])
  const prior=inventory(raw)
  const {trace,traceProof,...view}=inventory(raw,true)
  assert.deepEqual(view,prior)
  assert.equal(trace.others,1)
  assert.equal(traceProof,hash(JSON.stringify([prior.proof,trace])))
  assert.equal(trace.locations[0].root,1)
  assert.deepEqual(trace.locations[1],{owner:0,file:1,root:-1,code:'VENDOR_PACKAGE',
    kind:'import',ref:hash('@extra/x/start'),pkg:hash('@extra/x'),flags:[false,true,false,false]})
  assert.doesNotMatch(JSON.stringify(trace),/extra|start|omitted|index\.js/)
})
test('location list is bounded even for repeated missing edges',()=>{
  const raw=JSON.stringify([['stage'],[pkg('stage',{'index.js':'require("missing");'.repeat(50)})]])
  const {trace}=inventory(raw,true)
  assert.equal(trace.locations.length,32)
  assert.equal(trace.others,18)
})
test('inventory follows static import, re-export and both CommonJS branches once per file',()=>{
  const r=run(sample())
  assert.equal(r.status,'static')
  assert.deepEqual([r.stats.roots,r.stats.reached,r.stats.reachedPackages],[2,5,3])
  assert.deepEqual([r.stats.esm,r.stats.commonjs,r.stats.productionTests,r.stats.resolved],[2,3,1,7])
  assert.equal(r.stats.unresolved,0)
  assert.ok(!r.runnable&&!r.executed&&!r.accepted)
  assert.equal(run(sample()).proof,r.proof)
  assert.doesNotMatch(JSON.stringify(r),/item\.mjs|never|stage|native\.js/)
})
test('proof changes on a different root or a pinned but unused file',()=>{
  const a=sample(),b=sample(),p=run(a).proof
  b[0].pop()
  assert.notEqual(run(b).proof,p)
  a[1][1][2].push(file('more.js','throw Error("stop")'))
  assert.notEqual(run(a).proof,p)
})
test('nonliteral and missing imports are counted without exposing strings',()=>{
  const data=[['stage'],[pkg('stage',{'index.js':
    'import(foo);require(bar);import("not-present");require("node:path");new Worker(x);eval("stop")'})]]
  const r=run(data)
  assert.equal(r.stats.unresolved,4)
  assert.equal(r.stats.dynamic,2)
  assert.equal(r.stats.workers,1)
  assert.equal(r.stats.evaluationSites,1)
  assert.doesNotMatch(JSON.stringify(r),/not-present|node:path|stop/)
})
test('seals bind every byte, metadata and input path including unused modules',()=>{
  for(const change of [
    d=>d[1][0][2][0][1]='0'.repeat(64),
    d=>d[1][0][2][1][2]+=' ',
    d=>d[1][0][2].push(file('../bad.js','')),
    d=>d[1][0][2].push(file('INDEX.JS','')),
    d=>d[1][0][2].push(file('more.js','\0')),
    d=>d[1][0][2][0]=file('package.json','{"name":"x","name":"stage","version":"2.1.0"}'),
    d=>d[1][0][2][0]=file('package.json','{"name":"stage","version":"2.1.0","__proto__":{}}'),
    d=>d[1][0][1]='2.1.1',
    d=>d[1].push(d[1][0]),
    d=>d[1][0][2][1]=file('index.js','export x ...'),
    d=>d[0].push(d[0][0]),
  ]){
    const d=sample()
    change(d)
    const r=run(d)
    assert.equal(r.status,'blocked',String(change))
    assert.match(r.code,/^VENDOR_[A-Z_]+$/)
    assert.ok(!r.accepted&&!r.executed&&!r.runnable)
  }
})
