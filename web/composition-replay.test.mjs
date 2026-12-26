// In-memory synthetic orders. The existing runner uses disposable directories
// and the real restricted Node process. No service, model or project required.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {replayBlocks} from './composition-replay.mjs'
import {NODE,SANDBOX} from './project-semantic.mjs'

const isolated={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE].every(path=>existsSync(path))}
const id=['card','123','ext'].join('_')
const order='a'.repeat(64),source='src/add.mjs',path='src/maoe.test.mjs'
const target='src/index.js',twin='opencard/src/index.js'
const good='export const increment=n=>n+1',wrong='export const increment=n=>n-1'
const testSource=[
  "import {increment} from './add.mjs'",
  "import test from 'node:test'",
  "import assert from 'node:assert/strict'",
  "test('PRIVATE_FIRST',()=>assert.equal(typeof increment,'function'))",
  "test('PRIVATE_SECOND',()=>assert.equal(increment(1000),1001,'PRIVATE_VALUES'))",
].join('\n')

function fixture(before=wrong,after=good){
  return {id,blocks:[{order,source,targets:[target]}],
    original:new Map([[target,Buffer.from(before)]]),candidate:new Map([[target,Buffer.from(after)]]),
    selected:new Map([[order,{frame:'b'.repeat(64),run:{approval:order,spec:{project:id,files:[source],tests:[path]}},
      files:{[source]:good,[path]:testSource}}]])}
}
function privateReceipt(result){
  for(const row of result.rows){
    for(const result of [row.before,row.after]){
      assert.deepEqual(Object.keys(result).sort(),
        result.kind==='assertion'?['failures','kind','ok','tests']:['kind','ok','tests'])
      const text=JSON.stringify({...result,failures:result.failures?.map(({summary,...rest})=>rest)})
      assert.doesNotMatch(text,/PRIVATE|increment|1001|1000|999|maoe|node:|src\/|\/tmp|stack|message|console/)
    }
  }
}

test('replays complete twin files once each and returns only anonymous failed assertion positions',isolated,async()=>{
  const data=fixture("console.log('PRIVATE_OUTPUT');"+wrong,good)
  data.original.set(twin,Buffer.from(wrong))
  data.candidate.set(twin,Buffer.from(good))
  data.blocks.push({order,source,targets:[target,twin]})
  const result=await replayBlocks(data)
  assert.equal(result.ok,true)
  assert.deepEqual(result.rows.map(row=>row.target),[target,twin])
  const {before,after}=result.rows[0]
  assert.equal(before.ok,false)
  assert.equal(before.tests,2)
  assert.equal(before.kind,'assertion')
  assert.equal(before.failures.length,1)
  const {summary,...info}=before.failures[0]
  assert.deepEqual(info,{suite:1,index:2,line:5,type:'strictEqual'})
  assert.match(summary,/^[a-f0-9]{64}$/)
  assert.deepEqual(before,result.rows[1].before)
  assert.deepEqual(after,{ok:true,tests:2,kind:'passed'})
  assert.deepEqual(after,result.rows[1].after)
  assert.equal(data.original.get(twin).toString(),wrong)
  assert.equal(data.candidate.get(target).toString(),good)
  privateReceipt(result)
})

test('a candidate assertion failure is distinct from a thrown runtime exception despite forged console text',isolated,async()=>{
  const data=fixture("console.log('ERR_ASSERTION PRIVATE_OUTPUT');export const increment=()=>{throw Error('PRIVATE')}",wrong)
  const result=await replayBlocks(data)
  assert.equal(result.ok,false)
  assert.deepEqual(result.rows[0].before,{kind:'runtime',tests:0,ok:false})
  assert.equal(result.rows[0].after.kind,'assertion')
  assert.equal(result.rows[0].after.tests,2)
  privateReceipt(result)
})

test('the same frozen suite set is used on both sides and indexes do not conflate failures',isolated,async()=>{
  const data=fixture()
  const extra='src/other.test.mjs'
  const entry=data.selected.get(order)
  entry.run.spec.tests.push(extra)
  entry.files[extra]=testSource.replace('PRIVATE_SECOND','PRIVATE_OTHER')
  const result=await replayBlocks(data)
  assert.equal(result.ok,true)
  const {before,after}=result.rows[0]
  assert.equal(before.tests,4)
  assert.equal(after.tests,4)
  assert.deepEqual(before.failures.map(f=>f.suite),[1,2])
  assert.notEqual(before.failures[0].summary,before.failures[1].summary)
  privateReceipt(result)
})

test('unused targets and empty assertions are rejected by the existing controls',isolated,async()=>{
  for(const text of [
    testSource.replace(/assert\.equal\(increment.*\)/,'increment(2))'),
    testSource.replace("import {increment} from './add.mjs'",'const increment=()=>0'),
  ]){
    const data=fixture()
    data.selected.get(order).files[path]=text
    const result=await replayBlocks(data)
    assert.equal(result.ok,false)
    assert.equal(result.rows[0].after.kind,'evidence')
    privateReceipt(result)
  }
})

test('mixed orders, missing scope, cancellation and empty selections cannot certify replay',async()=>{
  const mixed=fixture()
  mixed.selected.get(order).run.spec.files.push('src/other.js')
  const result=await replayBlocks(mixed)
  assert.equal(result.ok,false)
  assert.equal(result.rows[0].after.kind,'mixed')
  assert.equal(result.rows[0].before.tests,0)
  const missing=fixture()
  missing.candidate.clear()
  await assert.rejects(replayBlocks(missing),{code:'SCOPE'})
  const cross=fixture()
  cross.selected.get(order).run.spec.project='different'
  await assert.rejects(replayBlocks(cross),{code:'SCOPE'})
  await assert.rejects(replayBlocks({...fixture(),signal:AbortSignal.abort()}),{name:'AbortError'})
  assert.deepEqual(await replayBlocks({...fixture(),blocks:[]}),{ok:false,rows:[]})
})
