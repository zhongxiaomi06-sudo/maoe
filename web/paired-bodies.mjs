// Only two or three independently accepted red orders can share this host.
// The host loader authenticates each order, frame and frozen test and re-runs
// its red/green gate against the same project proof before this point.
import {matchRedBlock} from './baseline-gate.mjs'
import {applyBlocks,extractBody} from './composition-blocks.mjs'
import {replayBlocks} from './composition-replay.mjs'
import {verifyBodyLayout} from './project-semantic.mjs'
import {insist} from './studio-delegate.mjs'

export function sameBodyTarget(blocks){
  return Array.isArray(blocks)&&[2,3].includes(blocks.length)&&Array.from(blocks).every(b=>
    b?.fragment==='body'&&Array.isArray(b.targets)&&b.targets.length===1&&
    typeof b.targets[0]==='string'&&b.targets[0]===blocks[0].targets[0])
}

export async function preparePair({id,blocks,original,selected,getSource,signal}){
  signal?.throwIfAborted()
  insist(sameBodyTarget(blocks)&&selected instanceof Map&&selected.size===blocks.length,'SCOPE')
  const target=blocks[0].targets[0]
  insist(/\.m?ts$/.test(target)&&new Set(blocks.map(b=>b.order)).size===blocks.length&&
    blocks.every((b,i)=>blocks.slice(0,i).every(a=>a.last<b.first||b.last<a.first)),'SCOPE')
  const suites=new Set()
  for(const block of blocks){
    const entry=selected.get(block.order),spec=entry?.run?.spec
    insist(spec?.red&&entry.run.approval===block.order&&spec.project===id&&
      spec.sourceMode==='contract'&&spec.acceptance==='patch'&&!spec.ui&&!spec.context?.length&&
      [spec.files,spec.local,spec.tests].every(list=>Array.isArray(list)&&list.length===1)&&
      entry.files&&[block.source,spec.tests[0]].every(path=>Object.hasOwn(entry.files,path))&&
      (blocks.length===2||typeof entry.frame==='string'&&/^[a-f0-9]{64}$/.test(entry.frame)),'SCOPE')
    matchRedBlock(block.order,entry,blocks)
    const suite=entry.files[spec.tests[0]]
    insist(typeof suite==='string'&&suite.trim()&&!suites.has(suite),'SCOPE')
    suites.add(suite)
  }

  // Always apply one complete, exclusive body. Verify each original anchor
  // before calculating offsets. Only earlier ranges change its LF position.
  const apply=(block,files)=>applyBlocks({id,files,blocks:[block],getSource}).get(target)
  const single=new Map(blocks.map(b=>[b,apply(b,original)]))
  function append(block,installed,bytes){
    const delta=installed.reduce((sum,b)=>b.last<block.first?
      sum+(b.pickLast-b.pickFirst)-(b.last-b.first):sum,0)
    const shifted={...block,first:block.first+delta,last:block.last+delta}
    const intermediate=new Map(original).set(target,bytes)
    return {shifted,intermediate,bytes:apply(shifted,intermediate)}
  }
  // Each order goes last once. With three orders also check both ways
  // of installing its siblings, covering all six permutations.
  const pairs=blocks.map(block=>{
    const others=blocks.filter(b=>b!==block),[a,b]=others
    let bytes=single.get(a)
    if(b){
      bytes=append(b,[a],bytes).bytes
      insist(bytes.equals(append(a,[b],single.get(b)).bytes),'CHANGED')
    }
    return append(block,others,bytes)
  })
  const final=pairs[0].bytes
  insist(pairs.every(p=>final.equals(p.bytes))&&!final.equals(original.get(target)),'CHANGED')
  // A preview must also refuse invalid bindings in the combined host.
  async function layoutOf(block,before,after){
    const text=selected.get(block.order).files[block.source]
    const {layout}=extractBody(block,before,after,text)
    const valid=await verifyBodyLayout(layout,signal)
    signal?.throwIfAborted()
    insist(valid,'FRAGMENT')
  }
  for(const block of blocks)await layoutOf(block,original.get(target),single.get(block))
  for(const {shifted,intermediate} of pairs)await layoutOf(shifted,intermediate.get(target),final)

  // Replay extracts the body from the *actual* final candidate. The prefix
  // and suffix include every other replacement and must match exactly.
  async function replay(candidate){
    signal?.throwIfAborted()
    insist(Buffer.isBuffer(candidate.get(target))&&final.equals(candidate.get(target)),'CHANGED')
    const rows=[]
    for(const {shifted,intermediate} of pairs){
      const result=await replayBlocks({id,blocks:[shifted],original:intermediate,candidate,selected,signal})
      insist(result.partial&&result.rows.length===1,'SCOPE')
      rows.push(result.rows[0])
    }
    insist(Buffer.isBuffer(candidate.get(target))&&final.equals(candidate.get(target)),'CHANGED')
    const ok=rows.every(({before,after})=>before.kind==='assertion'&&before.failures.length>0&&
      after.ok&&before.tests===after.tests)
    return {ok,rows,partial:true}
  }
  return {changed:new Map([[target,Buffer.from(final)]]),replay}
}
