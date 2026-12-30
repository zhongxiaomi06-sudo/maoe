// Memory-only linker. Keep the original lexical nodes behind the T99 proof,
// then reparse the restricted wrapper without evaluating any source.
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {inspectFinale} from './helmet-finale.mjs'
import {linkCollection} from './helmet-gesture.mjs'
import {unit} from './helmet-preload.mjs'

const K=ts.SyntaxKind
const files=['d0.webp','b7.png','d2.png','d3.png','d4.png','d5.png','d6.png','a9.webp']
const color=/^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*(?:0?\.\d{1,6}|[01])\s*\)$/
class Refusal extends Error {}
function check(ok,key){if(!ok)throw new Refusal('FINALE_LINK_'+key)}
function single(items,key){check(items.length===1,key);return items[0]}
function walk(n,visit){visit(n);ts.forEachChild(n,c=>{walk(c,visit)})}
const dot=(n,key)=>!!n&&ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)&&
  (key===undefined||n.name.text===key)
const literal=(n,text)=>ts.isStringLiteral(n)&&n.text===text
const zero=n=>ts.isNumericLiteral(n)&&Number(n.text)===0
const reserved=new Set([...Object.getOwnPropertyNames(Object.prototype),
  'prototype','caller','callee','then','arguments','eval','Function','apply','bind','call'])
const safe=s=>typeof s==='string'&&/^[A-Za-z_$][A-Za-z0-9_$]{0,63}$/.test(s)&&
  !reserved.has(s)&&!s.startsWith('__maoe')
function direct(head,count){
  const c=head.parent
  check(ts.isCallExpression(c)&&c.expression===head&&c.arguments.length===count&&
    !ts.isOptionalChain(c)&&!c.arguments.some(ts.isSpreadElement),'CALL')
  return c
}
function constant(u,expr){
  const d=expr.parent
  check(ts.isVariableDeclaration(d)&&d.initializer===expr&&ts.isIdentifier(d.name)&&
    d.parent.flags&ts.NodeFlags.Const&&u.bound(d.name,d)&&
    u.symbol(d.name)?.declarations?.length===1&&!u.refs(d).some(ts.isAssignmentTarget),'CONST')
  return d
}
function declaration(u,id){
  check(ts.isIdentifier(id),'BIND')
  const d=single(u.symbol(id)?.declarations??[],'BIND')
  check(ts.isVariableDeclaration(d)&&d.initializer&&constant(u,d.initializer)===d,'BIND')
  return d
}

// Only seven image names may occur in the chapter, with the badge reused by
// the second draggable. The paper is a host surface and never a frame.
function assets(chapter,local){
  check(Array.isArray(local)&&local.length===files.length&&
    files.every((s,i)=>Object.hasOwn(local,i)&&local[i]===s),'FILES')
  const found=[]
  function visit(x,depth){
    check(depth<=8,'DEPTH')
    if(typeof x==='string'){
      if(files.includes(x))found.push(x)
      else check(x.length>0&&x.length<=512&&
        (color.test(x)||!/[\\/:?#<>\x00-\x1f.()]/.test(x)),'VALUE')
      return
    }
    if(typeof x==='boolean'||Number.isFinite(x))return
    const array=Array.isArray(x)
    check(x&&typeof x==='object'&&(array||Object.getPrototypeOf(x)===Object.prototype),'DATA')
    const keys=Object.keys(x)
    check(keys.length<=64&&(!array||keys.length===x.length)&&
      Reflect.ownKeys(x).length===keys.length+Number(array),'DATA')
    for(const [i,k] of keys.entries()){
      const d=Object.getOwnPropertyDescriptor(x,k)
      check((array?k===String(i):safe(k)&&!/^filters?$/i.test(k))&&
        Object.hasOwn(d,'value'),'DATA')
      visit(d.value,depth+1)
    }
  }
  visit(chapter,0)
  check(found.length===8&&found.sort().join(',')===[...files.slice(0,7),files[1]].sort().join(','),'FILES')
}
function style(position){
  const props=[],angle=[]
  walk(position,n=>{
    if(!dot(n,'setProperty'))return
    const [k,v]=direct(n,2).arguments
    check(ts.isStringLiteral(k)&&/^--[A-Za-z][\w-]{0,60}$/.test(k.text),'STYLE')
    props.push(k.text)
    if(ts.isBinaryExpression(v)&&v.operatorToken.kind===K.PlusToken&&
      ts.isStringLiteral(v.right)&&['deg','turn','rad'].includes(v.right.text))angle.push(k.text)
  })
  check(props.length===2&&new Set(props).size===2,'STYLE')
  const key=single(angle,'STYLE')
  return [key,props.find(p=>p!==key)]
}
function methods(calls){
  return [...new Set(calls.map(c=>{
    check(dot(c.expression)&&safe(c.expression.name.text),'METHOD')
    return c.expression.name.text
  }))]
}

const styles=new Set(['background','mixBlendMode','opacity','transition','zIndex',
  'left','top','width','filter'])
function stageEffects(u,fn,stage){
  const queries=[],removals=[]
  walk(fn,n=>{
    if(!dot(n))return
    if(dot(n.expression,'style')&&ts.isAssignmentTarget(n))
      check(styles.has(n.name.text)&&ts.isBinaryExpression(n.parent)&&
        n.parent.operatorToken.kind===K.EqualsToken,'STYLE')
    if(dot(n,'querySelector')){
      const q=direct(n,1),arg=q.arguments[0]
      check(u.bound(n.expression,stage)&&ts.isStringLiteral(arg)&&
        /^\.[a-zA-Z_][\w-]{0,63}$/.test(arg.text),'QUERY')
      queries.push(q)
    }
    if(dot(n,'remove')){
      if(dot(n.expression,'classList'))direct(n,1)
      else removals.push(direct(n,0))
    }
  })
  if(!queries.length&&!removals.length)return
  const query=single(queries,'QUERY'),remove=single(removals,'QUERY')
  const target=remove.expression.expression
  if(target!==query){
    const result=constant(u,query)
    check(u.bound(target,result)&&target.pos>query.end,'QUERY')
    for(const id of u.refs(result)){
      if(id===target)continue
      const test=id.parent
      check(ts.isIfStatement(test)&&test.expression===id||
        ts.isBinaryExpression(test)&&test.operatorToken.kind===K.AmpersandAmpersandToken&&
          test.left===id&&test.right===remove,'QUERY')
    }
  }
}

function bindings({u,fn,declarations},scan,chapter){
  const {uses,source,computed}=scan
  const input=u.refs(fn.parameters[0]).filter(n=>n!==uses.finish[0].arguments[0])
  const ctx=input.map(r=>r.parent.name.text)
  check(ctx.every(safe),'CTX')
  const config=constant(u,input[0].parent),stage=constant(u,input[1].parent)
  function read(n){
    if(u.bound(n,config))return chapter
    check(dot(n)&&safe(n.name.text),'PATH')
    const parent=read(n.expression)
    check(parent&&typeof parent==='object'&&Object.hasOwn(parent,n.name.text),'PATH')
    return parent[n.name.text]
  }
  // Find the stage by lexical identity and prove that the opposite argument
  // flows through its matching helper parameter into the pinned image port.
  const args=uses.background[0].arguments
  const stageIndex=single([0,1].filter(i=>u.bound(args[i],stage)),'BACKGROUND')
  const background=args[1-stageIndex]
  const backdrop=declarations.get('background')
  const imageId=single(u.refs(declarations.get('image')).filter(id=>
    id.pos>=backdrop.pos&&id.end<=backdrop.end),'BACKGROUND')
  const key=direct(imageId,3).arguments[0]
  const param=backdrop.parameters[1-stageIndex]
  const data=read(background)
  const picture=u.bound(key,param)?data:data===chapter&&dot(key)&&safe(key.name.text)&&
    u.bound(key.expression,param)&&Object.hasOwn(data,key.name.text)&&data[key.name.text]
  check(picture===files[0],'BACKGROUND')
  stageEffects(u,fn,stage)
  for(const call of uses.node)check(literal(call.arguments[0],'div'),'NODE')
  const pieces=uses.position.map((call,i)=>{
    const src=call.arguments[0]
    check(dot(src,'src')&&read(src)===files[[6,1][i]],'PIECE')
    return constant(u,call)
  })
  check(uses.drag.every((c,i)=>u.bound(c.arguments[0],pieces[i])),'DRAG')

  const imgCall=uses.image[0],img=constant(u,imgCall)
  const [choice,klass,alt]=imgCall.arguments
  check(literal(klass,'')&&literal(alt,'')&&ts.isConditionalExpression(choice),'IMAGE')
  const {condition,whenTrue,whenFalse}=choice
  check(dot(condition)&&dot(condition.expression)&&u.bound(condition.expression.expression,config)&&
    ts.isElementAccessExpression(whenTrue)&&zero(whenTrue.argumentExpression)&&
    dot(whenFalse,'src')&&read(condition.expression)===read(whenFalse.expression),'FRAME')
  const frames=read(condition)
  check(!Object.hasOwn(read(condition.expression),'src')&&
    Array.isArray(frames)&&frames.length===4&&files.slice(2,6).every((s,i)=>frames[i]===s)&&
    read(whenTrue.expression)===frames,'FRAME')
  const eq=source.parent,frame=eq.right.right,table=declaration(u,frame.expression)
  check(u.bound(source.expression,img)&&ts.isExpressionStatement(eq.parent)&&
    /^(?:\.\/)?(?:[\w-]+\/)+$/.test(eq.right.left.text)&&
    read(table.initializer)===frames,'FRAME')
  const meter=constant(u,uses.meter[0])
  const lights=computed.filter(c=>c!==frame&&c!==whenTrue)
  check(lights.length===2&&lights.every((c,i)=>dot(c.expression,'children')&&
    u.bound(c.expression.expression,meter)&&ts.isNumericLiteral(c.argumentExpression)&&
    Number(c.argumentExpression.text)===i),'LIGHTS')
  const factory=uses.particles[0]
  check(u.bound(factory.arguments[0],stage),'FX')
  const calls=u.refs(constant(u,factory)).map(id=>{
    check(dot(id.parent)&&id.parent.expression===id,'FX')
    return direct(id.parent,4)
  })
  const fx=methods(calls)
  check(calls.length===3&&fx.length===1,'FX')
  const hint=uses.phrase[0].arguments[2].text
  check(safe(hint),'HINT')
  return {ctx,style:style(declarations.get('position')),sound:methods(uses.audio),fx,hint}
}

// Change exactly the four call sites, preserving each original UTF-16 slice.
// Verify the inverse against the original statement including its terminator.
function rewrite({stmt,u},{uses,source,move}){
  const raw=stmt.getText(u.file),start=stmt.getStart(u.file)
  const text=n=>n.getText(u.file)
  const eq=source.parent,lookup=eq.right.right
  const changes=uses.drag.map(c=>[c.expression,'__maoeBind'])
  changes.push([eq.parent,'__maoeFrame('+[source.expression,lookup.expression,
    lookup.argumentExpression].map(text).join(',')+');'])
  changes.push([move.parent,'__maoeMove('+[move.expression.expression,
    move.arguments[1]].map(text).join(',')+');'])
  let body='',at=0
  const inverse=[]
  for(const [n,next] of changes.sort(([a],[b])=>a.pos-b.pos)){
    const left=n.getStart(u.file)-start,right=n.end-start
    check(left>=at&&right<=raw.length&&raw.slice(left,right)===text(n),'RANGE')
    body+=raw.slice(at,left)
    inverse.push([body.length,next,text(n)])
    body+=next
    at=right
  }
  body+=raw.slice(at)
  let copy=body
  for(const [offset,next,old] of inverse.reverse()){
    check(copy.slice(offset,offset+next.length)===next,'RESTORE')
    copy=copy.slice(0,offset)+old+copy.slice(offset+next.length)
  }
  check(inverse.length===4&&copy===raw,'RESTORE')
  return body
}

// A down sound belongs to the common drag helper. It is independent of
// the two chapter feedback sites and may have its own method name.
function pressSound(u,root,adapter){
  const inAdapter=u.refs(root.parameters[3]).filter(n=>n.pos>=adapter.pos&&n.end<=adapter.end)
  if(!inAdapter.length)return []
  const id=single(inAdapter,'PRESS_AUDIO'),head=id.parent
  check(dot(head)&&head.expression===id&&safe(head.name.text),'PRESS_AUDIO')
  const call=direct(head,0)
  let listener=call.parent
  while(listener&&!ts.isFunctionLike(listener))listener=listener.parent
  check(listener&&ts.isFunctionExpression(listener),'PRESS_AUDIO')
  const site=listener.parent
  check(ts.isCallExpression(site)&&site.arguments.length===2&&site.arguments[1]===listener&&
    literal(site.arguments[0],'pointerdown')&&ts.isIdentifier(site.expression)&&
    site.expression.text==='__maoeLocalGestureListener','PRESS_AUDIO')
  return [head.name.text]
}

// Reuse the entire session adapter from the verified collection wrapper.
// The launcher, both original hint implementations and all other chapters stay out.
function assemble({scope:{data:{original,proofs}}},view,scan,meta){
  const {u,stmt,declarations,sources,ports}=view
  const old=unit(linkCollection(original,proofs))
  const mount=single([...old.file.statements],'MOUNT')
  const adapter=single(mount.body.statements.filter(s=>
    ts.isFunctionDeclaration(s)&&s.name.text==='__maoeBind'),'ADAPTER')
  const pressed=pressSound(old,mount,adapter)
  const names=mount.parameters.map(p=>p.name.getText(old.file))
  check(names.length===8&&ports.every((s,i)=>names[i]===s),'PORT_ORDER')
  for(const k of ['notice','phrase'])names.push(declarations.get(k).name.getText(u.file))
  check([...ports,...names.slice(8)].every(safe),'PORT_NAME')
  names.push('__maoeFrame','__maoeMove')
  check(new Set(names).size===12,'PORT_DISTINCT')
  const drag=declarations.get('drag'),area=declarations.get('area')
  const ordered=[...sources,drag,area].sort((a,b)=>a.pos-b.pos)
  const parts=ordered.map(s=>s===drag?adapter.getText(old.file):
    s===stmt?rewrite(view,scan):s.getText(u.file))
  const wrapper=['function __maoeFinale('+names.join(',')+'){',...parts,
    'return '+stmt.expression.left.getText(u.file),'}'].join('\n')
  const parsed=unit(wrapper)
  const root=single([...parsed.file.statements],'WRAPPER')
  check(ts.isFunctionDeclaration(root)&&root.body.statements.length===10&&
    parts.every((s,i)=>root.body.statements[i].getText(parsed.file)===s),'WRAPPER')
  const expected=[7,3,1,2+pressed.length,1,2,1,1,1,1,1,1]
  check(root.parameters.length===12&&root.parameters.every((d,i)=>
    d.name.getText(parsed.file)===names[i]),'PORT_IDENTITY')
  check(root.parameters.every((d,i)=>parsed.refs(d).length===expected[i]),'PORT_USAGE')
  const bind=root.body.statements[ordered.indexOf(drag)]
  const handler=root.body.statements[ordered.indexOf(stmt)]
  const overlap=root.body.statements[ordered.indexOf(area)]
  const chapterUses=parsed.refs(root.parameters[3]).filter(n=>n.pos>=handler.pos&&n.end<=handler.end)
  check(chapterUses.length===2&&pressSound(parsed,root,bind).join(',')===pressed.join(','),
    'PRESS_AUDIO')
  meta.sound=[...new Set([...meta.sound,...pressed])]
  for(const d of [bind,overlap]){
    const refs=parsed.refs(d)
    check(refs.length===2&&refs.every(n=>n.pos>=handler.pos&&n.end<=handler.end&&
      direct(n,2)),'CALLS')
  }
  for(const [i,arity] of [[10,3],[11,2]])direct(parsed.refs(root.parameters[i])[0],arity)
  restricted(parsed,root,handler,meta)
  return wrapper
}

const denied=new Set([...reserved,'ownerDocument','document','defaultView','contentDocument',
  'contentWindow','parentNode','parentElement','documentElement','getRootNode','baseURI',
  'innerHTML','outerHTML','insertAdjacentHTML','insertAdjacentElement','shadowRoot',
  'getContext','createElement','write','postMessage','location','localStorage','sessionStorage',
  'cookie','opener','importScripts','href','srcset','srcdoc','cssText','addEventListener'])
const methodsAllowed=new Set(['append','appendChild','add','remove','toggle','contains',
  'setProperty','setAttribute','getBoundingClientRect','setPointerCapture','hasPointerCapture',
  'preventDefault','stopPropagation','animate','replace','min','max','floor','random','abs',
  'hypot','sqrt','round','pow'])
function restricted(u,root,handler,{sound,fx}){
  const pulse=single(u.refs(root.parameters[2]),'FX').parent.parent
  let indices=0
  walk(root,n=>{
    check(!ts.isOptionalChain(n)&&!ts.isNewExpression(n)&&!ts.isComputedPropertyName(n)&&
      !ts.isMetaProperty(n)&&!ts.isWithStatement(n)&&!ts.isTaggedTemplateExpression(n)&&
      !ts.isObjectBindingPattern(n)&&!ts.isArrayBindingPattern(n)&&
      ![K.ImportKeyword,K.ThisKeyword,K.SuperKeyword,K.DeleteKeyword].includes(n.kind),'LANGUAGE')
    if(ts.isElementAccessExpression(n)){
      check(n.pos>=handler.pos&&n.end<=handler.end&&
        (zero(n.argumentExpression)||ts.isNumericLiteral(n.argumentExpression)&&
          Number(n.argumentExpression.text)===1),'INDEX')
      indices++
    }
    if(ts.isStringLiteralLike(n))check(!/(?:url|image-set|cross-fade)\s*\(|(?:https?|data|blob|file|javascript):|\/\/|\\\\/i.test(n.text),'URL')
    if(ts.isPropertyAccessExpression(n)){
      const k=n.name.text
      check(!denied.has(k),'MEMBER')
      if(k==='src'&&ts.isAssignmentTarget(n))check(dot(n.expression,'dataset')&&
        (n.pos<handler.pos||n.end>handler.end),'SOURCE')
      if(k==='setAttribute'){
        const arg=direct(n,2).arguments[0]
        check(ts.isStringLiteral(arg)&&['role','tabindex','aria-label'].includes(arg.text.toLowerCase()),'ATTRIBUTE')
      }
    }
    if(ts.isCallExpression(n)){
      const head=n.expression
      check(ts.isIdentifier(head)||dot(head)&&(methodsAllowed.has(head.name.text)||
        dot(head,'querySelector')&&head.pos>=handler.pos&&head.end<=handler.end||
        u.bound(head.expression,root.parameters[3])&&sound.includes(head.name.text)||
        u.bound(head.expression,pulse)&&fx.includes(head.name.text)),'METHOD')
      if(ts.isIdentifier(head)){
        const ds=u.symbol(head)?.declarations
        if(ds?.length)check(ts.isFunctionDeclaration(ds[0])||ts.isParameter(ds[0]),'CALLEE')
      }
    }
    if(!ts.isIdentifier(n)||ts.isIdentifierName(n))return
    const ds=u.symbol(n)?.declarations
    if(!ds?.length){
      check(n.text==='Math'||n.text==='String','AMBIENT')
      return
    }
    check(ds.length===1&&ds[0].pos>=root.pos&&ds[0].end<=root.end,'LEXICAL')
  })
  check(indices===3,'INDEX')
}

export function link(request){
  try{
    check(request&&Object.getPrototypeOf(request)===Object.prototype&&
      Object.keys(request).sort().join(',')==='chapter,local,proof,scope','INPUT')
    const {scope,proof,chapter,local}=request
    const {result,view,scan}=inspectFinale(scope)
    check(result.proof===proof,'PROOF')
    assets(chapter,local)
    const meta=bindings(view,scan,chapter)
    const text=assemble(scope,view,scan,meta)
    return {text,...meta}
  }catch(e){
    if(e instanceof Refusal)throw e
    throw new Refusal('FINALE_LINK_INPUT')
  }
}
