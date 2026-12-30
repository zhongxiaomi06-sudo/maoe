// In-memory TSX only. The verified density ray identifies a single frame.
// No import from that source is resolved against the filesystem or evaluated.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {densitySource} from './helmet-density-source.mjs'

const K=ts.SyntaxKind
const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const pin=n=>sha(n.getText())
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal(code)}
const digest=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s)
const hash=value=>sha(JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?
  Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v))

function parsed(name,text,kind=ts.ScriptKind.TSX){
  const file=ts.createSourceFile(name,text,ts.ScriptTarget.ESNext,true,kind)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,noEmit:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:k=>k,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  function binding(id){
    const symbol=checker.resolveName(id.text,id,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
    if(!symbol){
      check(id.text!=='undefined','BINDING')
      return null
    }
    // TS supplies its own declarationless undefined even under noLib.
    // A lexical namesake must still resolve to exactly one declaration.
    if(!symbol.declarations?.length){
      check(id.getText()==='undefined'&&checker.isUndefinedSymbol(symbol),'BINDING')
      return null
    }
    check(symbol.declarations.length===1,'BINDING')
    return symbol.declarations[0]
  }
  return {file,binding}
}

function locate(file,rayDigest){
  let ray
  function find(n){
    if(ts.isCallExpression(n)&&pin(n)===rayDigest){
      check(!ray,'GROUND')
      ray=n
    }
    ts.forEachChild(n,find)
  }
  find(file)
  const decl=ray?.parent
  check(decl&&ts.isVariableDeclaration(decl)&&decl.initializer===ray&&
    ts.isVariableDeclarationList(decl.parent)&&
    (decl.parent.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const,'GROUND')
  const ground=decl.parent.parent,body=ground.parent,frame=body.parent
  check(ts.isVariableStatement(ground)&&ts.isBlock(body)&&ts.isArrowFunction(frame)&&
    frame.body===body&&!frame.modifiers?.length&&frame.parameters.length===2&&
    frame.parameters.every(p=>!p.type&&!p.initializer&&!p.dotDotDotToken&&!p.questionToken)&&
    ts.isIdentifier(frame.parameters[1].name),'FRAME')
  const call=frame.parent
  check(ts.isCallExpression(call)&&!ts.isOptionalChain(call)&&ts.isIdentifier(call.expression)&&
    call.expression.getText()==='useFrame'&&call.arguments.length===2&&call.arguments[0]===frame&&
    !ts.isSpreadElement(call.arguments[1])&&ts.isExpressionStatement(call.parent),'REGISTER')
  const rows=body.statements
  check(rows.length===80&&ts.isVariableStatement(rows[0])&&ground===rows[20]&&
    ts.isIfStatement(rows[26])&&ts.isExpressionStatement(rows[28])&&ts.isIfStatement(rows[42]),
    'LAYOUT')
  return {ray,frame,call,rows}
}

function writesValue(n){
  return ts.isBinaryExpression(n)&&ts.isAssignmentOperator(n.operatorToken.kind)||
    (ts.isPrefixUnaryExpression(n)||ts.isPostfixUnaryExpression(n))&&
    (n.operator===K.PlusPlusToken||n.operator===K.MinusMinusToken)||ts.isDeleteExpression(n)
}
function valueUse(n){
  return ts.isIdentifier(n)&&(ts.isShorthandPropertyAssignment(n.parent)||
    !ts.isIdentifierName(n)&&ts.isInExpressionContext(n))
}

function inspect(height,bindings,ranges,capture){
  check(Array.isArray(ranges)&&ranges.length===2&&ranges[0]!==ranges[1]&&
    digest(ranges[0])&&digest(ranges[1]),'RANGES')
  const {file,binding}=parsed(height.name,height.caller)
  const {ray,frame,call,rows}=locate(file,bindings[0])
  const root=ray.expression.expression.expression,world=binding(root)
  check(world,'WORLD')
  const info={statements:rows.length,parameters:frame.parameters.length,arguments:call.arguments.length,
    ground:21,collision:27,update:29,camera:43}
  const spans=[info.update,info.camera].map((count,i)=>{
    // Slice on TS source offsets and hash UTF-8. Keep all intervening comments,
    // CRs and indentation, but no leading trivia or trailing whitespace.
    const sha256=sha(file.text.slice(rows[0].getStart(file),rows[count-1].getEnd()))
    check(sha256===ranges[i],'RANGE')
    return {count,sha256}
  })

  // Cumulative counts. A binding is counted once, including imported aliases.
  // The frame's parameters and nested locals are internal. Unresolved value
  // names are counted separately, without granting any runtime capability.
  const outer=new Set(),globals=new Set(),refs=[],syntax=[],decls=new Map()
  const stamp=n=>[n.kind,n.getStart(file),n.end,pin(n)]
  let writes=0,arrows=0,update=false
  function visit(n,row,limit){
    if(ts.isTypeNode(n))return
    check(!ts.isIterationStatement(n,false)&&!ts.isBreakStatement(n)&&!ts.isContinueStatement(n)&&
      !ts.isThrowStatement(n)&&!ts.isAwaitExpression(n)&&!ts.isYieldExpression(n)&&
      !(ts.isFunctionLike(n)&&(n.asteriskToken||n.modifiers?.some(m=>m.kind===K.AsyncKeyword)))&&
      !(ts.isReturnStatement(n)&&ts.findAncestor(n.parent,ts.isFunctionLike)===frame),'CONTROL')
    if(row===5&&ts.isArrowFunction(n))arrows++
    if(writesValue(n))writes++
    syntax.push(n.kind)
    if(valueUse(n)){
      const target=binding(n)
      if(row===info.update&&n.text===root.text){
        check(target===world,'WORLD')
        update=true
      }
      if(target){
        if(!decls.has(target))decls.set(target,stamp(target))
        if(target.pos<frame.pos||target.end>frame.end)outer.add(target)
        else check(target.end<=limit,'FORWARD')
      }else globals.add(n.text)
      refs.push([n.getStart(file),target?decls.get(target):sha(n.text)])
    }
    ts.forEachChild(n,child=>{visit(child,row,limit)})
  }
  let seen=0
  for(const span of spans){
    while(seen<span.count){
      visit(rows[seen],seen+1,rows[span.count-1].end)
      seen++
    }
    Object.assign(span,{outer:outer.size,globals:globals.size,writes})
  }
  check(arrows===2,'ARROWS')
  check(update,'WORLD')
  const proof=hash(['walk-source',1,ts.version,hash(height),bindings,ranges,
    stamp(call),stamp(frame),stamp(world),rows.map(stamp),syntax,refs,info,spans])
  if(capture)capture({file,binding,ray,world,call,frame,rows,outer:[...outer],globals:[...globals]})
  return {...info,spans,proof}
}

// These helpers stay within the controller's trusted in-memory pipeline.
export {parsed as parseUnit,valueUse}
export function frameUnit(height,bindings,ranges){
  densitySource(height,bindings)
  let unit
  const record=inspect(height,bindings,ranges,value=>{unit=value})
  return {...unit,record}
}

export function walkSource(height,bindings,ranges){
  try{densitySource(height,bindings)}catch{throw Error('WALK_SOURCE')}
  try{
    check(arguments.length===3,'INPUT')
    return inspect(height,bindings,ranges)
  }catch(e){
    throw Error('WALK_'+(e instanceof Refusal?e.message:'INPUT'))
  }
}
