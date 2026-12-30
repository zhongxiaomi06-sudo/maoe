// Anonymous syntax comparison. No project filesystem, module resolution or evaluation.
// Similarity is not a decision about execution, provenance or distribution.
import {createHash} from 'node:crypto'
import {parse,tokenizer,version} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {unit} from './helmet-preload.mjs'

const limit=256*1024
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
class Refusal extends Error {}
function check(ok,code='INPUT'){if(!ok)throw new Refusal('DECODER_COMPARE_'+code)}
const exact=(value,keys)=>value&&Object.getPrototypeOf(value)===Object.prototype&&
  Object.keys(value).length===keys.length&&keys.every(k=>Object.hasOwn(value,k))

const inspectLoops=process.argv.length===3&&process.argv[2]==='--loops'
const detailed=inspectLoops||process.argv.length===3&&process.argv[2]==='--bindings'
async function input(){
  check(process.argv.length===2||detailed)
  let bytes=0
  const chunks=[]
  for await(const b of process.stdin){
    bytes+=b.length
    check(bytes<=limit*12+4096,'LIMIT')
    chunks.push(b)
  }
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(Buffer.concat(chunks))
  const req=JSON.parse(text)
  check(exact(req,['reference','candidate']))
  for(const row of [req.reference,req.candidate]){
    check(exact(row,['source','sha256']))
    const {source,sha256}=row
    check(typeof source==='string'&&source.isWellFormed()&&source.trim()&&
      typeof sha256==='string'&&/^[a-f0-9]{64}$/.test(sha256))
    check(Buffer.byteLength(source)<=limit,'LIMIT')
    const s=source.trim()
    check(!/^(?:[A-Za-z][\w+.-]*:\/\/|file:|[A-Za-z]:[\\/]|~?[\\/]|\.{1,2}[\\/])[\w\p{L} .%:@~+\\/?&#=-]+$/iu.test(s)&&
      !/^[\p{L}\p{N}_ .@~+\\/-]+\.(?:[cm]?js|jsx|ts|wasm)$/iu.test(s))
    check(sha(source)===sha256,'HASH')
  }
  // Every accepted value is an object or a string. Count the six separators
  // before trusting JSON.parse's last-write-wins handling of escaped duplicates.
  let fields=0
  for(const t of tokenizer(text,{ecmaVersion:'latest'}))if(t.type.label===':')fields++
  check(fields===6)
  return req
}

function syntax(source){
  for(const sourceType of ['script','module']){
    const tokens=[],comments=[]
    try{
      const root=parse(source,{ecmaVersion:'latest',sourceType,allowHashBang:false,
        preserveParens:true,onToken:t=>{
          check(tokens.length<48000,'LIMIT')
          if(t.type.label!=='eof')tokens.push(t)
        },onComment:comments})
      check(root.body.some(n=>n.type!=='EmptyStatement'),'SYNTAX')
      return {root,tokens,comments}
    }catch(e){
      if(e instanceof Refusal)throw e
      check(!(e instanceof RangeError),'LIMIT')
    }
  }
  check(false,'SYNTAX')
}

const role=(p,k)=>{
  if(p.type==='LabeledStatement'||k==='label')return 'label'
  if(p.type.startsWith('Import')||p.type.startsWith('Export'))return 'module'
  if(p.type==='Property'&&p.shorthand)return 'shorthand'
  if(!p.computed&&(k==='key'||p.type==='MemberExpression'&&k==='property'))return 'property'
  return 'unknown'
}
const controls=new Set(['if','else','for','while','do','break','continue','throw','return',
  'switch','case','default','try','catch','finally','?','&&','||','??','=>','?.'])
function enclosing(n){
  for(let p=n.parent;p;p=p.parent)if(ts.isFunctionLike(p)||ts.isSourceFile(p))return p
}

// Conservative local subset. No normalization of imported, exported,
// destructured, unresolved, implicitly global or shadowed names. Compare the
// exact declaration token at each use, including uses whose spelling matches.
function bindings(source,byStart){
  let u
  try{u=unit(source)}catch{return false}
  const owners=new Map(),locals=new Map(),ids=[]
  function collect(n){
    if(ts.isIdentifier(n)){
      const t=byStart.get(n.getStart(u.file))
      if(t?.kind==='unknown'&&t.end===n.end&&t.raw===n.text){
        ids.push([n,t])
        const d=n.parent
        if(d.name===n&&(ts.isVariableDeclaration(d)||ts.isParameter(d)||
          ts.isFunctionDeclaration(d)||ts.isFunctionExpression(d))){
          const owner=enclosing(d)
          if(!owners.has(owner))owners.set(owner,new Map())
          const scope=owners.get(owner)
          scope.set(n.text,(scope.get(n.text)??0)+1)
          if(!ts.isSourceFile(owner)&&n.text!=='arguments'&&
            (!ts.isParameter(d)||!d.initializer&&!d.dotDotDotToken)&&
            (!ts.isFunctionDeclaration(d)||ts.isBlock(d.parent)&&d.parent===owner.body)&&
            (!ts.isVariableDeclaration(d)||ts.isVariableDeclarationList(d.parent)))
            locals.set(d,{slot:t.index,owner})
        }
      }
    }
    ts.forEachChild(n,collect)
  }
  collect(u.file)
  for(const [n,t] of ids){
    const declarations=u.symbol(n)?.declarations
    if(!declarations?.length){t.kind='external';continue}
    if(declarations.length!==1)continue
    const d=declarations[0],local=locals.get(d)
    if(!local||d.name.text!==n.text)continue
    let shadow=owners.get(local.owner).get(n.text)>1
    for(let p=enclosing(local.owner);p;p=enclosing(p))
      if(owners.get(p)?.has(n.text)){shadow=true;break}
    t.slot=local.slot
    t.kind=shadow?'shadow':'local'
  }
  if(detailed)inspectGroups(u,byStart,locals)
  return true
}

// Keep the v1 slot model intact. Collect the full symbol partition separately,
// including unchanged uses. A missing entry can never justify a split.
function inspectGroups(u,byStart,locals){
  const symbols=new Map()
  function group(s){
    if(symbols.has(s))return symbols.get(s)
    const ds=s.declarations
    const slots=[],regions=[]
    const g={slots,regions,uses:[],plain:true,invalid:false,owner:enclosing(ds[0])}
    symbols.set(s,g)
    for(const d of ds){
      const local=locals.get(d),list=d.parent
      if(!local||local.owner!==g.owner||!ts.isVariableDeclaration(d)||
        !ts.isIdentifier(d.name)||!ts.isVariableDeclarationList(list)||
        (list.flags&ts.NodeFlags.BlockScoped)){g.plain=false;break}
      slots.push(local.slot)
      const stmt=list.parent,loop=ts.isForStatement(stmt)&&stmt.initializer===list
      if((!loop&&!ts.isVariableStatement(stmt))||stmt.parent!==g.owner.body||
          !d.initializer||list.declarations.length!==1)g.invalid=true
      regions.push({loop,slot:local.slot,start:d.name.getStart(u.file),
        initialized:d.initializer?.end??Infinity,limit:loop?stmt.end:g.owner.end})
    }
    return g
  }
  function visit(n){
    if(ts.isIdentifier(n)){
      const t=byStart.get(n.getStart(u.file))
      if(!t||!['property','label'].includes(t.kind)){
        const s=u.symbol(n)
        if(s?.declarations?.length){
          const g=group(s)
          if(!t||t.end!==n.end||t.raw!==n.text||
             !['local','unknown','shadow'].includes(t.kind)||t.group)g.invalid=true
          else{
            t.group=g
            g.uses.push(t)
            t.captured=enclosing(n)!==g.owner
            t.access=access(n)
            if(inspectLoops&&g.plain)t.unsupportedLoopUse=unsupportedLoopUse(n,g.owner)
            if(t.captured||t.kind==='shadow'||t.access==='unsupported')g.invalid=true
          }
        }
      }
    }
    ts.forEachChild(n,visit)
  }
  visit(u.file)
}

// Preserve v1's lexical counters. An instance field can defer an apparent
// same-function read. A for-in/of pattern can write through what looks like
// a read to access(), which stops at the first statement.
function unsupportedLoopUse(n,owner){
  for(let p=n.parent;p&&p!==owner;p=p.parent){
    if(ts.isPropertyDeclaration(p))return true
    if((ts.isForInStatement(p)||ts.isForOfStatement(p))&&n.end<=p.initializer.end&&
        !ts.isIdentifier(p.initializer))return true
  }
  return false
}

function access(n){
  if(ts.isVariableDeclaration(n.parent)&&n.parent.name===n)return 'declarations'
  while(ts.isParenthesizedExpression(n.parent))n=n.parent
  const p=n.parent,K=ts.SyntaxKind
  if(ts.isBinaryExpression(p)&&p.left===n){
    const k=p.operatorToken.kind
    if(k===K.EqualsToken)return 'writes'
    if(k>=K.FirstAssignment&&k<=K.LastAssignment)return 'updates'
  }
  if(ts.isPostfixUnaryExpression(p)||ts.isPrefixUnaryExpression(p)&&
    (p.operator===K.PlusPlusToken||p.operator===K.MinusMinusToken))return 'updates'
  if((ts.isForInStatement(p)||ts.isForOfStatement(p))&&p.initializer===n)return 'writes'
  // Do not mistake destructuring targets for reads.
  for(let q=p;q&&!ts.isStatement(q)&&!ts.isFunctionLike(q);q=q.parent){
    if(ts.isBinaryExpression(q)&&q.operatorToken.kind===K.EqualsToken&&
      (ts.isArrayLiteralExpression(q.left)||ts.isObjectLiteralExpression(q.left))&&
      n.end<=q.left.end)return 'unsupported'
    if((ts.isForInStatement(q)||ts.isForOfStatement(q))&&n.end<=q.initializer.end)
      return 'unsupported'
  }
  return 'reads'
}

function inventory(source){
  const {root,tokens,comments}=syntax(source)
  const byStart=new Map(),shape=[]
  for(const [index,t] of tokens.entries()){
    const raw=source.slice(t.start,t.end),tag=t.type.label
    byStart.set(t.start,{index,start:t.start,raw,tag,end:t.end,kind:controls.has(tag)?'control':'operator',fn:0})
  }
  let functions=0,statements=0
  function walk(n,p,k,depth,fn){
    check(depth<300&&shape.length<96000,'LIMIT')
    if(['FunctionExpression','FunctionDeclaration','ArrowFunctionExpression'].includes(n.type))
      fn=++functions
    if(n.type.endsWith('Statement'))statements++
    const t=byStart.get(n.start)
    if(t){
      t.fn=fn
      if(n.type==='Identifier'){
        // In shorthand patterns Acorn visits the same token twice.
        if(t.kind!=='shorthand')t.kind=role(p,k)
      }else if(n.type==='PrivateIdentifier')t.kind='property'
      else if(n.type==='Literal'||n.type==='TemplateElement')
        t.kind=k==='key'&&!p.computed?'property':'literal'
    }
    // Token spelling carries literals and identifiers. Record grammar and
    // child slots separately so equal tokens across ASI are insufficient.
    const fields=[k,n.type]
    for(const [name,v] of Object.entries(n)){
      if(['start','end','type','name','raw','value','regex','bigint','directive'].includes(name)&&
        (name!=='value'||!v?.type))continue
      if(Array.isArray(v))fields.push(name,v.length)
      else if(!v?.type)fields.push(name,v)
    }
    shape.push(JSON.stringify(fields))
    for(const [field,v] of Object.entries(n)){
      if(Array.isArray(v)){
        for(const child of v){
          if(child?.type)walk(child,n,field,depth+1,fn)
          else shape.push(null)
        }
      }else if(v?.type)walk(v,n,field,depth+1,fn)
    }
    shape.push('end')
  }
  walk(root,null,'',0,0)
  const resolved=bindings(source,byStart),list=[...byStart.values()]
  const counts={bytes:Buffer.byteLength(source),tokens:list.length,comments:comments.length,
    statements,functions,esm:root.sourceType==='module',resolved,local:0,external:0,
    shadow:0,unknown:0,property:0,shorthand:0,label:0,literal:0,module:0}
  for(const t of list)if(Object.hasOwn(counts,t.kind))counts[t.kind]++
  return {list,shape,counts}
}

function partition(a,b,facts){
  const metrics=()=>({tokens:0,roles:0,gained:0,lost:0,redirected:0,
    multiToSingle:0,singleToMulti:0,multiToMulti:0,other:0})
  const out={version:1,aligned:facts.sameShape&&facts.sameLength&&
    a.counts.resolved&&b.counts.resolved,changed:metrics(),unchanged:metrics(),
    components:0,splits:0,merges:0,mixed:0,covered:0,uncovered:0,
    declarations:0,reads:0,writes:0,updates:0,unsupported:0,captured:0,
    beforeInit:0,outsideLoop:0,crossReads:0,crossWrites:0,crossUpdates:0,
    regionBound:false,interleaved:false,undetermined:true}
  if(!out.aligned)return out
  const seen=new Set(),affected=new Set(),multi=g=>g?.plain&&g.slots.length>1
  let invalid=false
  for(const [i,x] of a.list.entries()){
    const y=b.list[i],changed=x.raw!==y.raw||x.tag!==y.tag
    if(!changed&&x.slot===y.slot&&x.kind===y.kind)continue
    const m=changed?out.changed:out.unchanged
    m.tokens++
    if(x.kind!==y.kind)m.roles++
    if(x.slot!==y.slot){
      if(x.slot===undefined)m.gained++
      else if(y.slot===undefined)m.lost++
      else m.redirected++
    }
    affected.add(i)
    if(multi(x.group)&&multi(y.group))m.multiToMulti++
    else if(multi(x.group)&&y.group?.plain)m.multiToSingle++
    else if(multi(y.group)&&x.group?.plain)m.singleToMulti++
    else m.other++
  }
  // Link declarations across versions by token position, not identifier name.
  // Gather the entire connected component, even if only one use was renamed.
  for(const seed of affected){
    if(seen.has(seed))continue
    const left=new Set(),right=new Set(),positions=new Set([seed])
    for(const i of positions){
      for(const [g,set] of [[a.list[i].group,left],[b.list[i].group,right]]){
        if(!g?.plain||set.has(g))continue
        set.add(g)
        for(const t of g.uses)positions.add(t.index)
      }
    }
    for(const i of positions)seen.add(i)
    if(![...left,...right].some(multi))continue
    out.components++
    const split=left.size===1&&right.size>1,merge=right.size===1&&left.size>1
    if(split)out.splits++
    else if(merge)out.merges++
    else{out.mixed++;invalid=true}
    const all=[...left,...right]
    if(all.some(g=>g.invalid)||new Set([...left].map(g=>g.owner)).size!==1||
        new Set([...right].map(g=>g.owner)).size!==1)invalid=true
    const regions=[...left].flatMap(g=>g.regions).sort((x,y)=>x.slot-y.slot)
    const opposite=[...right].flatMap(g=>g.slots).sort((x,y)=>x-y)
    if(regions.length!==opposite.length||regions.some((r,j)=>r.slot!==opposite[j]))
      invalid=true
    let cursor=-1
    for(const i of [...positions].sort((x,y)=>x-y)){
      const x=a.list[i],y=b.list[i]
      if(!x.group?.plain||!y.group?.plain||x.access!==y.access||x.fn!==y.fn||
          x.tag!==y.tag){invalid=true;continue}
      if(affected.has(i))out.covered++
      if(x.captured||y.captured)out.captured++
      out[x.access]++
      while(regions[cursor+1]?.slot<=i)cursor++
      if(x.access==='declarations')continue
      const region=regions[cursor]
      if(!region||x.start<region.initialized){out.beforeInit++;invalid=true;continue}
      if(x.start>=region.limit){out.outsideLoop++;invalid=true;continue}
      if(x.group!==a.list[region.slot].group||y.group!==b.list[region.slot].group){
        if(x.access==='reads')out.crossReads++
        if(x.access==='writes')out.crossWrites++
        if(x.access==='updates')out.crossUpdates++
      }
    }
  }
  out.uncovered=affected.size-out.covered
  out.undetermined=invalid||!out.components||out.uncovered>0
  out.interleaved=out.crossReads+out.crossWrites+out.crossUpdates>0
  out.regionBound=!out.undetermined&&!out.interleaved
  return out
}

// Narrower than the partition diagnostic: only initialized, single-var for
// headers in the function body, split into one distinct binding per loop.
// Compare syntax and token projections, never runtime behavior. In particular
// neither an ordinary var statement nor a partially split group qualifies.
function loopEvidence(a,b,d){
  const out={version:1,loopSplitsOnly:false,groups:[],truncated:false}
  if(!d.regionBound||d.components!==d.splits||
      d.changed.multiToSingle!==d.changed.tokens||
      d.unchanged.multiToSingle!==d.unchanged.tokens)return out

  const rows=new Map()
  let covered=0
  for(const [i,x] of a.list.entries()){
    const y=b.list[i]
    if(x.raw===y.raw&&x.tag===y.tag&&x.slot===y.slot&&x.kind===y.kind)continue
    const left=x.group,right=y.group
    if(x.unsupportedLoopUse||y.unsupportedLoopUse||left.slots.length<2||
        right.slots.length!==1||x.kind!=='unknown'||y.kind!=='local'||
        !right.regions[0].loop||y.slot!==right.slots[0])return out
    let row=rows.get(left)
    if(!row){
      if(left.regions.some(r=>!r.loop))return out
      row={declarations:0,reads:0,writes:0,updates:0,changed:0,unchanged:0}
      rows.set(left,row)
    }
    // Lexical order advances at the header, never according to the spelling
    // of a use. Resolve each side independently to the same declaration slot.
    row[x.access]++
    const region=left.regions[row.declarations-1]
    if(!region||region.slot!==y.slot||x.access!==y.access||x.tag!==y.tag||
        x.fn!==y.fn||x.start>=region.limit||y.start>=right.regions[0].limit)return out
    if(x.raw===y.raw)row.unchanged++
    else row.changed++
    covered++
  }
  if(rows.size!==d.splits||covered!==d.covered)return out
  for(const [left,row] of rows){
    if(row.declarations!==left.slots.length||row.changed+row.unchanged!==left.uses.length)return out
  }
  out.groups=[...rows.values()].slice(0,32)
  out.truncated=rows.size>out.groups.length
  out.loopSplitsOnly=true
  return out
}

function compare({reference,candidate}){
  const a=inventory(reference.source),b=inventory(candidate.source)
  const sameBytes=reference.source===candidate.source
  const sameShape=a.shape.length===b.shape.length&&a.shape.every((s,i)=>s===b.shape[i])
  const sameLength=a.list.length===b.list.length
  // The counters compare by token index, not edit distance. For insertions,
  // sameLength and sameShape warn the caller that following slots can drift.
  const changedOwners=new Set()
  const changes={tokens:0,local:0,bindings:0,roles:0,external:0,shadow:0,unknown:0,property:0,
    shorthand:0,label:0,module:0,literal:0,control:0,operator:0,unpaired:0}
  for(let i=0;i<Math.max(a.list.length,b.list.length);i++){
    const x=a.list[i],y=b.list[i]
    if(!x||!y){changes.unpaired++;continue}
    if(x.slot!==y.slot)changes.bindings++
    if(x.kind!==y.kind)changes.roles++
    if(x.raw===y.raw&&x.tag===y.tag)continue
    changes.tokens++
    if(x.kind==='local'&&y.kind==='local'&&x.fn)changedOwners.add(x.fn)
    const kinds=new Set([x.kind,y.kind])
    for(const kind of kinds)changes[kind]++
  }
  const aligned=sameShape&&sameLength&&changes.bindings===0&&changes.roles===0
  const facts={version:1,reference:a.counts,candidate:b.counts,changes,sameBytes,
    sameLength,sameShape,triviaOnly:!sameBytes&&sameLength&&sameShape&&changes.tokens===0,
    localFunctions:aligned?changedOwners.size:0,
    localsOnly:aligned&&a.counts.resolved&&b.counts.resolved&&changes.tokens>0&&
      changes.local===changes.tokens}
  const report={status:'static',...facts,executed:false,decoded:false,accepted:false,runnable:false,
    sha256:sha(JSON.stringify(['decoder-compare-v1',version,ts.version,
      reference.sha256,candidate.sha256,facts]))}
  if(detailed){
    report.diagnostic=partition(a,b,facts)
    report.diagnosticSha256=sha(JSON.stringify(['decoder-bindings-v1',report.sha256,report.diagnostic]))
    if(inspectLoops){
      report.loops=loopEvidence(a,b,report.diagnostic)
      report.loopsSha256=sha(JSON.stringify(['decoder-loops-v1',report.sha256,
        report.diagnosticSha256,report.loops]))
    }
  }
  return report
}

try{process.stdout.write(JSON.stringify(compare(await input())))}
catch(e){
  process.exitCode=2
  process.stdout.write(JSON.stringify({code:e instanceof Refusal?e.message:'DECODER_COMPARE_INPUT'}))
}
