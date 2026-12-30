// Inventory only. No filesystem resolver, project configuration, output script or launch mode.
import {createHash} from 'node:crypto'
import {isBuiltin} from 'node:module'
import {posix} from 'node:path'
import {tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'

const limit=8_000_000
const extensions=['.ts','.tsx','.js','.jsx']
const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
const plain=o=>!!o&&Object.getPrototypeOf(o)===Object.prototype
class Refusal extends Error {}
function check(value,code='INPUT'){
  if(!value)throw new Refusal('GRAPH_'+code)
}

function pathName(name){
  return typeof name==='string'&&name.length<=240&&name===name.normalize('NFKC')&&
    /^[\p{L}\p{N}_@$-][\p{L}\p{N}_@$. /-]*$/u.test(name)&&
    name.split('/').every(s=>s&&s===s.trim()&&!s.startsWith('.')&&s.toLowerCase()!=='node_modules')
}

function input(text){
  const raw=JSON.parse(text)
  check(plain(raw))
  const dual=Object.hasOwn(raw,'host')
  const fieldsExpected=dual?5:4
  check(Object.keys(raw).length===fieldsExpected&&
    ['aliases','entry','files','sha256'].every(k=>Object.hasOwn(raw,k)))
  const {entry,host,files,sha256,aliases}=raw
  check(plain(files)&&plain(sha256)&&plain(aliases)&&typeof entry==='string'&&
    Object.hasOwn(files,entry))
  if(dual)check(typeof host==='string'&&host!==entry&&Object.hasOwn(files,host))
  const names=Object.keys(files),keys=Object.keys(aliases)
  check(names.length<=128&&keys.length<=128&&Object.keys(sha256).length===names.length,'LIMIT')
  // All three maps are flat. Count separators outside strings to reject duplicate
  // keys at any depth, including escaped forms hidden by JSON.parse.
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'}))if(token.type.label===':')fields++
  check(fields===fieldsExpected+2*names.length+keys.length)
  const unique=new Set()
  for(const name of names){
    const source=files[name]
    check(pathName(name)&&/\.[jt]sx?$/.test(name)&&!name.endsWith('.d.ts')&&
      !unique.has(name.toLowerCase()),'PATH')
    unique.add(name.toLowerCase())
    check(typeof source==='string'&&source.isWellFormed()&&source.trim()&&!source.includes('\0')&&
      Object.hasOwn(sha256,name)&&sha256[name]===hash(source),'PIN')
  }
  unique.clear()
  for(const key of keys){
    check(/^[@~]\//.test(key)&&pathName(key.slice(2))&&!unique.has(key.toLowerCase())&&
      typeof aliases[key]==='string'&&Object.hasOwn(files,aliases[key]),'ALIAS')
    unique.add(key.toLowerCase())
  }
  return raw
}

function relative(name,files){
  // A request outside the sealed tree remains unresolved. Never search above it.
  if(name==='..'||name.startsWith('../'))return
  check(pathName(name),'PATH')
  if(Object.hasOwn(files,name))return name
  if(/\.tsx?$/.test(name))return
  // Never prefer a sibling over a directory entry or guess a TS/TSX substitution.
  const choices=name.endsWith('.js')?[name.slice(0,-3)+'.ts',name.slice(0,-3)+'.tsx']:
    name.endsWith('.jsx')?[name.slice(0,-4)+'.tsx']:
    extensions.flatMap(ext=>[name+ext,name+'/index'+ext])
  const hits=choices.filter(key=>Object.hasOwn(files,key))
  check(hits.length<=1,'AMBIGUOUS')
  return hits[0]
}

// Bind one source at a time, without consulting a package, ambient declarations,
// automatic type roots or a sibling's global scope.
function parse(name,source){
  const file=ts.createSourceFile(name,source,ts.ScriptTarget.ESNext,true)
  check(!file.parseDiagnostics.length,'SYNTAX')
  check(!file.referencedFiles.length&&!file.typeReferenceDirectives.length&&
    !file.libReferenceDirectives.length&&![...file.pragmas.keys()].some(k=>k.startsWith('jsx')),
    'DIRECTIVE')
  const program=ts.createProgram([name],{
    noLib:true,noResolve:true,noEmit:true,types:[],allowJs:true,
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  const bindings=n=>checker.resolveName(n.text,n,ts.SymbolFlags.Value,false)?.declarations??[]
  return {file,bindings}
}

const property=(n,k)=>ts.isPropertyAccessExpression(n)&&!n.questionDotToken&&n.name.text===k
const literal=n=>ts.isStringLiteral(n)&&n.getText().slice(1,-1)===n.text
const relativeRef=s=>/^\.{1,2}\//.test(s)
function fixedWorker(node,bindings){
  const args=node.arguments
  if(args?.length!==1||node.typeArguments||bindings(node.expression).length)return
  const url=args[0]
  if(!ts.isNewExpression(url)||!ts.isIdentifier(url.expression)||url.expression.text!=='URL'||
    bindings(url.expression).length||url.typeArguments||url.arguments?.length!==2)return
  const [ref,base]=url.arguments
  if(literal(ref)&&relativeRef(ref.text)&&ref.text.endsWith('.ts')&&property(base,'url')&&
    ts.isMetaProperty(base.expression)&&base.expression.keywordToken===ts.SyntaxKind.ImportKeyword&&
    base.expression.name.text==='meta')return ref.text
}

function frameCall(call,bindings){
  const expr=call.expression
  if(!call.arguments.length||call.questionDotToken)return false
  const member=property(expr,'useFrame'),id=member?expr.expression:expr
  if(!ts.isIdentifier(id))return false
  const declarations=bindings(id)
  if(declarations.length!==1)return false
  const d=declarations[0]
  if(member){
    if(!ts.isNamespaceImport(d))return false
  }else if(!ts.isImportSpecifier(d)||d.isTypeOnly||(d.propertyName??d.name).text!=='useFrame')
    return false
  const clause=member?d.parent:d.parent.parent
  return !clause.isTypeOnly&&clause.parent.moduleSpecifier.text==='@react-three/fiber'
}

function typeOnly(d){
  if(d.flags&ts.NodeFlags.Ambient)return true
  if(ts.isImportSpecifier(d))return d.isTypeOnly||d.parent.parent.isTypeOnly
  if(ts.isNamespaceImport(d))return d.parent.isTypeOnly
  return ts.isImportClause(d)&&d.isTypeOnly
}

function increment(stats,key,count=1){
  stats[key]=(stats[key]??0)+count
}

// Inspect the emitted module in memory so erased type uses cannot become
// calls. Attribute each use by declaration identity, never local spelling.
function importForms(original,{file,bindings}){
  const explicit=new Set(),imports=new Map(),forms=new Map()
  for(const n of original.statements){
    if(!ts.isImportDeclaration(n))continue
    const list=n.importClause?.namedBindings
    if(list&&ts.isNamedImports(list))for(const d of list.elements)explicit.add(d.name.text)
  }
  for(const n of file.statements){
    if(!(ts.isImportDeclaration(n)||ts.isExportDeclaration(n))||!n.moduleSpecifier)continue
    const ref=n.moduleSpecifier.text
    if(!forms.has(ref))forms.set(ref,{})
    const stats=forms.get(ref)
    if(ts.isExportDeclaration(n)){
      if(n.exportClause?.elements?.length===0)increment(stats,'sideEffects')
      else {increment(stats,'reexports');increment(stats,'opaque')}
      continue
    }
    const clause=n.importClause,list=clause?.namedBindings
    const bind=(d,key,helper=false)=>{
      increment(stats,key)
      imports.set(d,{stats,helper})
    }
    if(clause?.name)bind(clause,'defaults')
    if(list&&ts.isNamespaceImport(list))bind(list,'namespaces')
    else if(list?.elements.length){
      let automatic=false
      for(const d of list.elements){
        const key=(d.propertyName??d.name).text
        const generated=!explicit.has(d.name.text)&&
          (ref==='react/jsx-runtime'&&['jsx','jsxs','Fragment'].includes(key)||
           ref==='react'&&key==='createElement')
        if(generated)automatic=true
        bind(d,'named',generated&&key!=='Fragment')
      }
      if(automatic)increment(stats,'automatic')
    }else if(!clause?.name)increment(stats,'sideEffects')
  }
  const lookup=id=>{
    const decls=bindings(id)
    return decls.length===1?imports.get(decls[0]):undefined
  }
  function use(id){
    const p=id.parent
    const forward=ts.isExportSpecifier(p)&&!p.parent.parent.moduleSpecifier&&
      (p.propertyName??p.name)===id
    if(!forward&&!ts.isShorthandPropertyAssignment(p)&&
       (!ts.isExpressionNode(id)||ts.isIdentifierName(id)))return
    const origin=lookup(id)
    if(!origin)return
    const {stats}=origin
    if(forward){increment(stats,'reexports');increment(stats,'opaque');return}
    let head=id,member=false
    while(true){
      const parent=head.parent
      if(ts.isParenthesizedExpression(parent)){head=parent;continue}
      if(!ts.isPropertyAccessExpression(parent)||parent.expression!==head)break
      if(parent.questionDotToken){increment(stats,'opaque');return}
      head=parent
      member=true
    }
    const parent=head.parent
    if((ts.isCallExpression(parent)||ts.isNewExpression(parent))&&parent.expression===head){
      if(parent.questionDotToken||parent.arguments?.some(ts.isSpreadElement)){
        increment(stats,'opaque')
        return
      }
      increment(stats,ts.isNewExpression(parent)?'constructs':member?'methods':'calls')
    }else if(ts.isCallExpression(parent)&&parent.arguments[0]===head&&
        ts.isIdentifier(parent.expression)&&lookup(parent.expression)?.helper){
      increment(stats,'components')
    }else{
      // Computed access, forwarding and values escaping to another binding
      // do not establish a stable callable interface.
      increment(stats,'opaque')
    }
  }
  function visit(n){
    if(ts.isIdentifier(n))use(n)
    ts.forEachChild(n,visit)
  }
  if(imports.size)visit(file)
  return forms
}

function readSource(name,source,ports){
  const {file,bindings}=parse(name,source)
  const node={types:[],imports:[],workers:[],jsxSites:0,unboundJsx:0,dynamic:0,dynamicWorkers:0,frameSites:0}
  function visit(n){
    check(!ts.isImportEqualsDeclaration(n)&&!(ts.isExportAssignment(n)&&n.isExportEquals),
      'UNSUPPORTED')
    if((ts.isImportDeclaration(n)||ts.isExportDeclaration(n))&&n.moduleSpecifier){
      check(literal(n.moduleSpecifier)&&!n.attributes,'SPECIFIER')
      const clause=n.importClause??n,items=clause.namedBindings??n.exportClause
      if(clause.isTypeOnly||items?.elements?.some(s=>s.isTypeOnly))
        node.types.push(n.moduleSpecifier.text)
    }
    if(ts.isImportTypeNode(n)){
      check(ts.isLiteralTypeNode(n.argument)&&literal(n.argument.literal),'SPECIFIER')
      node.types.push(n.argument.literal.text)
    }
    if(ts.isJsxOpeningElement(n)||ts.isJsxSelfClosingElement(n)||ts.isJsxOpeningFragment(n)){
      node.jsxSites++
      let root=n.tagName
      if(root&&!ts.isJsxNamespacedName(root)){
        while(ts.isPropertyAccessExpression(root))root=root.expression
        if(ts.isIdentifier(root)){
          const intrinsic=root===n.tagName&&(/^[a-z]/.test(root.text)||root.text.includes('-'))
          if(!intrinsic&&bindings(root).every(typeOnly))node.unboundJsx++
        }
      }
    }
    if(ts.isNewExpression(n)&&ts.isIdentifier(n.expression)){
      if(n.expression.text==='Worker'){
        const ref=fixedWorker(n,bindings)
        if(ref)node.workers.push(ref)
        else {node.dynamic++;node.dynamicWorkers++}
      }else if(n.expression.text==='SharedWorker'){node.dynamic++;node.dynamicWorkers++}
    }
    if(ts.isCallExpression(n)){
      const c=n.expression
      if(c.kind===ts.SyntaxKind.ImportKeyword||
        ts.isIdentifier(c)&&['require','importScripts'].includes(c.text)&&!bindings(c).length)
        node.dynamic++
      if(frameCall(n,bindings))node.frameSites++
    }
    ts.forEachChild(n,visit)
  }
  visit(file)
  // Fixed automatic JSX mode. Count actual runtime declarations after erasure,
  // including generated helpers and the side effects of an empty import list.
  const emitted=ts.transpileModule(source,{fileName:name,reportDiagnostics:true,compilerOptions:{
    module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,
    verbatimModuleSyntax:true,removeComments:true,newLine:ts.NewLineKind.LineFeed,
  }})
  check(!emitted.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'SYNTAX')
  check(Buffer.byteLength(emitted.outputText)<=limit,'LIMIT')
  const unit=ports?parse('unit.js',emitted.outputText):undefined
  const js=unit?.file??ts.createSourceFile('unit.js',emitted.outputText,ts.ScriptTarget.ESNext,false)
  if(ports)node.forms=importForms(file,unit)
  check(!js.parseDiagnostics.length,'SYNTAX')
  for(const n of js.statements){
    if((ts.isImportDeclaration(n)||ts.isExportDeclaration(n))&&n.moduleSpecifier)
      node.imports.push(n.moduleSpecifier.text)
  }
  return node
}

function reach(seeds,edges){
  const seen=new Set(seeds)
  for(const item of seen)for(const next of edges(item))seen.add(next)
  return seen
}

// Count cyclic strongly connected components once. A Worker spawn is a
// separate execution context, never an ESM back edge.
function cycles(runtime,edges){
  const paths=new Map()
  for(const key of runtime)paths.set(key,reach(edges(key),edges))
  const counted=new Set()
  let groups=0
  for(const [key,seen] of paths)if(seen.has(key)&&!counted.has(key)){
    groups++
    for(const peer of seen)if(paths.get(peer).has(key))counted.add(peer)
  }
  return groups
}

// IDs are local to this proof, in graph discovery order. A missing local
// module and a package with the same spelling occupy different namespaces.
function recordPort(ids,port,item,ref,kind,key,external){
  const identity=(external?'package:':'local:')+key
  if(!ids.has(identity))ids.set(identity,ids.size+1)
  const id=ids.get(identity)
  const rows=external?port.external:port.missing
  if(!rows.has(id))rows.set(id,{})
  const row=rows.get(id)
  if(kind==='import'){
    increment(row,'imports')
    // Forms are already aggregated per spelling. Multiple declarations from
    // that spelling must contribute their calls just once.
    if(item.forms.has(ref)){
      for(const [k,v] of Object.entries(item.forms.get(ref)))increment(row,k,v)
      item.forms.delete(ref)
    }
  }else increment(row,kind==='worker'?'workers':'types')
}

function portsProof(nodes,roots,closures,dual,proof){
  const records=[]
  let bytes=0
  for(const [i,members] of closures.entries()){
    const dispatch=new Map(),missing=new Map(),external=new Map()
    const stats={role:i===0?'scene':dual&&i===1?'host':'worker',
      dynamic:0,dynamicWorkers:0,unboundJsx:0,frameSites:0,typeEdges:0,typeFiles:0}
    function merge(rows,target,typeFile){
      for(const [id,counts] of rows){
        if(!target.has(id))target.set(id,{id})
        const out=target.get(id)
        if(typeFile){
          if(counts.types)increment(out,'types',counts.types)
          if(counts.imports)increment(out,'viaTypes',counts.imports)
          if(counts.workers)increment(out,'workersViaTypes',counts.workers)
        }else for(const [k,v] of Object.entries(counts))increment(out,k,v)
      }
    }
    // Follow imports below an explicit type edge only for inventory. No
    // Worker dispatch, generated helpers or calls run through that edge.
    const all=reach(members,name=>{
      const n=nodes.get(name)
      return [...n.imports,...n.port.types]
    })
    for(const name of all){
      const {item,port}=nodes.get(name)
      const typeFile=!members.has(name)
      stats.typeEdges+=item.types.length
      merge(port.missing,missing,typeFile)
      merge(port.external,external,typeFile)
      if(typeFile){stats.typeFiles++;continue}
      for(const k of ['dynamic','dynamicWorkers','unboundJsx','frameSites'])stats[k]+=item[k]
      for(const child of port.dispatch){
        const root=roots.indexOf(child,dual?2:1)
        check(root>=0,'ROOT')
        dispatch.set(root,(dispatch.get(root)??0)+1)
      }
    }
    const rows=map=>[...map.values()].sort((a,b)=>a.id-b.id)
    stats.dispatch=[...dispatch].map(([root,sites])=>({root,sites}))
    stats.missing=rows(missing)
    stats.external=rows(external)
    bytes+=Buffer.byteLength(JSON.stringify(stats))
    check(bytes<=limit,'LIMIT')
    records.push(stats)
  }
  return {roots:records,sha256:hash(JSON.stringify(['scene-ports-v1',proof,records]))}
}

function graph({entry,host,files,sha256,aliases},ports){
  const ids=new Map()
  const dual=host!==undefined
  const entries=dual?[entry,host]:[entry]
  const nodes=new Map(),pending=new Set(entries),used=new Set()
  const missingTypes=new Set()
  const totals={bytes:0,typeEdges:0,missingTypes:0,dynamic:0,jsxSites:0,
    jsxRuntime:0,unboundJsx:0,frameSites:0}
  for(const name of pending){
    const item=readSource(name,files[name],ports)
    const port=ports?{types:[],dispatch:[],missing:new Map(),external:new Map()}:undefined
    const imports=[],spawns=new Set(),external=[],missing=[]
    function edge(ref,kind){
      check(ref.length>0&&ref.length<=240&&!isBuiltin(ref)&&!/[:\\%?#\x00-\x1f]/.test(ref),'SPECIFIER')
      let target,key=ref
      if(relativeRef(ref)){
        key=posix.join(posix.dirname(name),ref)
        target=relative(key,files)
      }else if(/^[@~]\//.test(ref)){
        check(pathName(ref.slice(2)),'ALIAS')
        if(Object.hasOwn(aliases,ref)){target=aliases[ref];used.add(ref)}
      }else{
        check(pathName(ref)&&!ref.includes(' '),'SPECIFIER')
        if(ports)recordPort(ids,port,item,ref,kind,key,true)
        if(kind==='import')external.push(ref)
        return
      }
      if(!target){
        if(ports)recordPort(ids,port,item,ref,kind,key,false)
        if(kind==='type'){totals.missingTypes++;missingTypes.add(key)}
        else missing.push(key)
        return
      }
      pending.add(target)
      if(kind==='import')imports.push(target)
      if(kind==='worker'){
        spawns.add(target)
        if(ports)port.dispatch.push(target)
      }
      if(ports&&kind==='type')port.types.push(target)
    }
    for(const ref of item.imports)edge(ref,'import')
    for(const ref of item.types)edge(ref,'type')
    for(const ref of item.workers)edge(ref,'worker')
    totals.typeEdges+=item.types.length
    totals.bytes+=Buffer.byteLength(files[name])
    if(ports)delete item.forms
    nodes.set(name,{item,imports,spawns,external,missing,port})
  }
  check(nodes.size===Object.keys(files).length&&used.size===Object.keys(aliases).length,'UNUSED')
  const edges=name=>nodes.get(name).imports
  function summary(members){
    const externals=new Set(),targets=new Set()
    let localEdges=0,externalEdges=0,workerSites=0,missing=0,outside=0
    for(const name of members){
      const n=nodes.get(name)
      localEdges+=n.imports.length
      externalEdges+=n.external.length
      workerSites+=n.item.workers.length
      missing+=n.missing.length
      for(const ref of n.external)externals.add(ref)
      for(const key of n.missing){
        targets.add(key)
        if(key==='..'||key.startsWith('../'))outside++
      }
    }
    return {count:members.size,localEdges,externalEdges,externalSpecifiers:externals.size,
      workerSites,missing,missingTargets:targets.size,outside}
  }
  // Discovery order follows static imports and sites, not caller map ordering.
  // Each root includes its static imports only. Shared dependency files count
  // once per root and once overall, even when they appear in several realms.
  const runtime=reach(entries,name=>[...nodes.get(name).imports,...nodes.get(name).spawns])
  const workers=new Set()
  for(const name of runtime){
    const {item,spawns,external}=nodes.get(name)
    for(const key of ['dynamic','jsxSites','unboundJsx','frameSites'])totals[key]+=item[key]
    for(const ref of external)if(ref==='react/jsx-runtime')totals.jsxRuntime++
    for(const child of spawns)workers.add(child)
  }
  Object.assign(totals,summary(runtime))
  totals.count=nodes.size
  totals.runtimeFiles=runtime.size
  totals.missingTypeTargets=missingTypes.size
  totals.workerEntries=workers.size
  totals.cycles=cycles(runtime,edges)
  const roots=[...entries,...workers]
  const closures=roots.map(root=>reach([root],edges))
  totals.roots=closures.map(summary)
  if(dual){
    check(!entries.some(root=>workers.has(root)),'ROOT')
    // A file present in three or more closures is still just one shared file.
    // Type-only paths are in the inventory, never in this runtime partition.
    const shared=new Set(),seen=new Set()
    for(const members of closures)for(const name of members){
      if(seen.has(name))shared.add(name)
      else seen.add(name)
    }
    check(seen.size===runtime.size,'ROOT')
    totals.sharedFiles=shared.size
    totals.sceneHostShared=[...closures[0]].filter(name=>closures[1].has(name)).length
    for(const [i,members] of closures.entries()){
      const count=[...members].filter(name=>shared.has(name)).length
      Object.assign(totals.roots[i],{sharedFiles:count,exclusiveFiles:members.size-count})
    }
  }
  const sorted=map=>Object.keys(map).sort().map(key=>[key,map[key]])
  const proof=hash(JSON.stringify([
    dual?'scene-graph-v2':'scene-graph-v1',ts.version,dual?roots:entry,
    sorted(sha256),sorted(aliases),totals,
  ]))
  const result={status:'static',...totals,sha256:proof,executed:false,accepted:false,runnable:false}
  if(ports)result.ports=portsProof(nodes,roots,closures,dual,proof)
  return result
}

async function main(){
  const ports=process.argv.length===3&&process.argv[2]==='--ports-proof'
  check(process.argv.length===2||ports)
  const chunks=[]
  let size=0
  for await(const chunk of process.stdin){
    size+=chunk.length
    check(size<=limit,'LIMIT')
    chunks.push(chunk)
  }
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(Buffer.concat(chunks))
  return graph(input(text),ports)
}

// The in-memory frame linker uses exactly the inventory's path and alias rules.
export function sceneInventory(request){
  const raw=JSON.stringify(request)
  check(Buffer.byteLength(raw)<=limit,'LIMIT')
  const data=input(raw)
  const record=graph(data,true)
  function resolve(name,ref){
    check(Object.hasOwn(data.files,name)&&typeof ref==='string','PATH')
    if(relativeRef(ref))return relative(posix.join(posix.dirname(name),ref),data.files)??null
    if(/^[@~]\//.test(ref))return data.aliases[ref]??null
    return undefined
  }
  return {record,resolve,files:data.files}
}

if(import.meta.main){
  try{process.stdout.write(JSON.stringify(await main()))}
  catch(e){
    process.exitCode=2
    process.stdout.write(JSON.stringify({code:e instanceof Refusal?e.message:'GRAPH_INPUT'}))
  }
}
