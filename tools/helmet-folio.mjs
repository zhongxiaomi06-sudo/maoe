// Internal, offline bridge for the pinned collection only. Nothing here invokes
// a supplied expression, reads user paths, starts a game or exports a bundle.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'
import {linkCollection} from './helmet-gesture.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
function check(x,tag){if(!x)throw Error('FOLIO_'+tag)}
function only(list,tag){check(list.length===1,tag);return list[0]}
const key=s=>typeof s==='string'&&/^[a-zA-Z_$][\w$]{0,63}$/.test(s)&&
  !['constructor','__proto__','prototype','then','call','bind','apply'].includes(s)

// Resolve only the existing local drawing path. An image key is plain data.
// The only metadata assignment must land on the very div holding the clone.
function localImages(u,root,context,chapterKey,collect,position,keys,fields,indices,chapter,short,pins){
  const K=ts.SyntaxKind
  const dot=(n,s)=>ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&n.name.text===s
  const call=(n,size)=>ts.isCallExpression(n)&&!n.questionDotToken&&n.arguments.length===size&&
    !n.arguments.some(ts.isSpreadElement)
  const own=(obj,s)=>{
    check(obj&&typeof obj==='object'&&!Array.isArray(obj)&&key(s)&&Object.hasOwn(obj,s),'RESOURCE_RECORD')
    return obj[s]
  }
  const variable=(id,constant=true)=>{
    const d=ts.isIdentifier(id)&&u.symbol(id)?.declarations
    const v=d?.length===1&&d[0]
    check(v&&ts.isVariableDeclaration(v)&&ts.isIdentifier(v.name)&&u.bound(id,v)&&
      ts.isVariableDeclarationList(v.parent)&&
      !!(v.parent.flags&(constant?ts.NodeFlags.Const:ts.NodeFlags.Let)),'RESOURCE_LOCAL')
    return v
  }
  const direct=(v,fn)=>ts.isVariableStatement(v.parent.parent)&&v.parent.parent.parent===fn.body
  const [node,image]=root.parameters,[source]=position.parameters
  const writes=fields.filter(f=>ts.isAssignmentTarget(f))
  const write=only(writes,'RESOURCE_WRITE'),ds=write.expression,eq=write.parent
  check(fields.length===6&&fields.every(f=>!f.questionDotToken)&&
    dot(ds,'dataset')&&ts.isBinaryExpression(eq)&&eq.left===write&&
    eq.operatorToken.kind===K.EqualsToken&&u.bound(eq.right,source)&&
    ts.isExpressionStatement(eq.parent)&&eq.parent.parent===position.body,'RESOURCE_METADATA')
  const box=variable(ds.expression),create=box.initializer
  check(direct(box,position)&&box.end<write.getStart()&&create&&call(create,2)&&
    u.bound(create.expression,node)&&ts.isStringLiteral(create.arguments[0])&&
    create.arguments[0].text==='div','RESOURCE_OWNER')
  const clone=only(u.refs(image).filter(n=>n.pos>=position.body.pos&&n.end<=position.body.end),
    'RESOURCE_CLONE').parent
  const append=clone.parent
  check(call(clone,3)&&u.bound(clone.arguments[0],source)&&call(append,1)&&append.arguments[0]===clone&&
    dot(append.expression,'appendChild')&&u.bound(append.expression.expression,box)&&
    ts.isExpressionStatement(append.parent)&&append.parent.parent===position.body&&
    !u.refs(source).some(ts.isAssignmentTarget),'RESOURCE_CLONE')
  check(Array.isArray(short)&&short.length===6&&short.every((s,i)=>typeof s==='string'&&
    new RegExp('^a'+i+'[.](png|webp)$').test(s)),'RESOURCE_KEYS')
  const init=only(u.refs(context).filter(n=>dot(n.parent,chapterKey)),'RESOURCE_CONFIG').parent
  const config=init.parent
  check(ts.isVariableDeclaration(config)&&ts.isIdentifier(config.name)&&config.initializer===init&&
    variable(config.name)===config&&direct(config,collect),'RESOURCE_CONFIG')
  const slots=new Set(),resolved=new Set()
  let item,labels=0,uses=0
  function accept(record){
    const s=own(record,'src')
    check(short.includes(s),'RESOURCE_KEY')
    resolved.add(s)
  }
  for(const f of fields){
    if(f===write)continue
    const obj=f.expression
    if(ts.isPropertyAccessExpression(obj)){
      check(!obj.questionDotToken&&u.bound(obj.expression,config)&&keys.has(f),'RESOURCE_SLOT')
      slots.add(obj.name.text)
      accept(own(chapter,obj.name.text))
      continue
    }
    const params=ts.isIdentifier(obj)&&u.symbol(obj)?.declarations
    const p=params?.length===1&&params[0]
    check(p&&ts.isParameter(p)&&ts.isIdentifier(p.name)&&!p.initializer&&!p.dotDotDotToken&&
      (!item||item===p)&&!u.refs(p).some(ts.isAssignmentTarget),'RESOURCE_ITEM')
    item=p
    const fn=p.parent,each=fn.parent
    check((ts.isFunctionExpression(fn)||ts.isArrowFunction(fn))&&fn.parameters[0]===p&&
      !fn.modifiers?.length&&!fn.asteriskToken&&call(each,1)&&each.arguments[0]===fn&&
      dot(each.expression,'forEach'),'RESOURCE_LOOP')
    const list=each.expression.expression
    check(ts.isPropertyAccessExpression(list)&&!list.questionDotToken&&
      u.bound(list.expression,config),'RESOURCE_LOOP')
    const values=own(chapter,list.name.text)
    check(Array.isArray(values)&&values.length===3,'RESOURCE_ITEMS')
    for(const value of values)accept(value)
    if(keys.has(f)){uses++;continue}
    const method=f.parent,sub=method.parent,outer=sub.parent
    check(dot(method,'replace')&&method.expression===f&&call(sub,2)&&
      ts.isRegularExpressionLiteral(sub.arguments[0])&&ts.isStringLiteral(sub.arguments[1])&&
      sub.arguments[1].text===''&&call(outer,2)&&outer.arguments[1]===sub&&
      dot(outer.expression,'setAttribute')&&ts.isStringLiteral(outer.arguments[0])&&
      outer.arguments[0].text==='aria-label','RESOURCE_LABEL')
    labels++
  }
  check(slots.size===2&&uses===2&&labels===1&&resolved.size===5,'RESOURCE_COUNT')
  // Bracket notation must not become an alternate path to a resource field.
  const at=only(indices,'RESOURCE_INDEX'),sub=at.argumentExpression
  const cl=at.parent,add=cl.parent
  check(!at.questionDotToken&&dot(at.expression,'children')&&ts.isBinaryExpression(sub)&&
    sub.operatorToken.kind===K.MinusToken&&ts.isNumericLiteral(sub.right)&&sub.right.text==='1'&&
    dot(cl,'classList')&&dot(add,'add')&&call(add.parent,1)&&add.parent.expression===add,
    'RESOURCE_INDEX')
  const meter=only(root.body.statements.filter(n=>ts.isFunctionDeclaration(n)&&
    sha(n.getText(u.file))===pins.meter),'RESOURCE_METER')
  const mark=variable(at.expression.expression),count=variable(sub.left,false)
  check(direct(mark,collect)&&direct(count,collect)&&mark.initializer&&call(mark.initializer,3)&&
    u.bound(mark.initializer.expression,meter),'RESOURCE_METER')
}

// Only the three arguments approved by the placement proof can be localized.
// Keep the spelling (including escapes) in memory for an exact round trip.
function localFront(u,text,group){
  const inverse=[]
  let offset=0,projection=''
  for(const [i,n] of group.entries()){
    const start=n.getStart(u.file),end=n.end
    check(start>=offset&&end>start&&n.getText(u.file)===text.slice(start,end),'LITERAL')
    projection+=text.slice(offset,start)
    const key='a'+(i+6)+'.png'
    const raw=n.text===key?n.getText(u.file):JSON.stringify(key)
    inverse.push([projection.length,raw,text.slice(start,end)])
    projection+=raw
    offset=end
  }
  projection+=text.slice(offset)
  let restored=projection
  for(const [at,raw,original] of inverse.reverse()){
    check(restored.slice(at,at+raw.length)===raw,'RESTORE')
    restored=restored.slice(0,at)+original+restored.slice(at+raw.length)
  }
  check(restored===text,'RESTORE')
  return projection
}

export function link({input,proofs,foreground,ctx,style,chapter,short}){
  const text=linkCollection(input,proofs)
  const u=unit(text),root=only([...u.file.statements],'ROOT')
  const [,,particle,audio]=root.parameters
  const entries=root.body.statements.filter(ts.isExpressionStatement)
  const collect=only(entries,'ENTRY').expression.right
  const [context]=collect.parameters
  function member(ref){
    const p=ref.parent
    check(ts.isPropertyAccessExpression(p)&&p.expression===ref&&key(p.name.text),'MEMBER')
    return p.name.text
  }
  const names=u.refs(context).filter(n=>ts.isPropertyAccessExpression(n.parent)).map(member)
  check(Array.isArray(ctx)&&ctx.length===2&&names.includes(ctx[0]),'CONTEXT')
  if(ctx[1]===null)ctx=[ctx[0],only(names.filter(n=>n!==ctx[0]),'CONTEXT')]
  check(new Set(ctx).size===2&&
    ctx.every(s=>key(s)&&names.includes(s)),'CONTEXT')
  const sound=u.refs(audio).map(member)
  const factory=only(u.refs(particle),'FACTORY').parent
  check(ts.isCallExpression(factory)&&ts.isVariableDeclaration(factory.parent),'FACTORY')
  const fx=member(only(u.refs(factory.parent),'EMITTER'))
  const strings=[],locks=[],assignments=[],props=[],rotations=[],fields=[],indices=[]
  function visit(node){
    if(ts.isStringLiteralLike(node))strings.push(node)
    if(ts.isElementAccessExpression(node))indices.push(node)
    if(ts.isPropertyAccessExpression(node)){
      const ob=node.expression
      if(ts.isPropertyAccessExpression(ob)&&ob.name.text==='dataset'&&
        ts.isBinaryExpression(node.parent)&&node.parent.left===node){
        const op=node.parent.operatorToken.kind
        if(op===ts.SyntaxKind.EqualsEqualsEqualsToken)locks.push(node)
        if(op===ts.SyntaxKind.EqualsToken)assignments.push(node)
      }
      if(node.name.text==='setProperty'&&ts.isCallExpression(node.parent)){
        const arg=node.parent.arguments[0]
        if(arg&&ts.isStringLiteralLike(arg)){
          props.push(arg.text)
          const value=node.parent.arguments[1]
          if(value&&ts.isBinaryExpression(value)&&value.operatorToken.kind===ts.SyntaxKind.PlusToken&&
            ts.isStringLiteralLike(value.right)&&['deg','turn','rad'].includes(value.right.text))
            rotations.push(arg.text)
        }
      }
      if(node.name.text==='src')fields.push(node)
      check(!['ownerDocument','defaultView','documentElement','contentWindow',
        'innerHTML','outerHTML','insertAdjacentHTML','eval','constructor',
        'prototype','__proto__','getRootNode','getContext','createElement',
        'href','location','localStorage','sessionStorage','cookie'].includes(node.name.text),
      'MEMBER_SCOPE')
    }
    check(!ts.isImportDeclaration(node)&&!ts.isExportDeclaration(node)&&
      node.kind!==ts.SyntaxKind.ImportKeyword&&node.kind!==ts.SyntaxKind.ThisKeyword&&
      !ts.isNewExpression(node)&&!ts.isWithStatement(node),'SCOPE')
    ts.forEachChild(node,visit)
  }
  visit(root)
  if(Array.isArray(style)&&style.length===3&&style[0]===null&&style[1]===null){
    const rotation=only([...new Set(rotations)],'ANGLE')
    style=[rotation,only([...new Set(props)].filter(x=>x!==rotation),'ZOOM'),style[2]]
  }
  check(Array.isArray(style)&&style.length===3&&style.slice(0,2).every(s=>
    typeof s==='string'&&/^--[A-Za-z][\w-]{0,60}$/.test(s)&&props.includes(s))&&
    style[0]!==style[1]&&key(style[2])&&locks.some(n=>n.name.text===style[2]),'STYLE')
  const lockRead=only(locks.filter(n=>n.name.text===style[2]),'LOCK')
  const lockWrite=only(assignments.filter(n=>n.name.text===style[2]),'LOCK')
  const match=lockRead.parent.right,assigned=lockWrite.parent.right
  check(ts.isStringLiteral(match)&&match.text.length>0&&match.text.length<=32&&
    ts.isStringLiteral(assigned)&&assigned.text===match.text&&
    lockWrite.pos>=collect.body.pos&&lockWrite.end<=collect.body.end,'LOCK')
  check(Array.isArray(foreground)&&foreground.length===3&&new Set(foreground).size===3,'IMAGES')
  const group=foreground.map(hash=>only(strings.filter(n=>sha(n.text)===hash),'LITERAL'))
  // Match the unchanged positioning declaration, not a method or shadowed
  // function with a similar name. Count call sites, not rendered instances.
  const position=only(root.body.statements.filter(n=>ts.isFunctionDeclaration(n)&&
    n.parameters.length===5&&sha(n.getText(u.file))===input.display.position),'FOREGROUND')
  const refs=u.refs(position).filter(n=>n.pos>=collect.body.pos&&n.end<=collect.body.end)
  check(refs.length===7&&refs.every(n=>ts.isCallExpression(n.parent)&&
    !n.parent.questionDotToken&&n.parent.expression===n),'FOREGROUND')
  const keys=new Set(refs.map(n=>n.parent.arguments[0]))
  check(group.every((n,i)=>keys.has(n)&&(!i||n.pos>group[i-1].pos)&&
    n.text.length<=256&&!/[:?#\\\x00-\x1f]/.test(n.text)&&
    n.text.split('/').every(p=>p!=='.'&&p!=='..'&&p.length)),'FOREGROUND')
  if(fields.length)localImages(u,root,context,ctx[0],collect,position,keys,fields,indices,
    chapter,short,input.display)
  else check(indices.every(n=>!ts.isStringLiteralLike(n.argumentExpression)||
    n.argumentExpression.text!=='src'),'MEMBER_SCOPE')
  return {text:localFront(u,text,group),foreground:group.map(n=>n.text),fx,sound,ctx,style,
    lockValue:match.text,requireArrival:fields.length>0}
}
