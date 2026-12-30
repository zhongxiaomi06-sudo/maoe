// Trace only the input lifetime. Never register a handler or run the original component.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {frameUnit,valueUse} from './helmet-walk-source.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const stamp=node=>[node.kind,node.getStart(),node.end,sha(node.getText())]
const inside=(a,b)=>a.pos>=b.pos&&a.end<=b.end
const simple=node=>!!node&&ts.isIdentifier(node)&&node.text===node.getText()
const events=['keydown','keyup','blur']
const operations=['addEventListener','removeEventListener']
class Refusal extends Error {}
function check(ok,why){if(!ok)throw new Refusal('KEYS_'+why)}
function visit(node,run){
  if(ts.isTypeNode(node))return
  run(node)
  ts.forEachChild(node,child=>{visit(child,run)})
}
function plain(fn,args){
  return fn&&(ts.isArrowFunction(fn)||ts.isFunctionExpression(fn)||ts.isFunctionDeclaration(fn))&&
    !fn.asteriskToken&&!fn.modifiers?.length&&fn.body&&fn.parameters.length===args&&
    fn.parameters.every(p=>simple(p.name)&&!p.dotDotDotToken&&!p.initializer&&!p.questionToken)
}
function handler(d,arity){
  check(ts.isVariableDeclaration(d)&&simple(d.name)&&plain(d.initializer,arity)&&
    d.parent.declarations.length===1&&(d.parent.flags&ts.NodeFlags.Const)!==0&&
    ts.isVariableStatement(d.parent.parent),'HANDLER')
  return {stmt:d.parent.parent,fn:d.initializer}
}

function registrations(unit,component){
  const calls=new Map()
  visit(component,n=>{
    if(!ts.isCallExpression(n)||!ts.isPropertyAccessExpression(n.expression))return
    const prop=n.expression,method=operations.indexOf(prop.name.text)
    const [event,handle]=n.arguments
    if(method<0||!event||!ts.isStringLiteral(event)||!events.includes(event.text))return
    const id=method*3+events.indexOf(event.text)
    check(!calls.has(id)&&!n.questionDotToken&&!prop.questionDotToken&&
      ts.isExpressionStatement(n.parent)&&n.arguments.length===2&&
      simple(prop.expression)&&simple(handle)&&prop.name.getText()===prop.name.text,'SITE')
    const target=prop.expression
    check(target.text==='window'&&!unit.binding(target),'TARGET')
    const declaration=unit.binding(handle)
    check(declaration&&inside(declaration,component),'BINDING')
    calls.set(id,{node:n,receiver:target.text,declaration})
  })
  check(calls.size===6,'SITES')
  const all=Array.from({length:6},(_,i)=>calls.get(i))
  for(const [i,row] of all.slice(0,3).entries()){
    check(all[i+3].declaration===row.declaration&&all[i+3].receiver===row.receiver,
      'CLEANUP')
  }
  check(all[0].declaration===all[1].declaration&&all[0].declaration!==all[2].declaration&&
    all[0].receiver===all[1].receiver,'PAIR')
  return all
}

// The handler uses the player directly. Movement uses a local alias in the
// second statement. Match both origins and the property, not the Set's name.
function keySet(unit,handlers){
  const player=unit.outer[0],uses=[],keys=new Set(),counts=[0,0,0,0]
  const methods=['add','delete','clear','has']
  const alias=unit.rows[1]
  check(ts.isVariableStatement(alias)&&alias.declarationList.declarations.length===1&&
    (alias.declarationList.flags&ts.NodeFlags.Const)!==0,'ALIAS')
  const local=alias.declarationList.declarations[0]
  check(simple(local.name)&&simple(local.initializer)&&unit.binding(local.initializer)===player,'ALIAS')
  const sections=[handlers[0].fn,handlers[1].fn,unit.rows[4]]
  sections.forEach((section,i)=>visit(section,n=>{
    if(ts.isFunctionLike(n)&&i<2)check(n===section,'NESTED')
    if(!ts.isCallExpression(n)||!ts.isPropertyAccessExpression(n.expression))return
    const j=methods.indexOf(n.expression.name.text)
    if(j<0)return
    const set=n.expression.expression
    if(!ts.isPropertyAccessExpression(set)||!simple(set.expression))return
    if(unit.binding(set.expression)!==(i===2?local:player))return
    check(i===[0,0,1,2][j]&&simple(set.name)&&simple(n.expression.name)&&!set.questionDotToken&&
      !n.questionDotToken&&!n.expression.questionDotToken&&n.arguments.length===(j===2?0:1),'METHOD')
    if(i===0){
      const arg=n.arguments[0]
      check(ts.isPropertyAccessExpression(arg)&&!arg.questionDotToken&&arg.name.getText()==='code'&&
        simple(arg.expression)&&unit.binding(arg.expression)===section.parameters[0],'CODE')
    }
    if(i===2){
      const fn=ts.findAncestor(n.parent,ts.isFunctionLike)
      check(fn&&ts.isArrowFunction(fn)&&plain(fn,1)&&simple(n.arguments[0])&&
        unit.binding(n.arguments[0])===fn.parameters[0]&&ts.isCallExpression(fn.parent)&&
        fn.parent.arguments.length===1&&fn.parent.arguments[0]===fn&&
        ts.isPropertyAccessExpression(fn.parent.expression)&&
        fn.parent.expression.name.getText()==='some','POLL')
    }
    counts[j]++
    keys.add(set.name.text)
    uses.push([i,stamp(n)])
  }))
  check(counts.every(n=>n===1)&&keys.size===1,'STATE')
  return [stamp(player),stamp(local),stamp(unit.rows[4]),uses]
}

function importedHook(unit,n,name){
  check(simple(n)&&n.text===name,'HOOK')
  const d=unit.binding(n)
  check(d&&ts.isImportSpecifier(d)&&!d.propertyName&&!d.isTypeOnly,'HOOK')
  const s=ts.findAncestor(d,ts.isImportDeclaration)
  check(s&&!s.importClause.isTypeOnly&&ts.isStringLiteral(s.moduleSpecifier)&&
    (name!=='useEffect'||s.moduleSpecifier.text==='react'),'HOOK')
  return stamp(s)
}

function lifetime(unit,component,rows,handlers){
  const body=rows[0].node.parent.parent,cleanup=rows[3].node.parent.parent
  check(ts.isBlock(body)&&ts.isBlock(cleanup)&&
    rows.slice(0,3).every(r=>r.node.parent.parent===body)&&
    rows.slice(3).every(r=>r.node.parent.parent===cleanup),'BLOCK')
  const exit=cleanup.parent,back=exit.parent,setup=body.parent,hook=setup.parent
  check(plain(exit,0)&&ts.isReturnStatement(back)&&back.expression===exit&&back.parent===body&&
    back===body.statements.at(-1)&&plain(setup,0)&&ts.isCallExpression(hook)&&
    !hook.questionDotToken&&hook.arguments[0]===setup&&ts.isExpressionStatement(hook.parent)&&
    hook.parent.parent===component,'EFFECT')
  check(ts.isArrowFunction(exit)&&ts.isArrowFunction(setup)&&hook.arguments.length===2&&
    ts.isArrayLiteralExpression(hook.arguments[1])&&hook.arguments[1].elements.length===2&&
    handlers.every(h=>ts.isArrowFunction(h.fn)&&ts.isBlock(h.fn.body)),'CALLBACK')
  const imports=[importedHook(unit,hook.expression,'useEffect'),importedHook(unit,unit.call.expression,'useFrame')]
  check(rows.slice(0,3).every((r,i)=>!i||r.node.pos>rows[i-1].node.pos)&&
    rows.slice(3).every((r,i)=>!i||r.node.pos>rows[i+2].node.pos),'ORDER')
  for(const {stmt} of handlers)check(stmt.parent===body&&stmt.end<=rows[0].node.getStart(),'OWNER')
  for(const {node} of rows.slice(0,3))check(node.end<=back.getStart(),'ORDER')
  return [imports,stamp(hook),stamp(exit),keySet(unit,handlers)]
}

function audit(unit,rows,handlers,ports,proofs,ownership){
  const external=new Map(),globals=new Set(),refs=[]
  let calls=0
  for(const {fn} of handlers)visit(fn,n=>{
    if(ts.isCallExpression(n))calls++
    if(!valueUse(n))return
    const d=unit.binding(n)
    if(!d){
      globals.add(n.text)
      refs.push([n.getStart(),sha(n.text)])
    }else if(!inside(d,fn)){
      if(!external.has(d))external.set(d,external.size)
      refs.push([n.getStart(),external.get(d)])
    }
  })
  const slots=[...external.keys()].map(d=>unit.outer.indexOf(d)+1)
  const counts={listeners:3,removals:3,handlers:2,bindings:external.size,
    globals:globals.size,shared:slots.filter(Boolean).length,calls}
  const proof=sha(JSON.stringify(['walk-keys',1,ts.version,proofs,unit.record.proof,ports,
    rows.map(r=>stamp(r.node)),handlers.map(h=>stamp(h.stmt)),[...external.keys()].map(stamp),
    refs,slots,ownership,counts]))
  return {...counts,proof}
}

export function traceKeys(input){
  try{
    check(arguments.length===1&&input&&Object.keys(input).sort().join(' ')==='bindings height ports proofs ranges','INPUT')
    const {height,bindings,ranges,ports,proofs}=input
    check(Array.isArray(proofs)&&proofs.length===2&&proofs[0]!==proofs[1]&&
      proofs.every(p=>typeof p==='string'&&/^[a-f0-9]{64}$/.test(p)),'PROOFS')
    const unit=frameUnit(height,bindings,ranges)
    check(Array.isArray(ports)&&ports.every((p,i)=>Number.isInteger(p)&&p>0&&
      (!i||p>ports[i-1])&&p<=unit.outer.length&&unit.outer[p-1]!==unit.world),'PORTS')
    const component=ts.findAncestor(unit.frame.parent,ts.isFunctionLike)?.body
    check(component&&ts.isBlock(component)&&unit.call.parent.parent===component,'COMPONENT')
    const rows=registrations(unit,component)
    const handlers=[handler(rows[0].declaration,1),handler(rows[2].declaration,0)]
    const ownership=lifetime(unit,component,rows,handlers)
    return audit(unit,rows,handlers,ports,proofs,ownership)
  }catch(e){
    throw Error(e instanceof Refusal?e.message:'KEYS_INPUT')
  }
}
