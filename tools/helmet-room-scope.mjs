// T108 validates the scene/table contract first. This pass tracks the factory's
// actual result in the same lexical scopes. No modules are loaded or emitted.
import ts from '../web/node_modules/typescript/lib/typescript.js'

const K=ts.SyntaxKind
class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal(code)}
function one(items,code){check(items.length===1,code);return items[0]}

// First lexical appearance orders the members, not the individual overloads.
// Numeric slots are new-expression arities. A property read is not a call.
const protocol=[
  ['Scene',[0]],['Color',Array(6).fill(1)],['PerspectiveCamera',[4]],
  ['WebGLRenderer',[1]],['pixelRatio',['read']],['AmbientLight',[2]],
  ['DirectionalLight',[2,2]],['Group',[0,0,0]],['BoxGeometry',Array(5).fill(3)],
  ['MeshStandardMaterial',Array(9).fill(1)],['Mesh',Array(11).fill(2)],
  ['SphereGeometry',[3,3]],['MeshBasicMaterial',[1,1,1]],['TextureLoader',[0]],
  ['RepeatWrapping',Array(7).fill('read')],['PlaneGeometry',[2,2]],
  ['CylinderGeometry',[4]],['CapsuleGeometry',[4]],['GLTFLoader',[0,0]],
  ['Box3',[0,0]],['Vector3',[0,0,0,3]],['AnimationMixer',[1]],['Raycaster',[0]],
  ['Vector2',[0]],['Plane',[2]],['dispose',['call']],
]

function index(source){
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
  function uses(decl){
    const refs=[]
    function visit(n){
      if(ts.isIdentifier(n)&&n.text===decl.name.text&&n!==decl.name&&
        (!ts.isIdentifierName(n)&&!ts.isDeclarationName(n)||
          ts.isShorthandPropertyAssignment(n.parent)&&n===n.parent.name)){
        const symbol=checker.resolveName(n.text,n,ts.SymbolFlags.Value|ts.SymbolFlags.Alias,false)
        if(symbol?.declarations?.includes(decl)){
          check(symbol.declarations.length===1&&!ts.findAncestor(n.parent,ts.isTypeNode),'BINDING')
          refs.push(n)
        }
      }
      ts.forEachChild(n,visit)
    }
    visit(file)
    return refs
  }
  return {file,uses}
}

function locate(file,uses){
  const first=file.statements.find(ts.isImportDeclaration)?.importClause
  const list=first?.namedBindings
  check(list&&ts.isNamedImports(list)&&!first.isTypeOnly&&!first.name,'IMPORT')
  const entry=one(list.elements.filter(n=>!n.isTypeOnly),'IMPORT')
  check(!entry.propertyName,'IMPORT')
  const fn=one(uses(entry),'FACTORY'),call=fn.parent
  check(ts.isCallExpression(call)&&call.expression===fn&&!call.questionDotToken&&
    call.arguments.length===2&&!call.arguments.some(ts.isSpreadElement),'FACTORY')
  const receiver=call.parent
  check(ts.isVariableDeclaration(receiver)&&receiver.initializer===call&&ts.isIdentifier(receiver.name)&&
    ts.isVariableDeclarationList(receiver.parent)&&ts.isVariableStatement(receiver.parent.parent),'RESULT')
  const factory=one(file.statements.filter(n=>ts.isFunctionDeclaration(n)&&
    n.modifiers?.some(m=>m.kind===K.ExportKeyword)),'FUNCTION')
  check(factory.body&&receiver.parent.parent.parent===factory.body,'RESULT')
  const last=factory.body.statements.at(-1)
  check(last&&ts.isReturnStatement(last)&&last.expression&&
    ts.isObjectLiteralExpression(last.expression)&&last.expression.properties.length===15,'RETURN')
  const slot=last.expression.properties[0]
  check(ts.isShorthandPropertyAssignment(slot)&&!slot.objectAssignmentInitializer,'RETURN')
  return {receiver,slot}
}

function read(member){
  while(ts.isParenthesizedExpression(member.parent)||ts.isAsExpression(member.parent)||
    ts.isTypeAssertionExpression(member.parent)||ts.isNonNullExpression(member.parent)||
    ts.isSatisfiesExpression(member.parent))member=member.parent
  const p=member.parent
  check(!ts.isAssignmentTarget(member)&&!ts.isDeleteExpression(p)&&
    !(p.expression===member&&(ts.isElementAccessExpression(p)||ts.isPropertyAccessExpression(p)||
      ts.isCallExpression(p)||ts.isNewExpression(p)))&&
    !(ts.isTaggedTemplateExpression(p)&&p.tag===member),'READ')
}

function inspect(source){
  const {file,uses}=index(source)
  const {receiver,slot}=locate(file,uses)
  const pending=new Map(protocol.map(([name,slots])=>[name,[...slots]]))
  const seen=new Set()
  let accesses=0,returned=0
  for(const n of uses(receiver)){
    if(n===slot.name){returned++;continue}
    const member=n.parent
    check(ts.isPropertyAccessExpression(member)&&!member.questionDotToken&&
      member.expression===n&&ts.isIdentifier(member.name),'ACCESS')
    const key=member.name.text,slots=pending.get(key)
    check(slots?.length,'MEMBER')
    if(!seen.has(key)){
      check(protocol[seen.size][0]===key,'ORDER')
      seen.add(key)
    }
    const p=member.parent
    let kind
    if(key==='pixelRatio'||key==='RepeatWrapping'){
      read(member)
      kind='read'
    }else if(key==='dispose'){
      check(ts.isCallExpression(p)&&p.expression===member&&!p.questionDotToken&&
        p.arguments.length===0,'DISPOSE')
      kind='call'
    }else{
      check(ts.isNewExpression(p)&&p.expression===member&&
        !p.arguments?.some(ts.isSpreadElement),'CONSTRUCT')
      kind=p.arguments?.length??0
    }
    const i=slots.indexOf(kind)
    check(i!==-1,'ARITY')
    slots.splice(i,1)
    accesses++
  }
  check(returned===1,'RETURN')
  check(accesses===71&&[...pending.values()].every(items=>items.length===0),'COUNT')
  return {accesses,constructors:23,constants:1,host:2,returned}
}

export function inspectScope(source){
  try{return inspect(source)}
  catch(e){throw Error('ROOM_SCOPE_'+(e instanceof Refusal?e.message:'INPUT'))}
}
