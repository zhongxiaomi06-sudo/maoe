// Resolve tracked declarations in their original lexical scopes. All
// compiler inputs come from the in-memory envelope, never the filesystem.
import {createHash} from 'node:crypto'
import {posix} from 'node:path'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {sample} from './helmet-height-math.mjs'

const K=ts.SyntaxKind
const sha=s=>createHash('sha256').update(s).digest('hex')
const check=(ok,code)=>{if(!ok)throw Error('HEIGHT_'+code)}
const one=(items,code)=>{check(items.length===1,code);return items[0]}
const dot=n=>!!n&&ts.isPropertyAccessExpression(n)&&!n.questionDotToken
const id=n=>!!n&&ts.isIdentifier(n)
const literal=n=>!!n&&ts.isNumericLiteral(n)&&Number.isFinite(Number(n.text))
const pub=s=>s.modifiers?.length===1&&s.modifiers[0].kind===K.ExportKeyword

function indexed(name,source){
  const file=ts.createSourceFile(name,source,ts.ScriptTarget.ESNext,true,name.endsWith('.tsx')?ts.ScriptKind.TSX:ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,noEmit:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:x=>x,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  function binding(n){
    check(id(n),'NAME')
    const symbol=checker.resolveName(n.text,n,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
    return symbol?one(symbol.declarations??[],'NAME'):undefined
  }
  const nodes=[]
  function walk(n){
    check(nodes.length<250000,'SIZE')
    nodes.push(n)
    ts.forEachChild(n,walk)
  }
  walk(file)
  function pin(hash,match){
    return one(nodes.filter(n=>match(n)&&sha(source.slice(n.getStart(file),n.end))===hash),'INDEX')
  }
  return {file,binding,pin,nodes}
}

function target(owner,stmt,files){
  const s=stmt.moduleSpecifier
  check(ts.isStringLiteral(s)&&s.getText().slice(1,-1)===s.text&&!stmt.attributes,'IMPORT')
  const ref=s.text
  check(/^\.{1,2}\//.test(ref)&&!/[\\%?#\0]/.test(ref),'IMPORT')
  check(!posix.extname(ref)&&ref.startsWith('./')&&!ref.slice(2).split('/').some(p=>!p||p==='..'||p==='.'),'IMPORT')
  const path=posix.join(posix.dirname(owner),ref)
  const choices=[path+'.ts',path+'/index.ts']
  return one(choices.filter(n=>Object.hasOwn(files,n)),'IMPORT')
}

// A namespace identifier can share its raw bytes with a different syntax
// node. Match source, node kind, parent, path and declaration identity.
function named(u,n,count,index){
  const list=n.parent,c=list.parent,s=c.parent
  check(ts.isNamedImports(list)&&list.elements.length===count&&list.elements[index]===n&&
    !n.propertyName&&!n.isTypeOnly&&ts.isImportClause(c)&&!c.name&&!c.isTypeOnly&&
    ts.isImportDeclaration(s)&&s.parent===u.file,'IMPORT')
  return s
}

function single(s){
  const d=one(s.declarationList.declarations,'DECLARATION')
  check((s.declarationList.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const&&id(d.name)&&
    d.initializer&&!d.exclamationToken,'DECLARATION')
  return d
}
function vector(n,space,u){
  check(ts.isNewExpression(n)&&dot(n.expression)&&n.expression.name.text==='Vector3'&&
    u.binding(n.expression.expression)===space&&n.arguments?.length===3&&!n.typeArguments,'VECTOR')
  return n.arguments
}
function exported(n,count){
  check(pub(n)&&id(n.name)&&n.body&&!n.asteriskToken&&!n.typeParameters&&n.parameters.length===count&&
    n.parameters.every(p=>id(p.name)&&p.type&&!p.initializer&&!p.dotDotDotToken&&
      !p.questionToken&&!p.modifiers?.length),'EXPORT')
  return n.name.text
}
function uses(u,decl){
  return u.nodes.filter(n=>{
    if(!id(n)||n===decl.name||n.text!==decl.name.text)return false
    if(ts.isIdentifierName(n)&&!ts.isShorthandPropertyAssignment(n.parent))return false
    if(ts.findAncestor(n.parent,ts.isTypeNode))return false
    return u.binding(n)===decl
  })
}
function noWrite(n){
  while(ts.isParenthesizedExpression(n.parent)||ts.isAsExpression(n.parent)||
        ts.isNonNullExpression(n.parent)||ts.isTypeAssertionExpression(n.parent)||
        ts.isSatisfiesExpression(n.parent))n=n.parent
  const p=n.parent
  check(!ts.isAssignmentTarget(n)&&!ts.isDeleteExpression(p)&&
    !((ts.isElementAccessExpression(p)||ts.isPropertyAccessExpression(p)||
       ts.isCallExpression(p)||ts.isNewExpression(p))&&p.expression===n),'WRITE')
}
function recordReads(u,decl,vectorKey){
  for(const n of uses(u,decl)){
    let member=n.parent
    check(dot(member)&&member.expression===n,'ALIAS')
    if(vectorKey&&member.name.text===vectorKey){
      const component=member.parent
      check(dot(component)&&component.expression===member&&
        ['x','y','z'].includes(component.name.text),'VECTOR_READ')
      member=component
    }
    noWrite(member)
  }
}
function onlyImport(u,declaration){
  const path=posix.join(posix.dirname(u.file.fileName),declaration.moduleSpecifier.text)
  for(const s of u.file.statements){
    if(s===declaration||!ts.isImportDeclaration(s)||s.importClause?.isTypeOnly)continue
    const name=s.moduleSpecifier.text
    if(!/^\.{1,2}\//.test(name))continue
    const other=posix.join(posix.dirname(u.file.fileName),name).replace(/\.[jt]s$/,'')
    check(other!==path&&other!==path+'/index','IMPORT')
  }
}

function origin(u,pins,files,entry){
  const top=hash=>u.pin(hash,n=>n.parent===u.file&&ts.isVariableStatement(n))
  const settings=single(top(pins[0])),offset=single(top(pins[1]))
  const call=u.pin(pins[3],ts.isCallExpression)
  // A view reset can use the same vector literal. Bind only the occurrence
  // that is the direct argument of this exact, independently pinned call.
  const spawn=u.pin(pins[2],n=>ts.isNewExpression(n)&&n.parent===call)
  const ns=u.pin(pins[5],ts.isNamespaceImport)
  const library=ns.parent.parent
  check(ts.isImportClause(ns.parent)&&!ns.parent.name&&!ns.parent.isTypeOnly&&
    ts.isImportDeclaration(library)&&library.parent===u.file&&!library.attributes&&
    ts.isStringLiteral(library.moduleSpecifier)&&library.moduleSpecifier.text==='three/webgpu','VENDOR')
  const height=u.pin(pins[6],ts.isImportSpecifier),factory=u.pin(pins[7],ts.isImportSpecifier)
  const ref=target(u.file.fileName,named(u,height,9,6),files)
  check(ref!==entry&&target(u.file.fileName,named(u,factory,1,0),files)===entry&&
    [ref,entry].every(n=>posix.dirname(n)===posix.dirname(u.file.fileName)),'PATH')
  check(!call.questionDotToken&&u.binding(call.expression)===factory&&call.arguments.length===1&&
    call.arguments[0]===spawn&&ts.isArrayLiteralExpression(call.parent)&&
    one(uses(u,factory),'FACTORY')===call.expression,'FACTORY')
  onlyImport(u,factory.parent.parent.parent)
  let parent=call.parent
  while(parent&&!ts.isFunctionLike(parent))parent=parent.parent
  check(parent&&ts.isArrowFunction(parent),'FACTORY')
  const init=settings.initializer
  check(offset.end<settings.getStart()&&literal(offset.initializer)&&ts.isObjectLiteralExpression(init)&&
    init.properties.length===3&&init.properties.every(p=>ts.isPropertyAssignment(p)&&id(p.name))&&
    new Set(init.properties.map(p=>p.name.text)).size===3&&
    init.properties.slice(1).every(p=>literal(p.initializer)),'ORIGIN')
  const field=init.properties[0]
  const start=vector(field.initializer,ns,u)
  check(start.every(literal),'ORIGIN')
  const axis=(node,key)=>dot(node)&&node.name.text===key&&dot(node.expression)&&
    node.expression.name.text===field.name.text&&u.binding(node.expression.expression)===settings
  const [x,y,z]=vector(spawn,ns,u)
  check(axis(x,'x')&&axis(z,'z')&&ts.isBinaryExpression(y)&&y.operatorToken.kind===K.PlusToken&&
    u.binding(y.right)===offset,'AXES')
  const fn=y.left
  check(ts.isCallExpression(fn)&&!fn.questionDotToken&&u.binding(fn.expression)===height&&
    fn.arguments.length===2&&axis(fn.arguments[0],'x')&&axis(fn.arguments[1],'z'),'ELEVATION')
  recordReads(u,settings,field.name.text)
  for(const n of uses(u,offset))noWrite(n)
  return {ref,factory:factory.name.text,wrapper:height.name.text,
    x:Number(start[0].text),z:Number(start[2].text),offset:Number(offset.initializer.text)}
}

// The complete modules also contain unrelated initializers. Only erase types
// on the eight selected value declarations. The ninth statement links the
// wrapper to the exact exported function; no import is ever evaluated.
function programme(host,start,pins){
  const {entry,files}=host
  const root=indexed(entry,files[entry])
  const fn=n=>ts.isFunctionDeclaration(n)&&ts.isSourceFile(n.parent)
  const factory=root.pin(pins[4],fn)
  check(exported(factory,1)===start.factory,'FACTORY')
  const a=indexed(start.ref,files[start.ref])
  const wrapper=a.pin(pins[10],fn)
  check(exported(wrapper,2)===start.wrapper,'WRAPPER')
  const link=a.pin(pins[11],ts.isImportDeclaration)
  const below=target(a.file.fileName,link,files)
  check(below!==start.ref&&below!==entry&&link.end<wrapper.getStart(),'LINK')
  const spec=link.importClause?.namedBindings
  check(spec&&ts.isNamedImports(spec)&&spec.elements.length===1&&
    named(a,spec.elements[0],1,0)===link,'LINK')
  const ret=one(wrapper.body.statements,'FORWARD')
  const c=ret.expression
  check(ts.isReturnStatement(ret)&&c&&ts.isCallExpression(c)&&!c.questionDotToken&&
    a.binding(c.expression)===spec.elements[0]&&c.arguments.length===2&&
    c.arguments.every((n,i)=>a.binding(n)===wrapper.parameters[i]),'FORWARD')

  const b=indexed(below,files[below])
  const values=[18,14,19,17,16,15,13].map(i=>{
    const statement=b.pin(pins[i-1],i===18||i===15?
      n=>ts.isVariableStatement(n)&&ts.isSourceFile(n.parent):fn)
    const exp=[13,14,17,18].includes(i)
    check(exp?pub(statement):!statement.modifiers?.length,'EXPORT')
    if(ts.isVariableStatement(statement)){
      const value=single(statement).initializer
      check(i===18?ts.isObjectLiteralExpression(value)&&value.properties.length===4:
        ts.isArrowFunction(value)&&value.parameters.length===3,'VALUE')
    }else check(statement.body&&!statement.asteriskToken&&!statement.typeParameters&&
      statement.parameters.length===(i===16?3:2),'PARAMETERS')
    return statement
  })
  const base=values.at(-1)
  check(exported(base,2)===spec.elements[0].name.text,'FORWARD')
  check(values.every((s,i)=>i===0||s.getStart()>=values[i-1].end),'ORDER')
  const table=new Set(values.map(n=>ts.isVariableStatement(n)?single(n):n))
  recordReads(b,single(values[0]))
  for(const d of [...table].slice(1)){
    for(const n of uses(b,d))check(ts.isCallExpression(n.parent)&&
      !n.parent.questionDotToken&&n.parent.expression===n,'FUNCTION_READ')
  }
  const names=new Set([wrapper.name.text,...[...table].map(n=>n.name.text)])
  check(names.size===8&&!names.has('Math'),'COLLISION')

  // Any external value reference must resolve to another selected declaration
  // in the *original* module. Local bindings may not hide it or Math.
  for(const s of values){
    function walk(n){
      if(ts.isTypeNode(n))return
      if(id(n)&&!ts.isIdentifierName(n)){
        const decl=b.binding(n)
        if(n.text==='Math')check(!decl,'MATH')
        else check(decl&&(table.has(decl)||
          decl.pos>=s.pos&&decl.end<=s.end&&!names.has(n.text)),'SCOPE')
      }
      ts.forEachChild(n,walk)
    }
    walk(s)
  }
  const selected=[...values,wrapper].map(n=>n.getText()).join('\n')
  check(Buffer.byteLength(selected)<=65536,'SIZE')
  const result=ts.transpileModule(selected,{
    fileName:'sample.ts',reportDiagnostics:true,
    compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,
      newLine:ts.NewLineKind.LineFeed,removeComments:true,verbatimModuleSyntax:true,
      esModuleInterop:false,sourceMap:false,importHelpers:false},
  })
  check(!result.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'ERASURE')
  return result.outputText
}

function inspect(text){
  const file=ts.createSourceFile('sample.js',text,ts.ScriptTarget.ESNext,true,ts.ScriptKind.JS)
  check(file.statements.length===8&&!file.parseDiagnostics.length,'SHAPE')
  const math=new Map(Object.entries({exp:1,max:2,atan2:1,sin:2,hypot:1,min:2,floor:2,imul:3}))
  let internal=0,methods=0,props=0,loops=0
  function walk(n){
    if(ts.isForStatement(n))loops++
    if(dot(n))props++
    if(ts.isCallExpression(n)){
      if(id(n.expression))internal++
      else{
        const p=n.expression
        check(dot(p)&&id(p.expression)&&p.expression.text==='Math'&&
          math.get(p.name.text)>0,'METHOD')
        math.set(p.name.text,math.get(p.name.text)-1)
        methods++
      }
    }
    ts.forEachChild(n,walk)
  }
  walk(file)
  check(internal===12&&methods===14&&props===20&&loops===1,'SHAPE')
  return {internal,methods,props,loops}
}

export function heightSample(host,name,caller,pins,roles){
  return measureHeight(host,name,caller,pins,roles).observation
}

// The bytes stay in the trusted handoff. The proof CLI returns only their digest.
export function measureHeight(host,name,caller,pins,roles){
  check(typeof name==='string'&&name.length<=240&&name===name.normalize('NFKC')&&
    name.endsWith('.tsx')&&name.split('/').every(s=>/^[\p{L}\p{N}_@$-][\p{L}\p{N}_@$. -]*$/u.test(s)&&
      s===s.trim()&&s.toLowerCase()!=='node_modules'),'NAME')
  check(pins.length===19&&new Set(pins).size===17&&pins[8]===pins[10]&&pins[9]===pins[12],'PINS')
  const u=indexed(name,caller)
  const start=origin(u,pins,host.files,host.entry)
  check(start.factory===roles[2],'FACTORY')
  const text=programme(host,start,pins),stats=inspect(text)
  const {x,z,offset}=start
  const {height,vertical,iterations,divisions}=sample(text,start.wrapper,x,z,offset)
  check([x,z,offset,height,vertical].every(Number.isFinite)&&
    Object.is(vertical,height+offset)&&Number.isSafeInteger(iterations)&&iterations>=0&&
    Number.isSafeInteger(divisions)&&divisions>0,'NUMBER')
  const numbers=Buffer.alloc(5*8)
  ;[x,z,height,offset,vertical].forEach((v,i)=>numbers.writeDoubleBE(v,i*8))
  const observation={indices:19,statements:9,modules:2,rounds:2,...stats,iterations,divisions,
    finite:true,coordinates:sha(numbers),algorithm:sha(text)}
  return {observation,numbers}
}
