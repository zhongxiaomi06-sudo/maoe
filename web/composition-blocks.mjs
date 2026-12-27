// Operate on host-bound candidate bytes only. Paths never become filesystem
// lookups. The caller owns order authentication, project identity and receipts.
import {createHash} from 'node:crypto'
import {types} from 'node:util'
import {caps,policy} from './engineering-policy.mjs'
import {localModule} from './project-local-tests.mjs'

const sha=/^[a-f0-9]{64}$/
const lf=Buffer.from('\n')
const limit=2*1024*1024
const utf8=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
const fail=code=>{throw Object.assign(Error(code),{code})}
const check=(ok,code='INPUT')=>{if(!ok)fail(code)}
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')

// Copy data properties, not getters, inherited fields or sparse arrays.
function value(object,key){
  const entry=Object.getOwnPropertyDescriptor(object,key)
  check(entry?.enumerable&&Object.hasOwn(entry,'value'))
  return entry.value
}
function fields(object,required,optional=[]){
  check(object&&typeof object==='object'&&!types.isProxy(object)&&
    [null,Object.prototype].includes(Object.getPrototypeOf(object)))
  const result=Object.create(null)
  for(const key of Reflect.ownKeys(object)){
    check(required.includes(key)||optional.includes(key))
    result[key]=value(object,key)
  }
  check(required.every(key=>Object.hasOwn(result,key)))
  return result
}
function list(array){
  check(!types.isProxy(array)&&Array.isArray(array)&&Object.getPrototypeOf(array)===Array.prototype&&
    array.length>0&&array.length<=caps.paths&&Reflect.ownKeys(array).length===array.length+1)
  return Array.from({length:array.length},(_,i)=>value(array,i))
}

// An LF separates the lines; it is not part of the chosen range. CR is data.
// A final LF ends the last line without creating an extra selectable line.
function range(bytes,first,last){
  check(Number.isSafeInteger(first)&&Number.isSafeInteger(last)&&first>=1&&last>=first&&last<=bytes.length)
  let offset=0,start=0
  for(let line=1;line<=last;line++){
    check(offset<bytes.length)
    if(line===first)start=offset
    const end=bytes.indexOf(10,offset)
    if(line===last)return {start,end:end===-1?bytes.length:end}
    check(end!==-1)
    offset=end+1
  }
}

function original(bytes){
  check(!types.isProxy(bytes)&&Buffer.isBuffer(bytes)&&bytes.length<=limit,'SCOPE')
  const copy=Buffer.from(bytes)
  let text
  try{text=utf8.decode(copy)}catch{fail('SCOPE')}
  check(!text.includes('\0')&&Buffer.from(text).equals(copy),'SCOPE')
  return {bytes:copy,framed:Buffer.concat([lf,copy,...(copy.at(-1)===10?[]:[lf])]),changes:[]}
}
function delivery(getSource,order,source){
  let text
  try{text=getSource(order,source)}catch{fail('SCOPE')}
  check(typeof text==='string'&&text.isWellFormed()&&!text.includes('\0')&&Buffer.byteLength(text)<=caps.file,'SCOPE')
  return Buffer.from(text)
}

// A case-insensitive filesystem must not collapse different path spellings.
// Source names belong to the respective order, never to the candidate root.
function spelling(seen,path,record=true){
  let prefix=''
  for(const part of path.split('/')){
    prefix+=prefix?'/'+part:part
    const key=prefix.normalize('NFKC').toLowerCase()
    check(!seen.has(key)||seen.get(key)===prefix,'SCOPE')
    if(record)seen.set(key,prefix)
  }
}

// TSX is a host only. Check the actual writable path and reuse the pure
// module policy for its TS spelling, without ever loading that spelling.
export function bodyTarget(id,path){
  if(typeof path!=='string')return false
  if(path.endsWith('.tsx'))return localModule(id,path.slice(0,-1))&&policy(id,path).writable
  return /\.m?ts$/.test(path)&&localModule(id,path)
}

function apply(input){
  const {id,files,blocks,getSource}=fields(input,['id','files','blocks','getSource'])
  check(typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&types.isMap(files)&&
    typeof getSource==='function'&&!types.isProxy(getSource))
  const originals=new Map(),sources=new Map(),plans=[]
  const sourceNames=new Map(),targetNames=new Map()
  let count=0
  for(const entry of list(blocks)){
    const block=fields(entry,['order','source','targets','first','last','beforeHash'],['pickFirst','pickLast','fragment'])
    const {order,source,first,last,beforeHash}=block
    check(typeof order==='string'&&sha.test(order)&&typeof beforeHash==='string'&&sha.test(beforeHash))
    check(localModule(id,source),'SCOPE')
    spelling(sourceNames,order+'/'+source)
    check(Object.hasOwn(block,'pickFirst')===Object.hasOwn(block,'pickLast'))
    if(Object.hasOwn(block,'fragment'))check(block.fragment==='body'&&/\.m?ts$/.test(source)&&
      Object.hasOwn(block,'pickFirst')&&Number.isSafeInteger(block.pickFirst)&&block.pickFirst>=2)
    const targets=list(block.targets)
    count+=targets.length
    check(count<=caps.paths&&new Set(targets).size===targets.length)
    let previous
    for(const path of targets){
      check(typeof path==='string'&&path.normalize('NFKC')===path&&
        /\.(?:[cm]?js|m?ts|jsx|tsx)$/.test(path)&&policy(id,path).writable,'SCOPE')
      spelling(targetNames,path)
      if(!originals.has(path))originals.set(path,original(Map.prototype.get.call(files,path)))
      const {bytes,framed,changes}=originals.get(path)
      if(block.fragment)check(bodyTarget(id,path)&&!changes.length,'SCOPE')
      else check(!changes.some(c=>c.block.fragment),'SCOPE')
      const {start,end}=range(bytes,first,last)
      const old=bytes.subarray(start,end)
      check(old.length&&hash(old)===beforeHash&&(!previous||previous.equals(old)),'CHANGED')
      const needle=Buffer.concat([lf,old,lf])
      check(framed.indexOf(needle)===start&&framed.lastIndexOf(needle)===start,'CHANGED')
      check(!changes.some(c=>c.first<=last&&first<=c.last))
      changes.push({start,end,first,last,block})
      previous=old
    }
    plans.push(block)
  }

  // Detect spelling collisions against unselected entries as well, without
  // decoding any of their bodies. Identical target paths across blocks are OK.
  for(const path of Map.prototype.keys.call(files)){
    check(typeof path==='string','SCOPE')
    spelling(targetNames,path,false)
  }

  for(const block of plans){
    const {order,source,pickFirst,pickLast}=block
    const key=order+'/'+source
    if(!sources.has(key))sources.set(key,delivery(getSource,order,source))
    const bytes=sources.get(key)
    if(Object.hasOwn(block,'pickFirst')){
      const {start,end}=range(bytes,pickFirst,pickLast)
      block.after=bytes.subarray(start,end)
    }else{
      block.after=bytes.at(-1)===10?bytes.subarray(0,-1):bytes
    }
    check(block.after.length&&hash(block.after)!==block.beforeHash,'CHANGED')
  }

  const result=new Map()
  for(const [path,{bytes,changes}] of originals){
    let cursor=0
    const pieces=[]
    for(const {start,end,block} of changes.sort((a,b)=>a.start-b.start)){
      pieces.push(bytes.subarray(cursor,start),block.after)
      cursor=end
    }
    pieces.push(bytes.subarray(cursor))
    const next=Buffer.concat(pieces)
    check(next.length<=limit,'SCOPE')
    check(!next.equals(bytes),'CHANGED')
    result.set(path,next)
  }
  return result
}

// Recompute the original byte offsets for one exclusive body block. The old
// lines can never be used as positions in the new module after replacement.
export function extractBody(block,before,after,text){
  const module=Buffer.from(text)
  const src=range(module,block.pickFirst,block.pickLast)
  const dst=range(before,block.first,block.last)
  const end=after.length-(before.length-dst.end)
  check(end>dst.start&&hash(before.subarray(dst.start,dst.end))===block.beforeHash&&
    before.subarray(0,dst.start).equals(after.subarray(0,dst.start))&&
    before.subarray(dst.end).equals(after.subarray(end)),'CHANGED')
  const body=after.subarray(dst.start,end)
  check(body.equals(module.subarray(src.start,src.end)),'CHANGED')
  const wrap=chunk=>Buffer.concat([module.subarray(0,src.start),chunk,module.subarray(src.end)])
  return {old:wrap(before.subarray(dst.start,dst.end)),next:wrap(body),bodyHash:hash(body),
    layout:[text,utf8.decode(before),utf8.decode(after),block.pickFirst,block.pickLast,block.first,block.last]}
}

export function applyBlocks(input){
  try{return apply(input)}
  catch(error){
    // A provider failure must not disclose its message or raw source.
    fail(['INPUT','CHANGED','SCOPE'].includes(error?.code)?error.code:'INPUT')
  }
}
