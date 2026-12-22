import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,writeFile,rm} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {generator} from './ark-generate.mjs'

async function setup(t){
  const dir=await mkdtemp(join(tmpdir(),'maoe-dry-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const x={sent:0,free:4000000}
  const status=async()=>['image','sound','movie'].map(action=>({
    model:'doubao-test-'+action,adapter:'arkcli',action,free:x.free,
  }))
  const call=async(args,cwd)=>{
    const kind=args[args.indexOf('--modality')+1]
    const target={image:'CreateImageGeneration',audio:'CreateContentsGenerations',video:'CreateContentsGenerationsTasks'}[kind]
    if(args.includes('--dry-run')){
      assert.ok(!args.includes('授权内容'))
      return {dry_run:true,effects:{network:'blocked'},steps:[{target,payload:{model:args[args.indexOf('--model')+1]}}]}
    }
    x.sent++
    assert.equal(args[1],'授权内容')
    if(x.lost)throw Error('timeout')
    await writeFile(join(cwd,'demo.'+({image:'png',audio:'wav',video:'mp4'}[kind])),Buffer.alloc(90))
    return {}
  }
  x.submit=generator({dir,status,call,identity:async()=>'owner'}).run
  return x
}
test('isolated output, matching approval and no accidental repeat across modes',async t=>{
  const x=await setup(t)
  for(const action of ['image','sound','movie']){
    const task={action,prompt:'授权内容'}
    const preview=await x.submit(task)
    assert.equal(preview.preview,true)
    await assert.rejects(x.submit({...task,approved:preview.id,prompt:'换稿'}),{code:'CHANGED'})
    const run={...task,approved:preview.id}
    assert.equal((await x.submit(run)).received,true)
    await assert.rejects(x.submit(run),{code:'PENDING'})
  }
  assert.equal(x.sent,3)
})
test('uncertain task, missing quota and command injection cannot start another creation',async t=>{
  const x=await setup(t)
  const task={action:'sound',prompt:'授权内容'}
  for(const prompt of ['@file','hello --api-key any','https://invalid','token: 123'])
    await assert.rejects(x.submit({...task,prompt}),{code:'INPUT'})
  await assert.rejects(x.submit({...task,action:'kimi'}),{code:'INPUT'})
  x.free=0
  await assert.rejects(x.submit(task),{code:'QUOTA'})
  x.free=3600000
  const {id}=await x.submit(task)
  x.lost=true
  await assert.rejects(x.submit({...task,approved:id}))
  await assert.rejects(x.submit({...task,approved:id}),{code:'PENDING'})
  assert.equal(x.sent,1)
})
