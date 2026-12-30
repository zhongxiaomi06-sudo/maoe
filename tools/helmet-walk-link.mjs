// The project never supplies a loader, output location, or generated code.
// Only the selected value declarations enter the in-memory compiler.
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'
import {sceneInventory} from './helmet-scene-graph.mjs'
import {frameUnit,parseUnit,valueUse} from './helmet-walk-source.mjs'

const sha=value=>createHash('sha256').update(value).digest('hex')
const hash=v=>sha(JSON.stringify(v))
const K=ts.SyntaxKind
class Refusal extends Error {}
function check(ok,why){if(!ok)throw new Refusal('STRIDE_'+why)}
function single(items,key){check(items.length===1,key);return items[0]}
const full=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s)
const mod=(d,kind)=>d.modifiers?.some(m=>m.kind===kind)
const local=d=>ts.isFunctionDeclaration(d)||ts.isClassDeclaration(d)||ts.isVariableDeclaration(d)
const imported=d=>ts.isImportSpecifier(d)||ts.isNamespaceImport(d)||ts.isImportClause(d)
const statement=d=>ts.isVariableDeclaration(d)?d.parent.parent:d
const top=d=>local(d)&&ts.isSourceFile(statement(d).parent)
function componentOf(frame){
  const fn=ts.findAncestor(frame.parent,ts.isFunctionLike)
  check(fn&&ts.isBlock(fn.body)&&frame.parent.parent.parent===fn.body&&
    ts.isExpressionStatement(frame.parent.parent),'COMPONENT')
  return fn.body
}
const stamp=d=>[d.kind,d.getStart(),d.end,sha(d.getText())]

function label(n){
  check(n&&ts.isIdentifier(n)&&n.text===n.getText()&&
    /^[A-Za-z_$][A-Za-z_$0-9]{0,95}$/.test(n.text)&&!n.text.startsWith('__maoe')&&
    !['eval','arguments','__proto__','prototype','constructor'].includes(n.text),'NAME')
  return n.text
}

function each(n,run){
  if(ts.isTypeNode(n))return
  run(n)
  ts.forEachChild(n,c=>{each(c,run)})
}

function moduleSet(scene,height,frame){
  const {files,resolve,record}=scene
  const entry=single(Object.keys(files).filter(k=>files[k]===height.caller),'CALLER')
  const original=height.host.original
  const known=Object.values(files).map(sha)
  for(const pin of Object.values(original.sha256)){
    check(known.filter(x=>x===pin).length===1,'HISTORY')
  }
  check(record.roots.length===4,'ROOTS')
  const cache=new Map(),owners=new Map()
  function unit(key){
    if(cache.has(key))return cache.get(key)
    const u=key===entry?frame:parseUnit(key,files[key],key.endsWith('.tsx')?ts.ScriptKind.TSX:ts.ScriptKind.TS)
    const row={...u,key,items:new Map(),edges:new Map(),returns:new Set()}
    cache.set(key,row)
    owners.set(u.file,row)
    return row
  }

  // Resolve named re-exports by actual declarations, including local import
  // aliases. Never pick the first candidate from an ambiguous star export.
  function exported(key,name,trail=new Set()){
    const mark=JSON.stringify([key,name])
    check(!trail.has(mark)&&trail.size<128,'CYCLE')
    const seen=new Set([...trail,mark])
    const {file,binding}=unit(key)
    const direct=[],stars=[]
    for(const s of file.statements){
      if(mod(s,K.ExportKeyword)&&!mod(s,K.DeclareKeyword)){
        for(const d of ts.isVariableStatement(s)?s.declarationList.declarations:[s]){
          if(local(d)&&d.name&&ts.isIdentifier(d.name)&&
             (mod(s,K.DefaultKeyword)?'default':d.name.text)===name)direct.push(d)
        }
      }
      if(!ts.isExportDeclaration(s)||s.isTypeOnly)continue
      if(!s.exportClause){if(name!=='default')stars.push(s);continue}
      if(!ts.isNamedExports(s.exportClause))continue
      for(const e of s.exportClause.elements){
        if(e.isTypeOnly||e.name.text!==name)continue
        const id=e.propertyName??e.name
        if(s.moduleSpecifier){
          const child=resolve(key,s.moduleSpecifier.text)
          check(child,'REEXPORT')
          const hit=exported(child,label(id),seen)
          check(hit,'REEXPORT')
          direct.push(hit)
        }else{
          const hit=binding(id)
          check(hit,'REEXPORT')
          direct.push(hit)
        }
      }
    }
    if(direct.length)return single(direct,'AMBIGUOUS')
    const hits=new Set()
    for(const s of stars){
      const child=resolve(key,s.moduleSpecifier.text)
      check(child,'REEXPORT')
      const hit=exported(child,name,seen)
      if(hit)hits.add(hit)
    }
    if(hits.size)return single([...hits],'AMBIGUOUS')
  }
  function follow(d){
    const seen=new Set(),chain=[]
    while(imported(d)){
      check(!seen.has(d),'CYCLE')
      seen.add(d)
      const from=owners.get(d.getSourceFile())
      const c=ts.isImportSpecifier(d)?d.parent.parent:ts.isNamespaceImport(d)?d.parent:d
      const s=c.parent
      check(ts.isImportDeclaration(s)&&!s.attributes&&!d.isTypeOnly&&!c.isTypeOnly,'IMPORT')
      const spec=s.moduleSpecifier.text
      const key=resolve(from.key,spec)
      check(key!==null,'MISSING')
      const name=ts.isImportSpecifier(d)?label(d.propertyName??d.name):
        ts.isImportClause(d)?'default':'*'
      chain.push([sha(files[from.key]),stamp(d),sha(spec),sha(name)])
      if(key===undefined)return {chain,id:hash(['library',spec,name])}
      check(name!=='*','NAMESPACE')
      d=exported(key,name)
      check(d,'EXPORT')
    }
    check(top(d),'DECLARATION')
    return {chain,d}
  }
  const home=unit(entry)
  return {home,owners,follow}
}

// Compile modules as independent lexical scopes. Each retained declaration
// remains a complete statement. No side-effect statements come along.
function compile(unit,scene,height,span,boundaries){
  const {home,owners,follow}=moduleSet(scene,height,unit)
  const {rows,frame,outer,world}=unit
  const component=componentOf(frame)
  const nested=d=>local(d)&&statement(d).parent===component
  const end=rows[span.count-1].end
  const roots=outer.slice(0,span.outer)
  const limits=new Set(boundaries.map(i=>outer[i-1]))
  const ports=new Map(),environment=new Set(),pending=[],included=new Set([home])
  const written=new Set()
  const paths=[],tree=[],calls=[]
  let redirects=0,bindings=0,vars=0,functions=0,classes=0
  const identity=d=>[sha(scene.files[owners.get(d.getSourceFile()).key]),stamp(d)]
  // A declaration can be reached via a barrel, via another import or
  // directly from its own module. Bridge the declaration in all three cases.
  const bridges=new Map()
  for(const d of limits){
    if(nested(d))continue
    const target=imported(d)?follow(d).d:d
    check(target&&top(target)&&!bridges.has(target),'PORTS')
    bridges.set(target,hash(identity(target)))
  }
  function port(u,d,kind,id=hash(identity(d))){
    if(!ports.has(id))ports.set(id,{kind,index:ports.size})
    check(ports.get(id).kind===kind,'PORT')
    u.edges.set(d,{index:ports.get(id).index})
  }
  function keep(d){
    const u=owners.get(d.getSourceFile())
    const s=statement(d)
    check((top(d)||u===home&&nested(d))&&!mod(s,K.DeclareKeyword),'DECLARATION')
    if(u.items.has(s))return
    const ds=ts.isVariableStatement(s)?[...s.declarationList.declarations]:[s]
    check(ds.includes(d)&&ds.every(n=>local(n)&&ts.isIdentifier(n.name)&&
      !limits.has(n)&&!bridges.has(n)),'MULTIPLE')
    for(const decl of ds)label(decl.name)
    if(ts.isVariableStatement(s)){
      check(ds.every(n=>n.initializer)&&
        (s.declarationList.flags&ts.NodeFlags.BlockScoped)!==0,'VARIABLE')
      vars+=ds.length
    }else if(ts.isClassDeclaration(s))classes++
    else {check(!!s.body,'FUNCTION');functions++}
    u.items.set(s,ds)
    included.add(u)
    pending.push([u,s])
    check(pending.length<=512,'LIMIT')
  }
  function expand(u,d){
    if(u.edges.has(d))return
    if(imported(d)){
      const hit=follow(d)
      bindings++
      paths.push([identity(d),hit.chain,hit.id??identity(hit.d)])
      if(hit.id){
        check(!limits.has(d),'PORTS')
        return port(u,d,'package',hit.id)
      }
      if(hit.chain.length>1||scene.resolve(u.key,ts.findAncestor(d,ts.isImportDeclaration)
        .moduleSpecifier.text)!==owners.get(hit.d.getSourceFile()).key)redirects++
      if(bridges.has(hit.d))return port(u,d,'bridge',bridges.get(hit.d))
      const v=owners.get(hit.d.getSourceFile())
      check(v!==u,'CYCLE')
      u.edges.set(d,{target:v,decl:hit.d})
      v.returns.add(hit.d)
      keep(hit.d)
      return
    }
    if(d===world||!top(d)&&!nested(d)){
      check(u===home&&roots.includes(d)&&(ts.isParameter(d)||ts.isBindingElement(d)||
        d===world)&&ts.isIdentifier(d.name),'HOST')
      port(u,d,d===world?'world':'host')
    }else if(nested(d)&&limits.has(d)){
      check(u===home&&outer.includes(d),'HOST')
      port(u,d,'host')
    }else if(bridges.has(d))port(u,d,'bridge',bridges.get(d))
    else keep(d)
  }
  function scan(u,s,root){
    each(s,n=>{
      if(ts.isCallExpression(n)){
        check(n.expression.kind!==K.ImportKeyword,'DYNAMIC')
        calls.push([n.arguments.length,n.questionDotToken?1:0])
      }
      check(!ts.isMetaProperty(n)&&!ts.isJsxElement(n)&&!ts.isJsxSelfClosingElement(n)&&
        !ts.isJsxFragment(n)&&!ts.isDecorator(n),'DYNAMIC')
      if(!valueUse(n))return
      const d=u.binding(n)
      if(d&&ts.isAssignmentTarget(n))written.add(d)
      if(!d){
        check(n.text===n.getText()&&!['require','eval','Function','globalThis','importScripts',
          'postMessage','Worker','SharedWorker','WebSocket','XMLHttpRequest','fetch'].includes(n.text),
          'DYNAMIC')
        environment.add(n.text)
      }else if(d.pos<root.pos||d.end>root.end){
        if(root===frame)check(roots.includes(d),'ROOT')
        expand(u,d)
      }
    })
  }
  // Discover in frame order, preserving source order within every module.
  for(const s of rows.slice(0,span.count))scan(home,s,frame)
  check(roots.includes(world)&&[...ports.values()].filter(p=>p.kind==='world').length===1,'WORLD')
  for(const [u,s] of pending)scan(u,s,s)
  const emitted=new Map(),active=new Set(),body=[]
  function output(u){
    if(emitted.has(u))return emitted.get(u)
    check(!active.has(u),'CYCLE')
    active.add(u)
    // Values crossing scopes are read once. Never snapshot a binding that
    // the retained statements subsequently reassign. Object mutations stay live.
    check([...u.returns,...u.edges.keys()].every(d=>!written.has(d)),'LIVE_BINDING')
    const prelude=[],inside=[]
    for(const [d,edge] of u.edges){
      const value=edge.target?output(edge.target)+'.'+label(edge.decl.name):
        '__maoeSlots['+edge.index+']'
      const lines=top(d)||imported(d)?prelude:inside
      lines.push('const '+label(d.name)+'='+value+';')
    }
    const statements=[...u.items.keys()].sort((a,b)=>a.pos-b.pos)
    tree.push([sha(scene.files[u.key]),statements.map(stamp)])
    const selected=[]
    for(const s of statements){
      const mods=s.modifiers??[]
      check(mods.every(m=>[K.ExportKeyword,K.DefaultKeyword,K.AsyncKeyword].includes(m.kind)),
        'MODIFIER')
      const last=[...mods].reverse().find(m=>[K.ExportKeyword,K.DefaultKeyword].includes(m.kind))
      const lines=s.parent===component?inside:selected
      lines.push(u.file.text.slice(last?last.end:s.getStart(),s.end)+'\n;')
    }
    let result
    if(u===home){
      const code=u.file.text.slice(frame.getStart(),end)+'\n}'
      check(code.includes(u.file.text.slice(rows[0].getStart(),end))&&
        sha(u.file.text.slice(rows[0].getStart(),end))===span.sha256,'RANGE')
      result=['(()=>{',...inside,'return ('+code+');','})()'].join('\n')
    }else{
      check(!inside.length,'COMPONENT')
      result='{'+[...u.returns].map(d=>label(d.name)).join(',')+'}'
    }
    const name='__maoeUnit'+emitted.size
    body.push(['const '+name+'=(()=>{',...prelude,...selected,'return '+result+';','})();'].join('\n'))
    active.delete(u)
    emitted.set(u,name)
    return name
  }
  const main=output(home)
  check(included.size===emitted.size,'MODULES')
  const text=['(__maoeSlots=>{','"use strict";',...body,'return '+main+';','});'].join('\n')
  check(Buffer.byteLength(text)<2_000_000,'LIMIT')
  const compiled=ts.transpileModule(text,{fileName:'stride.ts',reportDiagnostics:true,
    compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,
      removeComments:true,newLine:ts.NewLineKind.LineFeed}})
  check(!compiled.diagnostics.some(d=>d.category===ts.DiagnosticCategory.Error),'ERASE')
  const js=compiled.outputText
  const ast=parse(js,{ecmaVersion:'latest',sourceType:'module'})
  check(ast.body.length===1&&ast.body[0].expression?.type==='ArrowFunctionExpression','ERASE')
  const fresh=parseUnit('stride.ts',js,ts.ScriptKind.TS)
  const actual=new Set()
  each(fresh.file,n=>{
    if(valueUse(n)&&!fresh.binding(n))actual.add(n.text)
  })
  check(actual.size===environment.size&&[...actual].every(k=>environment.has(k)),'GLOBALS')
  const inputs=[...ports.entries()].map(([id,{kind}])=>[id,kind])
  const count=kind=>inputs.filter(([,k])=>k===kind).length
  const summary={count:span.count,modules:emitted.size,statements:pending.length,
    vars,functions,classes,bindings,redirects,globals:actual.size,world:count('world'),
    host:count('host'),bridge:count('bridge'),packages:count('package'),calls:calls.length,
    bytes:Buffer.byteLength(js),sha256:sha(js)}
  const proof=hash(['stride-unit',1,ts.version,unit.record.proof,scene.record.sha256,
    scene.record.ports.sha256,boundaries,paths,tree,inputs,calls,[...actual].sort(),summary])
  return {summary:{...summary,proof},js,inputs}
}

// Nothing below executes the emitted code. Only the bounded, anonymous
// summaries are sent over the Python pipe.
export function buildStride({height,bindings,ranges,graph,proofs,ports}){
  try{
    const unit=frameUnit(height,bindings,ranges)
    check(Array.isArray(proofs)&&proofs.length===3&&proofs.every(full)&&
      proofs[0]===unit.record.proof,'PROOF')
    const scene=sceneInventory(graph)
    check(scene.record.sha256===proofs[1]&&scene.record.ports.sha256===proofs[2],'GRAPH')
    check(Array.isArray(ports)&&ports.every((k,i)=>Number.isSafeInteger(k)&&k>0&&
      k<=unit.outer.length&&(!i||k>ports[i-1])&&unit.outer[k-1]!==unit.world&&
      (top(unit.outer[k-1])||imported(unit.outer[k-1])||
        ts.isVariableDeclaration(unit.outer[k-1])&&
        statement(unit.outer[k-1]).parent===componentOf(unit.frame))),'PORTS')
    const output=unit.record.spans.map(span=>compile(unit,scene,height,span,ports))
    check(output[0].summary.sha256!==output[1].summary.sha256,'SAME')
    return output
  }catch(e){
    if(e instanceof Refusal)throw e
    throw new Refusal('STRIDE_INPUT')
  }
}
