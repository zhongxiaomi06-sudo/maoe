// Explicit paid smoke run. No source files, runtime history, or private inputs in this question.
import {startServer} from '../web/server.mjs'
import {mkdir,writeFile} from 'node:fs/promises'
if(process.argv.length!==3 || process.argv[2]!=='--allow-paid')throw Error('需显式传入 --allow-paid 才会发出请求')
const input={
  text:'我们试用了两种工作方式。甲组 10 人中 8 人按时交稿，乙组 20 人中 14 人按时交稿。所以乙组更高效，应该立即让所有人改用乙组的做法。',
  request:'核对这个判断，保留原始数字。区分按时人数、按时率与效率，给出一个可以采取的下一步。'
}
const server=await startServer({port:0,paid:true})
try{
  const url=new URL('/api/council',server.url)
  const headers={'x-maoe-request':'council'}
  const {profiles,ticket}=await (await fetch(url,{headers})).json()
  if(!profiles?.every(p=>p.ready))throw Error('入口不完整，未开始')
  const response=await fetch(url,{method:'POST',headers:{...headers,Origin:url.origin,
      'content-type':'application/json','x-maoe-ticket':ticket},body:JSON.stringify(input)})
  if(!response.ok)throw Error('会审未启动 '+response.status)
  let carry='',complete
  const decoder=new TextDecoder()
  for await(const chunk of response.body) {
    carry+=decoder.decode(chunk,{stream:true})
    const events=carry.split('\n')
    carry=events.pop()
    for(const line of events){
      if(!line)continue
      const msg=JSON.parse(line)
      if(msg.event==='start')console.log('start',msg.sequence,msg.id,msg.phase)
      if(msg.event==='result'){
        const {id,code,input,output,ms,childId}=msg.row
        console.log('returned',id,code||'OK',input,output,ms,childId)
      }
      if(msg.event==='complete')complete=msg
    }
  }
  if(!complete)throw Error('会审返回不完整。请核查账单，切勿盲目重试。')
  const path=new URL('../docs/evidence/council/',import.meta.url)
  await mkdir(path,{recursive:true})
  const record={when:new Date().toISOString(),host:server.status,profiles,input,complete}
  const file=new URL(complete.run+'.json',path)
  await writeFile(file,JSON.stringify(record,null,2)+'\n',{flag:'wx'})
  console.log(complete.status,complete.run)
  if(complete.status!=='complete')process.exitCode=2
}finally{await server.close()}
