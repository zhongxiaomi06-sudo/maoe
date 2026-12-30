// Durable receipts only. Source, model messages, prompts and platform payloads
// are kept in memory, never in browser storage or the persistent queue.
import {lstat,mkdir,readFile,realpath,rename,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {randomUUID} from 'node:crypto'
import {invoke,inspect,develop,sha,validId,safeText,requireState} from './card-project.mjs'

const active=row=>['queued','running'].includes(row.state)
const codeOf=e=>typeof e?.code==='string'&&/^[A-Z_0-9]{2,40}$/.test(e.code)?e.code:'FAILED'
const now=()=>new Date().toISOString()
const modes=['local','platform','develop']
const externalLimit=5
const maxBatch=40
const budgets={local:180_000,platform:960_000,develop:1_020_000}
const ready=(engine,id)=>engine.profiles.some(p=>p.id===id&&p.ready)

export async function createProjects({dir,engine,occupied=()=>false,adapter=invoke}){
  await mkdir(dir,{mode:0o700,recursive:true})
  const info=await lstat(dir)
  requireState(info.isDirectory()&&info.uid===process.getuid()&&!(info.mode&0o077)&&await realpath(dir)===dir,'STORAGE')
  const file=join(dir,'queue.json')
  const running=new Map(), pending=[], approvals=new Map()
  let history=[],closed=false,saving=Promise.resolve(),failure=false
  let inventoryPromise
  function save(){
    const body=JSON.stringify({schema:1,history})
    const action=saving.then(async()=>{
      const tmp=file+'.'+randomUUID()
      await writeFile(tmp,body,{flag:'wx',mode:0o600})
      await rename(tmp,file)
    })
    saving=action.catch(()=>{failure=true})
    return action
  }
  try {
    const s=await lstat(file)
    requireState(s.isFile()&&s.nlink===1&&s.size<12*1024*1024,'STORAGE')
    const data=JSON.parse(await readFile(file,'utf8'))
    requireState(data.schema===1&&Array.isArray(data.history)&&data.history.every(r=>validId(r.id)&&modes.includes(r.mode)),'STORAGE')
    history=data.history
    for(const row of history.filter(active)){
      row.state='blocked';row.code='INTERRUPTED';row.finished=now()
      // Do not replay external requests with uncertain usage or writes.
    }
    await save()
  }catch(e){if(e.code!=='ENOENT')throw e}

  async function inventory(){
    if(!inventoryPromise)inventoryPromise=adapter('inventory').then(data=>{
      const rows=data?.projects
      requireState(Array.isArray(rows)&&data.total===rows.length&&rows.every(r=>validId(r.id)&&
        typeof r.name==='string'&&typeof r.bound==='boolean')&&new Set(rows.map(r=>r.id)).size===rows.length,'INVENTORY')
      return rows.map(({id,name,bound})=>({id,name,bound}))
    }).finally(()=>{inventoryPromise=undefined})
    return inventoryPromise
  }
  const writing=()=>history.some(r=>r.mode==='develop'&&active(r))
  const busy=()=>running.size>0||pending.length>0
  async function run(item,controller){
    const {row,goal}=item
    const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(budgets[row.mode])])
    const step=async phase=>{
      signal.throwIfAborted()
      row.phase=phase
      await save()
      signal.throwIfAborted()
    }
    const call=(action,path,input)=>adapter(action,row.id,path,input,signal)
    const snapshot=async()=>inspect(await call('check'))
    const ask=async(id,phase,prompt)=>{
      signal.throwIfAborted()
      requireState(row.usage.length<externalLimit,'LIMIT')
      const receipt={id,phase,at:now(),known:false}
      row.usage.push(receipt)
      await step(phase)
      const answer=await engine.dispatch(id,prompt,signal)
      if(Number.isSafeInteger(answer.input)&&answer.input>0&&Number.isSafeInteger(answer.output)&&answer.output>0)
        Object.assign(receipt,{known:true,input:answer.input,output:answer.output})
      receipt.model=answer.model
      await save()
      signal.throwIfAborted()
      requireState(!answer.code,codeOf(answer))
      requireState(receipt.known&&typeof answer.text==='string','UNKNOWN_USAGE')
      return answer.text
    }
    try {
      row.state='running'
      await step('local')
      const {index,receipt}=await snapshot()
      row.local=receipt
      if(row.mode==='platform'){
        await step('verify')
        const verified=await call('verify')
        requireState(verified.exitCode===0,'VERIFY')
        await step('status')
        requireState((await call('status')).clean===true,'UNSYNCED')
        requireState((await snapshot()).receipt.version===receipt.version,'CHANGED')
        row.platform={exitCode:0,version:receipt.version}
      }else if(row.mode==='develop'){
        row.change=await develop({index,goal,ask,writer:row.writer,reviewer:row.reviewer,
          commit:async(path,expected,content)=>{
            await step('write')
            requireState((await snapshot()).receipt.version===receipt.version,'CHANGED')
            const changed=await call('write',path,{expected,content})
            requireState(changed.applied&&changed.sha256===sha(content),'WRITE')
          }})
        await step('retest')
        const after=await snapshot()
        requireState(after.index.size===index.size&&[...index].every(([p,f])=>
          after.index.get(p)?.sha256===(p===row.change.path?row.change.after:f.sha256)),'CHANGED')
        row.retest=after.receipt
      }
      signal.throwIfAborted()
      row.state=row.mode==='develop'?'pending_sync':'tested'
      row.phase='done'
    }catch(e){
      row.code=signal.aborted?(controller.signal.aborted?'CANCELLED':'TIMEOUT'):codeOf(e)
      row.state='blocked'
      if(e.issue)row.issue=e.issue
    }finally{
      row.finished=now()
      await save()
    }
  }
  function pump(){
    while(!closed&&!failure&&running.size<3){
      // Shared platform preview and model providers each have one slot.
      const pick=pending.findIndex(({row})=>row.mode==='local'||
        ![...running.values()].some(x=>x.mode===row.mode))
      if(pick<0)return
      const [item]=pending.splice(pick,1)
      const {key,mode}=item.row
      const controller=new AbortController()
      const done=run(item,controller).catch(()=>{failure=true}).finally(()=>{
        running.delete(key)
        pump()
      })
      running.set(key,{controller,done,mode})
    }
  }
  function validate(value,projects){
    const {ids,mode,goal}=value
    requireState(modes.includes(mode)&&Array.isArray(ids)&&ids.length>0&&ids.length<=maxBatch&&
      new Set(ids).size===ids.length&&ids.every(validId))
    requireState(ids.every(id=>projects.some(p=>p.id===id&&p.bound)),'UNBOUND')
    if(mode!=='develop')return {mode,ids}
    requireState(typeof goal==='string'&&goal.trim()&&goal.length<=640)
    safeText(goal)
    const writer='codex',reviewer='deepseek'
    requireState(ready(engine,writer)&&ready(engine,reviewer),'ROUTES')
    return {mode,ids,goal:goal.trim(),writer,reviewer}
  }
  async function request(value){
    requireState(!closed&&!failure,'CLOSED')
    requireState(value&&typeof value==='object')
    const {action}=value
    if(action==='list'||action==='history'){
      const projects=action==='list'?await inventory():undefined
      return {projects,history:structuredClone(history),busy:busy(),
        routes:engine.profiles.map(({id,ready,model})=>({id,ready,model}))}
    }
    if(action==='stop'){
      const target=history.find(r=>r.key===value.key&&active(r))
      requireState(target,'STALE')
      const task=running.get(value.key)
      if(task)task.controller.abort()
      else {
        const i=pending.findIndex(x=>x.row.key===value.key)
        requireState(i>=0,'BUSY')
        pending.splice(i,1)
        Object.assign(target,{state:'blocked',code:'CANCELLED',finished:now()})
        await save()
      }
      return {ok:true}
    }
    requireState(['prepare','start'].includes(action))
    const projects=await inventory()
    requireState(!closed&&!failure,'CLOSED')
    const job=validate(value,projects)
    const {mode,ids,goal,writer,reviewer}=job
    if(action==='prepare'){
      requireState(mode==='develop')
      for(const [k,v] of approvals)if(v.until<Date.now()||approvals.size>=20)approvals.delete(k)
      const ticket=randomUUID()
      approvals.set(ticket,{signature:sha(JSON.stringify(job)),until:Date.now()+300000})
      return {ticket,writer,reviewer,maxCalls:externalLimit*ids.length}
    }
    if(mode==='develop'){
      const approval=approvals.get(value.ticket)
      approvals.delete(value.ticket)
      requireState(approval?.until>Date.now()&&approval.signature===sha(JSON.stringify(job)),'APPROVAL')
      requireState(!occupied(),'BUSY')
    }
    requireState(!history.some(r=>active(r)&&ids.includes(r.id)),'BUSY')
    requireState(pending.length+running.size+ids.length<=maxBatch,'LIMIT')
    const batch=randomUUID()
    const rows=ids.map(id=>({key:randomUUID(),batch,group:'douyin',id,mode,state:'queued',phase:'queue',
      writer,reviewer,goalHash:goal&&sha(goal),started:now(),usage:[]}))
    history=[...rows,...history.filter(active),...history.filter(r=>!active(r)).slice(0,500)]
    await save()
    requireState(!closed&&!failure,'CLOSED')
    pending.push(...rows.map(row=>({row,goal})))
    pump()
    return {batch,count:rows.length}
  }
  return {request,writing,busy,async close(){
    closed=true;approvals.clear()
    for(const item of pending.splice(0))Object.assign(item.row,{state:'blocked',code:'INTERRUPTED',finished:now()})
    for(const task of running.values())task.controller.abort()
    await Promise.allSettled([...running.values()].map(t=>t.done))
    await save()
  }}
}
