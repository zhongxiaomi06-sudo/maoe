// Pure host-side path rules. Never read account settings, the file system,
// user dictionaries or the contents of an external reference directory.
import {createHash} from 'node:crypto'
import {types} from 'node:util'

const excluded=/^(?:node_modules|vendor|cache|coverage|target|out|output|generated|build|dist|tmp|venv|__pycache__|logs?|evidence|reports?|fixtures|archives?|backups?|data|uploads?|local|runtime|third_party)$/i
// Shared with model-facing path checks. Keep this predicate pure: indexing
// must not load the user's optional redaction dictionaries or any account.
const sensitive=/(?:^|[^a-z0-9])(?:auth|oauth|passwords?|passwd|tokens?|creds?|credentials?|secrets?|secrets?keys?|private|personal|owner[-_. ]?preferences|accounts?|sessions?|api[-_ ]?keys?|keys?|keychain|memories|cookies?|certs?|certificates?|config|configuration|settings?|env|id_rsa|id_ed25519|lock|lockfile|snapshots?|fixtures?|backups?|dumps?|logs?|local|dist|build|out|target|coverage|vendor|node_modules|generated|min|bundle)(?:[^a-z0-9]|$)|密钥|凭据|密码|隐私|私密|账号|简历|个人信息/i
export function privateSegment(name){
  const normalized=name.normalize('NFKC')
  const words=normalized.replace(/([A-Z]+)([A-Z][a-z])/g,'$1-$2').replace(/([a-z\d])([A-Z])/g,'$1-$2')
  return sensitive.test(normalized)||sensitive.test(words)
}

export const safe=name=>typeof name==='string'&&name.length>0&&name===name.trim()&&name.isWellFormed()&&
  !name.startsWith('.')&&!name.endsWith('.')&&!/[\\/:"\x00-\x1f\x7f]/.test(name)&&Buffer.byteLength(name)<=255
export const ordinary=name=>safe(name)&&!excluded.test(name)&&!privateSegment(name)
export const documents=Object.freeze(['AGENTS.md','DESIGN.md','README.md','HANDOFF.md'])

// A registration's legacy references field contains out-of-project labels.
// Only this separate, versioned policy can name local reference files.
const roots=new Set(['docs','specs','references'])
const standard=new Set(['spec.md','plan.md','tasks.md','research.md','data-model.md','quickstart.md','validation.md'])
const personal=/(?:^|[-_])(?:clients?|customers?|contacts?|confidential|authorization|passphrases?|id_(?:ecdsa|dsa)|totp|identit(?:y|ies)|payroll|medical|resumes?|profiles?|pii|ssn|chats?|invoices?|passports?|signatures?|finance|nda)(?:[-_]|$)|私人|私有|凭证|客户|联系(?:人|方式)|身份[证證]|个人|帐户|账户|口令|令牌|内部|机密|收据|工资|病历|电话|手机号|邮箱|通讯录|合同/i
const label=s=>typeof s==='string'&&s.length<=100&&s===s.normalize('NFKC')&&
  /^[\p{L}\p{N}][\p{L}\p{N}_-]*$/u.test(s)&&Buffer.byteLength(s)<=220&&
  !excluded.test(s)&&!privateSegment(s)&&!personal.test(s.replace(/([a-z0-9])([A-Z])/g,'$1-$2'))

export function specificationPath(path){
  if(typeof path!=='string')return false
  const parts=path.split('/')
  return parts.length===3&&parts[0]==='specs'&&standard.has(parts[2])&&label(parts[1])
}
export function referencePath(path){
  if(typeof path!=='string'||!path.endsWith('.md')||Buffer.byteLength(path)>400)return false
  const parts=path.slice(0,-3).split('/')
  return parts.length>=2&&parts.length<=6&&parts[0]==='references'&&parts.slice(1).every(label)
}
export function validDocumentIndex(profile){
  const {include,documentIndex:policy}=profile
  if(policy===undefined)return true
  if(!Array.isArray(include)||!include.length||
    include.some(n=>typeof n!=='string'||(roots.has(n.normalize('NFKC').toLowerCase())&&!roots.has(n))))return false
  if(!policy||Object.getPrototypeOf(policy)!==Object.prototype||
    Object.keys(policy).sort().join(',')!=='references,version'||policy.version!==1)return false
  const {references}=policy
  if(!Array.isArray(references)||references.length>32||
    (references.length>0&&!include.includes('references')))return false
  const seen=new Map()
  for(const path of references){
    if(!referencePath(path))return false
    let prefix=''
    for(const part of path.split('/')){
      prefix=prefix?prefix+'/'+part:part
      const key=prefix.toLowerCase()
      if(seen.has(key)&&(prefix===path||seen.get(key)!==prefix))return false
      seen.set(key,prefix)
    }
  }
  return true
}

// Neither predicate grants read or write access. Evaluate only after validating
// the profile, and require an exact proof row before reading a selected file.
export function documentRoot(profile,path){
  return profile?.documentIndex!==undefined&&typeof path==='string'&&
    roots.has(path.split('/')[0].normalize('NFKC').toLowerCase())
}
export function documentFolder(profile,path){
  if(!documentRoot(profile,path))return false
  const parts=path.split('/')
  if(!profile.include.includes(parts[0]))return false
  return parts.length===1||parts[0]==='specs'&&parts.length===2&&label(parts[1])||
    parts[0]==='references'&&profile.documentIndex.references.some(f=>f.startsWith(path+'/'))
}
export function indexedDocument(profile,path){
  if(!profile?.documentIndex||typeof path!=='string'||Buffer.byteLength(path)>400)return false
  const parts=path.split('/')
  if(!profile.include.includes(parts[0]))return false
  // On opt-in, existing standard guides also become read-only inputs. Keep
  // these out of both patch bundles and fully assembled project candidates.
  if(!documentRoot(profile,path))return documents.includes(parts.at(-1))&&parts.length<=21&&parts.every(ordinary)
  return path==='docs/HANDOFF.md'||specificationPath(path)||
    referencePath(path)&&profile.documentIndex.references.includes(path)
}

export function sameDocumentIndex(profile,other){
  return validDocumentIndex(profile)&&validDocumentIndex({...profile,documentIndex:other.documentIndex})&&
    JSON.stringify(profile.documentIndex?.references)===JSON.stringify(other.documentIndex?.references)
}

export function proofVersion(profile,files){
  const {id,include,documentIndex}=profile
  if(!validDocumentIndex(profile))throw Object.assign(Error('INPUT'),{code:'INPUT'})
  const data=documentIndex===undefined?{id,include,files}:
    {id,include,documentIndex:{version:1,references:documentIndex.references},files}
  return createHash('sha256').update(JSON.stringify(data)).digest('hex')
}

// The delivery archive contains two trees, its base and its revision. Apply
// this projection to both when creating or independently verifying a bundle.
// Do not evaluate accessors, hide foreign files or mutate the review records.
export function deliveryFiles(profile,files){
  if(profile.documentIndex===undefined)return files
  const check=ok=>{if(!ok)throw Object.assign(Error('SCOPE'),{code:'SCOPE'})}
  check(validDocumentIndex(profile)&&files&&typeof files==='object'&&!types.isProxy(files)&&
    [Object.prototype,null].includes(Object.getPrototypeOf(files)))
  const entries=[]
  for(const name of Reflect.ownKeys(files)){
    const d=Object.getOwnPropertyDescriptor(files,name)
    check(typeof name==='string'&&d.enumerable&&Object.hasOwn(d,'value')&&typeof d.value==='string')
    if(indexedDocument(profile,name))continue
    check(!documentRoot(profile,name)&&!name.toLowerCase().endsWith('.md'))
    entries.push([name,d.value])
  }
  return Object.fromEntries(entries)
}
