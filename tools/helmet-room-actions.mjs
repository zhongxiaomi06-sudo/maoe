// Link only two selected declarations. The page never becomes a module.
// The structural pattern below is a recognizer, not the executable payload.
import {createHash} from 'node:crypto'
import {parse} from '../web/node_modules/acorn/dist/acorn.mjs'
import ts from '../web/node_modules/typescript/lib/typescript.js'

const pattern = String.raw`
const glow=(g)=>{
  const ref=A.current
  if(!ref)return
  ref.s12(g)
  setTimeout(()=>{try{A.current?.s13(g)}catch{}},180)
}
const handle=(i)=>{
  const a=A.current
  if(!a||B)return
  const p=a.s3(i)
  C(true)
  glow(i)
  a.s2(p.x,p.z)
  const apply=()=>{
    C(false)
    if(i==='i0'){
      if(E){X('w0');return}
      a.s4('b1');M('b1');F(true);Q('i1');Y('w1');return
    }
    if(i==='i1'){
      if(G){X('w2');return}
      if(L!=='b1'){X('w3');return}
      a.s5();H(true);Q('i2');Y('w4',10001);return
    }
    if(i==='i2'){
      if(J){X('w5');return}
      if(!G){X('w6');return}
      a.s4('b2');M('b2');K(true);Q('i3');Y('w7');return
    }
    if(i==='i3'){
      if(!G){X('w8');return}
      if(L!=='b2'){X('w9');return}
      a.s6()
      setTimeout(()=>{a.s7();O('r1');Q('i4');Z('w10',10002)},620)
      return
    }
    if(i==='i4'){
      if(N!=='r1'){X('w11');return}
      U('p4');return
    }
  }
  apply()
}
`
const external='A B C E F G H J K L M N O Q U X Y Z'.split(' ')
const digest=s=>createHash('sha256').update(s).digest('hex')
const js=text=>parse(text,{ecmaVersion:2022,sourceType:'module'})
function check(x,code){if(!x)throw Error('ROOM_ACTION_'+code)}
const label=x=>typeof x==='string'&&/^[a-zA-Z0-9_-]{1,48}$/.test(x)&&
  !x.startsWith('__')&&!['prototype','constructor','toString','valueOf','hasOwnProperty',
    'propertyIsEnumerable','isPrototypeOf','toLocaleString'].includes(x)
const valid=n=>label(n)&&/^[a-zA-Z_]\w*$/.test(n)&&!['arguments','eval','setTimeout'].includes(n)
function sheet(text,path){
  check(typeof text==='string'&&text.length>0&&text.isWellFormed()&&
        Buffer.byteLength(text)<=1100000,'TEXT')
  const file=ts.createSourceFile(path,text,ts.ScriptTarget.ESNext,true)
  check(!file.parseDiagnostics.length,'SOURCE')
  return file
}
function declarations(page,pageHash,actionHash){
  check(typeof page==='string'&&digest(page)===pageHash,'HASH')
  const file=sheet(page,'source.tsx')
  const matches=[]
  function find(n){
    if(ts.isVariableStatement(n)&&digest(n.getText())===actionHash)matches.push(n)
    ts.forEachChild(n,find)
  }
  find(file)
  check(matches.length===1,'RANGE')
  const action=matches[0],block=action.parent
  check(ts.isBlock(block)&&block.parent.parameters?.length===0,'COMPONENT')
  function arrow(s){
    const list=s?.declarationList,d=list?.declarations[0],f=d?.initializer
    check(s&&ts.isVariableStatement(s)&&!s.modifiers?.length&&list.declarations.length===1&&
          list.getFirstToken().kind===ts.SyntaxKind.ConstKeyword&&ts.isIdentifier(d.name)&&
          f&&ts.isArrowFunction(f)&&!f.modifiers?.length&&f.parameters.length===1&&
          ts.isIdentifier(f.parameters[0].name)&&!f.parameters[0].initializer&&
          !f.parameters[0].dotDotDotToken&&ts.isBlock(f.body),'ARROW')
    return f
  }
  const call=arrow(action).body.statements[4]?.expression
  check(call&&ts.isCallExpression(call)&&ts.isIdentifier(call.expression),'GLOW')
  const rows=new Map(),register=(id,from)=>{
    if(!ts.isIdentifier(id))return
    const key=id.text
    rows.set(key,rows.has(key)?null:from)
  }
  for(const statement of block.statements){
    if(!ts.isVariableStatement(statement))continue
    for(const d of statement.declarationList.declarations){
      if(ts.isArrayBindingPattern(d.name)){
        for(const elem of d.name.elements)if(ts.isBindingElement(elem))register(elem.name,d)
      }else register(d.name,d)
    }
  }
  const glow=rows.get(call.expression.text)?.parent.parent
  arrow(glow)
  check(glow!==action&&glow.parent===block,'GLOW')
  const input=glow.getText()+'\n'+action.getText()
  const output=ts.transpileModule(input,{fileName:'pair.tsx',reportDiagnostics:true,
    compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022,
      removeComments:true,newLine:ts.NewLineKind.LineFeed,noEmitHelpers:true}})
  check(!output.diagnostics.length,'ERASE')
  return {rows,body:output.outputText}
}
function methods(scene){
  const file=sheet(scene,'scene.ts')
  const fs=file.statements.filter(s=>ts.isFunctionDeclaration(s)&&
    s.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword))
  const obj=fs[0]?.body?.statements.at(-1)?.expression
  check(fs.length===1&&obj&&ts.isObjectLiteralExpression(obj)&&obj.properties.length===15,'SCENE')
  const names=obj.properties.map(p=>{
    check(ts.isIdentifier(p.name)&&valid(p.name.text),'SCENE')
    return p.name.text
  })
  check(new Set(names).size===15,'SCENE')
  return names
}
export function linkUsage(arg){
  const {page,pageHash,actionHash,scene,ids,others,scales,rooms}=arg
  for(const [group,length] of [[ids,3],[others,2],[scales,3],[rooms,2]]){
    check(Array.isArray(group)&&group.length===length&&group.every(label)&&
          new Set(group).size===length,'LABEL')
  }
  const items=ids.concat(others)
  check(new Set(items).size===5,'LABEL')
  const {rows,body}=declarations(page,pageHash,actionHash),slots=methods(scene)
  const names=new Map(),messages=new Set()
  let calls=0,returns=0,timers=0
  function literal(a,b){
    const v=a.value,w=b.value
    if(typeof v==='string'){
      if(v.startsWith('w')){
        check(typeof w==='string'&&w.length>0&&w.length<=256&&
          !/[\u0000-\u001F<>\\]|(?:[a-z]+:)?\/\//i.test(w),'PROMPT')
        messages.add(v)
      }else if(v==='p4')check(label(w),'PHASE')
      else check(({i:items,b:scales,r:rooms})[v[0]][Number(v[1])]===w,'ENUM')
    }else if(v===10001||v===10002)check(Number.isSafeInteger(w)&&w>0&&w<=30000,'TIME')
    else check(w===v,'VALUE')
    check(!b.regex&&!b.bigint,'VALUE')
  }
  function compare(a,b,prop=false){
    check(a?.type===b?.type&&typeof a===typeof b&&Array.isArray(a)===Array.isArray(b),'SHAPE')
    if(a===null||typeof a!=='object'){check(a===b,'FORM');return}
    if(a.type==='Identifier'){
      const key=a.name,k=b.name
      if(prop){
        const member=/^s\d+$/.test(key)?slots[Number(key.slice(1))]:key
        check(k===member,'SLOT')
      }else if(key==='setTimeout'){check(k===key,'TIMER');timers++}
      else{
        check(valid(k)&&(!names.has(key)||names.get(key)===k),'BINDING')
        names.set(key,k)
      }
      return
    }
    if(a.type==='Literal'){literal(a,b);return}
    if(a.type==='CallExpression')calls++
    if(a.type==='ReturnStatement')returns++
    const fields=n=>Object.keys(n).filter(k=>!['start','end'].includes(k)).sort()
    const keys=fields(a)
    check(JSON.stringify(keys)===JSON.stringify(fields(b)),'FIELDS')
    for(const k of keys)compare(a[k],b[k],k==='property'&&a.type==='MemberExpression')
  }
  compare(js(pattern),js(body))
  for(const group of [['glow','handle',...external],['g','ref'],['i','a','p','apply']]){
    const keys=group.map(k=>names.get(k))
    check(keys.every(valid)&&new Set(keys).size===keys.length,'NAMES')
  }
  const scope=['glow','handle',...external].map(k=>names.get(k))
  for(const local of ['g','ref','i','a','p','apply'])check(!scope.includes(names.get(local)),'SHADOW')
  for(const [a,b] of [['B','C'],['E','F'],['G','H'],['J','K'],['L','M'],['N','O']]){
    const d=rows.get(names.get(a))
    check(d&&rows.get(names.get(b))===d&&ts.isArrayBindingPattern(d.name)&&
          d.name.elements.length===2&&d.name.elements[0].name?.text===names.get(a)&&
          d.name.elements[1].name?.text===names.get(b),'STATE')
  }
  check(messages.size===12&&returns===15&&timers===2,'COUNTS')
  const input=external.map(k=>names.get(k)).concat('setTimeout')
  // Parameters supply all runtime dependencies including the timer. Only the
  // individually matched TS output is mounted, never the recognizer or page.
  const bind='(('+input.join(',')+')=>{\n'+body+'\nreturn '+names.get('handle')+'\n})'
  js(bind)
  const fixed=JSON.stringify({items,scales,rooms,slots})
  const text='({bind:'+bind+',data:'+fixed+'})'
  return {text,counts:{calls,returns,timers,messages:messages.size,branches:5,pairs:6}}
}
