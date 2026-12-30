// One in-memory desktop adjustment. A depth edit also requires the exact
// picking plane. No filesystem lookup, project import or execution.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'

const digest=s=>createHash('sha256').update(s,'utf8').digest('hex')
const keys=['sceneSha256','groupSha256','positionSha256','returnSha256']
const decorKeys=['fogSha256','loopSha256','retainSha256']
const check=(ok,code)=>{if(!ok)throw Error('PLANE_'+code)}
const one=(list,code)=>{check(list.length===1,code);return list[0]}
const prop=(n,key)=>ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&n.name.text===key
function scan(root,predicate){
  const result=[]
  function visit(n){
    if(predicate(n))result.push(n)
    ts.forEachChild(n,visit)
  }
  visit(root)
  return result
}
function owner(n){
  for(let p=n.parent;p;p=p.parent)if(ts.isFunctionLike(p))return p
}
function alias(id){
  let node=id
  while(ts.isParenthesizedExpression(node.parent)||ts.isAsExpression(node.parent)||
        ts.isNonNullExpression(node.parent)||ts.isTypeAssertionExpression(node.parent))
    node=node.parent
  const p=node.parent
  return ts.isVariableDeclaration(p)&&p.initializer===node||
    ts.isBinaryExpression(p)&&p.right===node&&ts.isAssignmentOperator(p.operatorToken.kind)
}
function literal(n){
  if(ts.isNumericLiteral(n))return Number(n.text)
  if(ts.isPrefixUnaryExpression(n)&&n.operator===ts.SyntaxKind.MinusToken&&
     ts.isNumericLiteral(n.operand))return -Number(n.operand.text)
  return NaN
}
function scope(source,depth){
  const name='surface.ts'
  const file=ts.createSourceFile(name,source,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(file.parseDiagnostics.length===0,'SYNTAX')
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,noEmit:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  const flags=ts.SymbolFlags.Value|(depth?ts.SymbolFlags.Alias:0)
  const resolve=(n,at=n)=>ts.isIdentifier(n)?
    checker.resolveName(n.text,at,flags,false)?.declarations:undefined
  const bound=(n,d)=>ts.isIdentifier(n)&&n.text===d.name.text&&
    resolve(n)?.length===1&&resolve(n)[0]===d
  const uses=d=>scan(file,n=>ts.isIdentifier(n)&&n!==d.name&&
    !ts.isIdentifierName(n)&&bound(n,d))
  return {file,resolve,bound,uses}
}

function directConst(stmt,body){
  check(ts.isVariableStatement(stmt)&&stmt.parent===body&&!stmt.modifiers?.length&&
    (stmt.declarationList.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const,'CONST')
  const d=one(stmt.declarationList.declarations,'CONST')
  check(ts.isIdentifier(d.name)&&d.initializer,'CONST')
  return d
}
function immutableAccess(id){
  for(let n=id;;n=n.parent){
    const p=n.parent
    check(!ts.isAssignmentTarget(n)&&!ts.isDeleteExpression(p)&&
      !(ts.isElementAccessExpression(p)&&p.expression===n),'WRITE')
    if(!(ts.isPropertyAccessExpression(p)&&p.expression===n)&&
       !ts.isParenthesizedExpression(p)&&!ts.isAsExpression(p)&&
       !ts.isNonNullExpression(p)&&!ts.isTypeAssertionExpression(p))break
  }
}
function verifyDepth({resolve,bound,uses},stmt,group,pick,miss,vector,terms){
  const ns=one(resolve(group.initializer.expression.expression)??[],'NAMESPACE')
  const construct=(n,name,count)=>{
    check(ts.isNewExpression(n)&&prop(n.expression,name)&&bound(n.expression.expression,ns)&&
      !n.typeArguments&&n.arguments?.length===count,'CONSTRUCTOR')
    return n.arguments
  }
  const plane=directConst(stmt,pick.body)
  const [normal,offset]=construct(plane.initializer,'Plane',2)
  check(construct(normal,'Vector3',3).every((n,i)=>literal(n)===(i===2?1:0))&&
    ts.isPrefixUnaryExpression(offset)&&offset.operator===ts.SyntaxKind.MinusToken&&
    prop(offset.operand,'z')&&prop(offset.operand.expression,'position')&&
    bound(offset.operand.expression.expression,group),'DEPTH')
  const hitStmt=vector.parent.parent
  check(directConst(hitStmt,pick.body)===vector,'VECTOR')
  construct(vector.initializer,'Vector3',0)
  const branch=ts.isBlock(miss.parent)?miss.parent:miss
  const guard=branch.parent
  check((branch===miss||branch.statements.length===1)&&ts.isIfStatement(guard)&&
    guard.parent===pick.body&&guard.thenStatement===branch&&!guard.elseStatement&&
    stmt.end<=guard.pos&&hitStmt.end<=guard.pos&&
    ts.isPrefixUnaryExpression(guard.expression)&&
    guard.expression.operator===ts.SyntaxKind.ExclamationToken,'INTERSECTION')
  const call=guard.expression.operand
  check(ts.isCallExpression(call)&&!call.questionDotToken&&!call.typeArguments&&
    prop(call.expression,'intersectPlane')&&prop(call.expression.expression,'ray')&&
    call.arguments.length===2&&bound(call.arguments[0],plane)&&
    bound(call.arguments[1],vector),'INTERSECTION')
  // Neither the plane nor the output vector may escape or be replaced between
  // construction, intersection and the two returned coordinates.
  const expected=new Set([call.arguments[1],...terms.map(t=>t.left.expression)])
  const refs=uses(vector)
  check(one(uses(plane),'PLANE_USE')===call.arguments[0]&&refs.length===3&&
    refs.every(id=>expected.has(id)),'VECTOR_USE')
  const id=call.expression.expression.expression
  const ray=one(resolve(id)??[],'RAY')
  check(ray!==group&&ray!==ns&&ts.isVariableDeclaration(ray)&&bound(id,ray)&&owner(ray)&&
    ray.initializer&&ts.isVariableStatement(ray.parent.parent)&&
    (ray.parent.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const&&
    (owner(ray)!==pick||(ray.end<=guard.pos&&!resolve(id,pick.parent))),'RAY')
  for(const d of [ns,group,ray])for(const use of uses(d)){
    const access=use.parent
    // Existing rotations and child animation are independent of the group's
    // position. The original transform guard still applies to every group use.
    if(d===group){
      if(ts.isPropertyAccessExpression(access)&&!prop(access,'position'))continue
      // A cast or wrapper must not hide a second position.set or scale call
      // from the direct transform checks.
      check(!ts.isParenthesizedExpression(access)&&!ts.isAsExpression(access)&&
        !ts.isNonNullExpression(access)&&!ts.isTypeAssertionExpression(access)&&
        !ts.isSatisfiesExpression(access),'WRITE')
    }
    immutableAccess(use)
    if(d===ray){
      check(ts.isPropertyAccessExpression(access)&&access.expression===use&&
        !access.questionDotToken&&!alias(access),'RAY_USE')
      if(prop(access,'ray'))check(ts.isPropertyAccessExpression(access.parent)&&
        access.parent.expression===access,'RAY_USE')
    }
  }
}

// Use declaration identity both at the original construction and at the
// insertion site. A matching spelling in a nested block is not sufficient.
function localConst(ctx,id,block,before){
  const d=one(ctx.resolve(id)??[],'LOCAL')
  check(ts.isVariableDeclaration(d)&&ts.isIdentifier(d.name)&&d.initializer&&
    ts.isVariableStatement(d.parent.parent)&&d.parent.parent.parent===block&&
    (d.parent.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const&&
    d.end<=before.pos&&ctx.bound(id,d),'LOCAL')
  return d
}
function memberCall(n,key,ctx,receiver){
  return ts.isCallExpression(n)&&!n.questionDotToken&&prop(n.expression,key)&&
    ctx.bound(n.expression.expression,receiver)&&!n.arguments.some(ts.isSpreadElement)
}
function retainHelper(ctx,stmt,factory){
  check(stmt.parent===factory.body,'RETAIN')
  const d=ts.isFunctionDeclaration(stmt)?stmt:directConst(stmt,factory.body)
  const fn=d===stmt?d:d.initializer
  check((ts.isFunctionDeclaration(fn)||ts.isArrowFunction(fn)||ts.isFunctionExpression(fn))&&
    d.name&&ts.isIdentifier(d.name)&&!fn.modifiers?.length&&!fn.asteriskToken&&
    fn.body&&ts.isBlock(fn.body)&&fn.body.statements.length===2&&
    ctx.bound(d.name,d)&&!ctx.uses(d).some(ts.isAssignmentTarget),'RETAIN')
  const item=one(fn.parameters,'RETAIN')
  const [push,output]=fn.body.statements
  check(ts.isIdentifier(item.name)&&!item.dotDotDotToken&&!item.initializer&&
    ts.isExpressionStatement(push)&&ts.isCallExpression(push.expression)&&
    prop(push.expression.expression,'push')&&ts.isReturnStatement(output)&&
    output.expression&&ctx.bound(output.expression,item),'RETAIN')
  const list=localConst(ctx,push.expression.expression.expression,factory.body,stmt)
  check(ts.isArrayLiteralExpression(list.initializer)&&!list.initializer.elements.length&&
    memberCall(push.expression,'push',ctx,list)&&push.expression.arguments.length===1&&
    ctx.bound(push.expression.arguments[0],item),'RETAIN')
  for(const use of ctx.uses(list)){
    const p=use.parent
    check(!ts.isAssignmentTarget(use)&&!alias(use)&&
      !(ts.isElementAccessExpression(p)&&p.expression===use),'RETAIN')
    if(prop(p,'push')&&p.expression===use)immutableAccess(use)
  }
  return d
}
function threeIterations(ctx,loop){
  check(ts.isForStatement(loop)&&ts.isBlock(loop.statement)&&loop.initializer&&
    ts.isVariableDeclarationList(loop.initializer)&&
    (loop.initializer.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Let,'LOOP')
  const index=one(loop.initializer.declarations,'LOOP')
  const {condition:test,incrementor:step}=loop
  check(ts.isIdentifier(index.name)&&index.initializer&&literal(index.initializer)===0&&
    test&&ts.isBinaryExpression(test)&&ctx.bound(test.left,index)&&
    ((test.operatorToken.kind===ts.SyntaxKind.LessThanToken&&literal(test.right)===3)||
     (test.operatorToken.kind===ts.SyntaxKind.LessThanEqualsToken&&literal(test.right)===2))&&
    step&&(((ts.isPostfixUnaryExpression(step)||ts.isPrefixUnaryExpression(step))&&
      step.operator===ts.SyntaxKind.PlusPlusToken&&ctx.bound(step.operand,index))||
      (ts.isBinaryExpression(step)&&step.operatorToken.kind===ts.SyntaxKind.PlusEqualsToken&&
       ctx.bound(step.left,index)&&literal(step.right)===1)),'LOOP')
  check(!ctx.uses(index).some(id=>id.parent!==step&&ts.isAssignmentTarget(id))&&
    !scan(loop.statement,n=>(ts.isBreakStatement(n)||ts.isContinueStatement(n)||
      ts.isThrowStatement(n)||ts.isReturnStatement(n))&&owner(n)===owner(loop)).length,'LOOP')
}

function decorEdits(ctx,knob,fog,loop,helper){
  const {file,bound,resolve,uses}=ctx
  const factory=owner(loop),block=factory?.body
  check(block&&ts.isBlock(block)&&block===loop.parent&&fog.parent===block&&
    !factory.asteriskToken&&!factory.modifiers?.some(m=>m.kind===ts.SyntaxKind.AsyncKeyword)&&
    factory.parameters.length&&ts.isIdentifier(factory.parameters[0].name)&&
    !factory.parameters[0].dotDotDotToken,'DECOR_SCOPE')
  const ns=factory.parameters[0]
  check(bound(knob.initializer.expression.expression,ns)&&
    !scan(file,n=>(ts.isIdentifier(n)||ts.isStringLiteralLike(n))&&
      ['globalThis','MAOEPlumage'].includes(n.text)).length,'DECOR_SCOPE')
  const ctor=(n,type)=>ts.isNewExpression(n)&&prop(n.expression,type)&&
    bound(n.expression.expression,ns)&&!n.arguments?.some(ts.isSpreadElement)
  const sceneInit=one(scan(block,n=>ctor(n,'Scene')),'SCENE')
  check(!sceneInit.arguments?.length&&ts.isVariableDeclaration(sceneInit.parent)&&
    sceneInit.parent.initializer===sceneInit,'SCENE')
  const scene=directConst(sceneInit.parent.parent.parent,block)
  const assign=fog.expression
  check(ts.isExpressionStatement(fog)&&scene.end<=fog.pos&&ts.isBinaryExpression(assign)&&
    assign.operatorToken.kind===ts.SyntaxKind.EqualsToken&&prop(assign.left,'fog')&&
    bound(assign.left.expression,scene),'FOG')
  const fogValue=ts.isIdentifier(assign.right)?localConst(ctx,assign.right,block,fog):null
  const initial=fogValue?fogValue.initializer:assign.right
  check(ctor(initial,'Fog')||ctor(initial,'FogExp2'),'FOG')
  if(fogValue)for(const id of uses(fogValue))immutableAccess(id)
  for(const id of uses(scene)){
    if(id===assign.left.expression)continue
    const p=id.parent
    check(!ts.isAssignmentTarget(id)&&!alias(id)&&
      ((ts.isPropertyAccessExpression(p)&&p.expression===id&&!p.questionDotToken)||
       (ts.isCallExpression(p)&&prop(p.expression,'render')&&p.arguments[0]===id)),
      'SCENE_USE')
    if(prop(p,'background')||prop(p,'fog')){
      check(!alias(p),'FOG')
      immutableAccess(id)
    }
  }
  threeIterations(ctx,loop)
  const retain=retainHelper(ctx,helper,factory)
  const body=loop.statement
  const add=one(scan(body,n=>memberCall(n,'add',ctx,scene)),'ATTACH')
  const site=add.parent
  check(ts.isExpressionStatement(site)&&site.parent===body&&scene.end<=loop.pos,'ATTACH')
  const group=localConst(ctx,one(add.arguments,'ATTACH'),body,site)
  check(group!==knob&&ctor(group.initializer,'Group')&&!group.initializer.arguments?.length,
    'BODY_GROUP')
  const meshes=[],attachments=new Set([add])
  for(const id of uses(group)){
    const p=id.parent
    check(!alias(id)&&!ts.isAssignmentTarget(id)&&
      !(ts.isElementAccessExpression(p)&&p.expression===id),'BODY_GROUP')
    if(!ts.isPropertyAccessExpression(p)||p.expression!==id)continue
    check(!['remove','removeFromParent','clear','attach','children'].includes(p.name.text),
      'BODY_GROUP')
    if(p.name.text!=='add')continue
    const call=p.parent
    check(group.end<=call.pos&&memberCall(call,'add',ctx,group)&&ts.isExpressionStatement(call.parent)&&
      call.parent.parent===body&&call.end<=site.pos&&call.arguments.length>0,'CHILDREN')
    attachments.add(call)
    for(const arg of call.arguments)meshes.push(localConst(ctx,arg,body,call.parent))
  }
  check(meshes.length===2&&meshes[0]!==meshes[1],'CHILDREN')
  // Do not mistake an earlier attachment for the final parent, or a replaced
  // mesh geometry for the shared primitive identified at construction time.
  for(const entity of [group,...meshes])for(const use of uses(entity)){
    const p=use.parent
    if(ts.isCallExpression(p)&&ts.isPropertyAccessExpression(p.expression)&&
       ['add','attach','remove'].includes(p.expression.name.text))check(attachments.has(p),'CHILDREN')
    if(prop(p,'parent')||prop(p,'geometry'))immutableAccess(use)
    check(!prop(p,'removeFromParent'),'CHILDREN')
  }
  function shape(mesh){
    const init=mesh.initializer
    check(ctor(init,'Mesh')&&init.arguments?.length===2,'MESH')
    const shared=localConst(ctx,init.arguments[0],block,loop)
    const keep=shared.initializer
    check(ts.isCallExpression(keep)&&!keep.questionDotToken&&bound(keep.expression,retain)&&
      (ts.isFunctionDeclaration(helper)||helper.end<=shared.pos),'GEOMETRY')
    const geometry=one(keep.arguments,'GEOMETRY')
    const sphere=ctor(geometry,'SphereGeometry')
    const dimensions=sphere?[0.52,20,16]:[0.13,0.3,10]
    check((sphere||ctor(geometry,'ConeGeometry'))&&geometry.arguments?.length===3&&
      dimensions.every((v,i)=>literal(geometry.arguments[i])===v),'GEOMETRY')
    return sphere
  }
  const sphere=one(meshes.filter(shape),'SPHERE')
  const names=[ns,sphere,retain].map(d=>{
    check(one(resolve(d.name,site)??[],'SCOPE')===d,'SCOPE')
    return d.name.getText(file)
  })
  const s=scene.name.getText(file),start=site.getStart(file)
  return [
    [fog.end,fog.end,';'+s+'.background='+s+'.fog.color;'],
    [start,start,';globalThis.MAOEPlumage('+names.join(',')+');'],
  ]
}

export function fitPlane(source,rule){
  const depth=!!rule&&Object.hasOwn(rule,'depthSha256')
  const decor=!!rule&&Object.hasOwn(rule,'decor')
  const hashes=depth?[...keys,'depthSha256']:keys
  const fields=[...hashes,'center','scale','down',...(depth?['forward']:[]),...(decor?['decor']:[])]
  check(typeof source==='string'&&source.isWellFormed()&&Buffer.byteLength(source)<=8000000&&
    !!rule&&Object.getPrototypeOf(rule)===Object.prototype&&Object.keys(rule).length===fields.length&&
    fields.every(k=>Object.hasOwn(rule,k))&&
    hashes.every(k=>typeof rule[k]==='string'&&/^[a-f0-9]{64}$/.test(rule[k]))&&
    new Set(hashes.map(k=>rule[k])).size===hashes.length&&digest(source)===rule.sceneSha256,'PIN')
  const pins=new Map(hashes.slice(1).map(k=>[rule[k],[]]))
  if(decor){
    const extra=rule.decor
    check(depth&&extra&&Object.getPrototypeOf(extra)===Object.prototype&&
      Object.keys(extra).length===decorKeys.length&&decorKeys.every(k=>Object.hasOwn(extra,k)&&
        typeof extra[k]==='string'&&/^[a-f0-9]{64}$/.test(extra[k])),'DECOR_PIN')
    for(const key of decorKeys){
      check(extra[key]!==rule.sceneSha256&&!pins.has(extra[key]),'DECOR_PIN')
      pins.set(extra[key],[])
    }
  }
  const {center,scale,down}=rule
  check(Array.isArray(center)&&center.length===3&&
    [0,1,2].every(i=>Number.isFinite(center[i])&&Math.abs(center[i])<=1000000)&&
    Number.isFinite(scale)&&scale>0&&scale<=1&&Number.isFinite(down)&&
    down>=(depth?-1000000:0)&&
    down<=1000000&&Number.isFinite(center[1]-down),'RANGE')
  if(depth)check(Number.isFinite(rule.forward)&&rule.forward>0&&rule.forward<=1000000&&
    Math.abs(center[1]-down)<=1000000&&Math.abs(center[2]+rule.forward)<=1000000&&
    center[2]+rule.forward>center[2],'RANGE')
  const context=scope(source,depth)
  const {file,resolve,bound,uses}=context
  scan(file,n=>{
    if(ts.isVariableStatement(n)||ts.isExpressionStatement(n)||ts.isReturnStatement(n)||
       (decor&&(ts.isForStatement(n)||ts.isFunctionDeclaration(n))))
      pins.get(digest(n.getText(file)))?.push(n)
    return false
  })
  const [declaration,position,result,plane,fog,loop,helper]=
    [...pins.values()].map(list=>one(list,'STATEMENT'))
  check(ts.isVariableStatement(declaration)&&!declaration.modifiers?.length&&
    (declaration.declarationList.flags&ts.NodeFlags.Const)!==0&&
    ts.isBlock(declaration.parent)&&owner(declaration)?.body===declaration.parent&&
    ts.isExpressionStatement(position)&&position.parent===declaration.parent&&
    position.pos>=declaration.end&&ts.isReturnStatement(result),'SCOPE')
  const group=one(declaration.declarationList.declarations,'GROUP'),g=group.initializer
  check(ts.isIdentifier(group.name)&&bound(group.name,group)&&g&&ts.isNewExpression(g)&&
    prop(g.expression,'Group')&&ts.isIdentifier(g.expression.expression)&&
    g.arguments?.length===0,'GROUP')
  const set=position.expression
  check(ts.isCallExpression(set)&&!set.questionDotToken&&prop(set.expression,'set')&&
    prop(set.expression.expression,'position')&&bound(set.expression.expression.expression,group)&&
    set.arguments.length===3&&center.every((v,i)=>v===literal(set.arguments[i])),'CENTER')
  for(const id of uses(group)){
    const p=id.parent
    check(!alias(id)&&!ts.isAssignmentTarget(id)&&
      !(ts.isElementAccessExpression(p)&&p.expression===id),'WRITE')
    if(!ts.isPropertyAccessExpression(p)||p.expression!==id)continue
    check(!p.questionDotToken&&p.name.text!=='scale'&&p.name.text!=='matrix'&&
      !['applyMatrix4','applyMatrix','translateX','translateY','translateZ'].includes(p.name.text),
      'WRITE')
    if(p.name.text!=='position'||p===set.expression.expression)continue
    const q=p.parent
    check(ts.isPropertyAccessExpression(q)&&q.expression===p&&!q.questionDotToken&&
      ['x','y','z'].includes(q.name.text)&&!ts.isAssignmentTarget(q),'WRITE')
  }
  const pick=owner(result)
  check(pick&&ts.isFunctionDeclaration(pick)&&pick.name&&pick.parent===declaration.parent&&
    !pick.modifiers?.length&&!pick.asteriskToken&&pick.parameters.length===2&&
    pick.parameters.every(p=>ts.isIdentifier(p.name)&&!p.initializer&&!p.dotDotDotToken)&&
    pick.body===result.parent&&pick.body.statements.at(-1)===result,'FUNCTION')
  const calls=uses(pick)
  check(calls.length===2&&calls.every(id=>{
    const c=id.parent
    return ts.isCallExpression(c)&&!c.questionDotToken&&c.expression===id&&
      c.arguments.length===2&&!c.arguments.some(ts.isSpreadElement)&&owner(c)!==pick
  }),'CALLS')
  const returns=scan(pick.body,n=>ts.isReturnStatement(n)&&owner(n)===pick)
  check(returns.length===2&&returns[0].expression?.kind===ts.SyntaxKind.NullKeyword&&
    returns[1]===result&&result.expression&&ts.isObjectLiteralExpression(result.expression)&&
    result.expression.properties.length===2,'RETURN')
  const terms=[]
  let vector
  for(const axis of ['x','y']){
    const field=one(result.expression.properties.filter(p=>ts.isPropertyAssignment(p)&&
      ts.isIdentifier(p.name)&&p.name.text===axis),'AXIS')
    const term=field.initializer
    check(ts.isBinaryExpression(term)&&term.operatorToken.kind===ts.SyntaxKind.MinusToken&&
      prop(term.left,axis)&&ts.isIdentifier(term.left.expression)&&prop(term.right,axis)&&
      prop(term.right.expression,'position')&&bound(term.right.expression.expression,group),'AXIS')
    const local=one(resolve(term.left.expression)??[],'VECTOR')
    check(ts.isVariableDeclaration(local)&&ts.isIdentifier(local.name)&&
      !!local.initializer&&owner(local)===pick&&local.end<result.pos&&
      (!vector||vector===local),'VECTOR')
    vector=local
    terms.push(term)
  }
  for(const id of uses(vector)){
    const p=id.parent
    check(!alias(id)&&!ts.isAssignmentTarget(id)&&
      !(ts.isElementAccessExpression(p)&&p.expression===id)&&
      !(ts.isPropertyAccessExpression(p)&&p.expression===id&&ts.isAssignmentTarget(p)),'VECTOR')
  }
  if(depth)verifyDepth(context,plane,group,pick,returns[0],vector,terms)
  // A verified plane reads the group's Z directly. Leave its source intact.
  const at=n=>n.getStart(file)
  const [,y,z]=set.arguments
  const edits=[
    [at(y),y.end,String(center[1]-down)],
    ...(depth?[[at(z),z.end,String(center[2]+rule.forward)]]:[]),
    [position.end,position.end,';'+group.name.getText(file)+'.scale.setScalar('+scale+');'],
    ...terms.map(t=>[at(t),t.end,'('+t.getText(file)+')/'+scale]),
    ...(decor?decorEdits(context,group,fog,loop,helper):[]),
  ].sort((a,b)=>a[0]-b[0])
  let out='',end=0
  const reverse=[]
  for(const [l,r,value] of edits){
    check(end<=l&&l<=r&&r<=source.length,'RANGE')
    out+=source.slice(end,l)
    reverse.push([out.length,value.length,source.slice(l,r)])
    out+=value
    end=r
  }
  out+=source.slice(end)
  let restored=out
  for(const [l,length,old] of reverse.reverse())
    restored=restored.slice(0,l)+old+restored.slice(l+length)
  check(restored===source,'RESTORE')
  if(decor)scope(out,true)
  return out
}
