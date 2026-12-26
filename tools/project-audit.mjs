// CLI only, in the trusted controller. No root, executable, model, remote,
// credentials, permission files or arbitrary tool arguments from stdin.
import {homedir,userInfo} from 'node:os'
import {directory,registration} from '../web/lab-entry.mjs'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {inspectRegistered} from '../web/project-audit.mjs'

process.umask(0o077)
const [id,mode,expected,...other]=process.argv.slice(2)
const abort=new AbortController()
for(const name of ['SIGINT','SIGTERM'])process.on(name,()=>abort.abort())
try{
  const owner=userInfo().homedir
  if(homedir()!==owner||process.env.MAOE_LAB_ID||other.length||
    ![undefined,'--platform','--preview','--sandbox-preview','--local-test','--plan','--evidence','--preflight'].includes(mode)||
    (mode?!/^[a-f0-9]{64}$/.test(expected):expected!==undefined))throw Error()
  const host=await registration(join(owner,'.maoe-independent','intake','projects','maoe','project.json'))
  if(host.id!=='maoe'||host.parked!==false||host.identity!==await directory(host.root,false)||
    join(host.root,'tools','project-audit.mjs')!==fileURLToPath(import.meta.url))throw Error()
  const local=['--local-test','--plan','--evidence'].includes(mode)
  const request={owner,id,platform:!!mode&&!local&&mode!=='--preflight',preflight:mode==='--preflight',
    expected,preview:['--preview','--sandbox-preview'].includes(mode),
    sandboxOnly:mode==='--sandbox-preview',signal:abort.signal}
  if(local){
    let data=''
    for await(const chunk of process.stdin.setEncoding('utf8')){
      data+=chunk
      if(Buffer.byteLength(data)>24000)throw Error()
    }
    request[mode==='--plan'?'proposal':mode==='--evidence'?'evidence':'selection']=JSON.parse(data)
  }
  const result=await inspectRegistered(request)
  process.stdout.write(JSON.stringify(result)+'\n')
  if(result.status==='blocked')process.exitCode=2
}catch(e){
  const code=/^[A-Z_]{2,42}$/.test(e?.code)?e.code:'INPUT'
  process.stdout.write(JSON.stringify({status:'error',code})+'\n')
  process.exitCode=1
}
