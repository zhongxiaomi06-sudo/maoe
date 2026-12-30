// Local, versioned handoff for a confirmed baseline. This is not a grant.
// The owner must re-prove both original seals before opening candidate files.
import {constants as C} from 'node:fs'
import {open,lstat} from 'node:fs/promises'
import {join} from 'node:path'
import {directory} from './lab-entry.mjs'
import {safe} from './doc-index.mjs'
import {insist} from './studio-delegate.mjs'

const json=JSON.stringify
const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x)
const plain=x=>x&&Object.getPrototypeOf(x)===Object.prototype
const rel=p=>typeof p==='string'&&Buffer.byteLength(p)<=400&&
  p.split('/').length<=21&&p.split('/').every(safe)
const file='maoe-source-v1.json'
const valid=ok=>insist(ok,'SOURCE_UNPROVEN')
const stamp=s=>[s.dev,s.ino,s.size,s.ctimeMs].join(':')
const checkList=(list,check)=>list===undefined||Array.isArray(list)&&list.length>0&&list.length<=12&&list.every(check)

// Preserve list order and the order of fields inside localImports. The v1 seal
// is computed over these exact fields. Discard confirmation and all other data.
function selection({base,buildInputs,supplement,localImports}){
  valid(hash(base)&&checkList(buildInputs,rel)&&checkList(supplement,rel)&&
    checkList(localImports,r=>plain(r)&&Object.keys(r).sort().join(',')==='from,path,sha256'&&
      rel(r.path)&&rel(r.from)&&hash(r.sha256)))
  return {base,buildInputs,supplement,localImports}
}

async function load(dir,seal){
  try{
    const id=await directory(dir),path=join(dir,file)
    const fd=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
    try{
      const s=await fd.stat()
      valid(s.isFile()&&s.uid===process.getuid()&&s.nlink===1&&(s.mode&0o7777)===0o600&&s.size>0&&s.size<=32768)
      const data=Buffer.alloc(s.size)
      valid((await fd.read(data,0,s.size,0)).bytesRead===s.size)
      const parsed=JSON.parse(data.toString('utf8'))
      valid(plain(parsed)&&plain(parsed.source)&&hash(seal))
      const source=selection(parsed.source)
      valid(data.equals(Buffer.from(json({seal,source})))&&stamp(await lstat(path))===stamp(s)&&
        stamp(await fd.stat())===stamp(s)&&await directory(dir)===id)
      return {source:parsed.source,stamp:stamp(s),id}
    }finally{await fd.close()}
  }catch(e){insist(false,e.code==='ENOENT'?'SOURCE_REQUIRED':'SOURCE_UNPROVEN')}
}

export async function retainSource(dir,seal,input){
  const source=selection(input),data=Buffer.from(json({seal,source}))
  valid(hash(seal)&&data.length<=32768)
  const id=await directory(dir)
  const fd=await open(join(dir,file),C.O_CREAT|C.O_EXCL|C.O_WRONLY|C.O_NOFOLLOW,0o600)
  try{await fd.writeFile(data);await fd.sync()}finally{await fd.close()}
  const state=await load(dir,seal)
  valid(id===state.id&&json(state.source)===json(source))
  return async()=>valid(json(await load(dir,seal))===json(state))
}

export async function retainedPair(saved){
  const snapshot=async()=>Promise.all(['landing','face'].map(side=>load(saved.sourceDir(side),saved[side].seal)))
  const state=await snapshot()
  valid(json(state[0].source)===json(state[1].source))
  return {source:state[0].source,check:async()=>valid(json(await snapshot())===json(state))}
}
