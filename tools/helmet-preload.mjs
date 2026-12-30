// Static proof for one preload edge. No project loader, filesystem host or execution.
import {posix} from 'node:path'
import {fileURLToPath} from 'node:url'
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'

class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal('PRELOAD_'+code)}
function one(items,code){check(items.length===1,code);return items[0]}
const K=ts.SyntaxKind
const isId=n=>!!n&&ts.isIdentifier(n)
const binary=(n,k)=>!!n&&ts.isBinaryExpression(n)&&n.operatorToken.kind===k
const member=(n,key)=>!!n&&ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&n.name.text===key
const call=(n,count)=>!!n&&ts.isCallExpression(n)&&!n.questionDotToken&&n.arguments.length===count
const literal=n=>!!n&&ts.isStringLiteral(n)&&n.getText().slice(1,-1)===n.text
const safe=s=>typeof s==='string'&&/^(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/.test(s)
function relative(caller,node){
  if(!literal(node)||!/^(\.\/|(?:\.\.\/)+)/.test(node.text))return null
  const path=posix.join(posix.dirname(caller),node.text)
  const rel=posix.relative('/'+posix.dirname(caller),'/'+path)
  return safe(path)&&node.text===(rel.startsWith('../')?rel:'./'+rel)?path:null
}
function visit(node,fn){
  fn(node)
  ts.forEachChild(node,n=>{visit(n,fn)})
}
export function unit(text){
  check(typeof text==='string'&&text.length&&!/[\uD800-\uDFFF]/u.test(text),'INPUT')
  check(!/sourceMappingURL/i.test(text),'DYNAMIC')
  try{parse(text,{ecmaVersion:'latest',sourceType:'module',allowHashBang:false})}
  catch{check(false,'SYNTAX')}
  const name='unit.mjs'
  const file=ts.createSourceFile(name,text,ts.ScriptTarget.ESNext,true,ts.ScriptKind.JS)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noEmit:true,noLib:true,noResolve:true,types:[],
    allowJs:true,moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  const ids=new Map()
  visit(file,n=>{
    check(!ts.isWithStatement(n)&&!(ts.isElementAccessExpression(n)&&
      ts.isStringLiteralLike(n.argumentExpression)&&n.argumentExpression.text==='eval'),'DYNAMIC')
    if(!isId(n))return
    check(n.text!=='eval','DYNAMIC')
    const p=n.parent
    if(ts.isExportSpecifier(p)){
      if((p.propertyName??p.name)!==n||p.parent.parent.moduleSpecifier)return
    }else if(ts.isIdentifierName(n)||ts.isMetaProperty(p))return
    if(!ids.has(n.text))ids.set(n.text,[])
    ids.get(n.text).push(n)
  })
  // Resolve value uses, including shorthand and local export names, without
  // conflating property names or unrelated minified locals with the binding.
  function symbol(n){
    const resolve=place=>checker.resolveName(n.text,place,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
    let s=resolve(n)
    for(let p=n.parent;p&&s;p=p.parent){
      if(ts.isParameter(p)&&p.parent.body&&s.declarations?.every(d=>
        d.pos>=p.parent.body.pos&&d.end<=p.parent.body.end))s=resolve(p.parent.parent)
    }
    return s
  }
  function bound(n,d){return isId(n)&&n.text===d.name.text&&symbol(n)?.declarations?.includes(d)}
  function refs(d){return (ids.get(d.name.text)??[]).filter(n=>n!==d.name&&bound(n,d))}
  return {file,symbol,bound,refs}
}
const ordinary=(n,count)=>!!n&&(ts.isFunctionExpression(n)||ts.isArrowFunction(n))&&
  !n.name&&!n.modifiers?.length&&!n.asteriskToken&&n.parameters.length===count&&
  n.parameters.every(p=>isId(p.name)&&!p.initializer&&!p.dotDotDotToken)
function slash(d){
  const f=d.initializer
  if(!isId(d.name)||!ordinary(f,1)||!ts.isFunctionExpression(f)||f.body.statements.length!==1)return
  const s=f.body.statements[0],e=s.expression
  if(ts.isReturnStatement(s)&&binary(e,K.PlusToken)&&literal(e.left)&&e.left.text==='/'&&
    isId(e.right)&&e.right.text===f.parameters[0].name.text)return e.left
}
function dictionary(u,id){
  const ds=isId(id)&&u.symbol(id)?.declarations
  const d=ds?.length===1&&ds[0],v=d?.initializer
  check(v&&ts.isVariableDeclaration(d)&&isId(d.name)&&d.parent.flags&ts.NodeFlags.Const&&
    d.parent.parent.parent===u.file&&(ts.isObjectLiteralExpression(v)&&!v.properties.length||
      call(v,1)&&member(v.expression,'create')&&isId(v.expression.expression)&&
      v.expression.expression.text==='Object'&&!u.symbol(v.expression.expression)&&
      v.arguments[0].kind===K.NullKeyword),'DEDUPE')
  return d
}
// A minified helper may skip preloading when its dependency list is absent or empty.
// Only grant this use to the original first statement and the same two parameters.
function emptyListGuard(u,p,ref){
  const s=p.body.statements[0]
  if(!s||!ts.isIfStatement(s)||s.elseStatement||!binary(s.expression,K.BarBarToken))return false
  const {left,right}=s.expression
  if(!ts.isPrefixUnaryExpression(left)||left.operator!==K.ExclamationToken||
    left.operand!==ref||!binary(right,K.EqualsEqualsEqualsToken))return false
  const length=n=>member(n,'length')&&u.bound(n.expression,p.parameters[1])
  const zero=n=>ts.isNumericLiteral(n)&&n.getText()==='0'
  if(!(length(right.left)&&zero(right.right)||zero(right.left)&&length(right.right)))return false
  const branch=s.thenStatement
  const result=ts.isBlock(branch)?one(branch.statements,'ARRAY_USE'):branch
  return ts.isReturnStatement(result)&&call(result.expression,0)&&
    u.bound(result.expression.expression,p.parameters[0])
}
function callback(u,fref,p){
  const invoke=fref.parent,assign=invoke.parent,comma=assign.parent,gate=comma.parent
  check(call(invoke,1)&&invoke.expression===fref&&binary(assign,K.EqualsToken)&&assign.right===invoke&&
    binary(comma,K.CommaToken)&&comma.left===assign&&ts.isIfStatement(gate)&&gate.expression===comma&&
    !gate.elseStatement&&ts.isBlock(gate.parent)&&gate.parent.statements[0]===gate,'MAP')
  const stop=gate.thenStatement
  const ret=ts.isBlock(stop)?one(stop.statements,'DEDUPE'):stop
  check(ts.isReturnStatement(ret)&&!ret.expression,'DEDUPE')
  const cb=gate.parent.parent,map=cb.parent
  check(ordinary(cb,1)&&call(map,1)&&map.arguments[0]===cb&&member(map.expression,'map')&&
    u.bound(map.expression.expression,p.parameters[1]),'MAP')
  let scope=map.parent
  while(scope&&!ts.isFunctionLike(scope))scope=scope.parent
  check(scope===p,'MAP')
  for(const ref of u.refs(p.parameters[1])){
    if(ref===map.expression.expression||emptyListGuard(u,p,ref))continue
    const use=ref.parent
    check((binary(use,K.AmpersandAmpersandToken)&&use.left===ref)||
      (ts.isConditionalExpression(use)&&use.condition===ref)||
      (member(use,'length')&&use.expression===ref&&!ts.isAssignmentTarget(use)),'ARRAY_USE')
  }
  const x=cb.parameters[0],same=n=>u.bound(n,x)
  check(same(assign.left)&&same(invoke.arguments[0])&&binary(comma.right,K.InKeyword)&&
    same(comma.right.left),'MAP')
  const seen=dictionary(u,comma.right.right)
  const mark=gate.parent.statements[1]?.expression
  check(binary(mark,K.EqualsToken)&&ts.isElementAccessExpression(mark.left)&&
    u.bound(mark.left.expression,seen)&&same(mark.left.argumentExpression)&&
    (mark.right.kind===K.TrueKeyword||ts.isPrefixUnaryExpression(mark.right)&&
      mark.right.operator===K.ExclamationToken&&mark.right.operand.getText()==='0'),'DEDUPE')
  const links=[]
  visit(gate.parent,n=>{
    if(binary(n,K.EqualsToken)&&member(n.left,'href')&&same(n.right))links.push(n)
  })
  const href=one(links,'LINK')
  let top=href
  while(binary(top.parent,K.CommaToken)||ts.isParenthesizedExpression(top.parent))top=top.parent
  check((ts.isExpressionStatement(top.parent)||ts.isIfStatement(top.parent))&&
    top.parent.expression===top&&top.parent.parent===gate.parent,'LINK')
  const obj=href.left.expression
  const d=isId(obj)&&one(u.symbol(obj)?.declarations??[],'LINK')
  const v=d?.initializer
  check(v&&ts.isVariableDeclaration(d)&&isId(d.name)&&d.parent.parent.parent===gate.parent&&
    d.end<href.getStart()&&call(v,1)&&member(v.expression,'createElement')&&
    isId(v.expression.expression)&&v.expression.expression.text==='document'&&!u.symbol(v.expression.expression)&&
    literal(v.arguments[0])&&v.arguments[0].text==='link','LINK')
  // Only one direct URL write is covered by this proof. Do not infer what
  // computed members or methods that can also update the URL would do.
  for(const ref of u.refs(d)){
    const use=ref.parent
    if(ref===obj||use.expression!==ref)continue
    check(!ts.isElementAccessExpression(use),'LINK')
    if(ts.isPropertyAccessExpression(use)){
      check(!['setAttribute','setAttributeNS','removeAttribute','removeAttributeNS',
        'attributes','outerHTML'].includes(use.name.text),'LINK')
      if(use.name.text==='href')check(!ts.isAssignmentTarget(use)&&!ts.isDeleteExpression(use.parent),'LINK')
    }
  }
  for(const ref of [...u.refs(x),...u.refs(d),...u.refs(p.parameters[1])]){
    if(ref===assign.left)continue
    check(!ts.isAssignmentTarget(ref),'WRITE')
  }
}
function library(source){
  const u=unit(source),matches=[]
  for(const s of u.file.statements){
    if(!ts.isVariableStatement(s)||s.modifiers?.length||!(s.declarationList.flags&ts.NodeFlags.Const))continue
    for(const f of s.declarationList.declarations){
      const token=slash(f)
      if(token)matches.push({f,token})
    }
  }
  const {f,token}=one(matches,'PREFIX')
  const use=one(u.refs(f),'PREFIX_USE')
  let p=use.parent
  while(p&&p.parent!==f.parent)p=p.parent
  check(p&&ts.isVariableDeclaration(p)&&isId(p.name)&&ordinary(p.initializer,3)&&
    ts.isFunctionExpression(p.initializer),'HELPER')
  callback(u,use,p.initializer)
  const spec=one(u.refs(p),'EXPORT').parent
  check(ts.isExportSpecifier(spec)&&!spec.parent.parent.moduleSpecifier&&isId(spec.name)&&
    spec.name.text!=='default','EXPORT')
  return {name:spec.name.text,offset:Buffer.byteLength(source.slice(0,token.getStart()+1)),u}
}
function checkImports(u,path,owner,name,allowedDynamic=null){
  visit(u.file,n=>{
    if(n.kind===K.ImportKeyword)check(n.parent===allowedDynamic||ts.isMetaProperty(n.parent),'DYNAMIC')
  })
  for(const s of u.file.statements){
    if(ts.isExportDeclaration(s))check(!s.moduleSpecifier,'REEXPORT')
    if(!ts.isImportDeclaration(s))continue
    check(path!==owner&&relative(path,s.moduleSpecifier)===owner&&!s.attributes,'IMPORT')
    const group=s.importClause?.namedBindings
    if(!group)continue
    check(ts.isNamedImports(group),'IMPORT')
    if(!allowedDynamic)check(!group.elements.some(e=>(e.propertyName??e.name).text===name),'SHARED')
  }
}
function callerEdge(entry,caller,owner,targets,name){
  const u=unit(entry),aliases=[]
  for(const s of u.file.statements){
    if(!(ts.isImportDeclaration(s)||ts.isExportDeclaration(s))||relative(caller,s.moduleSpecifier)!==owner)continue
    check(ts.isImportDeclaration(s)&&!s.attributes,'IMPORT')
    const group=s.importClause?.namedBindings
    if(!group)continue
    check(ts.isNamedImports(group),'IMPORT')
    for(const spec of group.elements){
      if((spec.propertyName??spec.name).text===name)aliases.push(spec)
    }
  }
  const ref=one(u.refs(one(aliases,'IMPORT')),'CALL'),q=ref.parent
  check(call(q,2)&&q.expression===ref,'CALL')
  const [factory,list]=q.arguments
  check(ordinary(factory,0)&&ts.isArrowFunction(factory)&&call(factory.body,1)&&
    factory.body.expression.kind===K.ImportKeyword&&relative(caller,factory.body.arguments[0])===targets[0],'FACTORY')
  check(ts.isArrayLiteralExpression(list)&&list.elements.length===3&&list.elements.every((n,i)=>
    literal(n)&&n.text===targets[i]),'TARGETS')
  checkImports(u,caller,owner,name,factory.body)
}
export function analyze(input){
  check(input&&typeof input==='object'&&Object.keys(input).sort().join(',')==='caller,entry,owner,panel,source,targets','INPUT')
  const {owner,caller,targets,source,entry,panel}=input
  check(Array.isArray(targets)&&targets.length===3&&targets[1]===owner&&new Set([caller,...targets]).size===4&&
    [caller,...targets].every((s,i)=>safe(s)&&s.endsWith(i===3?'.css':'.js')),'PATH')
  const {name,offset,u}=library(source)
  checkImports(u,owner,owner,name)
  callerEdge(entry,caller,owner,targets,name)
  checkImports(unit(panel),targets[0],owner,name)
  return {offset}
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
  try{
    const parts=[]
    let size=0
    for await(const part of process.stdin){
      size+=part.length
      check(size<=8_000_000,'LIMIT')
      parts.push(part)
    }
    const text=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(parts))
    process.stdout.write(JSON.stringify(analyze(JSON.parse(text)))+'\n')
  }catch(error){
    const code=error instanceof Refusal?error.message:'PRELOAD_INPUT'
    process.stdout.write(JSON.stringify({code})+'\n')
    process.exitCode=2
  }
}
