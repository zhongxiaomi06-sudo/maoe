// Inert, stdin-only check of one progress reducer. The caller seals the same
// UTF-8 input for the ordinary progress.ts linker. Never load a supplied path.
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'

const K=ts.SyntaxKind
class Refusal extends Error {}
function need(ok,reason){if(!ok)throw new Refusal('BOOK_'+reason)}
const reserved=new Set([
  '__proto__','prototype','constructor','__esModule','__defineGetter__','__defineSetter__',
  'then','toString','valueOf','call','apply','bind','arguments','this','eval','Function',
  'module','exports','require','globalThis','window','self','process','default',
])
const safe=name=>typeof name==='string'&&/^[a-zA-Z_$][\w$]{0,63}$/.test(name)&&
  !reserved.has(name)&&!name.startsWith('__maoeLink')
const id=n=>!!n&&ts.isIdentifier(n)
const plain=n=>id(n)&&safe(n.text)&&!['Array','Number','Boolean','Object','undefined'].includes(n.text)

function declarations(file,entry,typed){
  const functions=new Map()
  let exported=0
  for(const s of file.statements){
    if(ts.isEmptyStatement(s))continue
    need(!s.modifiers?.some(m=>m.kind!==K.ExportKeyword),'DECLARATION')
    if(typed&&(ts.isTypeAliasDeclaration(s)||ts.isInterfaceDeclaration(s)))continue
    need(ts.isFunctionDeclaration(s)&&plain(s.name)&&s.body&&!s.asteriskToken&&
      !functions.has(s.name.text),'DECLARATION')
    const main=s.name.text===entry
    need(!!s.modifiers?.length===main,'EXPORT')
    if(main)exported++
    need(s.parameters.length===(main?3:2)&&s.parameters.every(p=>
      plain(p.name)&&!p.modifiers?.length&&!p.dotDotDotToken&&!p.questionToken&&!p.initializer
    )&&new Set(s.parameters.map(p=>p.name.text)).size===s.parameters.length,'PARAMETER')
    functions.set(s.name.text,s)
  }
  need(exported===1,'EXPORT')
  return functions
}

function parse(source,entry){
  // Check the original tree first. Type erasure can hide type-only imports.
  const raw=ts.createSourceFile('input.ts',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TS)
  need(!raw.parseDiagnostics.length,'SYNTAX')
  need(!raw.referencedFiles.length&&!raw.typeReferenceDirectives.length&&
    !raw.libReferenceDirectives.length&&!raw.hasNoDefaultLib&&
    !/sourceMappingURL/i.test(source),'DIRECTIVE')
  function visit(n,depth){
    need(depth<=64,'LIMIT')
    need(n.kind!==K.ImportKeyword&&!ts.isImportTypeNode(n)&&!ts.isImportEqualsDeclaration(n)&&
      !ts.isImportDeclaration(n)&&!ts.isExportDeclaration(n)&&
      !ts.isExportAssignment(n),'IMPORT')
    need(!ts.isDecorator(n)&&!ts.isComputedPropertyName(n)&&
      !ts.isTypeQueryNode(n)&&!ts.isModuleDeclaration(n),'DECLARATION')
    ts.forEachChild(n,child=>{visit(child,depth+1)})
  }
  visit(raw,0)
  const before=declarations(raw,entry,true)
  // Match helmet-modules.mjs's TS-to-ESM pass. The emitted text remains inert.
  const out=ts.transpileModule(source,{fileName:'input.ts',reportDiagnostics:true,
    compilerOptions:{
      target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,
      newLine:ts.NewLineKind.LineFeed,removeComments:true,verbatimModuleSyntax:true,
      esModuleInterop:false,sourceMap:false,importHelpers:false,
    }})
  need(!out.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'SYNTAX')
  let u
  try{u=unit(out.outputText)}catch{need(false,'SYNTAX')}
  const fns=declarations(u.file,entry,false)
  need(fns.size===before.size&&[...fns.keys()].every(name=>before.has(name)),'EXPORT')
  return {u,fns}
}

const operators=new Set([
  K.AmpersandAmpersandToken,K.BarBarToken,K.EqualsEqualsEqualsToken,K.ExclamationEqualsEqualsToken,
  K.LessThanToken,K.LessThanEqualsToken,K.GreaterThanToken,K.GreaterThanEqualsToken,
  K.PlusToken,K.MinusToken,K.PercentToken,
])

// Host inputs are inert records, dense boolean arrays and integer scalars.
// Only a new, constant-bound array may be written. A data alias is never fresh.
function body(u,fns,fn,entry){
  const main=fn.name.text===entry
  const locals=new Set(fn.parameters),copies=new Set()
  function local(n){
    const ds=id(n)&&u.symbol(n)?.declarations
    need(ds?.length===1&&locals.has(ds[0]),'BINDING')
    return ds[0]
  }
  function originalMember(n,name){
    return ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&n.name.text===name
  }
  function ownCheck(c){
    if(!originalMember(c,'call')||!originalMember(c.expression,'hasOwnProperty')||
      !originalMember(c.expression.expression,'prototype'))return false
    const root=c.expression.expression.expression
    return id(root)&&root.text==='Object'&&!u.symbol(root)
  }
  function copyOfInput(n){
    return ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&
      u.bound(n.expression,fn.parameters[0])
  }

  // The host passes a fixed small integer total to the entry. A validator
  // must receive exactly that parameter. No expression can enlarge a bound.
  const total=fn.parameters.at(-1)
  const aliases=new Set()
  let prefix=null,scanned=false,loop=null,checked=false,written=false,increased=false
  const unwrap=n=>n&&ts.isParenthesizedExpression(n)?unwrap(n.expression):n
  const number=(n,v)=>!!n&&ts.isNumericLiteral(n)&&Number(n.text)===v
  const alias=n=>id(n)&&aliases.has(local(n))
  const postfix=(n,d)=>!!n&&ts.isPostfixUnaryExpression(n)&&
    n.operator===K.PlusPlusToken&&u.bound(n.operand,d)
  function bounded(test,d){
    const n=unwrap(test)
    need(n&&ts.isBinaryExpression(n)&&n.operatorToken.kind===K.LessThanToken&&
      u.bound(n.left,d)&&(u.bound(n.right,total)||originalMember(n.right,'length')&&
        alias(n.right.expression)),'BOUND')
  }
  function single(s){
    if(!ts.isBlock(s))return s
    need(s.statements.length===1,'LOOP')
    return s.statements[0]
  }
  function scanPrefix(s){
    need(main&&prefix&&!scanned&&!checked&&s.parent===fn.body,'LOOP')
    const cond=unwrap(s.expression)
    need(ts.isBinaryExpression(cond)&&cond.operatorToken.kind===K.AmpersandAmpersandToken,'BOUND')
    bounded(cond.left,prefix)
    const test=unwrap(cond.right)
    const bit=ts.isBinaryExpression(test)&&test.operatorToken.kind===K.EqualsEqualsEqualsToken&&
      test.right.kind===K.TrueKeyword?test.left:test
    need(ts.isElementAccessExpression(bit)&&alias(bit.expression)&&
      u.bound(bit.argumentExpression,prefix),'BOUND')
    loop=prefix
    expression(cond)
    loop=null
    const step=single(s.statement)
    need(ts.isExpressionStatement(step)&&postfix(step.expression,prefix),'STEP')
    scanned=true
  }
  function scanRange(s){
    const list=s.initializer
    need(!checked&&s.parent===fn.body&&list&&ts.isVariableDeclarationList(list)&&
      list.flags&ts.NodeFlags.Let&&list.declarations.length===1,'LOOP')
    const d=list.declarations[0],start=unwrap(d.initializer)
    need(plain(d.name)&&start&&(main?
      scanned&&ts.isBinaryExpression(start)&&start.operatorToken.kind===K.PlusToken&&
        u.bound(start.left,prefix)&&number(start.right,1):
      number(start,0)),'BOUND')
    locals.add(d)
    bounded(s.condition,d)
    need(postfix(s.incrementor,d),'STEP')
    const guard=single(s.statement)
    need(ts.isIfStatement(guard)&&!guard.elseStatement&&
      ts.isReturnStatement(single(guard.thenStatement)),'LOOP')
    loop=d
    statement(guard)
    loop=null
    checked=true
  }
  function call(n){
    const c=n.expression,args=n.arguments
    need(!n.questionDotToken&&!args.some(ts.isSpreadElement),'CALL')
    if(ownCheck(c)){
      // This complete intrinsic is the only admissible use of prototype/call.
      need(args.length===2,'CALL')
    }else if(id(c)){
      const helper=fns.get(c.text)
      need(main&&helper&&helper!==fn&&u.bound(c,helper)&&args.length===2&&
        u.bound(args[1],total)&&(u.bound(args[0],fn.parameters[0])||
          u.bound(args[0],fn.parameters[1])||copyOfInput(args[0])||alias(args[0])),'CALL')
    }else{
      need(ts.isPropertyAccessExpression(c)&&!c.questionDotToken,'CALL')
      const obj=c.expression,name=c.name.text
      if(id(obj)&&!u.symbol(obj)){
        need(args.length===1&&(obj.text==='Array'&&name==='isArray'||
          obj.text==='Number'&&['isInteger','isSafeInteger'].includes(name)),'GLOBAL')
      }else{
        // Do not let an arbitrary object smuggle a method under the name "slice".
        need(name==='slice'&&!args.length&&(copyOfInput(obj)||alias(obj)),'CALL')
        expression(obj)
      }
    }
    args.forEach(expression)
  }
  function expression(n){
    if(id(n)){local(n);return}
    if([K.TrueKeyword,K.FalseKeyword,K.NullKeyword].includes(n.kind))return
    if(ts.isNumericLiteral(n)){need(Number.isSafeInteger(Number(n.text)),'NUMBER');return}
    if(ts.isStringLiteral(n)){need(safe(n.text),'STRING');return}
    if(ts.isParenthesizedExpression(n)||ts.isTypeOfExpression(n))return expression(n.expression)
    if(ts.isPrefixUnaryExpression(n)){
      need([K.ExclamationToken,K.MinusToken].includes(n.operator),'UPDATE')
      return expression(n.operand)
    }
    if(ts.isBinaryExpression(n)){
      need(operators.has(n.operatorToken.kind)||
        [K.EqualsEqualsToken,K.ExclamationEqualsToken].includes(n.operatorToken.kind)&&
          n.right.kind===K.NullKeyword,'OPERATOR')
      expression(n.left)
      return expression(n.right)
    }
    if(ts.isConditionalExpression(n)){
      expression(n.condition)
      expression(n.whenTrue)
      return expression(n.whenFalse)
    }
    if(ts.isPropertyAccessExpression(n)){
      need(!n.questionDotToken&&safe(n.name.text),'MEMBER')
      return expression(n.expression)
    }
    if(ts.isElementAccessExpression(n)){
      need(!n.questionDotToken&&(main&&u.bound(n.argumentExpression,fn.parameters[1])||
        loop&&u.bound(n.argumentExpression,loop)&&alias(n.expression)),'INDEX')
      return expression(n.expression)
    }
    if(ts.isCallExpression(n))return call(n)
    if(ts.isArrayLiteralExpression(n)){
      const element=n.elements[0]
      need(n.elements.length===1&&ts.isSpreadElement(element)&&copyOfInput(element.expression),'COPY')
      return expression(element.expression)
    }
    if(ts.isObjectLiteralExpression(n)){
      for(const p of n.properties){
        if(ts.isSpreadAssignment(p)){expression(p.expression);continue}
        need(id(p.name)&&safe(p.name.text),'RECORD')
        if(ts.isPropertyAssignment(p))expression(p.initializer)
        else{
          need(ts.isShorthandPropertyAssignment(p)&&!p.objectAssignmentInitializer,'RECORD')
          local(p.name)
        }
      }
      return
    }
    need(false,'EXPRESSION')
  }
  function statement(s){
    if(ts.isBlock(s)){s.statements.forEach(statement);return}
    if(ts.isReturnStatement(s)&&s.expression)return expression(s.expression)
    if(ts.isIfStatement(s)){
      expression(s.expression)
      statement(s.thenStatement)
      if(s.elseStatement)statement(s.elseStatement)
      return
    }
    if(ts.isWhileStatement(s))return scanPrefix(s)
    if(ts.isForStatement(s))return scanRange(s)
    if(ts.isVariableStatement(s)){
      const list=s.declarationList
      if(list.flags&ts.NodeFlags.Let){
        const d=list.declarations[0]
        need(main&&!prefix&&s.parent===fn.body&&list.declarations.length===1&&
          plain(d.name)&&number(d.initializer,0),'LOCAL')
        prefix=d
        locals.add(d)
        return
      }
      need(list.flags&ts.NodeFlags.Const&&!(list.flags&ts.NodeFlags.Using),'LOCAL')
      for(const d of list.declarations){
        const v=d.initializer
        need(plain(d.name)&&v,'LOCAL')
        expression(v)
        locals.add(d)
        if(main?copyOfInput(unwrap(v)):u.bound(unwrap(v),fn.parameters[0]))aliases.add(d)
        if(ts.isArrayLiteralExpression(v)||ts.isCallExpression(v)&&ts.isPropertyAccessExpression(v.expression)&&
          v.expression.name.text==='slice')copies.add(d)
      }
      return
    }
    if(ts.isExpressionStatement(s)&&ts.isPostfixUnaryExpression(s.expression)){
      need(main&&scanned&&written&&!increased&&s.parent===fn.body&&
        postfix(s.expression,prefix),'STEP')
      increased=true
      return
    }
    if(ts.isExpressionStatement(s)&&ts.isBinaryExpression(s.expression)){
      const {left,operatorToken,right}=s.expression
      need(main&&!written&&s.parent===fn.body&&operatorToken.kind===K.EqualsToken&&ts.isElementAccessExpression(left)&&
        copies.has(local(left.expression))&&u.bound(left.argumentExpression,fn.parameters[1])&&
        right.kind===K.TrueKeyword,'WRITE')
      written=true
      return
    }
    need(false,'STATEMENT')
  }
  statement(fn.body)
}

function verify(input){
  need(input&&typeof input==='object'&&!Array.isArray(input)&&
    Object.keys(input).sort().join(',')==='entry,sha256,source','INPUT')
  const {source,sha256,entry}=input
  need(safe(entry)&&typeof source==='string'&&source.trim()&&
    !/[\u0000\uD800-\uDFFF]/u.test(source)&&Buffer.byteLength(source)<=64*1024,'INPUT')
  need(typeof sha256==='string'&&createHash('sha256').update(source,'utf8').digest('hex')===sha256,'PIN')
  const {u,fns}=parse(source,entry)
  for(const fn of fns.values())body(u,fns,fn,entry)
}

// Count field separators outside JSON strings before accepting JSON.parse's
// collapsed object. Escaped duplicate keys and nested values are not allowed.
export function checkBook(text){
  try{
    need(typeof text==='string'&&Buffer.byteLength(text)<=512*1024,'INPUT')
    const input=JSON.parse(text)
    let fields=0
    for(const token of tokenizer(text,{ecmaVersion:'latest'}))if(token.type.label===':')fields++
    need(fields===3,'INPUT')
    verify(input)
    return {ok:true}
  }catch(error){
    return {ok:false,code:error instanceof Refusal?error.message:'BOOK_INPUT'}
  }
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  let result
  try{
    const parts=[]
    let bytes=0
    for await(const part of process.stdin){
      bytes+=part.length
      need(bytes<=512*1024,'LIMIT')
      parts.push(part)
    }
    result=checkBook(new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(parts)))
  }catch{result={ok:false,code:'BOOK_INPUT'}}
  process.stdout.write(JSON.stringify(result)+'\n')
  if(!result.ok)process.exitCode=2
}
