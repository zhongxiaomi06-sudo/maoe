// The launcher sets HOME to the project. Only a checked controller can select
// the owner profile. No credential path or value comes from a browser request.
import {basename,dirname,join} from 'node:path'
import {homedir} from 'node:os'
import {lstat,realpath} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {directory,registration} from './lab-entry.mjs'
import {sameDocumentIndex} from './doc-index.mjs'

const controller=dirname(dirname(fileURLToPath(import.meta.url)))
const check=ok=>{if(!ok)throw Object.assign(Error('SCOPE'),{code:'SCOPE'})}
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
let active
export const accountHome=()=>active?.owner??homedir()
export const accountLedger=()=>active?.ledger??join(homedir(),'.maoe-independent','ark')

export async function verifyAccount(env,root){
  const {HOME:home,MAOE_LAB_ID:lab,MAOE_LINKED:flag}=env
  const id=lab??'maoe',base=join(home,'.maoe-independent')
  const fallback={id,home,owner:home,linked:false}
  if(env.MAOE_TEST_HOME||lab&&flag!=='1')return fallback
  check(!lab||(/^[a-z][a-z0-9_-]{1,60}$/.test(lab)&&lab!=='maoe'&&
    env.MAOE_LAB_MODELS==='1'&&/^2\d{4}$/.test(env.MAOE_LAB_PORT)))
  const owner=lab?dirname(dirname(dirname(home))):home
  const main=join(owner,'.maoe-independent'),links=join(main,'accounts'),file=join(links,id+'.json')
  if(!flag&&!await exists(file))return fallback
  check(!flag||flag==='1')
  const port=lab?Number(env.MAOE_LAB_PORT):0
  const projects=join(main,'intake','projects'),master=join(projects,id)
  await Promise.all([main,links,join(main,'intake'),projects,master].map(p=>directory(p)))
  const [record,p]=await Promise.all([registration(file),registration(join(master,'project.json'))])
  if(!flag&&record.controller!==root)return fallback
  check(!Object.hasOwn(p,'activationRequired')&&!await exists(join(main,'registry-migrations',id,'pending')))
  check(record.controller===root&&await realpath(root)===root&&record.id===id&&record.port===port&&
    record.identity===p.identity&&p.id===id&&p.parked===false&&p.identity===await directory(p.root,false))
  if(lab){
    const labs=join(owner,'.maoe-labs'),folder=join(labs,lab)
    check(home===join(folder,'home')&&basename(folder)===id)
    const registry=join(base,'intake','projects'),local=join(registry,id)
    await Promise.all([labs,folder,home,base,join(base,'intake'),registry,local].map(p=>directory(p)))
    const b=await registration(join(folder,'binding.json'))
    const copy=await registration(join(local,'project.json'))
    check(b.controller===root&&b.id===id&&b.port===port&&b.identity===p.identity&&
      copy.id===id&&copy.parked===false&&copy.identity===p.identity&&copy.root===p.root&&
      JSON.stringify(copy.include)===JSON.stringify(p.include)&&
      !Object.hasOwn(copy,'activationRequired')&&sameDocumentIndex(p,copy)&&
      Array.isArray(copy.references)&&!copy.references.length)
  }else check(p.root===root)
  // A migrated owner may have an outstanding reservation in the former store.
  // Share that ledger in place, never fork its counters into the project HOME.
  let ledger=join(main,'ark')
  let mediaLedger=join(main,'records','ark-media')
  const location=join(links,'.ledger.json')
  if(await exists(location)){
    ledger=(await registration(location)).directory
    check(typeof ledger==='string'&&ledger.startsWith(owner+'/')&&ledger.endsWith('/.maoe/ark'))
    await directory(ledger)
    const legacy=join(owner,'.maoe-deliveries','ark-media')
    if(await exists(legacy)){
      await directory(legacy)
      mediaLedger=legacy
    }
  }
  return {id,home,owner,linked:true,ledger,mediaLedger}
}

export async function accountContext(){
  const context=await verifyAccount(process.env,controller)
  if(active)check(context.linked&&context.owner===active.owner&&context.id===active.id&&context.ledger===active.ledger)
  if(context.linked)active=context
  return context
}
