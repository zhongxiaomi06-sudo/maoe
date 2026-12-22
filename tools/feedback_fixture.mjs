// Disposable subprocess for feedback_smoke.py. No HTTP listener, accounts,
// network transport or live model adapters. Only synthetic input is accepted.
import assert from 'node:assert/strict'
import {mkdir,realpath,writeFile} from 'node:fs/promises'
import {basename,join} from 'node:path'
import {createInterface} from 'node:readline'
import {createIntake} from '../web/intake.mjs'
import {engineeringService} from '../web/engineering-service.mjs'
import {engineer} from '../web/engineering-loop.mjs'

process.umask(0o077)
// The delegate already persists receipts. Keep stdout for JSONL RPC only.
console.log=()=>{}
const home=await realpath(process.cwd())
assert.ok(home===process.env.HOME&&home===process.env.TMPDIR&&basename(home).startsWith('maoe-feedback-browser-'))
globalThis.fetch=()=>assert.fail('network disabled')
const intake=createIntake(join(home,'.maoe-independent','intake'),join(home,'maoe'))
async function enroll(id){
  const root=join(home,id)
  await mkdir(join(root,'src'),{recursive:true})
  await writeFile(join(root,'src/example.mjs'),'export const n=1',{flag:'wx'})
  return intake.register({id,root,name:id,group:'fixture',origin:'synthetic',focus:'fixture',
    rules:'offline',references:[],include:['src']})
}
await enroll('maoe')
const {version}=await enroll('alpha')
const note='PRIVATE_FIXTURE_BODY'
const {key}=await intake.request({action:'report',id:'alpha',topic:'tool',to:'engine',note,version})
const calls=[]
let count=0
async function driver({model,prompt}){
  assert.ok(!prompt.includes(key)&&!prompt.includes(note)&&!prompt.includes('alpha'))
  const phase=prompt.split(' ')[0]
  calls.push(phase)
  assert.ok(['TEST','IMPLEMENT','REVIEW'].includes(phase))
  const reply=phase==='TEST'?{content:"import test from 'node:test';import assert from 'node:assert/strict';"+
    "import {increment} from './counter.mjs';test('negative',()=>assert.equal(increment(-1),0))"}:
    phase==='IMPLEMENT'?{files:{'src/counter.mjs':++count===1?'export const increment=x=>x-1':
      'export const increment=x=>x+1'}}:{approved:true,reason:'已复核'}
  return {model,threadModel:model,rerouted:false,harness:'native-v1',input:33,output:17,text:JSON.stringify(reply)}
}
const other=join(home,'other')
await mkdir(join(other,'.maoe-independent'),{recursive:true,mode:0o700})
function service(id,folder){
  const fixture={driver,context:async()=>({id,owner:home,home:folder,linked:true}),
    remote:async()=>({full:'fixture/controller',repository:123,verified:true})}
  return engineeringService({execute:args=>engineer(args,fixture)})
}
const main=service('maoe',home),wrong=service('other',other)
const send=result=>process.stdout.write(JSON.stringify(result)+'\n')
send({key})
try{
  for await(const line of createInterface({input:process.stdin})){
    const {api,body,otherWindow}=JSON.parse(line)
    assert.ok(!JSON.stringify(body).includes(note))
    try{
      assert.ok(['intake','engineer'].includes(api))
      if(otherWindow)assert.ok(api==='engineer'&&body.action==='history')
      const target=otherWindow?wrong:api==='intake'?intake:main
      const result=await target.request(body)
      assert.ok(!JSON.stringify(result).includes(note))
      send({result,calls})
    }catch(e){send({error:e.code??'FAILED',calls})}
  }
}finally{
  await Promise.all([main.close(),wrong.close()])
}
