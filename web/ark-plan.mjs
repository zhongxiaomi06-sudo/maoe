// Only the local supervisor supplies approval files. A plan reservation is
// denominated in conservative model-specific token limits, not face-value CNY.
import {createHash,randomUUID} from 'node:crypto'
import {constants} from 'node:fs'
import {lstat,mkdir,open,rename,unlink} from 'node:fs/promises'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {chooseFunding,inspectTextAccount,timestamp} from './ark-cost.mjs'

const root=fileURLToPath(new URL('../.maoe/ark',import.meta.url))
const model='deepseek-v4-1-flash-261214'
const billingItem='online-inference'
const sum=v=>createHash('sha256').update(v).digest('hex')
const positive=n=>Number.isSafeInteger(n)&&n>0
const check=ok=>{if(!ok)throw Object.assign(Error('QUOTA'),{code:'QUOTA'})}

async function privateDirectory(dir) {
  const st=await lstat(dir)
  check(st.isDirectory()&&st.uid===process.getuid()&&(st.mode&0o777)===0o700)
}
async function read(dir,file) {
  const f=await open(join(dir,file),constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
  try{
    const st=await f.stat()
    check(st.isFile()&&st.uid===process.getuid()&&(st.mode&0o777)===0o600&&st.nlink===1&&st.size<=8192)
    const bytes=await f.readFile()
    return {data:JSON.parse(bytes),sha:sum(bytes)}
  }finally{await f.close()}
}

async function approval(dir,account) {
  // Check the hash of the exact local evidence bytes, including newlines.
  const [{data:p},{data:e,sha}]=await Promise.all([read(dir,'plan.json'),read(dir,'evidence.json')])
  const checked=timestamp(e.checkedAt), approved=timestamp(p.approvedAt), expires=timestamp(p.expiresAt)
  const now=Date.now(), life=86400000
  check([e,p].every(x=>x.accountSha256===account&&x.model===model&&x.billingItem===billingItem))
  check(e.covered===true&&typeof e.reference==='string'&&e.reference.trim().length>=8&&
    p.evidenceSha256===sha&&p.approved===true&&checked<=approved&&approved<=now&&
    now-checked<life&&now<expires&&expires-approved<=life&&
    positive(p.maxTokens)&&p.maxTokens<=50000&&positive(p.remainingTokens)&&p.remainingTokens<=50000)
  return p
}

async function stateFor(dir,account) {
  check(/^[a-f0-9]{64}$/.test(account))
  try{
    const {data}=await read(dir,'text-'+account+'.json')
    check(data.account===account&&data.model===model&&data.pending===false&&
      Number.isSafeInteger(data.free)&&data.free>=0&&
      Number.isSafeInteger(data.spent)&&data.spent>=0&&data.spent<=50000&&
      (data.evidence===null||/^[a-f0-9]{64}$/.test(data.evidence)))
    return data
  }catch(err){
    if(err.code!=='ENOENT')throw err
    return {model,account,pending:false,free:Number.MAX_SAFE_INTEGER,spent:0,evidence:null}
  }
}

async function save(dir,state) {
  const target=join(dir,'text-'+state.account+'.json')
  const tmp=target+'.'+randomUUID()
  const file=await open(tmp,'wx',0o600)
  try{await file.writeFile(JSON.stringify(state));await file.sync()}finally{await file.close()}
  await rename(tmp,target)
}

async function budget(dir,{accountSha256:account,freeTokens}) {
  const state=await stateFor(dir,account)
  check(Number.isSafeInteger(freeTokens)&&freeTokens>=0)
  // The provider's usage counter may lag. Never replenish a previous local
  // observation merely because it still reports a higher balance.
  state.free=Math.min(freeTokens,state.free)
  const plan=await approval(dir,account).catch(()=>null)
  if(plan){
    if(plan.evidenceSha256!==state.evidence){
      state.evidence=plan.evidenceSha256
      state.spent=0
    }
    plan.remainingTokens=Math.max(0,Math.min(plan.remainingTokens,plan.maxTokens)-state.spent)
  }
  return {state,plan}
}

// Informational only. Does not query DSH secrets, create files or authorize a
// request. The runtime independently matches its own DSH identity before use.
export async function inspectTextFunding() {
  try{
    await privateDirectory(root)
    const {state,plan}=await budget(root,await inspectTextAccount())
    return {model,freeTokens:state.free,planTokens:plan?.remainingTokens??0,
      expiresAt:plan?.expiresAt??null,verified:true}
  }catch{return {model,verified:false}}
}

async function reserve(dir,inspect,billingAccount,limit) {
  // Hold the lock only while changing the ledger. The durable pending marker
  // survives a killed host, lost response, duplicate launch or partial stream.
  await mkdir(dir,{recursive:true,mode:0o700})
  await privateDirectory(dir)
  const lock=join(dir,'text-reservation.lock')
  const f=await open(lock,'wx',0o600)
  try{
    const stats=await inspect()
    check(stats.accountSha256===await billingAccount())
    const {state,plan}=await budget(dir,stats)
    const funding=chooseFunding({provider:'ark',model,maxTokens:limit,freeTokens:state.free,plan})
    check(funding==='free'||funding==='plan')
    state.pending={funding,limit,at:new Date().toISOString()}
    await save(dir,state)
    return async used=>{
      check(positive(used)&&used<=limit)
      // Treat the entire metered amount as plan usage when a call can only
      // fit with a plan. Never spend the free tail twice.
      if(funding==='plan')state.spent+=used
      state.free=Math.max(0,state.free-used)
      state.last={...state.pending,used}
      state.pending=false
      await save(dir,state)
    }
  }finally{await f.close();await unlink(lock)}
}

function measured(usage) {
  const {inputTokens,outputTokens,cacheReadTokens=0,cacheWriteTokens=0}=usage??{}
  const parts=[inputTokens,outputTokens,cacheReadTokens,cacheWriteTokens]
  check(positive(outputTokens)&&parts.every(n=>Number.isSafeInteger(n)&&n>=0))
  return parts.reduce((a,b)=>a+b,0)
}

// Wrap MAOE's prepared stream, not DSH globally. This preserves the SDK's
// account and retry choices and checks every tool iteration immediately before
// inference, with a byte-based upper estimate including message/tool framing.
export function protectArkRuntime(llm,billingAccount,{dir=root,inspect=inspectTextAccount}={}) {
  return {async prepareCall(config,signal){
    check(config.model===model&&config.provider==='maoe-ark'&&positive(config.maxTokens))
    const prepared=await llm.prepareCall(config,signal)
    check(prepared.config?.maxTokens===config.maxTokens&&prepared.retryPolicy?.maxRetries===0)
    let invoked=false
    return {...prepared,async *stream(options){
      check(!invoked&&options.model===model&&options.provider==='maoe-ark'&&
        options.maxTokens===config.maxTokens&&Array.isArray(options.messages))
      invoked=true
      signal.throwIfAborted()
      let settle
      try{
        const bytes=Buffer.byteLength(JSON.stringify([options.messages,options.tools,options.system]))
        settle=await reserve(dir,inspect,billingAccount,config.maxTokens+bytes+512)
      }catch{check(false)}
      signal.throwIfAborted()
      let usage,done=false
      for await(const part of prepared.stream(options)){
        if(part.type==='usage'){check(!usage);usage=measured(part.usage)}
        if(part.type==='finish')done=part.reason?.kind!=='error'
        yield part
      }
      check(done)
      await settle(usage)
    }}
  }}
}
