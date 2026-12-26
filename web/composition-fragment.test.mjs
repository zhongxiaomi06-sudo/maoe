// Synthetic host methods. An external framework is deliberately absent.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {existsSync} from 'node:fs'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'
import {applyBlocks} from './composition-blocks.mjs'
import {replayBlocks} from './composition-replay.mjs'

const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(p=>existsSync(p))}
const hash=b=>createHash('sha256').update(b).digest('hex')
const id='demo',order='b'.repeat(64),source='src/step.ts',testFile='src/maoe.test.mjs'
const target='src/host.ts',other='src/second.ts'
const head='type Row = { n:number }\nexport function step(row: Row, amount: number): void {\n'
const part='  function sum(n:number){return n+amount}\n  row.n=sum(row.n)'
const old='  row.n-=amount'
const prefix="import 'PRIVATE_FRAMEWORK'\n// 🧪 合成\r\nclass Host {\n run(row:{n:number},amount:number){\n"
const tail='\n }\n}\n'
const tests="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
  "import {step} from './step.ts'\n"+
  "test('updates value',()=>{const row={n:3};step(row,2);assert.equal(row.n,5)})"
function make(options={}){
  const {header=head,body=part,baseline=old,front=prefix,end=tail,suite=tests,footer='\n}\n'}=options
  const file=header+body+footer
  const first=front.split('\n').length,pickFirst=header.split('\n').length
  const block={order,source,targets:[target],fragment:'body',first,
    last:first+baseline.split('\n').length-1,beforeHash:hash(baseline),
    pickFirst,pickLast:pickFirst+body.split('\n').length-1}
  const original=new Map([[target,Buffer.from(front+baseline+end)]])
  const selected=new Map([[order,{run:{approval:order,profile:{id},spec:{project:id,sourceMode:'contract',
    files:[source],tests:[testFile],context:[]}},files:{[source]:file,[testFile]:suite}}]])
  return {id,blocks:[block],original,selected,getSource:()=>file}
}
function assemble(data){
  const candidate=applyBlocks({...{id,files:data.original,blocks:data.blocks,getSource:data.getSource}})
  return {...data,candidate}
}
test('default replay still refuses an entire host with missing imports',sandbox,async()=>{
  const data=make()
  delete data.blocks[0].fragment
  const result=await replayBlocks(assemble(data))
  assert.equal(result.ok,false)
  assert.equal(result.rows[0].after.kind,'types')
})
test('complete body preserves UTF-8, scope, separate host bytes and frozen assertions',sandbox,async()=>{
  const data=make()
  data.blocks[0].targets.push(other)
  data.original.set(other,Buffer.from(prefix.replace('Host','Alternate')+old+tail))
  const ready=assemble(data)
  assert.equal(ready.candidate.get(target).toString(),prefix+part+tail)
  const r=await replayBlocks(ready)
  assert.equal(r.ok,true,JSON.stringify(r))
  assert.equal(r.partial,true)
  assert.deepEqual(r.rows.map(row=>row.target),[target,other])
  for(const row of r.rows){
    assert.equal(row.mode,'body')
    assert.equal(row.before.kind,'assertion')
    assert.deepEqual(row.after,{ok:true,tests:1,kind:'passed'})
    assert.equal(row.bodyHash,hash(part))
  }
  assert.doesNotMatch(JSON.stringify(r),/PRIVATE_FRAMEWORK|sum\(|updates value|Host/)
})
test('a body must be unique on its target and have both bounds',()=>{
  for(const change of [{fragment:'other'},{pickFirst:undefined},{fragment:true},{source:'src/add.js'}]){
    const data=make()
    Object.assign(data.blocks[0],change)
    assert.throws(()=>assemble(data))
  }
  const data=make()
  data.blocks.push({...data.blocks[0],first:2,last:2,beforeHash:hash('// 🧪 合成\r')})
  assert.throws(()=>assemble(data))
})
test('rejects altered bytes, skipped statements, hidden calls and non-body ranges',sandbox,async()=>{
  const tamper=assemble(make())
  tamper.candidate.set(target,Buffer.from('// changed\n'+prefix+part+tail))
  await assert.rejects(replayBlocks(tamper))
  for(const options of [
    {header:head+'  row.n=50\n'},
    {footer:'\n  row.n=5\n}\n'},
    {header:'const hidden=1\n'+head},
    {header:head.replace('amount: number','amount: number=1')},
    {front:prefix+'/*\n',end:'\n*/'+tail},
    {front:prefix+'const message = \x60\n',end:'\n\x60'+tail},
    {front:prefix+'if (false) {\n',end:'\n}'+tail,header:head.replace('void','number')},
    {front:'// outside\n',end:'\n'},
  ]){
    const data=assemble(make(options))
    await assert.rejects(replayBlocks(data),{code:'FRAGMENT'})
  }
})
test('importing the wrapper without invoking it never certifies a body',sandbox,async()=>{
  const data=assemble(make({suite:tests.replace('step(row,2);assert.equal(row.n,5)','assert.equal(typeof step,"function")')}))
  const result=await replayBlocks(data)
  assert.equal(result.ok,false)
  assert.equal(result.rows[0].after.kind,'evidence')
})
