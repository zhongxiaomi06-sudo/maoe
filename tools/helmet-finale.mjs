// Inspect a pinned fourth registration. Never evaluate the launcher, call the
// chapter or return paths, identifiers, display text or linked source.
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {analyze as third} from './helmet-orbit.mjs'
import {orbitUnit} from './helmet-orbit-unit.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const K=ts.SyntaxKind
class Refusal extends Error {}
function need(ok,category){if(!ok)throw new Refusal('FINALE_'+category)}
const digest=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)
const within=(x,y)=>x.pos>=y.pos&&x.end<=y.end
const dot=(x,key)=>!!x&&ts.isPropertyAccessExpression(x)&&!ts.isOptionalChain(x)&&
  (key===undefined||x.name.text===key)
const direct=(x,n)=>!!x&&ts.isCallExpression(x)&&!ts.isOptionalChain(x)&&
  x.arguments.length===n&&!x.arguments.some(ts.isSpreadElement)
function walk(n,visit){visit(n);ts.forEachChild(n,x=>{walk(x,visit)})}
function call(id,n){
  const c=id.parent
  need(direct(c,n)&&c.expression===id,'CALL')
  return c
}
function enclosing(n){
  let p=n.parent
  while(p&&!ts.isFunctionLike(p))p=p.parent
  return p
}
function one(a,key){need(a.length===1,key);return a[0]}
const number=(x,value)=>!!x&&ts.isNumericLiteral(x)&&Number(x.text)===value
const binary=(x,k)=>!!x&&ts.isBinaryExpression(x)&&x.operatorToken.kind===k
const same=(u,x,y)=>ts.isIdentifier(x)&&ts.isIdentifier(y)&&
  !!u.symbol(x)&&u.symbol(x)===u.symbol(y)
const plain=(cb,count)=>ts.isFunctionExpression(cb)&&!cb.name&&!cb.asteriskToken&&
  !cb.modifiers?.length&&cb.parameters.length===count&&cb.parameters.every(p=>
    ts.isIdentifier(p.name)&&!p.initializer&&!p.dotDotDotToken)

const counts={registry:1,background:1,layer:1,position:2,meter:1,ambience:1,
  particles:1,audio:2,finish:1,node:3,image:1,drag:2,area:2,notice:1,phrase:1}
const roles=Object.keys(counts)
const arities={background:2,layer:1,position:5,meter:3,ambience:1,
  particles:1,finish:1,node:2,image:3,drag:2,area:2,notice:2,phrase:3}

function locate(request){
  need(request&&Object.getPrototypeOf(request)===Object.prototype&&
    Object.keys(request).sort().join(',')==='finale,notice,phrase,proof,scope','INPUT')
  const {scope,proof,finale,notice,phrase}=request
  need([proof,finale,notice,phrase].every(digest),'PIN')
  try{need(third(scope).proof===proof,'HISTORY')}catch{need(false,'HISTORY')}
  const {data,isolation,orbit}=scope
  const {pins,display}=data.original
  const expected=[...pins,...Object.values(display),data.hold,orbit,finale,notice,phrase]
  need(expected.length===19&&new Set(expected).size===19,'PIN')
  // Reuse the original scope resolver. AST nodes from another parse cannot
  // participate in declaration identity comparisons.
  const view=orbitUnit(data,isolation,finale)
  const {stmt,u,declarations}=view
  const parent=stmt.parent
  const found=new Map()
  let cursor=0
  const segments=[]
  for(const s of parent.statements){
    const key=sha(s.getText(u.file))
    if(!expected.includes(key))continue
    const start=s.getStart(u.file)
    need(!found.has(key)&&start>=cursor&&s.end>start,'RANGE')
    segments.push(u.file.text.slice(cursor,start),s.getText(u.file))
    cursor=s.end
    found.set(key,s)
  }
  segments.push(u.file.text.slice(cursor))
  need(found.size===19&&found.get(finale)===stmt&&segments.join('')===data.original.source,'RANGE')
  for(const [role,pin] of [['drag',pins[1]],['area',pins[2]],['notice',notice],['phrase',phrase]]){
    const d=found.get(pin)
    need(ts.isFunctionDeclaration(d)&&d.name&&ts.isIdentifier(d.name)&&
      !d.modifiers?.length&&!d.asteriskToken&&u.symbol(d.name)?.declarations?.length===1&&
      u.bound(d.name,d)&&!u.refs(d).some(ts.isAssignmentTarget),'FUNCTION')
    if(role==='phrase'||role==='notice'){
      need(d.parameters.length===arities[role]&&d.parameters.every(p=>
        ts.isIdentifier(p.name)&&!p.initializer&&!p.dotDotDotToken),'FUNCTION')
    }
    declarations.set(role,d)
  }
  const writes=new Set()
  for(const id of u.refs(declarations.get('registry'))){
    const field=id.parent
    if(!ts.isAssignmentTarget(field))continue
    const eq=field.parent
    need(dot(field)&&ts.isBinaryExpression(eq)&&eq.left===field&&
      eq.operatorToken.kind===K.EqualsToken&&ts.isExpressionStatement(eq.parent)&&
      eq.parent.parent===parent,'REGISTRY')
    writes.add(eq.parent)
  }
  need(writes.size===4&&[pins[0],data.hold,orbit,finale].every(k=>writes.has(found.get(k))),
       'REGISTRY')
  return view
}

function inspect(view){
  const {u,stmt,fn,declarations}=view
  const uses=Object.fromEntries(roles.map(k=>[k,[]]))
  const ambient={min:0,floor:0,random:0,String:0,setTimeout:0}
  const timers=[],listeners=[],computed=[],writes=[]
  const reverse=new Map(roles.map(k=>[declarations.get(k),k]))
  const methods=new Set()
  walk(stmt,n=>{
    need(!ts.isOptionalChain(n)&&!ts.isWithStatement(n)&&!ts.isNewExpression(n)&&
      !ts.isMetaProperty(n)&&![K.ThisKeyword,K.SuperKeyword,K.ImportKeyword,
       K.DeleteKeyword].includes(n.kind),'LANGUAGE')
    if(ts.isElementAccessExpression(n)){
      need(!ts.isAssignmentTarget(n),'INDEX')
      computed.push(n)
    }
    if(ts.isPropertyAccessExpression(n)){
      if(dot(n,'addEventListener'))listeners.push(call(n,2))
      if(ts.isAssignmentTarget(n))writes.push(n)
    }
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n))return
    const ds=u.symbol(n)?.declarations
    if(ds?.length){
      const decl=one(ds,'BIND')
      if(within(decl,stmt))return
      const role=reverse.get(decl)
      need(role,'DEPENDENCY')
      if(role==='registry'){
        need(n===stmt.expression.left.expression,'REGISTRY')
        uses.registry.push(n)
      }else if(role==='audio'){
        const p=n.parent
        need(dot(p)&&p.expression===n,'AUDIO')
        methods.add(p.name.text)
        uses.audio.push(call(p,0))
      }else uses[role].push(call(n,arities[role]))
      return
    }
    if(n.text==='Math'){
      const p=n.parent
      need(dot(p)&&p.expression===n,'MATH')
      const op=p.name.text
      need(['min','floor','random'].includes(op),'MATH')
      call(p,op==='min'?2:op==='floor'?1:0)
      ambient[op]++
    }else if(n.text==='String'){
      call(n,1)
      ambient.String++
    }else{
      need(n.text==='setTimeout','AMBIENT')
      timers.push(call(n,2))
      ambient.setTimeout++
    }
  })
  need(roles.every(k=>uses[k].length===counts[k])&&methods.size===2,'COUNTS')
  need(Object.values(ambient).join(',')==='3,2,10,1,2','ENV')
  const source=one(writes.filter(x=>dot(x,'src')),'SOURCE')
  const eq=source.parent
  need(ts.isBinaryExpression(eq)&&eq.left===source&&eq.operatorToken.kind===K.EqualsToken&&
    ts.isBinaryExpression(eq.right)&&eq.right.operatorToken.kind===K.PlusToken&&
    ts.isStringLiteral(eq.right.left)&&computed.includes(eq.right.right),'SOURCE')
  const frame=eq.right.right,selector=frame.argumentExpression
  need(direct(selector,2)&&dot(selector.expression,'min')&&
    ts.isIdentifier(selector.expression.expression)&&selector.expression.expression.text==='Math'&&
    !u.symbol(selector.expression.expression)?.declarations?.length,'SOURCE')
  const [last,index]=selector.arguments
  need(binary(last,K.MinusToken)&&number(last.right,1)&&dot(last.left,'length')&&
    same(u,last.left.expression,frame.expression)&&ts.isIdentifier(index),'SOURCE')
  need(computed.length===4&&writes.length===23&&
    writes.filter(w=>dot(w.expression,'style')).length===21,'WRITES')
  const move=one(listeners,'LISTENER')
  need(ts.isStringLiteral(move.arguments[0])&&move.arguments[0].text==='pointermove'&&
    uses.drag[0].end<move.getStart()&&move.end<uses.drag[1].getStart()&&
    same(u,move.expression.expression,uses.drag[0].arguments[0])&&
    !same(u,move.expression.expression,uses.drag[1].arguments[0])&&
    plain(move.arguments[1],1)&&[move,...uses.drag].every(c=>
      ts.isExpressionStatement(c.parent)&&c.parent.parent===fn.body),'LISTENER')
  for(const [index,drag] of uses.drag.entries()){
    const cb=drag.arguments[1]
    need(plain(cb,1),'DRAG')
    const hit=uses.area[index]
    need(enclosing(hit)===cb&&u.bound(hit.arguments[0],cb.parameters[0])&&
      binary(hit.parent,K.GreaterThanToken)&&hit.parent.left===hit&&
      number(hit.parent.right,0.02),'AREA')
  }
  return {uses,ambient,timers,move,computed,source}
}

function context(view,scan){
  const {u,fn}=view
  const {uses,timers}=scan
  const p=fn.parameters[0],finish=uses.finish[0]
  need(u.bound(finish.arguments[0],p),'COMPLETION')
  const reads=u.refs(p).filter(n=>n!==finish.arguments[0])
  need(reads.length===4&&reads.every(n=>dot(n.parent)&&n.parent.expression===n&&
    !ts.isAssignmentTarget(n.parent))&&new Set(reads.map(n=>n.parent.name.text)).size===4,'CONTEXT')
  const [first,second]=reads.map(r=>r.parent.parent)
  need(first.parent?.parent===fn.body.statements[0]&&
    second.parent?.parent===fn.body.statements[1],'CONTEXT')
  for(const d of [first,second]){
    need(ts.isVariableDeclaration(d)&&ts.isIdentifier(d.name)&&
      d.parent.flags&ts.NodeFlags.Const&&d.parent.parent.parent===fn.body&&
      d.parent.declarations.length===1,'CONTEXT')
  }
  const outer=uses.notice[0],inner=uses.phrase[0]
  need(outer.arguments[1]===inner&&u.bound(outer.arguments[0],second)&&
    inner.arguments[0]===reads[2].parent&&inner.arguments[1]===reads[3].parent&&
    ts.isStringLiteral(inner.arguments[2])&&inner.arguments[2].text.length===6&&
    enclosing(outer)===uses.drag[1].arguments[1],'NOTICE')
  const completion=one(timers.filter(c=>c.arguments[0]===enclosing(finish)),'COMPLETION')
  const [pulse,tail]=timers
  need(completion===tail&&number(tail.arguments[1],320)&&
    timers.every(c=>plain(c.arguments[0],0)&&c.arguments[0].body.statements.length===1&&
      ts.isExpressionStatement(c.parent))&&
    ts.isExpressionStatement(finish.parent)&&finish.parent.parent===tail.arguments[0].body,
    'DELAY')
  const body=tail.parent.parent,owner=body.parent
  need(ts.isBlock(body)&&ts.isFunctionDeclaration(owner)&&owner.name&&
    owner.parameters.length===0&&owner.parent===fn.body&&owner.body===body,'DELAY')
  const loop=pulse.parent.parent.parent,delay=pulse.arguments[1]
  need(ts.isBlock(pulse.parent.parent)&&ts.isForStatement(loop)&&loop.parent===body&&
    loop.initializer&&ts.isVariableDeclarationList(loop.initializer)&&loop.initializer.declarations.length===1&&
    binary(delay,K.AsteriskToken)&&number(delay.right,90),'PULSES')
  const d=loop.initializer.declarations[0],step=loop.incrementor
  need(ts.isIdentifier(d.name)&&number(d.initializer,0)&&u.bound(delay.left,d)&&
    binary(loop.condition,K.LessThanToken)&&u.bound(loop.condition.left,d)&&
    number(loop.condition.right,16)&&step&&
    (ts.isPostfixUnaryExpression(step)||ts.isPrefixUnaryExpression(step))&&
    step.operator===K.PlusPlusToken&&u.bound(step.operand,d),'PULSES')
}

// Keep the verified syntax and lexical identities together for the in-memory
// linker. The CLI and the public proof both continue to return only result.
export function inspectFinale(request){
  try{
    const view=locate(request)
    const scan=inspect(view)
    context(view,scan)
    const result={status:'static',executed:false,accepted:false,statements:19,
      registrations:4,restored:true,inputs:4,known:roles.map(k=>scan.uses[k].length),
      environment:Object.values(scan.ambient),drags:2,areas:2,moves:1,notice:1,
      computedReads:4,styleWrites:21,imageWrites:1,timers:2,completionMs:320}
    const {proof,finale,notice,phrase}=request
    result.proof=sha(JSON.stringify(['finale/1',proof,finale,notice,phrase,result]))
    return {result,view,scan}
  }catch(e){
    if(e instanceof Refusal)throw e
    throw new Refusal('FINALE_INPUT')
  }
}

export function analyze(request){return inspectFinale(request).result}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  try{
    need(process.argv.length===2,'INPUT')
    let length=0
    const parts=[]
    for await(const part of process.stdin){
      length+=part.length
      need(length<=4194304,'SIZE')
      parts.push(part)
    }
    const text=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(parts))
    process.stdout.write(JSON.stringify(analyze(JSON.parse(text)))+'\n')
  }catch(e){
    const code=e instanceof Refusal?e.message:'FINALE_INPUT'
    process.stdout.write(JSON.stringify({status:'blocked',code,executed:false,accepted:false})+'\n')
    process.exitCode=2
  }
}
