// The order contains the actual reference bytes. No project path, model-chosen
// target, raw bearer or external asset URL is accepted at this boundary.
import {createHash} from 'node:crypto'
import {join} from 'node:path'
import {mkdir,writeFile,readFile,lstat,unlink} from 'node:fs/promises'
import {objectOrder,useArk} from './spatial-asset.mjs'
import {directory,registration} from './lab-entry.mjs'

const check=(ok,code)=>{if(!ok)throw Object.assign(Error(code),{code})}
const sha=b=>createHash('sha256').update(b).digest('hex')
const model='doubao-seed3d-2-0-260328'
const reserve=60000
const save=(path,data)=>writeFile(path,data,{flag:'wx',mode:0o600})
async function folder(path){
  await mkdir(path,{recursive:true,mode:0o700})
  await directory(path)
}

export async function linkedObject({account,secret,media,approved},provider=useArk){
  check(account.linked&&typeof media==='string'&&media.length<=2800000,'INPUT')
  const image=Buffer.from(media,'base64')
  check(image.toString('base64')===media&&image.length>44&&
    image.toString('hex',0,8)==='89504e470d0a1a0a'&&image.toString('ascii',12,16)==='IHDR'&&
    [16,20].every(i=>image.readUInt32BE(i)>0&&image.readUInt32BE(i)<=4096),'INPUT')
  const key=await secret('ARK_API_KEY')
  check(typeof key==='string'&&key.length>12,'ROUTES')
  const family=sha(key+model)
  const id=sha(JSON.stringify([account.id,family,sha(image)]))
  const info={action:'object',id,model,unit:'tokens',reserve}
  check(approved===undefined||approved===id,'CHANGED')
  return provider(async ctx=>{
    const quote=async()=>{
      const offer=await ctx.inspect()
      check(offer.model===model&&offer.estimateTokens===30000&&Number.isSafeInteger(offer.remaining)
        &&offer.remaining>=reserve,'QUOTA')
      return offer
    }
    if(approved===undefined){
      await quote()
      return {...info,preview:true}
    }
    const shared=join(account.ledger,'generation')
    const dir=join(account.home,'.maoe-independent','ark','generation',id)
    await folder(shared)
    await folder(dir)
    const hold=join(shared,family+'.hold')
    // A different project can never reuse the approval or bypass a pending
    // reservation. Only a persisted accepted job can resume, without POST.
    try{
      await save(hold,JSON.stringify(info))
    }catch(e){
      check(e.code==='EEXIST'&&(await registration(hold)).id===id,'PENDING')
      const prior=await registration(join(dir,'asset.json')).catch(()=>null)
      check(prior?.run===id&&prior.hash===sha(image)&&prior.id,'PENDING')
    }
    const lock=join(dir,'.poll')
    try{await save(lock,'')}catch{check(false,'PENDING')}
    try{
      const ref=join(dir,'reference.png')
      try{await save(ref,image)}catch(e){
        const st=await lstat(ref)
        check(e.code==='EEXIST'&&st.isFile()&&st.nlink===1&&st.size===image.length&&
          image.equals(await readFile(ref)),'CHANGED')
      }
      const result=await objectOrder(dir,{...ctx,inspect:quote})
      return {...info,received:true,reconcile:true,artifact:result.artifact}
    }finally{await unlink(lock)}
  },async ref=>{
    check(ref==='ARK_API_KEY'&&await secret(ref)===key,'CHANGED')
    return key
  })
}
