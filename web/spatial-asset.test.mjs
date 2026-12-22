import assert from 'node:assert/strict'
import {mkdtemp,mkdir,rm,writeFile,readFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {objectOrder} from './spatial-asset.mjs'
import {applyEdits,packageScene} from './spatial-delivery.mjs'

async function fixture(t){
  const dir=await mkdtemp(join(tmpdir(),'maoe-spatial-'))
  t.after(()=>rm(dir,{force:true,recursive:true}))
  const run=join(dir,'run-a')
  await mkdir(run)
  await writeFile(join(run,'reference.png'),'test-only')
  let submissions=0,queries=0
  const options={
    inspect:async()=>({remaining:2000000,estimateTokens:30000,model:'doubao-seed3d-2-0-260328'}),
    submit:async()=>{submissions++;return 'cgt-fake'},
    query:async(_,id)=>{
      assert.equal(id,'cgt-fake')
      queries++
      return {status:'succeeded',url:'private-url',tokens:30000}
    },
    download:async(_,path)=>writeFile(path,'verified-test-model')
  }
  return {run,order:overrides=>objectOrder(run,{...options,...overrides}),counts:()=>[submissions,queries]}
}

test('3D approval requires reserve, and download recovery never repeats generation',async t=>{
  const f=await fixture(t)
  await assert.rejects(f.order({inspect:async()=>({remaining:59999,estimateTokens:30000,model:'doubao-seed3d-2-0-260328'})}),{code:'NO_FREE_COVERAGE'})
  assert.deepEqual(f.counts(),[0,0])
  await assert.rejects(f.order({download:async()=>{throw Error('connection')}}),/connection/)
  assert.deepEqual(f.counts(),[1,1])
  assert.equal((await f.order()).output,30000)
  assert.equal((await f.order()).artifact,'object.glb')
  assert.deepEqual(f.counts(),[1,2])
  assert.ok(!(await readFile(join(f.run,'asset.json'),'utf8')).includes('private-url'))
  await writeFile(join(f.run,'object.glb'),'changed')
  await assert.rejects(f.order(),{code:'ASSET_CHANGED'})
})

test('unacknowledged creation keeps the reservation and prevents another POST',async t=>{
  const f=await fixture(t)
  await assert.rejects(f.order({submit:async()=>{throw Error('lost')}}),/lost/)
  await assert.rejects(f.order(),{code:'UNCERTAIN_SUBMIT'})
  assert.deepEqual(f.counts(),[0,0])
})

test('untrusted scene code cannot request external dependencies during packaging',async()=>{
  const bytes=Buffer.from('fixture')
  const data={bg:bytes,glb:bytes,take:{bytes,text:'</script>',format:'mp3'}}
  for(const text of ["import('node:fs')","fetch('/url')","window.location = x","eval('x')"]){
    await assert.rejects(packageScene({...data,text}),{code:'DRAFT_DENIED'})
  }
  const html=await packageScene({...data,text:"function shape(){document.createElementNS('http://www.w3.org/2000/svg','svg')} throw new Error('author must never execute in host')"})
  assert.match(html,/default-src 'none'/)
  assert.match(html,/script-src 'sha256-/)
  assert.equal(html.match(/<\/script>/gi).length,1)
})

test('reviewed replacements must be exact, unique, non-overlapping and bounded',()=>{
  assert.equal(applyEdits('one two',[['one','first'],['two','second']]),'first second')
  assert.throws(()=>applyEdits('one one',[['one','two']]),{code:'INVALID_CONTEXT'})
  assert.throws(()=>applyEdits('one two',[['one','hi'],['one two','bye']]),{code:'INVALID_CONTEXT'})
  assert.throws(()=>applyEdits('one',[['one','a'.repeat(2300)]]),{code:'INVALID_EDITS'})
})
