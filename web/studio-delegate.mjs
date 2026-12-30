// Host-side dispatch only. Plans describe assignments, never arbitrary tools or paths.
import {createHash} from 'node:crypto'
import {mkdir,writeFile,readFile,lstat,realpath} from 'node:fs/promises'
import {join} from 'node:path'
import {existsSync} from 'node:fs'
import {chooseFunding} from './ark-cost.mjs'
import {codexProject,codexFailureStage,STUDIO_NATIVE} from './codex-work.mjs'
import {callKimi,STUDIO_CODE_ORDER,ENGINEERING_INPUT,SHORT_IMPLEMENTATION,DESKTOP_PAGE_OUTPUT,kimiFailureLabel,kimiJournalLabel} from './kimi.mjs'
import {kimiWork} from './kimi-work.mjs'
import {KIMI_HOST_MS} from './kimi-time.mjs'
import {kimiTurnLabel} from './kimi-terminal.mjs'

export const digest=data=>createHash('sha256').update(data).digest('hex')
export const save=(path,data)=>writeFile(path,data,{flag:'wx',mode:0o600})
export const clean=s=>{
  const body=s.trim().replace(/^```(?:js|javascript|json|mjs)?\s*/i,'')
  return body.endsWith('```')?body.slice(0,-3).trimEnd():body
}
export const insist=(ok,code)=>{if(!ok) throw Object.assign(new Error(code),{code})}
export const routes={director:'gpt-6.3-astra',builder:'kimi-code/k3.1-pro'}
export function applyLines(snapshot,patch,allowed){
  const source=snapshot.split('\n'),seen=new Set()
  const chunks=patch.split(/^@@ *(\d+) *$/gm)
  insist(!chunks[0].trim()&&chunks.length>2&&chunks.length<=33,'PATCH_FORMAT')
  for(let n=1;n<chunks.length;n+=2){
    const i=Number(chunks[n])
    insist(i>=1&&i<=source.length&&allowed.includes(i)&&!seen.has(i),'PATCH_SCOPE')
    seen.add(i)
    source[i-1]=chunks[n+1].trim()
  }
  return source.join('\n')
}
export async function delegate({dir,node,role,prompt,images,deep=true,driver,snapshot,allowed,signal:abort,beforeDispatch,
  [SHORT_IMPLEMENTATION]:short=false,[DESKTOP_PAGE_OUTPUT]:page=false}) {
  insist(/^[a-z][a-z0-9-]{1,39}$/.test(node)&&Object.hasOwn(routes,role),'INVALID_JOB')
  insist(abort===undefined||abort instanceof AbortSignal,'INVALID_JOB')
  insist(!abort?.aborted,'CANCELLED')
  const model=routes[role], head=role==='director',provider=head?'codex-cli':'kimi-code-cli'
  insist([short,page].every(v=>v===false||v===true),'INVALID_JOB')
  insist(!(short||page)||!head&&/^implement-[1-9]\d?$/.test(node)&&deep===true&&
    !images&&!snapshot&&!allowed&&prompt.startsWith('IMPLEMENT '),'INVALID_JOB')
  const effort=short?'low':undefined
  // Native authoring includes system instructions, visual context and reasoning.
  // Reserve separately from planning and critique. Never reset an existing order.
  const maxTokens=head&&/^(?:space|ui|story)-r[1-6]$/.test(node)?40000:24000
  insist(chooseFunding({provider,model})==='subscription','NO_COVERAGE')
  await mkdir(dir,{mode:0o700,recursive:true})
  insist(await realpath(dir)===dir&&(await lstat(dir)).uid===process.getuid(),'RUN_PATH')
  const dest=join(dir,node), req=dest+'.request.json', file=dest+'.txt', record=dest+'.receipt.json'
  if(snapshot!==undefined)insist(role==='builder'&&!images&&typeof snapshot==='string'&&Buffer.byteLength(snapshot)<=48*1024,'SOURCE')
  const key=digest(JSON.stringify({model,prompt,images:images?.map(digest),deep,snapshot,allowed,effort}))
  if(existsSync(record)){
    const receipt=JSON.parse(await readFile(record,'utf8')),text=await readFile(file,'utf8')
    insist(!abort?.aborted,'CANCELLED')
    insist(receipt.key===key&&receipt.model===model&&receipt.hash===digest(text),'STALE')
    return text
  }
  insist(!existsSync(req),'CHECK_USAGE')
  insist(!abort?.aborted,'CANCELLED')
  await save(req,JSON.stringify({node,role,model,provider,deep,effort,key,at:new Date(),pictures:images?.map(digest),maxTokens:head?maxTokens:undefined}))
  await save(dest+'.task.md',prompt)
  const deadline=AbortSignal.timeout(head?540_000:KIMI_HOST_MS)
  const signal=abort?AbortSignal.any([abort,deadline]):deadline
  let r
  const start=Date.now()
  try{
    signal.throwIfAborted()
    const args={model,deep,prompt,images,signal,...(short?{[SHORT_IMPLEMENTATION]:true}:{}),
      ...(page?{[DESKTOP_PAGE_OUTPUT]:true}:{})}
    async function revise(){
      const source=dest+'-context'
      await mkdir(source,{mode:0o700})
      await save(join(source,'TASK.md'),prompt)
      await save(join(source,'SOURCES.md'),snapshot)
      return kimiWork({...args,[STUDIO_CODE_ORDER]:true,dir:source,prompt:'请读取两份文件并完成本次修订，只交付完整修订后的代码正文。'})
    }
    // Synchronous final gate for the engineering host, after request staging.
    // Receipt replays return above and never enter this branch.
    beforeDispatch?.()
    r=await (driver?driver(args):snapshot!==undefined?revise():head?codexProject({...args,tools:[],invoke:async()=>insist(false,'TOOL_DENIED'),
      [STUDIO_NATIVE]:{draft:true,maxTokens,files:[]}}):callKimi({...args,[STUDIO_CODE_ORDER]:true,[ENGINEERING_INPUT]:/^(test|implement|review)-\d+$/.test(node)}))
    signal.throwIfAborted()
    const content=clean(r.text)
    if(allowed)await save(dest+'.patch',content)
    const text=allowed?applyLines(snapshot,content,allowed):content
    const receipt={node,key,model,effort,actual:r.threadModel||r.responseModel||r.model,hash:digest(text),ms:r.ms??Date.now()-start,input:r.input,output:r.output,
      finished:new Date(),harness:r.harness|| (snapshot!==undefined?'kimi-read':'kimi-code'),actions:r.nativeActions||r.tools,pictures:r.imageSha256}
    await save(file,text)
    insist(text&&r.input>0&&r.output>0&&(head?(r.harness==='native-v1'&&r.threadModel===model&&r.rerouted===false):[model,'k3.1-pro'].includes(r.model)),'NO_RECEIPT')
    signal.throwIfAborted()
    await save(record,JSON.stringify(receipt))
    console.log(JSON.stringify(receipt))
    return text
  }catch(e){
    const code=abort?.aborted?'CANCELLED':deadline.aborted?'TIMEOUT':/^[A-Z_]{2,40}$/.test(e?.code)?e.code:'FAILED'
    const observed=e===signal.reason?undefined:e?.observed
    const diagnosis=head&&codexFailureStage(observed?.failureStage)?
      {stage:observed.failureStage,elapsedMs:Math.max(0,Date.now()-start)}:
      !head&&kimiFailureLabel(e?.stage)?{stage:e.stage,elapsedMs:Math.max(0,Date.now()-start),
      ...(['PRESENT','ABSENT'].includes(e.journal)?{journal:e.journal}:{}),
      ...(e.journal==='PRESENT'&&kimiTurnLabel(e.turnFailure)?{turnFailure:e.turnFailure}:{}),
      ...(e.journal==='PRESENT'&&kimiJournalLabel(e.journalHint)?{journalHint:e.journalHint}:{})}:{}
    await save(dest+'.failure.json',JSON.stringify({code,at:new Date(),...diagnosis,input:observed?.partialInput??r?.input,output:observed?.partialOutput??r?.output}))
    throw Object.assign(new Error(code),{code})
  }
}
