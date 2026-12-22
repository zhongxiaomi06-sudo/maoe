import {homedir} from 'node:os'
import {createHash,randomUUID} from 'node:crypto'
import {constants} from 'node:fs'
import {open} from 'node:fs/promises'
import {isAbsolute,join} from 'node:path'
import {assignments,compose,people,reviewResponse,selectSources} from './dialogue.mjs'
import {collectLocal,sanitizeText} from './research-sources.mjs'
import {searchPublic} from './research-web.mjs'

const fail=code=>{throw Object.assign(Error(code),{code})}
const timeLimit=30*60*1000
const copy=structuredClone
const size=s=>Buffer.byteLength(s)
const isActive=r=>r?.status==='running'
const recent=room=>room.rounds.at(-1)
const ids=(follow,person)=>follow&&person!=='all'?[person]:people
const message=(s,max)=>{
  if(typeof s!=='string'||!s.trim()||size(s)>max||s.includes('\0'))fail('INPUT')
  return s.trim()
}

export async function approvedRoots(){
  // Administrator-managed, exact local paths. Never writable through the Web API.
  let file
  try{
    file=await open(join(homedir(),'.maoe-independent','research-roots.json'),
      constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
    const stat=await file.stat()
    if(!stat.isFile()||stat.size>16000||stat.uid!==process.getuid()||(stat.mode&0o077))return []
    const roots=JSON.parse(await file.readFile('utf8'))
    return Array.isArray(roots)?roots.filter(x=>typeof x==='string'&&isAbsolute(x)).slice(0,48):[]
  }catch{return []}finally{await file?.close()}
}

export async function gather(text,roots,{local=collectLocal,web=searchPublic,signal}={}){
  const input=message(text,14500)
  const data=await local(input,{roots,signal,exact:true})
  const query=message(sanitizeText(data.query),9000)
  const publicData=await web(query,{signal})
  const clean=v=>({...v,excerpt:sanitizeText(v.excerpt),title:sanitizeText(v.title),locator:sanitizeText(v.locator)})
  const sources=selectSources(data.sources.map(clean),publicData.sources.map(clean))
  const notices=[...data.notices,...publicData.notices]
  if(!publicData.sources.length)notices.push('本轮未取得公开资料。')
  if(!data.sources.length)notices.push('本轮未取得本机材料。')
  const title=query.split('\n')[0].trim().replace(/^我想(?:重新)?(?:思考|研究|讨论)(?:一个以前开发过的产品)?\s*/,'').slice(0,60)||'研究讨论'
  return {title,query,sources,notices:notices.map(sanitizeText),scanned:data.sources.length,fetched:publicData.sources.length}
}

export async function createResearch({store,engine,roots=[],occupied=()=>false,clock=Date.now,collect=gather}){
  const rooms=new Map(), tickets=new Map()
  let live=null,closed=false,collecting=false,serial=Promise.resolve()
  async function persist(room){
    room.updated=clock()
    const snapshot=copy(room)
    await store.write(room.id,snapshot)
    rooms.set(room.id,snapshot)
  }
  for(const key of await store.keys()){
    const room=await store.read(key)
    if(room?.id!==key||room.schema!==1)fail('STORAGE')
    const last=recent(room)
    if(last&&isActive(last)){
      last.status='interrupted'
      last.finished=clock()
      for(const r of last.rows)if(r.state==='waiting')Object.assign(r,{state:'failed',code:'UNCERTAIN'})
      await persist(room)
    }else rooms.set(key,room)
  }
  function issue(data){
    for(const [key,x] of tickets)if(x.expires<=clock()||tickets.size>=12)tickets.delete(key)
    const ticket=randomUUID()
    const limit=data.remaining??assignments(data).flat().length
    const profiles=ids(data.follow,data.person).map(id=>engine.profiles.find(p=>p.id===id))
    if(!profiles.every(Boolean)||new Set(profiles.map(r=>r.provider)).size!==profiles.length)fail('ROUTES')
    const preview={...data,profiles:copy(profiles),limit,ticket,expires:clock()+10*60*1000}
    tickets.set(ticket,preview)
    return copy(preview)
  }
  async function dispatch(row,prompt,signal,work){
    if(work?.incomplete){
      Object.assign(row,{state:'failed',code:'DRAFT_TOO_LONG',warnings:['初稿超出完整复核范围，已阻止后续派发。请选用更短的初稿。']})
      return
    }
    const p=engine.profiles.find(x=>x.id===row.id)
    let res
    try{
      res=work?await engine.work(row.id,work,signal):await engine.dispatch(row.id,prompt,signal,{deep:true})
    }catch{res={code:'UNAVAILABLE'}}
    if(work){
      row.tools=res.tools||[]
      row.runtime=res.runtime||null
      if(res.fingerprints)row.fingerprints=res.fingerprints
      if(!res.code&&!['TASK.md','SOURCES.md'].every(f=>row.tools.some(t=>t.file===f&&t.ok===true)))res.code='TOOL_DENIED'
      if(work.artifact&&!row.tools.some(t=>t.name==='save_draft'&&t.file==='artifact.md'&&t.ok===true))res.code||='TOOL_DENIED'
    }
    const code=signal.aborted?'CANCELLED':res.code||(!res.text?.trim()||res.id!==row.id||
      res.provider!==p.provider||res.model!==p.model?'PROTOCOL':null)
    const text=code?null:sanitizeText(work?.artifact?res.text:res.text.trim())
    const number=n=>Number.isSafeInteger(n)&&n>0?n:null
    Object.assign(row,{code,state:code?'failed':'returned',text,
      input:number(res.input),output:number(res.output),responseModel:res.responseModel||null,
      ms:number(res.ms)??(clock()-row.started)},text?reviewResponse(row,text):{})
    if(work?.artifact&&text&&text!==res.text){
      row.redacted=true
      row.warnings.push('隐私过滤改变了作品，下载的是脱敏副本，使用前请复查。')
      row.fingerprints={...row.fingerprints,'artifact.redacted.md':createHash('sha256').update(text).digest('hex')}
    }
  }
  async function drive(room,stop,jobId){
    const round=recent(room)
    const signal=AbortSignal.any([stop,AbortSignal.timeout(timeLimit)])
    round.jobId=jobId
    const stages=assignments(round)
    const startSeq=room.rounds.slice(0,-1).reduce((n,x)=>n+x.rows.length,0)
    let failed=false
    try{
      for(const [index,participants] of stages.entries()){
        signal.throwIfAborted()
        // Preserve the user's whole question and reasoning allowance. Compress
        // peer excerpts and source material before a plan-limited Ark turn.
        const contextBytes=participants.includes('deepseek')&&!['inspect','build'].includes(round.mode)
          ?await engine.explorationBytes?.():undefined
        const next=participants.map(id=>compose(room,round,id,index,id==='deepseek'?{contextBytes}:{})).filter(({meta})=>
          !round.rows.some(r=>r.phase===meta.phase&&r.id===meta.id&&r.state==='returned'))
        if(!next.length)continue
        if(round.rows.length+next.length>round.limit)fail('LIMIT')
        for(const {meta,work} of next){
          const profile=round.profiles.find(x=>x.id===meta.id)
          const stageOffset=stages.slice(0,index).reduce((n,p)=>n+p.length,0)
          Object.assign(meta,{round:round.index,seq:startSeq+stageOffset+participants.indexOf(meta.id)+1,started:clock(),
            provider:profile.provider,model:profile.model,effort:work&&!work.deep?(meta.id==='deepseek'?'off':'low'):profile.deepEffort||'high',
            state:'waiting',text:null,cited:[],warnings:[]})
          round.rows.push(meta)
        }
        round.rows.sort((a,b)=>a.seq-b.seq)
        // Persist before paid dispatch. A crash here is ambiguous, never replay.
        await persist(room)
        signal.throwIfAborted()
        let checkpoint=Promise.resolve()
        const results=await Promise.allSettled(next.map(async({meta,prompt,work})=>{
          await dispatch(meta,prompt,signal,work)
          checkpoint=checkpoint.then(()=>persist(room))
          await checkpoint
        }))
        if(results.some(x=>x.status==='rejected'))fail('STORAGE')
        if(next.some(x=>x.meta.code)){failed=true;break}
      }
      round.status=failed?'partial':round.rows.some(r=>r.warnings.length)?'review':'complete'
    }catch(err){
      round.status='interrupted'
      round.error=err.code==='STORAGE'?'STORAGE':'INTERRUPTED'
    }finally{
      if(signal.aborted)round.status=stop.aborted?'cancelled':'timeout'
      round.finished=clock()
      await persist(room)
    }
    if(!['complete','review'].includes(round.status))fail('INCOMPLETE')
  }
  async function mutate(v){
    if(closed)fail('OFFLINE')
    if(v.action==='start'){
      const pre=tickets.get(v.ticket)
      if(!pre||pre.expires<=clock()||!tickets.delete(v.ticket)||Object.keys(v).length!==2)fail('STALE')
      if(occupied()||live)fail('BUSY')
      if(pre.profiles.some(p=>!p.ready||!engine.profiles.some(x=>x.ready&&x.id===p.id&&x.model===p.model&&x.provider===p.provider)))fail('ROUTES')
      const room=pre.id?copy(rooms.get(pre.id)):{schema:1,id:randomUUID(),...pre.material,started:clock(),rounds:[]}
      if(!room||pre.version!==room.rounds.length)fail('CHANGED')
      if(pre.id&&(room.revision??0)!==pre.revision)fail('CHANGED')
      room.revision=(room.revision??0)+1
      const round=pre.resume?recent(room):{index:room.rounds.length+1,follow:pre.follow,question:pre.question,person:pre.person,
        mode:pre.mode||'explore',transfer:pre.transfer===true,focus:pre.focus??null,limit:pre.limit,profiles:pre.profiles,status:'running',started:clock(),rows:[]}
      if(pre.resume){
        if(round.jobId!==pre.jobId||!['partial','interrupted','timeout','cancelled'].includes(round.status)||
          round.profiles.some(p=>!pre.profiles.some(x=>x.id===p.id&&x.model===p.model&&x.provider===p.provider)))fail('CHANGED')
        round.attempts??=[]
        round.attempts.push({jobId:round.jobId||null,status:round.status,finished:round.finished,
          rows:round.rows.filter(x=>x.state!=='returned')})
        round.rows=round.rows.filter(x=>x.state==='returned')
        round.status='running'
        delete round.error
        delete round.finished
      }else room.rounds.push(round)
      live={id:room.id}
      try{
        await persist(room)
        const job=store.start('MAOE Research '+room.id,(signal,id)=>drive(room,signal,id))
        live.job=job
        job.done.catch(async()=>{
          if(isActive(recent(rooms.get(room.id)))){
            round.status='interrupted'
            round.error='STORAGE'
            await persist(room).catch(()=>rooms.set(room.id,copy(room)))
          }
        }).finally(()=>{if(live?.job===job)live=null})
      }catch{
        live=null
        round.status='interrupted'
        await persist(room)
        fail('STORAGE')
      }
      return {id:room.id}
    }
    if(!rooms.has(v.id))fail('MISSING')
    if(v.action==='stop'){
      if(live?.id===v.id&&live.job)store.stop(live.job.id)
      return {ok:true}
    }
    if(v.action==='delete'){
      if(v.draftOnly===true&&rooms.get(v.id).rounds.length)fail('CHANGED')
      if(live?.id===v.id)fail('BUSY')
      await store.remove(v.id)
      rooms.delete(v.id)
      for(const [k,p] of tickets)if(p.id===v.id)tickets.delete(k)
      return {ok:true}
    }
    fail('INPUT')
  }
  return {
    busy:()=>!!live,
    // Registered on the host only. The command log holds an opaque reference,
    // never a path, a paid-call grant, or provider output.
    async command(input,signal){
      const raw=message(input,14600)
      if(raw==='recent'){
        const latest=[...rooms.values()].filter(r=>r.rounds.length).sort((a,b)=>b.updated-a.updated)[0]
        if(!latest)fail('MISSING')
        return latest.id
      }
      if(/^open\s/.test(raw)){
        const id=raw.slice(4).trim()
        if(!rooms.has(id))fail('MISSING')
        return id
      }
      const mode=/^(inspect|explore|build)(?:\s|$)/.exec(raw)?.[1]
      const text=message(mode?raw.slice(mode.length):raw,14500)
      if(closed||collecting||live||occupied())fail('BUSY')
      collecting=true
      try{
        const material=await collect(text,roots,{signal:AbortSignal.any([signal||new AbortController().signal,AbortSignal.timeout(55000)])})
        signal?.throwIfAborted()
        const id=randomUUID()
        await persist({schema:1,id,...material,mode:mode||'inspect',started:clock(),rounds:[]})
        return id
      }finally{collecting=false}
    },
    async request(v){
      if(!v||typeof v.action!=='string'||Array.isArray(v))fail('INPUT')
      if(closed)fail('OFFLINE')
      if(v.action==='list'){
        const sorted=[...rooms.values()].sort((a,b)=>b.updated-a.updated)
        return {profiles:copy(engine.profiles),
          drafts:sorted.filter(r=>!r.rounds.length).map(({id,title,updated,mode})=>({id,title,updated,mode})),
          rooms:sorted.filter(r=>r.rounds.length)
          .map(r=>({id:r.id,title:r.title,updated:r.updated,status:recent(r).status,rounds:r.rounds.length}))}
      }
      if(v.action==='get'){
        if(!rooms.has(v.id))fail('MISSING')
        return copy(rooms.get(v.id))
      }
      if(v.action==='preview'){
        if(collecting||live||occupied())fail('BUSY')
        if(v.draft!==undefined){
          const r=rooms.get(v.draft)
          if(!r)fail('MISSING')
          if(r.rounds.length||!r.mode)fail('CHANGED')
          return issue({id:r.id,mode:r.mode,version:0,revision:0,follow:false,person:'all',question:r.query,material:copy(r)})
        }
        if(v.id!==undefined){
          const r=rooms.get(v.id)
          if(!r)fail('MISSING')
          if(!r.rounds.length||isActive(recent(r))||v.version!==r.rounds.length)fail('CHANGED')
          if(v.resume===true){
            const prev=recent(r)
            if(!['partial','interrupted','timeout','cancelled'].includes(prev.status))fail('CHANGED')
            const remaining=prev.limit-prev.rows.filter(x=>x.state==='returned').length
            if(remaining<1)fail('CHANGED')
            return issue({resume:true,mode:prev.mode,remaining,jobId:prev.jobId,id:r.id,version:r.rounds.length,revision:r.revision??0,
              follow:prev.follow,question:prev.question,person:prev.person})
          }
          if(!['all',...people].includes(v.person))fail('INPUT')
          const question=sanitizeText(message(v.text,4500))
          const focus=v.focus??null
          if(focus!==null&&!r.rounds.some(x=>x.rows.some(y=>y.seq===focus&&y.text)))fail('INPUT')
          if(v.transfer===true){
            if(!focus||v.person!=='all')fail('INPUT')
            const transfer={id:r.id,version:v.version,transfer:true,follow:false,mode:'build',person:'all',
              question,focus,revision:r.revision??0,abandons:!['complete','review'].includes(recent(r).status)}
            const {prompt}=compose(r,{...transfer,index:r.rounds.length+1,rows:[]},'codex',0)
            return {...issue(transfer),context:prompt}
          }
          const follow={id:r.id,follow:true,version:r.rounds.length,person:v.person,question,
            revision:r.revision??0,focus,abandons:!['complete','review'].includes(recent(r).status)}
          const {prompt}=compose(r,{...follow,index:r.rounds.length+1,rows:[]},ids(true,v.person)[0],0)
          return {...issue(follow),context:prompt}
        }
        collecting=true
        try{
          const material=await collect(v.text,roots,{signal:AbortSignal.timeout(55000)})
          return issue({material,follow:false,version:0,person:'all',question:material.query})
        }finally{collecting=false}
      }
      const result=serial.then(()=>mutate(v))
      serial=result.catch(()=>{})
      return result
    },
    async close(){
      closed=true
      await serial
      if(live?.job){
        store.stop(live.job.id)
        await live.job.done.catch(()=>{})
      }
    },
  }
}
