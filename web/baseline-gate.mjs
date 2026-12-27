// Optional, local-only reproduction. Neither the original bytes, their
// location nor the diagnostic are part of the prompt or a candidate bundle.
import {readBound} from './project-proof.mjs'
import {digest,insist} from './studio-delegate.mjs'
import {localModule,verifyLocal} from './project-local-tests.mjs'
import {verifyBodyLayout} from './project-semantic.mjs'
import {bodyTarget} from './composition-blocks.mjs'
import {clean} from './project-files.mjs'

const requireScope=value=>insist(value,'BASELINE_SCOPE')
const checked=value=>insist(value,'BASELINE_CHANGED')
const lineLimit=160*1024
export function redSpec(input,p) {
  if(!Object.hasOwn(input,'red'))return {}
  const {red,files,local,goal}=input
  requireScope(red&&typeof red==='object'&&!Array.isArray(red)&&
    Object.keys(red).sort().join(',')==='beforeHash,first,header,last')
  const {header,first,last,beforeHash}=red
  requireScope((input.sourceMode??'contract')==='contract'&&
    (input.acceptance??'patch')==='patch'&&!input.ui&&files.length===1&&
    localModule(p.id,files[0])&&/\.m?ts$/.test(files[0])&&
    Array.isArray(local)&&local.length>0&&local.length<=2&&local.every(t=>bodyTarget(p.id,t))&&
    Number.isSafeInteger(first)&&Number.isSafeInteger(last)&&first>=1&&last>=first&&last<=lineLimit&&
    typeof beforeHash==='string'&&/^[0-9a-f]{64}$/.test(beforeHash)&&
    typeof header==='string'&&header.length<=1600&&goal.includes(header)&&
    /^export (?:async )?function [a-zA-Z_$][\w$]*\([^\r\n\u2028\u2029]*\)\s*:\s*(?:void|Promise<void>)\s*\{$/.test(header)&&
    !/[\r\n\u2028\u2029]/.test(header))
  return {red:{header,first,last,beforeHash}}
}

// Never follow a path supplied by a model. These are already registered,
// hash-bound, explicitly named local inputs. The header is part of the
// anonymous contract, so there is no generated shim or host dependency.
export async function originalWrapper({spec,profile,proof},signal,implementation){
  const {first,last,beforeHash,header}=spec.red
  const rows=new Map(proof.files.map(r=>[r.path,r.hash]))
  const original=[]
  let wrapper
  for(const path of spec.local){
    signal?.throwIfAborted()
    requireScope(rows.has(path)&&bodyTarget(profile.id,path))
    const raw=await readBound(profile.root,path,rows.get(path),profile.identity,profile.id,profile)
    requireScope(raw.length<=lineLimit)
    const host=raw.toString('utf8')
    checked(Buffer.from(host).equals(raw)&&!host.includes('\0'))
    const lines=host.split('\n')
    checked(last<=lines.length-(lines.at(-1)===''?1:0))
    const body=lines.slice(first-1,last).join('\n')
    const framed='\n'+host+(host.endsWith('\n')?'':'\n'),needle='\n'+body+'\n'
    checked(body.length&&digest(body)===beforeHash&&framed.indexOf(needle)===framed.lastIndexOf(needle))
    const old=header+'\n'+body+'\n}'
    requireScope(clean(old)&&Buffer.byteLength(old)<=48000)
    checked(!wrapper||wrapper===old)
    wrapper=old
    const text=implementation===undefined?old:implementation
    const pick=bodyRange(text,header)
    const after=[...lines.slice(0,first-1),...pick.lines,...lines.slice(last)].join('\n')
    const layout=[text,host,after,2,pick.last,first,last]
    const valid=await verifyBodyLayout(layout,signal,path.endsWith('.tsx'))
    signal?.throwIfAborted()
    insist(valid,'BASELINE_LAYOUT')
    original.push(rows.get(path))
  }
  return {wrapper,original}
}
function bodyRange(text,header){
  requireScope(typeof text==='string')
  const lines=text.replace(/\n$/,'').split('\n')
  insist(lines.length>=3&&lines[0]===header&&lines.at(-1)==='}','BASELINE_LAYOUT')
  return {lines:lines.slice(1,-1),last:lines.length-1}
}

export async function reproduce(run,files,signal){
  const {spec}=run
  const {wrapper,original}=await originalWrapper(run,signal)
  const test=spec.tests[0],source=spec.files[0]
  const text=files[test]
  requireScope(typeof text==='string'&&spec.tests.length===1)
  const sandboxFiles=new Map([[test,Buffer.from(text)],[source,Buffer.from(wrapper)]])
  let failure
  const result=await verifyLocal({id:spec.project,files:sandboxFiles,
    selection:{modules:[source],tests:[test]},signal},r=>{failure=r},2,true)
  signal?.throwIfAborted()
  insist(!result.ok,'BASELINE_GREEN')
  const kind=failure?.kind
  insist(kind==='assertion'&&failure.failures.length>0,({
    types:'BASELINE_TYPES',evidence:'BASELINE_EVIDENCE',runtime:'BASELINE_RUNTIME',
    environment:'TEST_ENVIRONMENT'
  })[kind]??'BASELINE_SCOPE')
  return {kind,tests:failure.tests,failures:failure.failures.length,testHash:digest(text),
    proof:digest(JSON.stringify([run.approval,original,digest(text),failure]))}
}

export async function greenBody(run,files,signal){
  const {spec}=run
  const test=spec.tests[0],source=spec.files[0]
  await originalWrapper(run,signal,files[source])
  const map=new Map([test,source].map(t=>[t,Buffer.from(files[t])]))
  let failure
  const result=await verifyLocal({id:spec.project,files:map,selection:{modules:[source],tests:[test]},signal},r=>{failure=r},2)
  signal?.throwIfAborted()
  insist(failure?.kind!=='environment','TEST_ENVIRONMENT')
  insist(result.ok,'BASELINE_EVIDENCE')
  return result.tests
}

// A gated approval can only be replayed into the original owner-bound
// statements, never as an arbitrary untested fragment or a deployment.
export function matchRedBlock(order,entry,blocks){
  const {spec}=entry.run
  if(!spec.red)return
  const bound=blocks.filter(b=>b?.order===order)
  requireScope(bound.length===1)
  const [b]=bound,{header,first,last,beforeHash}=spec.red
  requireScope(b.source===spec.files[0]&&b.fragment==='body'&&b.beforeHash===beforeHash&&
    b.first===first&&b.last===last&&b.pickFirst===2&&
    b.pickLast===bodyRange(entry.files[b.source],header).last&&
    JSON.stringify(b.targets)===JSON.stringify(spec.local))
}
