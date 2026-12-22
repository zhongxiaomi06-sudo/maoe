// Private MAOE host adapter. The creative model never receives the key, URL,
// CLI output, or a capability to purchase another task.
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import {createHash} from 'node:crypto'
import {readFile,writeFile,rename,mkdir,lstat} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {join,dirname,basename} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import {readKey} from './deepseek.mjs'
import {inspectFree3D,chooseFunding} from './ark-cost.mjs'
import {submitObject,queryObject,downloadObject} from './ark-seed3d.mjs'

const sha=b=>createHash('sha256').update(b).digest('hex')
const task='https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
const check=(ok,code)=>{if(!ok)throw Object.assign(Error(code),{code})}
const save=async(path,data)=>{
  const tmp=path+'.tmp'
  await writeFile(tmp,JSON.stringify(data)+'\n',{flag:'wx',mode:0o600})
  await rename(tmp,path)
}
export async function useArk(action,secret){
  const resolve=createRequire(new URL('../native/runtime/package.json',import.meta.url))
  const {parseCredentialsDocument,renderFlatLayoutMigration}=await import(pathToFileURL(resolve.resolve('@deepseek-ai/dsh-credentials-local')))
  const parse=(t,p)=>parseCredentialsDocument(renderFlatLayoutMigration(t)??t,p)
  const key=secret?await secret('ARK_API_KEY'):await readKey(parse,'ARK_API_KEY')
  check(key&&key.length>12,'ARK_AUTH')
  const inspect=()=>inspectFree3D(hash=>hash===sha(key))
  const request=(url,options)=>{
    check((url===task&&options.method==='POST')||(url===task+'?page_size=1'&&options.method==='GET')||
      (url.startsWith(task+'/')&&/^cgt-[a-zA-Z0-9_-]{1,100}$/.test(url.slice(task.length+1))&&options.method==='GET'),'ENDPOINT')
    return fetch(url,{...options,redirect:'error',headers:{...options.headers,authorization:'Bearer '+key}})
  }
  return action({inspect,request})
}
export function quota(secret){return useArk(({inspect})=>inspect(),secret)}
// A denial is eligible for the subscription-based modeller only after
// reconciling the provider's empty task list and unchanged quota. Never
// silently retry a create or substitute on timeout or lost acknowledgement.
export async function rejectedOrder(dir){
  const state=JSON.parse(await readFile(join(dir,'checkpoint.json'),'utf8')).payload
  const last=state.events.filter(e=>e.node_id==='object'&&e.type==='worker_failed').at(-1)
  if(last?.code!=='DENIED_ACCESSDENIED'||existsSync(join(dir,'asset.json')))return false
  const hash=sha(await readFile(join(dir,'reference.png')))
  const hold=JSON.parse(await readFile(join(dirname(dir),'.spatial-ledger','seed3d-'+hash+'.json'),'utf8'))
  check(hold.hash===hash&&hold.run===basename(dir),'ORDER_CHANGED')
  return useArk(async({request,inspect})=>{
    const res=await request(task+'?page_size=1',{method:'GET',signal:AbortSignal.timeout(10000)})
    const body=await res.json()
    check(res.ok&&body.total===0&&Array.isArray(body.items)&&!body.items.length&&
      (await inspect()).remaining===hold.offer.remaining,'UNCERTAIN_SUBMIT')
    return true
  })
}

// A single durable reservation per source. Partial failures can only poll
// the already accepted ID. A crash before persisting it stops further spend.
export async function objectOrder(dir,{inspect,request,submit=submitObject,query=queryObject,download=downloadObject}){
  const image=await readFile(join(dir,'reference.png'))
  const hash=sha(image)
  const ledger=join(dirname(dir),'.spatial-ledger')
  await mkdir(ledger,{mode:0o700,recursive:true})
  check((await lstat(ledger)).isDirectory(),'LEDGER')
  const lock=join(ledger,'seed3d-'+hash+'.json')
  const receipt=join(dir,'asset.json')
  const dest=join(dir,'object.glb')
  if(!existsSync(receipt)){
    check(!existsSync(lock),'UNCERTAIN_SUBMIT')
    const offer=await inspect()
    // One output per approval. Leave at least a second output in reserve.
    const reserved=2*offer.estimateTokens
    const funding=chooseFunding({provider:'ark',model:offer.model,freeTokens:offer.remaining,maxTokens:reserved})
    check(funding==='free'&&offer.estimateTokens===30000,'NO_FREE_COVERAGE')
    const hold={run:basename(dir),hash,funding,reserved,offer}
    await writeFile(lock,JSON.stringify(hold),{flag:'wx',mode:0o600})
    const id=await submit(request,image)
    await save(receipt,{...hold,id,state:'accepted'})
  }
  const bill=JSON.parse(await readFile(receipt,'utf8'))
  const hold=JSON.parse(await readFile(lock,'utf8'))
  check(bill.hash===hash&&bill.run===basename(dir)&&bill.run===hold.run&&hold.hash===hash,'ORDER_CHANGED')
  check(bill.state!=='failed','GENERATION_FAILED')
  if(bill.state!=='downloaded'){
    const start=Date.now()
    for(;;){
      const status=await query(request,bill.id)
      if(status.status==='failed'){
        await save(receipt,{...bill,state:'failed'})
        check(false,'GENERATION_FAILED')
      }
      if(status.status==='succeeded'){
        if(!existsSync(dest))await download(status.url,dest)
        else check(false,'UNVERIFIED_ASSET')
        bill.tokens=status.tokens??null
        bill.sha256=sha(await readFile(dest))
        bill.state='downloaded'
        bill.after=await inspect().catch(()=>null)
        await save(receipt,bill)
        break
      }
      check(Date.now()-start<720000,'POLL_TIMEOUT')
      await wait(7000)
    }
  }
  check(sha(await readFile(dest))===bill.sha256,'ASSET_CHANGED')
  return {model:bill.offer.model,input:null,output:bill.tokens,artifact:'object.glb'}
}
export function acquire(dir){return useArk(ctx=>objectOrder(dir,ctx))}
