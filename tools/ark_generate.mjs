import {labEntry} from '../web/lab-entry.mjs'
import {homedir} from 'node:os'
import {join} from 'node:path'
// Supervisor only. JSON on stdin, never an API key. Default is preview.
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import {readKey} from '../web/deepseek.mjs'
import {createMedia} from '../web/ark-media.mjs'
import {generator,mediaJob} from '../web/ark-generate.mjs'
import {ownerSecrets} from '../web/linked-models.mjs'
import {accountContext} from '../web/account-link.mjs'

const insist=(ok,code='INPUT')=>{if(!ok)throw Object.assign(Error(code),{code})}
async function readJob(linked){
  const parts=[]
  let size=0
  for await(const chunk of process.stdin){
    size+=chunk.length
    insist(size<=(linked?2_800_256:4096))
    parts.push(chunk)
  }
  let input
  try{input=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(parts)))}
  catch{insist(false)}
  insist(input?.action==='object'||size<=4096)
  return mediaJob(input,linked)
}

process.umask(0o077)
let lease
try{
  const linked=process.env.MAOE_LINKED==='1'
  insist(linked||process.env.MAOE_LINKED===undefined,'SCOPE')
  await labEntry(import.meta.url,linked?'order':'replay')
  const argv=process.argv.slice(2)
  insist(!argv.length||argv.length===2&&argv[0]==='--approve'&&/^[a-f0-9]{64}$/.test(argv[1]))
  const approved=argv[1]
  const job=await readJob(linked)
  const account=linked?await accountContext():undefined
  insist(!linked||account.linked===true,'SCOPE')
  if(linked)await (await import('../web/cloud-gate.mjs')).verifyProjectCloud(account,
    {hold:approved?lock=>{lease=lock}:undefined})
  const resolve=createRequire(new URL('../native/runtime/package.json',import.meta.url))
  const load=id=>import(pathToFileURL(resolve.resolve('@deepseek-ai/'+id)))
  const verify=async()=>{
    if(!account)return
    await lease?.verify()
    const now=await accountContext()
    insist(now.linked&&now.id===account.id&&now.home===account.home&&now.ledger===account.ledger,'SCOPE')
  }
  let secret
  if(account)secret=await ownerSecrets(load)
  else{
    const {parseCredentialsDocument,renderFlatLayoutMigration}=await load('dsh-credentials-local')
    const parse=(text,path)=>parseCredentialsDocument(renderFlatLayoutMigration(text)??text,path)
    secret=ref=>readKey(parse,ref)
  }
  if(job.action==='object'){
    const {linkedObject}=await import('../web/linked-object.mjs')
    await verify()
    console.log(JSON.stringify(await linkedObject({account,secret,media:job.media,approved})))
  }else{
    const dir=join(account?.home??homedir(),'.maoe-independent','ark','generation')
    const ledger=account?join(account.ledger,'generation'):dir
    const {status}=createMedia({dir,ledger,resolveKey:()=>secret('ARK_API_KEY')})
    console.log(JSON.stringify(await generator({dir,ledger,project:account?.id,status,verify}).run(job,approved)))
  }
}catch(e){
  console.error(['PENDING','CHANGED','QUOTA','INPUT','ARK_CLI','ROUTES','UNCERTAIN','STORAGE',
    'SCOPE','UNBOUND','BUSY','LOCK_UNAVAILABLE','MISSING_KEY','ARK_AUTH','ARK_IDENTITY'].includes(e?.code)?e.code:'STOP')
  process.exitCode=1
}finally{await lease?.release()}
