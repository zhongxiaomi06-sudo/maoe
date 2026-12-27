import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'
import {verifyLocal} from './project-local-tests.mjs'

const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![NODE,SANDBOX,TYPESCRIPT].every(path=>existsSync(path))}
const file='src/update.ts',suite='src/maoe.test.mjs'
const old='export function update(r:{n:number},x:number):void {\n  r.n-=x\n}'
const imports="import test from 'node:test'\nimport assert from 'node:assert/strict'\nimport {update} from './update.ts'\n"

async function red(body,source=old){
  const files=new Map([[file,Buffer.from(source)],[suite,Buffer.from(imports+body)]])
  let report
  const result=await verifyLocal({id:'demo',files,selection:{modules:[file],tests:[suite]}},
    value=>{report=value},2,true)
  assert.equal(result.ok,false)
  assert.ok(report,result.report)
  return report
}

test('028 a passing case cannot lend its call to another failing case',sandbox,async()=>{
  const report=await red(`
    test('same name',()=>{const r={n:1};update(r,0);assert.equal(r.n,1)})
    test('same name',()=>assert.equal(2+2,5))
  `)
  assert.deepEqual(report,{kind:'evidence'})
})
test('028 a module-level call cannot certify an unrelated assertion',sandbox,async()=>{
  const report=await red(`
    update({n:1},0)
    test('independent',()=>assert.equal(2+2,5))
  `)
  assert.deepEqual(report,{kind:'evidence'})
})
test('028 every failing case must enter the body, including on the same line',sandbox,async()=>{
  const report=await red(`test('a',()=>{const r={n:0};update(r,1);assert.equal(r.n,1)});test('b',()=>assert.fail())`)
  assert.deepEqual(report,{kind:'evidence'})
})
test('028 repeated calls in one failure do not exhaust sandbox output',sandbox,async()=>{
  const report=await red(`test('loop',()=>{const r={n:0};for(let i=0;i<1300;i++)update(r,1);assert.equal(r.n,1300)})`)
  assert.deepEqual(report,{kind:'assertion',tests:1,
    failures:[{suite:1,index:1,line:4,type:'strictEqual'}]})
})
test('028 async failures bind after await and passing cases need no call',sandbox,async()=>{
  const source='export async function update(r:{n:number},x:number):Promise<void> {\n  r.n-=await Promise.resolve(x)\n}'
  const report=await red(`test('pass',()=>assert.ok(true))
test('one',async()=>{const r={n:1};await Promise.resolve();await update(r,1);assert.equal(r.n,2)})
test('two',async()=>{const r={n:0};await update(r,2);assert.equal(r.n,2)})`,source)
  assert.deepEqual(report,{kind:'assertion',tests:3,failures:[
    {suite:1,index:2,line:5,type:'strictEqual'},
    {suite:1,index:3,line:6,type:'strictEqual'}]})
})
