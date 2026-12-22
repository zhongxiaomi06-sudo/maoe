// Private supervisor bridge to official Ark CLI. No browser or LLM receives
// an executable command, approval handle, credentials, or a remote asset URL.
import {createHash} from 'node:crypto'
import {execFile} from 'node:child_process'
import {mkdir,writeFile,lstat,readdir,realpath} from 'node:fs/promises'
import {dirname,join} from 'node:path'
import {accountHome} from './account-link.mjs'
import {arkIdentity} from './ark-cost.mjs'
import {sanitizeText} from './research-sources.mjs'

const presets={
  image:['image','CreateImageGeneration',2,'--size','2K','--image-count','1','--sequential','disabled'],
  movie:['video','CreateContentsGenerationsTasks',200000,'--resolution','720p','--duration','5','--wait'],
  sound:['audio','CreateContentsGenerations',600000,'--output-format','wav'],
}
const ensure=(ok,code)=>{if(!ok)throw Object.assign(Error(code),{code})}
const hash=b=>createHash('sha256').update(b).digest('hex')
export function mediaJob(input,linked=false){
  ensure(input&&typeof input==='object'&&!Array.isArray(input)&&
    Object.keys(input).length===2&&Object.hasOwn(input,'action'),'INPUT')
  const {action,prompt,media}=input
  if(action==='object'&&linked===true){
    ensure(Object.hasOwn(input,'media')&&typeof media==='string'&&media.length<=2_800_000,'INPUT')
    const bytes=Buffer.from(media,'base64')
    ensure(bytes.length>44&&bytes.toString('base64')===media&&
      bytes.toString('hex',0,8)==='89504e470d0a1a0a'&&bytes.toString('latin1',12,16)==='IHDR'&&
      bytes.toString('hex',bytes.length-12)==='0000000049454e44ae426082','INPUT')
    return {action,media}
  }
  ensure(typeof action==='string'&&Object.hasOwn(presets,action)&&Object.hasOwn(input,'prompt')&&
    typeof prompt==='string'&&prompt.trim()===prompt&&prompt.length>=2&&
    Buffer.byteLength(prompt)<=1500&&!/^[-@]/.test(prompt)&&!/[\x00-\x1f]|https?:|file:|--|\b[\w-]{28,}/i.test(prompt)&&
    sanitizeText(prompt)===prompt,'INPUT')
  return {action,prompt}
}
function cli(args,cwd){
  return new Promise((resolve,reject)=>execFile('/opt/homebrew/bin/arkcli',
    [...args,'--env','prod','--format','json'],{cwd,encoding:'utf8',timeout:720000,
      maxBuffer:1024*1024,killSignal:'SIGKILL',env:{HOME:accountHome(),PATH:'/opt/homebrew/bin:/usr/bin:/bin'}},
    (err,stdout)=>{
      if(!err)try{return resolve(JSON.parse(stdout))}catch{}
      reject(Object.assign(Error('ARK_CLI'),{code:'ARK_CLI'}))
    }))
}
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
async function privateDir(dir){
  if(!await exists(dir)){
    await privateDir(dirname(dir))
    await mkdir(dir,{mode:0o700}).catch(e=>{if(e.code!=='EEXIST')throw e})
  }
  const st=await lstat(dir)
  ensure(st.isDirectory()&&st.uid===process.getuid()&&!(st.mode&0o077)&&await realpath(dir)===dir,'STORAGE')
}
export function generator({status,dir,ledger=dir,project,verify=async()=>{},call=cli,identity=arkIdentity}){
  ensure(project===undefined||typeof project==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(project),'SCOPE')
  // One durable order per recipe. Only a local operator can reconcile an
  // outstanding CLI execution and release the family's reservation.
  async function preview(action){
    ensure(typeof action==='string'&&Object.hasOwn(presets,action),'INPUT')
    const [kind,target,reserve,...options]=presets[action]
    const ticket=await identity()
    const route=(await status()).find(r=>r.action===action)
    ensure(route?.adapter==='arkcli'&&/^doubao-[a-z0-9-]+$/.test(route.model),'ROUTES')
    ensure(Number.isSafeInteger(route.free)&&route.free>=reserve,'QUOTA')
    const flags=['--model',route.model,'--modality',kind,...options]
    const plan=await call(['+gen','MAOE',...flags,'--dry-run'])
    const item=plan?.steps?.[0]
    ensure(plan?.dry_run===true&&plan.effects?.network==='blocked'&&plan.steps?.length===1&&
      item.target===target&&item.payload?.model===route.model,'ROUTES')
    return {route,flags,reserve,ticket}
  }
  async function run(input,approved){
    const {action,prompt}=mediaJob(input)
    await verify()
    const {route,flags,reserve,ticket}=await preview(action)
    const recipe=hash(JSON.stringify([ticket,flags,prompt]))
    const id=project===undefined?recipe:hash(JSON.stringify([project,recipe]))
    const info={action,model:route.model,unit:route.unit,reserve,id}
    if(approved===undefined)return {...info,preview:true}
    ensure(approved===id&&ticket===await identity(),'CHANGED')
    await verify()
    await privateDir(dir)
    if(ledger!==dir)await privateDir(ledger)
    const folder=join(dir,id)
    const lock=join(ledger,hash(ticket+route.model)+'.hold')
    // A shared recipe tombstone survives reconciliation of the model hold.
    // It contains no prompt, asset path, owner or project name.
    const once=join(ledger,recipe+'.submitted')
    for(const path of new Set([once,folder,join(ledger,recipe)])){
      ensure(!await exists(path),'PENDING')
    }
    try{await writeFile(lock,JSON.stringify(info),{mode:0o600,flag:'wx'})}
    catch{ensure(false,'PENDING')}
    try{await writeFile(once,id,{mode:0o600,flag:'wx'})}
    catch{ensure(false,'PENDING')}
    await mkdir(folder,{mode:0o700})
    // Never retry a failed or timed-out media submission.
    await verify()
    await call(['+gen',prompt,...flags,'--save-to',folder],folder)
    const files=await readdir(folder,{withFileTypes:true})
    const suffix={image:/\.(png|jpg|jpeg|webp)$/i,movie:/\.mp4$/i,sound:/\.wav$/i}[action]
    const assets=files.filter(f=>f.isFile()&&suffix.test(f.name))
    ensure(assets.length===1&&(await lstat(join(folder,assets[0].name))).size>44,'UNCERTAIN')
    await writeFile(join(folder,'receipt.json'),JSON.stringify(info),{mode:0o600,flag:'wx'})
    return {...info,received:true,reconcile:true}
  }
  return {run}
}
