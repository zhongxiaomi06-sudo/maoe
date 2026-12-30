// In-memory proof of a gesture handoff in a pinned script. No JS input is run
// or resolved on disk. Proof reports and the CLI never include linked text.
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'

const sha = text => createHash('sha256').update(text,'utf8').digest('hex')
class Refusal extends Error {}
function require(ok, code){if(!ok)throw new Refusal('GESTURE_'+code)}
function only(nodes, code){require(nodes.length===1,code);return nodes[0]}
function scan(root, fn){
  fn(root)
  ts.forEachChild(root, n=>{scan(n,fn)})
}
function nodes(root, fn){
  const found=[]
  scan(root,n=>{if(fn(n))found.push(n)})
  return found
}
function unwrap(n){
  while(ts.isParenthesizedExpression(n))n=n.expression
  return n
}
function direct(n){
  return ts.isFunctionExpression(n)&&!n.name&&!n.modifiers?.length&&!n.asteriskToken
}
function ordinary(n){
  return ts.isFunctionDeclaration(n)&&!!n.name&&!n.modifiers?.length&&!n.asteriskToken
}
function owner(n){
  for(let p=n.parent;p;p=p.parent)if(ts.isFunctionLike(p))return p
}
function contained(node, scope){
  return node.pos>=scope.pos&&node.end<=scope.end
}

function identify(file, pins){
  const found=new Map(pins.map(pin=>[pin,[]]))
  // A statement includes its own semicolon, but excludes preceding trivia.
  // Never reprint or normalize source before hashing.
  scan(file,n=>{
    if(!ordinary(n)&&!ts.isExpressionStatement(n))return
    const digest=sha(n.getText(file))
    if(found.has(digest))found.get(digest).push(n)
  })
  const blocks=pins.map(pin=>only(found.get(pin),'PIN'))
  const [registration,drag,area]=blocks
  const body=registration.parent
  require(ts.isBlock(body)&&blocks.every(n=>n.parent===body)&&
    (ts.isFunctionExpression(body.parent)||ts.isArrowFunction(body.parent)), 'SCOPE')
  let iife=body.parent
  while(ts.isParenthesizedExpression(iife.parent))iife=iife.parent
  require(ts.isCallExpression(iife.parent)&&iife.parent.expression===iife&&
    !iife.parent.questionDotToken,'SCOPE')
  require(ts.isExpressionStatement(registration)&&ordinary(drag)&&ordinary(area),'DECLARATION')
  const assignment=registration.expression
  require(ts.isBinaryExpression(assignment)&&assignment.operatorToken.kind===ts.SyntaxKind.EqualsToken&&
    ts.isPropertyAccessExpression(assignment.left)&&ts.isIdentifier(assignment.left.expression)&&
    direct(assignment.right),'REGISTRATION')
  return {blocks,drag,area,collect:assignment.right,body}
}
function gesture(u, shape){
  const {drag,area,collect}=shape
  const [target,release]=drag.parameters
  require(target&&release&&[target,release].every(p=>ts.isIdentifier(p.name)&&
    !p.dotDotDotToken&&!p.initializer),'PARAMETERS')
  // Other chapters may call these same helpers. Their writes anywhere in
  // the closure would invalidate the connection to the pinned declarations.
  for(const decl of [drag,area,target,release]){
    require(!u.refs(decl).some(ts.isAssignmentTarget),'REBOUND')
  }
  function call(inScope,decl,code){
    const id=only(u.refs(decl).filter(n=>contained(n,inScope)),code)
    const c=id.parent
    require(ts.isCallExpression(c)&&!c.questionDotToken&&c.expression===id&&
      !c.arguments.some(ts.isSpreadElement),code)
    return c
  }
  const attach=call(collect,drag,'ATTACH')
  const drop=attach.arguments[1]
  require(drop&&direct(drop),'ATTACH')
  const intersect=call(collect,area,'OVERLAP')
  require(owner(intersect)===drop,'OVERLAP')
  const listeners=new Map()
  const sites=[]
  const events=['pointerdown','pointermove','pointerup','pointercancel']
  scan(drag,n=>{
    if(!ts.isPropertyAccessExpression(n)||n.name.text!=='addEventListener')return
    const c=n.parent
    require(u.bound(n.expression,target)&&!n.questionDotToken&&ts.isCallExpression(c)&&
      c.expression===n&&!c.questionDotToken&&owner(c)===drag&&c.arguments.length===2,'TARGET')
    const [ev,handler]=c.arguments
    require(ts.isStringLiteral(ev)&&events.includes(ev.text)&&!listeners.has(ev.text),'LISTENER')
    listeners.set(ev.text,handler)
    sites.push(n)
  })
  require(listeners.size===4&&direct(listeners.get('pointerdown'))&&
    direct(listeners.get('pointermove')),'LISTENER')
  const up=listeners.get('pointerup'),cancel=listeners.get('pointercancel')
  require(ts.isIdentifier(up)&&ts.isIdentifier(cancel),'END')
  const end=only(u.symbol(up)?.declarations??[],'END')
  require(ordinary(end)&&end.parent===drag.body&&u.bound(cancel,end)&&u.refs(end).length===2,'END')
  const transfer=call(drag,release,'TRANSFER')
  require(owner(transfer)===end&&transfer.arguments.length===2,'TRANSFER')
  const last=end.body.statements.at(-1)
  require(last&&(ts.isExpressionStatement(last)||ts.isReturnStatement(last))&&
    last.expression&&unwrap(last.expression)===transfer,'TRANSFER')
  return {transfer,attach,intersect,sites,end,drop,down:listeners.get('pointerdown')}
}

// Check an in-memory wiring plan only. Never return executable code. The
// original body can keep its own geometry, cleanup, and nested callbacks.
function session(u,shape,links,proof,wiring){
  const {drag}=shape
  const {sites,attach,end,drop,transfer,down}=links
  const [target]=drag.parameters
  const ownNodes=(scope,pred)=>nodes(scope,n=>owner(n)===scope&&pred(n))
  const count=(method,scope)=>nodes(scope,n=>ts.isCallExpression(n)&&
    ts.isPropertyAccessExpression(n.expression)&&n.expression.name.text===method&&
    u.bound(n.expression.expression,target)).length
  const unused=ts.isExpressionStatement(attach.parent)
  const returns=ownNodes(drag,ts.isReturnStatement)
  const hasReturn=returns.some(n=>!!n.expression)
  const exit=drag.body.statements.at(-1)
  const returnsTarget=returns.length===1&&returns[0]===exit&&
    !!exit.expression&&u.bound(exit.expression,target)
  // A locked item is inert. Accept one literal equality guarding a bare
  // return in the down handler. Do not widen all dataset access.
  function lockRead(id){
    if(owner(id)!==down)return false
    const data=id.parent,field=data.parent,test=field.parent
    if(!ts.isPropertyAccessExpression(data)||data.expression!==id||
       data.questionDotToken||data.name.text!=='dataset'||
       !ts.isPropertyAccessExpression(field)||field.expression!==data||
       field.questionDotToken||!ts.isIdentifier(field.name)||
       !/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(field.name.text)||
       ['constructor','prototype','__proto__'].includes(field.name.text)||
       !ts.isBinaryExpression(test)||test.operatorToken.kind!==ts.SyntaxKind.EqualsEqualsEqualsToken||
       test.left!==field||!ts.isStringLiteral(test.right)||test.right.text.length>32)return false
    let cond=test
    while(ts.isParenthesizedExpression(cond.parent)||
      (ts.isBinaryExpression(cond.parent)&&cond.parent.operatorToken.kind===ts.SyntaxKind.BarBarToken))
      cond=cond.parent
    const branch=cond.parent
    if(!ts.isIfStatement(branch)||branch.expression!==cond||branch.elseStatement||
       branch.parent!==down.body)return false
    const body=branch.thenStatement
    const onlyReturn=ts.isBlock(body)&&body.statements.length===1?body.statements[0]:body
    return ts.isReturnStatement(onlyReturn)&&!onlyReturn.expression
  }
  const targets=u.refs(target)
  const locks=targets.filter(lockRead)
  const sensitive=n=>n.kind===ts.SyntaxKind.ThisKeyword||ts.isMetaProperty(n)||
    (ts.isIdentifier(n)&&n.text==='arguments')
  // Arrow functions inherit the outer receiver. Ignore only nested functions
  // with their own receiver when inspecting a direct, detached call.
  function receiver(scope){
    return nodes(scope,sensitive).some(n=>{
      let parent=owner(n)
      while(parent&&parent!==scope&&ts.isArrowFunction(parent))parent=owner(parent)
      return parent===scope
    })
  }
  // Limit the measurement claim to an actual call in the first argument,
  // or its sole local binding in the same cleanup block. A count of reads
  // would also match a discarded measurement or a different element.
  function measured(expr){
    const c=unwrap(expr)
    return ts.isCallExpression(c)&&!c.questionDotToken&&!c.arguments.length&&
      ts.isPropertyAccessExpression(c.expression)&&!c.expression.questionDotToken&&
      c.expression.name.text==='getBoundingClientRect'&&u.bound(c.expression.expression,target)
  }
  function transferredBox(){
    const arg=unwrap(transfer.arguments[0])
    if(measured(arg))return true
    if(!ts.isIdentifier(arg))return false
    const declarations=u.symbol(arg)?.declarations??[]
    if(declarations.length!==1)return false
    const [d]=declarations
    return ts.isVariableDeclaration(d)&&ts.isIdentifier(d.name)&&!!d.initializer&&
      ts.isVariableDeclarationList(d.parent)&&ts.isVariableStatement(d.parent.parent)&&
      d.parent.parent.parent===end.body&&d.end<arg.pos&&measured(d.initializer)&&
      u.refs(d).length===1&&u.refs(d)[0]===arg
  }
  function directUse(id){
    if((returnsTarget&&exit.expression===id)||(locks.length===1&&locks[0]===id))return true
    const member=id.parent
    if(!ts.isPropertyAccessExpression(member)||member.expression!==id||member.questionDotToken)
      return false
    if(sites.includes(member))return true
    if(['style','classList'].includes(member.name.text))
      return ts.isPropertyAccessExpression(member.parent)&&member.parent.expression===member
    const call=member.parent
    if(!ts.isCallExpression(call)||call.expression!==member||call.questionDotToken)return false
    if(member.name.text==='getBoundingClientRect')return call.arguments.length===0
    return ['setPointerCapture','hasPointerCapture'].includes(member.name.text)&&
      call.arguments.length===1&&!ts.isSpreadElement(call.arguments[0])
  }
  const metadata={
    parameters:drag.parameters.length,arguments:attach.arguments.length,
    dropParameters:drop.parameters.length,unused,hasReturn,returnsTarget,lockReads:locks.length,
    receiver:receiver(drag)||receiver(drop),
    capture:count('setPointerCapture',drag),release:count('releasePointerCapture',drag),
    boxReads:count('getBoundingClientRect',end),
    boxTransferred:transferredBox(),unknownTargetUses:targets.filter(id=>!directUse(id)).length,
    measureBeforeTransfer:ownNodes(end,n=>ts.isCallExpression(n)&&
      ts.isPropertyAccessExpression(n.expression)&&n.expression.name.text==='getBoundingClientRect'&&
      u.bound(n.expression.expression,target)&&n.end<=transfer.getStart()).length,
  }
  require(Object.values(metadata).every(v=>typeof v==='boolean'||v<=32),'LIMIT')
  const listener='__maoeLocalGestureListener'
  require(nodes(drag,n=>ts.isIdentifier(n)&&n.text===listener).length===0,'COLLISION')
  const origin=drag.getStart(u.file)
  const raw=drag.getText(u.file)
  const ranges=sites.map(site=>[site.getStart(u.file)-origin,site.end-origin])
  require(ranges.length===4&&ranges.every(([a,b],i)=>a>0&&b<raw.length&&
    b>a&&(!i||ranges[i-1][1]<=a)),'RANGE')
  let next=raw
  for(const [a,b] of [...ranges].reverse())next=next.slice(0,a)+listener+next.slice(b)
  // Reparse the isolated shape, then put back the four original slices.
  // No script evaluation, browser, project imports or generated user files.
  let trial
  try{trial=unit('function mount('+listener+'){\n'+next+'\n}')}catch{require(false,'PARSE')}
  const mount=trial.file.statements[0]
  const local=only([...mount.body.statements],'BINDING')
  require(ordinary(local)&&local.getText()===next,'BINDING')
  const uses=trial.refs(mount.parameters[0])
  require(uses.length===4&&uses.every(id=>ts.isCallExpression(id.parent)&&
    id.parent.expression===id&&id.parent.arguments.length===2),'BINDING')
  const restored=next.split(listener)
  require(restored.length===5&&restored.reduce((s,part,i)=>{
    if(!i)return part
    const [a,b]=ranges[i-1]
    return s+raw.slice(a,b)+part
  },'')===raw,'RESTORE')
  if(wiring)wiring.handler=next
  const compatible=unused&&(returns.length===0||returnsTarget)&&!metadata.receiver&&metadata.parameters===2&&
    metadata.arguments===2&&metadata.dropParameters<=2&&metadata.release===0&&
    metadata.boxTransferred&&metadata.unknownTargetUses===0
  return {proof:sha(JSON.stringify([2,proof,sha(next),metadata])),...metadata,sites:4,
    restored:true,compatible}
}
function dependencies(u,shape,external){
  const inside=new Set(), environment=new Set()
  const directCounts=[]
  for(const root of shape.blocks){
    const refs=new Set()
    for(const id of nodes(root,ts.isIdentifier)){
      if(ts.isIdentifierName(id))continue
      const declarations=u.symbol(id)?.declarations??[]
      if(!declarations.length){
        require(['Math','setTimeout'].includes(id.text),'GLOBAL')
        environment.add(id.text)
        refs.add(id.text)
        continue
      }
      const decl=only(declarations,'AMBIGUOUS')
      if(contained(decl,root))continue
      refs.add(decl)
      if(shape.blocks.some(other=>contained(decl,other))){
        require(decl===shape.drag||decl===shape.area,'CROSS_BINDING')
        inside.add(decl)
      }else{
        require(contained(decl,shape.body),'OUTSIDE')
        external.add(decl)
      }
    }
    directCounts.push(refs.size)
  }
  require(inside.size===2,'CROSS_BINDING')
  return {directCounts,internal:inside.size,outer:external.size,globals:environment.size}
}

// Identify only the five drawing helpers and their lexical ports. The audio,
// particle and progress statements are pinned so they cannot be substituted
// for a drawing helper. Neither these nor the two ports are trusted to run.
const roles=['registry','background','layer','position','meter','ambience',
  'particles','audio','finish','node','image']
// Arity of the declaration, arities of calls from the registration (including
// nested callbacks), and individual outgoing calls. No transitive double count.
const graph=[
  ['background',2,[2],['image:3','layer:1']],
  ['layer',1,[1,1],['node:2']],
  ['position',5,[4,5,5,5,5,5,5],['image:3','node:2']],
  ['meter',3,[3],['node:1','node:2']],
  ['ambience',1,[1],['layer:1','layer:1','layer:1']],
]
function parameters(d,role,arity){
  const lastDefault=role==='position'||role==='image'
  require(d.parameters.length===arity&&d.parameters.every((p,i)=>
    ts.isIdentifier(p.name)&&!p.dotDotDotToken&&
      (!!p.initializer===(lastDefault&&i===arity-1))),'DISPLAY_PARAMETERS')
  if(lastDefault){
    const init=unwrap(d.parameters.at(-1).initializer)
    // A fresh, empty options bag is allowed at this single call boundary.
    // Keep the initializer in place, so each omitted argument gets its own.
    const emptyOptions=role==='position'&&ts.isObjectLiteralExpression(init)&&
      init.properties.length===0
    require(emptyOptions||ts.isStringLiteralLike(init)||ts.isNumericLiteral(init)||
      [ts.SyntaxKind.TrueKeyword,ts.SyntaxKind.FalseKeyword,ts.SyntaxKind.NullKeyword].includes(init.kind),
      'DISPLAY_DEFAULT')
  }
}
function callArity(n){
  const c=n.parent
  require(ts.isCallExpression(c)&&!c.questionDotToken&&c.expression===n&&
    !c.arguments.some(ts.isSpreadElement),'DISPLAY_CALL')
  return c.arguments.length
}
function display(u,shape,external,pins,sessionProof,wiring){
  require(pins&&typeof pins==='object'&&!Array.isArray(pins)&&
    Object.keys(pins).length===roles.length&&roles.every(k=>Object.hasOwn(pins,k)&&
      typeof pins[k]==='string'&&/^[a-f0-9]{64}$/.test(pins[k])),'DISPLAY_KEYS')
  const found=new Map(roles.map(k=>[pins[k],[]]))
  require(found.size===roles.length,'DISPLAY_PIN')
  const {body,blocks}=shape
  for(const statement of body.statements){
    if(ordinary(statement)||ts.isVariableStatement(statement))
      found.get(sha(statement.getText(u.file)))?.push(statement)
  }
  const declarations=new Map()
  for(const role of roles){
    const statement=only(found.get(pins[role]),'DISPLAY_PIN')
    require(!blocks.includes(statement),'DISPLAY_RANGE')
    let d=statement
    if(role==='registry'||role==='audio'){
      require(ts.isVariableStatement(statement)&&!statement.modifiers?.length&&
        (statement.declarationList.flags&ts.NodeFlags.Const)!==0,'DISPLAY_OBJECT')
      d=only(statement.declarationList.declarations,'DISPLAY_OBJECT')
      require(ts.isIdentifier(d.name)&&!!d.initializer&&ts.isObjectLiteralExpression(d.initializer)&&
        (role==='registry')===(d.initializer.properties.length===0),'DISPLAY_OBJECT')
    }else require(ordinary(d),'DISPLAY_FUNCTION')
    require(u.symbol(d.name)?.declarations?.length===1&&u.bound(d.name,d)&&
      !u.refs(d).some(ts.isAssignmentTarget),'DISPLAY_BINDING')
    declarations.set(role,d)
  }
  require(external.size===9&&roles.slice(0,9).every(k=>external.has(declarations.get(k)))&&
    u.bound(blocks[0].expression.left.expression,declarations.get('registry')),'DISPLAY_OUTER')
  const ports=new Map(['layer','node','image'].map(k=>[declarations.get(k),k]))
  for(const k of ['node','image'])parameters(declarations.get(k),k,3)
  let calls=0,entryCalls=0
  for(const [role,arity,incoming,expected] of graph){
    const d=declarations.get(role)
    parameters(d,role,arity)
    const uses=u.refs(d).filter(id=>contained(id,shape.collect)).map(callArity)
    require(uses.sort().join(',')===incoming.join(','),'DISPLAY_ENTRY')
    entryCalls+=uses.length
    const edges=[]
    scan(d,n=>{
      require(n.kind!==ts.SyntaxKind.ThisKeyword&&n.kind!==ts.SyntaxKind.SuperKeyword&&
        n.kind!==ts.SyntaxKind.ImportKeyword&&!ts.isMetaProperty(n),'DISPLAY_DYNAMIC')
      if(!ts.isIdentifier(n)||ts.isIdentifierName(n))return
      require(n.text!=='arguments','DISPLAY_DYNAMIC')
      const decl=only(u.symbol(n)?.declarations??[],'DISPLAY_REFERENCE')
      if(n===d.name||decl!==d&&contained(decl,d))return
      require(ports.has(decl),'DISPLAY_CALL')
      edges.push(ports.get(decl)+':'+callArity(n))
    })
    require(edges.sort().join(',')===expected.join(','),'DISPLAY_GRAPH')
    calls+=edges.length
  }
  const stats={blocks:roles.length,constructors:graph.length,helpers:2,entryCalls,calls,closed:true}
  if(wiring)wiring.declarations=declarations
  return {...stats,proof:sha(JSON.stringify([1,sessionProof,roles.map(k=>pins[k]),stats]))}
}

// Only fixed labels and counts leave the parser. These describe syntax, not
// the runtime values, receiver implementation or safety of a host function.
const portNames=['node','image','particles','audio','finish','clock']
function argumentKind(arg){
  const n=unwrap(arg)
  if(ts.isStringLiteralLike(n)||ts.isNumericLiteral(n)||
     [ts.SyntaxKind.TrueKeyword,ts.SyntaxKind.FalseKeyword,ts.SyntaxKind.NullKeyword].includes(n.kind))
    return 'literal'
  if(ts.isIdentifier(n))return 'identifier'
  if(ts.isPropertyAccessExpression(n))return ts.isOptionalChain(n)?'optional':'property'
  if(ts.isElementAccessExpression(n))return 'computed'
  if(direct(n))return 'callback'
  if(ts.isArrowFunction(n))return 'arrow'
  if(ts.isObjectLiteralExpression(n))return 'object'
  if(ts.isArrayLiteralExpression(n))return 'array'
  if(ts.isTemplateExpression(n))return 'template'
  if(ts.isConditionalExpression(n))return 'conditional'
  if(ts.isBinaryExpression(n)&&!ts.isAssignmentOperator(n.operatorToken.kind)&&
     n.operatorToken.kind!==ts.SyntaxKind.CommaToken)return 'binary'
  if(ts.isPrefixUnaryExpression(n)&&[ts.SyntaxKind.PlusToken,ts.SyntaxKind.MinusToken]
    .includes(n.operator)&&ts.isNumericLiteral(n.operand))return 'literal'
  if(ts.isCallExpression(n))return 'call'
  if(ts.isSpreadElement(n))return 'spread'
  return 'unknown'
}
function portStats(refs,role){
  const methods=new Set()
  const data={uses:refs.length,calls:0,computed:0,forwarded:0,sites:[],
    truncated:false,closed:refs.length>0}
  for(const ref of refs){
    let head=ref,depth=0,computed=false,optional=false,method
    for(;;){
      const next=head.parent
      if(ts.isParenthesizedExpression(next)){head=next;continue}
      if(!(ts.isPropertyAccessExpression(next)||ts.isElementAccessExpression(next))||
         next.expression!==head)break
      depth++
      computed||=ts.isElementAccessExpression(next)
      optional||=!!next.questionDotToken
      method=next.name?.text
      head=next
    }
    if(computed)data.computed++
    const call=head.parent
    if(!ts.isCallExpression(call)||call.expression!==head){
      data.forwarded++
      data.closed=false
      continue
    }
    const receiver=!depth?'direct':computed?'computed':depth===1?'member':'indirect'
    optional||=!!call.questionDotToken
    const staticMethod=receiver==='member'&&method&&
      !['call','apply','bind','constructor','__proto__','prototype'].includes(method)
    if(depth&&!computed&&(role!=='audio'||!staticMethod))data.forwarded++
    if(role==='audio'&&staticMethod)methods.add(method)
    if(optional||(role==='audio'?!staticMethod:depth!==0))data.closed=false
    data.calls++
    // Bound diagnostics even when a pinned script repeats one port many times.
    if(data.calls>64||call.arguments.length>32){
      data.truncated=true
      data.closed=false
      if(data.calls>64)continue
    }
    const args=call.arguments.slice(0,32).map(argumentKind)
    if(args.some(k=>['unknown','spread','optional','computed'].includes(k)))data.closed=false
    const site={receiver,optional,arity:call.arguments.length,args}
    if(role==='clock'){
      const last=call.arguments.at(-1)
      site.firstCallback=args[0]==='callback'
      site.delay620=!!last&&ts.isNumericLiteral(unwrap(last))&&Number(unwrap(last).text)===620
      if(site.arity!==2||!site.firstCallback||!site.delay620)data.closed=false
    }
    data.sites.push(site)
  }
  if(role==='audio')data.methods=methods.size
  return data
}
function portsProof(trial,root,collect,prior){
  const stats={parameters:collect.parameters.length}
  for(const [i,role] of portNames.entries()){
    // Use exactly the first six lexical parameters of the proven envelope.
    // Calls in discarded declarations and shadowing locals are not host uses.
    stats[role]=portStats(trial.refs(root.parameters[i]),role)
  }
  stats.closed=portNames.every(role=>stats[role].closed)&&
    collect.parameters.every(p=>ts.isIdentifier(p.name)&&!p.dotDotDotToken&&!p.initializer)
  return {...stats,proof:sha(JSON.stringify([1,prior,stats]))}
}

// Context observations are lexical only. Never export property names or literals.
function contextProof(u,root,collect,prior){
  const [node,,particles,audio,finish,clock]=root.parameters
  const outer=n=>{
    while(ts.isParenthesizedExpression(n.parent))n=n.parent
    return n
  }
  const invoke=n=>{
    const head=outer(n),call=head.parent
    if(ts.isCallExpression(call)&&!call.questionDotToken&&call.expression===head)return call
  }
  const single=collect.parameters.length===1&&ts.isIdentifier(collect.parameters[0].name)&&
    !collect.parameters[0].initializer&&!collect.parameters[0].dotDotDotToken
  const param=single?collect.parameters[0]:null,refs=param?u.refs(param):[]
  const reads=new Set()
  const input={parameters:collect.parameters.length,single,uses:refs.length,reads:0,
    distinct:0,nested:0,nestedReads:0,aliases:0,computed:0,writes:0,forwarded:0,other:0}
  for(const ref of refs){
    const head=outer(ref),p=head.parent,nested=owner(ref)!==collect
    if(nested)input.nested++
    if(ts.isAssignmentTarget(head))input.writes++
    else if(ts.isPropertyAccessExpression(p)&&p.expression===head&&!ts.isOptionalChain(p)){
      if(ts.isAssignmentTarget(outer(p))||ts.isDeleteExpression(outer(p).parent))input.writes++
      else{input.reads++;reads.add(p.name.text);if(nested)input.nestedReads++}
    }else if(ts.isElementAccessExpression(p)&&p.expression===head)input.computed++
    else if(ts.isVariableDeclaration(p)&&p.initializer===head||
      ts.isBinaryExpression(p)&&p.right===head&&p.operatorToken.kind===ts.SyntaxKind.EqualsToken)
      input.aliases++
    else if(ts.isCallExpression(p)&&p.arguments.includes(head))input.forwarded++
    else input.other++
  }
  input.distinct=reads.size
  const unique=d=>{
    const ids=u.refs(d)
    return ids.length===1?invoke(ids[0]):undefined
  }
  const timer=unique(clock),end=unique(finish)
  const callback=timer?.arguments.length===2&&unwrap(timer.arguments[0])
  const delay620=!!callback&&direct(callback)&&ts.isNumericLiteral(unwrap(timer.arguments[1]))&&
    Number(unwrap(timer.arguments[1]).text)===620
  const inside=delay620&&!!end&&owner(end)===callback&&contained(end,callback.body)
  const same=!!param&&!input.writes&&inside&&end.arguments.length===1&&
    refs.includes(unwrap(end.arguments[0]))
  const completion={delay620,inside,sameParameter:same}
  const tags={div:0,span:0,i:0,b:0,em:0,other:0}
  for(const ref of u.refs(node)){
    const first=invoke(ref)?.arguments[0],arg=first&&unwrap(first)
    const tag=arg&&ts.isStringLiteralLike(arg)?arg.text:''
    tags[Object.hasOwn(tags,tag)?tag:'other']++
  }
  function receiver(port,factory){
    const ids=u.refs(port),methods=new Set()
    const stats={uses:ids.length,inline:0,locals:0,ignored:0,methods:0,arities:[],
      unknown:0,truncated:false}
    function member(n){
      const obj=outer(n),access=obj.parent
      if(!ts.isPropertyAccessExpression(access)||access.expression!==obj||
        ts.isOptionalChain(access)||['call','apply','bind','constructor','__proto__','prototype']
          .includes(access.name.text)){stats.unknown++;return}
      const call=invoke(access)
      if(!call||call.arguments.some(ts.isSpreadElement)){stats.unknown++;return}
      if(stats.arities.length>=64||call.arguments.length>32){stats.truncated=true;return}
      methods.add(access.name.text)
      stats.arities.push(call.arguments.length)
    }
    for(const id of ids.slice(0,64)){
      if(!factory){member(id);continue}
      const call=invoke(id)
      if(!call){stats.unknown++;continue}
      const value=outer(call),dest=value.parent
      if(ts.isExpressionStatement(dest)){stats.ignored++;continue}
      if(ts.isPropertyAccessExpression(dest)){stats.inline++;member(value);continue}
      if(!ts.isVariableDeclaration(dest)||dest.initializer!==value||!ts.isIdentifier(dest.name)||
        !(dest.parent.flags&ts.NodeFlags.Const)||u.symbol(dest.name)?.declarations?.length!==1){
        stats.unknown++;continue
      }
      stats.locals++
      const refs=u.refs(dest)
      if(!refs.length)stats.ignored++
      if(refs.length>64)stats.truncated=true
      for(const ref of refs.slice(0,64))member(ref)
    }
    if(ids.length>64)stats.truncated=true
    stats.methods=methods.size
    stats.direct=stats.arities.length>0&&!stats.truncated&&!stats.unknown&&!stats.ignored
    return stats
  }
  const stats={input,completion,tags,particles:receiver(particles,true),audio:receiver(audio,false)}
  return {...stats,proof:sha(JSON.stringify([1,prior,stats]))}
}

// Reparse only the nine requested statements. Host functions are parameters,
// never copied initializers. Omit the surrounding IIFE and every other chapter.
// CLI analysis returns only proofs. A separate local consumer may retain the
// isolated function in memory after verifying all six prior proofs.
function isolate(u,shape,links,wiring,prior,checkPorts,checkContext){
  const {declarations,handler}=wiring
  const [registration,drag,area]=shape.blocks
  const {attach}=links
  const selected=['registry',...graph.map(([role])=>role)].map(role=>{
    const d=declarations.get(role)
    return role==='registry'?d.parent.parent:d
  })
  const key=registration.expression.left.name
  require(ts.isIdentifier(key)&&!['__proto__','constructor','prototype'].includes(key.text)&&
    selected[0].end<registration.getStart(u.file),'ISOLATION_REGISTRY')
  selected.push(registration,drag,area)
  selected.sort((a,b)=>a.pos-b.pos)
  const registry=declarations.get('registry')
  require(u.refs(registry).filter(n=>selected.some(s=>contained(n,s))).length===1,
    'ISOLATION_REGISTRY')
  const ports=portNames.slice(0,5).map(role=>declarations.get(role))
  const names=ports.map(d=>d.name.getText(u.file))
  const inputs=[...names,'setTimeout','__maoeSession','__maoeDispose']
  require(nodes(shape.body,n=>ts.isIdentifier(n)&&n.text.startsWith('__maoe')).length===0,
    'ISOLATION_COLLISION')
  require(nodes(shape.body,n=>ts.isIdentifier(n)&&n.text==='setTimeout'&&
    selected.some(s=>contained(n,s))&&!ts.isIdentifierName(n)&&!!u.symbol(n)).length===0,
    'ISOLATION_CLOCK')
  const expected=ports.map(d=>u.refs(d).filter(n=>selected.some(s=>contained(n,s))).length)
  require(expected[0]===4&&expected[1]===2&&expected.every(n=>n>0),'ISOLATION_PORT')
  const original=registration.getText(u.file)
  const i=attach.expression.getStart(u.file)-registration.getStart(u.file)
  const j=attach.expression.end-registration.getStart(u.file)
  const altered=original.slice(0,i)+'__maoeBind'+original.slice(j)
  const restored=altered.replace('__maoeBind',()=>original.slice(i,j))
  require(restored===original,'ISOLATION_RESTORE')
  const body=selected.map(s=>{
    if(s===registration)return altered
    if(s!==drag)return s.getText(u.file)
    return [
      'function __maoeBind(__maoeEl,__maoeSubmit){',
      '__maoeDispose(__maoeSession(__maoeEl,function(__maoeLocalGestureListener,__maoeYield){',
      handler,
      drag.name.getText(u.file)+'(__maoeEl,__maoeYield)',
      '},__maoeSubmit,true))',
      '}',
    ].join('\n')
  })
  const text=['function __maoeMount('+inputs.join(',')+'){',...body,
    'return '+registry.name.getText(u.file)+'.'+key.getText(u.file),'}'].join('\n')
  let trial
  try{trial=unit(text)}catch{require(false,'ISOLATION_PARSE')}
  const root=only([...trial.file.statements],'ISOLATION_SHAPE')
  require(ordinary(root)&&root.body.statements.length===10&&
    body.every((raw,i)=>root.body.statements[i].getText(trial.file)===raw),'ISOLATION_SHAPE')
  const refs=root.parameters.map(d=>trial.refs(d).length)
  require(refs.length===8&&expected.every((v,i)=>v===refs[i])&&refs[5]>0&&
    refs[6]===1&&refs[7]===1,'ISOLATION_PORT')
  let math=0
  for(const id of nodes(root,ts.isIdentifier)){
    if(ts.isIdentifierName(id))continue
    const ds=trial.symbol(id)?.declarations
    if(!ds?.length){
      require(id.text==='Math','ISOLATION_UNBOUND')
      math++
    }else require(ds.length===1&&contained(ds[0],root),'ISOLATION_LINK')
  }
  const bind=root.body.statements[selected.indexOf(drag)]
  const call=only(trial.refs(bind),'ISOLATION_LINK')
  require(callArity(call)===2&&contained(call,root.body.statements[selected.indexOf(registration)])&&
    nodes(root,n=>ts.isIdentifier(n)&&n.text==='__maoeLocalGestureListener').length===5&&math>0,
    'ISOLATION_LINK')
  const stats={statements:9,unchanged:7,redirected:2,ports:8,listenerSites:4,
    restored:true,ambientMath:math,clockUses:refs[5],portUses:refs.slice(0,5)}
  const proof=sha(JSON.stringify([1,prior,sha(text),stats]))
  if(checkPorts)wiring.ports=portsProof(trial,root,shape.collect,proof)
  if(checkContext){
    const collect=root.body.statements[selected.indexOf(registration)].expression.right
    wiring.context=contextProof(trial,root,collect,wiring.ports.proof)
  }
  if(wiring.fixture)wiring.fixture.text=text
  return {...stats,proof}
}

export function analyze(input, checkSession=false, checkDisplay=false, checkIsolation=false,
  checkPorts=false,checkContext=false){
  return inspect(input,checkSession,checkDisplay,checkIsolation,checkPorts,checkContext,null)
}

// No path, STDIN, code argument, caller-supplied pins or CLI switch. This
// entry is exclusively for running the bundled synthetic browser regression.
export async function syntheticMount(){
  require(arguments.length===0,'FIXTURE')
  const {fixtureInput}=await import('./helmet-gesture-fixture.mjs')
  const fixture=Object.create(null)
  const report=inspect(fixtureInput(),true,true,true,true,true,fixture)
  require(typeof fixture.text==='string'&&report.context.completion.sameParameter&&
    report.session.capture===1&&report.ports.closed,'FIXTURE')
  return {script:fixture.text,report}
}

function historyKeys(proofs){
  require(Array.isArray(proofs)&&proofs.length===6&&
    proofs.every(d=>typeof d==='string'&&/^[a-f0-9]{64}$/.test(d)),'HISTORY')
}
function checkHistory(report,proofs){
  const prior=[report,report.session,report.display,report.isolation,report.ports,report.context]
  require(prior.every((v,i)=>v.proof===proofs[i])&&report.session.compatible&&
    report.ports.closed&&report.context.completion.sameParameter&&
    report.context.completion.delay620&&report.context.input.single&&
    report.context.input.reads===2&&report.context.input.distinct===2&&
    report.context.input.uses===3&&report.context.particles.direct&&
    report.context.particles.methods===1&&report.context.particles.arities.join(',')==='3'&&
    report.context.audio.direct&&report.context.audio.methods===2&&
    report.context.audio.arities.join(',')==='0,0'&&report.session.lockReads===1,'HISTORY')
}

// Internal link step. Never expose an unpinned source-to-script CLI. The prior
// evidence includes the full source digest, all slices and the rebuilt function.
export function linkCollection(input,proofs){
  require(arguments.length===2,'HISTORY')
  historyKeys(proofs)
  const sink=Object.create(null)
  const report=inspect(input,true,true,true,true,true,sink)
  checkHistory(report,proofs)
  return sink.text
}

// A sibling is never part of the mount. Locate its complete statement in the
// original unit, where the pinned lexical declarations still have their identity.
function sibling(u,shape,outer,pin){
  const stmt=only(nodes(u.file,n=>ts.isExpressionStatement(n)&&
    sha(n.getText(u.file))===pin),'HOLD_PIN')
  const existing=[...shape.blocks,...outer.map(d=>ts.isVariableDeclaration(d)?d.parent.parent:d)]
  const all=[...existing,stmt].sort((a,b)=>a.pos-b.pos)
  require(all.length===15&&all.every((n,i)=>n.parent===shape.body&&
    (!i||all[i-1].end<=n.getStart(u.file))),'HOLD_RANGE')
  const expr=stmt.expression,registry=outer[0]
  require(ts.isBinaryExpression(expr)&&expr.operatorToken.kind===ts.SyntaxKind.EqualsToken&&
    ts.isPropertyAccessExpression(expr.left)&&!ts.isOptionalChain(expr.left)&&
    ts.isIdentifier(expr.left.name)&&u.bound(expr.left.expression,registry)&&
    registry.end<stmt.getStart(u.file)&&direct(expr.right),'HOLD_REGISTRY')
  const key=expr.left.name.text,fn=expr.right
  require(!['__proto__','prototype','constructor',shape.blocks[0].expression.left.name.text].includes(key),
    'HOLD_KEY')
  for(const id of u.refs(registry)){
    let base=id
    while(ts.isParenthesizedExpression(base.parent))base=base.parent
    const field=base.parent
    if(field===expr.left||field.expression!==base||!ts.isAssignmentTarget(field))continue
    require(!ts.isElementAccessExpression(field)&&
      !(ts.isPropertyAccessExpression(field)&&field.name.text===key),'HOLD_KEY')
  }
  const param=only(fn.parameters,'HOLD_PARAMETER')
  require(ts.isIdentifier(param.name)&&!param.initializer&&!param.dotDotDotToken&&
    u.symbol(param.name)?.declarations?.length===1&&u.bound(param.name,param),'HOLD_PARAMETER')
  return stmt
}

// Count syntax only. A direct .src write does not establish image ownership,
// and a timer call says nothing about elapsed time or cancellation at runtime.
function holdProof(u,shape,declarations,{hold,proofs,history,sources},isolation){
  const outer=roles.map(role=>declarations.get(role))
  const stmt=sibling(u,shape,outer,hold),[param]=stmt.expression.right.parameters
  const known=roles.map(()=>0),other=new Set(),ambient=new Set(),callbacks=new Set()
  const external={bindings:0,uses:0},environment={names:0,uses:0,other:0}
  const timers={interval:0,timeout:0,clearInterval:0,clearTimeout:0,
    interval260:0,timeout260:0,timeout700:0,inline:0,unknown:0}
  const finish={calls:0,sameContext:0,inside700:0,unknown:0}
  const source={writes:0,metadata:0,computed:0,other:0,receivers:{},values:{}}
  const stable=!u.refs(param).some(ts.isAssignmentTarget)
  let unknown=0
  function invoke(id){
    const c=id.parent
    if(ts.isCallExpression(c)&&!ts.isOptionalChain(c)&&c.expression===id&&
      !c.arguments.some(ts.isSpreadElement))return c
  }
  function clock(id){
    const name=id.text,call=invoke(id)
    if(!['setInterval','setTimeout','clearInterval','clearTimeout'].includes(name)){
      environment.other++
      return
    }
    const clear=name==='clearInterval'||name==='clearTimeout'
    if(!call||call.arguments.length!==(clear?1:2)){timers.unknown++;return}
    if(clear){timers[name]++;return}
    const [fn,delay]=call.arguments.map(unwrap)
    const inline=direct(fn)||ts.isArrowFunction(fn)&&!fn.modifiers?.length
    const interval=name==='setInterval'
    if(inline)timers.inline++
    if(interval)timers.interval++
    else timers.timeout++
    if(ts.isNumericLiteral(delay)&&Number(delay.text)===260)
      timers[interval?'interval260':'timeout260']++
    else if(!interval&&ts.isNumericLiteral(delay)&&Number(delay.text)===700){
      timers.timeout700++
      if(inline)callbacks.add(fn)
    }else timers.unknown++
  }
  function end(id){
    const call=invoke(id)
    if(!call||call.arguments.length!==1){finish.unknown++;return}
    finish.calls++
    if(!stable||!u.bound(unwrap(call.arguments[0]),param)){finish.unknown++;return}
    finish.sameContext++
    const frame=owner(call)
    if(callbacks.has(frame)&&contained(call,frame.body))finish.inside700++
  }
  function kind(table,node){
    const k=argumentKind(node)
    table[k]=(table[k]||0)+1
  }
  scan(stmt,n=>{
    if(ts.isPropertyAccessExpression(n)&&n.name.text==='src'&&ts.isAssignmentTarget(n)){
      const eq=n.parent,base=n.expression
      if(!ts.isBinaryExpression(eq)||eq.left!==n||eq.operatorToken.kind!==ts.SyntaxKind.EqualsToken)
        source.other++
      else if(ts.isPropertyAccessExpression(base)&&base.name.text==='dataset')source.metadata++
      else{
        source.writes++
        kind(source.receivers,base)
        kind(source.values,eq.right)
      }
    }
    if(ts.isElementAccessExpression(n)&&ts.isAssignmentTarget(n))source.computed++
    if(n.kind===ts.SyntaxKind.ThisKeyword||n.kind===ts.SyntaxKind.SuperKeyword||
      n.kind===ts.SyntaxKind.ImportKeyword||ts.isMetaProperty(n))unknown++
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n))return
    const ds=u.symbol(n)?.declarations
    if(!ds?.length){
      environment.uses++
      ambient.add(n.text)
      clock(n)
      return
    }
    if(ds.length!==1){unknown++;return}
    const d=ds[0]
    if(contained(d,stmt))return
    const index=outer.indexOf(d)
    if(index<0){external.uses++;other.add(d);return}
    known[index]++
    if(d===declarations.get('finish'))end(n)
  })
  external.bindings=other.size
  environment.names=ambient.size
  const stats={status:'static',executed:false,accepted:false,original:14,known,
    external,environment,unknown,timers,finish,source}
  const proof=sha(JSON.stringify(['hold',1,proofs,hold,stats]))
  if(history===undefined)return {...stats,proof}
  require(proof===history,'HOLD_HISTORY')
  return holdSources(u,stmt.expression.right,declarations,stats,history,sources,isolation)
}

// Trace the two narrow paths. Only a separate, history-bound request may
// continue to the in-memory reparse. It never runs the new text.
// The pinned history already covers the whole source and every lexical role.
function holdSources(u,fn,declarations,prior,history,sources,isolation){
  const [context]=fn.parameters,{source,timers,finish}=prior
  require(!prior.unknown&&!prior.external.bindings&&!prior.external.uses,'HOLD_EXTERNAL')
  // The preceding report counts free timer names and direct property writes.
  // Reject explicit member redirects that would not contribute to those totals.
  const clocks=new Set(['setInterval','setTimeout','clearInterval','clearTimeout'])
  scan(fn,n=>{
    const key=ts.isPropertyAccessExpression(n)?n.name.text:
      ts.isElementAccessExpression(n)&&ts.isStringLiteralLike(n.argumentExpression)?
        n.argumentExpression.text:null
    require(!clocks.has(key),'HOLD_TIMER')
    const call=n.parent
    if(key==='setAttribute'&&ts.isCallExpression(call)&&call.expression===n){
      const [attr]=call.arguments
      require(attr&&ts.isStringLiteralLike(attr)&&attr.text.toLowerCase()!=='src','HOLD_IMAGE')
    }
  })
  const field=(n,key)=>ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)&&
    ts.isIdentifier(n.name)&&(key===undefined||n.name.text===key)
  const binary=(n,op=ts.SyntaxKind.EqualsToken)=>ts.isBinaryExpression(n)&&n.operatorToken.kind===op
  const literal=(n,v)=>ts.isNumericLiteral(n)&&Number(n.text)===v
  function local(id,flag,code){
    const ds=ts.isIdentifier(id)&&u.symbol(id)?.declarations
    const d=ds?.length===1&&ds[0]
    require(d&&ts.isVariableDeclaration(d)&&ts.isIdentifier(d.name)&&u.bound(id,d)&&
      ts.isVariableDeclarationList(d.parent)&&d.parent.parent.parent===fn.body&&
      ts.isVariableStatement(d.parent.parent)&&d.parent.declarations.length===1&&
      (d.parent.flags&ts.NodeFlags.BlockScoped)===flag,code)
    return d
  }
  // An actual frame-list read, protected by a test of that very list and
  // image. Property names, the prefix and the frame identifiers stay private.
  require(source.writes===1&&!source.metadata&&!source.other&&!source.computed,'HOLD_IMAGE')
  const slot=only(nodes(fn,n=>field(n,'src')&&ts.isAssignmentTarget(n)),'HOLD_IMAGE')
  const eq=slot.parent,statement=eq.parent,guard=statement.parent
  require(binary(eq)&&eq.left===slot&&ts.isExpressionStatement(statement)&&
    ts.isIfStatement(guard)&&guard.thenStatement===statement&&!guard.elseStatement&&
    binary(guard.expression,ts.SyntaxKind.AmpersandAmpersandToken)&&
    ts.isBlock(guard.parent)&&guard.parent===owner(guard).body&&
    owner(guard).parameters.length===0,'HOLD_GUARD')
  const image=local(slot.expression,ts.NodeFlags.Let,'HOLD_IMAGE')
  require(image.initializer?.kind===ts.SyntaxKind.NullKeyword&&
    u.bound(guard.expression.right,image),'HOLD_IMAGE')
  const plus=eq.right
  require(binary(plus,ts.SyntaxKind.PlusToken)&&ts.isStringLiteral(plus.left)&&
    /^\.\/[A-Za-z0-9_-]{1,64}\/$/.test(plus.left.text),'HOLD_PREFIX')
  const access=plus.right
  require(ts.isElementAccessExpression(access)&&!ts.isOptionalChain(access)&&
    field(access.expression)&&binary(access.argumentExpression,ts.SyntaxKind.MinusToken)&&
    literal(access.argumentExpression.right,1),'HOLD_INDEX')
  const list=access.expression,record=local(list.expression,ts.NodeFlags.Const,'HOLD_CONFIG')
  const key=list.name.text,left=guard.expression.left
  require(record.initializer&&field(record.initializer)&&u.bound(record.initializer.expression,context)&&
    field(left,key)&&u.bound(left.expression,record)&&!u.refs(record).some(ts.isAssignmentTarget)&&
    u.refs(record).filter(n=>field(n.parent,key)&&n.parent.expression===n).length===2,'HOLD_CONFIG')
  const index=local(access.argumentExpression.left,ts.NodeFlags.Let,'HOLD_INDEX')
  require(index.initializer&&literal(index.initializer,1),'HOLD_INDEX')
  const step=only(u.refs(index).filter(ts.isAssignmentTarget),'HOLD_INDEX').parent
  require(binary(step,ts.SyntaxKind.PlusEqualsToken)&&literal(step.right,1),'HOLD_INDEX')

  const uses=u.refs(image),write=only(uses.filter(ts.isAssignmentTarget),'HOLD_HELPER')
  const assign=write.parent,init=assign.right,block=assign.parent.parent
  require(binary(assign)&&assign.left===write&&ts.isExpressionStatement(assign.parent)&&
    ts.isBlock(block)&&owner(assign)===fn&&ts.isCallExpression(init)&&!ts.isOptionalChain(init)&&
    u.bound(init.expression,declarations.get('image'))&&init.arguments.length===3&&
    field(init.arguments[0])&&field(init.arguments[0].expression)&&
    u.bound(init.arguments[0].expression.expression,record)&&
    init.arguments.slice(1).every(n=>ts.isStringLiteral(n)&&n.text===''),'HOLD_HELPER')
  const append=only(uses.filter(id=>{
    const c=id.parent
    return ts.isCallExpression(c)&&!ts.isOptionalChain(c)&&field(c.expression,'appendChild')&&
      c.arguments.length===1&&c.arguments[0]===id&&ts.isExpressionStatement(c.parent)&&
      c.parent.parent===block&&c.pos>=assign.end
  }),'HOLD_APPEND')
  const mount=append.parent.expression.expression
  const containers=ts.isIdentifier(mount)&&u.symbol(mount)?.declarations
  require(containers?.length===1&&ts.isVariableDeclaration(containers[0])&&
    ![record,image,index].includes(containers[0])&&contained(containers[0],fn.body)&&
    owner(containers[0])===fn&&containers[0].end<append.pos,'HOLD_APPEND')
  for(const id of uses){
    if([write,append,slot.expression,guard.expression.right].includes(id))continue
    const p=id.parent
    const condition=binary(p,ts.SyntaxKind.AmpersandAmpersandToken)?p:id
    require((field(p,'style')&&field(p.parent))||
      (ts.isIfStatement(condition.parent)&&condition.parent.expression===condition)||
      (condition===p&&p.left===id),'HOLD_IMAGE_USE')
  }

  // The timer handle must be the variable actually assigned by the ambient
  // setInterval call, not a different binding with the same spelling.
  require(timers.interval===1&&timers.interval260===1&&timers.clearInterval===1&&
    timers.timeout===1&&timers.timeout700===1&&!timers.clearTimeout&&!timers.unknown&&
    timers.inline===2,'HOLD_TIMER')
  const ambientCall=name=>only(nodes(fn,n=>ts.isCallExpression(n)&&ts.isIdentifier(n.expression)&&
    n.expression.text===name&&!u.symbol(n.expression)?.declarations?.length),'HOLD_TIMER')
  const start=ambientCall('setInterval'),clear=ambientCall('clearInterval')
  require(binary(start.parent)&&start.parent.right===start,'HOLD_TIMER')
  const handle=local(start.parent.left,ts.NodeFlags.Let,'HOLD_TIMER')
  require(handle.initializer?.kind===ts.SyntaxKind.NullKeyword&&
    u.bound(clear.arguments[0],handle),'HOLD_HANDLE')
  const reset=only(u.refs(handle).filter(n=>n!==start.parent.left&&ts.isAssignmentTarget(n)),
    'HOLD_HANDLE').parent
  require(binary(reset)&&reset.right.kind===ts.SyntaxKind.NullKeyword&&
    owner(reset)===owner(clear)&&reset.pos>=clear.end,'HOLD_HANDLE')
  for(const id of u.refs(handle)){
    if(id===start.parent.left||id===reset.left||id===clear.arguments[0])continue
    require(ts.isIfStatement(id.parent)&&id.parent.expression===id,'HOLD_HANDLE')
  }
  require(finish.calls===1&&finish.inside700===1&&finish.sameContext===1&&!finish.unknown,
    'HOLD_FINISH')
  const stats={status:'static',executed:false,accepted:false,
    image:{helpers:1,appends:1,writes:1,guards:1,indexBase:1},
    timers:{interval260:1,clearSame:1,timeout700:1,complete:1},
    otherEnvironment:prior.environment.other}
  const proof=sha(JSON.stringify(['hold-sources',1,history,stats]))
  if(sources===undefined)return {...stats,proof}
  require(proof===sources,'HOLD_SOURCES')
  return isolateHold(u,fn,declarations,{eq,slot,list,access,record,index,initial:init.arguments[0]},
    proof,isolation)
}

// Isolate the sibling without the gesture registration, entry IIFE, old
// storage, or any helper initializer. Only the internal linker requests text.
// A proof of lexical binding does not grant permission to run the fragment.
function isolateHold(u,fn,declarations,{eq,slot,list,access,record,index,initial},sources,isolation){
  const statement=fn.parent.parent,registry=declarations.get('registry')
  const selected=[registry.parent.parent,...graph.map(([k])=>declarations.get(k)),statement]
    .sort((a,b)=>a.pos-b.pos)
  const host=portNames.slice(0,5).map(k=>declarations.get(k))
  const clocks=['setInterval','clearInterval','setTimeout']
  const names=[...host.map(d=>d.name.getText(u.file)),...clocks,'__maoeFrame']
  const active=id=>selected.some(s=>contained(id,s))
  require(new Set(names).size===9&&u.refs(registry).filter(active).length===1,'HOLD_SCOPE')
  const expected=[...host.map(d=>u.refs(d).filter(active).length),1,1,1,1]
  for(const s of selected)scan(s,id=>{
    if(!ts.isIdentifier(id)||ts.isIdentifierName(id))return
    require(!id.text.startsWith('__maoe')&&id.text!=='arguments'&&
      (!clocks.includes(id.text)||!u.symbol(id)?.declarations?.length),'HOLD_CAPTURE')
  })

  const styleKeys=new Set(['background','mixBlendMode','opacity','transition','zIndex',
    'left','top','width','height','transform','filter','boxShadow','cursor'])
  const prop=(n,k)=>ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)&&
    (k===undefined||n.name.text===k)
  function depth(n){
    let count=0
    while(prop(n)){n=n.expression;count++}
    return u.bound(n,record)?count:-1
  }
  const literal=(n,num)=>ts.isNumericLiteral(n)&&Number(n.text)===num
  const ambient=[0,0,0]
  let reads=0,indices=0
  scan(fn,n=>{
    if(ts.isPropertyAccessExpression(n)){
      const name=n.name.text
      require(!['__proto__','constructor','prototype','srcset','innerHTML','outerHTML','href',
        'cssText','insertAdjacentHTML','setAttributeNS','setProperty'].includes(name)||
        (name==='prototype'&&ts.isIdentifier(n.expression)&&n.expression.text==='Array'&&
         !u.symbol(n.expression)?.declarations?.length),'HOLD_MEMBER')
      if(name==='style')require(prop(n.parent)&&styleKeys.has(n.parent.name.text)&&
        ts.isAssignmentTarget(n.parent),'HOLD_STYLE')
      if(name==='src'&&n!==slot){
        let expr=n
        if(ts.isConditionalExpression(expr.parent)&&expr.parent.condition!==expr)expr=expr.parent
        const call=expr.parent
        require(depth(n)===2&&ts.isCallExpression(call)&&call.arguments[0]===expr&&
          call.arguments.length===3&&u.bound(call.expression,declarations.get('image')),'HOLD_READ')
        reads++
      }
    }
    if(ts.isComputedPropertyName(n))require(false,'HOLD_SUBSCRIPT')
    if(ts.isElementAccessExpression(n)&&n!==access){
      const d=depth(n.expression),i=n.argumentExpression,assign=n.parent
      const stage=ts.isBinaryExpression(i)&&i.operatorToken.kind===ts.SyntaxKind.MinusToken&&
        u.bound(i.left,index)&&literal(i.right,1)
      require(!ts.isOptionalChain(n)&&ts.isBinaryExpression(assign)&&assign.right===n&&
        assign.operatorToken.kind===ts.SyntaxKind.EqualsToken&&prop(assign.left)&&
        prop(assign.left.expression,'style')&&
        (d===1&&stage&&prop(assign.left,'filter')||
         d===2&&(stage||literal(i,0))&&prop(assign.left,'background')),'HOLD_SUBSCRIPT')
      indices++
    }
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n)||u.symbol(n)?.declarations?.length||
      clocks.includes(n.text))return
    if(n.text==='Math'){
      require(prop(n.parent,'random')&&callArity(n.parent)===0,'HOLD_ENV')
      ambient[0]++
    }else if(n.text==='Array'){
      const a=n.parent,b=a.parent,c=b.parent
      require(prop(a,'prototype')&&prop(b,'forEach')&&prop(c,'call')&&callArity(c)===2&&
        prop(c.parent.arguments[0],'children')&&direct(c.parent.arguments[1])&&
        c.parent.arguments[1].parameters.length===2,'HOLD_ENV')
      ambient[1]++
    }else{
      require(n.text==='String'&&callArity(n)===1&&ts.isBinaryExpression(n.parent.arguments[0]),
        'HOLD_ENV')
      ambient[2]++
    }
  })
  const raw=statement.getText(u.file),at=eq.getStart(u.file)-statement.getStart(u.file)
  const fragment=eq.getText(u.file)
  const args=[slot.expression,list,access.argumentExpression].map(n=>n.getText(u.file))
  const replacement='__maoeFrame('+args.join(',')+')'
  const changed=raw.slice(0,at)+replacement+raw.slice(at+fragment.length)
  const restored=changed.slice(0,at)+fragment+changed.slice(at+replacement.length)
  require(restored===raw&&raw!==changed,'HOLD_RESTORE')
  const body=selected.map(n=>n===statement?changed:n.getText(u.file))
  const getter=statement.expression.left.getText(u.file)
  const text=['function __maoePress('+names.join(',')+'){',...body,'return '+getter,'}'].join('\n')
  let trial
  try{trial=unit(text)}catch{require(false,'HOLD_PARSE')}
  const root=only([...trial.file.statements],'HOLD_MOUNT')
  require(ordinary(root)&&root.parameters.length===9&&root.body.statements.length===8&&
    body.every((s,i)=>root.body.statements[i].getText(trial.file)===s),'HOLD_MOUNT')
  const refs=root.parameters.map(p=>trial.refs(p)),uses=refs.map(r=>r.length)
  require(uses.every((n,i)=>n===expected[i]),'HOLD_PORT')
  for(let i=0;i<5;i++){
    if(!refs[i].length)continue
    require(portStats(refs[i],portNames[i]).closed,'HOLD_PORT')
  }
  const transformed=root.body.statements[selected.indexOf(statement)].expression.right
  for(const [i,arity] of [2,1,2,3].entries()){
    const [id]=refs[i+5]
    require(contained(id,transformed)&&callArity(id)===arity,'HOLD_TIMER_PORT')
  }
  const frame=refs[8][0].parent
  require(frame.getText(trial.file)===replacement&&ts.isExpressionStatement(frame.parent)&&
    ts.isIfStatement(frame.parent.parent)&&frame.parent.parent.thenStatement===frame.parent,
    'HOLD_FRAME')
  const externals=[0,0,0]
  scan(root,id=>{
    if(!ts.isIdentifier(id)||ts.isIdentifierName(id))return
    const ds=trial.symbol(id)?.declarations
    if(ds?.length)require(ds.length===1&&contained(ds[0],root),'HOLD_LINK')
    else{
      const i=['Math','Array','String'].indexOf(id.text)
      require(i!==-1,'HOLD_LINK')
      externals[i]++
    }
  })
  require(externals.every((n,i)=>n===ambient[i]),'HOLD_LINK')
  const stats={status:'static',executed:false,accepted:false,statements:7,
    unchanged:6,redirected:1,ports:9,uses,ambient,reads,indices,restored:true}
  const proof=sha(JSON.stringify(['hold-isolation',1,sources,sha(text),stats]))
  if(isolation===undefined)return {...stats,proof}
  require(proof===isolation,'HOLD_ISOLATION')
  return {text,ctxKey:record.initializer.name.text,frameKey:list.name.text,
    initial:[initial.expression.name.text,initial.name.text]}
}

function holdInput(data,keys){
  require(data&&typeof data==='object'&&!Array.isArray(data)&&
    Object.keys(data).sort().join(',')===keys&&
    typeof data.hold==='string'&&/^[a-f0-9]{64}$/.test(data.hold),'INPUT')
  historyKeys(data.proofs)
}
export function analyzeHold(data){
  require(arguments.length===1,'INPUT')
  holdInput(data,'hold,original,proofs')
  return inspect(data.original,true,true,true,true,true,null,
    {proofs:data.proofs,hold:data.hold})
}

export function analyzeHoldSources(data){
  require(arguments.length===1&&typeof data?.history==='string'&&
    /^[a-f0-9]{64}$/.test(data.history),'INPUT')
  holdInput(data,'history,hold,original,proofs')
  return inspect(data.original,true,true,true,true,true,null,data)
}

function inspectHoldIsolation(data,isolation){
  require([data?.history,data?.sources].every(
    s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s)),'INPUT')
  holdInput(data,'history,hold,original,proofs,sources')
  return inspect(data.original,true,true,true,true,true,null,data,isolation)
}

export function analyzeHoldIsolation(data){
  require(arguments.length===1,'INPUT')
  return inspectHoldIsolation(data)
}

// Memory-only host API. The ninth proof is a separate argument, never a
// request field. Reuse the checked syntax nodes and the exact text it pins.
export function linkHold(data,isolation){
  require(arguments.length===2&&typeof isolation==='string'&&/^[a-f0-9]{64}$/.test(isolation),'INPUT')
  return inspectHoldIsolation(data,isolation)
}

function inspect(input,checkSession,checkDisplay,checkIsolation,checkPorts,checkContext,fixture,probe,isolation){
  require((!checkIsolation||checkDisplay)&&(!checkPorts||checkIsolation)&&(!checkContext||checkPorts),
    'INPUT')
  require(input&&typeof input==='object'&&!Array.isArray(input)&&
    Object.keys(input).sort().join(',')===(checkDisplay?'display,pins,sha256,source':'pins,sha256,source'),'INPUT')
  const {pins,sha256,source}=input
  require(typeof source==='string'&&source.length>0&&Buffer.byteLength(source)<=2_000_000&&
    !/[\uD800-\uDFFF]/u.test(source)&&sha(source)===sha256,'SOURCE')
  require(Array.isArray(pins)&&pins.length===3&&new Set(pins).size===3&&
    pins.every(p=>typeof p==='string'&&/^[a-f0-9]{64}$/.test(p)),'PIN')
  let u
  try{u=unit(source)}catch{require(false,'PARSE')}
  const shape=identify(u.file,pins)
  const links=gesture(u,shape)
  const {transfer,attach,intersect}=links
  const external=new Set()
  const refs=dependencies(u,shape,external)
  // Pin the exact callback boundary as UTF-8, including any internal comments.
  const boundary=[attach,intersect,transfer].map(n=>[
    Buffer.byteLength(source.slice(0,n.getStart(u.file))),
    Buffer.byteLength(source.slice(0,n.end)),sha(n.getText(u.file))
  ])
  const result={status:'static',executed:false,accepted:false,blocks:3,...refs,
    listeners:4,handlers:3,sharedEnd:true,releaseArguments:2,
    proof:sha(JSON.stringify([1,sha256,pins,boundary,refs])),next:'SEPARATE_CANCEL'}
  const wiring=checkIsolation?{fixture}:null
  if(checkSession||checkDisplay)result.session=session(u,shape,links,result.proof,wiring)
  if(checkDisplay){
    require(result.session.compatible,'DISPLAY_SESSION')
    result.display=display(u,shape,external,input.display,result.session.proof,wiring)
    if(wiring)result.isolation=isolate(u,shape,links,wiring,result.display.proof,checkPorts,checkContext)
    if(checkPorts)result.ports=wiring.ports
    if(checkContext)result.context=wiring.context
  }
  if(probe){
    checkHistory(result,probe.proofs)
    return holdProof(u,shape,wiring.declarations,probe,isolation)
  }
  return result
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  try{
    const chunks=[]
    let size=0
    for await(const chunk of process.stdin){
      size+=chunk.length
      require(size<=8_000_000,'LIMIT')
      chunks.push(chunk)
    }
    const input=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks))
    const option=process.argv[2]
    require(process.argv.length===2||
      (process.argv.length===3&&
        ['--session-proof','--display-proof','--isolation-proof','--ports-proof',
          '--context-proof','--hold-proof','--hold-sources','--hold-isolation'].includes(option)),'INPUT')
    const context=option==='--context-proof',ports=context||option==='--ports-proof'
    const isolate=ports||option==='--isolation-proof'
    const result=option==='--hold-isolation'?analyzeHoldIsolation(JSON.parse(input)):
      option==='--hold-sources'?analyzeHoldSources(JSON.parse(input)):
      option==='--hold-proof'?analyzeHold(JSON.parse(input)):
      analyze(JSON.parse(input),!!option,isolate||option==='--display-proof',isolate,ports,context)
    process.stdout.write(JSON.stringify(result)+'\n')
  }catch(e){
    const code=e instanceof Refusal?e.message:'GESTURE_INPUT'
    process.stdout.write(JSON.stringify({code})+'\n')
    process.exitCode=2
  }
}
