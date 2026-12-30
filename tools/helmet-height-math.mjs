// Compile only this finite numeric subset to trusted arithmetic operations.
// The input module is never loaded. Validate every function before the first call.
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'

class Refusal extends Error {}
function need(ok,code='SYNTAX'){if(!ok)throw new Refusal('HEIGHT_'+code)}
function number(n){need(Number.isFinite(n),'NUMBER');return n}
const reserved=new Set([
  'Math','constructor','prototype','__proto__','eval','Function','arguments','globalThis',
  'process','require','module','exports','this','window','undefined','Infinity','NaN',
  'apply','call','bind','then','valueOf','toString','hasOwnProperty',
])
function id(n){
  need(n?.type==='Identifier'&&/^[A-Za-z_$][\w$]{0,63}$/.test(n.name)&&!reserved.has(n.name),'NAME')
  return n.name
}
const math=new Map([
  ['exp',[Math.exp,1]],['floor',[Math.floor,1]],['sin',[Math.sin,1]],
  ['atan2',[Math.atan2,2]],['imul',[Math.imul,2]],['max',[Math.max]],
  ['min',[Math.min]],['hypot',[Math.hypot]],
])
const binary=new Map([
  ['+',(a,b)=>a+b],['-',(a,b)=>a-b],['*',(a,b)=>a*b],
  ['/',(a,b,s)=>{need(b!==0,'DIVISOR');s.divisions++;return a/b}],
  ['|',(a,b)=>a|b],['^',(a,b)=>a^b],['>>>',(a,b)=>a>>>b],
])
function single(n){
  need(n?.type==='VariableDeclaration'&&n.declarations.length===1)
  const {id:key,init}=n.declarations[0]
  need(init)
  return [id(key),init]
}
function constants(n){
  need(n.type==='ObjectExpression')
  const table=new Map()
  for(const p of n.properties){
    need(p.type==='Property'&&p.kind==='init'&&!p.computed&&!p.method&&!p.shorthand)
    const key=id(p.key),v=p.value
    need(!table.has(key),'NAME')
    if(v.type==='Literal')table.set(key,number(v.value))
    else{
      need(v.type==='UnaryExpression'&&v.operator==='-'&&v.argument.type==='Literal')
      table.set(key,-number(v.argument.value))
    }
  }
  return table
}
function bound(n){
  need(n?.type==='Literal'&&Number.isSafeInteger(n.value)&&n.value>=0&&n.value<=1024,'BOUND')
  return n.value
}
function tick(state){need(--state.left>=0,'LIMIT')}

function compile(text,entry){
  need(typeof text==='string'&&text.length>0&&text.length<=65536,'INPUT')
  const tree=parse(text,{sourceType:'module',ecmaVersion:2022})
  const fns=new Map(),tables=new Map()
  const global=name=>fns.has(name)||tables.has(name)
  for(const stmt of tree.body){
    const n=stmt.type==='ExportNamedDeclaration'?stmt.declaration:stmt
    let name,fn
    if(n?.type==='FunctionDeclaration'){name=id(n.id);fn=n}
    else{
      need(n?.kind==='const')
      const def=single(n)
      name=def[0];fn=def[1]
    }
    need(!global(name),'NAME')
    if(fn.type==='ObjectExpression'){tables.set(name,constants(fn));continue}
    need(['FunctionDeclaration','ArrowFunctionExpression'].includes(fn.type)&&!fn.async&&!fn.generator)
    fns.set(name,{fn,params:fn.params.map(id),calls:[]})
  }
  const main=fns.get(entry)
  need(main?.params.length===2,'ENTRY')
  need(fns.size<=128,'LIMIT')

  let loop
  for(const f of fns.values()){
    const scope=new Map()
    let slots=0
    function declare(locals,name,writable=false){
      need(!global(name)&&!locals.has(name),'SHADOW')
      const slot=slots++
      locals.set(name,{slot,writable})
      return slot
    }
    for(const key of f.params)declare(scope,key)

    function expression(n,locals,depth=0){
      need(depth<=64,'LIMIT')
      const sub=child=>expression(child,locals,depth+1)
      let op
      if(n.type==='Literal'){
        const value=number(n.value)
        op=()=>value
      }else if(n.type==='Identifier'){
        const local=locals.get(id(n))
        need(local,'READ')
        op=env=>env[local.slot]
      }else if(n.type==='MemberExpression'){
        need(!n.computed&&!n.optional)
        const value=number(tables.get(id(n.object))?.get(id(n.property)))
        op=()=>value
      }else if(n.type==='UnaryExpression'){
        need(n.operator==='-')
        const a=sub(n.argument)
        op=(env,s)=>-a(env,s)
      }else if(n.type==='BinaryExpression'){
        const fn=binary.get(n.operator)
        need(fn)
        if(n.operator==='/'&&n.right.type==='Literal')need(n.right.value!==0,'DIVISOR')
        const a=sub(n.left),b=sub(n.right)
        op=(env,s)=>fn(a(env,s),b(env,s),s)
      }else{
        need(n.type==='CallExpression'&&!n.optional&&n.arguments.length<=32,'CALL')
        const callee=n.callee,args=n.arguments.map(sub)
        if(callee.type==='MemberExpression'){
          need(!callee.optional&&!callee.computed&&callee.object.type==='Identifier'&&
            callee.object.name==='Math','CALL')
          const [fn,arity]=math.get(id(callee.property))??[]
          need(fn&&(arity===undefined?args.length>0:args.length===arity),'CALL')
          op=(env,s)=>fn(...args.map(arg=>arg(env,s)))
        }else{
          const target=fns.get(id(callee))
          need(target&&target.params.length===args.length,'CALL')
          f.calls.push({target,args:n.arguments})
          op=(env,s)=>target.run(args.map(arg=>arg(env,s)),s)
        }
      }
      return (env,s)=>{tick(s);return number(op(env,s))}
    }

    function block(body,outer,depth=0){
      need(depth<=32,'LIMIT')
      const locals=depth===0?outer:new Map(outer)
      // Reserve the entire block up front to catch shadowing and TDZ reads.
      for(const stmt of body)if(stmt.type==='VariableDeclaration'){
        const [key]=single(stmt)
        need(!global(key)&&!locals.has(key),'SHADOW')
        locals.set(key,null)
      }
      const ops=body.map(n=>{
        if(n.type==='BlockStatement')return block(n.body,locals,depth+1)
        if(n.type==='VariableDeclaration'){
          need(['let','const'].includes(n.kind))
          const [key,init]=single(n),value=expression(init,locals)
          const slot=slots++
          locals.set(key,{slot,writable:n.kind==='let'})
          return (env,s)=>{env[slot]=value(env,s)}
        }
        if(n.type==='ExpressionStatement'){
          const a=n.expression
          need(a.type==='AssignmentExpression'&&['=','+=','*=','^='].includes(a.operator),'WRITE')
          const local=locals.get(id(a.left))
          need(local?.writable,'WRITE')
          const {slot}=local,right=expression(a.right,locals),combine=binary.get(a.operator[0])
          return (env,s)=>{
            const value=right(env,s)
            env[slot]=combine?number(combine(env[slot],value)):value
          }
        }
        need(n.type==='ForStatement'&&!loop&&f.params.length===3&&
          n.init?.kind==='let'&&n.body.type==='BlockStatement','LOOP')
        loop=f
        const [key,initial]=single(n.init),start=bound(initial)
        const inner=new Map(locals),slot=declare(inner,key)
        const {test,update}=n
        need(test?.type==='BinaryExpression'&&test.operator==='<'&&id(test.left)===key&&
          id(test.right)===f.params[2]&&update?.type==='UpdateExpression'&&
          update.operator==='++'&&!update.prefix&&id(update.argument)===key,'LOOP')
        const run=block(n.body.body,inner,depth+1)
        return (env,s)=>{
          for(let i=start;i<env[2];i++){
            tick(s);s.iterations++;env[slot]=i;run(env,s)
          }
        }
      })
      return (env,s)=>{for(const op of ops){tick(s);op(env,s)}}
    }
    const body=f.fn.body
    if(body.type==='BlockStatement'){
      const end=body.body.at(-1)
      need(end?.type==='ReturnStatement'&&end.argument,'RETURN')
      const run=block(body.body.slice(0,-1),scope)
      const result=expression(end.argument,scope)
      f.run=(env,s)=>{run(env,s);return result(env,s)}
    }else f.run=expression(body,scope)
  }

  need(loop,'LOOP')
  function visit(f){
    need(!f.active,'CYCLE')
    if(f.done)return
    f.active=true
    for(const {target,args} of f.calls){
      if(target===loop)bound(args[2])
      visit(target)
    }
    f.active=false;f.done=true
  }
  for(const f of fns.values())visit(f)
  return main.run
}

export function sample(text,entry,x,z,offset){
  try{
    number(x);number(z);number(offset)
    const run=compile(text,entry)
    function once(){
      const s={left:1000000,iterations:0,divisions:0}
      const height=run([x,z],s),vertical=number(height+offset)
      return {height,vertical,iterations:s.iterations,divisions:s.divisions}
    }
    const first=once(),second=once()
    need(Object.keys(first).every(k=>Object.is(first[k],second[k])),'MISMATCH')
    return first
  }catch(e){
    throw new Error(e instanceof Refusal?e.message:'HEIGHT_SYNTAX')
  }
}
