// Internal, in-memory handoff after both worker outputs have been verified.
// The partition checks the original TS bindings and the type-erased dispatches.
import {posix} from 'node:path'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {partition} from './helmet-dual-graph.mjs'

class Refusal extends Error {}
function check(ok,code){
  if(!ok)throw new Refusal('HOST_'+code)
}

function addresses(workers){
  check(workers&&Object.getPrototypeOf(workers)===Object.prototype&&
    Reflect.ownKeys(workers).length===2,'WORKERS')
  const result={}
  for(const role of ['mesh','detail']){
    const d=Object.getOwnPropertyDescriptor(workers,role)
    check(d?.enumerable&&Object.hasOwn(d,'value')&&typeof d.value==='string'&&
      d.value.length===64&&/^[a-f0-9]{64}$/.test(d.value),'DIGEST')
    result[role]=d.value
  }
  check(result.mesh!==result.detail,'DUPLICATE')
  return result
}

function insideFunction(node){
  for(let p=node.parent;p;p=p.parent){
    if(ts.isFunctionLike(p)&&p.body===node)return true
    node=p
  }
  return false
}

// The original graph already requires unshadowed bare Worker and URL bindings.
// Only rewrite those exact expressions. Do not accept another constructor
// selected by indexing or evaluating a callee in the host graph.
function sites(name,text){
  const file=ts.createSourceFile(name,text,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const calls=[]
  function visit(node){
    if(ts.isElementAccessExpression(node)&&ts.isStringLiteralLike(node.argumentExpression))
      check(!['Worker','URL','SharedWorker','importScripts','eval','Function']
        .includes(node.argumentExpression.text),'DYNAMIC')
    if(ts.isNewExpression(node)){
      let callee=node.expression
      while(ts.isPropertyAccessExpression(callee)&&!callee.questionDotToken)callee=callee.expression
      check(ts.isIdentifier(callee),'DYNAMIC')
      if(node.expression===callee&&callee.text==='Worker'){
        check(insideFunction(node)&&node.arguments?.length===1,'SITE')
        calls.push({from:node.getStart(file),to:node.end,arg:node.arguments[0]})
      }
    }
    ts.forEachChild(node,visit)
  }
  visit(file)
  return calls
}

function project(sources,digests){
  const {host,mesh,detail}=partition(sources)
  const {entry,files}=host
  const targets=new Map([[mesh.entry,'mesh'],[detail.entry,'detail']])
  const source=files[entry],changes=[]
  for(const [name,text] of Object.entries(files)){
    const calls=sites(name,text)
    check(calls.length===(name===entry?2:0),'SITES')
    for(const {from,to,arg} of calls){
      // partition has proved a literal, same-directory .ts URL and import.meta.url.
      check(ts.isNewExpression(arg)&&ts.isIdentifier(arg.expression)&&arg.expression.text==='URL'&&
        arg.arguments?.length===2&&ts.isStringLiteral(arg.arguments[0]),'URL')
      const ref=arg.arguments[0].text
      const target=posix.join(posix.dirname(entry),ref)
      const role=targets.get(target)
      check(role&&targets.delete(target),'TARGET')
      const replacement='new Worker("./'+role+'-'+digests[role]+'.js")'
      changes.push({from,to,replacement,raw:text.slice(from,to)})
    }
  }
  check(!targets.size&&changes.length===2&&changes[0].to<=changes[1].from,'SITES')
  let start=0,projected=''
  for(const change of changes){
    projected+=source.slice(start,change.from)
    change.at=projected.length
    projected+=change.replacement
    start=change.to
  }
  projected+=source.slice(start)

  // Reparse at the new offsets. TypeScript positions count UTF-16 code units,
  // so slice the string first, then compare the restored UTF-8 bytes.
  const output=sites(entry,projected)
  check(output.length===2,'RESTORE')
  let restored=projected
  for(let i=output.length-1;i>=0;i--){
    const {from,to,arg}=output[i],{at,replacement,raw}=changes[i]
    check(from===at&&ts.isStringLiteral(arg)&&restored.slice(from,to)===replacement,'RESTORE')
    restored=restored.slice(0,from)+raw+restored.slice(to)
  }
  check(Buffer.from(restored).equals(Buffer.from(source)),'RESTORE')
  return {entry,files:{...files,[entry]:projected},restored:true,sites:2}
}

export function prepareHost(sources,workers){
  try{
    check(arguments.length===2,'INPUT')
    return project(sources,addresses(workers))
  }catch(error){
    throw Error(error instanceof Refusal?error.message:'HOST_GRAPH')
  }
}
