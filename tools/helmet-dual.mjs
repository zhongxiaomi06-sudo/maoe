// Inventory and proof only. The two previously sealed worker programs are
// reconstructed inside the fixed compiler. No executable bytes leave it.
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import {partition} from './helmet-dual-graph.mjs'

const compiler=fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))
const sha=value=>createHash('sha256').update(value).digest('hex')
const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)
const plain=v=>!!v&&Object.getPrototypeOf(v)===Object.prototype
const exact=(obj,keys)=>plain(obj)&&Object.keys(obj).length===keys.length&&
  keys.every(k=>Object.hasOwn(obj,k))
const pinRows=m=>Object.keys(m).sort().map(k=>[k,m[k]])
function check(ok,code='INPUT'){
  if(!ok)throw Error('DUAL_'+code)
}
function parse(text){
  const v=JSON.parse(text)
  check(exact(v,['entry','mesh','detail','files','sha256','library','history']))
  check(exact(v.history,['mesh','detail','librarySha256'])&&hash(v.history.librarySha256))
  check(plain(v.files)&&plain(v.sha256)&&Object.keys(v.files).length===8&&
    Object.keys(v.sha256).length===8&&plain(v.library)&&Object.keys(v.library).length===5)
  for(const kind of ['mesh','detail']){
    const item=v.history[kind]
    check(exact(item,['entry','sha256','digest','bytes'])&&plain(item.sha256)&&
      typeof item.entry==='string'&&hash(item.digest)&&Number.isSafeInteger(item.bytes)&&
      item.bytes>0&&item.bytes<=16000000&&
      Object.keys(item.sha256).length===(kind==='mesh'?3:6),'HISTORY')
  }
  // Count fields in the raw input before accepting the parsed tree. No nested
  // structures are permitted beyond these envelopes and flat string maps.
  for(const map of [v.files,v.sha256,v.library,v.history.mesh.sha256,v.history.detail.sha256])
    check(Object.values(map).every(x=>typeof x==='string'&&x.isWellFormed()))
  for(const field of ['entry','mesh','detail'])check(typeof v[field]==='string')
  let fields=0
  const expected=7+8+8+5+3+4+4+3+6
  for(const tok of tokenizer(text,{ecmaVersion:'latest'}))
    if(tok.type.label===':')check(++fields<=expected)
  check(fields===expected)
  return v
}

// Permit one common leading directory difference, never a basename search.
function align(group,record,kind){
  const entries=Object.keys(group.files)
  const prefix=entries[0].split('/')[0]+'/'
  const options=['']
  if(kind==='mesh'&&entries.every(k=>k.startsWith(prefix)))options.push(prefix)
  const fits=options.filter(p=>group.entry.slice(p.length)===record.entry&&
    entries.every(name=>Object.hasOwn(record.sha256,name.slice(p.length))&&
      record.sha256[name.slice(p.length)]===group.sha256[name]))
  check(fits.length===1&&entries.length===Object.keys(record.sha256).length,'ALIGN')
  const offset=fits[0].length
  const files=Object.fromEntries(entries.map(name=>[name.slice(offset),group.files[name]]))
  return {workerProof:true,entry:record.entry,files,sha256:record.sha256}
}

function proof(request,record,librarySha256){
  const flags=request.library?['--worker-library-proof']:[]
  const child=spawnSync(process.execPath,['--max-old-space-size=512',compiler,...flags],{
    input:JSON.stringify(request),env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
    encoding:'utf8',timeout:60000,maxBuffer:2048,
  })
  check(!child.error&&child.status===0&&child.stderr==='',
    request.library?'DETAIL_COMPILER':'MESH_COMPILER')
  const result=JSON.parse(child.stdout)
  const keys=['status','executed','accepted','sha256','bytes','count']
  if(request.library)keys.push('librarySha256','libraryModules')
  check(exact(result,keys)&&result.status==='static'&&result.accepted===false&&
    result.executed===false&&result.count===Object.keys(record.sha256).length&&
    result.sha256===record.digest&&result.bytes===record.bytes,'OUTPUT')
  if(request.library)
    check(result.librarySha256===librarySha256&&result.libraryModules===3,'LIBRARY')
  return {sha256:result.sha256,bytes:result.bytes,count:result.count}
}

async function main(){
  check(process.argv.length===3&&process.argv[2]==='--scene-workers-proof')
  const parts=[]
  let size=0
  for await(const part of process.stdin){
    size+=part.length
    check(size<=8000000,'LIMIT')
    parts.push(part)
  }
  const original=Buffer.concat(parts)
  const text=new TextDecoder('utf8',{fatal:true}).decode(original)
  check(Buffer.from(text).equals(original))
  const {history,library,...sources}=parse(text)
  const tree=partition(sources)
  const a=align(tree.mesh,history.mesh,'mesh')
  const b=align(tree.detail,history.detail,'detail')
  const lib=sha(JSON.stringify(pinRows(library).map(([k,v])=>[k,sha(v)])))
  check(lib===history.librarySha256,'LIBRARY')
  const mesh=proof(a,history.mesh)
  const detail=proof({...b,library},history.detail,lib)
  const host=Object.keys(tree.host.files).length
  check(host===3&&mesh.count===3&&detail.count===6,'SCOPE')
  const binding=sha(JSON.stringify(['scene-workers',1,sources.entry,sources.mesh,sources.detail,
    pinRows(sources.sha256),history.mesh.entry,history.detail.entry,lib,mesh,detail]))
  return {status:'static',binding,host,mesh,detail,librarySha256:lib,shared:2,files:8,
    compiledHost:false,executed:false,accepted:false}
}

try{process.stdout.write(JSON.stringify(await main())+'\n')}
catch(e){
  const code=/^DUAL_[A-Z_]{1,40}$/.test(e?.message)?e.message:'DUAL_INPUT'
  process.stdout.write(JSON.stringify({code})+'\n')
  process.exitCode=2
}
