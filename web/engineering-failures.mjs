// Reconstruct both *failed* implementations from existing private receipts.
// No project reader, cloud client, dispatcher, acceptance or state mutation.
import {lstat} from 'node:fs/promises'
import {join} from 'node:path'
import {checkLocalSpec,mergeFiles} from './engineering-contract.mjs'
import {privateText,readKimiReceipt} from './engineering-receipts.mjs'
import {caps} from './engineering-policy.mjs'
import {registration} from './lab-entry.mjs'
import {clean} from './project-files.mjs'
import {digest,insist,routes} from './studio-delegate.mjs'

const json=JSON.stringify
const optional=p=>registration(p).catch(e=>{if(e.code!=='ENOENT')throw e})
const check=ok=>insist(ok,'RECHECK')
function answer(text,key){
  let obj
  try{obj=JSON.parse(text)}catch{check(false)}
  check(obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).length===1&&Object.hasOwn(obj,key))
  return obj[key]
}
export async function frozenTest(dir,step,prompt){
  const path=join(dir,'test-1'),model=routes.director
  const key=digest(json({model,prompt,deep:true}))
  const req=await registration(path+'.request.json'),r=await registration(path+'.receipt.json')
  const text=await privateText(path+'.txt',98304)
  check(step.node==='test-1'&&step.id==='codex'&&step.ok===true&&step.model===model&&
    req.key===key&&req.model===model&&req.node===step.node&&req.deep===true&&
    req.provider==='codex-cli'&&req.role==='director'&&req.effort===undefined&&
    await privateText(path+'.task.md',caps.prompt)===prompt&&
    r.key===key&&r.node===step.node&&r.model===model&&r.actual===model&&r.harness==='native-v1'&&
    r.hash===digest(text)&&step.hash===r.hash&&r.ms===step.ms&&
    ['input','output'].every(k=>Number.isSafeInteger(r[k])&&r[k]>0&&r[k]===step[k])&&
    !await lstat(path+'.failure.json').catch(e=>{if(e.code!=='ENOENT')throw e}))
  const content=answer(text,'content')
  check(clean(content)&&Buffer.byteLength(content)<=8000&&content.includes('node:test')&&content.includes('node:assert'))
  return content
}

export async function failureFrames({dir,project,meta,state,requestText,restore}){
  const {spec,stamp}=meta
  insist(state?.status==='failed'&&state.code==='REPAIR_LIMIT'&&state.phase==='validate'&&
    !state.pending&&!state.reservedRetry&&!state.bundle&&state.repairs===1&&spec.maxRepairs===1&&
    state.tester==='codex'&&state.author==='kimi'&&Array.isArray(state.steps)&&
    json(state.steps.map(s=>s.phase))===json(['test','implement','tests','implement','tests']),'STALE')
  checkLocalSpec(project,meta)
  insist(spec.sourceMode==='contract'&&!spec.context.length&&!spec.ui&&spec.files.length===1&&
    spec.tests.length===1&&json(stamp.hashes)==='{}'&&json(stamp.models)===json(routes),'SCOPE')
  const verify=async files=>{
    const key=digest(json(files))
    check(json(await restore(dir,key))===json(files))
    return key
  }
  const {steps}=state,frames=[]
  await verify({})
  const test=await frozenTest(dir,steps[0],requestText('test',spec,{},undefined))
  let current={[spec.tests[0]]:test},feedback
  await verify(current)
  for(const [round,index] of [1,3].entries()){
    const step=steps[index],result=steps[index+1]
    check(step.node==='implement-'+(index+1)&&step.id==='kimi'&&step.ok===false&&result.ok===false&&
      step.effort===spec.implementationEffort&&step.hash&&step.model&&step.input&&step.output&&
      Number.isSafeInteger(step.ms)&&!step.unconfirmed)
    const {text}=await readKimiReceipt(dir,step,requestText('implement',spec,current,feedback))
    current=mergeFiles(current,answer(text,'files'),spec)
    const key=await verify(current)
    const saved=await optional(join(dir,'failure-'+round+'.json'))
    if(saved!==undefined)check(saved&&clean(saved.diagnostic)&&saved.diagnostic.length<=1600&&saved.diagnostic)
    if(!round){
      // Only the first diagnostic can be authenticated by a later request.
      feedback=[result.report,saved?.diagnostic].filter(Boolean)
      check(json(feedback)===json(state.feedback))
    }else check(state.frame===key)
    frames.push({step:index+1,files:current,detail:saved?.diagnostic})
  }
  return frames
}
