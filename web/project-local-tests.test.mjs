// Synthetic bytes only. No registration, remote repository or provider.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {localModule,observeLocalOnce,verifyLocal} from './project-local-tests.mjs'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'

const isolated={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE].every(path=>existsSync(path))}
const typed={skip:isolated.skip||!existsSync(TYPESCRIPT)}
const id=['card','123','ext'].join('_')
const js='src/math.js',suite='src/math.test.mjs'
const imports="import test from 'node:test';import assert from 'node:assert/strict';"
const code='export const twice=n=>n*2'
const checks=imports+"import {twice} from './math.js';test('PRIVATE_CASE',()=>assert.equal(twice(3),6))"
const files=(extra={})=>new Map(Object.entries({[js]:code,[suite]:checks,...extra})
  .map(([path,text])=>[path,Buffer.from(text)]))
const selection={modules:[js],tests:[suite]}

test('029 single diagnostic separates mixed, runtime, syntax and skipped cases without exposing text',typed,async()=>{
  const file='src/metric.ts'
  const source='export function measure(value: number): void {\nif (value < 0) throw new RangeError("PRIVATE_VALUE")\n}'
  const pre=imports+"import {measure} from './metric.ts';"
  const run=extra=>observeLocalOnce({id,files:files({[file]:source,[suite]:pre+extra}),
    selection:{modules:[file],tests:[suite]}})
  const red="test('PRIVATE_CASE',()=>{measure(3);assert.equal(1,2)})"
  const broken="test('PRIVATE_THROW',()=>measure(-1))"
  assert.deepEqual(await run(red),{kind:'observation',tests:1,failures:1})
  for(const [text,reason] of [
    [red+';'+broken,'PROBE_MIXED'],[broken,'PROBE_RUNTIME'],
    [red+'}','PROBE_TEST_SYNTAX'],
    ["test.skip('PRIVATE_SKIP',()=>measure(1))",'PROBE_INCOMPLETE'],
  ])assert.deepEqual(await run(text),{kind:'blocked',reason})
})

test('host aliases and real module paths share one adapter-aware gate',()=>{
  for(const ext of ['js','mjs','mts','ts','cjs'])assert.equal(localModule(id,'src/math.'+ext),true)
  for(const path of [null,42,'../escaped.js','src/.env','src/other.json','src/types.d.ts',suite,
    'scripts/verify.js','src/scripts/verify.js','src/private.js','src/app.config.ts','outside.mjs'])
    assert.equal(localModule(id,path),false)
  assert.equal(localModule('bad/id',js),false)
  assert.equal(localModule('demo','outside.mjs'),true)
})

function outcome(result,ok){
  assert.equal(result.ok,ok,JSON.stringify(result))
  assert.deepEqual(Object.keys(result).sort(),['modules','ok','report','tests'])
  assert.doesNotMatch(JSON.stringify(result),/PRIVATE_CASE|marker|twice|NodeError|src\/|\.mjs|\.js|TS2322|stack/)
  if(!ok){
    assert.equal(result.tests,0)
    assert.equal(result.modules,0)
  }
}

test('plain ESM .js needs no package file and inherits no host environment',isolated,async()=>{
  const key='MAOE_SYNTHETIC_PRIVATE_MARKER'
  const previous=process.env[key]
  process.env[key]='marker'
  try{
    const data=files({
      [suite]:checks+";test('marker',()=>assert.equal(process.env.MAOE_SYNTHETIC_PRIVATE_MARKER,undefined))",
      'package.json':'{"type":"commonjs","scripts":{"postinstall":"never"}}',
      'src/omitted.mjs':'throw Error("marker")',
      'src/.env':'marker',
    })
    const original=Buffer.from(data.get(js))
    const result=await verifyLocal({id,files:data,selection})
    outcome(result,true)
    assert.equal(result.modules,1)
    assert.equal(result.tests,2)
    assert.deepEqual(data.get(js),original)
  }finally{
    if(previous===undefined)delete process.env[key]
    else process.env[key]=previous
  }
})

test('a present but unlisted relative module or JSON is unavailable until explicitly selected',isolated,async()=>{
  const helper='src/helper.cjs',json='src/routes.json'
  const data=files({
    [js]:"import value from './helper.cjs';export const twice=n=>n*value",
    [helper]:"module.exports=require('./routes.json').value",
    [json]:'{"value":2}',
  })
  for(const support of [[],[helper],[helper,json]]){
    const result=await verifyLocal({id,files:data,selection:{...selection,support}})
    outcome(result,support.length===2)
  }
})

test('missing module coverage, empty assertions and runtime errors expose no raw output',isolated,async()=>{
  const second='src/other.mjs'
  const extra=files({[second]:'export const other=1'})
  const missing=await verifyLocal({id,files:extra,selection:{...selection,modules:[js,second]}})
  outcome(missing,false)
  assert.match(missing.report,/断言/)
  for(const body of ["()=>twice(2)","()=>assert.fail('marker')","()=>{throw Error('marker')}"]){
    const data=files({[suite]:imports+"import {twice} from './math.js';test('PRIVATE_CASE',"+body+")"})
    outcome(await verifyLocal({id,files:data,selection}),false)
  }
})

test('only a type-correct selected TS module can pass even when runtime values match',typed,async()=>{
  const path='src/math.ts'
  for(const kind of ['string','number']){
    const data=files({[suite]:checks.replace('math.js','math.ts'),
      [path]:'export const twice=(n:number):'+kind+'=>n*2'})
    const result=await verifyLocal({id,files:data,selection:{...selection,modules:[path]}})
    outcome(result,kind==='number')
    if(kind==='string')assert.match(result.report,/类型检查/)
  }
})

test('no role can claim scripts, sensitive paths, aliases, unregistered bytes or implicit tests',async()=>{
  const data=files({
    'src/scripts/postinstall.js':code,'scripts/verify.test.mjs':checks,'tests/root.test.mjs':checks,
    'src/credentials.js':code,'src/app.config.ts':code,'src/over.tsx':code,'src/empty.json':'{}',
    'src/notes.js':"const apiKey='marker'",'src/binary.mjs':Buffer.from([255]),'src/MATH.js':code,
  })
  for(const change of [
    {modules:[]},{tests:[]},{tests:['tests/root.test.mjs']},{tests:[js]},{modules:[suite]},
    {tests:['scripts/verify.test.mjs']},{support:['src/scripts/postinstall.js']},
    {modules:['src/credentials.js']},{support:['src/notes.js']},{support:['src/app.config.ts']},
    {modules:['src/over.tsx']},{modules:['src/empty.json']},{support:['src/binary.mjs']},
    {modules:[js,'src/MATH.js']},{support:[suite]},{support:[js]},{support:['src/absent.mjs']},
    {support:['../outside.mjs']},{support:['/absolute.mjs']},{tests:['src/*.test.mjs']},
    {args:['--unsafe']},{tests:Array(64).fill(suite)},
  ]){
    const result=await verifyLocal({id,files:data,selection:{...selection,...change}})
    outcome(result,false)
    assert.match(result.report,/授权范围/)
  }
  outcome(await verifyLocal({id:'demo',files:data,selection:{...selection,support:['src/scripts/postinstall.js']}}),false)
  outcome(await verifyLocal({id,files:data,selection,signal:AbortSignal.abort()}),false)
})
