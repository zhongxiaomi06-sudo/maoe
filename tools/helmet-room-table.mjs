// Project only the approved resources of the previously bound TS source.
// No module loading, evaluation, URL handling or filesystem resolution.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'

const K=ts.SyntaxKind
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const reserved=new Set(('arguments eval await break case catch class const continue debugger default delete '+
  'do else enum export extends false finally for function if implements import in instanceof interface let '+
  'new null package private protected public return static super switch this throw true try typeof var '+
  'void while with yield').split(' '))
const unsafe=new Set([...Object.getOwnPropertyNames(Object.prototype),'prototype','__esModule']
  .map(s=>s.toLowerCase()))

class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal('ROOM_TABLE_'+code)}

function pins(list,seen){
  check(Array.isArray(list)&&list.length===14&&Reflect.ownKeys(list).length===15,'PINS')
  const out=[]
  for(let i=0;i<14;i++){
    const d=Object.getOwnPropertyDescriptor(list,i)
    const pin=d?.value
    check(d?.enumerable&&typeof pin==='string'&&/^[0-9a-f]{64}$/.test(pin)&&!seen.has(pin),'PINS')
    seen.add(pin)
    out.push(pin)
  }
  return out
}

function name(n){
  check(n&&ts.isIdentifier(n)&&n.getText()===n.text,'NAME')
  const key=n.text
  check(/^[A-Za-z_$][A-Za-z0-9_$]{0,159}$/.test(key)&&!reserved.has(key)&&
    !unsafe.has(key.toLowerCase()),'NAME')
  return key
}

function fileOf(source){
  check(typeof source==='string'&&source.isWellFormed()&&source.length&&
    Buffer.byteLength(source)<=256*1024&&!source.includes('\0'),'INPUT')
  const file=ts.createSourceFile('room.ts',source,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length&&!file.referencedFiles.length&&!file.typeReferenceDirectives.length&&
    !file.libReferenceDirectives.length&&!file.pragmas.size,'SYNTAX')
  check(file.statements.length===6,'COUNT')
  return file
}

function declaration(s,seen){
  check(ts.isVariableStatement(s)&&s.modifiers?.length===1&&s.modifiers[0].kind===K.ExportKeyword,
    'DECLARATION')
  const list=s.declarationList
  check(list.getFirstToken()?.kind===K.ConstKeyword&&list.declarations.length===1,'DECLARATION')
  const [d]=list.declarations,v=d.initializer
  check(!d.exclamationToken&&!d.type&&v&&ts.isAsExpression(v)&&ts.isTypeReferenceNode(v.type)&&
    ts.isIdentifier(v.type.typeName)&&v.type.getText()==='const','DECLARATION')
  const id=name(d.name)
  // The grammar includes no other bindings, imports or scopes. These six
  // unique locals cannot shadow the single intrinsic in the summary.
  check(id!=='Object'&&!seen.has(id),'BINDING')
  seen.add(id)
  return {id,node:v.expression}
}

function fields(node,count){
  check(ts.isObjectLiteralExpression(node)&&node.properties.length===count,'OBJECT')
  const keys=new Set()
  return node.properties.map(p=>{
    check(ts.isPropertyAssignment(p)&&!p.questionToken&&!p.exclamationToken&&!p.modifiers,'FIELD')
    const key=name(p.name)
    check(!keys.has(key),'KEY')
    keys.add(key)
    return [key,p.initializer]
  })
}

function literal(n){
  check(ts.isStringLiteral(n)&&n.getText().slice(1,-1)===n.text&&n.text.isWellFormed()&&
    n.text.length&&Buffer.byteLength(n.text)<=256&&!/[\p{Cc}\u2028\u2029]/u.test(n.text),'TEXT')
  return n.text
}

function address(n){
  const text=literal(n)
  check(/^https:\/\/[^/\\\s?#]+(?:[/?#][^\s\\]*)?$/.test(text),'ADDRESS')
  return sha(text)
}

function label(n){
  check(ts.isStringLiteral(n)&&n.text.isWellFormed()&&!n.text.includes('//'),'LABEL')
}

function summary(arr,names){
  check(ts.isArrayLiteralExpression(arr)&&arr.elements.length===3,'SUMMARY')
  for(const [i,node] of arr.elements.entries()){
    const [[,first],[,second],[,call]]=fields(node,3)
    label(first)
    label(second)
    check(ts.isCallExpression(call)&&!call.questionDotToken&&!call.typeArguments&&
      call.arguments.length===1,'SUMMARY')
    const target=call.expression
    check(ts.isPropertyAccessExpression(target)&&!target.questionDotToken&&
      ts.isIdentifier(target.expression)&&target.expression.getText()==='Object'&&
      target.name.getText()==='values'&&name(call.arguments[0])===names[i],'SUMMARY')
  }
}

function project(file,origins,contents){
  const seen=new Set(),decls=file.statements.map(s=>declaration(s,seen))
  const names=[],keys=[],data=[]
  let index=0
  for(const i of [0,1,3]){
    const {id,node}=decls[i],row=Object.create(null)
    for(const [key,value] of fields(node,i===0?10:2)){
      check(address(value)===origins[index],'ORIGIN')
      const ext=index<11?'.webp':index===11?'.png':'.glb'
      row[key]='./r/'+contents[index++]+ext
    }
    names.push(id)
    keys.push(Object.keys(row))
    data.push(row)
  }
  // Omitted records are validated in place, never mapped or returned.
  const first=address(fields(decls[2].node,1)[0][1])
  const second=omitted(decls[4].node)
  check(new Set([...origins,first,second]).size===16,'DUPLICATE')
  summary(decls[5].node,names)
  return {names,keys,data}
}

function omitted(node){
  const values=fields(node,2).map(([,n])=>n)
  check(values.every(n=>ts.isStringLiteral(n)),'OMITTED')
  const [a,b]=values[0].text.startsWith('https://')?values:values.reverse()
  label(b)
  return address(a)
}

export function projectTable(source,origins,sha256){
  try{
    const seen=new Set(),identities=pins(origins,seen),contents=pins(sha256,seen)
    return project(fileOf(source),identities,contents)
  }catch(error){
    // Never return parser diagnostics, source snippets or arbitrary error text.
    throw Error(error instanceof Refusal?error.message:'ROOM_TABLE_SYNTAX')
  }
}
