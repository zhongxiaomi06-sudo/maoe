// The controller selects the project. Arguments never contain a contract or source.
import {engineer} from '../web/engineering-loop.mjs'
import {labEntry} from '../web/lab-entry.mjs'

process.umask(0o077)
const [action,approval,...extra]=process.argv.slice(2)
const controller=new AbortController()
for(const name of ['SIGINT','SIGTERM'])process.on(name,()=>controller.abort())
console.log=()=>{}
try{
  if(process.env.MAOE_LINKED!=='1'||extra.length||
    (['preview','history'].includes(action)?approval!==undefined:!approval))throw Error()
  await labEntry(import.meta.url,'order')
  let input
  if(action==='preview'||action==='replay'){
    let text=''
    for await(const value of process.stdin.setEncoding('utf8')){
      text+=value
      if(Buffer.byteLength(text)>32000)throw Error()
    }
    input=JSON.parse(text)
  }
  const result=await engineer({action,input,approval,signal:controller.signal})
  process.stdout.write(JSON.stringify(result)+'\n')
  if(action==='platform'&&!result.evidence?.canAccept)process.exitCode=2
  if(action==='replay'&&!result.localReplay?.ok)process.exitCode=2
  if(['run','resume','accept'].includes(action)&&!['accepted','needs_review'].includes(result.status))
    process.exitCode=1
}catch(e){
  const code=/^[A-Z_]{2,40}$/.test(e?.code)?e.code:'INPUT'
  process.stdout.write(JSON.stringify({status:'error',code})+'\n')
  process.exitCode=1
}
