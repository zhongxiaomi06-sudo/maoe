import {join} from 'node:path'
import {mkdir,lstat,writeFile,readFile,rename} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import {voiceService,voiceModels,voicePayload,audioType} from './voice.mjs'
import {digest,fail} from './project-tools.mjs'
import {sanitizeText} from './research-sources.mjs'
const ensure=(ok,code='INPUT')=>{if(!ok)fail(code)}
const nameOK=s=>typeof s==='string'&&/^[\w-]{2,128}$/.test(s)
const publicCodes=new Set(['INPUT','MISSING','STALE','BUSY','CHANGED','STORAGE','UNCERTAIN','MISSING_KEY',
  'AUTH','QUOTA','RATE_LIMIT','NETWORK','LIMIT','UNAVAILABLE','TIMEOUT','PROTOCOL','CANCELLED'])
const get=async path=>{
  try{
    const stat=await lstat(path)
    ensure(stat.isFile()&&stat.nlink===1&&stat.uid===process.getuid()&&!(stat.mode&0o077)&&stat.size<=4096,'STORAGE')
    return JSON.parse(await readFile(path,'utf8'))
  }catch(e){if(e.code!=='ENOENT')throw e}
}
async function store(path,data){
  const temp=path+'.'+randomUUID()
  await writeFile(temp,JSON.stringify(data),{mode:0o600,flag:'wx'})
  await rename(temp,path)
}

// Both the standalone owner API and approved studio actions use this library.
// Credentials, provider handles and local paths never enter the public response.
const inputFields=['content','audioId','speed','style','modelParams','genre','ext','emotionPath']
const only=(v,keys)=>ensure(Object.keys(v).every(k=>['action','sign',...keys].includes(k)))
function prepare(v){
  const p=v.modelParams??{}
  const style=v.style!=='auto'?v.style:
    p.instruct!==undefined?'4':p.lang!==undefined?'7':
    ['instruction','format','volume','sample_rate','pitch','language_hints'].some(k=>Object.hasOwn(p,k))?'5':
    p.cfg_value!==undefined||p.prompt_text!==undefined?'8':'2'
  const body=voicePayload({...v,style})
  for(const s of [body.content,p.instruct,p.instruction,p.emo_text,p.prompt_text]){
    if(s!==undefined)ensure(sanitizeText(s)===s,'INPUT')
  }
  ensure(body.style!=='4'||body.modelParams?.instruct)
  const {content,audioId,speed}=body
  // Preserve the cache already used by Studio, including interrupted jobs.
  const standard=body.style==='2'&&!body.genre&&!body.modelParams
  const id=digest(JSON.stringify(standard?[content,audioId,speed,'2']:body))
  // Provider documentation distinguishes visible text from billable units.
  // Reserve UTF-8 bytes conservatively. The supplier owns final settlement.
  return {body,id,characters:[...content].length,reserve:Buffer.byteLength(content,'utf8')}
}

export function createSpeech({dir,isConfigured,resolveSecret,saveSecret,fetchImpl,delay}){
  const controller=new AbortController()
  const signal=controller.signal
  let busy=false
  const file=(id,extension)=>join(dir,id+'.'+extension)
  async function openService(sign){
    let secret=sign
    if(secret===undefined){
      try{secret=await resolveSecret()}catch{fail('MISSING_KEY')}
    }
    ensure(typeof secret==='string'&&/^[\x21-\x7e]{8,256}$/.test(secret),'MISSING_KEY')
    return {secret,service:voiceService({resolveSecret:()=>secret,fetchImpl,delay})}
  }
  async function lookup(id){
    try{
      const stat=await lstat(dir)
      ensure(stat.isDirectory()&&stat.uid===process.getuid()&&!(stat.mode&0o077),'STORAGE')
    }catch(e){if(e.code==='ENOENT')return;throw e}
    const entry=await get(file(id,'json'))
    if(entry!==undefined)ensure(entry&&typeof entry==='object'&&!Array.isArray(entry),'STORAGE')
    return entry
  }
  async function cached(id,entry){
    const {format,sha}=entry
    ensure(['wav','mp3'].includes(format),'STORAGE')
    const path=file(id,format),stat=await lstat(path)
    ensure(stat.isFile()&&stat.uid===process.getuid()&&!(stat.mode&0o077)&&stat.nlink===1&&stat.size<=12*1024*1024,'CHANGED')
    const bytes=await readFile(path)
    ensure(digest(bytes)===sha&&audioType(bytes,format==='wav'?'audio/wav':'audio/mpeg')===format,'CHANGED')
    return {bytes,format,source:'cache'}
  }
  async function take(v,studio=false){
    ensure(!busy,'BUSY')
    ensure(!signal.aborted,'CANCELLED')
    const {id,body,characters,reserve}=prepare(v)
    if(!studio)ensure(v.id===id,'STALE')
    busy=true
    try{
      const prior=await lookup(id)
      const finish=({bytes,format,source})=>studio?
        {file:file(id,format),format,characters,cached:source==='cache'}:
        {audio:bytes.toString('base64'),format,characters,source}
      if(prior?.done===true)return finish(await cached(id,prior))
      if(prior)ensure(nameOK(prior.taskId),'UNCERTAIN')
      else if(!studio)ensure(Number.isSafeInteger(v.approvedCharacters)&&v.approvedCharacters>=reserve,'QUOTA')
      const {secret,service}=await openService(v.sign)
      ensure(!JSON.stringify(body).includes(JSON.stringify(secret).slice(1,-1)))
      const receipt=file(id,'json')
      let media
      if(prior){
        ensure(!prior.taskId.includes(secret),'UNCERTAIN')
        media=await service.collect(prior.taskId,signal,body.style)
      }else{
        await mkdir(dir,{mode:0o700,recursive:true})
        ensure(!(await lookup(id)),'BUSY')
        ensure(!signal.aborted,'CANCELLED')
        await writeFile(receipt,'{"pending":true}',{mode:0o600,flag:'wx'})
        media=await service.render(body,signal,async taskId=>{
          ensure(nameOK(taskId)&&!taskId.includes(secret),'PROTOCOL')
          await store(receipt,{taskId})
        })
      }
      const {bytes,format}=media
      const path=file(id,format),temp=path+'.'+randomUUID()
      await writeFile(temp,bytes,{mode:0o600,flag:'wx'})
      await rename(temp,path)
      await store(receipt,{done:true,format,sha:digest(bytes)})
      return finish({...media,source:prior?'resume':'new'})
    }finally{busy=false}
  }
  async function request(v){
    ensure(!signal.aborted,'CANCELLED')
    ensure(v&&typeof v==='object'&&!Array.isArray(v))
    if(v.action==='status'){
      only(v,[])
      ensure(v.sign===undefined)
      let configured=false
      try{configured=await isConfigured()===true}catch{fail('UNAVAILABLE')}
      return {configured,models:voiceModels}
    }
    if(v.action==='speakers'){
      only(v,['page','pageSize'])
      const service=voiceService({fetchImpl,delay,resolveSecret:async()=>(await openService(v.sign)).secret})
      return service.speakers({page:v.page,pageSize:v.pageSize},signal)
    }
    if(v.action==='connect'){
      only(v,['saveLocally'])
      ensure(v.saveLocally===true&&typeof saveSecret==='function'&&typeof v.sign==='string')
      ensure(!busy,'BUSY')
      busy=true
      try{
        ensure(await isConfigured()===false,'STALE')
        const {service,secret}=await openService(v.sign)
        await service.speakers({page:1,pageSize:1},signal)
        ensure(!signal.aborted&&await isConfigured()===false,'STALE')
        await saveSecret(secret)
        ensure(await isConfigured()===true,'STORAGE')
        return {configured:true}
      }finally{busy=false}
    }
    if(v.action==='quote'){
      only(v,inputFields)
      ensure(v.sign===undefined)
      const {id,characters,reserve,body}=prepare(v)
      const prior=await lookup(id)
      if(prior?.done===true)await cached(id,prior)
      return {id,characters,reserve,style:body.style,cached:prior?.done===true,
        pending:!!nameOK(prior?.taskId),uncertain:!!prior&&!prior.done&&!nameOK(prior.taskId)}
    }
    ensure(v.action==='render')
    only(v,[...inputFields,'id','approvedCharacters'])
    return take(v)
  }
  const safe=fn=>async v=>{
    try{return await fn(v)}catch(e){fail(publicCodes.has(e.code)?e.code:'STORAGE')}
  }
  return {request:safe(request),studioTake:safe(v=>take(v,true)),close:()=>controller.abort()}
}
