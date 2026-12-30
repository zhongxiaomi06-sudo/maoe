// Syntax inventory only. No resolver, execution, payload conversion or output script.
import {createHash} from 'node:crypto'
import {shape} from './helmet-decoder-shape.mjs'
import {parse,tokenizer,version} from '../web/node_modules/acorn/dist/acorn.mjs'

const limit=2_000_000
const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
class Refusal extends Error {}
function check(ok,code='INPUT'){if(!ok)throw new Refusal('DECODER_'+code)}

async function input(){
  check(process.argv.length===2||process.argv.length===3&&process.argv[2]==='--shape')
  let size=0
  const chunks=[]
  for await(const chunk of process.stdin){
    size+=chunk.length
    // Bound the envelope separately: every ASCII code unit may be JSON-escaped.
    check(size<=6*limit+1024,'LIMIT')
    chunks.push(chunk)
  }
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(Buffer.concat(chunks))
  const req=JSON.parse(text)
  check(req&&Object.getPrototypeOf(req)===Object.prototype&&Object.keys(req).length===2&&
    Object.hasOwn(req,'source')&&Object.hasOwn(req,'sha256'))
  const {source,sha256}=req
  check(typeof source==='string'&&source.isWellFormed()&&source.trim().length&&
    typeof sha256==='string'&&/^[0-9a-f]{64}$/.test(sha256))
  const bytes=Buffer.byteLength(source)
  check(bytes<=limit,'LIMIT')
  // Values must both be strings. Separators outside strings count all fields,
  // including duplicate keys with Unicode escapes discarded by JSON.parse.
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'}))if(token.type.label===':')fields++
  check(fields===2)
  check(!/^(?:file:|[A-Za-z]:[\\/]|[~.]?[\\/])[\p{L}\p{N}_ .@~\\/-]+$/iu.test(source.trim()))
  check(!/^[\p{L}\p{N}_ .@~\\/-]+\.(?:[mc]?js|wasm|ts)$/iu.test(source.trim()))
  check(sha256===hash(source),'HASH')
  return {source,sha256,bytes}
}

function syntax(source){
  for(const sourceType of ['script','module']){
    try{return parse(source,{ecmaVersion:'latest',sourceType})}
    catch(e){
      check(!(e instanceof RangeError),'LIMIT')
      check(e instanceof SyntaxError&&sourceType==='script','SYNTAX')
    }
  }
}

function literal(n){
  if(n?.type==='Literal'&&typeof n.value==='string')return n.value
  if(n?.type==='TemplateLiteral'&&!n.expressions.length)return n.quasis[0].value.cooked
}
const member=n=>n?.type==='MemberExpression'
const key=n=>n.computed?literal(n.property):n.property.name
const id=n=>n?.type==='Identifier'?n.name:undefined
function bare(n){
  if(member(n)&&['globalThis','window','self','global'].includes(id(n.object)))return key(n)
  return id(n)
}
function callee(n){
  if(n.type==='ChainExpression')return n.expression
  if(n.type==='SequenceExpression')return n.expressions.at(-1)
  return n
}
const moduleExports=n=>member(n)&&id(n.object)==='module'&&key(n)==='exports'
const isFunction=n=>['FunctionDeclaration','FunctionExpression','ArrowFunctionExpression']
  .includes(n.type)

// All categories are syntactic traces, including potential local shadows.
// No data flow, branch reachability or alias resolution is implied.
function inventory({source,sha256,bytes}){
  const root=syntax(source)
  check(root.body.some(n=>n.type!=='EmptyStatement'),'SYNTAX')
  const entry={moduleExports:0,moduleWrites:0,exportsWrites:0,requires:0,amdChecks:0,defines:0,
    imports:0,exports:0,meta:0,topCalls:0,topNew:0,topIife:0}
  const strings={count:0,threshold:4096,wasmPrefixes:0,longCount:0,long:[]}
  const wasm={refs:0,properties:0,calls:0,constructs:0,computed:0,
    module:0,instance:0,memory:0,table:0,compile:0,compileStreaming:0,
    instantiate:0,instantiateStreaming:0,validate:0,other:0}
  const names=new Map([
    ['Worker','worker'],['SharedWorker','sharedWorker'],['Blob','blob'],['URL','url'],
    ['fetch','fetch'],['document','document'],['importScripts','importScripts'],
    ['XMLHttpRequest','xhr'],['WebSocket','socket'],['eval','eval'],['Function','function'],
  ])
  const sites=Object.fromEntries([...names.values()].map(k=>
    [k,{refs:0,properties:0,calls:0,constructs:0,methodCalls:0}]))
  const dynamic={imports:0,computedAccess:0,computedKeys:0,constructorCalls:0,
    stringTimers:0,objectUrls:0}
  function string(s,chunk){
    strings.count++
    // Only a prefix observation, even for a payload with a valid-looking header.
    const header='data:application/wasm;base64,'
    const prefix=s.startsWith('AGFzbQ')||(s.slice(0,header.length).toLowerCase()===header&&
      s.startsWith('AGFzbQ',header.length))
    if(prefix)strings.wasmPrefixes++
    if(s.length>=strings.threshold){
      strings.longCount++
      strings.long.push({length:s.length,prefix,chunk})
    }
  }
  function reference(name){
    if(name==='WebAssembly')wasm.refs++
    else if(names.has(name))sites[names.get(name)].refs++
  }
  function visit(n,parent,field,outer){
    const type=n.type
    if(type==='Literal'&&typeof n.value==='string')string(n.value,false)
    if(type==='TemplateElement')string(n.value.cooked??n.value.raw,parent.expressions.length!==0)
    if(type==='ImportDeclaration')entry.imports++
    if(type==='ImportExpression')dynamic.imports++
    if(type==='MetaProperty'&&id(n.meta)==='import')entry.meta++
    if(type.startsWith('Export'))entry.exports++
    if(type==='AssignmentExpression'&&member(n.left)){
      if(moduleExports(n.left)||moduleExports(n.left.object))entry.moduleWrites++
      if(id(n.left.object)==='exports')entry.exportsWrites++
    }
    if(type==='Identifier'&&!(field==='property'&&!parent.computed)&&
        !(field==='key'&&!parent.computed)&&!['id','params','local','imported','exported',
          'label','param'].includes(field))reference(n.name)
    if(member(n)){
      const base=bare(n.object),name=key(n)
      if(n.computed&&name==null&&n.property.type!=='Literal')dynamic.computedAccess++
      if(moduleExports(n))entry.moduleExports++
      if(id(n.object)==='define'&&name==='amd')entry.amdChecks++
      if(base==='WebAssembly'){
        wasm.properties++
        if(name==null&&n.property.type!=='Literal')wasm.computed++
        else if(['Module','Instance','Memory','Table','compile','compileStreaming',
          'instantiate','instantiateStreaming','validate'].includes(name))
          wasm[name[0].toLowerCase()+name.slice(1)]++
        else wasm.other++
      }
      if(names.has(base))sites[names.get(base)].properties++
      reference(bare(n))
    }
    if(['Property','MethodDefinition','PropertyDefinition'].includes(type)&&n.computed&&
        n.key.type!=='Literal'&&literal(n.key)==null)dynamic.computedKeys++
    if(type==='CallExpression'||type==='NewExpression'){
      const fn=callee(n.callee),name=bare(fn),construct=type==='NewExpression'
      const count=construct?'constructs':'calls'
      if(outer){
        if(construct)entry.topNew++
        else{entry.topCalls++;if(isFunction(fn))entry.topIife++}
      }
      if(names.has(name))sites[names.get(name)][count]++
      if(member(fn)){
        const base=bare(fn.object),prop=key(fn)
        if(base==='WebAssembly')wasm[count]++
        if(names.has(base))sites[names.get(base)].methodCalls++
        if(prop==='constructor')dynamic.constructorCalls++
        if(base==='URL'&&prop==='createObjectURL')dynamic.objectUrls++
      }
      if(!construct){
        if(name==='require')entry.requires++
        if(name==='define')entry.defines++
        if((name==='setInterval'||name==='setTimeout')&&literal(n.arguments[0])!=null)
          dynamic.stringTimers++
      }
    }
  }
  const stack=[[root,null,'',true]]
  while(stack.length){
    const [n,parent,k,outer]=stack.pop()
    visit(n,parent,k,outer)
    const top=outer&&!isFunction(n)
    for(const [field,child] of Object.entries(n).reverse()){
      if(Array.isArray(child)){
        for(let i=child.length-1;i>=0;i--)
          if(child[i]?.type)stack.push([child[i],n,field,top])
      }else if(child?.type)stack.push([child,n,field,top])
    }
  }
  entry.commonjs=entry.moduleExports+entry.exportsWrites+entry.requires>0
  entry.amd=entry.amdChecks>0&&entry.defines>0
  entry.umd=entry.amd&&entry.moduleWrites+entry.exportsWrites>0
  entry.esm=root.sourceType==='module'
  const facts={bytes,entry,strings,wasm,sites,dynamic}
  const proof=hash(JSON.stringify(['decoder-v1',version,sha256,facts]))
  if(process.argv[2]==='--shape'){
    const scopes=shape(root)
    return {status:'static',parent:proof,scopes,executed:false,decoded:false,
      accepted:false,runnable:false,sha256:hash(JSON.stringify(['decoder-shape-v1',proof,scopes]))}
  }
  return {status:'static',...facts,sha256:proof,executed:false,decoded:false,
    accepted:false,runnable:false}
}

try{process.stdout.write(JSON.stringify(inventory(await input())))}
catch(e){
  process.exitCode=2
  process.stdout.write(JSON.stringify({code:e instanceof Refusal?e.message:'DECODER_INPUT'}))
}
