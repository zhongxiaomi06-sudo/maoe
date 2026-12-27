// A local-only filename exception. The caller separately binds tracked bytes,
// registration, exact import edges and the offline build. No inventory grant.
import {ordinary} from '../../web/doc-index.mjs'

const fail='SOURCE_POLICY'
const utf8=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
const words=s=>s.replace(/([A-Z]+)([A-Z][a-z])/g,'$1-$2').replace(/([a-z\d])([A-Z])/g,'$1-$2')
const privateData=/(?:^|[^a-z0-9])(?:auth|oauth|authorization|bearer|passwd|passwords?|passphrase|tokens?|credentials?|creds?|secrets?|sessions?|login|accounts?|contacts?|phone|mobile|tel|emails?|profiles?|customers?|identity|passport|ssn|pii|address|gps|device[-_ ]?id|open[-_ ]?id|union[-_ ]?id|app[-_ ]?id|user[-_ ]?(?:id|name|info|data|profile)|api[-_ ]?key|access[-_ ]?key|private[-_ ]?key|signatures?|keychain)(?:[^a-z0-9]|$)|隐私|密码|密钥|令牌|凭据|凭证|账号|账户|手机号码|电话号码|邮箱|身份证|个人信息|住址|姓名/i
const privileged=/(?:^|[^a-z0-9])(?:server|backend|services?|middlewares?|api|proxy|webhooks?|endpoint|headers?|request(?!-animation-frame\b)|response|deployment|deploy|env|storage|sessionstorage|localstorage|indexeddb|databases?|secrets?|credentials?)(?:[^a-z0-9]|$)/i
const restricted=/(?:^|[^a-z0-9])(?:src|opencard|feed|closed-domain-server|docs|specs?|tests?|tools?|bin|packages?|plugins?|babel|webpack|vite|scripts?|users?|personal|private|admin|secrets?)(?:[^a-z0-9]|$)/i
const opaque=/[a-z0-9][a-z0-9_+-]{39,}/i
const sensitiveName=/^(?:sessionid|sid|auth(?:token|key)|(?:access|refresh|id|csrf|xsrf)token|secretkey|pass(?:word|wd)hash|httponly|samesite)$/i
const unsafe=s=>privateData.test(s)||privateData.test(words(s))||privileged.test(words(s))||
  sensitiveName.test(s)||opaque.test(s)
const label=s=>/^[a-zA-Z][a-zA-Z0-9_-]*$/.test(s)&&ordinary(s)&&!unsafe(s)&&
  !restricted.test(words(s))&&!/cookie|\d{10}/i.test(s)

function food(stem){
  const parts=stem.split('-')
  return /^[a-z]+(?:-[a-z]+)+$/.test(stem)&&!cookieAPI.test(stem)&&parts.filter(s=>s==='cookie').length===1&&
    parts.every(s=>s==='cookie'||label(s))&&label(parts.filter(s=>s!=='cookie').join('-'))
}
export function offlineSourcePath(path){
  if(typeof path!=='string'||Buffer.byteLength(path)>400||path.split('/').length>21)return false
  const match=/^(?:opencard\/)?src\/((?:[a-zA-Z][a-zA-Z0-9_-]*\/)*)([a-z-]+)\.tsx?$/.exec(path)
  return !!match&&ordinary(match[2].replace('cookie','biscuit'))&&food(match[2])&&
    match[1].split('/').slice(0,-1).every(label)
}

const graphics='@open-dy/threejs'
const libraries=new Set(['react','react/jsx-runtime','@tarojs/components','@tarojs/taro','three',
  graphics,'@open-dy/vibecoding-sdk-taro/ui/button'])
function sourceImport(path,s){
  if(libraries.has(s))return true
  if(typeof s!=='string'||s.length>400||/[^a-zA-Z0-9_.@/-]/.test(s))return false
  const alias=s.startsWith('@/')
  const addon=/^three\/(?:addons|examples\/jsm)\//.exec(s)
  const parts=(alias?s.slice(2):addon?s.slice(addon[0].length):s).split('/')
  let depth=0
  if(!alias&&!addon){
    depth=path.split('/').length-(path.startsWith('opencard/')?3:2)
    if(parts[0]==='.')parts.shift()
    else if(parts[0]==='..'){
      while(parts[0]==='..'){
        if(--depth<0)return false
        parts.shift()
      }
    }else return false
  }
  const leaf=parts.pop()
  if(!leaf||parts.length+depth>18||!parts.every(label))return false
  const base=leaf.replace(addon?/\.js$/:/\.(?:tsx?|jsx?|css|scss|less|sass)$/,'')
  return label(base)||!addon&&food(base)
}

// Exactly one level below opencard/src. Only an erased import may name a
// sibling type file already attested by the host. Never open or resolve it.
function provenTypeImport(ts,file,n,context){
  if(context?.offlineBuild!==true||typeof context.provenType!=='function'||!ts.isImportDeclaration(n)||
    !n.importClause?.isTypeOnly||!/^opencard\/src\/[^/]+\/[^/]+\.ts$/.test(file.fileName))return false
  const match=/^\.\.\/\.\.\/([a-zA-Z][\w-]*)\/([a-zA-Z][\w-]*)(?:\.ts)?$/.exec(n.moduleSpecifier.text)
  if(!match||!(match[1]==='data'||label(match[1]))||!label(match[2]))return false
  if(match.slice(1).some(s=>/(?:^|[-_])(?:references|verify|pack|lint|dev-run|check-routes|init-mysql-db)(?:[-_]|$)/i.test(words(s))))return false
  const {name,namedBindings}=n.importClause
  if(name&&namedBindings)return false
  const names=new Set(name?[name.text]:namedBindings&&ts.isNamespaceImport(namedBindings)?
    [namedBindings.name.text]:namedBindings?.elements.map(e=>e.name.text))
  function runtime(node){
    if(node===n)return
    if(ts.isIdentifier(node)&&names.has(node.text)){
      let p=node.parent
      while(ts.isQualifiedName(p))p=p.parent
      return !(ts.isTypeReferenceNode(p)||ts.isTypeQueryNode(p))
    }
    return ts.forEachChild(node,runtime)
  }
  const target='opencard/'+match[1]+'/'+match[2]+'.ts'
  return !!names.size&&!runtime(file)&&context.provenType(target)===true
}

const hidden=/[\p{Default_Ignorable_Code_Point}\p{Cf}\p{Co}\p{Cs}\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]/u
const encoded=/\\(?:[xu\d]|\r|\n)|(?:%[0-9a-f]{2}){2}|&#(?:x[\da-f]+|\d+);|(?:sourceMappingURL|sourceURL)\s*=|<reference\s|^#!/i
const external=/:\/\/|\b(?:javascript|vbscript|mailto|node|file|blob):|\bdata:[\w.+-]+\/|\/\/(?:localhost|[\w-]+\.[\w-]+)\b/i
const cookieAPI=/(?:get|set|read|write|remove|delete|clear|parse|serialize|sync|manage|document|http|session)[_\s.-]*cookies?\b|cookies?[_\s.-]*(?:store|storage|jar|domain|enabled|header|parser|manager|value|token|session|auth|key|secret|signature|policy|expires|samesite)\b/i
const forbidden=/^(?:eval|require|module|exports|Function|Reflect|Proxy|process|global|globalThis|self|navigator|XMLHttpRequest|WebSocket|EventSource|fetch|Worker|SharedWorker|WebAssembly|importScripts|postMessage|sendBeacon|atob|btoa|decodeURI(?:Component)?|fromCharCode|fromCodePoint|__.*|constructor|prototype|dangerouslySetInnerHTML|innerHTML|outerHTML|connectSocket|uploadFile|downloadFile|getFileSystemManager|cloud)$/i
const browser={
  document:new Set(['createElement','getElementById','querySelector','querySelectorAll','addEventListener','removeEventListener']),
  window:new Set(['innerWidth','innerHeight','devicePixelRatio','requestAnimationFrame','cancelAnimationFrame',
    'addEventListener','removeEventListener','Image','performance','createImageBitmap']),
}

// Bind just this parsed unit, without resolving imports, reading libraries,
// opening arbitrary paths or allowing a project compiler host.
function bindings(ts,file){
  const program=ts.createProgram([file.fileName],{
    noEmit:true,noLib:true,noResolve:true,types:[],target:ts.ScriptTarget.Latest,jsx:ts.JsxEmit.Preserve,
  },{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:name=>name,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:name=>name===file.fileName?file:undefined,fileExists:name=>name===file.fileName,
    readFile:()=>undefined,writeFile:()=>{},
  })
  const checker=program.getTypeChecker()
  if(file.bindDiagnostics.length)throw Error()
  return n=>{
    if(!n||!ts.isIdentifier(n))return
    const symbol=ts.isShorthandPropertyAssignment(n.parent)?
      checker.getShorthandAssignmentValueSymbol(n.parent):checker.getSymbolAtLocation(n)
    if(symbol?.declarations?.length===1)return symbol.declarations[0]
  }
}

// Exempt individual syntax tokens only. Both clean() checks still see the
// original source. Keep comments, strings and unrelated occurrences visible.
function exceptions(ts,file){
  const nodes=[],allow=new Set(),K=ts.SyntaxKind
  function collect(n){
    if(nodes.push(n)>24000)throw Error()
    ts.forEachChild(n,collect)
  }
  collect(file)
  const ids=nodes.filter(ts.isIdentifier)
  let resolve
  const decl=n=>(resolve??=bindings(ts,file))(n)
  const refs=d=>ids.filter(n=>n.text===d.name.text&&decl(n)===d)
  const imported=(d,lib)=>d&&ts.isImportSpecifier(d)&&d.parent.parent.parent.moduleSpecifier?.text===lib
  const apiType=t=>t&&ts.isTypeReferenceNode(t)&&imported(decl(t.typeName),graphics)
  const hasThree=file.statements.some(n=>ts.isImportDeclaration(n)&&
    [graphics,'three'].includes(n.moduleSpecifier.text)&&n.importClause&&!n.importClause.isTypeOnly&&
    (n.importClause.name||ts.isNamespaceImport(n.importClause.namedBindings)||
      n.importClause.namedBindings.elements.some(e=>!e.isTypeOnly)))
  const member=(e,name)=>ts.isPropertyAccessExpression(e)&&e.name.text===name
  const eq=n=>ts.isBinaryExpression(n)&&[K.EqualsEqualsEqualsToken,K.ExclamationEqualsEqualsToken].includes(n.operatorToken.kind)
  const variable=(d,flag)=>d&&ts.isVariableDeclaration(d)&&ts.isIdentifier(d.name)&&
    ts.isVariableDeclarationList(d.parent)&&(d.parent.flags&ts.NodeFlags.BlockScoped)===flag
  const local=d=>ts.findAncestor(d,ts.isFunctionLike)

  function api(n,p){
    if(!/(?:^|-)api(?:$|-)/i.test(words(n.text))||unsafe(words(n.text).replace(/\bapi\b/i,'graphic')))return false
    if(ts.isImportSpecifier(p))return imported(p,graphics)
    if(ts.isTypeReferenceNode(p)&&p.typeName===n)return apiType(p)
    const param=decl(n)
    if(!param||!ts.isParameter(param)||!apiType(param.type))return false
    if(param.name===n)return true
    if(ts.isShorthandPropertyAssignment(p)&&!p.objectAssignmentInitializer&&ts.isObjectLiteralExpression(p.parent)&&
      ts.isCallExpression(p.parent.parent)&&p.parent.parent.arguments.includes(p.parent))return true
    let e=n
    while(ts.isParenthesizedExpression(e.parent)||ts.isAsExpression(e.parent)&&e.parent.type.kind===K.AnyKeyword)e=e.parent
    return member(e.parent,'createSelectorQuery')&&e.parent.expression===e&&
      ts.isCallExpression(e.parent.parent)&&e.parent.parent.expression===e.parent
  }

  function metadata(p){
    if(!hasThree||!member(p,'userData'))return false
    const use=p.parent
    let root=p.expression
    const graphical=n=>n&&ts.isIdentifier(n)&&
      /(?:^|-)(?:mesh|scene|object|node|child|hit|parent|group|material|sprite|geometry|camera|shape|model|raycaster)(?:$|-)/i.test(words(n.text))
    let recognized=false
    while(ts.isPropertyAccessExpression(root)||ts.isNonNullExpression(root)||ts.isParenthesizedExpression(root)||
      ts.isAsExpression(root)){
      if(ts.isPropertyAccessExpression(root)&&graphical(root.name))recognized=true
      root=root.expression
    }
    const d=decl(root)
    if(root.kind!==K.ThisKeyword&&(!d||!(ts.isParameter(d)||ts.isVariableDeclaration(d))))return false
    if(d&&ts.isVariableDeclaration(d)&&d.initializer){
      let init=d.initializer
      while(ts.isAsExpression(init)||ts.isNonNullExpression(init))init=init.expression
      if(ts.isNewExpression(init))init=init.expression
      if(graphical(init)||ts.isPropertyAccessExpression(init)&&graphical(init.name))recognized=true
    }
    if(d&&ts.isParameter(d)){
      const call=d.parent.parent
      if(ts.isCallExpression(call)&&member(call.expression,'traverse'))recognized=true
      // A marker helper may receive an untyped primitive from the renderer.
      if(d.type?.kind===K.AnyKeyword&&ts.isBinaryExpression(use)&&use.left===p)recognized=true
    }
    const field=k=>ts.isIdentifier(k)&&!unsafe(k.text)&&
      !/^(?:user|uid|email|phone|identity|cookie|cookies|__.*|prototype|constructor)$/i.test(k.text)
    if(!recognized&&!graphical(root)){
      // An unnamed local scene reference can only receive fixed markers.
      const assign=use.parent
      if(!variable(d,ts.NodeFlags.Let)||!local(d)||!ts.isPropertyAccessExpression(use)||use.expression!==p||
        !field(use.name)||!ts.isBinaryExpression(assign)||assign.left!==use||assign.operatorToken.kind!==K.EqualsToken||
        !ts.isExpressionStatement(assign.parent)||!ts.isConditionalExpression(assign.right))return false
      const fixed=v=>ts.isStringLiteralLike(v)&&v.text.length<=48&&/^[a-z]+(?:-[a-z]+)*$/.test(v.text)
      return fixed(assign.right.whenTrue)&&fixed(assign.right.whenFalse)
    }
    if(ts.isPropertyAccessExpression(use)&&use.expression===p)return field(use.name)
    return ts.isBinaryExpression(use)&&use.left===p&&use.operatorToken.kind===K.EqualsToken&&
      ts.isObjectLiteralExpression(use.right)&&use.right.properties.every(v=>
        (ts.isPropertyAssignment(v)||ts.isShorthandPropertyAssignment(v))&&field(v.name))
  }

  // A signature can only participate in the comparison and update of an
  // in-memory local. Never exempt property names or stored/exported strings.
  function signature(d){
    const init=d.initializer
    if(!variable(d,ts.NodeFlags.Const)||!local(d)||!init||!ts.isCallExpression(init)||
      !member(init.expression,'stringify')||init.expression.questionDotToken||init.questionDotToken||
      !ts.isIdentifier(init.expression.expression)||init.expression.expression.text!=='JSON'||
      decl(init.expression.expression)||init.arguments.length!==1)return
    const dynamic=n=>ts.isIdentifier(n)&&n.parent.name!==n&&!!decl(n)||
      ts.isShorthandPropertyAssignment(n)&&!!decl(n.name)||ts.forEachChild(n,dynamic)
    if(!dynamic(init.arguments[0]))return
    const use=refs(d)
    if(use.length!==3)return
    const compared=use.find(n=>eq(n.parent)),assigned=use.find(n=>ts.isBinaryExpression(n.parent)&&
      n.parent.operatorToken.kind===K.EqualsToken&&n.parent.right===n&&ts.isExpressionStatement(n.parent.parent))
    if(!compared||!assigned||assigned.pos<=compared.pos)return
    const cmp=compared.parent,peer=cmp.left===compared?cmp.right:cmp.left,prior=decl(peer)
    if(!variable(prior,ts.NodeFlags.Let)||!local(prior)||decl(assigned.parent.left)!==prior||
      prior.initializer&&prior.initializer.kind!==K.NullKeyword&&
        !(ts.isStringLiteral(prior.initializer)&&!prior.initializer.text))return
    const previous=refs(prior)
    if(previous.length!==3)return
    for(const n of [...use,...previous])if(/(?:^|-)signature$/i.test(words(n.text))&&
      !unsafe(words(n.text).replace(/\bsignature$/i,'appearance')))allow.add(n)
  }

  function fault(){
    const storage=ids.filter(n=>/^(?:get|remove)StorageSync$/.test(n.text))
    if(storage.length!==2)return
    const [get,remove]=storage
    if(get.text!=='getStorageSync'||remove.text!=='removeStorageSync')return
    function call(n){
      const p=n.parent,c=p.parent
      if(!member(p,n.text)||p.name!==n||p.questionDotToken||!ts.isIdentifier(p.expression)||
        p.expression.text!=='Taro'||!ts.isCallExpression(c)||c.expression!==p||c.questionDotToken||
        c.arguments.length!==1)return
      const d=decl(p.expression)
      if(d&&ts.isImportClause(d)&&!d.isTypeOnly&&d.parent.moduleSpecifier.text==='@tarojs/taro')return c
    }
    const read=call(get),clear=call(remove)
    if(!read||!clear)return
    const cmp=read.parent,branch=cmp.parent
    if(!ts.isBinaryExpression(cmp)||cmp.operatorToken.kind!==K.EqualsEqualsEqualsToken||
      !ts.isIfStatement(branch)||branch.expression!==cmp)return
    for(let n=branch.parent;n&&!ts.isFunctionLike(n);n=n.parent){
      if(ts.isIterationStatement(n,false))return
    }
    const hit=cmp.left===read?cmp.right:cmp.left
    if(!(ts.isStringLiteral(hit)&&/^[a-zA-Z0-9._-]{1,32}$/.test(hit.text)||
      ts.isNumericLiteral(hit)&&/^\d{1,4}$/.test(hit.text)||[K.TrueKeyword,K.FalseKeyword].includes(hit.kind)))return
    const then=branch.thenStatement,first=ts.isBlock(then)?then.statements[0]:then
    if(!first||!ts.isExpressionStatement(first)||first.expression!==clear)return
    const a=read.arguments[0],b=clear.arguments[0],key=decl(a)
    let literal
    if(variable(key,ts.NodeFlags.Const)&&key===decl(b)&&key.end<read.pos)literal=key.initializer
    else if(ts.isStringLiteral(a)&&ts.isStringLiteral(b)&&a.text===b.text)literal=a
    if(!literal||!ts.isStringLiteral(literal)||!/^[a-zA-Z0-9_.:-]{4,64}$/.test(literal.text)||
      unsafe(literal.text)||cookieAPI.test(literal.text)||
      /auth|token|private|secret|account|password|session|credential|profile|user/i.test(literal.text))return
    const tokens=words(literal.text).toLowerCase().split(/[_.:-]+/)
    if(!tokens.includes('qa')||!tokens.some(s=>/^(?:fail|failure|error|fault|crash|failed)$/.test(s))||
      tokens.some(s=>/^(?:user|uid|id|keychain|auth|key|account|login|sid|token|password|private)$/.test(s)))return
    allow.add(get);allow.add(remove)
    if(literal.text.startsWith('__')){
      allow.add(literal)
      if(!key)allow.add(b)
    }
    // One fixed warning after removal, never another call or the stored value.
    const stmt=ts.isBlock(then)&&then.statements[1]
    if(!stmt||!ts.isExpressionStatement(stmt)||!ts.isCallExpression(stmt.expression))return
    const warn=stmt.expression,fn=warn.expression
    if(!member(fn,'warn')||fn.questionDotToken||warn.questionDotToken||!ts.isIdentifier(fn.expression)||
      fn.expression.text!=='console'||decl(fn.expression)||warn.arguments.length!==1)return
    const msg=warn.arguments[0]
    if(!ts.isStringLiteralLike(msg)||msg.text.length>160||msg.getText(file).slice(1,-1)!==msg.text)return
    const raw=msg.text.normalize('NFKC'),parts=words(raw),word=/(^|[^a-z0-9])storage(?=$|[^a-z0-9])/i
    if(word.test(parts)&&!unsafe(parts.replace(word,'$1temporary'))&&
      !external.test(raw)&&!/%[0-9a-f]{2}/i.test(raw))allow.add(msg)
  }
  for(const n of ids){
    const p=n.parent
    if(n.text==='node'&&((ts.isParameter(p)||ts.isVariableDeclaration(p)||ts.isPropertyAssignment(p)||
      ts.isPropertySignature(p)||ts.isPropertyDeclaration(p))&&p.name===n||ts.isBindingElement(p)&&
      (p.name===n||p.propertyName===n)))allow.add(n)
    if(n.text==='userData'&&metadata(p)&&p.name===n)allow.add(n)
    if(api(n,p))allow.add(n)
  }
  if(ids.some(n=>/(?:^|-)signature$/i.test(words(n.text)))){
    for(const n of nodes)if(ts.isVariableDeclaration(n))signature(n)
  }
  fault()
  // A label in a parsed documentation comment does not access storage.
  // Only mask the standalone word for a verified one-shot read/remove
  // branch. Every other character and both original-text scans remain.
  if([...allow].some(n=>n.text==='getStorageSync')){
    for(const node of nodes)for(const doc of node.jsDoc??[]){
      if(!ts.isJSDoc(doc)||doc.end-doc.pos>2048)continue
      const raw=file.text.slice(doc.pos,doc.end)
      if(!raw.startsWith('/**')||!raw.endsWith('*/'))continue
      for(const m of raw.matchAll(/\bstorage\b/gi)){
        const at=doc.pos+m.index
        allow.add({end:at+7,getStart:()=>at})
      }
    }
  }
  return allow
}

function inspect(ts,path,text,clean,context){
  const file=ts.createSourceFile(path,text,ts.ScriptTarget.Latest,true)
  if(file.parseDiagnostics.length||file.referencedFiles.length||file.typeReferenceDirectives.length||
    file.libReferenceDirectives.length||file.hasNoDefaultLib)return false
  const allow=exceptions(ts,file),parts=[]
  let cursor=0
  for(const n of [...allow].sort((a,b)=>a.end-b.end)){
    parts.push(text.slice(cursor,n.getStart(file)),'checked')
    cursor=n.end
  }
  const scan=(parts.join('')+text.slice(cursor)).normalize('NFKC')
  if(external.test(scan)||unsafe(scan))return false
  function denied(n){
    if(allow.has(n))return
    const p=n.parent
    if(ts.isImportDeclaration(n)||ts.isExportDeclaration(n)){
      const name=n.moduleSpecifier
      if(name&&(!ts.isStringLiteral(name)||name.getText(file).slice(1,-1)!==name.text||n.attributes||
        !(sourceImport(path,name.text)||provenTypeImport(ts,file,n,context))))return true
    }
    if(ts.isImportEqualsDeclaration(n)||ts.isImportTypeNode(n)||ts.isMetaProperty(n)||
      n.kind===ts.SyntaxKind.ImportKeyword||ts.isTaggedTemplateExpression(n))return true
    const literal=ts.isStringLiteralLike(n)||ts.isTemplateHead(n)||ts.isTemplateMiddle(n)||ts.isTemplateTail(n)
    if(ts.isIdentifier(n)||literal){
      const value=n.text.normalize('NFKC')
      const property=literal||p.propertyName===n||p.name===n&&!ts.isVariableDeclaration(p)||
        ts.isElementAccessExpression(p)&&p.argumentExpression===n
      if(forbidden.test(value)||property&&/^cookies?$/i.test(value)||cookieAPI.test(value)||cookieAPI.test(words(value))||
        unsafe(value)||literal&&(!clean(value)||external.test(value)||/%[0-9a-f]{2}/i.test(value)))return true
      if(ts.isIdentifier(n)&&Object.hasOwn(browser,value)){
        if(!ts.isPropertyAccessExpression(p)||p.expression!==n||!browser[value].has(p.name.text))return true
        if(p.name.text==='createElement'){
          const call=p.parent
          if(!ts.isCallExpression(call)||call.expression!==p||call.arguments.length!==1||
            !ts.isStringLiteral(call.arguments[0])||!['canvas','img'].includes(call.arguments[0].text))return true
        }
      }
    }
    if(ts.isElementAccessExpression(n)){
      let root=n.expression
      while(ts.isAsExpression(root)||ts.isNonNullExpression(root)||ts.isParenthesizedExpression(root))root=root.expression
      if(ts.isIdentifier(root)&&['Taro','tt','wx'].includes(root.text))return true
    }
    if(ts.isComputedPropertyName(n)&&!ts.isStringLiteralLike(n.expression)&&!ts.isNumericLiteral(n.expression))return true
    if(ts.isBinaryExpression(n)&&n.operatorToken.kind===ts.SyntaxKind.PlusToken&&
      ts.isStringLiteralLike(n.left)&&ts.isStringLiteralLike(n.right))return true
    return ts.forEachChild(n,denied)
  }
  return file.statements.length>0&&!denied(file)
}

export async function offlineSourceIssue(path,bytes,context){
  try{
    if(!offlineSourcePath(path)||!Buffer.isBuffer(bytes)||!bytes.length||bytes.length>64*1024)return fail
    const text=utf8.decode(bytes),normalized=text.normalize('NFKC')
    if(hidden.test(text)||encoded.test(normalized)||opaque.test(normalized)||
      cookieAPI.test(words(normalized)))return fail
    const {clean}=await import('../../web/project-files.mjs')
    if(!clean(text)||!clean(normalized))return fail
    const {default:ts}=await import('../../web/node_modules/typescript/lib/typescript.js')
    return ts.version==='5.9.3'&&inspect(ts,path,text,clean,context)?null:fail
  }catch{return fail}
}
