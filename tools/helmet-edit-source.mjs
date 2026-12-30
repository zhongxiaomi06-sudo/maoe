// Resolve an edit and its mesh wait from the *same* audited world as the
// original density probe. Project text is parsed only, never evaluated here.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {densitySource} from './helmet-density-source.mjs'

const K=ts.SyntaxKind
const requireThat=(condition,code)=>{if(!condition)throw Error('EDIT_'+code)}
const only=(list,code)=>{requireThat(list.length===1,code);return list[0]}
const digest=node=>createHash('sha256').update(node.getText(),'utf8').digest('hex')
const dot=n=>n&&ts.isPropertyAccessExpression(n)&&!ts.isOptionalChain(n)
const numeric=p=>ts.isIdentifier(p.name)&&p.type?.kind===K.NumberKeyword&&
  !p.initializer&&!p.questionToken&&!p.dotDotDotToken&&!p.modifiers?.length
const inTree=(node,predicate)=>{
  const found=[]
  function walk(n){
    if(predicate(n))found.push(n)
    ts.forEachChild(n,walk)
  }
  walk(node)
  return found
}
function nameOf(owner,method){
  const key=method.name
  requireThat(ts.isIdentifier(key)&&key.getText()===key.text&&
    /^[A-Za-z_$][A-Za-z0-9_$]{0,63}$/.test(key.text)&&!key.text.startsWith('__maoe')&&
    !(key.text in Object.prototype)&&!['prototype','then','apply','call','bind'].includes(key.text)&&
    method.body&&!method.questionToken&&!method.typeParameters&&!method.asteriskToken&&
    !method.modifiers?.some(m=>![K.PublicKeyword,K.AsyncKeyword].includes(m.kind))&&
    owner.members.filter(m=>m.name?.text===key.text).length===1,'MEMBER')
  return key.text
}
function source(filename,value){
  const root=ts.createSourceFile(filename,value,ts.ScriptTarget.ESNext,true)
  requireThat(!root.parseDiagnostics.length,'SYNTAX')
  return root
}
function binding(source){
  const name=source.fileName
  const program=ts.createProgram([name],{target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,
    noEmit:true,types:[],moduleDetection:ts.ModuleDetectionKind.Force},{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:k=>k,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?source:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  requireThat(!source.bindDiagnostics.length,'SCOPE')
  return n=>{
    requireThat(ts.isIdentifier(n),'RECEIVER')
    const ref=checker.resolveName(n.text,n,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
    return only(ref?.declarations??[],'BINDING')
  }
}
export function editSpec(height,bindings){
  let density
  try{density=densitySource(height,bindings)}catch{throw Error('EDIT_SOURCE')}
  const {entry,files}=height.host.original
  const module=source(entry,files[entry])
  const owner=only(module.statements.filter(n=>ts.isClassDeclaration(n)&&digest(n)===bindings[3]),'CLASS')
  const methods=owner.members.filter(ts.isMethodDeclaration)
  const four=methods.filter(n=>n.parameters.length===4)
  const command=only(four.filter(n=>n.parameters.every(numeric)),'COMMAND')
  const edit=nameOf(owner,command)
  requireThat(!command.modifiers?.some(m=>m.kind===K.AsyncKeyword)&&
    new Set(command.parameters.map(p=>p.name.text)).size===4,'COMMAND')
  const caller=source(height.name,height.caller)
  const atEye=only(inTree(caller,n=>ts.isCallExpression(n)&&digest(n)===bindings[0]),'EYE')
  const onWorld=(n,key)=>ts.isCallExpression(n)&&dot(n.expression)&&
    n.expression.name.text===key&&!n.typeArguments&&!n.questionDotToken
  const root=atEye.expression.expression.expression
  const resolve=binding(caller),world=resolve(root)
  const uses=inTree(caller,n=>onWorld(n,edit)&&ts.isIdentifier(n.expression.expression)&&
    n.expression.expression.text===root.text&&resolve(n.expression.expression)===world)
  requireThat(uses.length===2&&uses.every(n=>n.arguments.length===4&&
    !n.arguments.some(ts.isSpreadElement)),'USAGE')
  requireThat(methods.length===20&&four.length===3&&command===methods[19],'LAYOUT')

  // Field identity is already linked by densitySource to the uniquely
  // exported imported class. The command must call its first method.
  const classes=Object.entries(files).flatMap(([name,text])=>source(name,text).statements
    .filter(n=>ts.isClassDeclaration(n)&&digest(n)===bindings[5]))
  const type=only(classes,'DENSITY')
  const first=type.members.find(ts.isMethodDeclaration)
  requireThat(first&&first.parameters.length===1&&!first.modifiers?.some(m=>m.kind===K.AsyncKeyword),'RECORD')
  const write=nameOf(type,first)
  const apply=inTree(command.body,n=>onWorld(n,write)&&dot(n.expression.expression)&&
    n.expression.expression.name.text===density.field&&
    n.expression.expression.expression.kind===K.ThisKeyword)
  requireThat(apply.length===1&&ts.findAncestor(apply[0],ts.isFunctionLike)===command&&
    apply[0].arguments.length===1&&
    !ts.isSpreadElement(apply[0].arguments[0]),'FIELD')

  const drain=methods[18],wait=nameOf(owner,drain)
  const arg=only(drain.parameters,'PARAMETER')
  requireThat(wait!==edit&&!drain.modifiers?.some(m=>m.kind===K.AsyncKeyword)&&
    ts.isIdentifier(arg.name)&&!arg.type&&!arg.dotDotDotToken&&!arg.questionToken&&
    !arg.modifiers?.length&&arg.initializer,'PARAMETER')
  const promise=drain.body.statements.filter(s=>ts.isReturnStatement(s)&&s.expression&&
    ts.isNewExpression(s.expression)&&ts.isIdentifier(s.expression.expression)&&
    s.expression.expression.text==='Promise'&&s.expression.arguments?.length===1)
  requireThat(promise.length===1,'WAIT')
  return {edit,wait}
}
