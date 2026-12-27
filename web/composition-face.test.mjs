import test from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,realpath,mkdir,readFile,writeFile,rm,readdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {face} from '../adapters/douyin/offline-face.mjs'
import {digest} from './studio-delegate.mjs'
import {checkFace} from './composition-face.mjs'

async function fixture(t){
  const dir=await mkdtemp(join(await realpath(tmpdir()),'maoe-face-order-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const page='opencard/src/main.ts',before=Buffer.from('export const n=1'),after=Buffer.from('export const n=2')
  const original=new Map([[page,before],['opencard/config/index.ts',Buffer.from('export default {}')],
    ['opencard/package.json',Buffer.from('{}')],['opencard/pnpm-lock.yaml',Buffer.from('lockfileVersion: "9.0"')],
    ['config/card-routing.json',Buffer.from('{"cardData":{"serviceDomain":"open"}}')]])
  const proof={version:digest('v0'),files:[...original].map(([path,b])=>({path,hash:digest(b)}))}
  const candidate={version:digest('v1'),files:new Map(original).set(page,after)}
  const primary=digest('order'),receipt={orders:[primary],base:proof.version,candidate:candidate.version,
    count:candidate.files.size,seal:digest('composition'),changes:[{path:page,before:digest(before),after:digest(after)}]}
  const authority={release:'c'.repeat(40),publicPackages:true,verifyRelease:async()=>{}}
  let compiles=0,downloads=0
  const adapter={face:{...face,prepare:async(view,signal,stage)=>{
    if(stage)downloads++
    return {ok:true,count:4,verified:stage?4:0,code:stage?'ASSEMBLED':'CHECKED'}
  },compile:async({root,source})=>{
    compiles++
    assert.deepEqual(await readFile(join(root,'src/main.ts')),after)
    assert.equal(source.endsWith('/assembly'),true)
    for(const child of ['node_modules','.maoe-h5','dist'])await mkdir(join(root,child))
    const dist=join(root,'dist')
    for(const file of ['app.json','page.js','page.ttml'])await writeFile(join(dist,file),'{}')
    return {ok:true,code:'OK',dist,dependencies:digest('deps')}
  }}}
  const args={dir,primary,proof,original,candidate,receipt,authority,adapter,verify:async()=>{}}
  return {args,run:(confirm,extra)=>checkFace({...args,authority:{...authority,confirm},...extra}),
    totals:()=>[compiles,downloads]}
}
test('029 patch face preview cannot compile and a distinct one-use seal attests the exact changed card',async t=>{
  const {run,args,totals}=await fixture(t)
  const p=await run()
  assert.equal(p.status,'preview')
  assert.equal(p.packageCount,4)
  assert.notEqual(p.seal,p.composition)
  await assert.rejects(run(p.composition),{code:'APPROVAL'})
  await assert.rejects(run(p.seal,{authority:{...args.authority,confirm:p.seal,publicPackages:false}}),{code:'APPROVAL'})
  assert.deepEqual(totals(),[0,0])
  assert.deepEqual(await readdir(args.dir),[])
  const result=await run(p.seal)
  assert.equal(result.status,'built')
  assert.equal(result.scope,'composition')
  assert.equal(result.build.files,3)
  assert.equal(result.build.packages.verified,4)
  assert.equal(result.build.dist,(await face.manifest(result.build.directory)).dist)
  assert.deepEqual([result.canAccept,result.platform,result.device,result.accepted,result.modelCalls],[false,false,false,false,0])
  assert.deepEqual(await readdir(args.dir),['face-checks'])
  assert.equal(JSON.parse(await readFile(join(result.receipt,'receipt.json'))).seal,p.seal)
  await assert.rejects(run(p.seal),{code:'BUILD_REPLAYED'})
  assert.deepEqual(totals(),[1,1])
})
test('029 scope excludes a landing edit, stale bytes, stale release and incomplete package counts',async t=>{
  const {run,args,totals}=await fixture(t)
  const {receipt,authority}=args,row=receipt.changes[0]
  for(const change of [{...row,path:'src/main.ts'},{...row,after:digest('other')},{...row,before:digest('other')}]){
    await assert.rejects(run(undefined,{receipt:{...receipt,changes:[row,change]}}),{code:'FACE_SCOPE'})
  }
  await assert.rejects(run(undefined,{receipt:{...receipt,candidate:receipt.base}}),{code:'CHANGED'})
  const p=await run()
  await assert.rejects(run(undefined,{authority:{...authority,confirm:p.seal,release:'a'.repeat(40)}}),{code:'APPROVAL'})
  await assert.rejects(run(p.seal,{compile:async()=>({ok:true,packages:{ok:true,code:'ASSEMBLED',count:4,verified:3}})}),{code:'EVIDENCE'})
  await assert.rejects(run(p.seal),{code:'BUILD_UNPROVEN'})
  assert.deepEqual(totals(),[0,0])
})
test('029 face failure stays separate from the original acceptance and does not silently retry',async t=>{
  const {run,args}=await fixture(t),p=await run()
  const result=await run(p.seal,{compile:async()=>({ok:false,code:'DEPENDENCIES'})})
  assert.equal(result.status,'blocked')
  assert.equal(result.built,false)
  assert.equal(result.composition,args.receipt.seal)
  await assert.rejects(run(p.seal),{code:'BUILD_REPLAYED'})
})
