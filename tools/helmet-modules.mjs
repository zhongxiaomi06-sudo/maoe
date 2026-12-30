// stdin-only static linker. No project filesystem, tsconfig, loader, plugins or execution.
import {isBuiltin} from 'node:module'
import {createHash} from 'node:crypto'
import {posix} from 'node:path'
import {parse,tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {fitPlane} from './helmet-plane.mjs'

const MAX_INPUT=8_000_000, MAX_OUTPUT=16_000_000
const plain=o=>o!==null&&typeof o==='object'&&Object.getPrototypeOf(o)===Object.prototype
const table='__maoeLinkTable'
const reserved=new Set(['module','exports','process','__dirname','__filename','Buffer','global'])
const dynamic=new Set(['require','eval','Function','importScripts'])
// A browser target, independent of the Node version running this tool. These
// are lexical names, not a grant to access a service or a promise that a
// particular browser supports every API.
const globals=new Set(`
  globalThis Infinity NaN undefined isFinite isNaN parseFloat parseInt
  decodeURI decodeURIComponent encodeURI encodeURIComponent escape unescape
  Object Boolean Symbol Number BigInt Math Date String RegExp JSON Reflect Proxy
  Array ArrayBuffer SharedArrayBuffer Atomics DataView Int8Array Uint8Array Uint8ClampedArray
  Int16Array Uint16Array Int32Array Uint32Array BigInt64Array BigUint64Array Float16Array
  Float32Array Float64Array Map Set WeakMap WeakSet WeakRef FinalizationRegistry Promise
  Error AggregateError EvalError RangeError ReferenceError SyntaxError TypeError URIError
  Intl Iterator WebAssembly
  window self document navigator location history screen performance console crypto
  devicePixelRatio innerWidth innerHeight outerWidth outerHeight scrollX scrollY
  visualViewport localStorage sessionStorage indexedDB caches
  setTimeout clearTimeout setInterval clearInterval queueMicrotask requestAnimationFrame
  cancelAnimationFrame requestIdleCallback cancelIdleCallback structuredClone
  addEventListener removeEventListener dispatchEvent getComputedStyle matchMedia
  scroll scrollBy scrollTo alert confirm prompt focus blur atob btoa
  EventTarget Event CustomEvent UIEvent MouseEvent PointerEvent TouchEvent WheelEvent
  KeyboardEvent FocusEvent InputEvent MessageEvent ErrorEvent ProgressEvent
  Node NodeList Element Document DocumentFragment HTMLElement SVGElement
  HTMLInputElement HTMLButtonElement HTMLImageElement HTMLCanvasElement HTMLVideoElement
  HTMLAudioElement HTMLMediaElement DOMParser DOMException DOMRect DOMPoint DOMMatrix
  XMLSerializer MutationObserver ResizeObserver IntersectionObserver CSS customElements
  Image ImageData ImageBitmap createImageBitmap OffscreenCanvas Path2D CanvasRenderingContext2D
  WebGLRenderingContext WebGL2RenderingContext Audio AudioContext OfflineAudioContext
  AudioBuffer FontFace TextEncoder TextDecoder URL URLSearchParams Blob File FileReader
  FormData fetch Request Response Headers AbortController AbortSignal ReadableStream
  WritableStream TransformStream CompressionStream DecompressionStream
`.trim().split(/\s+/))
class Refusal extends Error {}
function check(ok,code='INPUT'){
  if(!ok)throw new Refusal(code)
}

function local(name,data=false){
  return typeof name==='string'&&name.length<=240&&
    /^[\p{L}\p{N}_@$-][\p{L}\p{N}_@$. /-]*$/u.test(name)&&
    (data?name.endsWith('.json'):/\.m?[jt]s$/.test(name))&&
    !/\.d\.(?:ts|mts)$/.test(name)&&
    name.split('/').every(n=>n&&n===n.trim()&&!n.startsWith('.')&&n!=='node_modules')
}

function specifier(ref){
  check(typeof ref==='string'&&ref.length>0&&ref.length<=240,'MODULE')
  check(!ref.startsWith('node:')&&!isBuiltin(ref),'NODE')
  check(!/^(?:[a-zA-Z]+:|\/)/.test(ref)&&!/[\\%?#\x00-\x1f]/.test(ref),'MODULE')
}

function resolve(owner,ref,files,aliases,used){
  specifier(ref)
  if(!/^\.{1,2}\//.test(ref)){
    check(Object.hasOwn(aliases,ref),'ALIAS')
    used.add(ref)
    return aliases[ref]
  }
  const path=posix.join(posix.dirname(owner),ref)
  check(!path.startsWith('../')&&path!=='..'&&!path.startsWith('/'),'PATH')
  if(Object.hasOwn(files,path))return path
  const options=[]
  if(!posix.extname(path)){
    for(const ext of ['.ts','.mts','.js','.mjs']){
      options.push(path+ext,path+'/index'+ext)
    }
  }else if(/\.m?js$/.test(path)){
    // TS projects commonly spell the future runtime .js extension in source.
    options.push(path.slice(0,-2)+'ts')
  }
  const hits=options.filter(name=>Object.hasOwn(files,name))
  check(hits.length,'MISSING')
  check(hits.length===1,'AMBIGUOUS')
  return hits[0]
}

function emit(text,typed){
  const result=ts.transpileModule(text,{
    fileName:typed?'input.ts':'input.js',reportDiagnostics:true,
    compilerOptions:{
      target:ts.ScriptTarget.ES2022,module:typed?ts.ModuleKind.ESNext:ts.ModuleKind.CommonJS,
      newLine:ts.NewLineKind.LineFeed,removeComments:true,verbatimModuleSyntax:true,
      esModuleInterop:false,sourceMap:false,importHelpers:false,
    },
  })
  check(!result.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'SYNTAX')
  check(Buffer.byteLength(result.outputText)<=MAX_OUTPUT,'LIMIT')
  return result.outputText
}

// Check before TS can erase part of a mixed declaration, and again on the
// executable ESM. JSON never participates in alias or extension resolution.
function jsonImports(file){
  const bindings=new Set()
  for(const node of file.statements){
    if(!node.moduleSpecifier?.text?.endsWith('.json'))continue
    const clause=node.importClause
    check(ts.isImportDeclaration(node)&&clause?.name&&!clause.isTypeOnly&&
      !clause.namedBindings&&!node.attributes&&!node.moduleSpecifier.getText(file).includes('\\'),
      'JSON_IMPORT')
    bindings.add(clause.name.text)
  }
  return bindings
}

function eraseTypes(text,withJson){
  const source=ts.createSourceFile('input.ts',text,ts.ScriptTarget.Latest,false)
  check(!source.parseDiagnostics.length,'SYNTAX')
  check(!source.referencedFiles.length&&!source.typeReferenceDirectives.length&&
    !source.libReferenceDirectives.length,'UNSUPPORTED')
  if(withJson)jsonImports(source)
  function visit(node){
    check(!ts.isImportEqualsDeclaration(node)&&!ts.isImportTypeNode(node)&&
      !(ts.isExportAssignment(node)&&node.isExportEquals),'UNSUPPORTED')
    if((ts.isImportDeclaration(node)||ts.isExportDeclaration(node))&&node.moduleSpecifier){
      specifier(node.moduleSpecifier.text)
    }
    if(ts.isCallExpression(node)&&node.expression.kind===ts.SyntaxKind.ImportKeyword)
      check(false,'DYNAMIC')
    if(ts.isIdentifier(node))check(node.text!=='require','DYNAMIC')
    ts.forEachChild(node,visit)
  }
  visit(source)
  return emit(text,true)
}

function syntax(text,sourceType){
  try{return parse(text,{ecmaVersion:'latest',sourceType,allowHashBang:false})}
  catch{throw new Refusal('SYNTAX')}
}

function walk(node,fn,parent){
  fn(node,parent)
  for(const value of Object.values(node)){
    if(Array.isArray(value)){
      for(const sub of value)if(sub?.type)walk(sub,fn,node)
    }else if(value?.type)walk(value,fn,node)
  }
}

function inspect(tree){
  walk(tree,(node,parent)=>{
    check(node.type!=='ImportExpression'&&
      !(node.type==='MetaProperty'&&node.meta.name==='import'),'DYNAMIC')
    if(node.type==='MemberExpression'&&node.computed){
      const key=node.property.value
      check(!dynamic.has(key),'DYNAMIC')
      check(!reserved.has(key),'NODE')
      if(['window','globalThis','self'].includes(node.object.name))
        check(node.property.type==='Literal','DYNAMIC')
    }
    if(node.type!=='Identifier')return
    check(!node.name.startsWith('__maoeLink'),'RESERVED')
    check(!dynamic.has(node.name),'DYNAMIC')
    const property=!parent.computed&&(parent.type==='MemberExpression'&&parent.property===node||
      parent.key===node&&!parent.shorthand)
    if(!property)check(!reserved.has(node.name),'NODE')
  })
}

// Bind only executable ESM after type erasure. Give each unit its own lexical
// environment: a name in a sibling file cannot supply an omitted import.
// Import edges and the symbols they export are verified separately by visit.
function checkBindings(esm,jsonTree,approved,environment=globals){
  const name='closure.mts'
  const file=ts.createSourceFile(name,esm,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const pending=jsonTree?jsonImports(file):new Set()
  if(pending.size)checkJsonExports(jsonTree,pending,approved)
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noEmit:true,noLib:true,noResolve:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  const defaults=[]
  function visit(node){
    if(ts.isIdentifier(node)&&(!environment.has(node.text)||pending.has(node.text))&&!ts.isMetaProperty(node.parent)&&
      !ts.isIdentifierName(node)&&(ts.isInExpressionContext(node)||ts.isExportAssignment(node.parent)||
        ts.isShorthandPropertyAssignment(node.parent))){
      // A shorthand's property symbol does not establish a binding for its
      // value. Resolve the value at the use site, including for destructuring.
      let binding=checker.resolveName(node.text,node,ts.SymbolFlags.Value,false)
      // Parameter expressions cannot see function declarations in the body.
      // TypeScript can return that inner declaration instead of an outer one.
      for(let i=defaults.length-1;i>=0&&binding;i--){
        const fn=defaults[i]
        if(fn.body&&binding.declarations?.every(d=>d.pos>=fn.body.pos&&d.end<=fn.body.end))
          binding=checker.resolveName(node.text,fn.parent,ts.SymbolFlags.Value,false)
      }
      check(binding||environment.has(node.text),'UNBOUND')
      if(pending.has(node.text)&&binding?.declarations?.some(ts.isImportClause))pending.delete(node.text)
    }
    if(ts.isParameter(node))defaults.push(node.parent)
    ts.forEachChild(node,visit)
    if(ts.isParameter(node))defaults.pop()
  }
  visit(file)
  check(!pending.size,'UNUSED')
}

function exportName(node){
  check(node?.type==='Identifier'&&!['__proto__','__esModule'].includes(node.name),'EXPORT')
  return node.name
}

function describe(tree){
  const names=new Set(),imports=[]
  for(const node of tree.body){
    if(node.type==='ExportDefaultDeclaration')names.add('default')
    if(node.type==='ExportNamedDeclaration'){
      for(const spec of node.specifiers)names.add(exportName(spec.exported))
      const d=node.declaration
      if(d?.type==='VariableDeclaration'){
        for(const item of d.declarations)names.add(exportName(item.id))
      }else if(d)names.add(exportName(d.id))
    }
    if(node.type==='ExportAllDeclaration'&&node.exported)names.add(exportName(node.exported))
    if(!node.source)continue
    check(!node.attributes?.length&&node.source.type==='Literal','UNSUPPORTED')
    const required=[]
    for(const item of node.specifiers??[]){
      if(item.type==='ImportDefaultSpecifier')required.push('default')
      else if(item.type==='ImportSpecifier')required.push(exportName(item.imported))
      else if(item.type==='ExportSpecifier')required.push(exportName(item.local))
    }
    const named=node.type==='ImportDeclaration'&&node.specifiers.length===1&&
      node.specifiers[0].type==='ImportSpecifier'
    imports.push({ref:node.source.value,required,localName:named?node.specifiers[0].local.name:null,
      star:node.type==='ExportAllDeclaration'&&!node.exported})
  }
  return {names,imports}
}

// Only the compiler may introduce a literal require. Replace it with an already
// resolved table slot. There is no runtime resolver in the classic script.
function classic(esm,slots){
  const text=emit(esm,false),changes=[],linked=new Set()
  walk(syntax(text,'script'),(node,parent)=>{
    if(node.type==='Identifier'&&node.name==='require'){
      check(parent.type==='CallExpression'&&parent.callee===node&&parent.arguments.length===1,'DYNAMIC')
      const [arg]=parent.arguments
      check(arg.type==='Literal'&&slots.has(arg.value),'DYNAMIC')
      linked.add(arg.value)
      changes.push([parent.start,parent.end,slots.get(arg.value)])
    }
  })
  check(linked.size===slots.size,'UNSUPPORTED')
  const chunks=[]
  let start=0
  for(const [from,to,slot] of changes){
    check(from>=start,'UNSUPPORTED')
    chunks.push(text.slice(start,from),slot===-1?'__maoeLinkApi':table+'['+slot+']')
    start=to
  }
  return chunks.join('')+text.slice(start)
}

// The host supplies approved JSON text separately from executable sources.
// JSON.parse alone discards duplicate keys. Scan the validated tokens too,
// including escaped keys, without interpreting any of the text as source.
function jsonLiteral(text){
  check(typeof text==='string'&&text.isWellFormed(),'JSON_DATA')
  let value
  try{value=JSON.parse(text)}catch{throw new Refusal('JSON_DATA')}
  check(plain(value),'JSON_DATA')
  const stack=[]
  let previous
  for(const token of tokenizer(text,{ecmaVersion:'latest'})){
    const kind=token.type.label
    if(kind==='{'||kind==='['){
      check(stack.length<24,'LIMIT')
      stack.push(kind==='{'?new Set():null)
    }else if(kind==='}'||kind===']')stack.pop()
    else if(kind==='num')check(Math.abs(token.value)<=Number.MAX_SAFE_INTEGER,'JSON_DATA')
    else if(kind==='string'){
      const keys=stack.at(-1)
      const isKey=keys&&(previous==='{'||previous===',')
      const visible=isKey?token.value:token.value.replace(/[\n\r\t]/g,'')
      check(!/[\p{Cc}\p{Cf}\p{Cs}]/u.test(visible),'JSON_DATA')
      if(isKey){
        const key=token.value.normalize('NFKC').toLowerCase()
        check(!keys.has(key)&&!['__proto__','prototype','constructor'].includes(key),'JSON_DATA')
        keys.add(key)
      }
    }
    previous=kind
  }
  return JSON.stringify(text).replaceAll('<','\\u003c').replaceAll('\u2028','\\u2028')
    .replaceAll('\u2029','\\u2029')
}

function jsonPath(owner,ref){
  specifier(ref)
  check(/^\.{1,2}\//.test(ref),'JSON_IMPORT')
  const dir=posix.dirname(owner),path=posix.join(dir,ref)
  const relative=posix.relative('/'+dir,'/'+path)
  check(local(path,true)&&ref===(relative.startsWith('../')?relative:'./'+relative),'PATH')
  return path
}

function checkJsonExports(tree,locals,approved){
  // Block obvious top-level aliases of the entire imported object too.
  // This is an import-shape restriction, not an information-flow boundary.
  const aliases=new Map(),whole=new Set(locals)
  for(const item of tree.body){
    const node=item.type==='ExportNamedDeclaration'?item.declaration:item
    if(node?.type!=='VariableDeclaration')continue
    for(const d of node.declarations){
      if(d.id.type!=='Identifier'||d.init?.type!=='Identifier')continue
      if(!aliases.has(d.init.name))aliases.set(d.init.name,[])
      aliases.get(d.init.name).push(d.id.name)
    }
  }
  for(const name of whole)for(const copy of aliases.get(name)??[])whole.add(copy)
  for(const node of tree.body){
    if(node.type==='ExportNamedDeclaration'&&!node.source){
      check(!node.specifiers.some(s=>whole.has(s.local.name)),'JSON_IMPORT')
      if(node.declaration?.type==='VariableDeclaration'){
        const {kind,declarations}=node.declaration
        for(const d of declarations){
          if(!whole.has(d.init?.name))continue
          check(kind==='const'&&declarations.length===1&&d.id.type==='Identifier'&&
            approved.get(d.init.name)===d.id.name,'JSON_IMPORT')
          approved.delete(d.init.name)
        }
      }
    }
    if(node.type==='ExportDefaultDeclaration')
      check(!whole.has(node.declaration.name),'JSON_IMPORT')
  }
}

// Both Worker modes use the same source pins and isolated static checks.
const workerGlobals=new Set((
  'Infinity NaN undefined isFinite isNaN parseFloat parseInt Object Boolean Symbol Number '+
  'BigInt Math Date String RegExp JSON Array ArrayBuffer DataView Int8Array Uint8Array '+
  'Uint8ClampedArray Int16Array Uint16Array Int32Array Uint32Array BigInt64Array BigUint64Array '+
  'Float32Array Float64Array Map Set WeakMap WeakSet Promise Error AggregateError RangeError '+
  'ReferenceError SyntaxError TypeError console performance structuredClone self postMessage'
).split(' '))
const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')

function inspectWorker(tree,entry){
  const senders=new Set(),assignments=new Set()
  for(const statement of tree.body){
    if(entry)check(!statement.type.startsWith('Export'),'WORKER_ENTRY')
    const e=statement.expression
    if(e?.type==='AssignmentExpression'&&e.operator==='='&&
      e.left.type==='MemberExpression'&&!e.left.computed&&e.left.object.name==='self'&&
      e.left.property.name==='onmessage'&&['ArrowFunctionExpression','FunctionExpression'].includes(e.right.type)&&
      !e.right.generator&&e.right.params.length===1)assignments.add(e.left)
  }
  walk(tree,(node,parent)=>{
    if(node.type==='CallExpression'){
      const c=node.callee
      if(c.type==='Identifier'&&c.name==='postMessage'||c.type==='MemberExpression'&&
        !c.computed&&c.object.name==='self'&&c.property.name==='postMessage'){
        check(entry&&!node.optional&&[1,2].includes(node.arguments.length),'WORKER_API')
        senders.add(c)
      }
    }
    if(node.type!=='Identifier')return
    if(node.name==='self')check(entry&&parent.object===node&&
      (assignments.has(parent)||senders.has(parent)),'WORKER_API')
    if(node.name==='postMessage')check(entry&&(senders.has(node)||senders.has(parent)),'WORKER_API')
    check(!['Worker','SharedWorker','MessageChannel','BroadcastChannel','SharedArrayBuffer',
      'Atomics','WebAssembly','globalThis','WebSocket','fetch','XMLHttpRequest'].includes(node.name),
      'WORKER_API')
  })
  check(!entry||assignments.size===1&&senders.size>0,'WORKER_ENTRY')
}

function workerProof(request){
  check(Object.keys(request).sort().join(',')==='entry,files,sha256,workerProof','WORKER_INPUT')
  const script=compileWorker(request)
  return {status:'static',count:Object.keys(request.files).length,sha256:digest(script),
    bytes:Buffer.byteLength(script),executed:false,accepted:false}
}

// A separate host pipe, never an option on a proof or page bundle.
function workerPipe(request,text){
  check(plain(request)&&Object.keys(request).length===5&&
    ['workerPipe','entry','files','sha256','expected'].every(k=>Object.hasOwn(request,k))&&
    request.workerPipe===true&&typeof request.expected==='string'&&
    /^[0-9a-f]{64}$/.test(request.expected),'WORKER_INPUT')
  // The only nested fields are two flat maps of strings. JSON.parse drops
  // duplicate keys, so also count field separators outside string literals.
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'})){
    if(token.type.label===':')check(++fields<=5+2*128,'WORKER_INPUT')
  }
  check(plain(request.files)&&fields===5+2*Object.keys(request.files).length,'WORKER_INPUT')
  const script=compileWorker(request)
  check(digest(script)===request.expected,'WORKER_OUTPUT_HASH')
  return {script}
}

// Compatibility candidate, verified against the signed public three@0.187.0 tarball.
// These pins identify the complete WebGPU dependency graph and the upstream notice.
// They never stand for an application's original lock file or a runtime permission.
const libraryPins=Object.freeze({
  "LICENSE": "8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc",
  "package.json": "87f2c99a8718e5fdd6f5e51427fde52c6075f2f698ddf8f7b4e162882df93940",
  "build/three.webgpu.js": "eafead3154ec06093f3108bddceab360f048a6fcebd7c085d5aae0ab5404bd25",
  "build/three.core.js": "613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578",
  "build/three.tsl.js": "d8f3cdb8b85b799a5631bd9a8d77e185d88ce1eb1bb051f48b332728a5423e3f"
})
const libraryMembers=new Set(('Vector3 Vector4 Euler Quaternion Matrix4 Sphere Color '+
  'BufferGeometry Float32BufferAttribute').split(' '))

function librarySource(library){
  const paths=Object.keys(libraryPins).sort()
  check(plain(library)&&Object.keys(library).length===paths.length&&paths.every(name=>
    Object.hasOwn(library,name)&&typeof library[name]==='string'&&library[name].isWellFormed()&&
    digest(library[name])===libraryPins[name]),'LIBRARY_PIN')
  const pkg=JSON.parse(library['package.json'])
  check(pkg.name==='three'&&pkg.version==='0.187.0'&&pkg.license==='MIT'&&
    pkg.exports['./webgpu']==='./build/three.webgpu.js','LIBRARY_VERSION')
  return digest(JSON.stringify(paths.map(name=>[name,libraryPins[name]])))
}

function libraryAccess(tree,members=libraryMembers){
  const namespaces=new Map()
  for(const node of tree.body){
    if(node.source?.value!=='three/webgpu')continue
    check(node.type==='ImportDeclaration'&&node.specifiers.length===1&&
      node.specifiers[0].type==='ImportNamespaceSpecifier'&&!node.attributes?.length,'LIBRARY_IMPORT')
    const id=node.specifiers[0].local
    namespaces.set(id.name,{id,used:false})
  }
  if(!namespaces.size)return 0
  // Mark assignment targets before walking their children, including patterns.
  const writes=new WeakSet()
  function mark(node){
    if(!node)return
    if(node.type==='ArrayPattern')node.elements.forEach(mark)
    else if(node.type==='ObjectPattern')node.properties.forEach(p=>mark(p.type==='RestElement'?p:p.value))
    else if(node.type==='RestElement')mark(node.argument)
    else if(node.type==='AssignmentPattern')mark(node.left)
    else if(node.type==='MemberExpression'){
      writes.add(node)
      mark(node.object)
    }
  }
  walk(tree,(node,parent)=>{
    if(['AssignmentExpression','ForInStatement','ForOfStatement'].includes(node.type))mark(node.left)
    if(node.type==='UpdateExpression'||node.type==='UnaryExpression'&&node.operator==='delete')mark(node.argument)
    if(node.type!=='Identifier')return
    const record=namespaces.get(node.name)
    if(!record||node===record.id)return
    if(!parent.computed&&(parent.type==='MemberExpression'&&parent.property===node||
      parent.key===node&&!parent.shorthand))return
    check(parent.type==='MemberExpression'&&parent.object===node&&!writes.has(parent)&&
      !parent.optional&&!parent.computed&&members.has(parent.property.name),'LIBRARY_MEMBER')
    record.used=true
  })
  check([...namespaces.values()].every(n=>n.used),'LIBRARY_UNUSED')
  return namespaces.size
}

function linkLibrary(library,members=libraryMembers){
  // Keep the vendor's own modules private. Each require produced by TS is resolved
  // against an earlier, pinned slot. Expose only the fixed per-role members.
  const modules=new Map(),parts=[]
  for(const name of ['three.core.js','three.tsl.js','three.webgpu.js']){
    const text=library['build/'+name],tree=syntax(text,'module')
    const {names,imports}=describe(tree),slots=new Map()
    for(const {ref,required} of imports){
      const dep=modules.get(ref)
      check(dep&&required.every(k=>dep.names.has(k)),'LIBRARY_EDGE')
      slots.set(ref,dep.index)
    }
    if(name==='three.webgpu.js')check([...members].every(k=>names.has(k)),'LIBRARY_EXPORT')
    modules.set('./'+name,{names,index:modules.size})
    parts.push('(function(exports){\n',classic(text,slots),'\n})(',
      table,'[',String(modules.size-1),']=Object.create(null));\n')
  }
  const view=[...members].map(k=>k+':'+table+'[2].'+k).join(',')
  const notice=library.LICENSE.replaceAll('*/','* /')
  return '/*\n'+notice+'\n*/\nconst __maoeLinkApi=(()=>{const '+table+'=[];\n'+
    parts.join('')+'return Object.freeze({'+view+'})})();\n'
}

// The private pipe only releases the exact script measured by the proof path.
// Both modes share the same compiler, source pins, member checks and notice.
function libraryWorker(request,text,pipe){
  const keys=['entry','files','sha256','library',
    ...(pipe?['workerPipe','expected']:['workerProof'])]
  check(plain(request)&&Object.keys(request).length===keys.length&&
    keys.every(k=>Object.hasOwn(request,k))&&plain(request.files)&&plain(request.sha256),
    'WORKER_INPUT')
  if(pipe)check(request.workerPipe===true&&typeof request.expected==='string'&&
    /^[0-9a-f]{64}$/.test(request.expected),'WORKER_INPUT')
  else check(request.workerProof===true,'WORKER_INPUT')
  const librarySha256=librarySource(request.library)
  // The three nested objects must be flat string maps. Reject duplicate JSON keys.
  const fixed=keys.length+Object.keys(libraryPins).length
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'}))
    if(token.type.label===':')check(++fields<=fixed+2*128,'WORKER_INPUT')
  check(fields===fixed+2*Object.keys(request.files).length,'WORKER_INPUT')
  const script=compileWorker(request,request.library)
  if(pipe){
    check(digest(script)===request.expected,'WORKER_OUTPUT_HASH')
    return {script}
  }
  return {status:'static',count:Object.keys(request.files).length,sha256:digest(script),
    librarySha256,libraryModules:3,bytes:Buffer.byteLength(script),executed:false,accepted:false}
}

function compileWorker({entry,files,sha256},library){
  check(plain(files)&&plain(sha256)&&Object.keys(files).length<=128&&
    Object.keys(files).length===Object.keys(sha256).length,'WORKER_INPUT')
  for(const [name,source] of Object.entries(files)){
    check(local(name)&&name.endsWith('.ts')&&typeof source==='string'&&source.isWellFormed()&&
      Object.hasOwn(sha256,name)&&sha256[name]===digest(source),'WORKER_HASH')
  }
  return bundle({entry,files},true,library)
}

// A single optional diagnostic entry shares the original physics graph. It
// is only reachable through a dedicated proof call. Never load the TS image
// loader, or add the unused page images to the executable namespace.
function drawingEntry(drawing,tree,name,files,entry,scene){
  check(!tree.body.some(n=>n.type==='ExportAllDeclaration'),'ATLAS_EXPORTS')
  const functions=tree.body.filter(n=>n.type==='ExportNamedDeclaration')
    .map(n=>n.declaration)
  check(functions.length===2&&functions.every(f=>f?.type==='FunctionDeclaration'&&
    f.id&&!f.async&&!f.generator),'ATLAS_EXPORTS')
  const bind=functions.find(f=>f.params.length===1),paint=functions.find(f=>f.params.length===5)
  check(bind?.params[0].type==='Identifier'&&paint?.params.slice(0,2).every(p=>p.type==='Identifier')&&
    paint.params.slice(2).every(p=>p.type==='AssignmentPattern'&&p.left.type==='Identifier')&&
    typeof paint.params[2].right.value==='boolean'&&
    typeof paint.params[3].right.value==='string'&&paint.params[4].right.type==='Identifier',
    'ATLAS_PARAMETERS')
  const edges=new Map([[entry,4],[scene,2]])
  const height=paint.params[4].right.name
  check(!paint.params.some(p=>(p.left??p).name===height),'ATLAS_PARAMETERS')
  for(const n of tree.body.filter(n=>n.type==='ImportDeclaration')){
    const target=resolve(name,n.source.value,files,{},new Set())
    check(edges.get(target)===n.specifiers.length&&n.specifiers.every(s=>s.type==='ImportSpecifier')&&
      new Set(n.specifiers.map(s=>exportName(s.imported))).size===n.specifiers.length,
      'ATLAS_IMPORT')
    if(target===entry){
      const symbol=n.specifiers.find(s=>s.local.name===height)
      check(symbol,'ATLAS_PARAMETERS')
      check(drawing.heights.has(exportName(symbol.imported)),'ATLAS_HEIGHT')
    }
    edges.delete(target)
  }
  check(!edges.size,'ATLAS_IMPORT')
  const assignment=bind.body.body[0]?.expression
  check(bind.body.body.length===1&&assignment?.type==='AssignmentExpression'&&
    assignment.operator==='='&&assignment.left.type==='Identifier'&&
    assignment.right.type==='Identifier'&&assignment.right.name===bind.params[0].name&&
    assignment.left.name!==assignment.right.name,'ATLAS_BIND')
  const receiver=assignment.left.name
  const declarations=tree.body.filter(n=>n.type==='VariableDeclaration'&&n.kind==='let')
    .flatMap(n=>n.declarations.filter(d=>d.id.type==='Identifier'&&d.id.name===receiver))
  check(declarations.length===1,'ATLAS_BIND')
  let reads=0
  walk(tree,(n,p)=>{
    if(n.type!=='Identifier'||n.name!==receiver||
       n===assignment.left||n===declarations[0].id)return
    if(p.type==='MemberExpression'&&!p.computed&&p.object===n){
      check(drawing.keys.includes(p.property.name),'ATLAS_KEY')
      reads++
      return
    }
    if(p.type==='UnaryExpression'&&p.operator==='!'&&p.argument===n)return
    if(!p.computed&&(p.type==='MemberExpression'&&p.property===n||
      p.key===n&&!p.shorthand))return
    check(false,'ATLAS_RECEIVER')
  })
  check(reads>0,'ATLAS_KEY')
  drawing.bind=bind.id.name
  drawing.paint=paint.id.name
}

async function atlasProof(input,pipe=false){
  check(plain(input)&&plain(input.drawing),'ATLAS_INPUT')
  const {drawing,...base}=input
  const {path,source,sha256,resources,resourceSha256,rows}=drawing
  check(Object.keys(drawing).length===6&&local(path)&&path.endsWith('.ts')&&
    typeof source==='string'&&source.isWellFormed()&&digest(source)===sha256&&
    plain(base.json)&&Object.keys(base.json).length===7&&plain(base.constants)&&
    Object.keys(base.constants).length===6&&plain(base.files)&&Object.keys(base.files).length===2&&
    Object.hasOwn(base.files,base.entry)&&Object.hasOwn(base.files,base.scene)&&
    !Object.hasOwn(base.files,path)&&plain(base.aliases)&&!Object.keys(base.aliases).length&&
    !Object.hasOwn(base,'plane')&&!Object.hasOwn(base,'factory'),'ATLAS_INPUT')
  const {atlas}=await import('./helmet-atlas.mjs')
  let binding
  try{binding=atlas(resources,resourceSha256,rows)}
  catch(error){check(false,/^ATLAS_[A-Z_]{1,35}$/.test(error.message)?error.message:'ATLAS_INPUT')}
  const original=digest(bundle(base).script)
  const view={path,keys:binding.keys}
  const next={...base,files:{...base.files,[path]:source}}
  const {script}=bundle(next,false,undefined,view)
  const proof={original,atlas:binding.proof,linked:digest(script),bytes:Buffer.byteLength(script)}
  return pipe?{...proof,script}:proof
}

// Only the controller's surface observation can select this profile. It
// never accepts an entry symbol, transform or library API from the caller.
const surfaceProfile=Symbol('surface')
const surfaceMembers=Object.freeze(['DataTexture','RGBAFormat','UnsignedByteType',
  'LinearFilter','ClampToEdgeWrapping','NoColorSpace'])
const surfaceGlobals=('Math Infinity NaN Float32Array Uint8Array Uint16Array Uint32Array '+
  'Int8Array Int16Array Int32Array Map Set Array').split(' ')

function generator(tree){
  const unit=tree.body.filter(s=>s.source?.value==='three/webgpu')
  check(unit.length===1&&unit[0].type==='ImportDeclaration'&&unit[0].specifiers.length===1&&
    unit[0].specifiers[0].type==='ImportNamespaceSpecifier','SURFACE_NAMESPACE')
  const api=unit[0].specifiers[0].local.name
  const free=tree.body.map(s=>s.type==='ExportNamedDeclaration'&&s.declaration)
    .filter(f=>f?.type==='FunctionDeclaration'&&!f.async&&!f.generator&&f.params.length===0)
  check(free.length===1&&/^[A-Za-z_$][\w$]{0,79}$/.test(free[0].id.name)&&
    !['__proto__','constructor','prototype','__esModule','default'].includes(free[0].id.name),
    'SURFACE_ENTRY')
  const member=n=>n?.type==='MemberExpression'&&n.object.type==='Identifier'&&
    n.object.name===api&&!n.computed&&!n.optional?n.property.name:null
  const seen=[]
  walk(tree,(n,parent)=>{
    const property=member(n)
    if(!property)return
    seen.push(property)
    if(property!=='DataTexture')return
    const args=parent.arguments
    check(parent.type==='NewExpression'&&parent.callee===n&&args.length===5&&
      args[0].type==='Identifier'&&args[1].type==='Identifier'&&args[2].type==='Identifier'&&
      args[1].name===args[2].name&&member(args[3])==='RGBAFormat'&&member(args[4])==='UnsignedByteType'&&
      n.start>free[0].body.start&&n.end<free[0].body.end,'SURFACE_CONSTRUCTOR')
  })
  check(seen.length===6&&surfaceMembers.every(k=>seen.includes(k)),'SURFACE_API')
  return free[0].id.name
}

function surfaceGraph(request){
  const {files,sha256,surface}=request
  check(plain(files)&&plain(sha256)&&plain(surface)&&Object.keys(files).length===8&&
    Object.keys(sha256).length===8&&Object.keys(surface).sort().join()==='entry,files,sha256'&&
    plain(surface.files)&&plain(surface.sha256)&&Object.keys(surface.files).length===2&&
    Object.keys(surface.sha256).length===2&&Object.hasOwn(surface.files,surface.entry),
    'SURFACE_INPUT')
  const all=Object.create(null),labels=new Set(),pins={}
  for(const pair of [request,surface]){
    for(const [path,text] of Object.entries(pair.files)){
      check(local(path)&&path.endsWith('.ts')&&typeof text==='string'&&text.isWellFormed()&&
        Object.hasOwn(pair.sha256,path)&&digest(text)===pair.sha256[path],'SURFACE_PIN')
      const key=path.normalize('NFKC').toLowerCase()
      check(!labels.has(key),'SURFACE_OVERLAP')
      labels.add(key); all[path]=text
    }
  }
  const graph=new Map(),picked={}
  let imports=0,make
  function visit(path){
    if(graph.has(path))return
    const tree=syntax(eraseTypes(all[path]),'module')
    const scanned=describe(tree),to=new Set()
    graph.set(path,{count:scanned.names.size,to})
    picked[path]=all[path]; pins[path]=digest(all[path])
    check(graph.size<=5&&!tree.body.some(n=>n.type==='ExportDefaultDeclaration'||
      n.type==='ExportAllDeclaration'||n.type==='ExportNamedDeclaration'&&n.source),
      'SURFACE_GRAPH')
    if(path===surface.entry)make=generator(tree)
    for(const node of tree.body){
      if(node.type!=='ImportDeclaration')continue
      const spec=node.source.value
      if(spec==='three/webgpu'){
        check(path===surface.entry,'SURFACE_NAMESPACE')
        continue
      }
      check(node.specifiers.length&&node.specifiers.every(n=>n.type==='ImportSpecifier'),
        'SURFACE_IMPORT')
      const other=resolve(path,spec,all,{},new Set())
      check(!to.has(other),'SURFACE_EDGE')
      to.add(other)
      imports+=node.specifiers.length
      visit(other)
    }
  }
  visit(surface.entry)
  const root=surface.entry,peer=Object.keys(surface.files).find(p=>p!==root)
  const prior=[...graph.keys()].filter(k=>Object.hasOwn(files,k))
  const byCount=n=>prior.find(k=>graph.get(k).count===n)
  const c=byCount(3),d=byCount(34),e=byCount(7)
  function edges(k,n,targets){
    const item=graph.get(k)
    return item&&item.count===n&&item.to.size===targets.length&&targets.every(t=>item.to.has(t))
  }
  check(prior.length===3&&graph.size===5&&imports===14&&edges(root,7,[peer,d,e])&&
    edges(peer,8,[c,d,e])&&edges(c,3,[])&&edges(d,34,[e])&&edges(e,7,[]),
    'SURFACE_GRAPH')
  return {files:picked,entry:root,pins,make,shared:d}
}

// Only the shared table unit in the verified five-module graph contains
// instance code. Resolve every receiver through its lexical method body,
// never by searching for a nearby class name or rewriting source text.
// Permit exactly the same-module inheritance edge verified on the shared
// table. Never import, compute or instantiate a parent to inspect it.
function surfaceInheritance(tree,parents,classes,usage,edges,supers,allow){
  allow(edges.length===1&&supers.length===1&&classes.size===2)
  const child=edges[0],base=[...classes].find(cls=>cls!==child)
  for(const cls of [base,child]){
    const statement=parents.get(cls)
    allow(cls?.type==='ClassDeclaration'&&cls.id?.type==='Identifier'&&
      statement?.type==='ExportNamedDeclaration'&&parents.get(statement)===tree)
  }
  allow(base.end<child.start&&!base.superClass&&child.superClass?.type==='Identifier'&&
    child.superClass.name===base.id.name&&usage.get(base).join()==='6,9,0'&&
    usage.get(child)?.join()==='1,0,1')
  const ctor=child.body.body.find(m=>m.kind==='constructor')?.value
  allow(ctor?.params.length===1&&ctor.params[0].type==='Identifier'&&ctor.body.body.length===2)
  const [first,last]=ctor.body.body
  const call=first.expression,assign=last.expression
  allow(first.type==='ExpressionStatement'&&call?.type==='CallExpression'&&
    call.callee===supers[0]&&call.arguments.length===0&&!call.optional&&
    last.type==='ExpressionStatement'&&assign?.type==='AssignmentExpression'&&
    assign.operator==='='&&assign.left.type==='MemberExpression'&&
    assign.left.object.type==='ThisExpression'&&assign.right.type==='Identifier'&&
    assign.right.name===ctor.params[0].name)
  const named=n=>n?.type==='Identifier'&&(n.name===base.id.name||n.name===child.id.name)
  function target(n){
    allow(!named(n))
    if(n.type==='ObjectPattern')for(const p of n.properties)target(p.value||p.argument)
    if(n.type==='ArrayPattern')for(const v of n.elements)if(v)target(v)
    if(n.type==='AssignmentPattern')target(n.left)
    if(n.type==='RestElement')target(n.argument)
  }
  walk(tree,n=>{
    if(n.type==='AssignmentExpression'||n.type==='ForOfStatement'||n.type==='ForInStatement')
      target(n.left)
    if(n.type==='UpdateExpression')target(n.argument)
  })
}

function surfaceAccess(tree,shared){
  const parents=new WeakMap(),classes=new Set(),usage=new Map()
  const edges=[],supers=[]
  let reads=0,calls=0,writes=0,constructors=0
  const allow=ok=>check(ok,'SURFACE_ACCESS')
  walk(tree,(n,parent)=>{
    parents.set(n,parent)
    if(n.superClass&&(n.type==='ClassDeclaration'||n.type==='ClassExpression'))edges.push(n)
    if(n.type==='Super')supers.push(n)
    if(n.type==='MemberExpression'){
      const property=n.computed?n.property.value:n.property.name
      allow(!(property==='random'&&n.object.name==='Math')&&
        !['__proto__','constructor','prototype'].includes(property))
    }
    allow(n.type!=='MetaProperty')
    if(n.type!=='ThisExpression')return
    allow(shared&&parent.type==='MemberExpression'&&parent.object===n&&
      !parent.computed&&!parent.optional&&parent.property.type==='Identifier')
    const use=parents.get(parent)
    let body=parent,fn
    for(;;){
      fn=parents.get(body)
      allow(fn&&!['Program','ArrowFunctionExpression','ClassBody','StaticBlock'].includes(fn.type))
      if(fn.type==='FunctionExpression'||fn.type==='FunctionDeclaration')break
      body=fn
    }
    const method=parents.get(fn),group=parents.get(method),owner=parents.get(group)
    allow(fn.type==='FunctionExpression'&&fn.body===body&&!fn.async&&!fn.generator&&
      method.type==='MethodDefinition'&&method.value===fn&&!method.static&&!method.computed&&
      ['constructor','method'].includes(method.kind)&&group?.type==='ClassBody'&&
      owner?.type==='ClassDeclaration')
    const outer=parents.get(owner)
    allow(outer===tree||outer.type==='ExportNamedDeclaration'&&parents.get(outer)===tree)
    classes.add(owner)
    if(!usage.has(owner))usage.set(owner,[0,0,0])
    if(method.kind==='constructor')constructors++
    if(use.type==='CallExpression'&&use.callee===parent){
      allow(!use.optional)
      usage.get(owner)[1]++
      calls++
    }else if(use.type==='AssignmentExpression'&&use.left===parent){
      allow(use.operator==='=')
      usage.get(owner)[2]++
      writes++
    }else{
      allow(!['UpdateExpression','NewExpression','TaggedTemplateExpression','AssignmentPattern',
        'ArrayPattern','ObjectPattern','RestElement','ForOfStatement','ForInStatement'].includes(use.type)&&
        !(use.type==='UnaryExpression'&&use.operator==='delete'))
      usage.get(owner)[0]++
      reads++
    }
  })
  if(edges.length||supers.length){
    allow(shared)
    surfaceInheritance(tree,parents,classes,usage,edges,supers,allow)
  }
  // A data-only synthetic graph remains valid. A partial receiver profile
  // cannot grant extra capabilities to any newly supplied source.
  allow(!classes.size||classes.size===2&&constructors===1&&reads===7&&calls===9&&writes===1)
  return true
}

export function surfaceData(request){
  try{
    check(arguments.length===1&&plain(request)&&
      Object.keys(request).sort().join()==='files,library,sha256,surface'&&
      Buffer.byteLength(JSON.stringify(request))<=8_151_024,'SURFACE_INPUT')
    const library=librarySource(request.library)
    const {files,entry,pins,make,shared}=surfaceGraph(request)
    const {script}=bundle({files,entry},false,request.library,undefined,{
      kind:surfaceProfile,make,members:new Set(surfaceMembers),environment:new Set(surfaceGlobals),
      inspect:(tree,name)=>surfaceAccess(tree,name===shared),
    })
    const binding=digest(JSON.stringify(['surface',3,library,entry,
      Object.keys(pins).sort().map(p=>[p,pins[p]]),make,surfaceMembers,digest(script)]))
    return {library,binding,script}
  }catch(e){
    const code=e instanceof Refusal?e.message:'INPUT'
    throw Error(/^SURFACE_[A-Z_]{1,36}$/.test(code)?code:
      (/^[A-Z_]{1,32}$/.test(code)?'SURFACE_'+code:'SURFACE_LINK'))
  }
}

function bundle(input,worker=false,library,drawing,host){
  const surface=host?.kind===surfaceProfile
  check(plain(input)&&Object.keys(input).every(k=>['files','entry','aliases','scene','factory','json','constants','plane'].includes(k)))
  const {files,entry,aliases={},scene,factory,json,constants}=input
  if(host)check(!worker&&library&&!drawing&&Object.keys(input).sort().join(',')==='entry,files'
    &&Object.keys(files).length===(surface?5:3),'HOST_SCOPE')
  check(plain(files)&&plain(aliases)&&local(entry)&&Object.hasOwn(files,entry))
  check(json===undefined||plain(json)&&Object.keys(json).length>0,'JSON_DATA')
  if(constants!==undefined){
    check(json&&plain(constants)&&Object.keys(constants).length>0,'JSON_BINDING')
    for(const [key,rule] of Object.entries(constants)){
      check(Object.hasOwn(json,key)&&plain(rule)&&Object.keys(rule).length===2&&
        local(rule.owner)&&Object.hasOwn(files,rule.owner)&&
        typeof rule.name==='string'&&/^[a-zA-Z_$][\w$]{0,79}$/.test(rule.name)&&
        !['__proto__','prototype','constructor','__esModule','default'].includes(rule.name),'JSON_BINDING')
    }
  }
  const unmatched=new Set(Object.keys(constants??{}))
  if(scene!==undefined)check(local(scene)&&scene!==entry&&Object.hasOwn(files,scene),'SCENE')
  if(input.plane!==undefined)
    check(!worker&&!library&&!factory&&!json&&!constants&&scene?.endsWith('.ts'),'PLANE_SCOPE')
  if(factory!==undefined){
    check(plain(factory)&&Object.keys(factory).length===2&&
      typeof factory.package==='string'&&typeof factory.export==='string'&&
      /^(?:@[a-z0-9][a-z0-9_-]{0,60}\/)?[a-z0-9][a-z0-9_.-]{0,100}$/.test(factory.package)&&
      !Object.hasOwn(aliases,factory.package)&&!(json&&factory.package.endsWith('.json'))&&
      /^[a-zA-Z_$][\w$]{0,79}$/.test(factory.export)&&
      !['__proto__','prototype','constructor','__esModule','default'].includes(factory.export),'FACTORY_BINDING')
    specifier(factory.package)
  }
  const names=Object.keys(files),keys=Object.keys(aliases),dataNames=Object.keys(json??{})
  check(names.length+dataNames.length<=128&&keys.length<=128,'LIMIT')
  const canonical=new Set()
  for(const name of [...names,...dataNames]){
    const key=name.normalize('NFKC').toLowerCase()
    const data=!Object.hasOwn(files,name)
    check(local(name,data)&&!canonical.has(key),'PATH')
    canonical.add(key)
    if(data)continue
    const source=files[name]
    check(typeof source==='string'&&source.isWellFormed()&&source.trim()&&!source.includes('\0'))
  }
  for(const key of keys){
    specifier(key)
    check(!(json&&key.endsWith('.json'))&&/^[@a-zA-Z0-9][@a-zA-Z0-9_./-]*$/.test(key)&&
      key.split('/').every(k=>k&&!k.startsWith('.')&&k!=='node_modules')&&
      local(aliases[key])&&Object.hasOwn(files,aliases[key]),'ALIAS')
  }
  const active=new Set(),done=new Map(),used=new Set()
  const output=['(function(){"use strict";const '+table+'=[];\n']
  let bound=false
  let size=0
  function dataSlot(path){
    check(Object.hasOwn(json,path),'MISSING')
    if(!done.has(path)){
      const literal=jsonLiteral(json[path])
      output.push(table+'.push(Object.freeze({default:JSON.parse('+literal+')}));\n')
      done.set(path,{index:done.size})
    }
    return done.get(path).index
  }
  function visit(name){
    if(done.has(name))return done.get(name)
    check(!active.has(name),'CYCLE')
    active.add(name)
    let source=files[name]
    if(input.plane!==undefined&&name===scene){
      try{source=fitPlane(source,input.plane)}catch(e){
        check(false,/^PLANE_[A-Z_]+$/.test(e.message)?e.message:'PLANE_INPUT')
      }
    }
    const esm=/\.m?ts$/.test(name)?eraseTypes(source,json):source
    const tree=syntax(esm,'module')
    inspect(tree)
    if(worker)inspectWorker(tree,name===entry)
    if(host)check((surface?host.inspect(tree,name):host.inspect(esm,name===entry))===true,'HOST_PROFILE')
    if(library&&libraryAccess(tree,host?.members))bound=true
    const {names,imports}=describe(tree)
    if(drawing&&name===entry){
      // Pin the physical viewport without altering the original module bytes.
      drawing.heights=new Set()
      for(const n of tree.body){
        const d=n.type==='ExportNamedDeclaration'&&n.declaration
        if(d?.type!=='VariableDeclaration'||d.kind!=='const')continue
        for(const item of d.declarations)
          if(item.id.type==='Identifier'&&item.init?.type==='Literal'&&item.init.value===515)
            drawing.heights.add(item.id.name)
      }
    }
    if(drawing&&drawing.path===name){
      check(names.size===2,'ATLAS_EXPORTS')
      drawingEntry(drawing,tree,name,files,entry,scene)
    }
    const slots=new Map(),stars=new Map(),approved=new Map(),exposed=new Set()
    if(constants)for(const node of tree.body){
      if(node.type!=='ImportDeclaration'||!node.source.value.endsWith('.json'))continue
      const key=jsonPath(name,node.source.value)
      if(!Object.hasOwn(constants,key)||constants[key].owner!==name)continue
      check(unmatched.delete(key)&&node.specifiers.length===1&&
        node.specifiers[0].type==='ImportDefaultSpecifier','JSON_BINDING')
      approved.set(node.specifiers[0].local.name,constants[key].name)
      exposed.add(constants[key].name)
    }
    for(const {ref,required,star,localName} of imports){
      if(library&&ref==='three/webgpu'){
        slots.set(ref,-1)
        continue
      }
      if(json&&ref.endsWith('.json')){
        slots.set(ref,dataSlot(jsonPath(name,ref)))
        continue
      }
      if(factory&&ref===factory.package){
        check(localName&&required[0]===factory.export,'FACTORY_BINDING')
        for(const node of tree.body){
          if(node.type==='ExportNamedDeclaration'&&!node.source)
            check(!node.specifiers.some(s=>s.local.name===localName),'FACTORY_BINDING')
          if(node.type==='ExportDefaultDeclaration')
            check(node.declaration.type!=='Identifier'||node.declaration.name!==localName,'FACTORY_BINDING')
        }
        bound=true
        slots.set(ref,-1)
        continue
      }
      const dep=visit(resolve(name,ref,files,aliases,used))
      if(dep.exposed.size)for(const node of tree.body){
        if(node.source?.value!==ref)continue
        check(node.type!=='ExportAllDeclaration'&&!(node.type==='ExportNamedDeclaration'&&
          node.specifiers.some(s=>dep.exposed.has(s.local.name))),'JSON_BINDING')
      }
      check(required.every(symbol=>dep.names.has(symbol)),'EXPORT')
      if(star)for(const symbol of dep.names){
        if(symbol==='default'||names.has(symbol))continue
        check(!stars.has(symbol)||stars.get(symbol)===dep.index,'EXPORT')
        stars.set(symbol,dep.index)
      }
      slots.set(ref,dep.index)
    }
    for(const symbol of stars.keys())names.add(symbol)
    checkBindings(esm,json&&tree,approved,host?host.environment:worker?workerGlobals:globals)
    check(approved.size===0,'JSON_BINDING')
    const body=classic(esm,slots)
    size+=Buffer.byteLength(body)
    check(size<=MAX_OUTPUT,'LIMIT')
    output.push(
      '(function(){const __maoeLinkRaw=Object.create(null),__maoeLinkView=Object.create(null);\n',
      '(function(exports){\n',body,'\n})(__maoeLinkRaw);\n',
      'for(const key of Object.keys(__maoeLinkRaw))Object.defineProperty(__maoeLinkView,key,',
      '{enumerable:true,get:()=>__maoeLinkRaw[key]});',
      table+'.push(Object.freeze(__maoeLinkView));})();\n',
    )
    const dep={index:done.size,names,exposed}
    done.set(name,dep)
    active.delete(name)
    return dep
  }
  const main=visit(entry)
  if(worker){
    check(!main.names.size&&done.size===names.length,'WORKER_SCOPE')
    if(library){
      check(bound,'LIBRARY_UNUSED')
      output.splice(1,0,linkLibrary(library))
    }
    const script=output.join('')+'})();\n'
    check(Buffer.byteLength(script)<=MAX_OUTPUT,'LIMIT')
    syntax(script,'script')
    return script
  }
  check(main.names.size>0,'EXPORT')
  if(host){
    check(bound&&main.names.size===(surface?7:3),'HOST_EXPORT')
    if(surface)check(main.names.has(host.make),'SURFACE_ENTRY')
    output.splice(1,0,linkLibrary(library,host.members))
  }
  const properties=['MAOECore:{value:'+table+'['+main.index+']}']
  if(scene!==undefined){
    const view=visit(scene)
    check(view.names.size>0,'EXPORT')
    properties.push('MAOEScene:{value:'+table+'['+view.index+']}')
  }
  if(drawing){
    check(!done.has(drawing.path),'ATLAS_GRAPH')
    const layer=visit(drawing.path)
    check(layer.names.size===2&&layer.names.has(drawing.bind)&&layer.names.has(drawing.paint),
      'ATLAS_EXPORTS')
    const slot=table+'['+layer.index+']'
    properties.push('MAOEDrawing:{value:Object.freeze({bind:'+slot+'['+JSON.stringify(drawing.bind)+
      '],paint:'+slot+'['+JSON.stringify(drawing.paint)+'],keys:Object.freeze('+
      JSON.stringify(drawing.keys)+')})}')
  }
  if(factory){
    check(bound,'UNUSED')
    output.splice(1,0,
      'const __maoeLinkFactory=Object.getOwnPropertyDescriptor(globalThis,"MAOEFactory");\n',
      'if(typeof __maoeLinkFactory?.value!=="function"||__maoeLinkFactory.configurable||',
      '__maoeLinkFactory.writable)throw Error("FACTORY_BINDING");\n',
      'const __maoeLinkApi=Object.freeze({['+JSON.stringify(factory.export)+']:__maoeLinkFactory.value});\n')
  }
  check(done.size===names.length+dataNames.length&&used.size===keys.length,'UNUSED')
  check(!unmatched.size,'JSON_BINDING')
  const guard='if("MAOECore" in globalThis'+(scene===undefined?'':'||"MAOEScene" in globalThis')+
    (drawing?'||"MAOEDrawing" in globalThis':'')+
    ')throw Error("ENTRY_COLLISION");\n'
  output.splice(1,0,guard)
  if(surface){
    // The check page receives one fixed function, not an addressable export table.
    output.push(guard,'globalThis.__maoeSurfaceBind('+table+'['+main.index+']['+
      JSON.stringify(host.make)+'],__maoeLinkApi);})();\n')
  }else output.push(guard,'Object.defineProperties(globalThis,{'+properties.join(',')+'});})();\n')
  const script=output.join('')
  check(Buffer.byteLength(script)<=MAX_OUTPUT,'LIMIT')
  syntax(script,'script')
  return {script}
}

// This envelope contains the 49 historical fields and exactly four more.
// Count them on the original tokens, before JSON.stringify can discard a
// duplicate. hostProof separately counts 49 fields on the parsed inner tree.
function sealedRequest(text){
  check(typeof text==='string'&&text.isWellFormed(),'HOST_INPUT')
  check(Buffer.byteLength(text)<=MAX_INPUT+1024,'HOST_LIMIT')
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'})){
    check(token.type.label!=='[','HOST_FIELDS')
    if(token.type.label===':')check(++fields<=53,'HOST_FIELDS')
  }
  check(fields===53,'HOST_FIELDS')
  const request=JSON.parse(text)
  const keys=['original','binding','hostSha256','bytes']
  check(plain(request)&&Object.keys(request).length===keys.length&&
    keys.every(k=>Object.hasOwn(request,k))&&plain(request.original)&&
    [request.binding,request.hostSha256].every(s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s))&&
    Number.isSafeInteger(request.bytes)&&request.bytes>0&&request.bytes<=MAX_OUTPUT,'HOST_INPUT')
  return request
}

// Read the erased entry by declaration kind. Never infer the role from the
// caller, declaration order, a constant's initializer, or the linked text.
function hostRoles(esm){
  const declarations=syntax(esm,'module').body
    .filter(n=>n.type==='ExportNamedDeclaration').map(n=>n.declaration)
  const roles=['VariableDeclaration','ClassDeclaration','FunctionDeclaration'].map(kind=>{
    const declaration=declarations.find(d=>d?.type===kind)
    if(kind==='VariableDeclaration'){
      check(declaration?.kind==='const'&&declaration.declarations.length===1,'HOST_ROLES')
      return declaration.declarations[0].id?.name
    }
    return declaration?.id?.name
  })
  check(declarations.length===3&&new Set(roles).size===3&&roles.every(s=>
    typeof s==='string'&&/^[A-Za-z_$][\w$]{0,79}$/.test(s)&&
    !['__proto__','prototype','constructor','__esModule','default'].includes(s)),'HOST_ROLES')
  return roles
}

// Internal only. Capture the single compilation that *produces* the proof.
// The public --scene-host-proof path has no script or role output.
export async function loadSealed(text){
  try{
    check(arguments.length===1,'HOST_INPUT')
    const {original,binding,hostSha256,bytes}=sealedRequest(text)
    const raw=JSON.stringify(original)
    check(Buffer.byteLength(raw)<=MAX_INPUT,'HOST_INPUT')
    const {hostProof}=await import('./helmet-host.mjs')
    let script,roles
    const proof=hostProof(original,raw,librarySource,(source,library,profile)=>{
      function inspect(esm,entry){
        const valid=profile.inspect(esm,entry)
        if(entry&&valid===true){
          check(!roles,'HOST_ROLES')
          roles=hostRoles(esm)
        }
        return valid
      }
      script=bundle(source,false,library,undefined,{...profile,inspect}).script
      return script
    })
    check(proof.status==='static'&&proof.compiledHost===true&&proof.restored===true&&
      proof.executed===false&&proof.accepted===false&&proof.files===8&&proof.sites===2&&
      proof.host===3&&proof.workersBinding===original.binding&&roles,'HOST_SCOPE')
    check(proof.binding===binding&&proof.hostSha256===hostSha256&&proof.bytes===bytes&&
      Buffer.byteLength(script)===bytes&&digest(script)===hostSha256,'HOST_SEAL')
    return {script,roles}
  }catch(e){
    throw Error(e instanceof Refusal&&/^HOST_[A-Z_]{1,46}$/.test(e.message)?e.message:'HOST_INPUT')
  }
}

async function main(){
  const parts=[]
  let size=0
  for await(const chunk of process.stdin){
    size+=chunk.length
    check(size<=MAX_INPUT,'LIMIT')
    parts.push(chunk)
  }
  const original=Buffer.concat(parts)
  const text=new TextDecoder('utf-8',{fatal:true}).decode(original)
  const request=JSON.parse(text)
  const args=process.argv.slice(2)
  let result
  if(args.some(arg=>arg.startsWith('--scene-host'))){
    check(args.length===1&&args[0]==='--scene-host-proof','HOST_MODE')
    check(Buffer.from(text).equals(original),'HOST_ENCODING')
    const {hostProof}=await import('./helmet-host.mjs')
    try{
      result=hostProof(request,text,librarySource,(source,library,profile)=>
        bundle(source,false,library,undefined,profile).script)
    }catch(e){
      const code=e instanceof Refusal&&!e.message.startsWith('HOST_')?'HOST_'+e.message:e?.message
      check(false,/^HOST_[A-Z_]{1,46}$/.test(code)?code:'HOST_INPUT')
    }
  }else if(args.some(a=>a.startsWith('--atlas-'))||plain(request)&&Object.hasOwn(request,'drawing')){
    const pipe=args[0]==='--atlas-pipe'
    check(args.length===1&&(pipe||args[0]==='--atlas-proof'),'ATLAS_INPUT')
    result=await atlasProof(request,pipe)
  }else if(args.some(arg=>arg.startsWith('--worker-library-'))||plain(request)&&Object.hasOwn(request,'library')){
    const pipe=args[0]==='--worker-library-pipe'
    check(args.length===1&&(pipe||args[0]==='--worker-library-proof'),'WORKER_INPUT')
    result=libraryWorker(request,text,pipe)
  }else if(args.includes('--worker-pipe')||plain(request)&&Object.hasOwn(request,'workerPipe')){
    check(args.length===1&&args[0]==='--worker-pipe','WORKER_INPUT')
    result=workerPipe(request,text)
  }else result=request?.workerProof===true?workerProof(request):bundle(request)
  const output=JSON.stringify(result)
  check(Buffer.byteLength(output)<MAX_OUTPUT,'LIMIT')
  return output
}

if(import.meta.main){
  try{process.stdout.write(await main()+'\n')}
  catch(error){
    let code=error instanceof Refusal?error.message:'INPUT'
    if(process.argv.slice(2).some(arg=>arg.startsWith('--scene-host'))&&!code.startsWith('HOST_'))
      code='HOST_INPUT'
    process.stdout.write(JSON.stringify({code})+'\n')
    process.exitCode=2
  }
}
