// Adapter-only, local assembly. Parse the bytes, never evaluate/import them.
// Path membership is not proof of a reference. The host must independently
// bind the source chain, exact bytes, count and offline build environment.
import {ordinary} from '../../web/doc-index.mjs'

const words=s=>s.replace(/([A-Z]+)([A-Z][a-z])/g,'$1-$2').replace(/([a-z\d])([A-Z])/g,'$1-$2')
const personal=/(?:^|[^a-z0-9])(?:auth|oauth|authorization|passwd|passwords?|passphrase|tokens?|credentials?|creds?|secrets?|cookies?|sessions?|bearer|private|personal|login|accounts?|contacts?|phone|mobile|tel|emails?|users?|profiles?|customers?|clients?|identity|passport|ssn|pii|address|location|gps|device[-_ ]?id|open[-_ ]?id|union[-_ ]?id|app[-_ ]?id|api[-_ ]?key|access[-_ ]?key|signatures?)(?:[^a-z0-9]|$)|隐私|密码|密钥|令牌|凭据|凭证|账号|账户|手机|电话|联系[人方]|邮箱|身份证|个人信息|住址|姓名/i
const reserved=/(?:^|[^a-z0-9])(?:scripts?|tests?|specs?|packages?|dependencies|postinstall|install|preinstall|babel|webpack|vite|tsconfig|eslint|taro|node[-_]modules|proxy|deploy|server|webhooks?|env|endpoint|base[-_ ]?url|headers?|routing|manifest|plugins?|__proto__|prototype|constructor)(?:[^a-z0-9]|$)/i
const unsafe=s=>personal.test(words(s))||reserved.test(words(s))
const label=(s,ext='')=>s.length<=80&&/^[a-zA-Z][a-zA-Z0-9_-]*$/.test(s)&&ordinary(s+ext)&&!unsafe(s)&&
  !/[a-z0-9]{32,}|\d{10}/i.test(s)
const vendor='src/lib/vendor/'

export function localImportPath(path){
  if(typeof path!=='string'||path.length>220||/[^a-zA-Z0-9_./-]/.test(path))return false
  const js=/^src\/lib\/vendor\/([\w-]+)\.js$/.exec(path)
  if(js)return label(js[1])
  const config=/^(?:opencard\/)?src\/config\/(?:([\w-]+)\/)?(?:([\w-]+)\.json|index\.ts)$/.exec(path)
  return !!config&&(config[1]?label(config[1]):!!config[2])&&(!config[2]||label(config[2],'.json'))
}

// Only these constants may cross the parser boundary. Never project a
// rejected string, field, URL, exception, filename, or line/column.
const diagnostics=new Set([
  'TABLE_SYNTAX','IMPORT_SET','BINARY_WORKER','TYPE_SCOPE','TYPE_PATH',
  'DATA_ENCODING','DATA_SENSITIVE','DATA_EXECUTABLE','DATA_RESERVED',
  'DATA_URL_QUERY','DATA_URL','DATA_PATH','DATA_OPAQUE','DATA_LIMIT',
  'DATA_SYNTAX','DATA_STRUCTURE','DATA_DUPLICATE',
])
class Refused extends Error {}
const check=(ok,reason)=>{if(!ok)throw new Refused(reason)}
const binaryWorker=/\b(?:WebAssembly|Worker|SharedWorker|ServiceWorker|serviceWorker|importScripts|postMessage|createObjectURL)\b|\.wasm\b/
const utf8=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
const hidden=/[\p{Cf}\p{Cs}\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/u
const scheme=/(?:^|[^\w])(?:https?|wss?|file|ftp|data|javascript|blob|vbscript|mailto|tel|node):|:\/\/|(?:^|[\s"'=])\/\/\S/i
const executable=/<\s*\/?\s*(?:script|iframe|html|svg|img|object|embed|link)|\b(?:eval|require|import|fetch|function)\s*\(|=>|\$\{|(?:^|\W)on\w+\s*=/i
const pathEscape=/(?:^|\/)\.\.?(?:$|\/)|^[/~]|\\|%[a-f\d]{2}|^[A-Za-z]:/i
const opaque=/[a-z0-9_+-]{40,}|(?:\d[ .-]?){15}/i

function asset(value){
  if(!/^https:\/\/[a-z0-9.-]+\/[a-zA-Z0-9_./-]+\.(?:png|jpe?g|gif|webp|avif|mp3|wav|ogg|mp4|webm|woff2?|glb)$/.test(value))return false
  let url
  try{url=new URL(value)}catch{return false}
  const host=url.hostname.split('.')
  return url.href===value&&host.length>1&&/^[a-z]{2,24}$/.test(host.at(-1))&&
    !['local','localhost','internal','lan','home','arpa','onion'].includes(host.at(-1))&&
    host.every(s=>/^[a-z0-9][a-z0-9-]{0,62}$/.test(s)&&!s.endsWith('-')&&!s.startsWith('xn--'))&&
    url.pathname.slice(1).split('/').every(s=>s&&s.length<=128&&!s.startsWith('.'))
}

// Only literal JSON key/value pairs may describe a non-account role. Never
// exempt an identifier, a sentence, an arbitrary user* field or an escaped
// spelling. Keep the full original text for clean(), parsing and assembly.
const roleField=/^user(?:Mode|Role|Turn|Side)$/
const phaseField=/^(?:phase|state|status|mode|role|turn|step|action)$/
const modeValue=/^(?:manual|auto|active|passive|default|normal|demo|human|player|reader|speaker|guest|first|second|left|right|ready|idle|waiting)$/
// A lower-case identifier alone is not evidence of an enum. Both sides
// have to be known states/actions, not names, IDs or arbitrary strings.
const stateWord=/^(?:demo|play|start|end|next|wait|waiting|for|ask|choose|choice|select|turn|step|action|move|active|idle|ready|pause|resume|done|confirm|cancel|retry|complete)$/
function rolePair(ts,tree,key,val,offsets,root){
  if(!ts.isStringLiteral(key)||!val||!ts.isStringLiteral(val))return false
  // Closed, data-only approval words. No name, account value or free text.
  const nod=key.text==='userNod'&&val.text==='passed'
  const role=roleField.test(key.text)||nod
  if(!role&&!phaseField.test(key.text))return false
  const value=val.text
  if(value.length>36)return false
  const parts=value.split('_'),at=parts.indexOf('user')
  const approval=root&&key.text==='status'&&
    /^user_(?:satisfied_first_layer|confirmed_all_passed)$/.test(value)
  const state=approval||at>=1&&at<=2&&parts.length-at>=2&&parts.length-at<=3&&
    parts.every((s,i)=>i===at||stateWord.test(s))
  if(!state&&!nod&&!(role&&modeValue.test(value)))return false
  if(key.getText(tree)!==JSON.stringify(key.text)||val.getText(tree)!==JSON.stringify(value))return false
  if(role)offsets.push(key.getStart(tree)+1)
  if(state)offsets.push(val.getStart(tree)+1+value.indexOf('user'))
  return true
}

function literal(value,clean,allowAsset,role=false){
  check(typeof value==='string','DATA_STRUCTURE')
  check(value.length<=4096,'DATA_LIMIT')
  check(!hidden.test(value),'DATA_ENCODING')
  const s=value.normalize('NFKC').trim(),tokens=words(s)
  check(clean(value)&&clean(s)&&!personal.test(role?tokens.replace('user','role'):tokens),'DATA_SENSITIVE')
  check(!executable.test(s),'DATA_EXECUTABLE')
  check(!reserved.test(tokens),'DATA_RESERVED')
  check(!opaque.test(s),'DATA_OPAQUE')
  if(scheme.test(s)){
    check(!/[?#]/.test(s),'DATA_URL_QUERY')
    check(allowAsset&&s===value&&asset(value),'DATA_URL')
  }else{
    check(!s.includes('@'),'DATA_SENSITIVE')
    check(!pathEscape.test(s)&&!s.includes('//'),'DATA_PATH')
  }
}

// Type imports only. A third parent can reach an existing shared TS
// module on this surface only via an explicit host proof. No file lookup,
// resolver, extra material or runtime import follows from a type name.
function typePath(ts,node,tree,file,context){
  check(ts.isStringLiteral(node)&&node.getText(tree).slice(1,-1)===node.text,'TYPE_PATH')
  if(/^(?:\.\.\/){3}/.test(node.text)){
    const match=/^(?:\.\.\/){3}((?:[\w-]+\/){0,8}[\w-]+)(?:\.ts)?$/.exec(node.text)
    check(context?.offlineBuild===true&&typeof context.provenType==='function'&&match,'TYPE_SCOPE')
    const parts=match[1].split('/')
    const protectedName=/(?:^|[-_])(?:src|opencard|server|feed|docs|references|specs|tools|bin|verify|pack|lint|dev-run|check-routes|init-mysql-db|apikeys?)(?:[-_]|$)/i
    // The card root also holds shared declarations beside its src/. Only an
    // erased import may name a pinned file there, never an executable subtree.
    const shared=file.startsWith('src/config/')&&parts[0]==='opencard'&&parts.length>=3&&
      (parts[1]==='shared'||parts.length===3&&/^[a-z]+-[a-z]+$/.test(parts[1]))
    check(parts.every((s,i)=>i===0&&shared||label(s,i===parts.length-1?'.ts':'')&&
      !protectedName.test(words(s))),'TYPE_SCOPE')
    const target=(file.startsWith('opencard/')?'opencard/':'')+match[1]+'.ts'
    check(target.length<=400&&context.provenType(target)===true,'TYPE_SCOPE')
    return
  }
  const match=/^(?:\.\/|(?:\.\.\/){1,2})((?:[\w-]+\/){0,8}[\w-]+)(?:\.d\.ts|\.tsx?|\.mts)?$/.exec(node.text)
  check(match&&match[1].split('/').every(s=>label(s)),'TYPE_PATH')
}

const forbidden=/^(?:globalThis|global|self|window|document|require|eval|Function|process|fetch|navigator|XMLHttpRequest|Worker|WebSocket|Reflect|Proxy|localStorage|sessionStorage|tt|wx|Taro|setTimeout|setInterval|caller|callee|arguments|call|apply|bind|then|__.*)$/
const dataName=s=>!unsafe(s)&&!forbidden.test(s)&&!Object.hasOwn(Object.prototype,s)

// Per-capture bookkeeping. A single, non-recursive join may compare at most
// 1024 x 1024 rows. Count all arrays in the imported documents, including
// nested arrays. The parser never evaluates the TS query.
export function tableBudget(){
  let index,left,right
  return {
    join(file,outer,inner){
      check(!index,'DATA_LIMIT')
      check(outer&&inner)
      index=file
      left=outer
      right=inner
      return true
    },
    verify(inputs,entries){
      if(!index)return true
      let rows=0
      const loaded=new Map()
      for(const e of entries)if(e.from===index){
        if(!e.path.endsWith('.json')||!inputs.has(e.path))return false
        const value=JSON.parse(utf8.decode(inputs.get(e.path)),(_,item)=>{
          if(Array.isArray(item))rows+=item.length
          return item
        })
        loaded.set(e.path,value)
      }
      return rows<=1024&&[left,right].every(({path,field})=>{
        const value=loaded.get(path)
        return field===undefined?Array.isArray(value):
          value!==null&&typeof value==='object'&&Object.hasOwn(value,field)&&Array.isArray(value[field])
      })
    }
  }
}

// No execution. Only JSON tables, previously bound values and named queries.
// A nonnegative origin records the collection level of a local data source.
// Parameters can be read or compared, never used as callable receivers.
function table(ts,file,text,json,clean,entries,context){
  const roles=json&&context?.offlineBuild===true?[]:null
  if(json){
    // Strict grammar. Inspect the original tree separately for duplicate keys.
    try{JSON.parse(text)}catch{check(false,'DATA_SYNTAX')}
  }
  let tree
  try{tree=json?ts.parseJsonText(file,text):ts.createSourceFile(file,text,ts.ScriptTarget.Latest,false)}
  catch(e){
    // Very deep valid JSON can exhaust the parser before value() checks depth.
    if(json&&e instanceof RangeError)throw new Refused('DATA_LIMIT')
    throw e
  }
  check(!tree.parseDiagnostics.length,json?'DATA_SYNTAX':'TABLE_SYNTAX')
  check(!tree.referencedFiles?.length&&!tree.typeReferenceDirectives?.length&&
    !tree.libReferenceDirectives?.length&&!tree.hasNoDefaultLib)
  const root={names:new Map(),level:0,strings:new Set(),numbers:new Set()}
  const offline=!json&&context?.offlineBuild===true
  const sources=new Map()
  function source(expr,member=true){
    while(ts.isAsExpression(expr)||ts.isParenthesizedExpression(expr)||ts.isSatisfiesExpression(expr))
      expr=expr.expression
    if(ts.isIdentifier(expr))return sources.get(expr.text)
    if(member&&ts.isPropertyAccessExpression(expr)&&!expr.questionDotToken){
      const base=source(expr.expression,false)
      if(base&&base.field===undefined)return {path:base.path,field:expr.name.text}
    }
  }
  const TYPE=-3,FN=-2,PARAM=-1
  let calls=0
  const exported=s=>s.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword)
  function bind(scope,id,origin){
    check(id&&ts.isIdentifier(id)&&!scope.names.has(id.text)&&dataName(id.text)&&(!offline||id.text!=='String'))
    scope.names.set(id.text,origin)
  }
  function constants(stmt,scope,depth){
    const list=stmt.declarationList
    check((list.flags&ts.NodeFlags.Const)&&!(list.flags&ts.NodeFlags.Using)&&
      (!stmt.modifiers||scope===root&&stmt.modifiers.every(m=>m.kind===ts.SyntaxKind.ExportKeyword)))
    for(const d of list.declarations){
      const expr=d.initializer
      if(expr&&ts.isArrowFunction(expr)&&scope===root&&exported(stmt)){
        query(expr,scope,depth+1,false)
        bind(scope,d.name,FN)
      }else{
        bind(scope,d.name,value(expr,depth+1,scope))
        const origin=offline&&scope===root&&source(expr)
        if(origin)sources.set(d.name.text,origin)
      }
    }
  }
  function query(fn,outer,depth,callback,tableSource){
    check(depth<48&&fn.body&&!fn.asteriskToken&&!fn.typeParameters&&
      (!fn.modifiers||fn.modifiers.every(m=>m.kind===ts.SyntaxKind.ExportKeyword)))
    check(callback?fn.parameters.length>=1&&fn.parameters.length<=2:fn.parameters.length<=8)
    const scope={names:new Map(outer.names),level:outer.level+Number(!!callback),callback,tableSource,
      strings:new Set(outer.strings),numbers:new Set(outer.numbers)}
    const optionalText=new Set()
    const textType=t=>t?.kind===ts.SyntaxKind.StringKeyword||t&&ts.isLiteralTypeNode(t)&&ts.isStringLiteral(t.literal)
    fn.parameters.forEach((p,i)=>{
      check(!p.initializer&&!p.modifiers&&!p.dotDotDotToken)
      bind(scope,p.name,callback&&i===0?scope.level:PARAM)
      if(offline&&!callback){
        if(p.type?.kind===ts.SyntaxKind.NumberKeyword)scope.numbers.add(p.name.text)
        const union=p.type&&ts.isUnionTypeNode(p.type)&&p.type.types
        if(!p.questionToken&&(textType(p.type)||union&&union.every(textType)))scope.strings.add(p.name.text)
        if(union&&union.some(textType)&&union.some(t=>t.kind===ts.SyntaxKind.UndefinedKeyword)&&
          union.every(t=>textType(t)||t.kind===ts.SyntaxKind.UndefinedKeyword))optionalText.add(p.name.text)
      }
    })
    if(!ts.isBlock(fn.body))return value(fn.body,depth+1,scope)
    const statements=fn.body.statements
    check(statements.length>0&&statements.length<=17)
    for(const s of statements.slice(0,-1)){
      if(offline&&ts.isIfStatement(s)&&!s.elseStatement){
        value(s.expression,depth+1,scope)
        const body=s.thenStatement
        const ret=ts.isBlock(body)&&body.statements.length===1?body.statements[0]:body
        check(ts.isReturnStatement(ret)&&ret.expression)
        value(ret.expression,depth+1,scope)
        // Only a prior unconditional return on a falsy parameter narrows
        // this local. Do not let it leak into the return expression itself.
        const guard=s.expression
        if(ts.isPrefixUnaryExpression(guard)&&guard.operator===ts.SyntaxKind.ExclamationToken&&
          ts.isIdentifier(guard.operand)&&optionalText.has(guard.operand.text))scope.strings.add(guard.operand.text)
        continue
      }
      check(ts.isVariableStatement(s))
      constants(s,scope,depth+1)
    }
    const last=statements.at(-1)
    check(ts.isReturnStatement(last))
    return value(last.expression,depth+1,scope)
  }
  function value(n,depth=0,scope=root,role=false){
    check(depth<=48,'DATA_LIMIT')
    check(n,json?'DATA_STRUCTURE':undefined)
    const child=v=>value(v,depth+1,scope)
    if(ts.isStringLiteralLike(n)){literal(n.text,clean,true,role);return 0}
    if(ts.isNumericLiteral(n)){check(Number.isFinite(Number(n.text)),'DATA_STRUCTURE');return 0}
    if([ts.SyntaxKind.TrueKeyword,ts.SyntaxKind.FalseKeyword,ts.SyntaxKind.NullKeyword].includes(n.kind))return 0
    if(ts.isPrefixUnaryExpression(n)&&n.operator===ts.SyntaxKind.MinusToken&&ts.isNumericLiteral(n.operand))
      return child(n.operand)
    if(ts.isArrayLiteralExpression(n)){
      let origin=0
      for(const e of n.elements)origin=Math.min(origin,child(e))
      return origin
    }
    if(ts.isObjectLiteralExpression(n)){
      const keys=new Set()
      let origin=0
      for(const item of n.properties){
        if(offline&&ts.isSpreadAssignment(item)){
          check(scope.callback==='map'&&ts.isIdentifier(item.expression)&&child(item.expression)===scope.level)
          continue
        }
        check(ts.isPropertyAssignment(item)||ts.isShorthandPropertyAssignment(item))
        const k=item.name
        check(ts.isIdentifier(k)||ts.isStringLiteral(k)||ts.isNumericLiteral(k))
        const pair=roles&&rolePair(ts,tree,k,item.initializer,roles,n===tree.statements[0]?.expression)
        literal(k.text,clean,false,pair)
        check(!keys.has(k.text),'DATA_DUPLICATE')
        check(!item.objectAssignmentInitializer)
        keys.add(k.text)
        origin=Math.min(origin,value(item.initializer??k,depth+1,scope,pair))
      }
      return origin
    }
    check(!json,'DATA_STRUCTURE')
    if(ts.isIdentifier(n)){
      const origin=scope.names.get(n.text)
      check(origin>=PARAM)
      return origin
    }
    if(ts.isAsExpression(n)||ts.isSatisfiesExpression(n)||ts.isParenthesizedExpression(n))
      return child(n.expression)
    if(ts.isPropertyAccessExpression(n)){
      check(ts.isIdentifier(n.name)&&dataName(n.name.text)&&!['map','find'].includes(n.name.text))
      return child(n.expression)
    }
    if(ts.isElementAccessExpression(n)){
      check(ts.isNumericLiteral(n.argumentExpression)&&/^(?:0|[1-9]\d{0,5})$/.test(n.argumentExpression.text))
      return child(n.expression)
    }
    if(ts.isBinaryExpression(n)){
      const op=n.operatorToken.kind
      check([ts.SyntaxKind.QuestionQuestionToken,ts.SyntaxKind.EqualsEqualsEqualsToken,
        ts.SyntaxKind.ExclamationEqualsEqualsToken,ts.SyntaxKind.AmpersandAmpersandToken,
        ts.SyntaxKind.BarBarToken].includes(op))
      return Math.min(child(n.left),child(n.right))
    }
    if(ts.isConditionalExpression(n)){
      child(n.condition)
      return Math.min(child(n.whenTrue),child(n.whenFalse))
    }
    if(ts.isPrefixUnaryExpression(n)&&n.operator===ts.SyntaxKind.ExclamationToken)return child(n.operand)
    if(offline&&ts.isCallExpression(n)&&!n.typeArguments&&!n.questionDotToken&&
      ts.isPropertyAccessExpression(n.expression)&&!n.expression.questionDotToken){
      const method=n.expression.name.text,receiver=n.expression.expression
      const [needle,substitution]=n.arguments
      if(method==='includes'||method==='replace'){
        check(++calls<=32&&needle&&ts.isStringLiteral(needle)&&needle.text.length<=128)
        child(needle)
        if(method==='includes'){
          check(n.arguments.length===1&&ts.isIdentifier(receiver)&&scope.strings.has(receiver.text)&&
            child(receiver)===PARAM)
        }else{
          check(n.arguments.length===2&&ts.isPropertyAccessExpression(receiver)&&child(receiver)>=0&&
            ts.isCallExpression(substitution)&&!substitution.questionDotToken&&!substitution.typeArguments&&
            ts.isIdentifier(substitution.expression)&&substitution.expression.text==='String'&&
            substitution.arguments.length===1&&ts.isIdentifier(substitution.arguments[0])&&
            scope.numbers.has(substitution.arguments[0].text)&&child(substitution.arguments[0])===PARAM)
        }
        return PARAM
      }
    }
    // All ordinary nested traversals descend from the current row. The
    // offline host can additionally bind one map-to-find join on two tables.
    check(ts.isCallExpression(n)&&!n.questionDotToken&&!n.typeArguments&&n.arguments.length===1&&
      ts.isArrowFunction(n.arguments[0])&&++calls<=32&&scope.level<3)
    const method=n.expression
    check(ts.isPropertyAccessExpression(method)&&ts.isIdentifier(method.name)&&
      ['map','find'].includes(method.name.text))
    const receiver=method.expression,origin=child(receiver),tableSource=offline&&source(receiver)
    if(origin!==scope.level){
      check(offline&&origin===0&&scope.level===1&&scope.callback==='map'&&method.name.text==='find'&&
        scope.tableSource&&tableSource&&context.tableBudget?.join(file,scope.tableSource,tableSource)===true)
    }
    const result=query(n.arguments[0],scope,depth+1,method.name.text,tableSource)
    return method.name.text==='map'?Math.min(scope.level,result):scope.level
  }
  if(json){
    const data=tree.statements[0]?.expression
    check(data&&(ts.isObjectLiteralExpression(data)||ts.isArrayLiteralExpression(data)),'DATA_STRUCTURE')
    value(data)
    if(roles){
      // Scan the whole raw file as well, omitting only the four approved
      // letters at each parser-confirmed offset. No byte in the input changes.
      const pieces=[]
      let cursor=0
      for(const start of roles){
        check(start>=cursor&&text.slice(start,start+4)==='user','DATA_SENSITIVE')
        pieces.push(text.slice(cursor,start),'role')
        cursor=start+4
      }
      pieces.push(text.slice(cursor))
      check(!personal.test(words(pieces.join(''))),'DATA_SENSITIVE')
    }
    return
  }
  const dependencies=new Set()
  const sibling=n=>{
    check(n&&ts.isStringLiteral(n)&&/^\.\/[\w-]+\.json$/.test(n.text)&&
      n.getText(tree).slice(1,-1)===n.text)
    const target=file.slice(0,file.lastIndexOf('/')+1)+n.text.slice(2)
    check(localImportPath(target))
    dependencies.add(target)
  }
  let published=false
  for(const s of tree.statements){
    if(ts.isImportDeclaration(s)){
      const c=s.importClause
      check(c&&!s.attributes&&!s.modifiers)
      if(c.isTypeOnly){
        typePath(ts,s.moduleSpecifier,tree,file,context)
        if(c.name)bind(root,c.name,TYPE)
        else{
          const items=c.namedBindings
          check(items&&ts.isNamedImports(items)&&items.elements.length>0)
          for(const item of items.elements){
            check(!item.isTypeOnly&&(!item.propertyName||ts.isIdentifier(item.propertyName)))
            bind(root,item.name,TYPE)
          }
        }
        check(!c.name||!c.namedBindings)
      }else{
        check(!c.namedBindings)
        sibling(s.moduleSpecifier)
        bind(root,c.name,0)
        sources.set(c.name.text,{path:file.slice(0,file.lastIndexOf('/')+1)+s.moduleSpecifier.text.slice(2)})
      }
    }else if(ts.isVariableStatement(s)){
      constants(s,root,0)
      if(exported(s))published=true
    }else if(ts.isFunctionDeclaration(s)){
      check(exported(s))
      bind(root,s.name,FN)
      query(s,root,0,false)
      published=true
    }else if(ts.isExportAssignment(s)){
      check(!s.isExportEquals)
      value(s.expression)
      published=true
    }else if(ts.isExportDeclaration(s)){
      check(!s.attributes&&!s.isTypeOnly&&s.exportClause&&ts.isNamedExports(s.exportClause))
      if(s.moduleSpecifier)sibling(s.moduleSpecifier)
      for(const item of s.exportClause.elements){
        const name=item.propertyName??item.name
        check(!item.isTypeOnly&&ts.isIdentifier(item.name)&&ts.isIdentifier(name))
        check(s.moduleSpecifier?name.text==='default':root.names.get(name.text)>=FN)
        published=true
      }
    }else check(false)
  }
  const inspect=n=>{
    check(!ts.isImportTypeNode(n)&&!ts.isComputedPropertyName(n)&&!ts.isDecorator(n))
    if(ts.isIdentifier(n)){
      check(!binaryWorker.test(n.text),'BINARY_WORKER')
      check(!unsafe(n.text))
    }
    ts.forEachChild(n,inspect)
  }
  inspect(tree)
  check(published)
  // Require the exact outgoing edge set. Multiple references to one table
  // share its one pin. The host checks the actual bytes against each digest.
  check(Array.isArray(entries)&&entries.length<=12,'IMPORT_SET')
  for(const row of entries){
    if(row.from!==file)continue
    check(typeof row.sha256==='string'&&/^[0-9a-f]{64}$/.test(row.sha256)&&dependencies.delete(row.path),'IMPORT_SET')
  }
  check(!dependencies.size,'IMPORT_SET')
}

// Parse a bounded, self-contained decoder module. This filter does not
// substitute for the offline build sandbox or authorize evaluation.
function decoder(parse,text,clean){
  const tree=parse(text,{ecmaVersion:'latest',sourceType:'module'})
  const globals=new Set(['Math','Number','String','Array','Boolean','Object','Error','TypeError','RangeError',
    'ArrayBuffer','Uint8Array','Uint8ClampedArray','Uint16Array','Uint32Array','Int8Array','Int16Array',
    'Int32Array','Float32Array','Float64Array','DataView','TextDecoder','parseInt','parseFloat','isNaN',
    'isFinite','undefined','Infinity','NaN','module','exports'])
  const names=new Set()
  const used=new Set(),calls=new Set(),exportsOnly=new Set()
  const functions=new Set(['Number','Boolean','String','parseInt','parseFloat','isFinite','isNaN'])
  const fn=n=>['FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'].includes(n?.type)
  const typed=/^(?:(?:Uint|Int)(?:8|16|32)|Float(?:32|64)|Uint8Clamped)Array$/
  // Reject eager calls and computed properties in module-level initializers.
  function inert(n){
    if(!n||fn(n)||n.type==='Literal'||n.type==='Identifier')return
    if(n.type==='VariableDeclaration')return n.declarations.forEach(d=>inert(d.init))
    if(n.type==='ArrayExpression')return n.elements.forEach(inert)
    if(n.type==='ObjectExpression')return n.properties.forEach(p=>{
      check(!p.computed&&p.kind==='init')
      inert(p.value)
    })
    if(n.type==='UnaryExpression'&&['+','-','!','~'].includes(n.operator))return inert(n.argument)
    if(n.type==='NewExpression'&&typed.test(n.callee.name)&&n.arguments.length===1){
      const [v]=n.arguments
      check(v.type==='ArrayExpression'||v.type==='Literal'&&Number.isSafeInteger(v.value)&&v.value<=65536)
      return inert(v)
    }
    check(false)
  }
  function index(n){
    if(n.type==='BinaryExpression')return index(n.left)&&index(n.right)
    return n.type==='Identifier'||n.type==='Literal'&&typeof n.value==='number'||
      n.type==='UpdateExpression'||n.type==='MemberExpression'
  }
  const forbidden=/^(?:globalThis|global|self|window|document|require|eval|Function|process|fetch|navigator|XMLHttpRequest|Worker|WebSocket|Reflect|Proxy|localStorage|sessionStorage|tt|wx|Taro|setTimeout|setInterval|caller|callee|arguments|__proto__|constructor|prototype)$/
  let exported=false,codec=false,hasFunction=false
  function inspect(n,depth=0){
    check(depth<128)
    const type=n.type
    if(fn(n))hasFunction=true
    check(!['ImportExpression','ImportDeclaration','ExportAllDeclaration','MetaProperty','WithStatement',
      'TaggedTemplateExpression','TemplateLiteral','AwaitExpression','Super','ThisExpression'].includes(type))
    if(type==='Identifier'){
      check(!binaryWorker.test(n.name),'BINARY_WORKER')
      if(n.name==='module'||n.name==='exports')check(exportsOnly.has(n))
      check(!forbidden.test(n.name)&&!unsafe(n.name))
      if(/decode|inflate|decompress|unzip|unpack/i.test(n.name))codec=true
    }
    if(type==='Literal'&&typeof n.value==='string')literal(n.value,clean,false)
    if(type==='ExportNamedDeclaration'||type==='ExportDefaultDeclaration'){
      check(!n.source)
      exported=true
    }
    if(type==='VariableDeclarator'||type==='FunctionDeclaration'||type==='FunctionExpression'){
      if(n.id){
        check(n.id.type==='Identifier'&&!globals.has(n.id.name))
        names.add(n.id.name)
        if(fn(n)||fn(n.init))functions.add(n.id.name)
      }
    }
    if(n.params)for(const p of n.params){
      check(p.type==='Identifier')
      names.add(p.name)
    }
    if(type==='MemberExpression'){
      if(n.computed)check(index(n.property))
      if(n.object.name==='module')check(!n.computed&&n.property.name==='exports')
    }
    if(type==='NewExpression')check(n.callee.type==='Identifier'&&globals.has(n.callee.name))
    if(type==='CallExpression'){
      const callee=n.callee
      if(callee.type==='Identifier')calls.add(callee.name)
      else check(callee.type==='MemberExpression'&&!callee.computed&&
        /^(?:abs|min|max|clz32|floor|ceil|round|trunc|imul|pow|sqrt|log2|isArray|isFinite|from|fromCharCode|push|pop|join|subarray|slice|set|fill|concat|indexOf|charCodeAt|decode|get(?:Uint|Int|Float)(?:8|16|32|64))$/.test(callee.property.name))
    }
    for(const [field,item] of Object.entries(n)){
      if(item?.type==='Identifier'&&!(field==='property'&&!n.computed||field==='key'&&!n.computed||field==='exported'))used.add(item.name)
      if(item?.type)inspect(item,depth+1)
      else if(Array.isArray(item))for(const child of item)if(child?.type)inspect(child,depth+1)
    }
  }
  for(const stmt of tree.body){
    if(stmt.type==='ExpressionStatement'){
      const e=stmt.expression
      if(stmt.directive==='use strict')continue
      check(e.type==='AssignmentExpression'&&e.operator==='='&&e.left.type==='MemberExpression'&&
        !e.left.computed&&(e.left.object.name==='exports'||e.left.object.name==='module'&&e.left.property.name==='exports'))
      exportsOnly.add(e.left.object)
      exportsOnly.add(e.left.property)
      inert(e.right)
      exported=true
    }else if(stmt.type==='ExportNamedDeclaration'||stmt.type==='ExportDefaultDeclaration'){
      inert(stmt.declaration)
    }else if(stmt.type!=='EmptyStatement'){
      check(stmt.type==='FunctionDeclaration'||stmt.type==='VariableDeclaration')
      inert(stmt)
    }
  }
  inspect(tree)
  check(exported&&codec&&hasFunction&&[...calls].every(name=>functions.has(name))&&
    [...used].every(name=>globals.has(name)||names.has(name)))
}

// Never expose parser diagnostics, arbitrary error strings or source text.
export async function localImportIssue(path,bytes,entries=[],context){
  let reason='DATA_POLICY'
  try{
    if(!localImportPath(path))return 'PATH'
    if(!Buffer.isBuffer(bytes)||!bytes.length||
      bytes.length>(path.endsWith('.json')?128:32)*1024)return 'SIZE'
    if(bytes.length>=4&&bytes.readUInt32BE(0)===0x0061736d)return 'BINARY_WORKER'
    let text
    try{text=utf8.decode(bytes)}catch{return 'DATA_ENCODING'}
    if(hidden.test(text))return 'DATA_ENCODING'
    if(binaryWorker.test(text)){
      if(context?.offlineBuild===true&&path.startsWith(vendor)&&
         (await import('./pinned-decoder.mjs')).publicDecoder(text))return null
      return 'BINARY_WORKER'
    }
    const {clean}=await import('../../web/project-files.mjs')
    const json=path.endsWith('.json')
    if(!clean(text)||!clean(text.normalize('NFKC'))||
      (!(json&&context?.offlineBuild===true)&&personal.test(words(text))))return 'DATA_SENSITIVE'
    if(/(?:^|\s)\/\/[#@]\s*source|<reference\s|#!|\\[xu]\{/.test(text))return 'DATA_EXECUTABLE'
    if(path.startsWith(vendor)){
      reason='DECODER_POLICY'
      const {parse}=await import('../../web/node_modules/acorn/dist/acorn.mjs')
      decoder(parse,text,clean)
    }else{
      if(!json)reason='TABLE_POLICY'
      const {default:ts}=await import('../../web/node_modules/typescript/lib/typescript.js')
      table(ts,path,text,json,clean,entries,context)
    }
    return null
  }catch(e){
    return e instanceof Refused&&diagnostics.has(e.message)?e.message:reason
  }
}

export async function validateLocalImport(path,bytes,entries=[],context){
  return await localImportIssue(path,bytes,entries,context)===null
}
