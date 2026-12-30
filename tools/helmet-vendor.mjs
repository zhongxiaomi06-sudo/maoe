// Static browser entry inventory. Inputs are verified, decoded public package
// records in memory. No module is imported, evaluated, fetched or emitted.
import {createHash} from 'node:crypto'
import {pathToFileURL} from 'node:url'
import {parse,tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import {resolve} from './helmet-vendor-paths.mjs'

const MiB=1<<20,limit=128*MiB
const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
const safe=s=>typeof s==='string'&&s.length<=256&&s.isWellFormed()
const plain=o=>!!o&&Object.getPrototypeOf(o)===Object.prototype
function check(ok,tag='INPUT'){if(!ok)throw Error('VENDOR_'+tag)}
const tuple=(a,n)=>Array.isArray(a)&&a.length===n
const id=r=>r.name+':'+r.path
const risky=new Set(['__proto__','constructor','prototype'])
function nameOK(name){
  return safe(name)&&/^(?:@[a-z0-9][\w.-]*\/)?[a-z0-9][\w.-]*$/.test(name)&&
    name.split('/').every(s=>!risky.has(s))
}
function metadata(raw){
  check(Buffer.byteLength(raw)<=512*1024,'MANIFEST')
  let obj
  try{obj=JSON.parse(raw)}catch{check(false,'MANIFEST')}
  check(plain(obj),'MANIFEST')
  const stack=[obj]
  let fields=0
  while(stack.length){
    const value=stack.pop()
    if(!value||typeof value!=='object')continue
    for(const [k,v] of Object.entries(value)){
      check(!risky.has(k)&&k.isWellFormed(),'MANIFEST')
      if(!Array.isArray(value))fields++
      stack.push(v)
    }
  }
  for(const t of tokenizer(raw,{ecmaVersion:'latest'}))if(t.type.label===':')fields--
  check(!fields,'DUPLICATE')
  return obj
}
function read(input){
  check(tuple(input,2))
  const [roots,rows]=input,packages=new Map()
  check(Array.isArray(roots)&&roots.length&&roots.length<=96&&roots.every(s=>safe(s)&&s.length)&&
        new Set(roots).size===roots.length,'ROOTS')
  check(Array.isArray(rows)&&rows.length&&rows.length<=48,'COUNT')
  let size=0,count=0
  for(const record of rows){
    check(tuple(record,3))
    const [name,version,list]=record
    check(nameOK(name)&&!packages.has(name)&&safe(version)&&/^\d+\.\d+\.\d+$/.test(version),'PACKAGE')
    check(Array.isArray(list)&&list.length&&list.length<=4096,'COUNT')
    const files=new Map(),seen=new Set()
    for(const row of list){
      check(tuple(row,3))
      const [path,digest,text]=row
      check(safe(path)&&path.split('/').every(s=>/^[\w@$-][\w@.$+-]*$/.test(s)&&
        !s.endsWith('.')&&!risky.has(s)&&s.toLowerCase()!=='node_modules')&&
        (path==='package.json'||/\.(?:mjs|js|cjs)$/.test(path))&&!seen.has(path.toLowerCase()),'PATH')
      check(typeof text==='string'&&text.isWellFormed()&&!text.includes('\0'),'TEXT')
      const bytes=Buffer.byteLength(text)
      size+=bytes
      check(bytes<=16*MiB&&size<=80*MiB&&++count<=8192,'LIMIT')
      check(digest===hash(text),'HASH')
      files.set(path,text)
      seen.add(path.toLowerCase())
    }
    check(files.has('package.json'),'MANIFEST')
    const manifest=metadata(files.get('package.json'))
    check(manifest.name===name&&manifest.version===version,'IDENTITY')
    packages.set(name,{manifest,files})
  }
  return {roots,packages,size,count}
}

const member=(n,k)=>n?.type==='MemberExpression'&&!n.computed&&!n.optional&&n.property.name===k
const identifier=(n,k)=>n?.type==='Identifier'&&n.name===k
const literal=n=>n?.type==='Literal'&&typeof n.value==='string'?n.value:null
const mode=n=>member(n,'NODE_ENV')&&member(n.object,'env')&&identifier(n.object.object,'process')
function production(test){
  if(test?.type!=='BinaryExpression'||!['===','!=='].includes(test.operator))return
  const text=mode(test.left)?literal(test.right):mode(test.right)?literal(test.left):null
  if(text==='production')return test.operator==='==='
}

// Match the actual call node. Merely finding an enclosing try would also
// cover deferred functions, catch handlers and calls in the finally block.
function guards(root){
  const forms=new WeakMap()
  for(const t of root.body){
    if(t.type!=='TryStatement'||t.finalizer||!t.handler||t.handler.body.body.length||
       (t.handler.param&&t.handler.param.type!=='Identifier')||t.block.body.length!==1)continue
    const stmt=t.block.body[0],call=stmt.expression
    if(stmt.type!=='ExpressionStatement'||call.type!=='CallExpression'||call.optional||
       call.callee.type!=='Identifier'||call.arguments.length!==1)continue
    if(identifier(call.callee,'require'))forms.set(call,'DIRECT')
    else{
      const [arg]=call.arguments
      if(member(arg,'default'))forms.set(arg.object,'DEFAULT_ARG')
      else forms.set(arg,'ARG')
    }
  }
  return forms
}
function missingPeer(parent,spec,{site,guard},directOnly){
  const own=(o,key)=>plain(o)&&Object.hasOwn(o,key)?o[key]:undefined
  const optional=own(own(parent.peerDependenciesMeta,spec),'optional')===true
  const wildcard=own(parent.peerDependencies,spec)==='*'
  const conflict=['dependencies','optionalDependencies'].some(key=>
    Object.hasOwn(parent,key)&&(!plain(parent[key])||Object.hasOwn(parent[key],spec)))
  const candidate=nameOK(spec)&&optional&&wildcard&&!conflict&&directOnly&&guard!=='OTHER'
  return {site,optional,wildcard,conflict,directOnly,guard,candidate}
}
// A syntactic dependency inventory. Conservatively include alternatives. A
// production branch is counted separately and never edits the original code.
function imports(source,stats,scan){
  let root
  try{root=parse(source,{sourceType:'module',ecmaVersion:'latest'})}
  catch{
    try{root=parse(source,{sourceType:'script',ecmaVersion:'latest',allowReturnOutsideFunction:true})}
    catch{check(false,'PARSE')}
  }
  const refs=[],pending=[root]
  const forms=scan&&guards(root),first=stats.commonjs
  let identifiers=0,ambiguous=false
  let work=0
  while(pending.length){
    const n=pending.pop()
    check(++work<=2_000_000,'LIMIT')
    if(scan){
      if(identifier(n,'require'))identifiers++
      if(n.type==='WithStatement'||identifier(n,'eval'))ambiguous=true
    }
    if(n.type==='ImportDeclaration'||n.type==='ExportAllDeclaration'||
       n.type==='ExportNamedDeclaration'&&n.source){
      refs.push([literal(n.source),'import'])
      stats.esm++
    }
    if(n.type==='ImportExpression'){
      stats.dynamic++
      const path=literal(n.source)
      if(path)refs.push([path,'import'])
      else stats.unresolved++
    }
    if(n.type==='CallExpression'&&identifier(n.callee,'require')){
      stats.commonjs++
      const path=n.arguments.length===1&&literal(n.arguments[0])
      if(!path||n.optional)stats.unresolved++
      else if(!scan)refs.push([path,'require'])
      else refs.push([path,'require',{site:stats.commonjs-first-1,guard:forms.get(n)||'OTHER'}])
    }
    if(n.type==='IfStatement'||n.type==='ConditionalExpression'){
      const taken=production(n.test)
      if(taken!==undefined)stats.productionTests++
    }
    if(n.type==='NewExpression'&&identifier(n.callee,'Worker'))stats.workers++
    if((n.type==='CallExpression'||n.type==='NewExpression')&&
      (identifier(n.callee,'eval')||identifier(n.callee,'Function')))stats.evaluationSites++
    for(const value of Object.values(n)){
      if(Array.isArray(value)){
        for(const child of value)if(child?.type)pending.push(child)
      }else if(value?.type)pending.push(value)
    }
  }
  // Conservative file-wide screen. Every direct call contributes exactly
  // one identifier. Any binding, write or alias adds another occurrence.
  if(scan)scan.directOnly=!ambiguous&&identifiers===stats.commonjs-first
  return refs
}
function inspect(raw,locate,probe){
  check(Buffer.byteLength(raw)<=limit,'LIMIT')
  let input
  try{input=JSON.parse(raw)}catch{check(false)}
  const {roots,packages,size,count}=read(input)
  const stats={roots:roots.length,packages:packages.size,files:count,bytes:size,reached:0,
    reachedBytes:0,reachedPackages:0,esm:0,commonjs:0,productionTests:0,dynamic:0,
    unresolved:0,workers:0,evaluationSites:0,resolved:0}
  const graph=createHash('sha256'),pending=new Map(),visited=new Set(),issues=new Map()
  const locations=[],sites=[]
  function edge(from,spec,kind,call,scan){
    let target
    try{target=resolve(packages,from,spec,kind)}
    catch(err){
      const code=/^VENDOR_[A-Z_]{1,35}$/.test(err.message)?err.message:'VENDOR_UNRESOLVED'
      issues.set(code,(issues.get(code)||0)+1)
      const examine=probe&&call&&code==='VENDOR_PACKAGE'&&sites.length<32
      const traceEdge=locate&&locations.length<32
      if(traceEdge||examine){
        // Local reconstruction only. The indexes point back into the exact
        // ordered input. Do not return a filename, literal or line of code.
        const owner=from?input[1].findIndex(row=>row[0]===from.name):-1
        const file=from?input[1][owner][2].findIndex(row=>row[0]===from.path):-1
        const parent=from?packages.get(from.name).manifest:null
        if(examine)sites.push({owner,file,...missingPeer(parent,spec,call,scan.directOnly)})
        if(traceEdge){
          const root=from?-1:roots.indexOf(spec)
          const fields=spec.split('/')
          const bare=code==='VENDOR_PACKAGE'?
            fields.slice(0,spec.startsWith('@')?2:1).join('/'):null
          const flags=['dependencies','peerDependencies','optionalDependencies','devDependencies']
            .map(key=>!!(bare&&plain(parent?.[key])&&Object.hasOwn(parent[key],bare)))
          locations.push({owner,file,root,code,kind,ref:hash(spec),pkg:bare?hash(bare):null,flags})
        }
      }
      stats.unresolved++
      return
    }
    check(target&&packages.get(target.name)?.files.has(target.path)&&
      /\.(?:mjs|js|cjs)$/.test(target.path),'TARGET')
    graph.update(JSON.stringify([from?id(from):null,spec,kind,id(target)])+'\n')
    pending.set(id(target),target)
    stats.resolved++
  }
  for(const spec of roots)edge(null,spec,'import')
  for(const current of pending.values()){
    visited.add(current.name)
    const source=packages.get(current.name).files.get(current.path)
    stats.reached++
    stats.reachedBytes+=Buffer.byteLength(source)
    const scan=probe&&sites.length<32?{}:null
    for(const [spec,kind,call] of imports(source,stats,scan))edge(current,spec,kind,call,scan)
  }
  stats.reachedPackages=visited.size
  const result={version:1,status:'static',input:hash(raw),edges:graph.digest('hex'),
    stats,issues:Object.fromEntries([...issues].sort()),accepted:false,executed:false,runnable:false}
  const proof=hash(JSON.stringify(result))
  if(probe){
    const fallback={version:1,others:stats.unresolved-sites.length,sites}
    return {...result,proof,fallback,fallbackProof:hash(JSON.stringify([proof,fallback]))}
  }
  if(!locate)return {...result,proof}
  const trace={version:1,locations,others:stats.unresolved-locations.length}
  return {...result,proof,trace,traceProof:hash(JSON.stringify([proof,trace]))}
}

export function inventory(raw,locate=false,probe=false){
  try{return inspect(raw,locate,probe)}
  catch(error){
    const code=/^VENDOR_[A-Z_]{1,35}$/.test(error.message)?error.message:'VENDOR_INPUT'
    return {status:'blocked',code,accepted:false,executed:false,runnable:false}
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  let out
  try{
    const locate=process.argv.length===3&&process.argv[2]==='--locate'
    const probe=process.argv.length===3&&process.argv[2]==='--fallback'
    check(process.argv.length===2||locate||probe)
    let size=0
    const chunks=[]
    for await(const bytes of process.stdin){
      check((size+=bytes.length)<=limit,'LIMIT')
      chunks.push(bytes)
    }
    out=inventory(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(Buffer.concat(chunks)),locate,probe)
  }catch{out={status:'blocked',code:'VENDOR_INPUT',accepted:false,executed:false,runnable:false}}
  process.stdout.write(JSON.stringify(out)+'\n')
  if(out.status!=='static'||out.stats.unresolved)process.exitCode=2
}
