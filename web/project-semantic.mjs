// Only in-memory source strings cross into the compiler. No tsconfig, package
// scripts, plugins, project files or user environment enter the sandbox.
import {spawn} from 'node:child_process'
import {copyFile,lstat,mkdtemp,readdir,realpath,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {fileURLToPath} from 'node:url'

// Shared with the isolated syntax parser and node:test runner.
export const SANDBOX = '/usr/bin/sandbox-exec'
export const NODE = fileURLToPath(new URL('../native/runtime/node_modules/node-bin-darwin-arm64/bin/node', import.meta.url))
export const TYPESCRIPT = fileURLToPath(new URL('./node_modules/typescript/lib/typescript.js', import.meta.url))
export const PROFILE = `(version 1)
(deny default)
(import "dyld-support.sb")
(allow process-exec (literal (param "PROGRAM")))
(allow file-read* (literal (param "PROGRAM")) (subpath (param "WORK"))
  (subpath "/System/Library") (subpath "/usr/lib") (literal "/dev/null") (literal "/dev/urandom"))
(allow file-read-metadata file-test-existence (path-ancestors (param "WORK")))
(allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "kern.os")
  (sysctl-name "kern.version" "kern.hostname" "kern.maxfilesperproc" "kern.boottime"))`

// This function is serialized without any source interpolation and executed
// only in the restricted child. The compiler host never delegates to ts.sys.
async function compile() {
  const ts = require('./parser.cjs')
  if (ts.version !== '5.9.3') throw Error()
  const fs = require('node:fs')
  const chunks = []
  for await (const chunk of process.stdin) chunks.push(chunk)
  const files = new Map(JSON.parse(Buffer.concat(chunks).toString('utf8')))
  const roots = [...files.keys()].filter(name=>/\.(?:[mc]?ts|tsx)$/.test(name))
  const expected = roots.filter(name=>!/\.d\.[mc]?ts$/.test(name))
  const emitted = new Set()
  for (const name of fs.readdirSync('.')) {
    if (/^lib\.[a-z0-9.]+\.d\.ts$/.test(name)) files.set('/stdlib/'+name,fs.readFileSync(name,'utf8'))
  }
  const options = {
    target:ts.ScriptTarget.ES2022, module:ts.ModuleKind.ESNext,
    moduleResolution:ts.ModuleResolutionKind.Bundler, jsx:ts.JsxEmit.Preserve,
    strict:true, noEmitOnError:true, noUncheckedSideEffectImports:true,
    types:[], skipDefaultLibCheck:true, allowJs:true, resolveJsonModule:true,
    rewriteRelativeImportExtensions:true, outDir:'/emit',
  }
  let missing = false
  const host = {
    getCurrentDirectory:()=>'/project',getDefaultLibFileName:()=>'/stdlib/lib.es2022.full.d.ts',
    getCanonicalFileName:name=>name,useCaseSensitiveFileNames:()=>true,getNewLine:()=>'\n',
    getDirectories:()=>[],fileExists:name=>files.has(name),readFile:name=>files.get(name),
    getSourceFile:(name,lang)=>files.has(name)?ts.createSourceFile(name,files.get(name),lang):undefined,
    resolveModuleNames(names,from){
      return names.map(name=>{
        const found = /^\.\.?\//.test(name) && ts.resolveModuleName(name,from,options,host).resolvedModule
        if (found && found.resolvedFileName.startsWith('/project/') && files.has(found.resolvedFileName)) return found
        missing = true
        return undefined
      })
    },
    // Compiler output is counted then discarded. Never write generated code.
    writeFile(name,text,bom,onError,sources){
      if (/\.[mc]?jsx?$/.test(name)) for(const source of sources??[]) emitted.add(source.fileName)
    },
  }
  const program = ts.createProgram(roots,options,host)
  // TypeScript can otherwise assign Promise<any> to an unresolved dynamic
  // import. Do not claim a closed set of dependencies in that case.
  for (const source of program.getSourceFiles()) {
    if (!source.fileName.startsWith('/project/')) continue
    function visit(node){
      if (ts.isCallExpression(node)&&(node.expression.kind===ts.SyntaxKind.ImportKeyword||
          (ts.isIdentifier(node.expression)&&node.expression.text==='require'))) {
        const specifier=node.arguments[0]
        if (!specifier||!ts.isStringLiteralLike(specifier)) missing=true
        else host.resolveModuleNames([specifier.text],source.fileName)
      }
      ts.forEachChild(node,visit)
    }
    visit(source)
  }
  const diagnostics = ts.getPreEmitDiagnostics(program)
  if (missing) return 'error 2307'
  if (diagnostics.length) return 'error '+diagnostics[0].code
  const result = program.emit()
  if (result.emitSkipped||result.diagnostics.length||!expected.every(name=>emitted.has(name))) return 'incomplete'
  return 'ok '+expected.length
}

function input(files) {
  if (!files || typeof files!=='object' || ![Object.prototype,null].includes(Object.getPrototypeOf(files))) return
  const names=Reflect.ownKeys(files)
  if (names.length>64) return
  const seen=new Set(), entries=[]
  let count=0,bytes=0
  for (const path of names) {
    if (typeof path!=='string'||path.length>400||path!==path.normalize()||
        path.split('/').some(name=>!name||name.startsWith('.')||name.trim()!==name||
          !/^[\p{L}\p{M}\p{N}_. ()[\]-]+$/u.test(name))) return
    const key=path.toLowerCase()
    const text=Object.getOwnPropertyDescriptor(files,path)?.value
    if (seen.has(key)||typeof text!=='string'||!text.isWellFormed()||text.includes('\0')||
        Buffer.byteLength(text)>160*1024||(bytes+=Buffer.byteLength(text))>4*1024*1024) return
    seen.add(key)
    if (!/\.(?:[mc]?[jt]s|[jt]sx|json)$/.test(path)||
        /(?:^|\/)(?:package|tsconfig(?:\..*)?)\.json$|\.test\.mjs$/.test(path)) continue
    if (/@ts-(?:nocheck|expect-error|ignore)\b/i.test(text)) return
    if (/\.(?:[mc]?ts|tsx)$/.test(path)&&!/\.d\.[mc]?ts$/.test(path)) count++
    entries.push(['/project/'+path,text])
  }
  if (count) return {count,data:JSON.stringify(entries)}
}

async function stage(work,stop) {
  const lib=dirname(TYPESCRIPT)
  if (await realpath(lib)!==lib) throw Error()
  for (const name of await readdir(lib)) {
    if (name!=='typescript.js'&&!/^lib\.[a-z0-9.]+\.d\.ts$/.test(name)) continue
    stop.throwIfAborted()
    const path=join(lib,name)
    if (!(await lstat(path)).isFile()) throw Error()
    await copyFile(path,join(work,name==='typescript.js'?'parser.cjs':name))
  }
}

// Only the fixed parser below can opt into the second mode. Never accept
// source code for the checker or interpolate module contents into --eval.
function run(work,data,stop,body=false) {
  stop.throwIfAborted()
  const source='('+(body?bodyLayout:compile).toString()+')().then(value=>process.stdout.write(value)).catch(()=>process.exitCode=1)'
  return new Promise(resolve=>{
    const child=spawn(SANDBOX,[
      '-D','PROGRAM='+NODE,'-D','WORK='+work,'-p',PROFILE,NODE,'--permission',
      '--allow-fs-read='+work,'--no-addons','--no-global-search-paths','--disable-sigusr1',
      '--disable-proto=throw','--disallow-code-generation-from-strings','--max-old-space-size=256',
      '--jitless','--no-warnings','--input-type=commonjs','--eval',source,
    ],{cwd:work,env:{HOME:work,TMPDIR:work,LANG:'C'},stdio:['pipe','pipe','ignore'],shell:false})
    let output='',failed=false
    const cancel=()=>{failed=true;child.kill('SIGKILL')}
    stop.addEventListener('abort',cancel,{once:true})
    child.once('error',()=>{failed=true})
    child.stdin.on('error',cancel)
    child.stdout.on('data',chunk=>{
      if (output.length+chunk.length>64) cancel()
      else output+=chunk.toString('utf8')
    })
    child.once('close',code=>{
      stop.removeEventListener('abort',cancel)
      resolve(!failed&&code===0?output:'')
    })
    child.stdin.end(data)
  })
}

// This function only parses text inside the same restricted compiler process.
// Both host versions must contain whole contiguous statements in a function.
async function bodyLayout(){
  const ts=require('./parser.cjs')
  if(ts.version!=='5.9.3')throw Error()
  const chunks=[]
  for await(const chunk of process.stdin)chunks.push(chunk)
  const [wrapper,before,after,first,last,from,to]=JSON.parse(Buffer.concat(chunks).toString('utf8'))
  const parse=text=>{
    const file=ts.createSourceFile('unit.ts',text,ts.ScriptTarget.Latest,true,ts.ScriptKind.TS)
    if(file.parseDiagnostics.length||/[\u2028\u2029]|\r(?!\n)/.test(text))throw Error()
    return file
  }
  const module=parse(wrapper)
  const live=module.statements.filter(n=>!ts.isTypeAliasDeclaration(n)&&!ts.isInterfaceDeclaration(n))
  const fn=live[0]
  if(live.length!==1||!ts.isFunctionDeclaration(fn)||!fn.name||!fn.body||fn.asteriskToken||
    fn.modifiers?.length!==1||fn.modifiers[0].kind!==ts.SyntaxKind.ExportKeyword||
    fn.type?.kind!==ts.SyntaxKind.VoidKeyword||fn.parameters.some(p=>
      !ts.isIdentifier(p.name)||p.initializer||p.dotDotDotToken||p.modifiers?.length)||
    !fn.body.statements.length)return 'wrapper'
  const line=(file,pos)=>file.getLineAndCharacterOfPosition(pos).line+1
  if(line(module,fn.body.getStart(module))!==first-1||line(module,fn.body.end-1)!==last+1||
    line(module,fn.body.statements[0].getStart(module))<first||
    line(module,fn.body.statements.at(-1).end-1)>last)return 'bounds'
  // Forbid executable statements on either brace line, and comments that
  // could swallow part of the substituted host body.
  const start=module.getLineStarts()[first-1],end=module.getLineStarts()[last]
  if(wrapper.slice(fn.body.getStart(module)+1,start).trim()||
    wrapper.slice(end,fn.body.end-1).trim())return 'braces'
  const host=(text,lo,hi)=>{
    const file=parse(text)
    const lines=file.getLineStarts(),left=lines[lo-1],right=lines[hi]??text.length
    const span=text.slice(left,right)
    const fragment=parse(span)
    const statements=fragment.statements
    if(!statements.length)return false
    const pos=left+statements[0].getStart(fragment)
    let found=false
    function visit(node,inside){
      if(found||node.pos>pos||node.end<pos)return
      if(ts.isFunctionLike(node))inside=true
      if(inside&&ts.isBlock(node)){
        const i=node.statements.findIndex(s=>s.getStart(file)===pos)
        if(i>=0&&statements.every((s,j)=>{
          const at=node.statements[i+j]
          return at?.kind===s.kind&&at.end===left+s.end&&at.getStart(file)===left+s.getStart(fragment)
        })){found=true;return}
      }
      ts.forEachChild(node,child=>visit(child,inside))
    }
    visit(file,false)
    return found
  }
  return host(before,from,to)&&host(after,from,from+last-first)?'body':'scope'
}

export async function verifyBodyLayout(layout,signal){
  const stop=signal?AbortSignal.any([signal,AbortSignal.timeout(16000)]):AbortSignal.timeout(16000)
  let work
  try{
    if(!Array.isArray(layout)||layout.length!==7||
      !layout.slice(0,3).every(s=>typeof s==='string'&&Buffer.byteLength(s)<=160*1024)||
      !layout.slice(3).every(n=>Number.isSafeInteger(n)&&n>0)||
      process.platform!=='darwin'||process.arch!=='arm64')return false
    stop.throwIfAborted()
    work=await realpath(await mkdtemp(join(tmpdir(),'maoe-body-')))
    await stage(work,stop)
    return await run(work,JSON.stringify(layout),stop,true)==='body'&&!stop.aborted
  }catch{return false}
  finally{if(work)await rm(work,{recursive:true,force:true})}
}

const fail=(report,blocked=true)=>({ok:false,emitted:false,blocked,report})
export async function checkTypes(files,signal) {
  let work,stop
  try {
    stop=signal?AbortSignal.any([signal,AbortSignal.timeout(16000)]):AbortSignal.timeout(16000)
    stop.throwIfAborted()
    const checked=input(files)
    if (!checked) return fail('缺少可编译的 TypeScript 源文件，或材料超出范围、含跳过检查的指令。')
    if (process.platform!=='darwin'||process.arch!=='arm64') return fail('本机不支持隔离的 TypeScript 检查。')
    work=await realpath(await mkdtemp(join(tmpdir(),'maoe-semantic-')))
    await stage(work,stop)
    const result=await run(work,checked.data,stop)
    stop.throwIfAborted()
    if (result==='ok '+checked.count) return {ok:true,emitted:true,
      report:'TypeScript 静态语义检查通过，已在内存编译 '+checked.count+' 个源文件。未执行框架构建或平台验证。'}
    const code=/^error (\d{1,6})$/.exec(result)?.[1]
    if (code) {
      const missing=['2307','2318','2580','2591','2688','2875','5012','6053','6231','7016','7026'].includes(code)
      return fail((missing?'受限文件集中缺少依赖。':'TypeScript 静态语义检查未通过。')+'TS'+code,missing)
    }
    if (result==='incomplete') return fail('未能确认每个 TypeScript 源文件的编译输出。')
    throw Error()
  } catch {
    return fail(stop?.aborted?'TypeScript 检查已取消或超时。':'隔离的 TypeScript 检查环境不可用。')
  } finally {
    if (work) await rm(work,{recursive:true,force:true})
  }
}
