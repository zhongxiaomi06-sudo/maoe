// Host-only assembly. No checkout hooks, project-provided build scripts,
// installation, credential files or user-selected output directories.
import {createHash} from 'node:crypto'
import {mkdir,writeFile,lstat,readdir,realpath,open} from 'node:fs/promises'
import {constants as C} from 'node:fs'
import {dirname,join} from 'node:path'
import {inProofScope,readBound} from './project-proof.mjs'
import {directory} from './lab-entry.mjs'
import {clean,allowed} from './project-files.mjs'
import {adapterFor} from './adapter-registry.mjs'
import {policy} from './engineering-policy.mjs'
import {documentRoot,indexedDocument} from './doc-index.mjs'

const hash=data=>createHash('sha256').update(data).digest('hex')
const requireOk=(ok,code='CHANGED')=>{if(!ok)throw Object.assign(Error(code),{code})}
export const incomplete=proof=>Object.values(proof.skipped).some(n=>n!==0)

export async function assemble(profile,proof,overlay={},signal,references={}){
  const files=new Map(),names=new Map(),documents=new Map()
  const add=(path,data)=>{
    requireOk(path.split('/').every(part=>part&&!part.startsWith('.')&&!/[\\\0]/.test(part)),'SCOPE')
    // Prevent case and Unicode aliases even when testing on a case-sensitive host.
    let name=''
    for(const part of path.split('/')){
      name+=name?'/'+part:part
      const canonical=name.normalize().toLowerCase()
      requireOk(!names.has(canonical)||names.get(canonical)===name,'SCOPE')
      names.set(canonical,name)
      requireOk(name===path||!files.has(name),'SCOPE')
    }
    files.set(path,data)
  }
  for(const {path,hash} of proof.files){
    signal?.throwIfAborted()
    requireOk(inProofScope(profile,path),'SCOPE')
    if(indexedDocument(profile,path)){
      requireOk(!documents.has(path),'SCOPE')
      documents.set(path,hash)
      continue
    }
    requireOk(!documentRoot(profile,path),'SCOPE')
    add(path,await readBound(profile.root,path,hash,profile.identity,profile.id,profile))
  }
  for(const [path,text] of Object.entries(references)){
    requireOk(profile.include.includes(path.split('/')[0])&&policy(profile.id,path,profile).external&&clean(text),'SCOPE')
    // Omitting a read-only input from the delivery must not hide a changed
    // checkpoint or let an absent file masquerade as approved context.
    if(indexedDocument(profile,path)){
      requireOk(documents.has(path),'SCOPE')
      requireOk(documents.get(path)===hash(text))
      continue
    }
    if(files.has(path))requireOk(files.get(path).equals(Buffer.from(text)))
    else add(path,Buffer.from(text))
  }
  for(const [path,text] of Object.entries(overlay)){
    requireOk(profile.include.includes(path.split('/')[0])&&policy(profile.id,path,profile).writable&&clean(text),'SCOPE')
    add(path,Buffer.from(text))
  }
  return finalizeCandidate(profile,proof,files,signal)
}

// A bound image may have lost its last importer after an overlay or a block
// replacement. Narrow the existing map only, never resolve additional paths.
export async function finalizeCandidate(profile,proof,files,signal){
  const selector=adapterFor(profile.id)?.importedImages
  if(selector){
    const stale=new Set(profile.include.filter(path=>files.has(path)&&selector.target(path)))
    for(const [path,bytes] of files){
      if(!stale.size)break
      signal?.throwIfAborted()
      if(selector.source(path))for(const ref of await selector.select(path,bytes))stale.delete(ref)
    }
    for(const path of stale)files.delete(path)
  }
  const manifest=[...files.keys()].sort().map(path=>({path,hash:hash(files.get(path))}))
  const version=hash(JSON.stringify({base:proof.version,manifest}))
  return {version,files,manifest}
}

export async function materialize(root,candidate){
  await mkdir(root,{mode:0o700})
  const identity=await directory(root)
  for(const [path,data] of candidate.files){
    const target=join(root,path)
    await mkdir(dirname(target),{recursive:true,mode:0o700})
    requireOk(await realpath(dirname(target))===dirname(target)&&await directory(root)===identity)
    await writeFile(target,data,{mode:0o600,flag:'wx'})
  }
  await verifyTree(root,candidate)
}

// Additional files in a release invalidate it too. During a platform check the
// adapter may create its private binding in a disposable directory only.
export async function verifyTree(root,candidate){
  const identity=await directory(root)
  const expected=new Map(candidate.files),dirs=new Set()
  for(const name of expected.keys()){
    for(let p=dirname(name);p!=='.';p=dirname(p))dirs.add(p)
  }
  async function walk(parent){
    const base=join(root,parent)
    requireOk(await realpath(base)===base)
    for(const entry of await readdir(base,{withFileTypes:true})){
      const name=join(parent,entry.name)
      if(entry.isDirectory()){
        requireOk(dirs.delete(name))
        await walk(name)
      }else{
        const path=join(root,name)
        requireOk(entry.isFile()&&expected.has(name)&&await realpath(path)===path)
        const fd=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
        try{
          const st=await fd.stat(),data=expected.get(name)
          requireOk(st.isFile()&&st.uid===process.getuid()&&st.nlink===1&&st.size===data.length)
          requireOk((await fd.readFile()).equals(data))
          const end=await lstat(path)
          requireOk(end.dev===st.dev&&end.ino===st.ino&&end.ctimeMs===st.ctimeMs)
        }finally{await fd.close()}
        expected.delete(name)
      }
    }
  }
  await walk('')
  requireOk(!expected.size&&!dirs.size&&await directory(root)===identity)
}

export async function inspectCandidate(profile,proof,candidate,offlineImports){
  const service=adapterFor(profile.id)
  const total=candidate.files.size
  const partial=incomplete(proof)
  // Only a local, already-bound composition supplies import pins. Native
  // acceptance and platform checks always inspect the unassisted candidate.
  const offline=offlineImports?{imports:new Map(offlineImports.map(r=>[r.path,r.sha256])),
    indexed:new Map(proof.files.map(r=>[r.path,r.hash]))}:undefined
  const platform=service?await service.inspect({files:candidate.files,offline}):null
  return {base:proof.version,candidate:candidate.version,count:total,partial,
    adapter:service?.id??null,structure:platform?{ok:platform.ok===true,report:platform.report,
      ...(platform.ok===true&&[platform.assets,platform.external,platform.mapped].every(Number.isSafeInteger)
        ?{assets:{local:platform.assets,external:platform.external,mapped:platform.mapped}}:{}),
      ...(platform.ok!==true&&typeof platform.code==='string'&&/^[A-Z_]{2,42}$/.test(platform.code)
        ?{code:platform.code}:{})}:null}
}

// Recognize only self-contained, explicitly tested modules and single-page
// static projects. Frameworks and native platforms need their own build proof.
export function standalone(candidate,spec,semantic){
  const targets=new Set([...spec.files,...spec.context])
  for(const name of candidate.files.keys()){
    if(name.endsWith('.test.mjs')&&spec.tests.includes(name))continue
    if(name.endsWith('.md'))continue
    if(/\.(?:html|css)$/.test(name)&&!spec.ui)return false
    if(!allowed(name)||!targets.has(name))return false
    if(/\.(ts|mts)$/.test(name)){if(!semantic?.emitted)return false}
    else if(/\.(html|css)$/.test(name)){if(!spec.ui)return false}
    else if(!/\.(js|cjs|mjs|json)$/.test(name)||/(^|\/)package\.json$/i.test(name))return false
  }
  return true
}
