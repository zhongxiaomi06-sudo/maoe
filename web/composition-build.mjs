// Local only, by explicit CLI request. Keep both the candidate and the
// source read-only. The sandbox writes only to a disposable staging tree.
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {tmpdir} from 'node:os'
import {chmod,lstat,mkdtemp,realpath,rename,rm} from 'node:fs/promises'
import {directory} from './lab-entry.mjs'
import {materialize,verifyTree} from './project-candidate.mjs'
import {digest,insist} from './studio-delegate.mjs'

const run=promisify(execFile)
const index=fileURLToPath(new URL('../tools/composed_ui.py',import.meta.url))
export async function manifest(path,signal){
  try{
    const {stdout}=await run('/opt/homebrew/bin/python3',['-IB',index,path],{
      cwd:'/',timeout:30000,signal,maxBuffer:4096,env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'}
    })
    const data=JSON.parse(stdout)
    if(data.ok===true&&/^[0-9a-f]{64}$/.test(data.dist)&&Number.isSafeInteger(data.files)&&
      data.files>0&&Number.isSafeInteger(data.bytes)&&data.bytes>0)
      return {dist:data.dist,files:data.files,bytes:data.bytes}
  }catch{signal?.throwIfAborted()}
}

export async function buildPreview({dir,source,candidate,seal,signal,adapter,verify,h5Profile,face,publicPackages=false}){
  signal?.throwIfAborted()
  if(face)insist(h5Profile===undefined&&adapter?.face,'SCOPE')
  const projection=face||candidate
  const inspect=face?adapter.face.manifest:manifest
  if(h5Profile!==undefined)insist(adapter?.h5Profiles?.includes(h5Profile),'SCOPE')
  const mode=h5Profile===undefined?{}:{h5Profile,observationOnly:true}
  insist(!publicPackages||!!face,'SCOPE')
  const scratch=await mkdtemp(join(await realpath(tmpdir()),'maoe-local-'))
  const root=join(scratch,'project')
  let out,keep=false
  try{
    await materialize(root,projection)
    await verify()
    let modulesSource,packages
    if(publicPackages){
      const stage=await mkdtemp(join(scratch,'packages-'))
      packages=await adapter.face.prepare(face,signal,stage)
      await verify()
      if(!packages.ok)return {ok:false,code:'DEPENDENCIES',stage:'PACKAGES',reason:packages.code,progress:packages}
      modulesSource=join(stage,'assembly')
    }
    const result=face?
      await adapter.face.compile({source:modulesSource??adapter.face.source(source),root,signal,routing:face.routing}):
      await adapter.buildH5({source,root,signal,h5Profile})
    const {dependencies,code,dist}=result
    signal?.throwIfAborted()
    await verify()
    if(!result.ok)return {ok:false,code,dependencies,stage:result.stage,reason:result.reason,progress:result.progress,packages,...mode}
    insist(result.h5Profile===h5Profile,'CHANGED')
    insist(code==='OK'&&/^[0-9a-f]{64}$/.test(dependencies)&&
      (dist===join(root,'dist')||(!face&&dist===join(root,'dist/h5')))&&await realpath(dist)===dist&&
      (await lstat(dist)).isDirectory(),'CHANGED')
    // Remove only the adapter's three new directories from source checking.
    // Move them into our own fresh private directory, then verify every byte.
    for(const name of ['node_modules','.maoe-h5','dist']){
      const from=join(root,name)
      insist((await lstat(from)).isDirectory()&&await realpath(from)===from,'CHANGED')
      await rename(from,join(scratch,name))
    }
    await verifyTree(root,projection)
    const built=dist===join(root,'dist')?join(scratch,'dist'):join(scratch,'dist/h5')
    await chmod(built,0o700)
    const data=await inspect(built,signal)
    if(!data)return {ok:false,code:'PREVIEW_INPUT',dependencies,...mode}
    await directory(dir)
    out=await mkdtemp(join(dir,face?'face-':'landing-'))
    const path=join(out,'dist')
    await rename(built,path)
    const observed=await inspect(path,signal)
    signal?.throwIfAborted()
    if(!observed)return {ok:false,code:'PREVIEW_INPUT',dependencies,
      reason:'MANIFEST_UNAVAILABLE',...mode}
    insist(observed.dist===data.dist&&observed.files===data.files&&observed.bytes===data.bytes,'CHANGED')
    await verify()
    signal?.throwIfAborted()
    keep=true
    const evidence=digest(JSON.stringify({seal,candidate:candidate.version,dependencies,dist:data.dist,
      ...(face?{surface:'face',projection:projection.version}:mode)}))
    return {ok:true,code,dependencies,...data,directory:path,evidence,...(packages?{packages}:{}),...mode}
  }finally{
    if(out&&!keep)await rm(out,{recursive:true,force:true})
    await rm(scratch,{recursive:true,force:true})
  }
}
