// An authorized, one-use observation of a sealed anonymous browser order.
// Neither source, diagnostics, screenshots nor provider text can leave here.
import {join} from 'node:path'
import {lstat} from 'node:fs/promises'
import {directory,registration} from './lab-entry.mjs'
import {digest,insist,save} from './studio-delegate.mjs'
import {checkLocalSpec} from './engineering-contract.mjs'
import {desktopScopeIssue} from './desktop-scope.mjs'
import {clean} from './project-files.mjs'
import {testIssue} from './engineering-test-format.mjs'
import {observeDesktopOnce} from './project-tests.mjs'
import {checkUI,validateUI} from './engineering-ui.mjs'

const json=JSON.stringify
const game='src/desktop/game.js',entry='src/desktop/index.html'
const exists=p=>lstat(p).catch(e=>{if(e.code!=='ENOENT')throw e})
// JSON.parse otherwise accepts duplicate keys. Only the literal single path
// and one JSON string can be observed. The marker never authorizes a rewrite.
const one=/^\s*\{\s*"files"\s*:\s*\{\s*"src\/desktop\/game\.js"\s*:\s*"(?:[^"\\]|\\.)*"\s*\}\s*\}\s*$/u

export async function probeDesktop({account,meta,state,input,root,ctx,signal,verify,reread,source,original}){
  const {stamp,spec,approval}=meta
  insist(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).sort().join(',')==='once,receipt,steps,tests'&&input.once===true&&
    typeof input.receipt==='string'&&/^[a-f0-9]{64}$/.test(input.receipt)&&
    Number.isSafeInteger(input.tests)&&input.tests>=1&&input.tests<=64&&
    Number.isSafeInteger(input.steps)&&input.steps>0,'INPUT')
  insist(account.id===spec.project&&account.id!=='maoe'&&spec.desktop&&spec.priorRevision&&
    spec.ui?.entry===entry&&spec.ui.steps.length===input.steps&&
    state?.status==='failed'&&state.phase==='implement'&&state.code==='SCOPE'&&
    state.steps.length===1&&state.steps[0].hash===input.receipt,'STALE')
  const key=join(root,'desktop-probe-'+approval),marker=key+'.once.json',resultPath=key+'.result.json'
  insist(!await exists(marker)&&!await exists(resultPath),'PROBE_USED')
  const bound=async()=>{
    verify()
    const now=await ctx()
    insist(now.linked&&now.id===account.id&&now.owner===account.owner&&now.home===account.home,'SCOPE')
    const registry=join(now.home,'.maoe-independent','intake','projects',now.id)
    await directory(registry)
    const project=await registration(join(registry,'project.json'))
    insist(project.id===spec.project&&project.parked===false&&
      await directory(project.root,false)===project.identity,'CHANGED')
    // Archived anonymous frames only; never substitute a newer checkout.
    checkLocalSpec(project,meta)
    const current=await reread()
    insist(json(current.meta)===json(meta)&&json(current.state)===json(state),'CHANGED')
    const old=await original()
    const {parent,output,raw}=await source()
    const report=old.state.steps.find(x=>x.phase==='tests')?.report
    insist(json(parent.meta)===json(old.meta)&&report?.match(/^隔离测试通过 ([1-9]\d?) 项/u)?.[1]===String(input.tests)&&
      json(await original())===json(old)&&one.test(raw)&&digest(raw)===input.receipt,'RECHECK')
    const files=parent.files
    insist(Object.values(files).every(clean)&&!testIssue({content:files[spec.tests[0]]})&&
      desktopScopeIssue(files,output,spec).issue==='COUNTER_PATTERN','PROBE_POLICY')
    const assembled={...files,[game]:output.files[game]}
    validateUI(spec.ui,Object.keys(assembled))
    const proof=digest(json({approval,prior:parent.proof,state,files:assembled,ui:spec.ui,input}))
    verify()
    return {files,output,assembled,proof}
  }
  const {files,output,assembled,proof}=await bound()
  const check=async()=>insist((await bound()).proof===proof,'CHANGED')
  await check()
  const grant=json({approval,proof,at:Date.now()})
  await save(marker,grant).catch(e=>{if(e.code==='EEXIST')insist(false,'PROBE_USED');throw e})
  const stable=async()=>{
    await check()
    insist(json(await registration(marker))===grant,'CHANGED')
    verify()
  }
  const result={status:'blocked',consumed:true,authorized:false,accepted:false,
    modelCalls:0,archived:true,interactive:false,uiStarted:false}
  await stable()
  const test=await observeDesktopOnce(files,output,spec,signal)
  await stable()
  if(test.issue)result.issue=test.issue
  else{
    result.tests=test.tests
    result.failures=test.failures
    if(test.tests!==input.tests)result.issue='PROBE_COUNT'
    else if(!test.ok||test.failures!==0)result.issue='PROBE_ASSERTION'
    else{
      result.uiStarted=true
      const ui=await checkUI(assembled,spec.ui,signal)
      if(!ui.ok)result.issue=ui.code==='UI_ENVIRONMENT'?'UI_ENVIRONMENT':'UI_FAILED'
      else{
        result.views=2
        result.stepsPerView=input.steps
        result.interactive=ui.interactive===true
        if(!result.interactive)result.issue='UI_NO_CHANGE'
        else result.status='observed'
      }
    }
  }
  await stable()
  await save(resultPath,json({approval,proof,...result}))
  return result
}
