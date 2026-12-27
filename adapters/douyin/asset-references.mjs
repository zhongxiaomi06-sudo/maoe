// Parse candidate bytes only. Never load a project module or follow a path
// outside the sealed in-memory map. Only counts leave this module's caller.
import ts from '../../web/node_modules/typescript/lib/typescript.js'
import {posix} from 'node:path'
import {createHash} from 'node:crypto'

const script=/\.[cm]?[jt]sx?$/i
const property=(n,k)=>!!n&&ts.isPropertyAccessExpression(n)&&n.name.text===k
const id=(n,k)=>!!n&&ts.isIdentifier(n)&&n.text===k
const literal=n=>n&&ts.isStringLiteralLike(n)?n.text:undefined
const field=n=>n&&ts.isIdentifier(n)?n.text:literal(n)
const binary=(n,kind)=>!!n&&ts.isBinaryExpression(n)&&n.operatorToken.kind===kind
const plus=n=>binary(n,ts.SyntaxKind.PlusToken)
const treeFor=(name,text)=>ts.createSourceFile(name,text,ts.ScriptTarget.Latest,true)
function visit(node,callback){
  callback(node)
  ts.forEachChild(node,child=>{visit(child,callback)})
}
function index(tree){
  const uses=new Map()
  visit(tree,n=>{
    if(!ts.isIdentifier(n))return
    if(!uses.has(n.text))uses.set(n.text,[])
    uses.get(n.text).push(n)
  })
  return uses
}

// Only recognize a direct reverse lookup. A similarly named function,
// arbitrary transform or basename match cannot vouch for a missing asset.
function reverseLookup(fn){
  if(!ts.isFunctionDeclaration(fn)||!fn.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword)||
    fn.parameters.length!==1||!ts.isIdentifier(fn.parameters[0].name)||fn.body?.statements.length!==1)return false
  const statement=fn.body.statements[0]
  if(!ts.isReturnStatement(statement))return false
  let expr=statement.expression
  if(binary(expr,ts.SyntaxKind.BarBarToken)&&literal(expr.right)==='')expr=expr.left
  if(!expr||!ts.isCallExpression(expr)||!property(expr.expression,'find')||expr.arguments.length!==1)return false
  const keys=expr.expression.expression,callback=expr.arguments[0]
  if(!ts.isCallExpression(keys)||!property(keys.expression,'keys')||!id(keys.expression.expression,'Object')||
    keys.arguments.length!==1||!ts.isIdentifier(keys.arguments[0])||!ts.isArrowFunction(callback)||
    callback.parameters.length!==1||!ts.isIdentifier(callback.parameters[0].name))return false
  const body=callback.body
  return binary(body,ts.SyntaxKind.EqualsEqualsEqualsToken)&&ts.isElementAccessExpression(body.left)&&
    id(body.left.expression,keys.arguments[0].text)&&id(body.left.argumentExpression,callback.parameters[0].name.text)&&
    id(body.right,fn.parameters[0].name.text)&&keys.arguments[0].text
}

function assignmentTo(fn,target){
  if(!ts.isFunctionDeclaration(fn)||!fn.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword)||
    fn.parameters.length!==1||!ts.isIdentifier(fn.parameters[0].name)||!fn.body)return false
  return fn.body.statements.some(s=>ts.isExpressionStatement(s)&&
    binary(s.expression,ts.SyntaxKind.EqualsToken)&&id(s.expression.left,target)&&
    id(s.expression.right,fn.parameters[0].name.text))
}

function namedImports(tree,files,uses){
  const modules=new Map()
  for(const stmt of tree.statements){
    if(!ts.isImportDeclaration(stmt)||stmt.importClause?.isTypeOnly)continue
    const bindings=stmt.importClause?.namedBindings,from=literal(stmt.moduleSpecifier)
    if(!bindings||!ts.isNamedImports(bindings)||!from||!/^\.{1,2}\//.test(from))continue
    const stem=posix.join(posix.dirname(tree.fileName),from)
    const surface=tree.fileName.startsWith('opencard/')?'opencard/src/':'src/'
    if(!stem.startsWith(surface))continue
    const paths=['','.ts','.tsx','.js','.jsx','.mjs','/index.ts','/index.js']
      .map(ext=>stem+ext).filter(p=>script.test(p)&&files.has(p))
    if(paths.length!==1)continue
    const path=paths[0]
    const imported=modules.get(path)??new Map()
    modules.set(path,imported)
    for(const item of bindings.elements){
      if(item.isTypeOnly)continue
      const refs=uses.get(item.name.text)
      if(refs.some(r=>r!==item.name&&ts.isDeclarationName(r)))continue
      imported.set((item.propertyName??item.name).text,item.name.text)
    }
  }
  return modules
}

function initializerSites(files,read,surface){
  const sites=new Map()
  for(const path of files.keys()){
    if(!path.startsWith(surface)||!script.test(path))continue
    const text=read(path)
    if(!text.includes('import'))continue
    const tree=treeFor(path,text)
    if(tree.parseDiagnostics.length)continue
    const uses=index(tree)
    for(const [module,imports] of namedImports(tree,files,uses)){
      const setters=sites.get(module)??new Set()
      for(const [remote,local] of imports){
        if(uses.get(local).some(r=>{
          const call=r.parent
          return ts.isCallExpression(call)&&call.expression===r&&call.arguments.length===1&&
            ts.isPropertyAccessExpression(call.arguments[0])
        }))setters.add(remote)
      }
      sites.set(module,setters)
    }
  }
  return sites
}

function lookupImports(tree,files,read,cache,uses){
  const names=new Set()
  for(const [path,imported] of namedImports(tree,files,uses)){
    if(!cache.has(path)){
      const module=treeFor(path,read(path))
      const bindingsByName=new Map(),symbols=index(module)
      if(!module.parseDiagnostics.length)for(const fn of module.statements){
        const target=reverseLookup(fn)
        if(!target)continue
        // Both functions must refer to the same mutable module binding.
        // In particular, bind(dict){dict=dict} never updates the lookup.
        const defs=symbols.get(target).filter(n=>ts.isDeclarationName(n))
        const d=defs[0]?.parent
        if(defs.length!==1||!ts.isVariableDeclaration(d)||d.name!==defs[0]||
          !ts.isVariableDeclarationList(d.parent)||(d.parent.flags&ts.NodeFlags.Const)||
          !ts.isVariableStatement(d.parent.parent)||d.parent.parent.parent!==module)continue
        const setters=module.statements.filter(s=>assignmentTo(s,target)).map(s=>s.name?.text)
        bindingsByName.set(fn.name?.text,setters)
      }
      cache.set(path,bindingsByName)
    }
    for(const [remote,local] of imported){
      const setters=cache.get(path).get(remote)
      if(!setters?.length)continue
      const surface=path.startsWith('opencard/')?'opencard/src/':'src/'
      if(!cache.has(surface))cache.set(surface,initializerSites(files,read,surface))
      if(setters.some(key=>cache.get(surface).get(path)?.has(key)))names.add(local)
    }
  }
  return names
}

// A literal basename inside a configuration array is still a local input
// unless the collection is consumed solely by a proven resolver map.
function mappedField(node,uses,imports){
  const prop=node.parent
  if(!ts.isPropertyAssignment(prop)||field(prop.name)!=='src'||prop.initializer!==node)return false
  const entry=prop.parent,list=entry.parent
  if(!ts.isArrayLiteralExpression(list))return false
  const group=ts.isPropertyAssignment(list.parent)?list.parent.parent:list
  const decl=group.parent
  if(!ts.isVariableDeclaration(decl)||!ts.isIdentifier(decl.name)||decl.initializer!==group||
    !(decl.parent.flags&ts.NodeFlags.Const)||!ts.isSourceFile(decl.parent.parent.parent)||
    decl.parent.parent.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword))return false
  const refs=uses.get(decl.name.text)
  if(refs?.length!==2)return false
  let receiver=refs.find(r=>r!==decl.name)
  if(group!==list){
    if(!ts.isElementAccessExpression(receiver.parent)||receiver.parent.expression!==receiver)return false
    receiver=receiver.parent
  }
  const map=receiver.parent,call=map.parent
  if(!property(map,'map')||!ts.isCallExpression(call)||call.expression!==map||
     call.arguments.length!==1||!ts.isArrowFunction(call.arguments[0]))return false
  const arrow=call.arguments[0]
  if(!arrow.parameters.length||!ts.isIdentifier(arrow.parameters[0].name))return false
  const item=arrow.parameters[0].name.text
  let resolved=0,other=false
  visit(arrow.body,r=>{
    if(!id(r,item))return
    const access=r.parent
    if(ts.isSpreadAssignment(access)){
      const next=access.parent.properties.at(-1)
      if(!ts.isPropertyAssignment(next)||field(next.name)!=='src')other=true
      return
    }
    if(!property(access,'src')){other=true;return}
    const use=access.parent
    if(ts.isJsxExpression(use)&&ts.isJsxAttribute(use.parent)&&field(use.parent.name)==='key')return
    if(ts.isCallExpression(use)&&use.arguments.length===1&&use.arguments[0]===access&&
      ts.isIdentifier(use.expression)&&imports.has(use.expression.text)&&
      ts.isPropertyAssignment(use.parent)&&field(use.parent.name)==='src')resolved++
    else other=true
  })
  return resolved===1&&!other
}

function outputName(node){
  let expr=node
  while(plus(expr.parent))expr=expr.parent
  const parent=expr.parent
  return binary(parent,ts.SyntaxKind.EqualsToken)&&parent.right===expr&&property(parent.left,'download')&&
    ts.isExpressionStatement(parent.parent)
}

const wrapped=n=>ts.isParenthesizedExpression(n)||ts.isAsExpression(n)||
  ts.isSatisfiesExpression(n)||ts.isNonNullExpression(n)
function concatRoot(node){
  let expr=node
  while(plus(expr.parent)||wrapped(expr.parent))expr=expr.parent
  return expr
}
function constants(uses){
  const variables=new Map()
  for(const [name,nodes] of uses){
    const declarations=nodes.filter(n=>ts.isDeclarationName(n))
    if(declarations.length!==1)continue
    const d=declarations[0].parent
    if(ts.isVariableDeclaration(d)&&d.initializer&&(d.parent.flags&ts.NodeFlags.Const)&&
      ts.isSourceFile(d.parent.parent.parent))variables.set(name,d)
  }
  return function resolve(expr){
    let budget=64
    function part(n,depth){
      if(--budget<0||depth>16)return
      if(wrapped(n))return part(n.expression,depth+1)
      if(plus(n)){
        const a=part(n.left,depth+1),b=part(n.right,depth+1)
        if(a!==undefined&&b!==undefined&&a.length+b.length<=4096)return a+b
        return
      }
      if(!ts.isIdentifier(n))return literal(n)
      const d=variables.get(n.text)
      if(d&&d.end<=n.pos)return part(d.initializer,depth+1)
    }
    return part(expr,0)
  }
}

// An offline, Git-pinned JSON catalog can describe images relative to a
// declared project directory. Never infer a directory from a filename, or
// use this interpretation for a script, native acceptance or another end.
function catalog(files,name,text,offline,coverage){
  if(!offline?.imports?.has(name)||!/^src\/config\/.+\.json$/.test(name)||
    text.length>128*1024||!text.includes('Root'))return
  const hash=b=>createHash('sha256').update(b).digest('hex')
  if(hash(files.get(name))!==offline.imports.get(name))return
  try{JSON.parse(text)}catch{return}
  const tree=ts.parseJsonText(name,text),data=tree.statements[0]?.expression
  if(tree.parseDiagnostics.length||!data||!ts.isObjectLiteralExpression(data))return
  let valid=true
  visit(data,n=>{
    // A quote inside an unrelated caption can displace the literal scan.
    // For diagnostics require it to cover even media outside the file rows.
    if(coverage&&ts.isStringLiteral(n)&&coverage.media.test(n.text.split(/[?#]/,1)[0]))
      coverage.pending.set(n.getStart(tree),n.text)
    if(!ts.isObjectLiteralExpression(n))return
    const keys=new Set()
    for(const p of n.properties){
      const key=literal(p.name)
      if(!key||keys.has(key)||!ts.isPropertyAssignment(p))valid=false
      keys.add(key)
    }
  })
  if(!valid)return
  const roots=[],items=[]
  const exact=n=>ts.isStringLiteral(n)&&n.getText(tree).slice(1,-1)===n.text
  for(const p of data.properties){
    const node=p.initializer
    if(/^[a-z][a-zA-Z0-9]*Root$/.test(p.name.text)&&ts.isStringLiteral(node)){
      if(!exact(node)||roots.length===8)return
      roots.push(node.text)
    }
    if(!ts.isArrayLiteralExpression(node))continue
    for(const row of node.elements){
      if(!ts.isObjectLiteralExpression(row))continue
      const value=row.properties.find(x=>x.name.text==='file')?.initializer
      if(!value||!ts.isStringLiteral(value)||!/\.(?:png|jpe?g)$/i.test(value.text))continue
      if(!exact(value)||!/^[-\p{L}\p{N}_]+\/[-\p{L}\p{N}_.]+[.](?:png|jpe?g)$/iu.test(value.text)||
        value.text.includes('/.')||items.length===256||
        files.has(posix.join(posix.dirname(name),value.text)))return
      items.push([value.getStart(tree),value.text])
    }
  }
  if(!items.length)return
  // Exactly one declared root must match any item, and that one root must
  // cover every item in the original indexed bytes. No per-row guesses.
  // Select by the declared namespace *before* checking availability. A
  // backup tree must not stand in for an incomplete primary asset root.
  const hits=roots.filter(root=>/^src\/assets(?:\/|$)/i.test(posix.normalize(root)))
  if(hits.length!==1||!/^src\/assets\/[\p{L}\p{N}_-]+$/u.test(hits[0])||
    roots.some(root=>root!==hits[0]&&items.some(([,file])=>files.has(posix.join(root,file)))))return
  const resolved=new Map(),verified=new Set()
  for(const [offset,file] of items){
    const path=hits[0]+'/'+file
    if(!verified.has(path)){
      const image=files.get(path)
      if(!image?.length||offline.indexed.get(path)!==hash(image))return
      verified.add(path)
    }
    resolved.set(offset,'/'+path)
  }
  return resolved
}

export function assetReader(files,read,media,offline,onCatalog){
  const cache=new Map(),dictionary=new Map()
  let indexed=false
  function dictionaries(){
    if(!indexed){
      indexed=true
      for(const name of files.keys()){
        if(!/^(?:server|closed-domain-server)\//.test(name)||!script.test(name))continue
        const text=read(name)
        if(!text.includes('https://'))continue
        const tree=treeFor(name,text)
        if(tree.parseDiagnostics.length)continue
        visit(tree,n=>{
          if(!ts.isPropertyAssignment(n)||!ts.isObjectLiteralExpression(n.parent))return
          const alias=literal(n.name),url=literal(n.initializer)
          if(!alias||!media.test(alias)||!url||!/^https:\/\//i.test(url)||!media.test(url.split(/[?#]/,1)[0]))return
          dictionary.set(alias,dictionary.has(alias)&&dictionary.get(alias)!==url?null:url)
        })
      }
    }
    return dictionary
  }
  return function* refs(name,text){
    if(!script.test(name)){
      // Never fall back to literal scanning of an encoded reference
      // whose decoded extension or separator could differ.
      if(offline?.imports?.has(name)&&name.endsWith('.json')&&/\\(?:u[0-9a-f]{4}|\/)/i.test(text)){
        yield {ref:undefined}
        return
      }
      const coverage=onCatalog?{media,pending:new Map()}:undefined
      const resolved=catalog(files,name,text,offline,coverage)
      for(const m of text.matchAll(/(["'\x60])([^"'\x60\r\n]{1,2048})\1|url\(\s*([^'"\s()]{1,2048})\s*\)/g)){
        yield {ref:resolved?.get(m.index)??m[2]??m[3]}
        if(coverage&&m[2]===coverage.pending.get(m.index))coverage.pending.delete(m.index)
      }
      // Audit only the offsets actually consumed by this scan. The caller
      // discards all counts if any other reference fails inspection.
      if(coverage?.pending.size)yield {ref:undefined}
      else if(onCatalog&&resolved)onCatalog(resolved.values())
      return
    }
    const tree=treeFor(name,text)
    if(tree.parseDiagnostics.length)throw Error('SCRIPT_SYNTAX')
    const uses=index(tree),inputs=[],resolve=constants(uses),seen=new Set()
    let imports
    visit(tree,n=>{
      if(ts.isIdentifier(n)&&plus(concatRoot(n))&&!outputName(n)){
        // A full URL stored in a constant may get a query or another
        // untrusted suffix at the use site. Inspect the complete expression.
        const value=resolve(n),expr=concatRoot(n)
        if(value&&media.test(value.split(/[?#]/,1)[0])&&!seen.has(expr)){
          seen.add(expr)
          inputs.push({ref:resolve(expr),literalMedia:true})
        }
      }
      if(!ts.isStringLiteralLike(n))return
      const parent=n.parent
      if(ts.isPropertyAssignment(parent)&&parent.name===n||outputName(n))return
      if(media.test(n.text.split(/[?#]/,1)[0])){
        if(ts.isPropertyAssignment(parent)&&field(parent.name)==='src'&&
          !/[\\/:?#]/.test(n.text)&&dictionaries().has(n.text)&&
          mappedField(n,uses,imports??=lookupImports(tree,files,read,cache,uses))){
          const url=dictionary.get(n.text)
          if(url){inputs.push({ref:url,mapped:true});return}
        }
        const expr=concatRoot(n)
        if(!seen.has(expr)){
          seen.add(expr)
          inputs.push({ref:resolve(expr),literalMedia:true})
        }
      }else if(/url\(/i.test(n.text)){
        for(const m of n.text.matchAll(/url\(\s*["']?([^"'\s()]+)["']?\s*\)/gi))inputs.push({ref:m[1]})
      }
    })
    yield* inputs
  }
}
