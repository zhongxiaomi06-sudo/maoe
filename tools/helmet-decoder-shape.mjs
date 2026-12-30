// Structural inventory of a trusted Acorn Program. No source, resolver or evaluator.
// Function depth and lexical nesting are independent of execution or call order.
const isFn=n=>['FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'].includes(n?.type)
const id=n=>n?.type==='Identifier'?n.name:undefined
const member=n=>n?.type==='MemberExpression'
const host=n=>['globalThis','global','window','self'].includes(id(n))
const plus=n=>n?.type==='BinaryExpression'&&n.operator==='+'
function literal(n){
  if(n?.type==='Literal'&&typeof n.value==='string')return n.value
  if(n?.type==='TemplateLiteral'&&!n.expressions.length)return n.quasis[0].value.cooked
}
const key=n=>n.computed?literal(n.property):id(n.property)
const bare=n=>member(n)&&host(n.object)?key(n):id(n)
const moduleExports=n=>member(n)&&id(n.object)==='module'&&key(n)==='exports'
function callee(n){
  while(n.type==='ChainExpression'||n.type==='SequenceExpression'){
    n=n.type==='ChainExpression'?n.expression:n.expressions.at(-1)
  }
  return n
}
function walk(root,enter){
  const stack=[[root,null,'',null,false]]
  while(stack.length){
    const [n,parent,field,outer,branch]=stack.pop()
    const scope=enter(n,parent,field,outer,branch)
    for(const [k,v] of Object.entries(n)){
      const guarded=branch||
        (['IfStatement','ConditionalExpression'].includes(n.type)&&k!=='test')||
        (n.type==='LogicalExpression'&&k==='right')||n.type==='SwitchCase'||
        (k==='body'&&['WhileStatement','ForStatement','ForOfStatement',
          'ForInStatement','CatchClause'].includes(n.type))
      if(Array.isArray(v)){
        for(const child of v)if(child?.type)stack.push([child,n,k,scope,guarded])
      }else if(v?.type)stack.push([v,n,k,scope,guarded])
    }
  }
}
function pattern(root,visit){
  const stack=[root]
  while(stack.length){
    const n=stack.pop()
    if(!n)continue
    if(n.type==='ObjectPattern')for(const p of n.properties)stack.push(p.type==='RestElement'?p:p.value)
    else if(n.type==='ArrayPattern')for(const el of n.elements)stack.push(el)
    else if(n.type==='RestElement')stack.push(n.argument)
    else if(n.type==='AssignmentPattern')stack.push(n.left)
    else visit(n)
  }
}
function lookup(scope,name){
  for(let s=scope;s;s=s.outer)if(s.names.has(name))return s.names.get(name)
}
function reference(parent,field){
  if((field==='key'||field==='property')&&!parent.computed)return false
  return !['label','imported','exported'].includes(field)&&parent.type!=='MetaProperty'
}

// Predeclare bindings so a later lexical declaration still shadows the host.
// This is a lexical model, not an interpretation of eval, with or legacy hoisting.
function bindings(ast){
  const scopes=new WeakMap(),declared=new WeakSet(),direct=new WeakSet(),factory=new WeakSet()
  const functions={count:0,iifes:0,inlineFactories:0,maxDepth:0}
  function bind(n,s,fn){
    pattern(n,d=>{
      declared.add(d)
      if(!s.names.has(d.name))s.names.set(d.name,{frame:s.frame,fn:n===d?fn:null})
    })
  }
  walk(ast,(n,parent,field,outer)=>{
    const kind=n.type,fn=isFn(n)
    let s=outer
    if(kind==='CallExpression'){
      const f=callee(n.callee)
      if(isFn(f)&&!f.generator){
        direct.add(f)
        for(const arg of n.arguments)if(isFn(arg))factory.add(arg)
      }
    }
    if(kind==='FunctionDeclaration'||kind==='ClassDeclaration')bind(n.id,outer,fn?n:null)
    if(fn||['Program','BlockStatement','StaticBlock','CatchClause','ForStatement','ForOfStatement',
      'ForInStatement','SwitchStatement','ClassExpression'].includes(kind)){
      let frame=outer?.frame??{depth:0,immediate:true}
      if(fn){
        const iife=direct.has(n)
        frame={depth:frame.depth+1,kind,iife,immediate:frame.immediate&&iife,
          underIife:iife||frame.underIife,factory:factory.has(n),node:n}
        functions.count++
        functions.maxDepth=Math.max(functions.maxDepth,frame.depth)
        if(iife)functions.iifes++
        if(frame.factory)functions.inlineFactories++
      }
      s={outer,frame,names:new Map(),level:outer?outer.level+1:0,
        local:fn||kind==='Program'||kind==='StaticBlock'}
      scopes.set(n,s)
    }
    if(fn){
      if(kind==='FunctionExpression')bind(n.id,s,n)
      for(const p of n.params)bind(p,s)
    }else if(kind==='CatchClause')bind(n.param,s)
    else if(kind==='ClassExpression')bind(n.id,s)
    else if(kind==='ImportDeclaration')for(const p of n.specifiers)bind(p.local,s)
    else if(kind==='VariableDeclaration'){
      let dest=s
      if(n.kind==='var')while(!dest.local)dest=dest.outer
      for(const d of n.declarations)bind(d.id,dest,isFn(d.init)?d.init:null)
    }
    return s
  })
  return {scopes,declared,functions}
}

const threshold=4096
// Count maximal + trees once. Mixed trees count only observed literal content,
// never claim their runtime length, and never materialize a joined payload.
function concat(n,strings){
  const stack=[n]
  let units=0,parts=0,mixed=false
  while(stack.length){
    const part=stack.pop()
    if(plus(part))stack.push(part.left,part.right)
    else{
      const value=literal(part)
      if(value==null)mixed=true
      else{parts++;units+=value.length}
    }
  }
  if(!parts)return
  if(mixed)strings.mixed++
  else strings.concatenations++
  if(units>=threshold){
    if(mixed)strings.longMixed++
    else strings.longConcatenations++
  }
}

function exportsShape(n,c){
  const left=n.left,base=left.object,name=key(left)
  if(moduleExports(left))c.moduleExports++
  else if(moduleExports(base)||id(base)==='exports'){
    if(name!=='default'){c.named++;return}
    if(moduleExports(base))c.moduleDefault++
    else c.exportsDefault++
  }else return
  const rhs=n.right
  if(isFn(rhs))c.functions++
  else if(id(rhs))c.identifiers++
  else if(rhs.type==='ObjectExpression'){
    c.objects++
    if(rhs.properties.some(p=>p.type==='Property'&&
      (literal(p.key)==='default'||(!p.computed&&id(p.key)==='default'))))c.defaultInObject++
  }else if(rhs.type==='CallExpression')c.calls++
  else c.other++
}
function category(fn){
  const base=member(fn)&&bare(fn.object)
  if(bare(fn)==='WebAssembly'||base==='WebAssembly')return 'wasm'
  if(base==='URL'&&key(fn)==='createObjectURL')return 'objectUrl'
  if(bare(fn)==='Blob')return 'blob'
  if(bare(fn)==='Worker')return 'worker'
  if(bare(fn)==='SharedWorker')return 'sharedWorker'
}
function site(){
  return {calls:0,constructs:0,top:0,immediate:0,nested:0,directIife:0,
    underIife:0,inlineFactory:0,conditional:0,shadowed:0,owners:0,
    declarations:0,expressions:0,arrows:0,depthMin:0,depthMax:0,scopeMax:0}
}

export function shape(ast){
  if(arguments.length!==1||ast?.type!=='Program'||!Array.isArray(ast.body))throw Error('DECODER_TREE')
  const {scopes,declared,functions}=bindings(ast)
  const sites={wasm:site(),blob:site(),worker:site(),sharedWorker:site(),objectUrl:site()}
  const owners=new Map(Object.keys(sites).map(name=>[name,new Set()]))
  const strings={threshold,longLiterals:0,longChunks:0,longest:0,concatenations:0,
    longConcatenations:0,mixed:0,longMixed:0}
  const globals={unboundWrites:0,hostWrites:0,topThisWrites:0}
  const captured=new Set(),closures=new Set()
  const captures={references:0,bindings:0,closures:0,functionReferences:0,programReferences:0}
  const commonjs={moduleExports:0,moduleDefault:0,exportsDefault:0,named:0,functions:0,
    identifiers:0,objects:0,defaultInObject:0,calls:0,other:0,definedDefault:0}
  const workerPolicy={keepBlocked:true,loadWithoutWorkerProven:false,mentions:0,
    loadCandidates:0,otherReferences:0,dynamicAccess:0,otherConstructors:0,
    withBlob:0,withObjectUrl:0,withWasm:0,loadOwnerCalls:0,nestedOwnerCalls:0,
    ownerPropertyValues:0,otherOwnerReferences:0}
  // Index single-hop lexical uses of a function, including references before
  // its declaration. This makes a startup call via a name visible separately.
  const uses=new WeakMap()
  function use(fn,field){
    if(!uses.has(fn))uses.set(fn,{loadOwnerCalls:0,nestedOwnerCalls:0,
      ownerPropertyValues:0,otherOwnerReferences:0})
    uses.get(fn)[field]++
  }
  walk(ast,(n,parent,field,outer,branch)=>{
    const scope=scopes.get(n)??outer,{frame}=scope
    const kind=n.type
    const propertyValue=parent?.type==='Property'&&field==='value'||
      parent?.type==='AssignmentExpression'&&field==='right'&&member(parent.left)
    if(propertyValue&&isFn(n))use(n,'ownerPropertyValues')
    if(kind==='Identifier'&&!declared.has(n)&&reference(parent,field)){
      const d=lookup(scope,n.name)
      if(d?.fn){
        if(propertyValue)use(d.fn,'ownerPropertyValues')
        else if((parent.type==='CallExpression'||parent.type==='NewExpression')&&field==='callee')
          use(d.fn,frame.immediate?'loadOwnerCalls':'nestedOwnerCalls')
        else use(d.fn,'otherOwnerReferences')
      }
      if(d&&d.frame!==frame){
        captured.add(d)
        closures.add(frame)
        captures.references++
        if(!d.frame.depth)captures.programReferences++
        if(d.fn)captures.functionReferences++
      }
      if(['Worker','SharedWorker'].includes(n.name))workerPolicy.mentions++
    }
    if(member(n)){
      if(['Worker','SharedWorker'].includes(bare(n)))workerPolicy.mentions++
      if(n.computed&&key(n)==null&&n.property.type!=='Literal')workerPolicy.dynamicAccess++
    }
    if(kind==='AssignmentExpression'||kind==='UpdateExpression'){
      const target=n.left??n.argument
      if(n.operator==='='&&member(target))exportsShape(n,commonjs)
      pattern(target,d=>{
        if(id(d)&&!lookup(scope,d.name))globals.unboundWrites++
        if(member(d)&&host(d.object)&&!lookup(scope,d.object.name))globals.hostWrites++
        if(member(d)&&d.object.type==='ThisExpression'&&!frame.depth)globals.topThisWrites++
      })
    }
    if(kind==='Literal'&&typeof n.value==='string'||kind==='TemplateElement'){
      const value=kind==='Literal'?n.value:n.value.cooked??n.value.raw
      strings.longest=Math.max(strings.longest,value.length)
      if(value.length>=threshold){
        if(kind==='TemplateElement'&&parent.expressions.length)strings.longChunks++
        else strings.longLiterals++
      }
    }
    if(plus(n)&&!plus(parent))concat(n,strings)
    if(kind!=='CallExpression'&&kind!=='NewExpression')return scope
    const fn=callee(n.callee),name=category(fn)
    if(member(fn)&&id(fn.object)==='Object'&&key(fn)==='defineProperty'&&
      (id(n.arguments[0])==='exports'||moduleExports(n.arguments[0]))&&
      literal(n.arguments[1])==='default')commonjs.definedDefault++
    if(!name){
      if(kind==='NewExpression')workerPolicy.otherConstructors++
      return scope
    }
    const out=sites[name],depth=frame.depth
    const base=member(fn)&&!host(fn.object)?fn.object:fn
    if(lookup(scope,id(member(base)?base.object:base)))out.shadowed++
    if(branch||n.optional||fn.optional||member(fn)&&fn.object.optional)out.conditional++
    if(out.calls+out.constructs===0||depth<out.depthMin)out.depthMin=depth
    out.depthMax=Math.max(out.depthMax,depth)
    out.scopeMax=Math.max(out.scopeMax,scope.level)
    if(kind==='CallExpression')out.calls++
    else out.constructs++
    if(!depth)out.top++
    else{
      owners.get(name).add(frame)
      if(frame.immediate)out.immediate++
      else out.nested++
      if(frame.iife)out.directIife++
      if(frame.underIife)out.underIife++
      if(frame.factory)out.inlineFactory++
      if(frame.kind==='FunctionDeclaration')out.declarations++
      else if(frame.kind==='FunctionExpression')out.expressions++
      else out.arrows++
    }
    return scope
  })
  captures.bindings=captured.size
  captures.closures=closures.size
  for(const [name,set] of owners)sites[name].owners=set.size
  // "Nested" includes callbacks that CAN be invoked synchronously. Identifier
  // aliases, branch guards and computed access prevent any absence guarantee.
  const {worker,sharedWorker}=sites
  workerPolicy.loadCandidates=worker.top+worker.immediate+sharedWorker.top+sharedWorker.immediate
  workerPolicy.otherReferences=workerPolicy.mentions-worker.calls-worker.constructs-
    sharedWorker.calls-sharedWorker.constructs
  for(const owner of new Set([...owners.get('worker'),...owners.get('sharedWorker')])){
    for(const [field,value] of Object.entries(uses.get(owner.node)??{}))workerPolicy[field]+=value
    if(owners.get('blob').has(owner))workerPolicy.withBlob++
    if(owners.get('objectUrl').has(owner))workerPolicy.withObjectUrl++
    if(owners.get('wasm').has(owner))workerPolicy.withWasm++
  }
  return {...sites,functions,globals,captures,strings,commonjs,workerPolicy}
}
