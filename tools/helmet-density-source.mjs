// Input is the audited height envelope, not a file path. Bind the seven
// original TypeScript spans in memory without executing caller or world.
import {createHash} from 'node:crypto'
import {posix} from 'node:path'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {partition} from './helmet-dual-graph.mjs'

const K=ts.SyntaxKind
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const digest=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s)
class Refusal extends Error {}
function check(ok,reason){if(!ok)throw new Refusal(reason)}
function one(items,code){check(items.length===1,code);return items[0]}
const id=n=>!!n&&ts.isIdentifier(n)
const dot=n=>!!n&&ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)&&id(n.name)
const numeric=n=>!!n&&ts.isNumericLiteral(n)&&Number.isFinite(Number(n.text))
const positive=n=>numeric(n)&&Number(n.text)>0
const has=(n,kind)=>n.modifiers?.some(m=>m.kind===kind)
const reserved=new Set([...Object.getOwnPropertyNames(Object.prototype),
  'prototype','caller','callee','arguments','call','bind','apply','Function',
  'then','__esModule','default','eval','Math','globalThis','process','require',
  'module','exports','this','window','undefined','Infinity','NaN'])
function key(n){
  check(id(n)&&n.getText()===n.text&&/^[A-Za-z_$][\w$]{0,63}$/.test(n.text)&&
    !reserved.has(n.text)&&!n.text.startsWith('__maoe'),'NAME')
  return n.text
}

function file(name,text){
  const source=ts.createSourceFile(name,text,ts.ScriptTarget.ESNext,true)
  check(!source.parseDiagnostics.length,'SYNTAX')
  return source
}
function resolver(source){
  const name=source.fileName
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,noEmit:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:x=>x,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?source:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!source.bindDiagnostics.length,'SYNTAX')
  return n=>{
    check(id(n),'BINDING')
    const s=checker.resolveName(n.text,n,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
    return one(s?.declarations??[],'BINDING')
  }
}

function visit(source,fn){
  function scan(n){
    fn(n)
    ts.forEachChild(n,scan)
  }
  scan(source)
}
function pin(node){
  const source=node.getSourceFile()
  return sha(source.text.slice(node.getStart(source),node.end))
}
const add=n=>ts.isBinaryExpression(n)&&n.operatorToken.kind===K.PlusToken
function sum(n,eye,resolve){
  check(add(n)&&id(n.left)&&resolve(n.left)===eye&&positive(n.right),'OFFSET')
  const value=Number(eye.initializer.text)+Number(n.right.text)
  check(Number.isFinite(value)&&value>Number(eye.initializer.text),'OFFSET')
  return value
}
function downward(args){
  const [,,,x,y,z]=args
  return numeric(x)&&Number(x.text)===0&&y&&ts.isPrefixUnaryExpression(y)&&
    y.operator===K.MinusToken&&numeric(y.operand)&&Number(y.operand.text)===1&&
    numeric(z)&&Number(z.text)===0
}

function local(n,resolve){
  const d=resolve(n)
  check((ts.isVariableDeclaration(d)||ts.isParameter(d)||ts.isBindingElement(d))&&
    ts.findAncestor(d.parent,ts.isFunctionLike),'LOCAL')
  return d
}
function position(args,resolve){
  let root,path
  for(const [i,axis] of ['x','y','z'].entries()){
    const coord=args[i]
    check(dot(coord)&&coord.name.text===axis&&dot(coord.expression)&&
      id(coord.expression.expression),'POSITION')
    const state=local(coord.expression.expression,resolve)
    if(i===0){root=state;path=coord.expression.name.text}
    check(state===root&&coord.expression.name.text===path,'POSITION')
  }
  // A second downward ray may use the eye constant from another origin.
  // Compare the complete local position path, including the bound symbol.
  return c=>['x','y','z'].every((axis,i)=>{
    const coord=c.arguments[i]
    if(!dot(coord)||coord.name.text!==axis||!dot(coord.expression)||
      coord.expression.name.text!==path)return false
    const base=coord.expression.expression
    return id(base)&&base.text===args[0].expression.expression.text&&resolve(base)===root
  })
}
function occurrences(calls,receiver,field,method,eye,resolve,atEye){
  const object=receiver.expression,binding=local(object,resolve)
  const related=calls.filter(c=>{
    const member=c.expression
    if(!dot(member)||member.name.text!==method||!dot(member.expression)||
      member.expression.name.text!==field)return false
    const root=member.expression.expression
    return id(root)&&root.text===object.text&&resolve(root)===binding
  })
  const below=related.filter(c=>downward(c.arguments))
  check(related.length===9&&below.length===3,'OCCURRENCES')
  return one(below.filter(c=>{
    const n=c.arguments[6]
    return c.arguments.length===7&&atEye(c)&&add(n)&&id(n.left)&&n.left.text===eye.name.text&&
      resolve(n.left)===eye&&positive(n.right)
  }),'TARGET')
}

function callerTerms(source,pins,field,method){
  const calls=[],eyes=[],sums=[]
  visit(source,n=>{
    if(ts.isCallExpression(n))calls.push(n)
    if(ts.isVariableStatement(n)&&pin(n)===pins[1])eyes.push(n)
    if(ts.isBinaryExpression(n)&&pin(n)===pins[2])sums.push(n)
  })
  const statement=one(eyes,'EYE')
  const eye=one(statement.declarationList.declarations,'EYE')
  check(statement.parent===source&&statement.declarationList.getFirstToken()?.kind===K.ConstKeyword&&
    id(eye.name)&&positive(eye.initializer),'EYE')
  const resolve=resolver(source)
  const call=one(calls.filter(c=>pin(c)===pins[0]),'CALL')
  const callee=call.expression,receiver=callee.expression
  check(!call.questionDotToken&&!call.typeArguments&&dot(callee)&&dot(receiver)&&
    key(callee.name)===method&&key(receiver.name)===field&&id(receiver.expression),'CALL')
  const args=call.arguments
  check(args.length===7&&downward(args),'DIRECTION')
  check(receiver.expression.getText()===receiver.expression.text&&
    /^[A-Za-z_$][\w$]*$/.test(receiver.expression.text),'RECEIVER')
  const atEye=position(args,resolve)
  check(occurrences(calls,receiver,field,method,eye,resolve,atEye)===call,'TARGET')
  const limit=sum(args[6],eye,resolve)
  const threshold=sum(one(sums,'THRESHOLD'),eye,resolve)
  check(threshold<limit,'RANGE')
  return {eye:Number(eye.initializer.text),limit,threshold}
}

function importTarget(decl,files){
  check(ts.isImportSpecifier(decl)&&!decl.isTypeOnly&&!decl.propertyName,'IMPORT')
  const clause=decl.parent.parent,s=clause.parent
  check(ts.isNamedImports(decl.parent)&&ts.isImportClause(clause)&&!clause.isTypeOnly&&
    ts.isImportDeclaration(s)&&ts.isStringLiteral(s.moduleSpecifier)&&!s.attributes,'IMPORT')
  const ref=s.moduleSpecifier.text
  check(/^\.{1,2}\//.test(ref),'IMPORT')
  const path=posix.join(posix.dirname(s.getSourceFile().fileName),ref)
  const choices=!posix.extname(path)?[path+'.ts',path+'/index.ts']:
    path.endsWith('.js')?[path.slice(0,-3)+'.ts']:[path]
  return one(choices.filter(f=>Object.hasOwn(files,f)),'IMPORT')
}

function instance(n){
  return !n.questionToken&&!n.modifiers?.some(m=>
    [K.StaticKeyword,K.AsyncKeyword,K.DeclareKeyword,K.AbstractKeyword,K.AccessorKeyword,
      K.PrivateKeyword,K.ProtectedKeyword,K.Decorator].includes(m.kind))
}
function member(owner,n){
  const value=key(n.name)
  check(n.parent===owner&&instance(n)&&owner.members.filter(d=>d.name?.text===value).length===1,'MEMBER')
  return value
}
function members(original,pins){
  const {entry,files,sha256,mesh,detail}=original
  const {host}=partition({entry,files,sha256,mesh,detail})
  const worlds=[],classes=[],methods=[]
  for(const [name,text] of Object.entries(files)){
    visit(file(name,text),n=>{
      if(ts.isClassDeclaration(n)){
        const hash=pin(n)
        if(hash===pins[3])worlds.push(n)
        if(hash===pins[5])classes.push(n)
      }
      if(ts.isMethodDeclaration(n)&&pin(n)===pins[6])methods.push(n)
    })
  }
  const world=one(worlds,'WORLD'),density=one(classes,'CLASS')
  check(ts.isSourceFile(world.parent)&&world.parent.fileName===entry&&
    ts.isSourceFile(density.parent)&&density.parent!==world.parent&&
    Object.hasOwn(host.files,density.parent.fileName)&&
    [world,density].every(n=>id(n.name)&&!n.typeParameters&&
      has(n,K.ExportKeyword)&&!has(n,K.DefaultKeyword)),'OWNER')
  const ctor=one(world.members.filter(ts.isConstructorDeclaration),'CONSTRUCTOR')
  check(ctor.parameters.length===2&&ctor.parameters.filter(p=>p.initializer).length===1&&
    !density.members.some(ts.isConstructorDeclaration),'CONSTRUCTOR')
  // A field's text can be a suffix of an unrelated top-level statement.
  // Only declarations owned by the independently pinned class are candidates.
  const fields=world.members.filter(n=>ts.isPropertyDeclaration(n)&&pin(n)===pins[4])
  check(fields.length!==0,'FIELD_OWNER')
  const prop=one(fields,'FIELD_DUPLICATE')
  const field=member(world,prop)
  const init=prop.initializer
  check(init&&ts.isNewExpression(init)&&id(init.expression)&&
    !init.typeArguments&&init.arguments?.length===0,'NEW')
  const declared=resolver(world.parent)(init.expression)
  check(importTarget(declared,host.files)===density.parent.fileName&&
    declared.name.text===density.name.text,'IMPORT')
  const fn=one(methods,'METHOD')
  const method=member(density,fn)
  // The original method has inferred return type. The runtime checks that
  // its actual result is a finite number before interpreting the contact.
  check(fn.body&&!fn.asteriskToken&&!fn.typeParameters&&!fn.type&&
    fn.parameters.length===7&&fn.parameters.every(p=>id(p.name)&&p.type?.kind===K.NumberKeyword&&
      !p.initializer&&!p.questionToken&&!p.dotDotDotToken&&!p.modifiers?.length)&&
    new Set(fn.parameters.map(p=>p.name.text)).size===7,'METHOD')
  return {field,method}
}

export function densitySource(height,bindings){
  try{
    const {caller,name,sha256,pins,host}=height
    check(typeof caller==='string'&&caller.isWellFormed()&&Buffer.byteLength(caller)<=1_000_000&&
      !caller.includes('\0')&&sha(caller)===sha256&&typeof name==='string'&&name.endsWith('.tsx'),'CALLER')
    check(Array.isArray(bindings)&&bindings.length===7&&new Set(bindings).size===7&&
      [...bindings].every(digest)&&Array.isArray(pins)&&pins.length===19&&
      [...pins].every(digest)&&bindings[1]===pins[1],'PINS')
    const {field,method}=members(host.original,bindings)
    return {field,method,...callerTerms(file(name,caller),bindings,field,method)}
  }catch(e){
    throw Error('DENSITY_'+(e instanceof Refusal?e.message:'INPUT'))
  }
}
