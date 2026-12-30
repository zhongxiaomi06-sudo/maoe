// One pinned registration with the same lexical display helpers. Resolve assets
// before assembly. No read of a project path, launcher or external dependency.
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'
import {orbitUnit} from './helmet-orbit-unit.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const K=ts.SyntaxKind
function check(ok,code){if(!ok)throw Error('ORBIT_'+code)}
function single(all,code){check(all.length===1,code);return all[0]}
function walk(node,visit){visit(node);ts.forEachChild(node,n=>{walk(n,visit)})}
const dot=(n,k)=>!!n&&ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)&&
  (k===undefined||n.name.text===k)
const inside=(a,b)=>a.pos>=b.pos&&a.end<=b.end
const invoke=(head,count)=>{
  const call=head.parent
  check(ts.isCallExpression(call)&&call.expression===head&&!call.questionDotToken&&
    !call.arguments.some(ts.isSpreadElement)&&(count===undefined||call.arguments.length===count),
    'CALL')
  return call
}
const reserved=new Set([...Object.getOwnPropertyNames(Object.prototype),
  'prototype','caller','callee','then','arguments','eval','Function','__maoeOrbit'])
const safe=s=>typeof s==='string'&&/^[A-Za-z_$][\w$]{0,63}$/.test(s)&&
  !reserved.has(s)&&!s.startsWith('__maoe')
function methods(refs){
  return [...new Set(refs.map(ref=>{
    check(dot(ref.parent)&&ref.parent.expression===ref&&safe(ref.parent.name.text),'METHOD')
    invoke(ref.parent)
    return ref.parent.name.text
  }))]
}
function identity(data){
  check(data&&Object.getPrototypeOf(data)===Object.prototype&&
    Object.keys(data).sort().join(',')==='data,isolation,orbit','INPUT')
  const {u,stmt,fn,declarations,sources,ports}=orbitUnit(data.data,data.isolation,data.orbit)
  const [param]=fn.parameters,refs=u.refs(param)
  const end=declarations.get('finish')
  const done=invoke(single(u.refs(end).filter(r=>inside(r,fn)),'COMPLETE'),1)
  check(u.bound(done.arguments[0],param),'COMPLETE')
  const reads=refs.filter(x=>x!==done.arguments[0])
  check(reads.length===2&&reads.every(x=>dot(x.parent)&&x.parent.expression===x&&
    !ts.isAssignmentTarget(x.parent)&&safe(x.parent.name.text)),'CTX')
  const ctx=reads.map(x=>x.parent.name.text)
  check(ctx[0]!==ctx[1],'CTX')
  const filter=d=>u.refs(d).filter(id=>sources.some(s=>inside(id,s)))
  const uses=['node','image','particles','audio','finish'].map(k=>filter(declarations.get(k)))
  const [nodes,images,particles,sounds]=uses
  for(const n of nodes){
    const args=invoke(n).arguments
    check([1,2].includes(args.length)&&ts.isStringLiteral(args[0])&&
      ['div','i'].includes(args[0].text),'NODE')
  }
  for(const i of images)invoke(i,3)
  const sound=methods(sounds)
  const factory=invoke(single(particles,'PARTICLES'),1).parent
  check(ts.isVariableDeclaration(factory)&&ts.isIdentifier(factory.name),'EFFECT')
  const fx=methods(u.refs(factory))
  return {u,stmt,fn,declarations,sources,ports,ctx,done,sound,fx,reads,uses,filter}
}


function environment(n,totals){
  const p=n.parent
  const member=key=>dot(p,key)&&p.expression===n&&!ts.isAssignmentTarget(p)
  let key=n.text
  if(key==='Math'){
    check(member(),'MATH')
    key=p.name.text
    const args={sqrt:1,abs:1,ceil:1,floor:1,atan2:2,min:2,max:2,random:0}
    if(key!=='PI'){
      check(Object.hasOwn(args,key),'MATH')
      invoke(p,args[key])
    }
  }else if(key==='String')invoke(n,1)
  else if(key==='Object'){
    check(member('assign'),'OBJECT')
    const [target,fields]=invoke(p,2).arguments
    check(dot(target,'style')&&ts.isObjectLiteralExpression(fields)&&fields.properties.length===7&&
      fields.properties.map(prop=>{
        check(ts.isPropertyAssignment(prop)&&(ts.isIdentifier(prop.name)||ts.isStringLiteral(prop.name))&&
          safe(prop.name.text)&&ts.isStringLiteral(prop.initializer),'STYLE')
        return prop.name.text
      }).sort().join(',')==='height,inset,objectFit,opacity,position,transition,width','OBJECT')
  }else if(key==='Array'){
    check(member('prototype')&&dot(p.parent,'forEach')&&dot(p.parent.parent,'call'),'ARRAY')
    const [all,cb]=invoke(p.parent.parent,2).arguments
    check(dot(all,'children')&&(ts.isFunctionExpression(cb)||ts.isArrowFunction(cb))&&
      cb.parameters.length===2,'ARRAY')
  }else check(false,'ENV')
  totals[key]=(totals[key]||0)+1
}
const expected={PI:5,sqrt:1,abs:1,ceil:1,floor:1,atan2:1,min:3,max:2,random:12,
  String:1,Object:1,Array:1}
const same=stats=>Object.keys(stats).length===Object.keys(expected).length&&
  Object.keys(expected).every(k=>stats[k]===expected[k])
function closure(view){
  const {stmt,fn,uses,fx,sound,ports,u,declarations,sources}=view
  const env=Object.create(null),events=new Map(),props=[],angles=[]
  const deny=new Set(['constructor','__proto__','defaultView','ownerDocument','baseURI',
    'documentElement','location','sessionStorage','localStorage','cookie','opener','innerHTML',
    'outerHTML','contentDocument','insertAdjacentHTML','insertAdjacentElement','href','cssText',
    'createElement','srcset','getContext','getRootNode','getPrototypeOf','contentWindow','eval',
    'innerText','shadowRoot','write','importScripts','postMessage','__defineGetter__','attachShadow'])
  const outer=[...declarations.values()],counts=outer.map(()=>0)
  check(ports.every(safe)&&uses.map(ids=>ids.length).join(',')==='6,5,1,2,1'&&
    sound.length===2&&fx.length===2,'PORTS')
  for(const s of sources)walk(s,n=>{
    check(!ts.isImportDeclaration(n)&&!ts.isExportDeclaration(n)&&!ts.isWithStatement(n)&&
      !ts.isNewExpression(n)&&!ts.isElementAccessExpression(n)&&!ts.isComputedPropertyName(n)&&
      !ts.isMetaProperty(n)&&!ts.isOptionalChain(n)&&
      ![K.ImportKeyword,K.ThisKeyword,K.SuperKeyword,K.DeleteKeyword].includes(n.kind),'LANGUAGE')
    if(ts.isStringLiteralLike(n)){
      check(!/(?:url|image-set|cross-fade)\s*\(|(?:https?|data|blob|file|javascript):/i.test(n.text),
        'URL')
    }
    if(ts.isPropertyAccessExpression(n)){
      const k=n.name.text
      check(!deny.has(k),'MEMBER')
      if(k==='src'&&ts.isAssignmentTarget(n)){
        check(inside(n,declarations.get('position'))&&dot(n.expression,'dataset'),'WRITE')
      }
      if(k==='prototype'){
        check(ts.isIdentifier(n.expression)&&n.expression.text==='Array'&&
          !u.symbol(n.expression)?.declarations?.length,'PROTOTYPE')
      }
      if(k==='setProperty'||k==='setAttribute'||k==='addEventListener'){
        const [first,arg]=invoke(n,2).arguments
        check(ts.isStringLiteral(first),'KEY')
        if(k==='setProperty'){
          check(inside(n,declarations.get('position'))&&/^--[A-Za-z][\w-]{0,60}$/.test(first.text),
            'STYLE')
          props.push(first.text)
          if(ts.isBinaryExpression(arg)&&arg.operatorToken.kind===K.PlusToken&&
            ts.isStringLiteral(arg.right)&&['deg','turn','rad'].includes(arg.right.text))
            angles.push(first.text)
        }else if(k==='setAttribute'){
          check(['role','tabindex','aria-label'].includes(first.text.toLowerCase()),'ATTRIBUTE')
        }else{
          const ds=ts.isIdentifier(arg)&&u.symbol(arg)?.declarations
          check(inside(n,fn)&&ds?.length===1&&inside(ds[0],fn)&&ts.isFunctionDeclaration(ds[0])&&
            !ds[0].modifiers?.length&&!ds[0].asteriskToken&&!events.has(first.text)&&
            ds[0].parameters.length===Number(first.text==='pointermove'),'LISTENER')
          events.set(first.text,ds[0])
        }
      }
    }
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n))return
    const ds=u.symbol(n)?.declarations
    if(!ds?.length){
      check(inside(n,stmt),'ENV')
      environment(n,env)
      return
    }
    check(ds.length===1,'LEXICAL')
    const d=ds[0]
    if(inside(n,stmt)&&!inside(d,stmt)){
      const i=outer.indexOf(d)
      check(i>=0,'OUTER')
      counts[i]++
    }
    check(sources.some(s=>inside(d,s))||outer.slice(6).includes(d),'OUTER')
  })
  check(counts.join(',')==='1,1,3,3,1,1,1,2,1,2,3','USAGE')
  check(same(env),'GLOBALS')
  check([...events.keys()].sort().join(',')==='pointercancel,pointerdown,pointerleave,pointermove,pointerup'&&
    events.get('pointercancel')===events.get('pointerup')&&
    events.get('pointerleave')===events.get('pointerup')&&new Set(events.values()).size===3,'EVENTS')
  check(props.length===2&&new Set(props).size===2,'STYLE')
  const angle=single(angles,'ANGLE')
  return [angle,props.find(k=>k!==angle)]
}


function bindings({u,fn,uses,declarations,sources,reads}){
  const forEntry=k=>u.refs(declarations.get(k)).filter(id=>inside(id,fn))
  function run(id,count){
    const call=invoke(id,count)
    return call.arguments[0]
  }
  const first=read=>read.parent.parent
  check(reads.every(r=>ts.isVariableDeclaration(first(r))&&ts.isIdentifier(first(r).name)&&
    first(r).initializer===r.parent&&first(r).parent.flags&ts.NodeFlags.Const),'CONTEXT')
  const stage=single(reads.filter(r=>u.bound(run(forEntry('particles')[0],1),first(r))),'STAGE')
  const other=single(reads.filter(r=>r!==stage),'CHAPTER')
  const config=first(other),ctx=[other.parent.name.text,stage.parent.name.text]
  check(config.parent.parent===fn.body.statements[0]&&
    first(stage).parent.parent===fn.body.statements[1],'HEADER')
  const path=n=>{
    const keys=[]
    while(dot(n)&&safe(n.name.text)){
      keys.unshift(n.name.text)
      n=n.expression
    }
    check(keys.length>0&&keys.length<=3&&u.bound(n,config),'KEY_PATH')
    return keys
  }
  for(const ref of forEntry('audio'))invoke(ref.parent,0)
  const events=[]
  walk(fn,n=>{
    if(dot(n,'addEventListener'))events.push(n)
  })
  check(events.length===5&&events.every(n=>u.bound(n.expression,first(stage))),'TARGET')
  const positions=forEntry('position').map(n=>run(n,5))
  const fixed=positions.filter(ts.isStringLiteral)
  const moving=single(positions.filter(n=>!ts.isStringLiteral(n)),'PIECE')
  check(fixed.length===2&&dot(moving,'src'),'FOREGROUND')
  const callback=ts.findAncestor(moving,ts.isFunctionLike)
  check((ts.isFunctionExpression(callback)||ts.isArrowFunction(callback))&&
    callback.parameters.length===1&&u.bound(moving.expression,callback.parameters[0])&&
    ts.isCallExpression(callback.parent)&&callback.parent.arguments.length===1&&
    dot(callback.parent.expression,'map'),'PIECE_LOOP')
  const list=callback.parent.expression.expression
  const choice=ts.isParenthesizedExpression(list)&&list.expression
  check(choice&&ts.isBinaryExpression(choice)&&choice.operatorToken.kind===K.BarBarToken&&
    ts.isArrayLiteralExpression(choice.right)&&choice.right.elements.length===0,'LIST')
  const group=path(choice.left)
  const images=forEntry('image').map(n=>{
    const args=invoke(n,3).arguments
    check(args.slice(1).every(x=>ts.isStringLiteral(x)&&x.text===''),'IMAGE')
    return args[0]
  })
  const fall=single(images.filter(ts.isBinaryExpression),'HAND')
  check(fall.operatorToken.kind===K.BarBarToken&&ts.isStringLiteral(fall.right),'HAND')
  const [before,after]=images.filter(n=>n!==fall)
  const paths=[[2,path(before)],[1,path(after)],[7,path(fall.left)],
    ...[3,4,5,6].map(i=>[i,[...group,i-3,'src']])]
  return {literals:[...fixed,fall.right],paths,ctx}
}


// Only the two front decorations and the fallback value on the hand image
// differ. Compute and invert byte ranges before exposing the sealed wrapper.
const LOCAL=['c0.webp','c1.png','c2.png','c3.png','c4.png','c5.png','a5.png',
  'c7.png','c8.png','a7.png','a9.webp']
function splice(view,literals){
  const {u,stmt,sources,ports}=view
  const raw=stmt.getText(u.file),start=stmt.getStart(u.file)
  let body='',at=0
  const inverse=[]
  for(const [literal,i] of literals.map((n,i)=>[n,i]).sort(([a],[b])=>a.pos-b.pos)){
    const left=literal.getStart(u.file)-start,right=literal.end-start
    check(left>=at&&right<=raw.length&&literal.getText(u.file)===raw.slice(left,right),'RANGE')
    body+=raw.slice(at,left)
    const name=JSON.stringify(LOCAL[[8,9,7][i]])
    inverse.push([body.length,name,raw.slice(left,right)])
    body+=name
    at=right
  }
  body+=raw.slice(at)
  let restore=body
  for(const [offset,name,original] of inverse.reverse()){
    check(restore.slice(offset,offset+name.length)===name,'REVERSE')
    restore=restore.slice(0,offset)+original+restore.slice(offset+name.length)
  }
  check(restore===raw,'REVERSE')
  const text='function __maoeOrbit('+ports.join(',')+'){\n'+
    sources.map(s=>s===stmt?body:s.getText(u.file)).join('\n')+'\nreturn '+
    stmt.expression.left.getText(u.file)+'\n}'
  const checked=unit(text)
  const root=single([...checked.file.statements],'SPLICE')
  check(ts.isFunctionDeclaration(root)&&root.body.statements.length===8&&
    root.parameters.map(p=>checked.refs(p).length).join(',')==='6,5,1,2,1','BIND')
  const tally=Object.create(null)
  walk(root,n=>{
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n)||checked.symbol(n)?.declarations?.length)return
    environment(n,tally)
  })
  check(same(tally),'FINAL_ENV')
  return text
}

function compile(scope){
  const view=identity(scope)
  const style=closure(view)
  const {literals,paths,ctx}=bindings(view)
  const {sound,fx}=view
  const fixed=literals.map(n=>{
    check(ts.isStringLiteral(n)&&n.text.length>0&&n.text.length<=256&&
      !/[:?#\\\x00-\x1f]/.test(n.text)&&n.text.split('/').every(k=>k&&k!=='.'&&k!=='..'),'LITERAL')
    return sha(n.text)
  })
  check(new Set(fixed).size===3,'LITERAL')
  const text=splice(view,literals)
  const result={status:'static',executed:false,accepted:false,
    statements:7,restored:true,ports:[6,5,1,2,1],environment:[27,1,1,1],
    listeners:5,fixed:3,timers:0,completion:1}
  result.proof=sha(JSON.stringify(['orbit/1',scope.isolation,scope.orbit,
    fixed,ctx,style,sound,fx,paths,sha(text),result]))
  return {result,linked:{text,ctx,style,sound,fx},paths,fixed}
}

export function analyze(scope){return compile(scope).result}

export function link({scope,proof,chapter,local,fixed}){
  const sealed=compile(scope)
  check(sealed.result.proof===proof,'PROOF')
  check(Array.isArray(local)&&local.length===11&&LOCAL.every((k,i)=>local[i]===k),'FILES')
  check(Array.isArray(fixed)&&fixed.length===3&&sealed.fixed.every((k,i)=>fixed[i]===k),'FIXED')
  for(const [index,path] of sealed.paths){
    let v=chapter
    for(const k of path){
      check(v&&typeof v==='object'&&Object.hasOwn(v,k),'PATH')
      v=v[k]
    }
    check(v===LOCAL[index],'BINDING')
  }
  return sealed.linked
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  try{
    let size=0
    const parts=[]
    for await(const part of process.stdin){
      size+=part.length
      check(size<=4194304,'SIZE')
      parts.push(part)
    }
    const json=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(parts))
    process.stdout.write(JSON.stringify(analyze(JSON.parse(json)))+'\n')
  }catch(e){
    const code=/^ORBIT_[A-Z_]{1,38}$/.test(e.message)?e.message:'ORBIT_INPUT'
    process.stdout.write(JSON.stringify({status:'blocked',code,executed:false,accepted:false})+'\n')
    process.exitCode=2
  }
}
