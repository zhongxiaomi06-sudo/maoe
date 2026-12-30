// Validate a self-contained, explicitly pinned CommonJS factory. No evaluation,
// loaders, dependency resolution, browser emulation, or file paths from input.
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'
import {pathToFileURL} from 'node:url'

const reserved=new Set(['require','module','global','process','__dirname','__filename',
  'eval','Function','WebAssembly','Worker','SharedWorker','importScripts'])
const deny=code=>{throw new Error(code)}

function metadata(call){
  if(call?.type!=='CallExpression'||call.callee.type!=='MemberExpression'||call.callee.computed||
    call.callee.object.name!=='Object'||call.arguments[0]?.name!=='exports')return false
  const dataProperty=p=>p?.type==='Property'&&p.kind==='init'&&!p.method&&!p.shorthand
  const key=p=>!p.computed&&(p.key.name??p.key.value)
  const value=d=>{
    if(d?.type!=='ObjectExpression'||d.properties.length!==1)return null
    const field=d.properties[0]
    return dataProperty(field)&&key(field)==='value'?field.value:null
  }
  const yes=v=>v?.type==='Literal'&&v.value===true||
    v?.type==='UnaryExpression'&&v.operator==='!'&&v.argument.type==='Literal'&&v.argument.value===0
  const tag=v=>v?.type==='Literal'&&v.value==='Module'||v?.type==='TemplateLiteral'&&
    !v.expressions.length&&v.quasis[0].value.cooked==='Module'
  const [,fields,desc]=call.arguments
  if(call.callee.property.name==='defineProperty')return call.arguments.length===3&&
    fields?.value==='__esModule'&&yes(value(desc))
  if(call.callee.property.name!=='defineProperties'||call.arguments.length!==2||
    fields?.type!=='ObjectExpression'||fields.properties.length!==2||
    !fields.properties.every(dataProperty))return false
  return fields.properties.some(p=>key(p)==='__esModule'&&yes(value(p.value)))&&
    fields.properties.some(p=>p.computed&&p.key.type==='MemberExpression'&&!p.key.computed&&
      p.key.object.name==='Symbol'&&p.key.property.name==='toStringTag'&&tag(value(p.value)))
}
export function validate(source,name){
  if(typeof source!=='string'||!source.length||Buffer.byteLength(source)>4_000_000||
    typeof name!=='string'||!/^[a-zA-Z_$][\w$]{0,79}$/.test(name)||
    ['prototype','__proto__','constructor'].includes(name))deny('FACTORY_INPUT')
  const ast=parse(source,{ecmaVersion:2024,sourceType:'script',allowHashBang:false})
  // Do not count assignments in dead branches, nested functions or a
  // shadowed exports binding as the public entry. Only inspect statements.
  const declared=new Set()
  const callable=expr=>['ArrowFunctionExpression','FunctionExpression'].includes(expr?.type)
  for(const node of ast.body){
    if(node.type==='FunctionDeclaration')declared.add(node.id.name)
    if(node.type==='VariableDeclaration')for(const d of node.declarations){
      if(d.id.type==='Identifier'&&callable(d.init))declared.add(d.id.name)
    }
  }
  let found=false
  const inspect=node=>{
    if(node.type==='SequenceExpression'){node.expressions.forEach(inspect);return}
    if(node.type!=='AssignmentExpression'||node.operator!=='=')return
    const {left,right}=node
    if(left.type==='MemberExpression'&&left.object.name==='exports'&&!left.computed&&
      left.property.name===name)found=callable(right)||right.type==='Identifier'&&declared.has(right.name)
    inspect(right)
  }
  for(const node of ast.body)if(node.type==='ExpressionStatement')inspect(node.expression)
  const walk=(node,parent)=>{
    if(!node||typeof node!=='object')return
    if(['ImportExpression','WithStatement'].includes(node.type))deny('FACTORY_DEPENDENCY')
    if(node.type==='Identifier'){
      const member=parent?.type==='MemberExpression'&&!parent.computed&&parent.property===node
      const key=parent?.type==='Property'&&!parent.computed&&!parent.shorthand&&parent.key===node
      if(!member&&!key&&reserved.has(node.name))deny('FACTORY_DEPENDENCY')
      if(node.name==='exports'&&!member&&!key){
        const property=parent?.type==='MemberExpression'&&parent.object===node&&!parent.computed
        if(!property&&!(parent?.arguments?.[0]===node&&metadata(parent)))deny('FACTORY_SCOPE')
      }
    }
    if(node.type==='MemberExpression'&&['globalThis','window','self'].includes(node.object.name)&&
      (node.computed||reserved.has(node.property.name)))deny('FACTORY_DEPENDENCY')
    for(const child of Object.values(node)){
      if(Array.isArray(child)){for(const entry of child)walk(entry,node)}
      else if(child&&typeof child==='object'&&child.type)walk(child,node)
    }
  }
  walk(ast)
  if(!found)deny('FACTORY_EXPORT')
  return true
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    const buffers=[]
    let size=0
    for await(const chunk of process.stdin){
      if((size+=chunk.length)>4_000_000)deny('FACTORY_INPUT')
      buffers.push(chunk)
    }
    validate(Buffer.concat(buffers).toString('utf8'),process.argv[2])
    process.stdout.write('OK')
  }catch(error){
    const code=error?.message
    process.stdout.write(/^FACTORY_[A-Z_]+$/.test(code)?code:'FACTORY_SYNTAX')
    process.exitCode=2
  }
}
