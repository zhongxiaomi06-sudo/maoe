// Static contract for the emitted host ESM. Resolution of relative module
// edges and the remaining free-name check belong to the ordinary linker.
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'

export const hostMembers=Object.freeze([
  'Group','MeshBasicNodeMaterial','Vector3','Data3DTexture','BufferGeometry',
  'BufferAttribute','Mesh','Sphere','Box3','RedFormat','NearestFilter','RepeatWrapping',
])
const constructs=[1,1,2,1,2,8,2,1,1]
const totals=[...constructs,1,1,1]
const globals=new Set(['Worker','navigator','performance'])
const blocked=new Set(['SharedWorker','importScripts','require','eval','Function'])
const literal=n=>ts.isStringLiteral(n)&&n.getText().slice(1,-1)===n.text
const relative=s=>/^\.{1,2}\//.test(s)&&!/[\\%?#\x00-\x1f]/.test(s)
const direct=(m,id)=>ts.isPropertyAccessExpression(m)&&m.expression===id&&!m.questionDotToken
class Refusal extends Error {}
function check(value,code){if(!value)throw new Refusal('HOST_'+code)}

function paths(workers){
  check(workers&&typeof workers==='object'&&!Array.isArray(workers)&&
    [null,Object.prototype].includes(Object.getPrototypeOf(workers))&&
    Reflect.ownKeys(workers).length===2,'PINS')
  const seen=new Set(),pending=new Set()
  for(const role of ['mesh','detail']){
    const d=Object.getOwnPropertyDescriptor(workers,role)
    check(d?.enumerable&&typeof d.value==='string'&&/^[0-9a-f]{64}$/.test(d.value)&&
      !seen.has(d.value),'PINS')
    seen.add(d.value)
    pending.add('./'+role+'-'+d.value+'.js')
  }
  return pending
}

function importsAndExports(file,entry){
  let namespace=null
  const names=new Set()
  let constants=0,classes=0,functions=0
  for(const s of file.statements){
    if(ts.isImportDeclaration(s)){
      check(!s.attributes&&literal(s.moduleSpecifier),'IMPORT')
      const ref=s.moduleSpecifier.text,c=s.importClause,b=c?.namedBindings
      if(ref==='three/webgpu'){
        check(entry&&!namespace&&!c?.name&&b&&ts.isNamespaceImport(b)&&
          !globals.has(b.name.text),'LIBRARY')
        namespace=b
      }else{
        check(relative(ref),'IMPORT')
        if(!entry)continue
        check(!c?.name&&b&&ts.isNamedImports(b)&&b.elements.length,'IMPORT')
        for(const item of b.elements){
          const name=item.propertyName??item.name
          check(ts.isIdentifier(name)&&name.text!=='default','IMPORT')
          const key=ref+'\0'+name.text
          check(!names.has(key),'IMPORT')
          names.add(key)
        }
      }
      continue
    }
    if(ts.isExportDeclaration(s)){
      check(!entry&&(!s.moduleSpecifier||
        literal(s.moduleSpecifier)&&relative(s.moduleSpecifier.text)&&!s.attributes),'EXPORT')
      continue
    }
    if(!entry)continue
    check(!ts.isExportAssignment(s),'EXPORT')
    if(!s.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword))continue
    check(!s.modifiers.some(m=>m.kind===ts.SyntaxKind.DefaultKeyword),'EXPORT')
    if(ts.isVariableStatement(s)){
      const list=s.declarationList
      check(list.flags&ts.NodeFlags.Const&&list.declarations.length===1&&
        ts.isIdentifier(list.declarations[0].name),'EXPORT')
      constants++
    }else if(ts.isClassDeclaration(s)&&s.name)classes++
    else if(ts.isFunctionDeclaration(s)&&s.name)functions++
    else check(false,'EXPORT')
  }
  if(entry){
    check(namespace,'LIBRARY')
    check(names.size===12,'IMPORT')
    check(constants===1&&classes===1&&functions===1,'EXPORT')
  }
  return namespace
}

// Constants must be data reads. Follow parentheses so a wrapped assignment,
// delete, call or destructuring target cannot masquerade as a read.
function read(n){
  let p=n.parent
  while(ts.isParenthesizedExpression(p)){n=p;p=p.parent}
  return !ts.isAssignmentTarget(n)&&!ts.isDeleteExpression(p)&&
    !((ts.isPropertyAccessExpression(p)||ts.isElementAccessExpression(p)||
       ts.isNewExpression(p)||ts.isCallExpression(p))&&p.expression===n)&&
    !(ts.isTaggedTemplateExpression(p)&&p.tag===n)
}

function inspect(u,entry,pending){
  const ns=importsAndExports(u.file,entry)
  const counts=hostMembers.map(()=>0)
  function library(id){
    const member=id.parent
    check(u.bound(id,ns)&&direct(member,id),'MEMBER')
    const i=hostMembers.indexOf(member.name.text),p=member.parent
    check(i>=0,'MEMBER')
    if(i<constructs.length)check(ts.isNewExpression(p)&&p.expression===member,'CONSTRUCTOR')
    else check(read(member),'CONSTANT')
    counts[i]++
  }
  function browser(id){
    const p=id.parent,name=id.text
    check(!u.symbol(id)&&id.getText()===name,'SHADOW')
    if(name==='Worker'){
      check(entry&&ts.isNewExpression(p)&&p.expression===id&&p.arguments?.length===1&&
        literal(p.arguments[0])&&pending.delete(p.arguments[0].text),'WORKER')
    }else if(name==='navigator'){
      check(direct(p,id)&&p.name.text==='hardwareConcurrency'&&read(p),'NAVIGATOR')
    }else{
      const call=p.parent
      check(direct(p,id)&&p.name.text==='now'&&ts.isCallExpression(call)&&call.expression===p&&
        !call.questionDotToken&&!call.arguments.length,'PERFORMANCE')
    }
  }
  function visit(n){
    check(n.kind!==ts.SyntaxKind.ImportKeyword&&!ts.isMetaProperty(n),'DYNAMIC')
    if(ts.isElementAccessExpression(n)&&ts.isStringLiteralLike(n.argumentExpression))
      check(!globals.has(n.argumentExpression.text)&&!blocked.has(n.argumentExpression.text),'DYNAMIC')
    if(ts.isIdentifier(n)){
      check(!blocked.has(n.text),'DYNAMIC')
      if(globals.has(n.text))browser(n)
      if(ns&&n.text===ns.name.text&&n!==ns.name&&
        (!ts.isIdentifierName(n)||ts.isShorthandPropertyAssignment(n.parent)))library(n)
    }
    ts.forEachChild(n,visit)
  }
  visit(u.file)
  if(entry){
    check(pending.size===0,'WORKER')
    check(counts.every((n,i)=>n===totals[i]),'COUNTS')
  }
  return true
}

export function checkHostProfile(esm,entry,workers){
  try{
    check(typeof esm==='string'&&esm.trim()&&Buffer.byteLength(esm)<=16_000_000&&
      typeof entry==='boolean','INPUT')
    const pending=paths(workers)
    return inspect(unit(esm),entry,pending)
  }catch(error){
    throw Error(error instanceof Refusal?error.message:'HOST_SYNTAX')
  }
}
