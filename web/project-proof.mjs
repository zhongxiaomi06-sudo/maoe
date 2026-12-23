// Local proof only. A file digest is never a grant to send or modify a file.
// Assembly must use the path/hash pairs from the host's approved project proof.
import {createHash} from 'node:crypto'
import {constants as C} from 'node:fs'
import {lstat,open,readdir,realpath} from 'node:fs/promises'
import {homedir} from 'node:os'
import {isAbsolute,join,resolve,sep} from 'node:path'
import {adapterFor} from './adapter-registry.mjs'

const check=(ok,code='SCOPE')=>{if(!ok)throw Object.assign(Error(code),{code})}
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const lookup=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const excluded=/^(?:node_modules|vendor|cache|coverage|target|out|output|generated|build|dist|tmp|venv|__pycache__|logs?|evidence|reports?|fixtures|archives?|backups?|data|uploads?|local|runtime|third_party)$/i
// Shared with model-facing path checks. Keep this predicate pure: indexing
// must not load the user's optional redaction dictionaries or any account.
const sensitive=/(?:^|[^a-z0-9])(?:auth|oauth|passwords?|passwd|tokens?|creds?|credentials?|secrets?|secrets?keys?|private|personal|owner[-_. ]?preferences|accounts?|sessions?|api[-_ ]?keys?|keys?|keychain|memories|cookies?|certs?|certificates?|config|configuration|settings?|env|id_rsa|id_ed25519|lock|lockfile|snapshots?|fixtures?|backups?|dumps?|logs?|local|dist|build|out|target|coverage|vendor|node_modules|generated|min|bundle)(?:[^a-z0-9]|$)|密钥|凭据|密码|隐私|私密|账号|简历|个人信息/i
export function privateSegment(name){
  const normalized=name.normalize('NFKC')
  const words=normalized.replace(/([A-Z]+)([A-Z][a-z])/g,'$1-$2').replace(/([a-z\d])([A-Z])/g,'$1-$2')
  return sensitive.test(normalized)||sensitive.test(words)
}
const source=/\.(?:[cm]?[jt]sx?|py|rs|sh|css|scss|less|html|vue|svelte|go|swift|ttml|ttss|wxml|wxss)$/i
const asset=/\.(?:avif|bmp|gif|ico|jpe?g|png|svg|webp|woff2?|ttf|otf|aac|m4a|mp3|ogg|opus|wav|flac|mp4|mov|webm|glb|gltf)$/i
const documents=new Set(['AGENTS.md','DESIGN.md','README.md','HANDOFF.md'])
const dependencies=new Set(['package.json','package-lock.json','npm-shrinkwrap.json',
  'pnpm-lock.yaml','yarn.lock','bun.lock','bun.lockb','pyproject.toml','uv.lock','poetry.lock','Cargo.toml','Cargo.lock'])
const routes=new Set(['app.json','pages.json','routes.json','route.json','router.json','sitemap.json'])
const canonical=name=>name.normalize('NFKC').toLowerCase()
const safe=name=>typeof name==='string'&&name.length>0&&name===name.trim()&&name.isWellFormed()&&
  !name.startsWith('.')&&!name.endsWith('.')&&!/[\\/:"\x00-\x1f\x7f]/.test(name)&&Buffer.byteLength(name)<=255
const ordinary=name=>safe(name)&&!excluded.test(name)&&!privateSegment(name)
const routing=name=>ordinary(name)&&/^[\p{L}\p{N}][\p{L}\p{N}_-]*-routing\.json$/u.test(name)
const publicConfig=(rel,name)=>routing(name)||(rel==='config'&&name==='index.ts')

// Fixed, public configuration names. Never generalize this to *.config.ts.
function publicFile(rel,name){
  if(dependencies.has(name)||name==='tsconfig.json')return true
  if(/^(?:(?:.+\/)?src\/)?app\.config\.[jt]s$/.test(rel))return true
  const page=/^(?:(?:.+\/)?src\/)?pages\/(.+)\/([^/]+)\.config\.[jt]s$/.exec(rel)
  return !!page&&ordinary(page[2])&&['index','page',page[1].split('/').at(-1)].includes(page[2])
}
function eligible(rel,id){
  const parts=rel.split('/'),name=parts.pop()
  if(parts.at(-1)==='config')return parts.slice(0,-1).every(ordinary)&&publicConfig(parts.join('/'),name)
  if(!parts.every(ordinary))return false
  if(publicFile(rel,name))return true
  return ordinary(name)&&(source.test(name)||asset.test(name)||documents.has(name)||adapterFor(id)?.bindFile?.(rel)||
    routes.has(name)||routing(name)||(/\.json$/.test(name)&&(parts.some(p=>/^(routes?|router)$/.test(p))||
      /[.-]routes?\.json$/.test(name)))||
    (/\.bin$/.test(name)&&parts.some(p=>/^(assets?|models?)$/.test(p))))
}
const limit=rel=>(asset.test(rel)||/\.(?:bin|lockb)$/.test(rel)?32:2)*1024*1024
const validPath=rel=>typeof rel==='string'&&Buffer.byteLength(rel)<=400&&
  rel.split('/').length<=21&&rel.split('/').every(safe)
export function validInclude(include){
  return Array.isArray(include)&&include.length>0&&include.length<=48&&
    include.every(n=>safe(n)&&n.length<=100&&(ordinary(n)||n==='config'||publicFile(n,n)))&&
    new Set(include.map(canonical)).size===include.length
}

const inode=s=>[s.dev,s.ino].join('-')
const stable=(a,b)=>inode(a)===inode(b)&&a.ctimeMs===b.ctimeMs&&a.size===b.size
async function directory(path){
  const s=await lstat(path)
  check(s.isDirectory()&&s.uid===process.getuid()&&await realpath(path)===path)
  return s
}
async function projectRoot(root,expected){
  check(typeof root==='string'&&isAbsolute(root)&&resolve(root)===root&&root!==sep&&
    root!==homedir()&&!homedir().startsWith(root+sep))
  const s=await directory(root)
  check(expected===undefined||inode(s)===expected,'CHANGED')
  return s
}
export const projectDirectory=async root=>inode(await projectRoot(root))

// A top-level config grant requires a known public file. Inspect names only
// before choosing entries, and never recurse through a config directory.
export async function publicIndex(root){
  const parent=join(root,'config')
  if(!(await lookup(parent))?.isDirectory()||await realpath(parent)!==parent)return false
  const names=await readdir(parent)
  check(names.length<=35000,'LIMIT')
  for(const name of names){
    if(!publicConfig('config',name))continue
    const file=join(parent,name),s=await lookup(file)
    if(s?.isFile()&&s.nlink===1&&s.uid===process.getuid()&&await realpath(file)===file)return true
  }
  return false
}

async function checkedBytes(path,s){
  check(s.isFile()&&s.uid===process.getuid()&&s.nlink===1&&await realpath(path)===path)
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const verify=async()=>{
      const st=await f.stat()
      check(st.nlink===1&&stable(s,st)&&stable(s,await lstat(path))&&await realpath(path)===path,'CHANGED')
    }
    await verify()
    // Bound even a growing file to its original size.
    const bytes=Buffer.alloc(s.size)
    for(let offset=0;offset<s.size;){
      const {bytesRead}=await f.read(bytes,offset,s.size-offset,offset)
      check(bytesRead>0,'CHANGED')
      offset+=bytesRead
    }
    await verify()
    return bytes
  }finally{await f.close()}
}

export async function readBound(root,path,hash,expectedIdentity,id){
  check(validPath(path)&&eligible(path,id)&&typeof hash==='string'&&/^[0-9a-f]{64}$/.test(hash))
  const parents=[[root,await projectRoot(root,expectedIdentity)]]
  let parent=root
  for(const part of path.split('/').slice(0,-1)){
    parent=join(parent,part)
    parents.push([parent,await directory(parent)])
  }
  const file=join(root,path),s=await lstat(file)
  check(s.size<=limit(path),'LIMIT')
  const bytes=await checkedBytes(file,s)
  check(sha(bytes)===hash,'CHANGED')
  for(const [dir,before] of parents)check(stable(before,await directory(dir)),'CHANGED')
  return bytes
}

export async function projectProof({root,id,identity,include}){
  check(typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&validInclude(include),'INPUT')
  check(typeof identity==='string')
  const original=await projectRoot(root,identity)
  const files=[],skipped={linked:0,large:0}
  let total=0,visited=0
  async function walk(rel){
    check(++visited<=35000&&validPath(rel),'LIMIT')
    const path=join(root,rel),s=await lookup(path)
    if(!s)return
    if(s.isSymbolicLink()){skipped.linked++;return}
    if(s.isDirectory()){
      check(s.uid===process.getuid()&&await realpath(path)===path)
      const config=rel.split('/').at(-1)==='config'
      check(config||rel.split('/').every(ordinary))
      const names=await readdir(path),seen=new Set()
      check(names.length<=35000,'LIMIT')
      for(const name of names.sort()){
        const child=rel+'/'+name
        if(config ? !publicConfig(rel,name) : name!=='config'&&!ordinary(name)&&!publicFile(child,name))continue
        const key=canonical(name)
        check(!seen.has(key),'COLLISION')
        seen.add(key)
        await walk(child)
      }
      check(stable(s,await directory(path)),'CHANGED')
    }else if(eligible(rel,id)){
      check(s.isFile())
      if(s.nlink!==1){skipped.linked++;return}
      if(s.size>limit(rel)){skipped.large++;return}
      total+=s.size
      check(files.length<12000&&total<=128*1024*1024,'LIMIT')
      files.push({path:rel,hash:sha(await checkedBytes(path,s))})
    }
  }
  for(const name of include)await walk(name)
  check(stable(original,await projectRoot(root,identity)),'CHANGED')
  // Keep the prior snapshot format so unchanged registrations retain their ID.
  return {version:sha(JSON.stringify({id,include,files})),files,skipped}
}

// Optional one-off owner audit, never a registration or a model grant. Exact
// evidence names only. No enumeration of additional directories.
export async function supplementaryEvidence(profile,proof,paths,inspect){
  check(Array.isArray(paths)&&paths.length>=1&&paths.length<=12&&new Set(paths).size===paths.length,'INPUT')
  const root=profile.root,original=await projectRoot(root,profile.identity)
  const rows=[],inputs=new Map()
  for(const path of [...paths].sort()){
    check(validPath(path)&&!profile.include.includes(path.split('/')[0])&&
      (dependencies.has(path)||path==='docs/HANDOFF.md'||path==='tsconfig.json'||
        (/^config\/[^/]+$/.test(path)&&routing(path.slice(7)))),'SCOPE')
    const parent=join(root,...path.split('/').slice(0,-1))
    const before=await directory(parent)
    const target=join(root,path),st=await lstat(target)
    check(st.size<=limit(path),'LIMIT')
    const bytes=await checkedBytes(target,st)
    const hash=sha(bytes)
    if(inspect)inputs.set(path,bytes)
    check(stable(before,await directory(parent)),'CHANGED')
    rows.push({path,hash})
  }
  check(stable(original,await projectRoot(root,profile.identity)),'CHANGED')
  const review=inspect?.(inputs)
  return {count:rows.length,version:sha(JSON.stringify({base:proof.version,rows})),...(review?{review}:{})}
}
