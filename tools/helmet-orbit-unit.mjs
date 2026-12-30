// In-memory lexical handoff only. Nothing evaluates or publishes the launcher.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {linkHold} from './helmet-gesture.mjs'
import {unit} from './helmet-preload.mjs'

const roles=['registry','background','layer','position','meter','ambience',
  'particles','audio','finish','node','image']
const portsOrder=['node','image','particles','audio','finish']
const reserved=new Set([...Object.getOwnPropertyNames(Object.prototype),
  'prototype','then','call','apply','bind'])
const sha=n=>createHash('sha256').update(n.getText(),'utf8').digest('hex')
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal('ORBIT_'+code)}

function locate(u,original,hold,orbit){
  const expected=[...original.pins,...roles.map(k=>original.display[k]),hold,orbit]
  const pins=new Set(expected)
  check(pins.size===16,'PIN')
  // Both registrations must identify whole, unique expression statements,
  // including any terminating semicolon but excluding leading trivia.
  let collection,stmt
  function scan(n){
    if(ts.isExpressionStatement(n)){
      const key=sha(n)
      if(key===expected[0]){check(!collection,'PIN');collection=n}
      if(key===orbit){check(!stmt,'PIN');stmt=n}
    }
    ts.forEachChild(n,scan)
  }
  scan(u.file)
  check(collection&&stmt,'PIN')
  const body=collection.parent
  // linkHold has verified the immediately invoked closure containing the
  // original registration. All 16 ranges must be direct children of it.
  check(ts.isBlock(body)&&stmt.parent===body,'SCOPE')
  const found=new Map()
  let end=-1
  for(const s of body.statements){
    if(!ts.isFunctionDeclaration(s)&&!ts.isVariableStatement(s)&&!ts.isExpressionStatement(s))continue
    const key=sha(s)
    if(!pins.has(key))continue
    const start=s.getStart(u.file)
    check(!found.has(key)&&end<=start&&start<s.end,'RANGE')
    found.set(key,s)
    end=s.end
  }
  check(found.size===16&&found.get(orbit)===stmt,'RANGE')
  const declarations=new Map()
  for(const role of roles){
    let d=found.get(original.display[role])
    if(role==='registry'||role==='audio'){
      check(ts.isVariableStatement(d)&&d.declarationList.declarations.length===1,'DECLARATION')
      d=d.declarationList.declarations[0]
    }else check(ts.isFunctionDeclaration(d),'DECLARATION')
    check(d.name&&ts.isIdentifier(d.name)&&u.bound(d.name,d)&&
      u.symbol(d.name)?.declarations?.length===1,'DECLARATION')
    declarations.set(role,d)
  }
  const keep=new Set([...expected.slice(3,9),orbit])
  const sources=[...found].filter(([k])=>keep.has(k)).map(([,s])=>s)
  const ports=portsOrder.map(k=>declarations.get(k).name.getText(u.file))
  check(sources.length===7&&new Set(ports).size===5,'SCOPE')
  return {stmt,declarations,sources,ports}
}

// The discarded launcher may look up a chapter by its runtime key. It may
// not alias the table or change a slot outside a unique direct registration.
function registrations(u,registry,stmt){
  const keys=new Set()
  let selected=false
  for(const id of u.refs(registry)){
    const field=id.parent
    check((ts.isPropertyAccessExpression(field)||ts.isElementAccessExpression(field))&&
      field.expression===id&&!ts.isOptionalChain(field),'ALIAS')
    const name=ts.isPropertyAccessExpression(field)?field.name:field.argumentExpression
    if(ts.isPropertyAccessExpression(field)||ts.isStringLiteralLike(name))
      check(!reserved.has(name.text),'KEY')
    const eq=field.parent
    if(ts.isBinaryExpression(eq)&&eq.left===field&&eq.operatorToken.kind===ts.SyntaxKind.EqualsToken){
      const line=eq.parent
      check(ts.isPropertyAccessExpression(field)&&ts.isIdentifier(field.name)&&
        ts.isExpressionStatement(line)&&line.parent===stmt.parent&&
        registry.end<line.getStart(u.file),'WRITE')
      const key=field.name.text
      check(!keys.has(key),'KEY')
      keys.add(key)
      if(line===stmt)selected=true
      continue
    }
    let target=field
    while(ts.isParenthesizedExpression(target.parent)||
      (ts.isPropertyAccessExpression(target.parent)||ts.isElementAccessExpression(target.parent))&&
      target.parent.expression===target)target=target.parent
    check(!ts.isAssignmentTarget(target)&&!ts.isDeleteExpression(target.parent),'WRITE')
  }
  check(selected,'REGISTRY')
}

function registration(u,stmt,registry){
  const eq=stmt.expression
  check(ts.isBinaryExpression(eq)&&eq.operatorToken.kind===ts.SyntaxKind.EqualsToken&&
    ts.isPropertyAccessExpression(eq.left)&&!ts.isOptionalChain(eq.left)&&
    ts.isIdentifier(eq.left.name)&&u.bound(eq.left.expression,registry),'REGISTRY')
  const fn=eq.right
  check(ts.isFunctionExpression(fn)&&!fn.name&&!fn.modifiers?.length&&!fn.asteriskToken&&
    fn.parameters.length===1,'FUNCTION')
  const [param]=fn.parameters
  check(ts.isIdentifier(param.name)&&!param.initializer&&!param.dotDotDotToken&&
    u.bound(param.name,param)&&u.symbol(param.name)?.declarations?.length===1,'PARAMETER')
  registrations(u,registry,stmt)
  return fn
}

export function orbitUnit(data,isolation,orbit){
  try{
    check(arguments.length===3&&typeof orbit==='string'&&/^[a-f0-9]{64}$/.test(orbit),'PIN')
    // Recheck the entire prior proof chain, including the separate ninth
    // digest. Discard the linked text and bind only nodes in the original.
    try{linkHold(data,isolation)}catch{check(false,'HISTORY')}
    const u=unit(data.original.source)
    const {stmt,declarations,sources,ports}=locate(u,data.original,data.hold,orbit)
    const fn=registration(u,stmt,declarations.get('registry'))
    return {u,stmt,fn,declarations,sources,ports}
  }catch(error){
    throw Error(error instanceof Refusal?error.message:'ORBIT_INPUT')
  }
}
