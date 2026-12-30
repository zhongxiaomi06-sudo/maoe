// Static, in-memory partition only. The existing compilers receive the original
// text for each Worker. No module loader, emitted code or executable entry point.
import {createHash} from 'node:crypto'
import {posix} from 'node:path'
import ts from '../web/node_modules/typescript/lib/typescript.js'

class Refusal extends Error {}
function check(ok,reason='INPUT'){
  if(!ok)throw new Refusal('DUAL_'+reason)
}
function fields(map,count){
  check(map&&Object.getPrototypeOf(map)===Object.prototype)
  const keys=Reflect.ownKeys(map)
  check(keys.length===count&&keys.every(k=>{
    const d=Object.getOwnPropertyDescriptor(map,k)
    return typeof k==='string'&&d.enumerable&&Object.hasOwn(d,'value')
  }))
  return keys
}

const vendor='three/webgpu'
const literal=n=>ts.isStringLiteral(n)&&n.getText().slice(1,-1)===n.text
const part=s=>/^[\p{L}\p{N}_@$-][\p{L}\p{N}_@$. -]*$/u.test(s)&&
  s===s.trim()&&s.toLowerCase()!=='node_modules'
function local(name){
  return name.length<=240&&name===name.normalize('NFKC')&&name.endsWith('.ts')&&
    !name.endsWith('.d.ts')&&name.split('/').every(part)
}

// Same extension choices as the regular linker restricted to TS-only files.
function resolve(files,name,ref){
  check(/^\.{1,2}\//.test(ref)&&ref.length<=240&&ref===ref.normalize('NFKC'),'IMPORT')
  const segments=ref.split('/')
  if(segments[0]==='.')segments.shift()
  else while(segments[0]==='..')segments.shift()
  check(segments.length&&segments.every(part),'PATH')
  const path=posix.join(posix.dirname(name),ref)
  check(path!=='..'&&!path.startsWith('../'),'PATH')
  const choices=!posix.extname(path)?[path+'.ts',path+'/index.ts']:
    path.endsWith('.js')?[path.slice(0,-3)+'.ts']:[path]
  const hits=choices.filter(s=>Object.hasOwn(files,s))
  check(hits.length===1,'IMPORT')
  return hits[0]
}

// Bind each source locally so ambient declarations and aliases cannot supply
// the globals used by a dispatch. Never consult a tsconfig or another file.
function unit(name,text){
  const file=ts.createSourceFile(name,text,ts.ScriptTarget.ESNext,true)
  check(!file.parseDiagnostics.length&&!file.referencedFiles.length&&
    !file.typeReferenceDirectives.length&&!file.libReferenceDirectives.length,'SYNTAX')
  const program=ts.createProgram([name],{
    noLib:true,noResolve:true,noEmit:true,types:[],moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  const bound=id=>checker.resolveName(id.text,id,ts.SymbolFlags.Value,false)?.declarations??[]
  return {file,bound}
}

function dispatch(node,name,files,bound,allowed){
  const w=node.expression,url=node.arguments?.[0]
  check(node.arguments?.length===1&&!node.typeArguments&&w.getText()==='Worker'&&
    !bound(w).length&&ts.isNewExpression(url)&&ts.isIdentifier(url.expression)&&
    url.expression.getText()==='URL'&&!bound(url.expression).length&&!url.typeArguments&&
    url.arguments?.length===2,'WORKER')
  const [ref,base]=url.arguments
  check(literal(ref)&&ref.text.startsWith('./')&&!ref.text.slice(2).includes('/')&&
    ref.text.endsWith('.ts')&&ts.isPropertyAccessExpression(base)&&!base.questionDotToken&&
    base.name.getText()==='url'&&ts.isMetaProperty(base.expression)&&
    base.expression.keywordToken===ts.SyntaxKind.ImportKeyword&&
    base.expression.name.getText()==='meta','WORKER')
  allowed.add(w)
  allowed.add(url.expression)
  allowed.add(base.expression)
  return resolve(files,name,ref.text)
}

const blocked=new Set(['SharedWorker','importScripts','require','eval','Function'])
const globals=new Set(['window','globalThis','self'])

function memberRead(node){
  if(!ts.isPropertyAccessExpression(node)||node.questionDotToken)return false
  let next=node.parent
  while((ts.isPropertyAccessExpression(next)||ts.isElementAccessExpression(next)||
         ts.isParenthesizedExpression(next))&&next.expression===node){
    node=next
    next=node.parent
  }
  return !ts.isAssignmentTarget(node)&&!ts.isDeleteExpression(next)
}

function scan(files,name,source){
  const {file,bound}=unit(name,source)
  const allowed=new WeakSet(),workers=[],edges=[],namespaces=new Map()
  let vendorTypes=false
  for(const n of file.statements){
    if(!(ts.isImportDeclaration(n)||ts.isExportDeclaration(n))||!n.moduleSpecifier)continue
    check(literal(n.moduleSpecifier)&&!n.attributes,'IMPORT')
    const ref=n.moduleSpecifier.text
    const typeOnly=n.importClause?.isTypeOnly||n.isTypeOnly
    if(ref!==vendor){
      const dep=resolve(files,name,ref)
      if(!typeOnly)edges.push(dep)
    }else if(typeOnly){
      vendorTypes=true
    }else{
      const clause=n.importClause,list=clause?.namedBindings
      check(!clause?.name&&list&&ts.isNamespaceImport(list)&&
        !namespaces.has(list.name.text),'LIBRARY')
      namespaces.set(list.name.text,list)
    }
  }
  function visit(n){
    check(!ts.isImportEqualsDeclaration(n)&&!ts.isImportTypeNode(n)&&
      !(ts.isExportAssignment(n)&&n.isExportEquals)&&!ts.isWithStatement(n)&&
      !(ts.isCallExpression(n)&&n.expression.kind===ts.SyntaxKind.ImportKeyword),'DYNAMIC')
    if((ts.isImportDeclaration(n)||ts.isExportDeclaration(n))&&n.moduleSpecifier)
      check(n.parent===file,'IMPORT')
    if(ts.isNewExpression(n)&&ts.isIdentifier(n.expression)&&n.expression.text==='Worker'){
      workers.push(dispatch(n,name,files,bound,allowed))
    }
    if(ts.isMetaProperty(n)&&n.keywordToken===ts.SyntaxKind.ImportKeyword)check(allowed.has(n),'META')
    if(ts.isIdentifier(n)){
      const p=n.parent
      if(n.text==='Worker'||n.text==='URL'){
        // Type annotations such as Worker[] are erased, not constructor sites.
        check(allowed.has(n)||ts.isTypeReferenceNode(p)&&p.typeName===n,'WORKER')
      }
      check(!blocked.has(n.text),'DYNAMIC')
      const value=!ts.isIdentifierName(n)||ts.isShorthandPropertyAssignment(p)||
        ts.isExportSpecifier(p)&&!p.parent.parent.moduleSpecifier&&(p.propertyName??p.name)===n
      if(globals.has(n.text)&&value)
        check(ts.isPropertyAccessExpression(p)&&p.expression===n&&!p.questionDotToken,'DYNAMIC')
      const ns=namespaces.get(n.text)
      if(ns&&ns.name!==n&&value){
        const declarations=bound(n)
        check(declarations.length===1&&declarations[0]===ns&&
          (ts.isQualifiedName(p)&&p.left===n||p.expression===n&&memberRead(p)),'LIBRARY')
      }
    }
    ts.forEachChild(n,visit)
  }
  visit(file)
  return {edges,workers,library:namespaces.size,vendorTypes}
}

function inspect(files,name){
  const original=scan(files,name,files[name])
  const emitted=ts.transpileModule(files[name],{fileName:name,reportDiagnostics:true,compilerOptions:{
    module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022,verbatimModuleSyntax:true,
    removeComments:true,newLine:ts.NewLineKind.LineFeed,esModuleInterop:false,
  }})
  check(!emitted.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'SYNTAX')
  // Import type is erased. An empty runtime import left by {type T} still loads.
  const runtime=scan(files,name,emitted.outputText)
  for(const key of ['edges','workers'])
    check(JSON.stringify(runtime[key])===JSON.stringify(original[key]),'ERASURE')
  check(runtime.library===original.library,'ERASURE')
  return original
}

function split(request){
  check(fields(request,5).sort().join(',')==='detail,entry,files,mesh,sha256')
  const {entry,mesh,detail,files,sha256}=request
  const names=fields(files,8),roots=[entry,mesh,detail]
  fields(sha256,8)
  check(new Set(roots).size===3&&roots.every(n=>names.includes(n)),'ROOT')
  check(new Set(names.map(n=>n.toLowerCase())).size===8&&names.every(local),'PATH')
  let bytes=0
  for(const n of names){
    const text=files[n]
    check(typeof text==='string'&&text.isWellFormed()&&text.trim()&&!text.includes('\0'),'INPUT')
    bytes+=Buffer.byteLength(text)
    check(bytes<=8_000_000,'LIMIT')
    check(Object.hasOwn(sha256,n)&&sha256[n]===createHash('sha256').update(text).digest('hex'),'PIN')
  }
  const nodes=new Map(names.map(n=>[n,inspect(files,n)]))
  for(const [name,{workers}] of nodes){
    if(name===entry)check(workers.length===2&&workers.includes(mesh)&&workers.includes(detail),'SITES')
    else check(!workers.length,'NESTED')
  }
  const usage=new Map()
  function group(root,count,libraries){
    const seen=new Set(),active=new Set()
    let imports=0
    function visit(n){
      if(seen.has(n))return
      check(!active.has(n),'CYCLE')
      check(n===root||!roots.includes(n),'CROSS')
      active.add(n)
      const node=nodes.get(n)
      imports+=node.library
      for(const next of node.edges)visit(next)
      active.delete(n)
      seen.add(n)
      usage.set(n,(usage.get(n)??0)+1)
    }
    visit(root)
    check(seen.size===count&&imports===libraries,'CLOSURE')
    const select=map=>Object.fromEntries([...seen].sort().map(n=>[n,map[n]]))
    return {entry:root,files:select(files),sha256:select(sha256)}
  }
  const result={host:group(entry,3,1),mesh:group(mesh,3,0),detail:group(detail,6,2)}
  // Twelve memberships across eight units give exactly two shared by all
  // three roots when pairwise overlap and disconnected units are refused.
  for(const [n,node] of nodes){
    const shared=usage.get(n)
    check(shared===1||shared===3,'SHARED')
    if(shared===3||n===mesh)check(!node.vendorTypes&&!node.library,'LIBRARY')
  }
  return result
}

export function partition(request){
  try{
    check(arguments.length===1)
    return split(request)
  }catch(error){
    if(error instanceof Refusal)throw error
    throw new Refusal('DUAL_INPUT')
  }
}
