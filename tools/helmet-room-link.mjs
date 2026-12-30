// A second gate for a caller-pinned scene. No resolution, loading or
// evaluation. The browser's isolated routes are still required at runtime.
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'
import {projectTable} from './helmet-room-table.mjs'
import {inspectRoom} from './helmet-room-scene.mjs'
import {inspectScope} from './helmet-room-scope.mjs'

const K=ts.SyntaxKind
const globals=new Set(['Math','Map','String','undefined','console','setTimeout'])
const mathMethods=new Set(['atan2','max','min','pow','sin','sqrt'])
const unsafe=new Set(['__proto__','prototype','constructor','eval','Function','arguments','caller','callee'])
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal(code)}
function name(n){
  check(n&&ts.isIdentifier(n)&&n.text===n.getText()&&
    !unsafe.has(n.text)&&!globals.has(n.text)&&n.text!=='make','NAME')
  return n.text
}
const exported=s=>s.modifiers?.length===1&&s.modifiers[0].kind===K.ExportKeyword

function erase(source){
  const result=ts.transpileModule(source,{
    fileName:'scene.ts',reportDiagnostics:true,
    compilerOptions:{
      target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,verbatimModuleSyntax:true,
      newLine:ts.NewLineKind.LineFeed,removeComments:true,sourceMap:false,
      noEmitHelpers:true,importHelpers:false,esModuleInterop:false,
    },
  })
  check(!result.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'ERASE')
  return result.outputText
}

function external(n){
  check(globals.has(n.text)&&!ts.isAssignmentTarget(n),'GLOBAL')
  const p=n.parent
  if(n.text==='undefined'){
    check(!ts.isDeleteExpression(p),'GLOBAL')
    return
  }
  if(n.text==='Map'){
    check(ts.isNewExpression(p)&&p.expression===n,'GLOBAL')
    return
  }
  if(n.text==='Math'||n.text==='console'){
    check(ts.isPropertyAccessExpression(p)&&p.expression===n&&!p.questionDotToken&&
      !ts.isAssignmentTarget(p)&&!ts.isDeleteExpression(p.parent),'GLOBAL')
    if(n.text==='Math'&&p.name.text==='PI'){
      let ref=p
      while(ts.isParenthesizedExpression(ref.parent))ref=ref.parent
      const outer=ref.parent
      check(!ts.isDeleteExpression(outer)&&
        !(outer.expression===ref&&(ts.isCallExpression(outer)||ts.isNewExpression(outer)||
          ts.isElementAccessExpression(outer)||ts.isPropertyAccessExpression(outer)))&&
        !(ts.isTaggedTemplateExpression(outer)&&outer.tag===ref),'MATH')
      return
    }
    check(n.text==='console'?p.name.text==='error':mathMethods.has(p.name.text),'GLOBAL')
    check(ts.isCallExpression(p.parent)&&p.parent.expression===p&&!p.parent.questionDotToken,'GLOBAL')
    return
  }
  check(ts.isCallExpression(p)&&p.expression===n&&!p.questionDotToken,'GLOBAL')
  if(n.text==='setTimeout'){
    const [callback,delay]=p.arguments
    check(p.arguments.length===2&&ts.isArrowFunction(callback)&&callback.parameters.length===0&&
      ts.isNumericLiteral(delay)&&Number.isSafeInteger(Number(delay.text))&&Number(delay.text)>0,'TIMER')
  }
}

// Check twice: an unbound reference in the original module must not become
// captured by the generated wrapper. Its own name is never a scene input.
function audit(u,body,bindings,counts){
  function visit(n){
    check(n.kind!==K.ThisKeyword&&n.kind!==K.SuperKeyword&&n.kind!==K.ImportKeyword&&
      !ts.isMetaProperty(n)&&!ts.isImportDeclaration(n)&&!ts.isExportDeclaration(n)&&
      !ts.isExportAssignment(n)&&!ts.isWithStatement(n),'DYNAMIC')
    if(ts.isIdentifier(n)){
      check(!unsafe.has(n.text)&&n.text!=='make','MEMBER')
      if(!ts.isIdentifierName(n)&&!ts.isDeclarationName(n)||
         ts.isShorthandPropertyAssignment(n.parent)&&n.parent.name===n){
        const decls=u.symbol(n)?.declarations
        if(!decls?.length)external(n)
        else check(decls.every(d=>d.getSourceFile()===u.file),'BINDING')
      }
    }
    if(ts.isStringLiteralLike(n)||ts.isTemplateLiteralToken(n)){
      check(!unsafe.has(n.text)&&!/^\s*(?:[a-z][\w+.-]*:\/\/|(?:data|blob|javascript|file):|[/\\]{2}|\.\.\/)/i.test(n.text),'STRING')
    }
    ts.forEachChild(n,visit)
  }
  for(const statement of body)visit(statement)
  for(const [i,d] of bindings.entries()){
    check(u.symbol(d.name)?.declarations?.length===1&&u.bound(d.name,d)&&
      u.refs(d).length===counts[i],'BINDING')
  }
}

function declaration(s){
  if(ts.isFunctionDeclaration(s))return s
  check(ts.isVariableStatement(s)&&s.declarationList.declarations.length===1&&
    s.declarationList.flags&ts.NodeFlags.Const,'DECLARATION')
  return s.declarationList.declarations[0]
}

function link(scene,table,origins,digests){
  const projection=projectTable(table,origins,digests)
  const {resources}=inspectRoom(scene,projection)
  inspectScope(scene)
  const js=erase(scene)
  const u=unit(js)
  const imports=u.file.statements.filter(ts.isImportDeclaration)
  const body=u.file.statements.filter(s=>!ts.isImportDeclaration(s))
  check(imports.length===3&&body.length===4,'ERASE')
  const inputs=imports.flatMap((s,i)=>{
    const c=s.importClause,b=c?.namedBindings
    check(c&&!c.name&&!c.isTypeOnly&&b&&ts.isNamedImports(b)&&!s.attributes&&
      b.elements.length===[1,3,2][i]&&b.elements.every(d=>!d.propertyName&&!d.isTypeOnly),'IMPORT')
    return [...b.elements]
  })
  const names=inputs.map(d=>name(d.name))
  check(projection.names.every((key,i)=>key===names[i+1]),'IMPORT')
  const ports=[names[0],names[4],names[5]]
  const sum=(a,b)=>resources.slice(a,b).reduce((v,x)=>v+x,0)
  const counts=[1,sum(0,10),sum(10,12),sum(12,14),1,1]
  const out=[],locals=new Set(names)
  const text=body.map(s=>{
    const key=name(declaration(s).name)
    check(!locals.has(key),'COLLISION')
    locals.add(key)
    if(!s.modifiers?.length)return s.getText()
    check(exported(s),'EXPORT')
    const i=ts.isFunctionDeclaration(s)?0:1
    check(!out[i],'EXPORT')
    out[i]=key
    return js.slice(s.modifiers[0].end,s.end).trimStart()
  })
  check(out[0]&&out[1],'EXPORT')
  audit(u,body,inputs,counts)

  const rows=projection.data.map((values,i)=>{
    check(Object.getPrototypeOf(values)===null&&Object.entries(values).every(([key,path])=>
      !unsafe.has(key)&&/^\.\/r\/[0-9a-f]{64}\.(?:webp|png|glb)$/.test(path)),'ASSET')
    return 'const '+projection.names[i]+'='+JSON.stringify(values)+';'
  })
  const module=['export function make('+ports.join(',')+'){',...rows,...text,
    'return ['+out.join(',')+'];','}',''].join('\n')
  const linked=unit(module)
  const [make]=linked.file.statements
  check(linked.file.statements.length===1&&ts.isFunctionDeclaration(make)&&exported(make)&&
    make.name?.text==='make'&&make.parameters.length===3&&make.body?.statements.length===8,'OUTPUT')
  const items=make.body.statements
  const [scope,ready,decode]=make.parameters
  const tableBindings=items.slice(0,3).map(declaration)
  audit(linked,items,[scope,...tableBindings,ready,decode],counts)
  const result=items.at(-1)
  check(ts.isReturnStatement(result)&&result.expression&&ts.isArrayLiteralExpression(result.expression)&&
    result.expression.elements.length===2,'OUTPUT')
  for(const [i,ref] of result.expression.elements.entries()){
    const target=items.slice(3,7).map(declaration).find(d=>d.name.text===out[i])
    check(target&&linked.bound(ref,target),'OUTPUT')
  }
  return module
}

export function linkRoom(scene,table,origins,digests){
  try{return link(scene,table,origins,digests)}
  catch(e){
    if(e instanceof Refusal)throw Error('ROOM_LINK_'+e.message)
    for(const step of ['TABLE','SCENE','SCOPE'])if(e instanceof Error&&
      e.message.startsWith('ROOM_'+step+'_'))throw Error('ROOM_LINK_'+step)
    throw Error('ROOM_LINK_INPUT')
  }
}
