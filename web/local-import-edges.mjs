// One host-approved, direct import edge. No user file is opened or resolved
// through the host OS. A match is structural evidence only, not execution.
import {execFile} from 'node:child_process'
import {copyFile,lstat,mkdtemp,realpath,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,join,posix} from 'node:path'
import {safe} from './doc-index.mjs'
import {NODE,PROFILE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'

const script=/\.(?:[cm]?[jt]s|[jt]sx)$/
const declaration=/\.d\.[cm]?ts$/
const segment=s=>safe(s)&&s===s.normalize('NFKC')&&!/[?#%]/.test(s)&&s.toLowerCase()!=='node_modules'
function scope(path){
  if(typeof path!=='string'||Buffer.byteLength(path)>400)return
  const parts=path.split('/')
  if(parts.length>21||!parts.every(segment))return
  parts.pop()
  // Keep nested source trees distinct even under one registered parent.
  return parts.slice(0,Math.max(1,parts.indexOf('src')+1)).join('/')
}

// Generate canonical permitted spellings instead of normalizing an untrusted
// specifier that might escape its root and traverse back in.
function spellings(source,target,paths,alias){
  const root=scope(source)
  if(!root||root!==scope(target)||source===target||!script.test(source)||
    declaration.test(source)||declaration.test(target)||
    !(script.test(target)||target.endsWith('.json')||alias===true&&target.endsWith('.css'))||
    !Array.isArray(paths)||paths.length>35000)return []
  const names=new Set()
  for(const path of paths){
    if(typeof path!=='string'||Buffer.byteLength(path)>400)return []
    const key=path.normalize('NFKC').toLowerCase()
    if(names.has(key))return []
    names.add(key)
  }
  if(!paths.includes(source)||!paths.includes(target))return []
  const choices=[target]
  if(script.test(target)){
    const stem=target.replace(script,'')
    for(const base of [stem,...(stem.endsWith('/index')?[dirname(stem)]:[])]){
      // An extensionless import is not proof of a particular file when a
      // same-name module, directory entry or package descriptor competes.
      const candidates=[base,base+'/package.json']
      for(const ext of ['.js','.jsx','.ts','.tsx','.mts','.cts','.mjs','.cjs','.json','.node']){
        candidates.push(base+ext,base+'/index'+ext)
      }
      const present=candidates.filter(p=>names.has(p.toLowerCase()))
      if(present.length===1&&present[0]===target)choices.push(base)
    }
  }
  const relative=choices.map(path=>{
    const rel=posix.relative('/'+posix.dirname(source),'/'+path)
    return rel.startsWith('../')?rel:'./'+rel
  }).filter(s=>s!=='./'&&!s.endsWith('/..'))
  // Only a host-selected, same-source-root spelling. Never evaluate an
  // alias table or use an alias to discover files outside the sealed set.
  if(alias===true&&(root==='src'||root==='opencard/src'))
    for(const p of choices)if(p.startsWith(root+'/'))relative.push('@/'+p.slice(root.length+1))
  return relative
}

// Fixed child program. Load only the pinned, staged syntax parser and consume
// source bytes over stdin. No compiler host, project config or module loading.
async function inspect(){
  const ts=require('./parser.cjs')
  if(ts.version!=='5.9.3')return
  const chunks=[]
  for await(const chunk of process.stdin)chunks.push(chunk)
  const [name,text,paths]=JSON.parse(Buffer.concat(chunks).toString('utf8'))
  const file=ts.createSourceFile(name,text,ts.ScriptTarget.Latest,true)
  if(file.parseDiagnostics.length)return
  const matches=n=>n&&ts.isStringLiteral(n)&&paths.includes(n.text)&&n.getText(file).slice(1,-1)===n.text
  if(paths.every(path=>path.endsWith('.css')))return file.statements.some(node=>
    ts.isImportDeclaration(node)&&!node.importClause&&!node.attributes&&matches(node.moduleSpecifier))
  const hasValue=clause=>!clause?.elements?.length||clause.elements.some(item=>!item.isTypeOnly)
  for(const node of file.statements){
    if(ts.isImportDeclaration(node)&&matches(node.moduleSpecifier)){
      const clause=node.importClause
      if(!clause?.isTypeOnly&&(clause?.name||hasValue(clause?.namedBindings)))return true
    }
    if(ts.isExportDeclaration(node)&&!node.isTypeOnly&&hasValue(node.exportClause)&&matches(node.moduleSpecifier))return true
    if(ts.isImportEqualsDeclaration(node)&&!node.isTypeOnly&&ts.isExternalModuleReference(node.moduleReference)&&
      matches(node.moduleReference.expression))return true
  }
  // Conservative CommonJS subset. A binding, assignment or other use of
  // "require" anywhere makes the identity of a direct call uncertain.
  let found=false,ambiguous=false
  function visit(node){
    if(ts.isIdentifier(node)&&node.text==='require'){
      const call=node.parent
      if(!ts.isCallExpression(call)||call.expression!==node)ambiguous=true
      else if(!call.questionDotToken&&!call.typeArguments&&call.arguments.length===1&&matches(call.arguments[0])){
        let p=call.parent
        while(ts.isParenthesizedExpression(p)||ts.isPropertyAccessExpression(p)||ts.isAsExpression(p)||
          ts.isPropertyAssignment(p)||ts.isObjectLiteralExpression(p)||ts.isArrayLiteralExpression(p))p=p.parent
        if(ts.isVariableDeclaration(p))p=p.parent.parent
        if(ts.isBinaryExpression(p)&&p.operatorToken.kind===ts.SyntaxKind.EqualsToken)p=p.parent
        if(p.parent===file&&(ts.isVariableStatement(p)||ts.isExpressionStatement(p)||ts.isExportAssignment(p)))found=true
      }
    }
    ts.forEachChild(node,visit)
  }
  visit(file)
  return found&&!ambiguous
}

export async function importsTarget(sourcePath,sourceBytes,targetPath,signal,paths=[sourcePath,targetPath],alias=false){
  let work
  try{
    const stop=signal?AbortSignal.any([signal,AbortSignal.timeout(8000)]):AbortSignal.timeout(8000)
    stop.throwIfAborted()
    if(process.platform!=='darwin'||process.arch!=='arm64')return false
    const forms=spellings(sourcePath,targetPath,paths,alias)
    if(!forms.length||!(sourceBytes instanceof Uint8Array||typeof sourceBytes==='string')||
        Buffer.byteLength(sourceBytes)>2*1024*1024)return false
    const text=typeof sourceBytes==='string'?sourceBytes:new TextDecoder('utf-8',{fatal:true}).decode(sourceBytes)
    if(!text.isWellFormed()||text.includes('\0'))return false
    if(await realpath(TYPESCRIPT)!==TYPESCRIPT||!(await lstat(TYPESCRIPT)).isFile())return false
    work=await realpath(await mkdtemp(join(tmpdir(),'maoe-import-')))
    await copyFile(TYPESCRIPT,join(work,'parser.cjs'))
    stop.throwIfAborted()
    const source='('+inspect.toString()+')().then(ok=>process.stdout.write(ok?"1":"0")).catch(()=>process.exitCode=1)'
    return await new Promise(resolve=>{
      const child=execFile(SANDBOX,[
        '-D','PROGRAM='+NODE,'-D','WORK='+work,'-p',PROFILE,NODE,'--permission',
        '--allow-fs-read='+work,'--no-addons','--no-global-search-paths','--disable-sigusr1',
        '--disable-proto=throw','--disallow-code-generation-from-strings','--max-old-space-size=256',
        '--jitless','--no-warnings','--input-type=commonjs','--eval',source,
      ],{cwd:work,env:{HOME:work,TMPDIR:work,LANG:'C'},shell:false,signal:stop,killSignal:'SIGKILL',maxBuffer:64},
      (error,out,err)=>resolve(!stop.aborted&&!error&&!err&&out==='1'))
      child.stdin.once('error',()=>child.kill('SIGKILL'))
      child.stdin.end(JSON.stringify([sourcePath,text,forms]))
    })
  }catch{return false}
  finally{if(work)await rm(work,{recursive:true,force:true})}
}
