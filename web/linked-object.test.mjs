import assert from 'node:assert/strict'
import test from 'node:test'
import {mkdtemp,realpath,writeFile,rm} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {linkedObject} from './linked-object.mjs'

async function fixture(t){
  const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-asset-')))
  t.after(()=>rm(root,{recursive:true,force:true}))
  const image=Buffer.alloc(80)
  image.set(Buffer.from('89504e470d0a1a0a','hex'))
  image.write('IHDR',12)
  image.writeUInt32BE(64,16)
  image.writeUInt32BE(64,20)
  const x={sent:0,read:0,remaining:60000}
  const provider=fn=>fn({
    inspect:async()=>({remaining:x.remaining,model:'doubao-seed3d-2-0-260328',estimateTokens:30000}),
    submit:async()=>{x.sent++;if(x.lost)throw Error('unknown');return 'cgt-sample'},
    query:async()=>{x.read++;if(x.offline)throw Error('offline');return {status:'succeeded',tokens:30000}},
    download:async(_,path)=>writeFile(path,'mock-asset')
  })
  x.run=(id,approved,media=image.toString('base64'))=>linkedObject({
    account:{linked:true,home:join(root,id),id,ledger:join(root,'shared')},
    secret:async()=>'unit-owner-only',media,approved
  },provider)
  return x
}
test('3D preview and grant bound to project, shared hold, isolated resumable artifact',async t=>{
  const f=await fixture(t)
  const a=await f.run('first'),b=await f.run('second')
  assert.notEqual(a.id,b.id)
  assert.equal(f.sent,0)
  await assert.rejects(f.run('second',a.id),{code:'CHANGED'})
  f.offline=true
  await assert.rejects(f.run('first',a.id),/offline/)
  await assert.rejects(f.run('second',b.id),{code:'PENDING'})
  f.offline=false
  assert.equal((await f.run('first',a.id)).artifact,'object.glb')
  assert.equal((await f.run('first',a.id)).received,true)
  assert.equal(f.sent,1)
  assert.equal(f.read,2)
})
test('3D malformed, insufficient, and unknown receipts are never resubmitted',async t=>{
  const f=await fixture(t)
  await assert.rejects(f.run('first',undefined,'not-an-image'),{code:'INPUT'})
  f.remaining=59999
  await assert.rejects(f.run('first'),{code:'QUOTA'})
  f.remaining++
  const {id}=await f.run('first')
  f.lost=true
  await assert.rejects(f.run('first',id),/unknown/)
  await assert.rejects(f.run('first',id),{code:'PENDING'})
  assert.equal(f.sent,1)
})
