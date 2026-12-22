import assert from 'node:assert/strict'
import {test} from 'node:test'
import {mkdtemp,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createMedia} from './ark-media.mjs'

const key='mock-local-demo-only'
const pic=Buffer.alloc(80)
pic.set(Buffer.from('89504e470d0a1a0a','hex'))
pic.write('IHDR',12)
pic.writeUInt32BE(100,16)
pic.writeUInt32BE(32,20)
const wav=Buffer.alloc(144)
wav.write('RIFF');wav.writeUInt32LE(136,4);wav.write('WAVEfmt ',8)
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22)
wav.writeUInt32LE(16000,24);wav.writeUInt16LE(16,34);wav.write('data',36);wav.writeUInt32LE(100,40)
const arg=(action='listen')=>({action,confirm:true,media:(action==='listen'?wav:pic).toString('base64')})

async function fixture(t){
  const dir=await mkdtemp(join(tmpdir(),'owner-media-'))
  t.after(()=>rm(dir,{force:true,recursive:true}))
  const x={calls:[],free:500000}
  x.media=createMedia({dir,resolveKey:async()=>key,
    inspect:async (_,names)=>names.map(()=>x.free),
    fetchImpl:async(url,init)=>{
      x.calls.push({url,init})
      const body=JSON.parse(init.body)
      if(x.fail)throw Error(key)
      if(x.status)return new Response(key,{status:x.status})
      return Response.json({model:x.other?'other':body.model,usage:{total_tokens:300},
        data:{embedding:[0,1]},choices:[{message:{content:'ok'}}]})
    }})
  return x
}
test('explicit bounded review, exact provider destinations, per-input caching',async t=>{
  const x=await fixture(t)
  for(const action of ['listen','look','index']){
    const result=await x.media.request(arg(action))
    assert.equal(result.cached,false)
    assert.equal(result.usage,300)
    assert.equal((await x.media.request(arg(action))).cached,true)
    if(action!=='index')assert.equal((await x.media.request({...arg(action),action:'auto'})).cached,true)
    const {url,init}=x.calls.at(-1)
    assert.equal(url,'https://ark.cn-beijing.volces.com/api/v3/'+(action==='index'?'embeddings/multimodal':'chat/completions'))
    assert.equal(init.redirect,'error')
    assert.equal(init.headers.authorization,'Bearer '+key)
    assert.ok(!init.body.includes(key)&&!JSON.stringify(result).includes(key))
  }
  assert.equal(x.calls.length,3)
  const routes=await x.media.status()
  assert.equal(routes.length,8)
  assert.equal(routes.filter(x=>x.adapter==='review').length,3)
  assert.ok(!JSON.stringify(routes).includes(key))
})
test('no implicit payment or user-controlled endpoints',async t=>{
  const x=await fixture(t)
  for(const extra of [{confirm:1},{model:'other'},{url:'http://other'},{sign:key},{action:'movie'},{media:'x'}])
    await assert.rejects(x.media.request({...arg(),...extra}),{code:'INPUT'})
  for(x.free of [0,null,1000])await assert.rejects(x.media.request(arg()),{code:'QUOTA'})
  assert.equal(x.calls.length,0)
})
test('a lost reply blocks replay and another order in the same family',async t=>{
  const x=await fixture(t)
  x.fail=true
  await assert.rejects(x.media.request(arg()),{code:'NETWORK'})
  x.fail=false
  await assert.rejects(x.media.request(arg()),{code:'PENDING'})
  assert.equal(x.calls.length,1)
})
test('sanitized denials, wrong response model fails closed',async t=>{
  const x=await fixture(t)
  x.status=403
  await assert.rejects(x.media.request(arg()),{code:'AUTH'})
  x.status=0;x.other=true
  await assert.rejects(x.media.request(arg()),{code:'PROTOCOL'})
  await assert.rejects(x.media.request(arg()),{code:'PENDING'})
})
test('two projects share a quota reservation but cannot share the private result cache',async t=>{
  const root=await mkdtemp(join(tmpdir(),'media-profiles-'))
  t.after(()=>rm(root,{recursive:true,force:true}))
  let calls=0
  const member=id=>createMedia({dir:join(root,id),ledger:join(root,'shared'),resolveKey:async()=>key,
    inspect:async()=>[16800],fetchImpl:async(_,init)=>{
      const model=JSON.parse(init.body).model
      return Response.json({model,usage:{total_tokens:300},choices:[{message:{content:'r'+ ++calls}}]})
    }})
  const first=member('a'),second=member('b')
  assert.equal((await first.request(arg())).text,'r1')
  assert.equal((await second.request(arg())).text,'r2')
  assert.equal((await first.request(arg())).text,'r1')
  await assert.rejects(member('c').request(arg()),{code:'QUOTA'})
  assert.equal(calls,2)
})
test('avoid replenishing a spent balance if metering lags',async t=>{
  const x=await fixture(t)
  x.free=16400
  await x.media.request(arg())
  const b=Buffer.from(wav)
  b[45]=1
  await assert.rejects(x.media.request({...arg(),media:b.toString('base64')}),{code:'QUOTA'})
  assert.equal(x.calls.length,1)
})
