import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdtemp,mkdir,writeFile,readFile,realpath,rm} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'
import {projectDirectory,projectProof} from './project-proof.mjs'
import {applyBlocks} from './composition-blocks.mjs'
import {replayBlocks} from './composition-replay.mjs'
import {compose} from './composition.mjs'
import {preparePair,sameBodyTarget} from './paired-bodies.mjs'

const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(p=>existsSync(p))}
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const id='demo',target='src/host.ts',suite='src/maoe.test.mjs'
const prefix="import 'ABSENT_FRAMEWORK'\n// 🔍\r\nclass Host {\n run(row:{n:number,z:number},amount:number){\n"
const tail='\n }\n}\n'
const old=['  row.n-=amount','  row.z-=amount\n  row.z-=1']
const next=['  row.n+=amount\n  row.n+=1','  row.z+=amount']
const old3=[...old,'  row.q-=amount']
const next3=[next[0]+'\n  row.n+=0',next[1],'  row.q+=amount\n  row.q-=1']
const host=parts=>(parts.length>2?prefix.replace('z:number','z:number,q:number,r:number'):prefix)+
  parts.join('\n')+tail

function fixture(before=old,after=next){
  const original=new Map([[target,Buffer.from(host(before))]])
  const selected=new Map(),blocks=[]
  let first=prefix.split('\n').length
  for(const [i,key] of ['n','z','q','r'].slice(0,before.length).entries()){
    const order=hash(key),source='src/'+key+'.ts'
    const header='export function step(row:{'+key+':number},amount:number):void {'
    const last=first+before[i].split('\n').length-1,beforeHash=hash(before[i])
    const spec={project:id,sourceMode:'contract',acceptance:'patch',local:[target],context:[],
      files:[source],tests:[suite],red:{header,first,last,beforeHash}}
    const code=header+'\n'+after[i]+'\n}\n'
    const tests="import test from 'node:test'\nimport assert from 'node:assert/strict'\n"+
      "import {step} from './"+key+".ts'\n"+
      "test('works',()=>{const row={"+key+":3};step(row,2);assert.equal(row."+key+','+(6-i)+')})'
    selected.set(order,{run:{approval:order,spec,stamp:{},profile:{id}},
      files:{[source]:code,[suite]:tests},frame:hash(code+tests)})
    blocks.push({order,source,targets:[target],first,last,beforeHash,
      fragment:'body',pickFirst:2,pickLast:1+after[i].split('\n').length})
    first=last+1
  }
  const getSource=(order,path)=>selected.get(order).files[path]
  return {id,original,selected,blocks,getSource}
}

test('the original pair still needs two complete, separately bound red bodies',async()=>{
  for(const change of [
    ({blocks})=>blocks.pop(),({blocks})=>blocks.push(blocks[0]),
    ({blocks})=>blocks[1].order=blocks[0].order,
    ({blocks})=>blocks[0].fragment=undefined,
    ({blocks})=>blocks[0].targets.push('src/other.ts'),
    ({blocks})=>blocks[1].targets=['src/other.ts'],
    ({blocks})=>blocks.forEach(b=>b.targets=['src/host.tsx']),
    ({blocks})=>blocks[0].last=blocks[1].first,
    ({blocks})=>blocks[0].pickLast--,
    ({blocks})=>blocks[0].beforeHash=hash('changed'),
    (_,a)=>delete a.run.spec.red,
    (_,a)=>a.run.spec.red.header+=' ',
    (_,a)=>a.run.spec.tests=[],
    (_,a)=>a.run.spec.context=['src/extra.ts'],
    (_,a)=>a.run.spec.acceptance='project',
    (_,a,b)=>a.files[suite]=b.files[suite],
    (_,a,b)=>a.run.approval=b.run.approval,
    ({original})=>original.set(target,Buffer.from(host(old).replace('row.n','row.m'))),
  ]){
    const data=fixture()
    change(data,...data.selected.values())
    await assert.rejects(preparePair(data),{code:/^(SCOPE|CHANGED|BASELINE_SCOPE|BASELINE_LAYOUT)$/})
  }
  // The other order creates a second copy of an approved old anchor.
  await assert.rejects(preparePair(fixture(old,[old[1],next[1]])),{code:'CHANGED'})
})

test('no direct multi-body replay, deployment, native path or unrelated order',async()=>{
  const data=fixture(),{blocks,original,getSource}=data
  assert.equal(sameBodyTarget(blocks),true)
  assert.throws(()=>applyBlocks({id,files:original,blocks,getSource}),{code:'SCOPE'})
  await assert.rejects(replayBlocks({...data,candidate:original}),{code:'SCOPE'})
  const primary=blocks[0].order,base=hash('original')
  for(const extra of [{native:true,check:true,confirm:base},
    {deployment:{source:'meta.json',order:primary}},
    {deployment:{source:'meta.json',order:hash('third')}}]){
    await assert.rejects(compose({primary,input:{base,blocks,...extra},authorizeNative:!!extra.native,
      load:()=>assert.fail('must reject before loading orders')}),{code:'SCOPE'})
  }
})

async function assembled(t,before,after,protocol){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-pair-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const root=join(dir,'fixture')
  await mkdir(join(root,'src'),{recursive:true})
  await writeFile(join(root,target),host(before))
  const profile={id,root,identity:await projectDirectory(root),include:['src']}
  const proof=await projectProof(profile)
  const {selected,blocks}=fixture(before,after)
  const stamp={root:profile.identity,project:id,repository:1,remote:'example',git:{head:'fixed'},
    binding:proof.version,include:profile.include}
  for(const {run} of selected.values())Object.assign(run,{profile,proof,stamp})
  const primary=blocks[0].order
  const run=extra=>compose({primary,input:{base:proof.version,blocks,...extra},dir,
    signal:new AbortController().signal,guard:async entries=>assert.equal(entries.length,before.length),
    load:async key=>selected.get(key)})
  if(protocol===2){
    const third=selected.get(blocks[2].order).run
    for(const field of Object.keys(stamp)){
      third.stamp={...stamp,[field]:'changed'}
      await assert.rejects(run({}),{code:'CHANGED'})
    }
    third.stamp=stamp
    for(const other of [{version:hash('stale')},{skipped:{unverified:1}}]){
      third.proof={...proof,...other}
      await assert.rejects(run({}),{code:'CHANGED'})
    }
    third.proof=proof
    for(const extra of [{native:true,check:true,confirm:hash('not-a-seal')},
      {deployment:{source:'meta.json',order:primary}},{blocks:[blocks[0],blocks[1],blocks[1]]}]){
      await assert.rejects(compose({primary,input:{base:proof.version,blocks,...extra},authorizeNative:!!extra.native,
        load:()=>assert.fail('must reject before loading orders')}),{code:'SCOPE'})
    }
  }
  const preview=await run({})
  assert.equal(preview.status,'preview')
  assert.equal(preview.partialReplay,true)
  assert.equal(preview.canAccept,false)
  assert.deepEqual(preview.changes,[{path:target,before:hash(host(before)),after:hash(host(after))}])
  const receipts=[...selected.keys()].sort().map(approval=>({approval,frame:selected.get(approval).frame}))
  const seal=pairedBodies=>hash(JSON.stringify({version:1,primary,base:proof.version,receipts,blocks,
    changes:preview.changes,candidate:preview.candidate,pairedBodies},
    (_,v)=>v&&Object.getPrototypeOf(v)===Object.prototype?
      Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v))
  assert.equal(preview.seal,seal(protocol))
  if(protocol===2)await assert.rejects(run({confirm:seal(1)}),{code:'APPROVAL'})
  const result=await run({confirm:preview.seal})
  assert.equal(result.status,'assembled')
  assert.equal(result.canAccept,false)
  assert.equal(result.partialReplay,true)
  assert.equal(result.changedSourceChecks,1)
  assert.equal(result.replay.ok,true,JSON.stringify(result.replay))
  assert.equal(result.replay.partial,true)
  assert.deepEqual(result.replay.rows.map(r=>r.bodyHash),after.map(hash))
  for(const row of result.replay.rows){
    assert.equal(row.before.kind,'assertion')
    assert.deepEqual(row.after,{kind:'passed',ok:true,tests:1})
  }
  assert.equal(await readFile(join(result.directory,target),'utf8'),host(after))
  assert.equal(await readFile(join(root,target),'utf8'),host(before))
  assert.doesNotMatch(JSON.stringify(result.replay),/ABSENT_FRAMEWORK|row\.|works/)
}
test('preview and sealed assembly replay both independent suites against final bytes',sandbox,t=>assembled(t,old,next,1))
test('three-order compose binds a distinct seal and retains all gates',sandbox,t=>assembled(t,old3,next3,2))

test('line contraction, reverse order and changed final bytes',sandbox,async()=>{
  const shorter=['  row.n+=amount+1',next[1]]
  const data=fixture([old[0]+'\n  row.n-=1',old[1]],shorter)
  data.blocks.reverse()
  const {changed,replay}=await preparePair(data)
  assert.equal(changed.get(target).toString(),host(shorter))
  changed.get(target)[0]^=1
  await assert.rejects(replay(changed),{code:'CHANGED'})
  const stop=AbortSignal.abort()
  await assert.rejects(preparePair({...data,signal:stop}),{name:'AbortError'})
})

test('a green baseline or failing final row cannot become a successful pair',sandbox,async()=>{
  const data=fixture(['  row.n+=amount+1',old[1]],[next[0],'  row.z+=amount-1'])
  const {changed,replay}=await preparePair(data)
  const {ok,rows}=await replay(changed)
  assert.equal(ok,false)
  assert.deepEqual(rows.map(({before,after})=>[before.kind,after.kind]),
    [['passed','passed'],['assertion','assertion']])
})

test('two independently valid declarations must not collide in the combined host',sandbox,async()=>{
  const data=fixture(old,['  const shared=amount\n  row.n+=shared+1','  const shared=amount\n  row.z+=shared'])
  await assert.rejects(preparePair(data),{code:'FRAGMENT'})
})

test('three distinct orders only, with disjoint anchors and separate bound suites',async()=>{
  const four=fixture([...old3,'  row.r-=amount'],[...next3,'  row.r+=amount-2'])
  assert.equal(sameBodyTarget(four.blocks),false)
  await assert.rejects(preparePair(four),{code:'SCOPE'})
  assert.equal(sameBodyTarget(fixture(old3,next3).blocks),true)
  for(const change of [
    ({blocks})=>blocks[2].order=blocks[0].order,
    ({blocks})=>blocks[2].targets=['src/other.ts'],
    ({blocks})=>blocks[2].pickLast--,
    ({blocks})=>blocks[2].beforeHash=hash('different'),
    ({blocks},a,b,c)=>{blocks[2].first=c.run.spec.red.first=blocks[0].last},
    ({blocks,selected})=>selected.delete(blocks[2].order),
    (_,a,b,c)=>delete c.run.spec.red,
    (_,a,b,c)=>delete c.files[suite],
    (_,a,b,c)=>c.files[suite]=a.files[suite],
    (_,a,b,c)=>c.run.spec.local=['src/other.ts'],
    (_,a,b,c)=>c.run.approval=b.run.approval,
    (_,a,b,c)=>delete c.frame,
    ({original})=>original.set(target,Buffer.from(host(old3).replace('row.q','row.w'))),
  ]){
    const data=fixture(old3,next3)
    change(data,...data.selected.values())
    await assert.rejects(preparePair(data),{code:/^(SCOPE|CHANGED|BASELINE_SCOPE|BASELINE_LAYOUT)$/})
  }
  // Only the intermediate with the first replacement installed makes the
  // third anchor ambiguous. A single descending pass would miss it.
  await assert.rejects(preparePair(fixture(old3,[old3[2],...next3.slice(1)])),{code:'CHANGED'})
})

test('three displaced bodies replay from actual final bytes with both siblings installed',sandbox,async()=>{
  const data=fixture(old3,next3)
  data.blocks.unshift(data.blocks.pop())
  const {changed,replay}=await preparePair(data)
  assert.deepEqual(changed.get(target),Buffer.from(host(next3)))
  assert.deepEqual(data.original.get(target),Buffer.from(host(old3)))
  const altered=new Map([[target,Buffer.from(host(next3).replace('row.z+=','row.z-='))]])
  await assert.rejects(replay(altered),{code:'CHANGED'})
  const result=await replay(changed)
  assert.equal(result.ok,true,JSON.stringify(result))
  assert.equal(result.partial,true)
  assert.deepEqual(result.rows.map(r=>r.order),data.blocks.map(b=>b.order))
  assert.deepEqual(result.rows.map(r=>r.bodyHash),[next3[2],next3[0],next3[1]].map(hash))
  for(const {before,after} of result.rows){
    assert.equal(before.kind,'assertion')
    assert.equal(before.failures.length,1)
    assert.deepEqual(after,{kind:'passed',ok:true,tests:1})
  }
  assert.doesNotMatch(JSON.stringify(result),/ABSENT_FRAMEWORK|row\.|works/)
})

test('a third independently valid statement cannot collide with the first in the final host',sandbox,async()=>{
  const clash='  const value=amount\n'
  const data=fixture(old3,[clash+next3[0],next3[1],clash+next3[2]])
  await assert.rejects(preparePair(data),{code:'FRAGMENT'})
})
