// Read-only planning over already admitted candidate bytes. No OS module
// resolver, project configuration, test execution, emitted JS or file output.
import ts from './node_modules/typescript/lib/typescript.js'
import {possibleEvidenceName} from './project-proof.mjs'
import {digest,insist} from './studio-delegate.mjs'

const script=/\.(?:[cm]?[jt]s|[jt]sx)$/
const isLocal=s=>/^(?:\.{1,2}|@)\//.test(s)
const decoder=new TextDecoder('utf8',{fatal:true})
function dependencies(path,bytes){
  if(!Buffer.isBuffer(bytes)||!bytes.length||bytes.length>160*1024)return
  const tree=ts.createSourceFile(path,decoder.decode(bytes),ts.ScriptTarget.Latest,true)
  if(tree.parseDiagnostics.length)return
  const statics=[],types=[
    ...tree.referencedFiles,...tree.typeReferenceDirectives,...tree.libReferenceDirectives
  ].map(r=>r.fileName)
  let indirect=false
  const add=(node,erased)=>{
    if(node&&ts.isStringLiteral(node)&&node.text)(erased?types:statics).push(node.text)
    else indirect=true
  }
  for(const stmt of tree.statements){
    if(ts.isImportDeclaration(stmt)||ts.isExportDeclaration(stmt)){
      if(!stmt.moduleSpecifier)continue
      const clause=stmt.importClause??stmt.exportClause
      const bindings=clause?.namedBindings??clause
      const erased=stmt.isTypeOnly||clause?.isTypeOnly||!clause?.name&&
        bindings?.elements?.length&&bindings.elements.every(e=>e.isTypeOnly)
      add(stmt.moduleSpecifier,erased)
    }else if(ts.isImportEqualsDeclaration(stmt)&&ts.isExternalModuleReference(stmt.moduleReference)){
      add(stmt.moduleReference.expression,stmt.isTypeOnly)
    }
  }
  function visit(node){
    if(ts.isImportTypeNode(node)){
      if(ts.isLiteralTypeNode(node.argument))add(node.argument.literal,true)
      else indirect=true
    }
    if(ts.isCallExpression(node)){
      const callee=node.expression
      if(callee.kind===ts.SyntaxKind.ImportKeyword||
        ts.isIdentifier(callee)&&callee.text==='require'||
        ts.isPropertyAccessExpression(callee)&&callee.name.text==='require'||
        ts.isElementAccessExpression(callee)&&callee.argumentExpression?.text==='require')indirect=true
    }
    ts.forEachChild(node,visit)
  }
  visit(tree)
  // Names are compared only in process. Report counts, never specifiers.
  return {statics,types,indirect}
}

function hosts(before,after,blocks){
  const paths=new Set(blocks.filter(b=>b.fragment==='body').flatMap(b=>b.targets))
  const out={targets:paths.size,tsx:0,local:0,other:0,types:0,indirect:false,changed:false,unparsed:0}
  for(const path of paths){
    if(path.endsWith('.tsx'))out.tsx++
    if(!script.test(path)){out.unparsed++;continue}
    let a,b
    try{a=dependencies(path,before.get(path));b=dependencies(path,after.get(path))}
    catch{out.unparsed++;continue}
    if(!a||!b){out.unparsed++;continue}
    if(JSON.stringify(a)!==JSON.stringify(b))out.changed=true
    if(a.indirect||b.indirect)out.indirect=true
    out.types+=b.types.length
    for(const ref of b.statics)out[isLocal(ref)?'local':'other']++
  }
  return out
}

export async function nextScope({profile,candidate,receipt,inspection,service,source}){
  const {original,blocks,proof,imports=[]}=source
  const files=candidate.files, indexed=new Map(proof.files.map(f=>[f.path,f.hash]))
  const extra={count:imports.length,outsideEvidenceNames:0,scripts:0,data:0,other:0}
  for(const {path,sha256} of imports){
    insist(!indexed.has(path)&&files.has(path)&&digest(files.get(path))===sha256,'CHANGED')
    if(!possibleEvidenceName(profile,path))extra.outsideEvidenceNames++
    extra[script.test(path)?'scripts':path.endsWith('.json')?'data':'other']++
  }
  const host=hosts(original,files,blocks)
  const stages=[]
  if(extra.count)stages.push(extra.outsideEvidenceNames?'REPLAN_INPUT_SCOPE':'VERIFY_EVIDENCE_INPUTS')
  let assets
  if(!inspection.ok){
    if(inspection.code==='ASSET_UNRESOLVED'&&receipt.offlineProof===true&&
      receipt.structure?.ok===true&&imports.length&&service.auditAssets){
      const offline={indexed,imports:new Map(imports.map(x=>[x.path,x.sha256]))}
      const {catalogs,references,uniqueAssets}=await service.auditAssets({files,offline})
      if([catalogs,references,uniqueAssets].every(n=>Number.isSafeInteger(n)&&n>0)&&
        catalogs<=imports.length&&catalogs<=references&&references<=catalogs*256&&uniqueAssets<=references)
        assets={reason:'DECLARED_ROOT',lists:catalogs,references,uniqueAssets}
    }
    stages.push(assets?'PROVE_NATIVE_ASSET_ROOT':'REVIEW_NATIVE_STRUCTURE')
  }
  if(host.targets){
    if(host.unparsed||host.changed||host.indirect)stages.push('REVIEW_HOST_IMPORTS')
    stages.push(host.tsx?'TEST_FRAMEWORK_HOST':host.local||host.other||host.types||host.indirect||host.unparsed||host.changed?
      'TEST_MODULE_WITH_DEPENDENCIES':'TEST_WHOLE_MODULE')
  }
  stages.push('VERIFY_BOTH_SURFACES','VERIFY_PLATFORM_REVISION','VERIFY_SIGNED_DEVICE')
  return {advisory:true,canDispatch:false,requiresNewApproval:true,inputs:extra,host,
    ...(assets?{assets}:{}),stages}
}
