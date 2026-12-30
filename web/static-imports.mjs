// Parse only the supplied bytes. Never load the named packages or evaluate a tsconfig.
import ts from './node_modules/typescript/lib/typescript.js'

const decoder=new TextDecoder('utf8',{fatal:true})
export function dependencies(path,bytes){
  if(!Buffer.isBuffer(bytes)||!bytes.length||bytes.length>160*1024)return
  const tree=ts.createSourceFile(path,decoder.decode(bytes),ts.ScriptTarget.Latest,true)
  if(tree.parseDiagnostics.length)return
  const statics=[],types=[
    // A reference path is relative to its declaring file. The ambient
    // directives need a type environment, not an npm runtime lookup.
    ...tree.referencedFiles.map(({fileName:p})=>/^(?:\.{1,2}\/|\/)/.test(p)?p:'./'+p),
    ...tree.typeReferenceDirectives.map(r=>'types:'+r.fileName),
    ...tree.libReferenceDirectives.map(r=>'lib:'+r.fileName)
  ]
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
    // Includes wrapped calls, non-null assertions and borrowed loaders.
    // A shadowed local of this name also requires review.
    if(ts.isCallExpression(node)&&node.expression.kind===ts.SyntaxKind.ImportKeyword||
       ts.isIdentifier(node)&&node.text==='require'&&!ts.isTypeNode(node.parent)||
       ts.isElementAccessExpression(node)&&node.argumentExpression?.text==='require')indirect=true
    ts.forEachChild(node,visit)
  }
  visit(tree)
  // Only the local audit receives names. Report counts, never specifiers.
  return {statics,types,indirect}
}
