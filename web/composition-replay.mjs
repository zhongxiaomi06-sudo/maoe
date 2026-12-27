// Compare the complete original and composed target under the name expected by
// an already verified order. The model and the project's own scripts are absent.
import {createHash} from 'node:crypto'
import {caps,policy} from './engineering-policy.mjs'
import {localModule,verifyLocal} from './project-local-tests.mjs'
import {bodyTarget,extractBody} from './composition-blocks.mjs'
import {verifyBodyLayout} from './project-semantic.mjs'

const digest=value=>createHash('sha256').update(value).digest('hex')
const check=ok=>{if(!ok)throw Object.assign(Error('SCOPE'),{code:'SCOPE'})}
const blocked=kind=>({ok:false,tests:0,kind})
const format=name=>/\.m?js$/.test(name)?'esm':/\.m?ts$/.test(name)?'ts':name.endsWith('.cjs')?'cjs':null

function frozen(id,order,source,entry){
  const spec=entry?.run?.spec
  check(spec&&Array.isArray(spec.files)&&spec.files.includes(source)&&
    Array.isArray(spec.tests)&&spec.tests.length>0&&spec.tests.length<caps.paths&&
    new Set(spec.tests).size===spec.tests.length&&
    (spec.project===undefined||spec.project===id)&&
    (entry.run.approval===undefined||entry.run.approval===order)&&
    (entry.run.profile===undefined||entry.run.profile.id===id))
  // This runner swaps precisely one implementation. Do not invent a hybrid
  // by adding model implementations for the remaining targets.
  if(spec.files.length!==1||spec.context?.some(p=>!spec.tests.includes(p)&&/\.(?:[mc]?js|m?ts|json)$/.test(p)))
    return null
  const tests=[...spec.tests]
  const names=new Map(),ids=[]
  for(const path of tests){
    check(typeof path==='string'&&path.endsWith('.test.mjs')&&policy(id,path).external&&
      Object.hasOwn(entry.files,path)&&typeof entry.files[path]==='string'&&entry.files[path].isWellFormed())
    const bytes=Buffer.from(entry.files[path])
    names.set(path,bytes)
    ids.push(digest(bytes))
  }
  return {tests,names,ids}
}

async function checkVersion(id,order,source,bytes,suite,signal,bodyLine){
  signal?.throwIfAborted()
  const files=new Map(suite.names)
  files.set(source,bytes)
  let failure
  const result=await verifyLocal({id,files,selection:{modules:[source],tests:suite.tests},signal},
    evidence=>{failure=evidence},bodyLine)
  signal?.throwIfAborted()
  if(result.ok)return {ok:true,tests:result.tests,kind:'passed'}
  if(failure?.kind!=='assertion')return blocked(failure?.kind??'scope')
  // A stable identifier for the frozen case, never a hash of actual/expected
  // business values or arbitrary console output. Lines refer to test declarations.
  const failures=failure.failures.map(({suite:number,index,line,type})=>{
    const summary=digest(JSON.stringify([order,suite.ids[number-1],number,index,line,type]))
    return {suite:number,index,line,type,summary}
  })
  return {ok:false,tests:failure.tests,kind:'assertion',failures}
}

export async function replayBlocks({id,blocks,original,candidate,selected,signal}){
  signal?.throwIfAborted()
  check(Array.isArray(blocks)&&blocks.length<=caps.paths&&original instanceof Map&&
    candidate instanceof Map&&selected instanceof Map)
  const jobs=new Map(),rows=[]
  for(const block of blocks){
    const {order,source,targets,fragment}=block
    check(typeof order==='string'&&/^[0-9a-f]{64}$/.test(order)&&localModule(id,source)&&
      Array.isArray(targets)&&targets.length>0&&targets.length<=caps.paths)
    const suite=frozen(id,order,source,selected.get(order))
    if(fragment!==undefined){
      const spec=selected.get(order).run.spec
      check(fragment==='body'&&suite&&spec.sourceMode==='contract'&&!spec.context?.length&&
        format(source)==='ts'&&targets.every(t=>blocks.filter(b=>b.targets.includes(t)).length===1))
    }
    for(const target of targets){
      check(typeof target==='string'&&policy(id,target).writable)
      const key=JSON.stringify([order,source,target])
      if(jobs.has(key))continue
      const before=original.get(target),after=candidate.get(target)
      check(Buffer.isBuffer(before)&&Buffer.isBuffer(after)&&jobs.size<caps.paths)
      const compatible=fragment==='body'?bodyTarget(id,target):
        localModule(id,target)&&format(source)===format(target)
      const reason=!suite?'mixed':!compatible?'scope':null
      jobs.set(key,{order,source,target,suite,reason,before,after,block})
    }
  }
  for(const {order,source,target,suite,reason,before,after,block} of jobs.values()){
    const run=(bytes,line)=>reason?blocked(reason):checkVersion(id,order,source,bytes,suite,signal,line)
    if(block.fragment==='body'){
      check(!reason)
      const {old,next,bodyHash,layout}=extractBody(block,before,after,selected.get(order).files[source])
      const valid=await verifyBodyLayout(layout,signal,target.endsWith('.tsx'))
      signal?.throwIfAborted()
      if(!valid)throw Object.assign(Error('FRAGMENT'),{code:'FRAGMENT'})
      rows.push({order,source,target,mode:'body',bodyHash,
        before:await run(old,block.pickFirst),after:await run(next,block.pickFirst)})
    }else rows.push({order,source,target,before:await run(before),after:await run(after)})
  }
  signal?.throwIfAborted()
  return {ok:rows.length>0&&rows.every(row=>row.after.ok),rows,
    ...(rows.some(row=>row.mode==='body')?{partial:true}:{})}
}
