// Internal, pinned link only. Neither the launcher nor an unverified helper
// is evaluated here. The exported function has no command line interface.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'
import {linkHold} from './helmet-gesture.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const K=ts.SyntaxKind
function check(value,tag){if(!value)throw Error('PRESS_'+tag)}
function one(list,tag){check(list.length===1,tag);return list[0]}
function plain(s){
  return typeof s==='string'&&/^[A-Za-z_$][A-Za-z0-9_$]{0,63}$/.test(s)&&
    !['__proto__','prototype','constructor','call','bind','apply','then'].includes(s)
}
function member(id){
  const p=id.parent
  check(ts.isPropertyAccessExpression(p)&&p.expression===id&&!p.questionDotToken&&
    plain(p.name.text),'MEMBER')
  return p.name.text
}
function methods(ids,tag){
  return [...new Set(ids.map(id=>{
    const name=member(id),receiver=id.parent,call=receiver.parent
    check(ts.isCallExpression(call)&&call.expression===receiver&&!call.questionDotToken,tag)
    return name
  }))]
}

function localize(text,u,replacements){
  const inverse=[]
  let cursor=0,result=''
  for(const [literal,hash,local] of replacements.sort((a,b)=>a[0].pos-b[0].pos)){
    check(ts.isStringLiteral(literal)&&sha(literal.text)===hash&&
      literal.text.length>0&&literal.text.length<=256&&!/[:?#\\\x00-\x1f]/.test(literal.text)&&
      literal.text.split('/').every(k=>k&&k!=='.'&&k!=='..'),'LITERAL')
    const start=literal.getStart(u.file),raw=literal.getText(u.file)
    check(cursor<=start&&raw===text.slice(start,literal.end),'RANGE')
    result+=text.slice(cursor,start)
    const encoded=JSON.stringify(local)
    inverse.push([result.length,encoded,raw])
    result+=encoded
    cursor=literal.end
  }
  result+=text.slice(cursor)
  let restored=result
  for(const [at,encoded,raw] of inverse.reverse()){
    check(restored.slice(at,at+encoded.length)===encoded,'RESTORE')
    restored=restored.slice(0,at)+raw+restored.slice(at+encoded.length)
  }
  check(restored===text,'RESTORE')
  unit(result)
  return result
}

export function link({data,isolation,chapter,foreground,fallback,short}){
  const {text,ctxKey,frameKey,initial}=linkHold(data,isolation)
  check(Array.isArray(short)&&short.length===9&&short.every((k,i)=>typeof k==='string'&&
    /^[A-Za-z0-9_-]{1,64}[.](?:png|webp)$/.test(k)&&
    k.endsWith(i===0||i===8?'.webp':'.png'))&&
    new Set(short.map(k=>k.toLowerCase())).size===9,'FILES')
  const own=(obj,key)=>{
    check(plain(key)&&obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.hasOwn(obj,key),
      'FIELD')
    return obj[key]
  }
  const frames=own(chapter,frameKey)
  check(Array.isArray(frames)&&frames.length===4&&
    short.slice(2,6).every((s,i)=>frames[i]===s)&&
    initial.reduce(own,chapter)===frames[0],'INITIAL')
  const u=unit(text),root=one([...u.file.statements],'UNIT')
  const [,,particle,audio]=root.parameters,body=[...root.body.statements]
  const uses=root.parameters.map(p=>u.refs(p).length)
  check(uses.join(',')==='9,4,1,4,1,1,1,1,1','PORTS')
  const fn=one(body.filter(ts.isExpressionStatement),'ENTRY').expression.right
  const ctx=u.refs(fn.parameters[0]).filter(n=>ts.isPropertyAccessExpression(n.parent)).map(member)
  check(ctx.length===2&&ctx.includes(ctxKey)&&new Set(ctx).size===2,'CONTEXT')
  const sound=methods(u.refs(audio),'AUDIO')
  const factory=one(u.refs(particle),'PARTICLE').parent
  check(ts.isCallExpression(factory)&&ts.isVariableDeclaration(factory.parent)&&
    ts.isIdentifier(factory.parent.name),'PARTICLE')
  const fx=methods(u.refs(factory.parent),'PARTICLE')
  check(fx.length>0&&fx.length<=4&&sound.length>0&&sound.length<=4,'FEEDBACK')

  // Even the unselected arm of the conditional must name a real local image.
  // Resolve it from the same chapter object, never a basename or an alias.
  const config=one(u.refs(fn.parameters[0]).filter(n=>
    ts.isPropertyAccessExpression(n.parent)&&n.parent.name.text===ctxKey),'RECORD').parent.parent
  check(ts.isVariableDeclaration(config)&&ts.isIdentifier(config.name),'RECORD')
  const imageCalls=u.refs(root.parameters[1]).map(n=>n.parent)
  const alternate=one(imageCalls.filter(n=>n.pos>=fn.body.pos&&n.end<=fn.body.end&&
    ts.isCallExpression(n)&&ts.isConditionalExpression(n.arguments[0])),'FALLBACK')
  check(alternate.arguments.length===3&&!alternate.questionDotToken&&
    u.bound(alternate.expression,root.parameters[1])&&fallback!==foreground,'FALLBACK')
  const {condition,whenTrue,whenFalse}=alternate.arguments[0]
  const local=n=>ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&u.bound(n.expression,config)
  check(local(condition)&&ts.isPropertyAccessExpression(whenTrue)&&!whenTrue.questionDotToken&&
    whenTrue.name.text==='src'&&local(whenTrue.expression)&&
    whenTrue.expression.name.text===condition.name.text&&ts.isStringLiteral(whenFalse)&&
    own(own(chapter,condition.name.text),'src')===short[6],'FALLBACK')
  const pos=one(body.filter(n=>ts.isFunctionDeclaration(n)&&
    sha(n.getText(u.file))===data.original.display.position),'POSITION')
  const call=one(u.refs(pos),'FRONT').parent
  check(ts.isCallExpression(call)&&call.arguments.length===5&&
    u.bound(call.expression,pos)&&!call.questionDotToken,'FRONT')
  const literal=call.arguments[0]
  const props=[],angles=[],events=[]
  const deny=new Set(['constructor','__proto__','defaultView','ownerDocument','documentElement',
    'location','sessionStorage','localStorage','cookie','opener','innerHTML','outerHTML',
    'insertAdjacentHTML','insertAdjacentElement','href','createElement','srcset','getContext',
    'getRootNode','getPrototypeOf','contentWindow','eval','innerText','shadowRoot','write'])
  function scan(n){
    check(!ts.isImportDeclaration(n)&&!ts.isExportDeclaration(n)&&!ts.isWithStatement(n)&&
      !ts.isNewExpression(n)&&n.kind!==K.ImportKeyword&&n.kind!==K.ThisKeyword,'SCOPE')
    if(ts.isStringLiteralLike(n)){
      check(!/(?:url|image-set|cross-fade)\s*\(|(?:https?|data|blob|file|javascript):/i.test(n.text),
        'URL')
    }
    if(ts.isPropertyAccessExpression(n)){
      const name=n.name.text
      check(!deny.has(name),'SCOPE')
      const call=n.parent
      if(name==='src'&&ts.isAssignmentTarget(n)){
        check(n.pos>=pos.body.pos&&n.end<=pos.body.end&&ts.isPropertyAccessExpression(n.expression)&&
          n.expression.name.text==='dataset','WRITE')
      }
      if(name==='setProperty'||name==='setAttribute'||name==='addEventListener'){
        check(ts.isCallExpression(call)&&call.expression===n&&call.arguments.length===2&&
          ts.isStringLiteral(call.arguments[0]),'CALL')
        const field=call.arguments[0].text,value=call.arguments[1]
        if(name==='setProperty'){
          check(n.pos>=pos.body.pos&&n.end<=pos.body.end&&/^--[A-Za-z][\w-]{0,60}$/.test(field),
            'STYLE')
          props.push(field)
          if(ts.isBinaryExpression(value)&&value.operatorToken.kind===K.PlusToken&&
            ts.isStringLiteral(value.right)&&['deg','turn','rad'].includes(value.right.text))
            angles.push(field)
        }else if(name==='setAttribute'){
          check(['role','tabindex','aria-label'].includes(field.toLowerCase()),'ATTRIBUTE')
        }else events.push(field)
      }
    }
    ts.forEachChild(n,scan)
  }
  scan(root)
  check(events.sort().join(',')==='keydown,pointercancel,pointerdown,pointerleave,pointerup','EVENTS')
  check(props.length===2&&new Set(props).size===2,'STYLE')
  const angle=one(angles,'ANGLE')
  const patched=localize(text,u,[[literal,foreground,short[7]],[whenFalse,fallback,short[6]]])
  return {text:patched,ctx:[ctxKey,ctx.find(k=>k!==ctxKey)],frameKey,
    style:[angle,props.find(k=>k!==angle)],sound,fx}
}
