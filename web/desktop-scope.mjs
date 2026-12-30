// Diagnostic only. Never return source, parsed nodes, a replacement or a grant.
import ts from './node_modules/typescript/lib/typescript.js'
import {mergeFiles} from './engineering-contract.mjs'
import {caps} from './engineering-policy.mjs'
import {clean} from './project-files.mjs'

const game='src/desktop/game.js'
const plain=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)

function counterScan(text){
  const path='unit.js'
  const file=ts.createSourceFile(path,text,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS)
  if(file.parseDiagnostics.length)return
  const ids=[]
  let dynamic=false
  function visit(node){
    if(ts.isWithStatement(node)||ts.isIdentifier(node)&&node.text==='eval')dynamic=true
    if(ts.isIdentifier(node))ids.push(node)
    ts.forEachChild(node,visit)
  }
  visit(file)
  const tokens=ids.filter(n=>n.text==='token')
  if(dynamic||tokens.length!==2||tokens.some(n=>n.getText(file)!=='token'))return
  const decl=tokens[0].parent
  if(!ts.isVariableDeclaration(decl)||decl.name!==tokens[0]||
    !(decl.parent.flags&ts.NodeFlags.Const)||!decl.initializer||!ts.isIdentifier(decl.initializer))return
  const counter=decl.initializer
  const comparison=tokens[1].parent
  if(!ts.isBinaryExpression(comparison)||![ts.SyntaxKind.EqualsEqualsEqualsToken,
    ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(comparison.operatorToken.kind))return
  const other=comparison.left===tokens[1]?comparison.right:comparison.left
  if(!ts.isIdentifier(other)||other.text!==counter.text)return

  // Resolve lexical bindings in this single in-memory script. There is no
  // default compiler host, module resolution, emit or evaluation.
  const program=ts.createProgram([path],{allowJs:true,noEmit:true,noLib:true,noResolve:true,types:[]},{
    getCurrentDirectory:()=>'',getDefaultLibFileName:()=>'',getCanonicalFileName:n=>n,
    useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',getDirectories:()=>[],
    getSourceFile:n=>n===path?file:undefined,fileExists:n=>n===path,
    readFile:()=>undefined,writeFile:()=>{}
  })
  const checker=program.getTypeChecker()
  const binding=node=>{
    const symbol=checker.getSymbolAtLocation(node)
    return symbol?.declarations?.length===1?symbol.declarations[0]:undefined
  }
  const origin=binding(counter)
  if(file.bindDiagnostics.length||tokens.some(n=>binding(n)!==decl)||!origin||
    !ts.isVariableDeclaration(origin)||!ts.isIdentifier(origin.name)||
    !(origin.parent.flags&ts.NodeFlags.Let)||!origin.initializer||
    !ts.isNumericLiteral(origin.initializer)||origin.initializer.getText(file)!=='0')return
  let increments=0
  for(const id of ids){
    if(id.text!==counter.text)continue
    if(binding(id)!==origin||id.getText(file)!==counter.text)return
    if(id===origin.name||id===counter||id===other)continue
    const op=id.parent
    if(!(ts.isPrefixUnaryExpression(op)||ts.isPostfixUnaryExpression(op))||
      op.operator!==ts.SyntaxKind.PlusPlusToken||!ts.isExpressionStatement(op.parent))return
    increments++
  }
  if(!increments)return
  // Equal-width substitutions on a transient copy leave every other byte
  // visible to the ordinary policy, including the rest of a matched line.
  let scan=text
  for(const id of tokens)scan=scan.slice(0,id.getStart(file))+'frame'+scan.slice(id.end)
  return scan
}

function classify(current,answer,spec){
  if(!plain(current)||!Array.isArray(spec?.files)||spec.tests?.length!==1||
    !Object.hasOwn(current,spec.tests[0]))return 'UNPROVEN'
  if(!plain(answer)||Object.keys(answer).length!==1||!Object.hasOwn(answer,'files')||
    !plain(answer.files)||!Object.keys(answer.files).length)return 'OUTPUT_SHAPE'
  const changes=answer.files,entries=Object.entries(changes)
  try{mergeFiles(current,changes,spec);return 'UNPROVEN'}
  catch(error){if(error.code!=='SCOPE')return 'UNPROVEN'}
  if(Object.hasOwn(changes,spec.tests[0]))return 'FROZEN_TEST'
  if(entries.some(([path])=>!spec.files.includes(path)))return 'EXTRA_PATH'
  if(entries.some(([,value])=>typeof value!=='string'||!value.trim()))return 'OUTPUT_SHAPE'
  if(entries.some(([,value])=>Buffer.byteLength(value)>caps.file))return 'FILE_BYTES'
  const rejected=entries.filter(([,value])=>!clean(value))
  if(rejected.length!==1||rejected[0][0]!==game)return 'SOURCE_POLICY'
  try{
    const scan=counterScan(changes[game])
    if(!scan||!clean(scan))return 'SOURCE_POLICY'
    mergeFiles(current,{...changes,[game]:scan},spec)
    return 'COUNTER_PATTERN'
  }catch{return 'SOURCE_POLICY'}
}

export function desktopScopeIssue(current,answer,spec){
  try{return {issue:classify(current,answer,spec)}}
  catch{return {issue:'UNPROVEN'}}
}

// Additional structural hints only for an authenticated initial page refusal.
// No transformed script, authorisation, token value or receipt text can leave here.
function pageSites(current,answer,spec){
  const result=desktopScopeIssue(current,answer,spec)
  if(result.issue!=='SOURCE_POLICY')return result
  try{
    const source=answer.files[game]
    if(!source||clean(source)||Object.values(answer.files).filter(s=>!clean(s)).length!==1)return result
    const tree=ts.createSourceFile('unit.js',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS)
    if(tree.parseDiagnostics.length)return result
    const sites=[],contexts=new Set()
    function inspect(n){
      if(ts.isIdentifier(n)&&/token$/i.test(n.text)&&n.getText(tree)===n.text){
        const p=n.parent
        if(ts.isBinaryExpression(p)&&p.left===n&&p.operatorToken.kind===ts.SyntaxKind.EqualsEqualsEqualsToken&&
          ts.isIdentifier(p.right))contexts.add('COMPARISON')
        else if(ts.isVariableDeclaration(p)&&p.name===n&&p.initializer){
          const x=p.initializer
          contexts.add(ts.isIdentifier(x)?'ALIAS':
            ts.isNumericLiteral(x)&&x.getText(tree)==='0'?'ZERO':
            ts.isPrefixUnaryExpression(x)&&x.operator===ts.SyntaxKind.PlusPlusToken&&
              ts.isIdentifier(x.operand)?'INCREMENT':'OTHER')
        }else return
        sites.push(n.end-5)
      }
      ts.forEachChild(n,inspect)
    }
    inspect(tree)
    if(!sites.length||sites.length>32||contexts.has('OTHER'))return result
    let scan=source
    for(const i of sites.reverse())scan=scan.slice(0,i)+'frame'+scan.slice(i+5)
    if(!clean(scan))return result
    return {...result,identifierSites:[...contexts].sort()}
  }catch{return result}
}

// Classify the component that actually failed clean(). These are coarse
// observations, never a claim that a blocked component is safe to run.
export function desktopPageIssue(current,answer,spec){
  const result=pageSites(current,answer,spec)
  if(result.issue!=='SOURCE_POLICY'||result.identifierSites)return result
  try{
    const areas=[]
    for(const [path,area] of [[game,'SCRIPT'],['src/desktop/index.html','MARKUP'],
      ['src/desktop/style.css','STYLE']]){
      if(!Object.hasOwn(answer.files,path))continue
      const value=answer.files[path]
      if(clean(value))continue
      const signals=new Set()
      if(!value.isWellFormed()||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/u.test(value))
        signals.add('CONTROL')
      if(/(?:api[_ -]?key|access[_ -]?key|pass(?:word|wd)|secret|token|auth(?:orization)?|cookie|密钥|密码|令牌)["']?[ \t]*[:=：]/i.test(value))
        signals.add('ASSIGNMENT')
      if(/(?<!\d)(?:1[3-9]\d[- ]?\d{4}[- ]?\d{4}|\d{17}[\dx])(?!\d)/i.test(value))
        signals.add('NUMBER')
      if(!signals.size)signals.add('OTHER')
      areas.push({area,signals:[...signals]})
    }
    return areas.length?{...result,areas}:result
  }catch{return result}
}
