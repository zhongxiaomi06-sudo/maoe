// Offline evidence for individual Kimi calls. A transport receipt does not
// prove that the proposed files, tests, review or project have passed.
import {constants as C} from 'node:fs'
import {lstat,open} from 'node:fs/promises'
import {join} from 'node:path'
import {registration} from './lab-entry.mjs'
import {digest,insist,routes} from './studio-delegate.mjs'
import {kimiFailureLabel,kimiJournalLabel} from './kimi.mjs'
import {kimiTurnLabel} from './kimi-terminal.mjs'
import {caps} from './engineering-policy.mjs'

const positive=n=>Number.isSafeInteger(n)&&n>0
const exists=path=>lstat(path).then(()=>true,e=>{if(e.code==='ENOENT')return false;throw e})
const validNode=node=>typeof node==='string'&&/^(test|review|implement)-[1-9]\d?$/.test(node)
export async function privateText(file,max){
  const handle=await open(file,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const s=await handle.stat()
    insist(s.isFile()&&s.uid===process.getuid()&&s.nlink===1&&!(s.mode&0o077)&&s.size>0&&s.size<=max,'STORAGE')
    const bytes=await handle.readFile()
    insist(bytes.length===s.size,'CHANGED')
    return new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)
  }finally{await handle.close()}
}

export function checkPending(state){
  const p=state?.pending
  if(!p)return
  const last=state.steps?.at(-1)
  insist(last&&validNode(p.node)&&p.node===p.phase+'-'+state.steps.length&&
    p.phase===state.phase&&p.id===last.id&&p.node===last.node&&p.phase===last.phase,'STORAGE')
}

export async function readCodexReceipt(dir,step,prompt){
  const {node}=step,model=routes.director
  insist(validNode(node)&&step.id==='codex','STORAGE')
  const prefix=join(dir,node)
  const req=await registration(prefix+'.request.json')
  const receipt=await registration(prefix+'.receipt.json')
  const text=await privateText(prefix+'.txt',98304)
  const key=digest(JSON.stringify({model,prompt,deep:true}))
  insist(req.node===node&&req.model===model&&req.provider==='codex-cli'&&req.role==='director'&&
    req.deep===true&&req.key===key&&req.effort===undefined&&
    await privateText(prefix+'.task.md',caps.prompt)===prompt&&
    receipt.node===node&&receipt.model===model&&receipt.actual===model&&receipt.key===key&&
    receipt.harness==='native-v1'&&receipt.hash===digest(text)&&text.trim()&&
    Number.isSafeInteger(receipt.ms)&&receipt.ms>=0&&positive(receipt.input)&&positive(receipt.output)&&
    !await exists(prefix+'.failure.json'),'RECHECK')
  for(const field of ['hash','input','output','ms','model'])
    insist(step[field]===undefined||step[field]===receipt[field],'RECHECK')
  return {text,receipt}
}

export async function readKimiReceipt(dir,step,expectedPrompt){
  const {node}=step
  insist(validNode(node)&&step.id==='kimi','STORAGE')
  const prefix=join(dir,node),model=routes.builder
  const req=await registration(prefix+'.request.json')
  const prompt=await privateText(prefix+'.task.md',caps.prompt)
  const effort=step.effort
  insist(effort===undefined||effort==='low'&&step.phase==='implement','RECHECK')
  const key=digest(JSON.stringify({model,prompt,deep:true,effort}))
  insist(req.node===node&&req.key===key&&req.model===model&&req.deep===true&&req.effort===effort&&
    req.provider==='kimi-code-cli'&&req.role==='builder'&&prompt.startsWith(step.phase.toUpperCase()+' ')&&
    (expectedPrompt===undefined||expectedPrompt===prompt),'RECHECK')
  const receipt=await registration(prefix+'.receipt.json')
  const text=await privateText(prefix+'.txt',98304)
  insist(receipt.node===node&&receipt.key===key&&receipt.model===model&&receipt.harness==='kimi-code'&&receipt.effort===effort&&
    [model,'k3.1-pro'].includes(receipt.actual)&&positive(receipt.input)&&positive(receipt.output)&&
    Number.isSafeInteger(receipt.ms)&&receipt.ms>=0&&receipt.hash===digest(text)&&text.trim()&&
    !await exists(prefix+'.failure.json'),'RECHECK')
  for(const field of ['hash','input','output','ms','model']){
    if(step[field]!==undefined)insist(step[field]===receipt[field==='model'?'actual':field],'RECHECK')
  }
  return {text,receipt}
}

async function inspect(dir,step,pending,prompt){
  const prefix=join(dir,step.node)
  const [failure,receipt,output]=await Promise.all(['.failure.json','.receipt.json','.txt'].map(s=>exists(prefix+s)))
  if(!receipt){
    const record=failure?await registration(prefix+'.failure.json'):{}
    const info={result:output?'OUTPUT_ONLY':'MISSING_RECEIPT',
      meter:positive(record.input)||positive(record.output)?'PARTIAL':'UNKNOWN'}
    if(kimiFailureLabel(record.stage))info.stage=record.stage
    if(['PRESENT','ABSENT'].includes(record.journal))info.journal=record.journal
    if(info.journal==='PRESENT'){
      if(kimiJournalLabel(record.journalHint))info.journalHint=record.journalHint
      if(kimiTurnLabel(record.turnFailure))info.turnFailure=record.turnFailure
    }
    return info
  }
  if(failure||step.unconfirmed)return {result:'CONFLICT',meter:'UNKNOWN'}
  insist(pending||step.hash,'RECHECK')
  const {text}=await readKimiReceipt(dir,step,pending?await prompt():undefined)
  let value
  try{value=JSON.parse(text)}catch{}
  const shape=value&&typeof value==='object'&&!Array.isArray(value)&&(
    step.phase==='implement'?value.files&&typeof value.files==='object'&&!Array.isArray(value.files)&&
      Object.keys(value.files).length>0&&Object.values(value.files).every(f=>typeof f==='string'):
    step.phase==='test'?typeof value.content==='string':
      typeof value.approved==='boolean'&&typeof value.reason==='string')
  return {result:!shape?'INVALID_RESULT':pending?'VERIFIED_PENDING':'RECORDED',meter:'VERIFIED'}
}

export async function auditReceipts(dir,state,prompt){
  insist(state&&Array.isArray(state.steps)&&state.steps.length<=64,'STORAGE')
  insist(state.status!=='running','BUSY')
  const calls=[]
  for(const [i,step] of state.steps.entries()){
    if(step.id!=='kimi')continue
    insist(validNode(step.node)&&step.node===step.phase+'-'+(i+1),'STORAGE')
    let info
    try{info=await inspect(dir,step,state.pending?.node===step.node,prompt)}
    catch{info={result:'INVALID_RECEIPT',meter:'UNKNOWN'}}
    calls.push({step:i+1,phase:step.phase,...info})
  }
  return {status:'checked',readOnly:true,calls}
}
