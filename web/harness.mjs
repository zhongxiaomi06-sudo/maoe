import {randomUUID} from 'node:crypto'
import {createRequire} from 'node:module'
import {realpathSync} from 'node:fs'
import {pathToFileURL} from 'node:url'

export async function loadHarness(bin = '/opt/homebrew/bin/dsh') {
  const require = createRequire(realpathSync(bin))
  const load = name => import(pathToFileURL(require.resolve(name === 'zod' ? name : '@deepseek-ai/' + name)))
  const { Context } = await load('cordis')
  const { WebServer } = await load('dsh-host-webserver')
  const { version } = require('@deepseek-ai/dsh-host-webserver/package.json')
  if (!Context || !WebServer || !version) throw new Error('missing host plugin')
  return { Context, WebServer, version, load }
}

const errors = new Set(['AUTH','QUOTA','TIMEOUT','NETWORK','TOOL_DENIED','LIMIT','UNAVAILABLE',
  'PROTOCOL','RATE_LIMIT','INVALID_CREDENTIAL','CANCELLED','MISSING_KEY','EMPTY_RESPONSE'])
function errorCode(e) {
  if (errors.has(e?.code)) return e.code
  if (e?.status === 401 || e?.status === 403) return 'AUTH'
  if (e?.status === 429) return 'RATE_LIMIT'
  if (e?.status === 402) return 'QUOTA'
  if (Number.isSafeInteger(e?.status) && e.status >= 400 && e.status < 600) return 'HTTP_'+e.status
  return 'PROTOCOL'
}
function count(n) { return Number.isSafeInteger(n) && n >= 0 ? n : null }
function modelName(s) { return typeof s==='string' && /^[a-z0-9./:_-]{1,90}$/i.test(s) ? s : null }
const safeError=code=>Object.assign(new Error(code),{code})

// One DSH provider per CLI. The agent loop constructs the messages. Only its
// public, current user text can cross into this process-isolated agent.
function agentBridge(llm, route, pending) {
  return new class extends llm.LlmAdapter {
    async *stream(options) {
      const rec = pending.get(options.provider)
      if (!rec || options.model !== route.model || options.tools?.length) throw safeError('TOOL_DENIED')
      const prompt = options.messages.filter(m=>m.role==='user'&&m.source?.kind==='user').flatMap(m=>m.content)
        .filter(b=>b.type==='text').map(b=>b.text).join('\n')
      if (!prompt || prompt !== rec.prompt) throw safeError('PROTOCOL')
      let out
      try { out=await route.call({prompt,model:options.model,signal:rec.signal}) }
      catch(e) { rec.error=errorCode(e); throw e }
      rec.responseModel=modelName(out.model)
      rec.input=count(out.input)
      rec.output=count(out.output)
      if (!out.text?.trim() || out.text.length>4500) throw safeError('PROTOCOL')
      yield {type:'block-start',index:0,blockType:'text'}
      yield {type:'text-delta',index:0,text:out.text}
      yield {type:'block-end',index:0,block:{type:'text',text:out.text}}
      if(rec.input!==null && rec.output!==null) {
        yield {type:'usage',usage:{inputTokens:rec.input,outputTokens:rec.output}}
      }
      yield {type:'finish',reason:{kind:'stop'}}
    }
  }()
}

async function routes(root,load) {
  const {installDeepSeek} = await import('./deepseek.mjs')
  const {callCodex,probeCodex} = await import('./codex.mjs')
  const {callKimi,probeKimi} = await import('./kimi.mjs')
  const off = {ready:false,model:'未配置',via:'未就绪'}
  const ds = await installDeepSeek(root,load).catch(()=>({...off,provider:'ark'}))
  const kimi = await probeKimi().catch(()=>off)
  const codex = await probeCodex().catch(()=>off)
  return [
    {...ds,id:'deepseek',name:'DeepSeek'},
    {...kimi,id:'kimi',name:'Kimi',provider:'maoe-kimi',call:callKimi},
    {...codex,id:'codex',name:'Codex',provider:'maoe-codex',call:callCodex},
  ]
}

// Each dispatch gets an empty parent and a one-shot DSH child. The parent
// never calls a model. No tool, history, skill, session log or retry plugin.
export async function installHarnessAgents(root,load,fixture) {
  const llm=await load('dsh-llm')
  await root.plugin(llm.LlmRuntime)
  for(const name of ['dsh-agent','dsh-session','dsh-system-prompt','dsh-tools','dsh-agent-loop','dsh-subagent']){
    await root.plugin((await load(name)).default,{})
  }
  await root.plugin(await load('dsh-subagent-spawn-in-process'),{providerName:'maoe-spawn'})
  const profiles=fixture||await routes(root,load)
  const pending=new Map()
  let dispatch
  await root.plugin({
    name:'maoe-council',inject:['agents','subagents','llm'],
    apply(ctx){
      for(const r of profiles) if(r.call) ctx.llm.registerAdapter([r.provider],agentBridge(llm,r,pending))
      ctx.on('llm/stream',async function* (o,next){
        const rec=pending.get(o.provider)
        if (!rec || rec.started || o.model!==rec.model || o.tools?.length) throw safeError('TOOL_DENIED')
        rec.started=true
        try{
          for await (const c of next()){
            if(c.type==='usage'){
              const u=c.usage
              const n=count(u.inputTokens+(u.cacheReadTokens||0)+(u.cacheWriteTokens||0))
              if(n || u.outputTokens){rec.input=n;rec.output=count(u.outputTokens)}
            }
            if(c.type==='finish'){
              rec.finish=c.reason.kind
              rec.responseModel ||= modelName(c.replayState?.response?.responseModel)
              if(c.reason.kind!=='stop')rec.error ||= c.reason.kind==='max-tokens'?'LIMIT':errorCode(c.reason.failure)
            }
            if(c.type==='tool-call-delta')throw safeError('TOOL_DENIED')
            yield c
          }
        }catch(e){rec.error ||= errorCode(e?.failure||e);throw e}
      })
      dispatch=async (id,prompt,abort) => {
        const r=profiles.find(p=>p.id===id)
        if(!r?.ready||pending.has(r.provider))throw safeError('UNAVAILABLE')
        if(!prompt || prompt.length>9000)throw safeError('LIMIT')
        const signal=AbortSignal.any([abort,AbortSignal.timeout(100_000)])
        const start=Date.now()
        const agentOptions={provider:r.provider,model:r.model,maxTokens:512,...r.options}
        const rec={prompt,model:r.model,input:null,output:null,signal,responseModel:null}
        pending.set(r.provider,rec)
        let h,child,text=null,code=null
        try{
          signal.throwIfAborted()
          h=await ctx.agents.create({sessionId:randomUUID(),agentOptions})
          child=await ctx.subagents.start('maoe-spawn',{parent:h.agent,signal,toolFilter:{allow:[]},
            prompt:[{type:'text',text:prompt}],agentOptions,maxDepth:1})
          const result=await child.result
          const answer=result.output.filter(b=>b.type==='text').map(b=>b.text).join('').trim()
          if(result.stopReason!=='completed'||rec.finish!=='stop'||!answer||answer.length>4500)
            throw safeError(rec.error||'PROTOCOL')
          signal.throwIfAborted()
          text=answer
        }catch(e){
          code=abort.aborted?'CANCELLED':signal.aborted?'TIMEOUT':rec.error||errorCode(e)
        }finally{
          pending.delete(r.provider)
          try{await child?.dispose()}finally{await h?.dispose()}
        }
        return {id,provider:r.provider,model:r.model,responseModel:rec.responseModel,
          childId:child?.id||null,input:rec.input,output:rec.output,ms:Date.now()-start,text,code}
      }
    },
  })
  if(!dispatch)throw safeError('UNAVAILABLE')
  return {dispatch,profiles:profiles.map(({id,name,via,provider,model,ready})=>({id,name,via,provider,model,ready}))}
}
