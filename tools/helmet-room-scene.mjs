// Only inspect the scene's lexical bindings. No module resolution, emit or evaluation.
import ts from '../web/node_modules/typescript/lib/typescript.js'

const K=ts.SyntaxKind
const reads=[1,2,2,3,2,3,1,3,3,2,2,0,1,1]
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal(code)}
function id(n){return !!n&&ts.isIdentifier(n)}

function parse(source){
  check(typeof source==='string'&&source.isWellFormed(),'INPUT')
  const name='scene.ts'
  const file=ts.createSourceFile(name,source,ts.ScriptTarget.ESNext,true,ts.ScriptKind.TS)
  check(!file.parseDiagnostics.length,'SYNTAX')
  const program=ts.createProgram([name],{
    target:ts.ScriptTarget.ESNext,noLib:true,noResolve:true,noEmit:true,types:[],
    moduleDetection:ts.ModuleDetectionKind.Force,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:x=>x,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===name?file:undefined,fileExists:n=>n===name,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  check(!file.bindDiagnostics.length,'SYNTAX')
  return {file,checker}
}

// These are syntactic identities only. Never resolve a module on disk.
function resourceImport(specifier,parts){
  if(parts.length!==4||parts[0]!=='..'||specifier.getText().slice(1,-1)!==specifier.text)return false
  const [,folder,sub,leaf]=parts
  const segment=/^[A-Za-z_$][A-Za-z0-9_$]*$/
  return folder.length===8&&sub.length===12&&leaf.length===6&&
    segment.test(folder)&&segment.test(leaf)&&sub.includes('-')&&
    sub.split('-').every(part=>segment.test(part))
}

function bindings(statements,table){
  const {names,keys}=table
  check(Array.isArray(names)&&names.length===3&&new Set(names).size===3&&
    Array.isArray(keys)&&keys.length===3,'TABLE')
  for(const [i,size] of [10,2,2].entries()){
    const row=keys[i]
    check(Array.isArray(row)&&row.length===size&&new Set(row).size===size&&
      [...row].every(key=>typeof key==='string'&&key.length>0),'TABLE')
  }
  const seen=new Set()
  const groups=statements.filter(ts.isImportDeclaration)
  check(groups.length===3,'IMPORT')
  const [api,resources,decoders]=groups.map((s,i)=>{
    const c=s.importClause,list=c?.namedBindings,m=s.moduleSpecifier
    check(c&&!c.isTypeOnly&&!c.name&&list&&ts.isNamedImports(list)&&!s.attributes&&
      ts.isStringLiteral(m)&&m.text.length>0&&!/[\\%?#:\0]/.test(m.text),'IMPORT')
    const path=m.text.split('/')
    check(i===0?/^(?:@[\w.-]+\/)?[\w-][\w.-]*(?:\/[\w-][\w.-]*)*$/.test(m.text):
      i===1?resourceImport(m,path):
      path.length===2&&path[0]==='.'&&
      path.slice(1).every(part=>part&&part!=='.'&&part!=='..')&&!path.at(-1).includes('.'),'IMPORT')
    const items=list.elements
    check(items.length===[3,3,2][i],'IMPORT')
    for(const item of items){
      check(!item.propertyName&&id(item.name)&&!seen.has(item.name.text),'IMPORT')
      seen.add(item.name.text)
    }
    const values=items.filter(item=>!item.isTypeOnly)
    check(values.length===[1,3,2][i],'IMPORT')
    return values
  })
  check(resources.every((item,i)=>item.name.text===names[i]),'TABLE')
  return {scope:api[0],resources,decoders,seen}
}

function published(s){
  if(!s.modifiers?.length)return false
  check(s.modifiers.length===1&&s.modifiers[0].kind===K.ExportKeyword,'EXPORT')
  return true
}

function factoryOf(statements){
  const constants=statements.filter(ts.isVariableStatement)
  const functions=statements.filter(ts.isFunctionDeclaration)
  check(statements.length===15&&statements.filter(ts.isInterfaceDeclaration).length===5&&
    statements.filter(ts.isTypeAliasDeclaration).length===3&&
    constants.length===2&&functions.length===2,'TOP')
  check(constants.filter(published).length===1&&functions.filter(published).length===1,'EXPORT')
  for(const s of constants){
    const list=s.declarationList,[d]=list.declarations
    check(list.getFirstToken()?.kind===K.ConstKeyword&&list.declarations.length===1&&
      id(d.name)&&d.type&&d.initializer&&ts.isObjectLiteralExpression(d.initializer)&&
      d.initializer.properties.length===(published(s)?3:5)&&
      !d.initializer.properties.some(ts.isSpreadAssignment),'CONSTANT')
  }
  for(const f of functions){
    check(id(f.name)&&f.body&&!f.asteriskToken&&f.parameters.length===(published(f)?2:0),'FUNCTION')
  }
  const factory=functions.find(published)
  const last=factory.body.statements.at(-1)
  const object=last?.expression
  check(last&&ts.isReturnStatement(last)&&factory.body.statements.filter(ts.isReturnStatement).length===1&&
    object&&ts.isObjectLiteralExpression(object)&&
    object.properties.length===15,'RETURN')
  const keys=new Set()
  for(const [i,p] of object.properties.entries()){
    check(id(p.name)&&!keys.has(p.name.text),'METHOD')
    keys.add(p.name.text)
    if(i<8)check(ts.isShorthandPropertyAssignment(p)&&!p.objectAssignmentInitializer,'METHOD')
    else check(ts.isPropertyAssignment(p)&&
      (i===12||i===13?id(p.initializer):ts.isArrowFunction(p.initializer)),'METHOD')
  }
  return factory
}

function scopeCall(call,factory){
  const d=call.parent
  check(ts.isVariableDeclaration(d)&&d.initializer===call&&id(d.name)&&
    ts.isVariableDeclarationList(d.parent)&&ts.isVariableStatement(d.parent.parent)&&
    d.parent.parent.parent===factory.body,'SCOPE')
  const [canvas,options]=call.arguments
  check(id(canvas)&&ts.isObjectLiteralExpression(options)&&options.properties.length===2,'ARGUMENTS')
  const brief=p=>ts.isShorthandPropertyAssignment(p)&&!p.objectAssignmentInitializer
  const props=options.properties,rect=props.find(ts.isPropertyAssignment)
  check(props.some(brief)&&rect&&id(rect.name)&&ts.isObjectLiteralExpression(rect.initializer)&&
    rect.initializer.properties.length===4&&rect.initializer.properties.every(brief)&&
    new Set(rect.initializer.properties.map(p=>p.name.text)).size===4&&
    props[0].name.text!==props[1].name.text,'ARGUMENTS')
}

function resource(n,row){
  let member=n.parent
  check(ts.isPropertyAccessExpression(member)&&member.expression===n&&
    !member.questionDotToken&&id(member.name),'RESOURCE')
  const index=row.indexOf(member.name.text)
  check(index>=0,'KEY')
  // Type assertions, parentheses and non-null assertions cannot hide a write.
  while(ts.isParenthesizedExpression(member.parent)||ts.isAsExpression(member.parent)||
    ts.isTypeAssertionExpression(member.parent)||ts.isNonNullExpression(member.parent)||
    ts.isSatisfiesExpression(member.parent))member=member.parent
  const p=member.parent
  check(!ts.isAssignmentTarget(member)&&!ts.isDeleteExpression(p)&&
    !(p.expression===member&&(ts.isPropertyAccessExpression(p)||ts.isElementAccessExpression(p)||
      ts.isCallExpression(p)||ts.isNewExpression(p)))&&
    !(ts.isTaggedTemplateExpression(p)&&p.tag===member),'READ')
  return index
}

function inspect(source,table){
  const {file,checker}=parse(source)
  const {scope,resources,decoders,seen}=bindings(file.statements,table)
  const factory=factoryOf(file.statements)
  const counts=table.keys.map(row=>row.map(()=>0))
  const calls=new Set()
  function use(n,type){
    // A type query uses the value namespace. A local with the same spelling
    // must never credit its shadowed import, even in a shorthand property.
    const kind=type&&!ts.isInTypeQuery(n)?ts.SymbolFlags.Type:ts.SymbolFlags.Value
    const symbol=checker.resolveName(n.text,n,kind|ts.SymbolFlags.Alias,false)
    const decls=symbol?.declarations
    const item=decls?.find(ts.isImportSpecifier)
    if(!item)return
    check(decls.length===1&&item.isTypeOnly===type,'BINDING')
    if(type)return
    const i=resources.indexOf(item)
    if(i>=0){
      counts[i][resource(n,table.keys[i])]++
      return
    }
    const call=n.parent
    check((item===scope||decoders.includes(item))&&!calls.has(item)&&
      ts.isCallExpression(call)&&call.expression===n&&!call.questionDotToken&&
      call.arguments.length===(item===scope?2:0)&&!call.arguments.some(ts.isSpreadElement),'CALL')
    if(item===scope)scopeCall(call,factory)
    calls.add(item)
  }
  function walk(n,type=false){
    // An 'extends' expression on a class and an instantiation expression
    // can carry runtime values despite having TypeScript's TypeNode flag.
    if(ts.isImportDeclaration(n)){
      check(n.parent===file,'IMPORT')
      return
    }
    const inType=type||ts.isInterfaceDeclaration(n)||ts.isTypeAliasDeclaration(n)||
      ts.isTypeNode(n)&&!(ts.isExpressionWithTypeArguments(n)&&!ts.isPartOfTypeNode(n))
    check(!n.questionDotToken,'OPTIONAL')
    check(n.kind!==K.ImportKeyword&&!ts.isImportEqualsDeclaration(n),'IMPORT')
    if(id(n)&&seen.has(n.text)&&
      (!ts.isIdentifierName(n)&&!ts.isDeclarationName(n)||
       ts.isShorthandPropertyAssignment(n.parent)&&n===n.parent.name))use(n,inType)
    ts.forEachChild(n,child=>walk(child,inType))
  }
  walk(file)
  const values=counts.flat()
  check(calls.size===3,'CALL')
  check(reads.every((v,i)=>v===values[i]),'COUNTS')
  return {imports:6,resources:values,methods:15,exports:2,scopes:1,decoders:2}
}

export function inspectRoom(source,table){
  try{return inspect(source,table)}
  catch(e){throw Error('ROOM_SCENE_'+(e instanceof Refusal?e.message:'INPUT'))}
}
