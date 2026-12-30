// Static proof only. No TS resolver, project reads, source execution or URL output.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'

const digest=value=>createHash('sha256').update(value,'utf8').digest('hex')
const hash=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
const folded=s=>s.normalize('NFKC').toLowerCase()
const dangerous=new Set([...Object.getOwnPropertyNames(Object.prototype),'prototype','__esModule'].map(folded))
const reserved=new Set(('arguments eval await break case catch class const continue debugger default delete '+
  'do else enum export extends false finally for function if implements import in instanceof interface let '+
  'new null package private protected public return static super switch this throw true try typeof var '+
  'void while with yield').split(' '))
const MiB=1024*1024
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal('ATLAS_'+code)}

function pins(rows){
  check(Array.isArray(rows)&&rows.length===22,'ROWS')
  const origins=new Set(),images=new Set(),out=[]
  let total=0
  for(const row of rows){
    check(Array.isArray(row)&&row.length===3,'ROW')
    const [origin,image,bytes]=row
    check(hash(origin)&&hash(image)&&!origins.has(origin)&&!images.has(image),'HASH')
    check(Number.isSafeInteger(bytes)&&bytes>0&&bytes<=5*MiB&&(total+=bytes)<=16*MiB,'SIZE')
    origins.add(origin)
    images.add(image)
    out.push([origin,image,bytes])
  }
  return out
}

function id(node){
  check(node&&ts.isIdentifier(node),'NAME')
  const key=node.text
  check(key.length<=160&&/^[$_\p{ID_Start}][$\p{ID_Continue}]*$/u.test(key)&&
    !reserved.has(key)&&!dangerous.has(folded(key)),'NAME')
  return key
}
function image(ref){
  // Leading parent segments are part of the pinned source identity. They are
  // never resolved against the local machine or copied into the browser.
  check(ref.length<=480&&ref.isWellFormed()&&/^(?:\.\/|(?:\.\.\/)+)/.test(ref),'PATH')
  const parts=ref.replace(/^(?:\.\/|(?:\.\.\/)+)/,'').split('/')
  for(const part of parts){
    const name=folded(part)
    check(part.length<=160&&/^[\p{L}\p{N}_@$-][\p{L}\p{N}\p{M}_@$. -]*$/u.test(part)&&
      !/[. ]$/.test(part)&&!/[\\/%?#:\p{Cc}\p{Cf}]/u.test(name)&&!name.startsWith('.')&&
      !/^(?:node_modules|(?:con|prn|aux|nul|lpt\d|com\d)(?:\..*)?)$/.test(name),'PATH')
  }
  check(/\.(?:png|jpe?g)$/.test(ref),'FORMAT')
  return {origin:digest(ref),png:ref.endsWith('.png')}
}
const modifiers=(node,...allowed)=>(node.modifiers??[]).every(m=>allowed.includes(m.kind))
const K=ts.SyntaxKind

function literal(stmt){
  const list=stmt.declarationList
  check(stmt.modifiers?.length===1&&modifiers(stmt,K.ExportKeyword)&&
    (list.flags&ts.NodeFlags.BlockScoped)===ts.NodeFlags.Const&&
    list.declarations.length===1,'DECLARATION')
  const [decl]=list.declarations
  const init=decl.initializer
  check(init&&!decl.exclamationToken,'DECLARATION')
  const constant=ts.isAsExpression(init)
  if(constant)check(ts.isTypeReferenceNode(init.type)&&ts.isIdentifier(init.type.typeName)&&
    init.type.typeName.text==='const'&&!init.type.typeArguments,'CONST')
  const object=constant?init.expression:init
  check(ts.isObjectLiteralExpression(object)&&object.properties.length===(constant?21:4),'OBJECT')
  return {constant,name:id(decl.name),props:object.properties}
}
function mapping(props,imports,constant){
  const names=new Set(),values=new Set(),out=[]
  let shorthand=0
  for(const p of props){
    const short=ts.isShorthandPropertyAssignment(p)
    check((short&&!p.objectAssignmentInitializer)||(!constant&&ts.isPropertyAssignment(p)),'PROPERTY')
    if(short)shorthand++
    const key=!short&&ts.isStringLiteral(p.name)?p.name.text:id(p.name)
    const value=id(short?p.name:p.initializer)
    const item=imports.get(value)
    check(/^[\p{ID_Start}_$][\p{ID_Continue}$-]{0,159}$/u.test(key)&&
      !dangerous.has(folded(key))&&!names.has(folded(key)),'KEY')
    check(item&&!values.has(value),'BINDING')
    names.add(folded(key))
    values.add(value)
    out.push({key,...item})
  }
  check(shorthand===(constant?21:1),'SHORTHAND')
  return out
}

function inspect(source,sha256,rows){
  check(typeof source==='string'&&source.isWellFormed()&&!source.includes('\0')&&
    Buffer.byteLength(source,'utf8')<=8_000_000&&hash(sha256)&&digest(source)===sha256,'SOURCE')
  const bound=pins(rows)
  const file=ts.createSourceFile('atlas.ts',source,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length&&!file.referencedFiles.length&&
    !file.typeReferenceDirectives.length&&!file.libReferenceDirectives.length,'SYNTAX')
  const imports=new Map(),paths=new Set(),names=new Set()
  let tiles,page
  function declare(name){
    check(!names.has(name),'DUPLICATE')
    names.add(name)
  }
  // Only the two data declarations are projected. In particular no caller
  // can supply an initializer or loader to run as part of this proof.
  for(const stmt of file.statements){
    if(ts.isImportDeclaration(stmt)){
      const clause=stmt.importClause
      check(clause?.name&&!clause.isTypeOnly&&!clause.namedBindings&&!stmt.attributes&&
        !stmt.modifiers?.length&&ts.isStringLiteral(stmt.moduleSpecifier),'IMPORT')
      const name=id(clause.name),ref=stmt.moduleSpecifier.text
      declare(name)
      const item=image(ref)
      check(!paths.has(folded(ref)),'DUPLICATE')
      paths.add(folded(ref))
      imports.set(name,item)
    }else if(ts.isVariableStatement(stmt)){
      const obj=literal(stmt)
      declare(obj.name)
      if(obj.constant){check(!tiles,'DUPLICATE');tiles=obj.props}
      else{check(!page,'DUPLICATE');page=obj.props}
    }else if(ts.isFunctionDeclaration(stmt)){
      check(stmt.body&&modifiers(stmt,K.ExportKeyword,K.AsyncKeyword),'FUNCTION')
      declare(id(stmt.name))
    }else{
      check((ts.isTypeAliasDeclaration(stmt)||ts.isInterfaceDeclaration(stmt))&&
        modifiers(stmt,K.ExportKeyword),'STATEMENT')
      declare(id(stmt.name))
    }
  }
  check(imports.size===24&&[...imports.values()].filter(i=>i.png).length===22,'COUNT')
  check(tiles&&page,'DECLARATION')
  function edges(n){
    check(!ts.isImportTypeNode(n)&&!ts.isImportEqualsDeclaration(n)&&
      !ts.isMetaProperty(n)&&n.kind!==K.ImportKeyword&&
      !(ts.isIdentifier(n)&&n.text==='require')&&
      !(ts.isImportDeclaration(n)&&n.parent!==file),'IMPORT')
    if(ts.isStringLiteralLike(n)&&!ts.isImportDeclaration(n.parent))
      check(!/\.(?:png|jpe?g|webp|avif|svg|gif)(?:$|[?#])/i.test(n.text),'EXTRA')
    ts.forEachChild(n,edges)
  }
  edges(file)
  const sprites=mapping(tiles,imports,true),pages=mapping(page,imports,false)
  check(sprites.every((v,i)=>v.png&&v.origin===bound[i][0]),'ORDER')
  const first=new Set(sprites.map(v=>v.origin))
  check(pages.filter(v=>!v.png).length===2&&
    pages.some(v=>v.png&&v.origin===bound[21][0])&&pages.some(v=>first.has(v.origin)),'PAGE')
  const keys=Object.freeze(sprites.map(v=>v.key))
  const proof=digest(JSON.stringify(['atlas-v1',sha256,bound,keys,pages.map(v=>[v.key,v.origin])]))
  return Object.freeze({keys,proof})
}

export function atlas(source,sha256,rows){
  try{return inspect(source,sha256,rows)}
  catch(error){throw new Error(error instanceof Refusal?error.message:'ATLAS_INPUT')}
}
