// Local proof only. A file digest is never a grant to send or modify a file.
// Assembly must use the path/hash pairs from the host's approved project proof.
import {createHash} from 'node:crypto'
import {constants as C} from 'node:fs'
import {lstat,open,readdir,realpath} from 'node:fs/promises'
import {homedir} from 'node:os'
import {isAbsolute,join,resolve,sep} from 'node:path'
import {adapterFor} from './adapter-registry.mjs'
import {documentFolder,documentRoot,documents,indexedDocument,ordinary,proofVersion,safe,
  specificationPath,referencePath,validDocumentIndex} from './doc-index.mjs'
export {privateSegment} from './doc-index.mjs'

const check=(ok,code='SCOPE')=>{if(!ok)throw Object.assign(Error(code),{code})}
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const lookup=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const source=/\.(?:[cm]?[jt]sx?|py|rs|sh|css|scss|less|html|vue|svelte|go|swift|ttml|ttss|wxml|wxss)$/i
const asset=/\.(?:avif|bmp|gif|ico|jpe?g|png|svg|webp|woff2?|ttf|otf|aac|m4a|mp3|ogg|opus|wav|flac|mp4|mov|webm|glb|gltf)$/i
const dependencies=new Set(['package.json','package-lock.json','npm-shrinkwrap.json',
  'pnpm-lock.yaml','yarn.lock','bun.lock','bun.lockb','pyproject.toml','uv.lock','poetry.lock','Cargo.toml','Cargo.lock'])
const routes=new Set(['app.json','pages.json','routes.json','route.json','router.json','sitemap.json'])
const canonical=name=>name.normalize('NFKC').toLowerCase()
const routing=name=>ordinary(name)&&/^[\p{L}\p{N}][\p{L}\p{N}_-]*-routing\.json$/u.test(name)
const publicConfig=(rel,name)=>routing(name)||(rel==='config'&&name==='index.ts')

// Reporting labels for already-indexed rows only. These never grant access.
export function indexCategory(rel){
  const name=rel.split('/').at(-1)
  if(specificationPath(rel))return 'SPEC'
  if(referencePath(rel))return 'REFERENCE'
  if(documents.includes(name))return name.slice(0,-3)
  if(dependencies.has(name))return 'DEPENDENCY'
  if(routes.has(name)||routing(name))return 'ROUTE'
  if(asset.test(name)||name.endsWith('.bin'))return 'ASSET'
  if(publicFile(rel,name)||rel==='config/index.ts')return 'CONFIG'
  if(/\.(?:css|scss|less|ttss|wxss)$/i.test(name))return 'STYLE'
  return source.test(name)?'SOURCE':'OTHER'
}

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
  return ordinary(name)&&(source.test(name)||asset.test(name)||documents.includes(name)||adapterFor(id)?.bindFile?.(rel)||
    routes.has(name)||routing(name)||(/\.json$/.test(name)&&(parts.some(p=>/^(routes?|router)$/.test(p))||
      /[.-]routes?\.json$/.test(name)))||
    (/\.bin$/.test(name)&&parts.some(p=>/^(assets?|models?)$/.test(p))))
}
const MiB=1024*1024
// This is a local proof budget only. Neither source selection nor model
// delivery uses it. A binary dependency lock is not a media asset.
const media=rel=>asset.test(rel)||rel.endsWith('.bin')
const html=rel=>/\.html$/i.test(rel)
const limit=(rel,extended=false)=>
  (media(rel)||rel.endsWith('.lockb')?32:extended&&html(rel)?8:2)*MiB
const validPath=rel=>typeof rel==='string'&&Buffer.byteLength(rel)<=400&&
  rel.split('/').length<=21&&rel.split('/').every(safe)
// Registration remains top-level by default. Only already migrated profiles
// can carry an exact, non-recursive adapter image grant. No glob or directory
// prefix is inferred from a single file and no text type can be admitted.
const adapterImage=(id,path)=>validPath(path)&&
  path.split('/').length===2&&path.split('/').every(ordinary)&&asset.test(path)&&
  adapterFor(id)?.importedImages?.target(path)===true
const imageGrant=(profile,path)=>!!profile?.documentIndex&&adapterImage(profile.id,path)
export function inProofScope(profile,path){
  return profile.include.includes(path.split('/')[0])||
    profile.include.includes(path)&&imageGrant(profile,path)
}
export function validInclude(include,profile){
  if(!Array.isArray(include)||!include.length||include.length>48||
    !include.every(n=>typeof n==='string'&&n.length<=100))return false
  const names=new Set(include.map(canonical))
  return names.size===include.length&&include.every(n=>
    safe(n)&&(ordinary(n)||n==='config'||publicFile(n,n))||
    imageGrant(profile,n)&&!names.has(canonical(n.split('/')[0])))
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

async function checkedBytes(path,s,scratch){
  check(s.isFile()&&s.uid===process.getuid()&&s.nlink===1&&await realpath(path)===path)
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const verify=async()=>{
      const st=await f.stat()
      check(st.nlink===1&&stable(s,st)&&stable(s,await lstat(path))&&await realpath(path)===path,'CHANGED')
    }
    await verify()
    // Bound even a growing file to its original size.
    const bytes=scratch??Buffer.alloc(s.size)
    const hash=scratch&&createHash('sha256')
    for(let offset=0;offset<s.size;){
      const {bytesRead}=await f.read(bytes,scratch?0:offset,Math.min(bytes.length,s.size-offset),offset)
      check(bytesRead>0,'CHANGED')
      if(hash)hash.update(bytes.subarray(0,bytesRead))
      offset+=bytesRead
    }
    await verify()
    return hash?hash.digest('hex'):bytes
  }finally{await f.close()}
}

export async function readBound(root,path,hash,expectedIdentity,id,profile){
  check(validPath(path)&&eligible(path,id)&&typeof hash==='string'&&/^[0-9a-f]{64}$/.test(hash))
  const extended=profile?.documentIndex!==undefined
  if(extended)check(profile.root===root&&typeof expectedIdentity==='string'&&profile.identity===expectedIdentity&&
    profile.id===id&&validInclude(profile.include,profile)&&inProofScope(profile,path)&&
    validDocumentIndex(profile)&&!documentRoot(profile,path)&&!indexedDocument(profile,path))
  const parents=[[root,await projectRoot(root,expectedIdentity)]]
  let parent=root
  for(const part of path.split('/').slice(0,-1)){
    parent=join(parent,part)
    parents.push([parent,await directory(parent)])
  }
  const file=join(root,path),s=await lstat(file)
  check(s.size<=limit(path,extended),'LIMIT')
  const bytes=await checkedBytes(file,s)
  check(sha(bytes)===hash,'CHANGED')
  for(const [dir,before] of parents)check(stable(before,await directory(dir)),'CHANGED')
  return bytes
}

export async function projectProof(profile){
  return scanProof(profile,profile.documentIndex!==undefined)
}

// The host compares old and new selectors against the same live bytes during
// an opt-in migration. The wider comparison is never a legacy registration.
export async function migrationProof(prior,next,imports){
  check(next?.documentIndex&&validInclude(next.include,next)&&validDocumentIndex(next)&&
    next.id===prior.id&&next.root===prior.root&&next.identity===prior.identity&&
    validInclude(prior.include,prior)&&prior.include.every(name=>next.include.includes(name)),'SCOPE_LOSS')
  const proof=await scanProof(prior,true,imports)
  if(!proof.files.length){
    check((await readdir(prior.root)).every(name=>name==='.git'),'EMPTY')
    check(await projectDirectory(prior.root)===prior.identity,'CHANGED')
  }
  return proof
}

async function scanProof(profile,extended,imports){
  const {root,id,identity,include,documentIndex}=profile
  check(validDocumentIndex(profile),'INPUT')
  check(typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&validInclude(include,profile),'INPUT')
  check(typeof identity==='string')
  const original=await projectRoot(root,identity)
  const files=[],skipped={linked:0,large:0}
  const exact=include.filter(name=>name.includes('/'))
  const selector=(imports||exact.length)?adapterFor(id)?.importedImages:null
  const selected=new Set()
  // Reuse a single bounded hash buffer across the sequential traversal.
  // Materialization separately reads a file only after verifying its scope.
  const scratch=Buffer.alloc(256*1024)
  let total=0,ordinaryBytes=0,visited=0
  async function walk(rel,leafOnly=false){
    check(++visited<=35000&&validPath(rel),'LIMIT')
    const scoped=documentRoot(profile,rel)
    const path=join(root,rel),s=await lookup(path)
    if(!s)return
    if(s.isSymbolicLink()){skipped.linked++;return}
    if(s.isDirectory()){
      check(!leafOnly)
      check(s.uid===process.getuid()&&await realpath(path)===path)
      if(scoped)check(documentFolder(profile,rel))
      const config=rel.split('/').at(-1)==='config'
      check(config||rel.split('/').every(ordinary))
      const names=await readdir(path),seen=new Set()
      check(names.length<=35000,'LIMIT')
      // A second repository is not a document directory of this project.
      if(scoped)check(!names.some(n=>canonical(n)==='.git'))
      for(const name of names.sort()){
        const child=rel+'/'+name
        if(config ? !publicConfig(rel,name) : name!=='config'&&!ordinary(name)&&!publicFile(child,name))continue
        const key=canonical(name)
        check(!seen.has(key),'COLLISION')
        seen.add(key)
        if(scoped&&!documentFolder(profile,child)&&!indexedDocument(profile,child))continue
        await walk(child)
      }
      check(stable(s,await directory(path)),'CHANGED')
    }else if(scoped?indexedDocument(profile,rel):eligible(rel,id)){
      check(s.isFile())
      if(s.nlink!==1){skipped.linked++;return}
      if(s.size>limit(rel,extended)){skipped.large++;return}
      total+=s.size
      if(!media(rel)&&!html(rel))ordinaryBytes+=s.size
      check(files.length<12000&&ordinaryBytes<=128*MiB&&total<=(extended?256:128)*MiB,'LIMIT')
      if(selector?.source(rel)){
        const bytes=await checkedBytes(path,s)
        for(const ref of await selector.select(rel,bytes)){
          if(adapterImage(id,ref)&&!include.includes(ref.split('/')[0])&&(imports||include.includes(ref))){
            selected.add(ref)
            check(selected.size<=48,'LIMIT')
          }
        }
        files.push({path:rel,hash:sha(bytes)})
      }else files.push({path:rel,hash:await checkedBytes(path,s,scratch)})
    }
  }
  for(const name of include)if(!name.includes('/'))await walk(name)
  // Scan no siblings. A removed import cannot keep pulling an old file into
  // the candidate. A newly imported name needs another owner approval.
  for(const name of exact){
    if(!selected.has(name))continue
    const parent=join(root,name.split('/')[0])
    if(!await lookup(parent))continue
    const before=await directory(parent)
    check(!await lookup(join(parent,'.git')))
    await walk(name,true)
    check(stable(before,await directory(parent)),'CHANGED')
  }
  check(stable(original,await projectRoot(root,identity)),'CHANGED')
  if(imports)for(const ref of selected)imports.add(ref)
  // Keep the prior snapshot format so unchanged registrations retain their ID.
  return {version:proofVersion(profile,files),files,skipped,...(documentIndex?{documentIndex}:{})}
}

// Name classification alone cannot admit a file. The original proof, path
// checks and (for build inputs) content validation are still mandatory.
function supplementName(profile,path){
  return !profile.include.includes(path.split('/')[0])&&
    (dependencies.has(path)||(!profile.documentIndex&&path==='docs/HANDOFF.md')||path==='tsconfig.json'||
      (/^config\/[^/]+$/.test(path)&&routing(path.slice(7))))
}
export function possibleEvidenceName(profile,path){
  return validPath(path)&&(supplementName(profile,path)||adapterFor(profile.id)?.buildFile?.(path)===true)
}

// Optional one-off owner audit, never a registration or a model grant. Exact
// evidence names only. No enumeration of additional directories.
export async function supplementaryEvidence(profile,proof,paths,inspect){
  return extraEvidence(profile,proof,paths,inspect,path=>supplementName(profile,path))
}

// Build inputs are not a new include, writable grant or source of model context.
export async function buildEvidence(profile,proof,paths,inspect){
  const adapter=adapterFor(profile.id)
  return extraEvidence(profile,proof,paths,inspect,path=>adapter?.buildFile?.(path)===true&&
    !proof.files.some(row=>row.path===path),adapter?.validateBuildFile)
}

// Exact owner inputs for an offline composition. These are never added to the
// inventory, model permissions, Git working copy or native/platform staging.
export async function boundLocalImports(profile,proof,entries,options){
  const adapter=adapterFor(profile.id)
  check(adapter?.localImportPath&&adapter.validateLocalImport)
  check(Array.isArray(entries)&&entries.length>=1&&entries.length<=12,'INPUT')
  const seen=new Map(proof.files.map(r=>[canonical(r.path),r.path]))
  const offline=options?.offlineBuild===true
  const offlineSource=path=>offline&&adapter.offlineSourcePath?.(path)===true
  const original=new Map(seen)
  const context=offline?{offlineBuild:true,tableBudget:adapter.tableBudget?.(),provenType(target){
    if(!validPath(target)||!target.endsWith('.ts')||target.endsWith('.d.ts')||
       !inProofScope(profile,target)||original.get(canonical(target))!==target)return false
    const stem=canonical(target.slice(0,-3))
    if(seen.has(stem)||seen.has(stem+'/package.json'))return false
    for(const ext of ['.ts','.d.ts','.tsx','.mts','.cts','.js','.jsx','.mjs','.cjs','.json','.node']){
      if(ext!=='.ts'&&seen.has(stem+ext)||seen.has(stem+'/index'+ext))return false
    }
    return true
  }}:undefined
  const pins=new Map(),groups=new Set()
  for(const row of entries){
    check(row&&Object.getPrototypeOf(row)===Object.prototype&&Object.keys(row).sort().join(',')==='from,path,sha256','INPUT')
    const {path,from,sha256}=row
    check(validPath(path)&&validPath(from)&&inProofScope(profile,path)&&inProofScope(profile,from)&&
      (adapter.localImportPath(path)===true||offlineSource(path))&&seen.get(canonical(from))===from&&!seen.has(canonical(path)))
    check(typeof sha256==='string'&&/^[a-f0-9]{64}$/.test(sha256),'INPUT')
    const group=adapter.localImportGroup?.(path)
    if(group){check(!groups.has(group));groups.add(group)}
    seen.set(canonical(path),path)
    pins.set(path,sha256)
  }
  const inputs=new Map()
  await extraEvidence(profile,proof,[...pins.keys()],rows=>{
    for(const [name,data] of rows)inputs.set(name,data)
  },path=>pins.has(path),async(path,bytes)=>{
    check(sha(bytes)===pins.get(path),'CHANGED')
    if(!adapter.localImportIssue)return adapter.validateLocalImport(path,bytes,entries)
    if(offline){
      const {committedInput}=await import('./git-policy.mjs')
      await committedInput(profile.root,path,bytes)
    }
    const issue=offlineSource(path)?await adapter.offlineSourceIssue(path,bytes,context):
      await adapter.localImportIssue(path,bytes,entries,context)
    // Never put a file path, parser message or config value in the CLI receipt.
    if(issue!==null){
      const known=['PATH','SIZE','DATA_POLICY','TABLE_SYNTAX','TABLE_POLICY','IMPORT_SET','DECODER_POLICY','BINARY_WORKER','SOURCE_POLICY',
        'DATA_ENCODING','DATA_SENSITIVE','DATA_RESERVED','DATA_URL','DATA_URL_QUERY','DATA_PATH','DATA_OPAQUE',
        'DATA_EXECUTABLE','DATA_SYNTAX','DATA_STRUCTURE','DATA_DUPLICATE','DATA_LIMIT','TYPE_SCOPE','TYPE_PATH']
      check(false,issue==='IMPORT_SET'?'LOCAL_IMPORT_SET':known.includes(issue)?'LOCAL_IMPORT_'+issue:'SCOPE')
    }
    return true
  })
  if(context?.tableBudget)check(context.tableBudget.verify(inputs,entries),'LOCAL_IMPORT_DATA_LIMIT')
  return inputs
}

async function extraEvidence(profile,proof,paths,inspect,permits,validate){
  check(Array.isArray(paths)&&paths.length>=1&&paths.length<=12&&new Set(paths).size===paths.length,'INPUT')
  check(paths.every(path=>validPath(path)&&permits(path)),'SCOPE')
  const root=profile.root,original=await projectRoot(root,profile.identity)
  const rows=[],inputs=new Map()
  for(const path of [...paths].sort()){
    const parents=[]
    let parent=root
    for(const part of path.split('/').slice(0,-1)){
      parent=join(parent,part)
      parents.push([parent,await directory(parent)])
    }
    const target=join(root,path),st=await lstat(target)
    check(st.size<=limit(path),'LIMIT')
    const bytes=await checkedBytes(target,st)
    if(validate)check(await validate(path,bytes),'SCOPE')
    const hash=sha(bytes)
    if(inspect)inputs.set(path,bytes)
    for(const [dir,st] of parents)check(stable(st,await directory(dir)),'CHANGED')
    rows.push({path,hash})
  }
  check(stable(original,await projectRoot(root,profile.identity)),'CHANGED')
  const review=inspect?.(inputs)
  return {count:rows.length,version:sha(JSON.stringify({base:proof.version,rows})),...(review?{review}:{})}
}
