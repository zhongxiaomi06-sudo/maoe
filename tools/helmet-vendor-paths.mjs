// Production browser candidate resolution on an already verified in-memory map.
// No loader hooks, native modules, filesystem probing or package code execution.
import {isBuiltin} from 'node:module'

class Refusal extends Error {}
function check(ok,code){if(!ok)throw new Refusal('VENDOR_'+code)}
const extensions=['.js','.mjs','.cjs']
const js=s=>extensions.some(ext=>s.endsWith(ext))
const record=x=>x!==null&&typeof x==='object'&&
  (Object.getPrototypeOf(x)===Object.prototype||Object.getPrototypeOf(x)===null)
function field(obj,k){
  const d=Object.getOwnPropertyDescriptor(obj,k)
  if(!d)return undefined
  check(Object.hasOwn(d,'value')&&d.value!==undefined,'SHAPE')
  return d.value
}
const segment=s=>typeof s==='string'&&s.length<=160&&/^[a-zA-Z0-9_@$-][a-zA-Z0-9_@.$-]*$/.test(s)&&
  !s.endsWith('.')&&!/^(node_modules|__proto__|constructor|prototype|(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?)$/i.test(s)
const clean=s=>typeof s==='string'&&s.length<=480&&s.split('/').every(segment)
const packageName=s=>clean(s)&&s.length<=214&&/^(?:@[a-z0-9][a-z0-9._-]*\/)?[a-z0-9][a-z0-9._-]*$/.test(s)
const plainTarget=s=>s.startsWith('./')?s.slice(2):s
function pkg(packages,name){
  check(packageName(name),'NAME')
  const p=packages.get(name)
  check(record(p),'PACKAGE')
  const manifest=field(p,'manifest'),files=field(p,'files')
  check(record(manifest)&&files instanceof Map&&
    (!Object.hasOwn(manifest,'name')||field(manifest,'name')===name),'SHAPE')
  return {manifest,files}
}
function relative(path,spec){
  const parts=path.split('/')
  parts.pop()
  if(spec.startsWith('./'))spec=spec.slice(2)
  else while(spec.startsWith('../')){
    check(parts.length,'ESCAPE')
    parts.pop()
    spec=spec.slice(3)
  }
  check(clean(spec),'PATH')
  return [...parts,spec].join('/')
}
function lookup(files,path,exact,implicitIndex=false){
  check(clean(path),'PATH')
  if(!js(path)){
    check(!exact&&!path.split('/').at(-1).includes('.'),'FORMAT')
    check(!files.has(path)&&!files.has(path+'/package.json'),'AMBIGUOUS')
    const candidates=extensions.flatMap(ext=>implicitIndex?[path+ext]:[path+ext,path+'/index'+ext])
      .filter(f=>files.has(f))
    check(candidates.length<=1,'AMBIGUOUS')
    check(candidates.length===1,'MISSING')
    path=candidates[0]
  }
  check(clean(path)&&files.has(path),'MISSING')
  const lower=path.toLowerCase()
  for(const k of files.keys()){
    if(k!==path&&k.length===path.length)check(k.toLowerCase()!==lower,'AMBIGUOUS')
  }
  check(typeof files.get(path)==='string','FORMAT')
  return path
}

// Match exact subpaths before patterns. A more specific block cannot fall
// through to a broad match. A condition with no active child may fall through.
function address(entry,key){
  if(!record(entry)||!Object.keys(entry).some(k=>k.startsWith('.'))){
    check(key==='.', 'PRIVATE')
    return [entry]
  }
  const matches=[]
  for(const k of Object.keys(entry)){
    // A legacy identity folder entry can coexist with a modern single-star
    // export. It is never used for lookup or as an implicit wildcard.
    if(k==='.'||k==='./'&&field(entry,k)==='./')continue
    const parts=k.split('*')
    check(k.startsWith('./')&&parts.length<=2&&clean(k.slice(2).replace('*','x')),'EXPORTS')
    if(parts.length===1)continue
    const [prefix,suffix]=parts
    if(!key.startsWith(prefix)||!key.endsWith(suffix)||key.length<=prefix.length+suffix.length)continue
    matches.push({k,prefix,suffix})
  }
  if(Object.hasOwn(entry,key))return [field(entry,key)]
  check(matches.length,'PRIVATE')
  matches.sort((a,b)=>b.prefix.length-a.prefix.length||b.suffix.length-a.suffix.length)
  const {k,prefix,suffix}=matches[0]
  const capture=key.slice(prefix.length,key.length-suffix.length)
  check(clean(capture),'PATH')
  return [field(entry,k),capture]
}
function select(value,active,star,depth=0){
  check(depth<20,'DEPTH')
  check(value!==null,'PRIVATE')
  if(typeof value==='string'){
    check(value.startsWith('./')&&value.split('*').length<=(star?2:1),'TARGET')
    const path=value.slice(2).replace('*',()=>star)
    check(clean(path),'TARGET')
    return path
  }
  // Ordered alternatives (including helper packages). Stop at the first
  // applicable target, even when that target is missing from the archive.
  const array=Array.isArray(value)
  check(array?value.length>0:record(value),'EXPORTS')
  const keys=Object.keys(value)
  check(array||keys.every(k=>/^[a-zA-Z][\w-]*$/.test(k)&&segment(k)),'EXPORTS')
  for(const k of keys){
    if(!array&&!active.has(k))continue
    const target=select(field(value,k),active,star,depth+1)
    if(target!==undefined)return target
  }
}
function exported(entry,suffix,kind){
  const [choice,star]=address(entry,suffix?'./'+suffix:'.')
  const active=new Set(['production','browser',kind,'default'])
  if(kind==='import')active.add('module')
  const path=select(choice,active,star)
  check(path!==undefined,'CONDITION')
  return path
}
function legacy(manifest,kind){
  const browser=field(manifest,'browser')
  const entry=typeof browser==='string'?browser:
    (kind==='import'&&Object.hasOwn(manifest,'module'))?field(manifest,'module'):
    Object.hasOwn(manifest,'main')?field(manifest,'main'):'index'
  check(typeof entry==='string'&&entry.length,'ENTRY')
  return plainTarget(entry)
}
function guardBrowser(manifest,keys){
  const map=field(manifest,'browser')
  if(map===undefined||typeof map==='string')return
  check(record(map),'BROWSER')
  // A file map affecting the selected edge requires a separate browser
  // binding. Never silently substitute a shim or turn false into an empty file.
  for(const k of keys){
    for(const name of [k,'./'+k]){
      check(!Object.hasOwn(map,name),'BROWSER')
      if(js(name))check(!Object.hasOwn(map,name.slice(0,name.lastIndexOf('.'))),'BROWSER')
    }
  }
}
function resolveOne(packages,from,spec,kind){
  check(packages instanceof Map&&typeof spec==='string'&&spec.length>0&&spec.length<=480&&
    (kind==='import'||kind==='require'),'INPUT')
  check(!isBuiltin(spec)&&!spec.startsWith('node:'),'BUILTIN')
  const local=spec.startsWith('./')||spec.startsWith('../')
  if(from!==null){
    check(record(from),'FROM')
    const name=field(from,'name'),{manifest,files}=pkg(packages,name)
    const parent=lookup(files,field(from,'path'),true)
    guardBrowser(manifest,[spec])
    if(local){
      const requested=relative(parent,spec)
      const path=lookup(files,requested,false)
      guardBrowser(manifest,[requested,path])
      return {name,path}
    }
  }
  check(!local&&clean(spec),'PATH')
  const parts=spec.split('/'),name=parts.splice(0,spec.startsWith('@')?2:1).join('/')
  const suffix=parts.join('/'),{manifest,files}=pkg(packages,name)
  const declared=Object.hasOwn(manifest,'exports')
  const requested=declared?exported(field(manifest,'exports'),suffix,kind):suffix||legacy(manifest,kind)
  const path=lookup(files,requested,declared,!declared&&!suffix&&requested==='index')
  guardBrowser(manifest,[requested,path])
  return {name,path}
}
export function resolve(packages,from,spec,kind){
  try{return resolveOne(packages,from,spec,kind)}
  catch(e){throw new Error(e instanceof Refusal?e.message:'VENDOR_SHAPE')}
}
