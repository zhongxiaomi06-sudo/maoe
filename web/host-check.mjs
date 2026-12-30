// Owner-only offline follow-up. A local check never issues a platform receipt.
// The only source of executable bytes is a freshly verified sealed composition.
import {execFile} from 'node:child_process'
import {join,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {mkdtemp,open,readdir,lstat} from 'node:fs/promises'
import {constants as C} from 'node:fs'
import {directory} from './lab-entry.mjs'
import {digest,insist} from './studio-delegate.mjs'

const json=JSON.stringify
const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
const script=fileURLToPath(new URL('../tools/composed_ui.py',import.meta.url))
const plain=v=>v&&Object.getPrototypeOf(v)===Object.prototype
const closed=(v,keys)=>plain(v)&&Object.keys(v).every(k=>keys.includes(k))
const safeCode=s=>typeof s==='string'&&/^[A-Z][A-Z0-9_]{1,48}$/.test(s)?s:'UNCLASSIFIED'

function execute(args,data,signal){
  const input=data?json(data):''
  insist(Buffer.byteLength(input)<=8192,'INPUT')
  return new Promise((resolve,reject)=>{
    const p=execFile('/opt/homebrew/bin/python3',['-IB',script,...args],
      {cwd:'/',env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},timeout:100000,maxBuffer:32768,
        signal,killSignal:'SIGTERM'},(err,out,stderr)=>{
        try{
          signal?.throwIfAborted()
          insist((!err||err.code===2)&&!stderr,'UI_ENVIRONMENT')
          const result=JSON.parse(out)
          insist(result?.ok===!err,'UI_ENVIRONMENT')
          resolve(result)
        }catch(e){reject(e instanceof SyntaxError?Object.assign(Error('UI_ENVIRONMENT'),{code:'UI_ENVIRONMENT'}):e)}
      })
    p.stdin.on('error',()=>{})
    p.stdin.end(input)
  })
}

async function png(path){
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const st=await f.stat()
    insist(st.isFile()&&st.uid===process.getuid()&&st.nlink===1&&(st.mode&0o777)===0o600&&
      st.size>=32&&st.size<=4*1024*1024,'EVIDENCE')
    const b=await f.readFile()
    insist(b.length===st.size&&b.subarray(0,8).toString('hex')==='89504e470d0a1a0a','EVIDENCE')
    return digest(b)
  }finally{await f.close()}
}

// A single owner slot and project lock cover the scan, all UI and the final
// receipt. The intent survives crashes. Object order is not a new instruction;
// step order, seal and explicit changes to the requested behavior still matter.
const canonical=value=>json(value,(_,v)=>v&&Object.getPrototypeOf(v)===Object.prototype?
  Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v)
const proven=ok=>insist(ok,'HOST_UNPROVEN')
const hostName=/^host-check-[a-zA-Z0-9]{6}$/
const driverCodes=['UNKNOWN','MACRO_REDEFINITION','REDECLARATION','VERSION','IDENTIFIER','SYNTAX',
  'TYPES','PRECISION','LIMIT','LINK','EXTENSION','OTHER','MULTIPLE']

async function syncDir(dir){
  const fd=await open(dir,C.O_RDONLY|C.O_DIRECTORY|C.O_NOFOLLOW)
  try{await fd.sync()}finally{await fd.close()}
}

async function persist(folder,name,value){
  const fd=await open(join(folder,name),C.O_WRONLY|C.O_CREAT|C.O_EXCL|C.O_NOFOLLOW,0o600)
  try{await fd.writeFile(json(value));await fd.sync()}finally{await fd.close()}
  await syncDir(folder)
}

// Read only the fixed, single-link files we create. Exact round trips reject
// duplicate fields, partial JSON, invalid UTF-8 and trailing data.
async function stored(folder,name){
  const file=join(folder,name),st=await lstat(file)
  proven(st.isFile()&&st.uid===process.getuid()&&st.nlink===1&&(st.mode&0o777)===0o600&&
    st.size>0&&st.size<=(name==='intent.json'?1024:65536))
  const same=s=>s.dev===st.dev&&s.ino===st.ino&&s.ctimeMs===st.ctimeMs&&s.size===st.size
  const fd=await open(file,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    proven(same(await fd.stat()))
    const bytes=await fd.readFile(),data=JSON.parse(bytes.toString('utf8'))
    proven(same(await lstat(file))&&bytes.equals(Buffer.from(json(data))))
    return data
  }finally{await fd.close()}
}

async function checkFrames(dir,row){
  if(row.directory===undefined&&row.frames===undefined){
    proven(!row.ok&&row.code!=='DIAGNOSTIC')
    return
  }
  const path=row.directory
  proven(typeof path==='string'&&path.startsWith(dir+'/')&&
    /^landing-[a-zA-Z0-9]{6}\/host-[a-zA-Z0-9]{6}$/.test(path.slice(dir.length+1))&&
    Array.isArray(row.frames)&&row.frames.length===2&&row.frames.every(hash))
  // Only paths local to this exact order, with no symlink at any level.
  await directory(dirname(path))
  const id=await directory(path)
  for(const [i,name] of ['before.png','after.png'].entries())
    proven(await png(join(path,name))===row.frames[i])
  proven(await directory(path)===id)
}

function checkInteraction(row){
  proven(typeof row.ok==='boolean'&&safeCode(row.code)===row.code)
  if(!row.ok&&row.code!=='UNCHANGED'){
    proven(closed(row,['ok','code','startedInput','diagnostic'])&&
      !['OBSERVED','DIAGNOSTIC','REPLAY','OK'].includes(row.code)&&
      (row.startedInput===undefined||typeof row.startedInput==='boolean')&&
      (row.diagnostic===undefined||row.diagnostic?.untrusted===true))
    return
  }
  const keys=['ok','code','actions','frames','directory']
  proven(closed(row,row.ok?[...keys,'claim']:keys)&&Number.isInteger(row.actions)&&
    row.actions>=1&&row.actions<=8&&Array.isArray(row.frames)&&row.frames.length===2)
  if(!row.ok)return
  const c=row.claim
  proven(row.code==='OBSERVED'&&row.frames[0]!==row.frames[1]&&c?.ready===true)
  if(c.trend!==undefined)proven(closed(c,['ready','trend'])&&Array.isArray(c.trend)&&
    c.trend.length===row.actions+1&&['["up","down"]','["up","down","up"]'].includes(json(c.trend)))
  else proven(closed(c,['ready','absentBefore','visibleAfter'])&&c.absentBefore===true&&c.visibleAfter===true)
}

// A page signal can veto another run, never authorize one. In particular
// SCRIPT can be the first observed error of a policy-blocked startup.
function veto(d){
  return d && (d.policy!==undefined || d.limited===true ||
    d.loadHints!==undefined&&(d.loadHints?.untrusted!==true||d.loadHints?.limited!==false) ||
    d.loadHints?.after!==undefined || d.failure?.consoleGroup==='CSP' || d.failure?.cspGroup!==undefined ||
    [d.failure,d.before,d.after].some(s=>Array.isArray(s?.faults)&&s.faults.includes('SECURITY')))
}

const recoverable=code=>['CLAIM_READY','SCRIPT'].includes(code)
const cold=row=>row.ok===false&&recoverable(row.code)&&row.startedInput===false&&!veto(row.diagnostic)
function checkObservation(row){
  proven(row?.ok===false&&row.startedInput!==true&&safeCode(row.code)===row.code)
  proven(row.diagnostic?.loadHints?.after===undefined)
  if(row.code==='DIAGNOSTIC'){
    proven(closed(row,['ok','code','actions','directory','frames','diagnostic'])&&row.actions===0&&
      row.diagnostic?.untrusted===true&&Array.isArray(row.frames)&&row.frames.length===2&&row.frames.every(hash))
  }else{
    checkInteraction(row)
    proven(row.code!=='UNCHANGED')
    if(row.code==='SCRIPT')proven(row.startedInput===false&&row.diagnostic?.untrusted===true)
  }
}

function permitsComparison(observation){
  const d=observation?.diagnostic
  return d?.untrusted===true&&d.limited===false&&!veto(d)&&
    (observation.code==='DIAGNOSTIC'&&observation.actions===0||
      observation.code==='SCRIPT'&&observation.startedInput===false&&plain(d.firstScript))
}

async function checkHistory(dir,report,gesture){
  let repeated=false
  try{
    const names=(await readdir(dir)).filter(name=>name.startsWith('host-check-'))
    proven(names.length<=128)
    for(const name of names){
      proven(hostName.test(name))
      const folder=join(dir,name),id=await directory(folder)
      const entries=(await readdir(folder)).sort().join(',')
      const saved=entries==='intent.json,receipt.json'
      proven(((await lstat(folder)).mode&0o777)===0o700&&(saved||entries==='receipt.json'))
      const previous=await stored(folder,'receipt.json')
      const {plan,seal,status,code,attempts}=previous
      const denied=['accepted','canAccept','platform','device']
      proven(closed(previous,[...denied,'scope','plan','seal','status','code','attempts'])&&
        denied.every(k=>previous[k]===false)&&previous.scope==='landing'&&hash(plan)&&hash(seal)&&
        safeCode(code)===code&&Array.isArray(attempts)&&[1,2].includes(attempts.length))
      const first=attempts[0]
      const intent=saved?await stored(folder,'intent.json'):null
      if(saved){
        proven(closed(intent,['plan','seal','gesture','candidate','dist','version'])&&intent.version===1&&hash(intent.gesture)&&
          intent.plan===plan&&intent.seal===seal&&intent.candidate===first.candidate&&intent.dist===first.dist&&
          first.build&&first.replayed)
      }
      for(const [i,attempt] of attempts.entries()){
        const {candidate,profile,dependencies,dist,interaction,observation,comparison}=attempt
        const flags=['structure','partial','replayed','observationOnly','build']
        const base=['profile','candidate',...flags]
        proven(hash(candidate)&&first.candidate===candidate&&flags.every(k=>typeof attempt[k]==='boolean')&&
          (!i?profile==='ordinary':typeof profile==='string'&&profile!=='ordinary'&&/^[a-z][a-z0-9-]{0,47}$/.test(profile))&&
          (attempt.observationOnly||!i&&attempt.structure&&!attempt.partial))
        if(!attempt.build||!attempt.replayed){
          proven(i===attempts.length-1&&closed(attempt,base)&&status==='blocked'&&
            !['OK','OBSERVED','DIAGNOSTIC','UNCHANGED','SCRIPT','POLICY'].includes(code)&&!code.startsWith('CLAIM_')&&
            (code==='REPLAY')===!attempt.replayed)
          break
        }
        const mode=i?{h5Profile:profile,observationOnly:true}:{}
        proven(closed(attempt,[...base,'dist','dependencies','evidence','interaction','observation','comparison'])&&
          hash(dist)&&hash(dependencies)&&first.dependencies===dependencies&&
          attempt.evidence===digest(json({seal,candidate,dependencies,dist,...mode})))
        for(const row of [interaction,observation,comparison])if(row!==undefined){
          proven(typeof row.ok==='boolean'&&safeCode(row.code)===row.code)
          await checkFrames(dir,row)
        }
        checkInteraction(interaction)
        if(observation!==undefined){
          proven(cold(interaction))
          checkObservation(observation)
        }
        if(i+1<attempts.length||comparison!==undefined)proven(permitsComparison(observation))
        if(comparison!==undefined){
          const {graphics,observationOnly,...result}=comparison
          const sample=observation.diagnostic?.failure,contexts=sample?.contexts
          proven(i===1&&graphics==='webgl1'&&observationOnly===true&&
            observation.code==='SCRIPT'&&interaction.code==='SCRIPT'&&observation.startedInput===false&&
            observation.diagnostic?.untrusted===true&&Array.isArray(contexts)&&contexts.includes('webgl2')&&
            new Set(contexts).size===contexts.length&&contexts.every(k=>['2d','webgl','webgl2'].includes(k))&&
            ['FAILED','MIXED'].includes(sample.program?.link))
          checkInteraction(result)
        }
        if(i===attempts.length-1){
          proven(interaction.code===code&&status===(interaction.ok?
            attempt.observationOnly?'observed':'host_checked':'blocked'))
          if(interaction.ok)proven(code==='OBSERVED'&&interaction.actions>0&&interaction.claim?.ready===true&&
            interaction.frames[0]!==interaction.frames[1])
          else proven(!['OBSERVED','REPLAY','DIAGNOSTIC','OK'].includes(code))
        }
      }
      proven(await directory(folder)===id)
      // Legacy receipts hashed the caller's property order. No equivalent
      // plan can safely be ruled out for that seal without its original bytes.
      if(first.build&&first.replayed&&seal===report.seal&&
        (!saved||plan===report.plan||gesture===intent.gesture))repeated=true
    }
  }catch{proven(false)}
  insist(!repeated,'HOST_REPLAYED')
}

// Fixed classifications only. Browser console hints and page-provided
// callbacks are never evidence of success or authority to dispatch work.
function observations(d,allowPolicy=false){
  if(!d)return {}
  const x=d.selector??d.after?.selector??d.before?.selector
  const pick=(value,allowed)=>allowed.includes(value)?value:'UNKNOWN'
  const out={untrusted:true}
  // Only the read-only diagnostic session can carry these hints. Never
  // copy user text or use console signals as assertions or retry authority.
  const hints=d.loadHints
  if(!d.policy&&hints?.untrusted===true&&typeof hints.limited==='boolean'&&hints.before){
    const allowed=['ASSET_DECODE','MISSING_FILE','EMPTY_DATA','INVALID_JSON','FETCH_FAILED',
      'NETWORK','PLATFORM_API','UNDEFINED_NAME','MISSING_VALUE','TYPE_ERROR','REFERENCE_ERROR',
      'SYNTAX_ERROR','UNKNOWN']
    const before={}
    for(const group of ['exception','warning','error','log']){
      const rows=hints.before[group]
      if(Array.isArray(rows))before[group]=allowed.filter(k=>rows.includes(k))
    }
    // verifyHost never injects diagnostics into an interactive trial.
    out.loadHints={untrusted:true,limited:hints.limited,before}
  }
  if(allowPolicy&&d.policy){
    const p=d.policy
    out.policy={
      phase:pick(p.phase,['CONTEXT','NAVIGATE','READY','WAIT_BEFORE','FRAME_BEFORE','WAIT_AFTER','FRAME_AFTER']),
      reason:pick(p.reason,['EXTERNAL','MISSING','METHOD','REQUEST_FAILED','REQUEST_LIMIT','BYTE_LIMIT','NAVIGATION',
        'HTML','RESOURCE_TYPE','CSP','SOCKET','POPUP','DIALOG','WORKER','FRAME','BEACON','GUARD',
        'FILE_CHOOSER','DOWNLOAD']),
      resource:pick(p.resource,['DOCUMENT','STYLESHEET','IMAGE','MEDIA','FONT','SCRIPT','TEXTTRACK',
        'XHR','FETCH','EVENTSOURCE','WEBSOCKET','MANIFEST','CONNECT','WORKER','FRAME','OTHER']),
      scope:pick(p.scope,['LOCAL','EXTERNAL','OTHER'])
    }
  }
  if(x)out.selector={
    query:pick(x.query,['OBSERVED']),callback:pick(x.callback,['OBSERVED']),
    node:pick(x.node,['PRESENT','ABSENT']),width:pick(x.width,['POSITIVE','NONPOSITIVE']),
    height:pick(x.height,['POSITIVE','NONPOSITIVE'])}
  if(d.firstScript)out.firstScript={phase:safeCode(d.firstScript.phase),type:safeCode(d.firstScript.type)}
  for(const name of ['webgl','webgl2','limited'])if(typeof d[name]==='boolean')out[name]=d[name]
  for(const name of ['before','after','failure']){
    const s=d[name]
    if(!s)continue
    out[name]={canvas:pick(s.canvas,['SIZED','ZERO_SIZE','NONE','HOST_ONLY']),
      contexts:['2d','webgl','webgl2'].filter(k=>s.contexts?.[k]?.includes('OK')),
      faults:Array.isArray(s.faults)?s.faults.slice(0,8).map(safeCode):[]}
    if(name==='failure'){
      if(s.consoleGroup)out.failure.consoleGroup=safeCode(s.consoleGroup)
      if(s.consoleGroup==='CSP'&&['CONNECT','IMAGE','SCRIPT_INLINE','SCRIPT_EVAL','SCRIPT','WORKER','FONT','OTHER'].includes(s.cspGroup))
        out.failure.cspGroup=s.cspGroup
      out.failure.program=Object.fromEntries(['compile','link','validate']
        .map(k=>[k,pick(s.program?.[k],['OK','FAILED','MIXED'])]))
      out.failure.driver=Object.fromEntries(['vertex','fragment','program','unknown']
        .map(k=>[k,pick(s.driver?.[k],driverCodes)]))
      out.failure.methods=Object.fromEntries(['context','animation','cancel','image']
        .map(k=>[k,pick(s.methods?.[k],['PRESENT','ABSENT'])]))
      out.failure.hints=['INIT_LOG','GRAPHICS_LOG','WARNING','CALLBACK_LOG']
        .filter(key=>Array.isArray(s.appHints)&&s.appHints.includes(key))
      out.failure.contextsObserved=!!s.contexts
    }
  }
  return out
}

async function inspect(landing,plan,signal){
  const {dist,directory:root}=landing
  const out=await mkdtemp(join(dirname(root),'host-'))
  const result=await execute([root,out],{...plan,dist},signal)
  const current=await execute([root],undefined,signal)
  insist(current.ok&&current.dist===dist,'CHANGED')
  if(plan.graphics)insist(result.graphics===plan.graphics&&result.observationOnly===true,'EVIDENCE')
  // Fail closed on a conflicting raw reply before sanitizing the diagnostic.
  // Do not retain locations, text or a purported successful frame in this case.
  if(result.diagnostic?.policy!==undefined&&result.code!=='POLICY')
    return {ok:false,code:'GUARD_UNPROVEN'}
  if(plan.diagnose){
    const d=result.diagnostic
    const incomplete=(result.ok||result.code==='SCRIPT')&&(!plain(d)||typeof d.limited!=='boolean')
    const uncertain=result.code==='SCRIPT'&&(result.startedInput!==false||!plain(d?.firstScript))
    if(incomplete||uncertain||result.startedInput===true||d?.loadHints?.after!==undefined)
      return {ok:false,code:'OBSERVATION_UNPROVEN'}
  }
  const safePolicy=plan.diagnose===true&&plan.steps.length===0&&result.startedInput===false&&result.code==='POLICY'
  const row={ok:false,code:safeCode(result.code),...(result.diagnostic?{diagnostic:observations(result.diagnostic,safePolicy)}:{})}
  // Redaction and the eight-fault display cap must never erase a stop signal.
  if(veto(result.diagnostic)&&!veto(row.diagnostic))return {ok:false,code:'GUARD_UNPROVEN'}
  if(!result.ok)return {...row,...(typeof result.startedInput==='boolean'?{startedInput:result.startedInput}:{})}
  insist(result.loaded===true&&result.stable===true&&result.dist===dist&&result.accepted===false&&
    result.actions===plan.steps.length,'EVIDENCE')
  const frames=[]
  for(const name of ['before.png','after.png'])frames.push(await png(join(out,name)))
  const evidence={actions:result.actions,frames,directory:out}
  if(plan.diagnose)return {...row,...evidence,code:'DIAGNOSTIC'}
  const claim=result.claim
  const verified=claim?.ready===true&&(plan.claim.trend?
    json(claim.trend)===json(plan.claim.trend):claim.absentBefore===true&&claim.visibleAfter===true)
  insist(verified&&result.actions>0,'EVIDENCE')
  if(result.changed!==true||frames[0]===frames[1])return {...row,...evidence,code:'UNCHANGED'}
  return {...evidence,ok:true,code:'OBSERVED',claim}
}

export async function verifyHost({input,dir,signal,compose,allowedProfiles=[]}){
  insist(closed(input,['composition','trial','diagnose','fallback','compareWebGL1']),'INPUT')
  const {composition,trial,diagnose=false,fallback}=input
  insist(closed(composition,['base','confirm','blocks','deployment','supplement','buildInputs','localImports','offlineProof'])&&
    (!Object.hasOwn(composition,'offlineProof')||composition.offlineProof===true&&
      Array.isArray(composition.localImports)&&composition.localImports.length&&!composition.deployment)&&
    hash(composition.confirm)&&hash(composition.base)&&Array.isArray(composition.blocks)&&composition.blocks.length&&
    closed(trial,['entry','steps','claim','extendedTouch','pacedDrag'])&&
    trial.claim&&Array.isArray(trial.steps)&&trial.steps.length&&typeof diagnose==='boolean','INPUT')
  insist(fallback===undefined||diagnose&&typeof fallback==='string'&&allowedProfiles.includes(fallback),'SCOPE')
  if(Object.hasOwn(input,'compareWebGL1'))insist(input.compareWebGL1===true&&diagnose&&fallback,'INPUT')
  const valid=await execute(['--validate-plan'],{...trial,dist:'0'.repeat(64)},signal)
  insist(valid.ok,'INPUT')
  const owner=await directory(dir)
  const attempts=[],seal=composition.confirm
  const report={accepted:false,canAccept:false,platform:false,device:false,scope:'landing',
    plan:digest(canonical(diagnose?input:{...input,diagnose:undefined})),seal,attempts,status:'blocked',code:'UNVERIFIED'}
  // Changing observation flags or the asserted effect never grants a second touch.
  const gesture=digest(canonical({entry:trial.entry,steps:trial.steps}))
  await checkHistory(dir,report,gesture)
  let original,receipt,identity,intent
  async function begin(){
    proven(await directory(dir)===owner)
    receipt=await mkdtemp(join(dir,'host-check-'))
    identity=await directory(receipt)
    await syncDir(dir)
  }
  async function verifyIntent(){
    proven(await directory(dir)===owner&&await directory(receipt)===identity&&
      json(await stored(receipt,'intent.json'))===json(intent))
    signal?.throwIfAborted()
  }
  const observe=async(landing,plan)=>{
    await verifyIntent()
    return inspect(landing,plan,signal)
  }
  for(const profile of [undefined,...(fallback?[fallback]:[])]){
    signal?.throwIfAborted()
    const item=await compose({...composition,check:true,h5:true,...(profile?{h5Profile:profile}:{})})
    const {landing,candidate,replay}=item
    insist(seal===item.seal&&hash(candidate),'CHANGED')
    const attempt={profile:profile??'ordinary',candidate,structure:item.structure?.ok===true,
      partial:item.partial!==false||!!item.partialReplay,replayed:replay?.ok===true,
      observationOnly:!!profile||!!landing?.observationOnly,build:landing?.ok===true}
    attempt.observationOnly ||= attempt.partial||!attempt.structure
    attempts.push(attempt)
    if(!landing?.ok||!attempt.replayed){
      report.code=!attempt.replayed?'REPLAY':landing?safeCode(landing.reason??landing.code):'STRUCTURE'
      break
    }
    insist(hash(landing.dist)&&hash(landing.dependencies)&&hash(landing.evidence)&&landing.h5Profile===profile,'EVIDENCE')
    const mode=profile?{h5Profile:profile,observationOnly:true}:{}
    insist(landing.evidence===digest(json({seal,candidate,dependencies:landing.dependencies,dist:landing.dist,...mode})),
      'EVIDENCE')
    if(original)insist(candidate===original.candidate&&landing.dependencies===original.dependencies,'CHANGED')
    original??={candidate,dependencies:landing.dependencies}
    Object.assign(attempt,{dist:landing.dist,evidence:landing.evidence,dependencies:landing.dependencies})
    if(!receipt){
      signal?.throwIfAborted()
      await begin()
      intent={plan:report.plan,seal,gesture,candidate,dist:landing.dist,version:1}
      await persist(receipt,'intent.json',intent)
    }
    const check=await observe(landing,trial)
    checkInteraction(check)
    attempt.interaction=check
    report.code=check.code
    if(diagnose&&cold(check)){
      const diagnostic=await observe(landing,{entry:trial.entry,steps:[],diagnose:true,
        wait:{when:'before',ms:Math.min(trial.claim.ms,4000)}})
      attempt.observation=diagnostic
      checkObservation(diagnostic)
      const sample=diagnostic.diagnostic?.failure
      if(profile&&input.compareWebGL1&&permitsComparison(diagnostic)&&check.code==='SCRIPT'&&diagnostic.code==='SCRIPT'&&
        diagnostic.startedInput===false&&sample?.contexts?.includes('webgl2')&&
        ['FAILED','MIXED'].includes(sample.program?.link)){
        signal?.throwIfAborted()
        // Same dist, pristine browser. A comparison cannot supersede the failure.
        const comparison=await observe(landing,{...trial,graphics:'webgl1'})
        attempt.comparison={...comparison,graphics:'webgl1',observationOnly:true}
      }
    }
    // Verify the entire sealed source and repeat its frozen comparison after
    // the browser closes. Never use a second profile as proof for the first.
    const post=await compose({...composition,check:true})
    insist(post.candidate===candidate&&post.seal===seal&&post.replay?.ok===true&&
      post.partial===item.partial&&post.partialReplay===item.partialReplay&&
      post.structure?.ok===item.structure?.ok,'CHANGED')
    if(check.ok){
      report.status=attempt.observationOnly||attempt.partial||!attempt.structure?'observed':'host_checked'
      break
    }
    if(!permitsComparison(attempt.observation))break
  }
  signal?.throwIfAborted()
  if(receipt)await verifyIntent()
  else await begin()
  await persist(receipt,'receipt.json',report)
  return {...report,receipt}
}
