// Exercise the real host without opening any existing workspace. Uses fake
// providers unless --allow-paid is the only argument. No application data.
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {mkdtemp,rm,writeFile,mkdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
import {redactNames} from '../web/private-names.mjs'
import {startServer} from '../web/server.mjs'
import {verifyCode} from '../web/engineering.mjs'
const paid=process.argv.length===3&&process.argv[2]==='--allow-paid'
if(!paid&&process.argv.length!==2)throw Error('Invalid arguments')
const sandbox=await mkdtemp(join(tmpdir(),'maoe-trial-'))
const fixture=['deepseek','kimi','codex'].map(id=>({
  id,provider:'test-'+id,model:'test-'+id,via:'offline',ready:true,name:id,
  async call(){return {text:id==='deepseek'?'[{"input":[1,0],"expected":1},{"input":[],"expected":0}]':
    'function solve(input){return input.filter(x=>Number.isInteger(x)&&x>0).length}',input:12,output:4}}
}))
const held=[{input:[2,0,-1,'3',2.5,4],expected:2},{input:[true,null,{},[],9,9,4.2],expected:2},
  {input:['42',-5,0],expected:0},{input:[8,2,6,3],expected:4}]
const input={kind:'auto',goal:'写一个 JavaScript 纯函数 solve(input)，输入是由任意 JSON 值组成的数组，输出其中正整数的个数。只统计数值，不转换字符串、布尔值或其他类型。空数组返回 0。',context:'',review:false,repair:true}
const scope={space:randomUUID(),project:randomUUID()}
let host
try{
  host=await startServer({port:0,paid:true,fixture:paid?undefined:fixture,deliveryDir:sandbox})
  assert.equal(host.status.delivery,true)
  const url=new URL('api/delivery',host.url)
  const headers={'content-type':'application/json','x-maoe-request':'delivery',origin:url.origin}
  const api=async p=>{
    const res=await fetch(url,{method:'POST',headers,body:JSON.stringify({...scope,...p}),redirect:'error'})
    const obj=await res.json()
    if(!res.ok)throw Error(obj.error)
    return obj
  }
  const {ticket,plan}=await api({action:'preview',input})
  assert.equal(plan.limit,3)
  const routes=plan.pipeline.filter(s=>s.route).map(s=>s.route.id)
  assert.deepEqual(routes,['deepseek','codex','codex'])
  const {id}=await api({action:'start',ticket})
  await assert.rejects(api({action:'start',ticket}),/STALE/)
  let r
  for(let i=0;i<460;i++){
    r=await api({action:'get',id})
    if(r.status!=='running')break
    await delay(550)
  }
  console.log(paid?'live':'offline',r.status,r.code,r.log.map(x=>[x.skill,x.route?.id,x.state,x.input,x.output]))
  assert.notEqual(r.status,'running')
  const extra=r.status==='complete'?await verifyCode(r.work.files[0].content,held):null
  const report={mode:paid?'live':'offline',host:host.status,run:r,independent:{cases:held,ok:extra?.ok??null,report:extra?.report??null}}
  const data=JSON.stringify(report,null,2)+'\n'
  if(redactNames(data)!==data||/\/Users\/|[\w-]+@[\w.-]+|Bearer |sk-[\w-]{15,}/i.test(data))throw Error('Private material detected')
  if(paid){
    const dest=new URL('../docs/evidence/delivery/',import.meta.url)
    await mkdir(dest,{recursive:true})
    await writeFile(new URL(id+'.json',dest),data,{flag:'wx'})
    console.log('trial',id)
  }
  assert.equal(r.status,'complete')
  assert.equal(extra.ok,true)
  console.log(extra.report)
}finally{
  await host?.close()
  await rm(sandbox,{force:true,recursive:true})
}
