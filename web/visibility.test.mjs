import test from 'node:test'
import assert from 'node:assert/strict'
import {appendFile,link,lstat,mkdir,mkdtemp,readFile,readdir,realpath,rename,rm,symlink,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {ensureProjectGit} from './git-policy.mjs'
import {cloudProject} from './cloud-git.mjs'
import {projectLock,namedLock} from './project-lock.mjs'
import {visibility} from './visibility.mjs'

const id='alpha',full='fixture-owner/alpha',user={login:'fixture-owner',id:123}
const save=(path,obj)=>writeFile(path,JSON.stringify(obj),{mode:0o600})
const missing=path=>assert.rejects(lstat(path),{code:'ENOENT'})
async function fixture(t){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-visibility-')))
  t.after(()=>rm(owner,{recursive:true,force:true}))
  const base=join(owner,'.maoe-independent'),intake=join(base,'intake'),projects=join(intake,'projects')
  const pins=join(base,'git-remotes'),pin=join(pins,id+'.json'),profile=join(projects,id,'project.json')
  const slot=join(owner,'.maoe-labs',id,'home','.maoe-independent','engineering')
  const controller=join(owner,'controller'),root=join(owner,'work'),config=join(root,'.git','config')
  for(const path of [controller,root,slot,join(projects,id),join(projects,'maoe')])
    await mkdir(path,{recursive:true,mode:0o700})
  async function project(key,path){
    const s=await lstat(path)
    const p={id:key,root:path,identity:s.dev+'-'+s.ino,version:'a'.repeat(64),parked:false}
    await save(join(projects,key,'project.json'),p)
    return p
  }
  await project('maoe',controller)
  const p=await project(id,root)
  const local=await ensureProjectGit(root,{initialize:true})
  await appendFile(config,'\n[remote "origin"]\nurl = git@github.com:'+full+'.git\n')
  const repo={owner:user,id:456,full_name:full,permissions:{push:true},archived:false,disabled:false,
    private:false,visibility:'public'}
  const calls=[]
  const transport={
    async who(){calls.push('who');return {...user}},
    async read(name){assert.equal(name,full);calls.push('read');return {...repo}},
    async probe(name){assert.equal(name,full);calls.push('probe')},
    async create(){assert.fail('must never provision')}
  }
  const run=(request)=>visibility(request,{owner,controller,transport})
  const preview=()=>run({id,action:'preview'})
  const confirm=approval=>run({id,action:'confirm-private',approval})
  const makePrivate=()=>Object.assign(repo,{visibility:'private',private:true})
  await cloudProject(p,local,{owner,transport,initialize:true})
  calls.length=0
  const before=await readFile(pin)
  const backup=approval=>join(pins,'.visibility-'+id+'-'+approval+'.before')
  return {owner,controller,base,intake,pins,pin,slot,profile,config,p,local,repo,transport,calls,before,
    preview,confirm,makePrivate,backup,run}
}

test('preview binds the same public repository before or after the owner changes it, confirmation updates only the pin',async t=>{
  const f=await fixture(t)
  const {p,profile,pin,slot,intake,base,owner,local,transport,config,before}=f
  const oldConfig=await readFile(config),oldProject=await readFile(profile)
  const first=await f.preview()
  assert.equal(first.status,'preview')
  assert.equal(first.observed,'public')
  assert.equal(first.full,full)
  assert.equal(first.repository,456)
  assert.match(first.approval,/^[a-f0-9]{64}$/)
  await missing(join(intake,'.lock-'+id))
  await missing(join(slot,'.lock-engineering'))
  await missing(join(base,'project-locks'))
  await assert.rejects(f.confirm(first.approval),{code:'NOT_PRIVATE'})
  await missing(f.backup(first.approval))
  assert.deepEqual(await readFile(pin),before)
  f.makePrivate()
  await assert.rejects(cloudProject(p,local,{owner,transport}),{code:'CLOUD_MISMATCH'})
  const again=await f.preview()
  assert.equal(again.approval,first.approval)
  assert.equal(again.observed,'private')
  const result=await f.confirm(first.approval)
  assert.equal(result.status,'updated')
  assert.equal(result.remoteChanged,false)
  assert.equal(result.observed,'private')
  assert.equal(JSON.stringify(result).includes(owner),false)
  const backup=f.backup(first.approval)
  assert.deepEqual(await readFile(backup),before)
  assert.deepEqual(JSON.parse(await readFile(pin)),{...JSON.parse(before),private:true})
  for(const path of [pin,backup])assert.equal((await lstat(path)).mode&0o777,0o600)
  assert.equal((await cloudProject(p,local,{owner,transport})).verified,true)
  const done=await f.preview()
  assert.equal(done.status,'already-private')
  assert.equal(done.approval,undefined)
  await assert.rejects(f.confirm(first.approval))
  Object.assign(f.repo,{private:false,visibility:'public'})
  await assert.rejects(f.preview(),{code:'CLOUD_MISMATCH'})
  assert.deepEqual(await readFile(config),oldConfig)
  assert.deepEqual(await readFile(profile),oldProject)
  assert.deepEqual(await readFile(backup),before)
  await missing(join(p.root,'.git','index'))
})

test('fail closed on identity, visibility, access, origin or registration drift, even during a probe',async t=>{
  const f=await fixture(t)
  const {repo,transport,p,profile,pin,config,before}=f
  const {approval}=await f.preview()
  f.makePrivate()
  const {who,probe}=transport
  const original={...repo}
  for(const changed of [{id:999},{owner:{id:666}},{full_name:full+'-moved'},
    {permissions:{push:false}},{archived:true},{disabled:true},{visibility:'internal'},{visibility:undefined},
    {private:false}]){
    Object.assign(repo,changed)
    await assert.rejects(f.confirm(approval),{code:'CLOUD_MISMATCH'})
    Object.assign(repo,original)
  }
  transport.who=async()=>({...user,id:999})
  await assert.rejects(f.confirm(approval),{code:'CLOUD_AUTH'})
  transport.who=who
  transport.probe=async()=>{throw Object.assign(Error(),{code:'CLOUD_UNREACHABLE'})}
  await assert.rejects(f.confirm(approval),{code:'CLOUD_UNREACHABLE'})
  transport.probe=async()=>{repo.id=333}
  await assert.rejects(f.confirm(approval),{code:'CLOUD_MISMATCH'})
  Object.assign(repo,original)
  transport.probe=async()=>save(profile,{...p,parked:true})
  await assert.rejects(f.confirm(approval))
  transport.probe=probe
  await assert.rejects(f.preview())
  await save(profile,p)
  await save(profile,{...p,version:'b'.repeat(64)})
  await assert.rejects(f.confirm(approval),{code:'STALE'})
  await save(profile,p)
  await writeFile(config,(await readFile(config,'utf8')).replace(full,full+'-new'))
  await assert.rejects(f.confirm(approval))
  assert.deepEqual(await readFile(pin),before)
  await missing(f.backup(approval))
})

test('no arbitrary target or unchecked confirmation, duplicate, active slot, lock or stale marker',async t=>{
  const f=await fixture(t),{approval}=await f.preview()
  const {base,pin,pins,p,intake,slot,before}=f
  f.makePrivate()
  f.calls.length=0
  for(const req of [{id,action:'preview',root:p.root},{id,action:'confirm-private'}, {id,action:'update',approval},
    {id,action:'confirm-private',approval,repository:123},{id:'../alpha',action:'preview'}])
    await assert.rejects(f.run(req),{code:'INPUT'})
  await assert.rejects(f.confirm('0'.repeat(64)),{code:'STALE'})
  for(const take of [()=>projectLock(base,p.identity),()=>namedLock(intake,id),()=>namedLock(slot,'engineering')]){
    const release=await take()
    try{await assert.rejects(f.confirm(approval),{code:'BUSY'})}finally{await release()}
  }
  const marker=join(slot,'active.json')
  await save(marker,{pid:-1})
  await assert.rejects(f.preview(),{code:'BUSY'})
  await assert.rejects(f.confirm(approval),{code:'BUSY'})
  await rm(marker)
  await save(join(pins,'beta.json'),{...JSON.parse(before),id:'beta'})
  await assert.rejects(f.confirm(approval),{code:'CLOUD_DUPLICATE'})
  assert.deepEqual(f.calls,[])
  assert.deepEqual(await readFile(pin),before)
  await missing(f.backup(approval))
})

test('an interrupted local transition can reuse only the exact private archive and a fresh live check',async t=>{
  const f=await fixture(t),{approval}=await f.preview()
  f.makePrivate()
  const archive=f.backup(approval)
  await writeFile(archive,'damaged',{mode:0o600})
  await assert.rejects(f.confirm(approval))
  assert.equal(await readFile(archive,'utf8'),'damaged')
  assert.deepEqual(await readFile(f.pin),f.before)
  await writeFile(archive,f.before)
  f.calls.length=0
  assert.equal((await f.confirm(approval)).status,'updated')
  assert(f.calls.includes('probe'))
  assert.deepEqual(await readFile(archive),f.before)
  assert.equal((await readdir(f.pins)).filter(name=>name.endsWith('.before')).length,1)
})

test('a replaced pin, unsafe link or swapped Git directory cannot inherit the preview',async t=>{
  const f=await fixture(t),{approval}=await f.preview()
  f.makePrivate()
  const {pin,before,p}=f,other=pin+'.other'
  await rename(pin,other)
  await symlink(other,pin)
  await assert.rejects(f.confirm(approval))
  await rm(pin)
  await link(other,pin)
  await assert.rejects(f.confirm(approval))
  await rm(pin)
  await rename(other,pin)
  await save(pin,{...JSON.parse(before),repository:999})
  await assert.rejects(f.confirm(approval),{code:'STALE'})
  await writeFile(pin,before)
  const git=join(p.root,'.git')
  await rename(git,git+'-old')
  await ensureProjectGit(p.root,{initialize:true})
  await assert.rejects(f.confirm(approval))
  assert.deepEqual(await readFile(pin),before)
})

test('an origin swap during the last metadata response blocks the local write',async t=>{
  const f=await fixture(t),{approval}=await f.preview()
  f.makePrivate()
  const {read}=f.transport
  let reads=0
  f.transport.read=async name=>{
    if(++reads===2)await writeFile(f.config,(await readFile(f.config,'utf8')).replace(full,full+'-other'))
    return read(name)
  }
  await assert.rejects(f.confirm(approval),{code:'CLOUD_MISMATCH'})
  assert.equal(reads,2)
  assert.deepEqual(await readFile(f.pin),f.before)
  await missing(f.backup(approval))
})

test('an intake-only registration supports one concurrent confirmation, leaving no lab or duplicate backup',async t=>{
  const f=await fixture(t)
  const labs=join(f.owner,'.maoe-labs')
  await rm(labs,{recursive:true})
  const {approval}=await f.preview()
  f.makePrivate()
  const results=await Promise.allSettled([f.confirm(approval),f.confirm(approval)])
  assert.equal(results.filter(x=>x.value?.status==='updated').length,1)
  assert.equal(results.filter(x=>['BUSY','STALE'].includes(x.reason?.code)).length,1)
  await missing(labs)
  assert.equal((await readdir(f.pins)).filter(name=>name.endsWith('.before')).length,1)
  assert.deepEqual(await readFile(f.backup(approval)),f.before)
})

test('the CLI refuses a substituted HOME and extra arguments without exposing any input or using the remote',async t=>{
  const f=await fixture(t)
  const {execFile}=await import('node:child_process')
  const {promisify}=await import('node:util')
  const {fileURLToPath}=await import('node:url')
  const cli=fileURLToPath(new URL('../tools/visibility.mjs',import.meta.url))
  for(const [args,code] of [[[id,'--preview'],'SCOPE'],[[id,'--preview','private-data'],'INPUT'],
    [[id,'--confirm-private','not-authorized'],'INPUT'],[[id,'--force'],'INPUT']]){
    await assert.rejects(promisify(execFile)(process.execPath,[cli,...args],{
      env:{PATH:'/usr/bin:/bin',HOME:f.owner},cwd:f.owner,timeout:5000
    }),error=>{
      assert.equal(error.code,2)
      assert.equal(error.stderr,'')
      assert.deepEqual(JSON.parse(error.stdout),{status:'blocked',code})
      return true
    })
  }
  assert.deepEqual(await readFile(f.pin),f.before)
})

test('published but unfinished registration migration protects the exact pin until recovery',async t=>{
  const f=await fixture(t)
  const parent=join(f.base,'registry-migrations'),journal=join(parent,id,'pending')
  // A different project's journal neither blocks nor authorizes this one.
  await mkdir(join(parent,'beta','pending'),{recursive:true,mode:0o700})
  const {approval}=await f.preview()
  f.makePrivate()
  f.calls.length=0
  await mkdir(journal,{recursive:true,mode:0o700})
  await assert.rejects(f.preview(),{code:'RECOVERY_REQUIRED'})
  await assert.rejects(f.confirm(approval),{code:'RECOVERY_REQUIRED'})
  assert.deepEqual(f.calls,[])
  assert.deepEqual(await readFile(f.pin),f.before)
  await missing(f.backup(approval))
  await missing(join(f.intake,'.lock-'+id))
  await rename(journal,join(parent,id,'complete-fixture'))
  assert.equal((await f.confirm(approval)).status,'updated')
})

test('a pending migration observed after the remote probe prevents backup and pin replacement',async t=>{
  const f=await fixture(t)
  const {approval}=await f.preview()
  f.makePrivate()
  const journal=join(f.base,'registry-migrations',id,'pending')
  f.transport.probe=async()=>mkdir(journal,{recursive:true,mode:0o700})
  await assert.rejects(f.confirm(approval),{code:'RECOVERY_REQUIRED'})
  assert.deepEqual(await readFile(f.pin),f.before)
  await missing(f.backup(approval))
})

test('an alias cannot hide this project’s unfinished migration',async t=>{
  const f=await fixture(t)
  const {approval}=await f.preview()
  f.makePrivate()
  f.calls.length=0
  const journalRoot=join(f.base,'registry-migrations')
  await mkdir(join(journalRoot,'other'),{recursive:true,mode:0o700})
  await symlink(join(journalRoot,'other'),join(journalRoot,id))
  await assert.rejects(f.confirm(approval),{code:'SCOPE'})
  assert.deepEqual(f.calls,[])
  assert.deepEqual(await readFile(f.pin),f.before)
  await missing(f.backup(approval))
})
