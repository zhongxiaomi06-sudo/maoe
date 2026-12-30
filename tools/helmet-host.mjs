// One proof binds an unchanged pair of Worker outputs to the separate scene
// bundle. The historical worker verifier still has no host mode or output pipe.
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import {prepareHost} from './helmet-host-dispatch.mjs'
import {checkHostProfile,hostMembers} from './helmet-host-profile.mjs'

const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const pin=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s)
const check=(ok,code)=>{if(!ok)throw Error('HOST_'+code)}
const dual=fileURLToPath(new URL('./helmet-dual.mjs',import.meta.url))

// 15 free globals in the source. The two new URL sites disappear on binding.
const names=(
  'Math Float32Array Map Infinity NaN Promise Set Uint32Array Worker '+
  'Uint8Array Int32Array Array navigator performance'
).split(' ')

function rebuild(request,binding,librarySha256){
  const child=spawnSync(process.execPath,['--max-old-space-size=512',dual,'--scene-workers-proof'],{
    input:JSON.stringify(request),encoding:'utf8',timeout:150000,maxBuffer:2048,
    env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
  })
  check(!child.error&&child.status===0&&child.stderr==='','WORKERS')
  const previous=JSON.parse(child.stdout)
  check(previous.status==='static'&&previous.compiledHost===false&&previous.executed===false&&
    previous.accepted===false&&previous.binding===binding&&previous.librarySha256===librarySha256&&
    previous.host===3&&previous.files===8&&previous.shared===2,'HISTORY')
  const workers={}
  for(const key of ['mesh','detail']){
    const rec=previous[key]
    check(pin(rec.sha256)&&rec.sha256===request.history[key].digest&&
      rec.count===(key==='mesh'?3:6)&&rec.bytes===request.history[key].bytes,'OUTPUT')
    workers[key]=rec.sha256
  }
  check(workers.mesh!==workers.detail,'OUTPUT')
  return Object.freeze(workers)
}

export function hostProof(request,text,librarySource,compile){
  check(request&&Object.getPrototypeOf(request)===Object.prototype&&
    Object.keys(request).sort().join(',')==='binding,detail,entry,files,history,library,mesh,sha256'&&
    pin(request.binding),'INPUT')
  // 48 fields in the old fixed request plus its binding. The old verifier
  // rechecks the exact structure. Counting before transport catches duplicates.
  let fields=0
  for(const token of tokenizer(text,{ecmaVersion:'latest'}))
    if(token.type.label===':')check(++fields<=49,'FIELDS')
  check(fields===49,'FIELDS')
  const {binding:workersBinding,...prior}=request
  const {library,history,...sources}=prior
  const librarySha256=librarySource(library)
  const workers=rebuild(prior,workersBinding,librarySha256)
  const {entry,files,restored,sites}=prepareHost(sources,workers)
  check(restored===true&&sites===2&&entry===sources.entry&&Object.keys(files).length===3,'RESTORE')
  const members=new Set(hostMembers)
  check(members.size===12,'MEMBERS')
  const script=compile({entry,files},library,{
    members,environment:new Set(names),
    inspect:(esm,root)=>checkHostProfile(esm,root,workers),
  })
  const hostSha256=sha(script),bytes=Buffer.byteLength(script)
  const binding=sha(JSON.stringify(['scene-host',1,workersBinding,librarySha256,
    workers.mesh,workers.detail,hostMembers,hostSha256,bytes]))
  return {status:'static',binding,hostSha256,bytes,workersBinding,librarySha256,sites,
    files:8,host:3,restored,compiledHost:true,executed:false,accepted:false}
}
