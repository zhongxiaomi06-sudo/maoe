// Advisory classification of static script imports in an already sealed Map.
// No host resolution, registry, generated JS, tsconfig or application code.
import {execFile} from 'node:child_process'
import {posix} from 'node:path'
import {fileURLToPath} from 'node:url'
import {dependencies} from '../../web/static-imports.mjs'

const src='opencard/src/'
const classifier=fileURLToPath(new URL('../../tools/face_packages.py',import.meta.url))
const utf8=new TextDecoder('utf-8',{fatal:true})
const script=/\.(?:[cm]?[jt]s|[jt]sx)$/
const declaration=/\.d\.[cm]?ts$/
const leaf=/\.(?:png|jpe?g|webp|gif|svg|avif|json|css)$/i
const ext=['.ts','.tsx','.js','.jsx','.mts','.cts','.cjs','.mjs','.d.ts','.d.mts','.d.cts','.json','.node']
const key=p=>p.normalize('NFKC').toLowerCase()
const valid=s=>s.length<=512&&s===s.normalize('NFKC')&&!/[\\?#%:\s\x00-\x1f\x7f]/.test(s)&&
  s.split('/').every(v=>v&&v!=='.'&&v!=='..'&&v.toLowerCase()!=='node_modules')

function local(files,names,from,ref,type){
  const alias=ref.startsWith('@/')
  const dir=posix.dirname(from)
  const p=alias?src+ref.slice(2):posix.join(dir,ref)
  if(!valid(p)||!alias&&posix.relative('/'+dir,'/'+p)!==ref.replace(/^\.\//,''))return
  const hits=script.test(p)||leaf.test(p)?[p]:[
    p,p+'/package.json',...ext.flatMap(e=>[p+e,p+'/index'+e])
  ].filter(x=>names.has(key(x)))
  if(hits.length!==1)return
  const path=hits[0]
  if(names.get(key(path))!==path||!files.get(path)?.length||path.endsWith('/package.json'))return
  if(!path.startsWith(src)){
    const sharedType=type&&/^opencard\/(?:shared|data|[a-z]+-[a-z]+)\/(?:[\w-]+\/){0,8}[\w-]+(?:\.d)?\.ts$/.test(path)
    const sharedImage=!alias&&!type&&/^(?:src\/assets|upload-assets)\/.+\.png$/.test(path)
    if(!sharedType&&!sharedImage)return
  }
  if(type?!script.test(path):declaration.test(path)||!script.test(path)&&!leaf.test(path))return
  return path
}

// Only the local classifier receives package names. Never serialize these
// rows into a receipt, model prompt or error. A value path dominates a type path.
export function collect({files,targets}){
  const roots=[...new Set(targets.filter(p=>p.startsWith(src)&&p.endsWith('.tsx')))]
  if(!roots.length)return
  if(files.size>4096||roots.length>128)throw Error('LIMIT')
  const names=new Map()
  for(const p of files.keys()){
    const k=key(p)
    names.set(k,names.has(k)?null:p)
  }
  const queue=roots.map(p=>[p,false]),visited=new Map(),packages=new Map()
  let open=0,bytes=0,edges=0
  for(const [path,erased] of queue){
    if(visited.has(path)&&(!visited.get(path)||erased))continue
    if(!valid(path)||names.get(key(path))!==path){open++;continue}
    visited.set(path,erased)
    const b=files.get(path)
    bytes+=b?.length??0
    if(visited.size>256||bytes>4*1024**2)throw Error('LIMIT')
    let parsed
    try{parsed=dependencies(path,b)}catch{}
    if(!parsed){open++;continue}
    if(parsed.indirect)open++
    for(const [items,type] of [[parsed.statics,erased],[parsed.types,true]]){
      for(const ref of items){
        if(++edges>4096)throw Error('LIMIT')
        if(!ref||ref.length>512){open++;continue}
        if(/^(?:\.{1,2}|@)\//.test(ref)){
          const target=local(files,names,path,ref,type)
          if(!target)open++
          else if(script.test(target))queue.push([target,type])
          continue
        }
        const name=/^((?:@[A-Za-z0-9][\w.~-]*\/)?[A-Za-z0-9][\w.~-]*)(?:\/[\w.~-]+)*$/.exec(ref)?.[1]
        if(!name||name.length>214||!valid(ref)||name.includes('..')){open++;continue}
        const prev=packages.get(name)
        packages.set(name,{name,typeOnly:type&&(prev?.typeOnly??true),subpath:ref!==name||!!prev?.subpath})
        if(packages.size>256)throw Error('LIMIT')
      }
    }
  }
  return {scripts:visited.size,open,imports:[...packages.values()]}
}

const counts=['direct','npmAlias','compilerCandidate','transitiveOnly','unknown']
function classify(payload){
  return new Promise(resolve=>{
    const proc=execFile('/opt/homebrew/bin/python3',['-IB',classifier,'--inspect-imports'],
      {cwd:'/',env:{PATH:'/usr/bin:/bin',HOME:'/dev/null'},timeout:10000,
       killSignal:'SIGKILL',maxBuffer:2048},(err,stdout,stderr)=>{
        if(err||stderr)return resolve()
        try{
          const result=JSON.parse(stdout)
          const {compiler,total}=result
          if(result.ok!==true||result.code!=='INSPECTED'||total!==payload.imports.length||
             !['SDK_EDGE','ROOT_EDGE','UNPROVEN'].includes(compiler))return resolve()
          const safe={compiler,total}
          for(const k of [...counts,'typeOnly','subpaths']){
            const n=result[k]
            if(!Number.isSafeInteger(n)||n<0||n>total)return resolve()
            safe[k]=n
          }
          if(counts.reduce((n,k)=>n+safe[k],0)!==total)return resolve()
          resolve(safe)
        }catch{resolve()}
      })
    proc.stdin.on('error',()=>{})
    proc.stdin.end(JSON.stringify(payload))
  })
}

export async function auditImports(input){
  const result={scope:'STATIC_SCRIPT_IMPORTS',resolved:false,next:'REVIEW_IMPORT_SCOPE'}
  let graph
  try{graph=collect(input)}catch{return {...result,issue:'INCOMPLETE'}}
  if(!graph)return
  const {imports,scripts,open}=graph
  Object.assign(result,{scripts,open})
  if(!imports.length)return {...result,next:open?result.next:'CHECK_HOST_RUNTIME'}
  const manifest=input.files.get('opencard/package.json')
  const lock=input.files.get('opencard/pnpm-lock.yaml')
  if(!open)result.next='CHECK_HOST_PACKAGES'
  if(!manifest?.length||manifest.length>1024**2||!lock?.length||lock.length>8*1024**2)
    return {...result,issue:'METADATA'}
  let packages
  try{packages=await classify({manifest:utf8.decode(manifest),lock:utf8.decode(lock),imports})}catch{}
  if(!packages)return {...result,issue:'LOCK_UNVERIFIED'}
  if(!open&&!packages.unknown&&!packages.transitiveOnly&&!packages.npmAlias)
    result.next=packages.compilerCandidate?'CHECK_COMPILER_RESOLUTION':'CHECK_HOST_RUNTIME'
  return {...result,packages}
}
