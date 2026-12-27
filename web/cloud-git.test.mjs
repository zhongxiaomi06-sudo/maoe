import test from 'node:test'
import assert from 'node:assert/strict'
import {appendFile,lstat,mkdir,mkdtemp,readFile,realpath,rename,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {deflateSync} from 'node:zlib'
import {ensureProjectGit} from './git-policy.mjs'
import {cloudProject,identityError} from './cloud-git.mjs'

const account={login:'fixture-owner',id:123}
const full='fixture-owner/maoe-alpha'
const init={initialize:true}
const missing=path=>assert.rejects(lstat(path),{code:'ENOENT'})
const failure=code=>Object.assign(Error(code),{code})
const repo=(overrides={})=>({id:789,full_name:full,private:true,owner:account,archived:false,
  disabled:false,permissions:{push:true},...overrides})

// All credentials, requests and remote data are replaced. The only process
// that the policy may launch is local Git working on a temporary repository.
async function fixture(t){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-cloud-git-')))
  t.after(()=>rm(owner,{recursive:true,force:true}))
  await mkdir(join(owner,'.maoe-independent'),{mode:0o700})
  const calls=[]
  const transport={
    async who(){calls.push('who');return account},
    async create(name){calls.push('create '+name);return repo({full_name:account.login+'/'+name})},
    async read(name){calls.push('read '+name);return repo({full_name:name})},
    async probe(name){calls.push('probe '+name)},
  }
  async function project(id){
    const root=join(owner,id),git=join(root,'.git')
    await mkdir(root)
    const s=await lstat(root)
    const p={id,root,identity:s.dev+'-'+s.ino,parked:false}
    const local=await ensureProjectGit(root,init)
    const config=join(git,'config'),pin=join(owner,'.maoe-independent','git-remotes',id+'.json')
    const run=(options={})=>cloudProject(p,local,{...options,owner,transport})
    const origin=(url,extra='')=>appendFile(config,'\n[remote "origin"]\nurl = '+url+'\n'+extra)
    return {root,git,p,local,config,pin,run,origin}
  }
  return {calls,transport,project,...await project('alpha')}
}

test('private provisioning verifies the repository, pins the account and Git identity, and reuses the binding',async t=>{
  const {calls,run,p,local,pin,git,config}=await fixture(t)
  const first=await run(init)
  assert.deepEqual(first,{full,repository:789,private:true,created:true,verified:true})
  assert.deepEqual(calls,['who','create maoe-alpha','read '+full,'probe '+full])
  const data=JSON.parse(await readFile(pin,'utf8'))
  assert.equal((await lstat(pin)).mode&0o077,0)
  assert.deepEqual(data,{id:p.id,identity:p.identity,git:local.identity,owner:account.id,
    repository:789,full,private:true})
  assert.match(await readFile(config,'utf8'),/https:\/\/github\.com\/fixture-owner\/maoe-alpha\.git/)
  await missing(join(git,'index'))
  const before=await readFile(config)
  calls.length=0
  assert.deepEqual(await run(),{...first,created:false})
  assert.deepEqual(await run(init),{...first,created:false})
  assert.deepEqual(calls,['who','read '+full,'probe '+full,'who','read '+full,'probe '+full])
  assert.deepEqual(await readFile(config),before)
  assert.deepEqual(await ensureProjectGit(p.root),{...local,created:false})
})

test('only a safe explicit slug is accepted, numeric project identifiers stay out of default remote names',async t=>{
  const {run,calls,project,pin}=await fixture(t)
  for(const slug of ['../alpha','owner/alpha','unsafe.git','name with spaces']){
    await assert.rejects(run({...init,slug}),{code:'CLOUD_REQUIRED'})
  }
  await missing(pin)
  assert.equal(calls.some(c=>c.startsWith('create ')),false)
  const result=await run({...init,slug:'test-alpha'})
  assert.equal(result.full,account.login+'/test-alpha')
  const masked=await project('trial-123456')
  const prior=await readFile(pin)
  // The fixture deliberately uses a single repository id, so a different
  // proposed name cannot make the already pinned repository reusable.
  await assert.rejects(masked.run(init),{code:'CLOUD_DUPLICATE'})
  assert.match(calls.find(c=>c.startsWith('create maoe-')),/^create maoe-[a-f0-9]{12}$/)
  assert.doesNotMatch(calls.join('\n'),/trial-123456/)
  assert.deepEqual(await readFile(pin),prior)
})

test('existing history, a public SSH origin and uncommitted work are preserved without provisioning or publishing',async t=>{
  const {calls,transport,run,origin,git,config,p,local}=await fixture(t)
  transport.read=async()=>repo({private:false})
  await origin('git@github.com:'+full+'.git')
  const before=await readFile(config)
  const who='Fixture <test@example.invalid> 1234567000 +0000\n'
  const object=async(type,body)=>{
    const bytes=Buffer.from(type+' '+Buffer.byteLength(body)+'\0'+body)
    const id=createHash('sha1').update(bytes).digest('hex')
    const path=join(git,'objects',id.slice(0,2))
    await mkdir(path,{recursive:true})
    await writeFile(join(path,id.slice(2)),deflateSync(bytes))
    return id
  }
  const tree=await object('tree','')
  const head=await object('commit','tree '+tree+'\nauthor '+who+'committer '+who+'\nfixture\n')
  await writeFile(join(git,'refs/heads/main'),head+'\n')
  const work=join(p.root,'draft.txt')
  await writeFile(work,'unpublished')
  Object.assign(local,await ensureProjectGit(p.root))
  assert.equal(local.head,head)
  assert.deepEqual(await run(init),{full,repository:789,private:false,created:false,verified:true})
  assert.deepEqual(calls,['who','probe '+full])
  assert.deepEqual(await ensureProjectGit(p.root),local)
  assert.equal(await readFile(work,'utf8'),'unpublished')
  assert.deepEqual(await readFile(config),before)
  await missing(join(git,'index'))
})

test('cannot acquire somebody else’s origin or silently replace an existing project, account or repository',async t=>{
  const {calls,run,transport,config,pin,project}=await fixture(t)
  await run(init)
  const before=await readFile(pin)
  const {who,read}=transport
  transport.who=async()=>({...account,id:234})
  await assert.rejects(run(init),{code:'CLOUD_AUTH'})
  transport.who=who
  for(const changed of [{id:999},{owner:{id:234}},{full_name:full+'-moved'},{private:false},
    {permissions:{push:false}},{archived:true},{disabled:true}]){
    transport.read=async()=>repo(changed)
    await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  }
  transport.read=read
  const second=await project('beta')
  await second.origin('https://github.com/'+full+'.git')
  await assert.rejects(second.run(init),{code:'CLOUD_DUPLICATE'})
  await missing(second.pin)
  const beforeEdit=await readFile(config,'utf8')
  await writeFile(config,beforeEdit.replace(full,full+'-other'))
  await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  await writeFile(config,beforeEdit)
  await assert.rejects(run({...init,slug:'different'}),{code:'CLOUD_MISMATCH'})
  assert.deepEqual(await readFile(pin),before)
  assert.equal(calls.filter(call=>call.startsWith('create ')).length,1)
})

test('rejected, duplicate or nonprivate creation never attaches a repository or falls back to an existing name',async t=>{
  const {transport,calls,run,pin,config}=await fixture(t)
  const before=await readFile(config)
  transport.create=async()=>{throw failure('CLOUD_CREATE')}
  await assert.rejects(run(init),{code:'CLOUD_CREATE'})
  for(const changed of [{private:false},{owner:{id:888}},{full_name:full+'-other'}]){
    transport.create=async()=>repo(changed)
    await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  }
  assert.equal(calls.some(call=>call.startsWith('read ')),false)
  await missing(pin)
  assert.deepEqual(await readFile(config),before)
})

test('a private creation response must identify the very same repository subsequently verified',async t=>{
  const {transport,run,pin,config}=await fixture(t)
  const before=await readFile(config)
  transport.create=async()=>repo({id:876})
  await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  await missing(pin)
  assert.deepEqual(await readFile(config),before)
})

test('two simultaneous registrations cannot both pin one repository',async t=>{
  const a=await fixture(t),b=await a.project('beta')
  await Promise.all([a,b].map(x=>x.origin('https://github.com/'+full+'.git')))
  // Align the two mock replies so the claim must be atomic across project ids.
  // A serialized implementation may only reach the second request later.
  let release,readers=0
  const gate=new Promise(resolve=>{release=resolve})
  a.transport.read=async()=>{
    if(++readers===2)release()
    const timer=setTimeout(release,300)
    await gate
    clearTimeout(timer)
    return repo()
  }
  const results=await Promise.allSettled([a.run(init),b.run(init)])
  assert.equal(results.filter(x=>x.status==='fulfilled').length,1)
  const pins=await Promise.allSettled([lstat(a.pin),lstat(b.pin)])
  assert.equal(pins.filter(x=>x.status==='fulfilled').length,1)
})

test('028 transient identity transport can be rechecked once but an auth failure cannot be retried',async t=>{
  for(const e of [{killed:true},{stderr:'dial tcp: i/o timeout'},{stderr:'server (HTTP 503)'}])
    assert.equal(identityError(e),'CLOUD_UNAVAILABLE')
  for(const e of [{stderr:'Bad credentials (HTTP 401)'},{stderr:'HTTP 403 timeout'},{stderr:'unknown'}])
    assert.equal(identityError(e),'CLOUD_AUTH')
  const {transport,run}=await fixture(t)
  let checks=0
  transport.who=async()=>{if(!checks++)throw failure('CLOUD_UNAVAILABLE');return account}
  assert.equal((await run(init)).verified,true)
  assert.equal(checks,2)
  transport.who=async()=>{checks++;throw failure('CLOUD_AUTH')}
  await assert.rejects(run(init),{code:'CLOUD_AUTH'})
  assert.equal(checks,3)
})
test('repository and reference reads tolerate one transient failure but creation is never retried',async t=>{
  const {calls,transport,run}=await fixture(t)
  const {read,probe}=transport
  let reads=0,probes=0,creates=0
  transport.create=async()=>{creates++;throw failure('CLOUD_UNAVAILABLE')}
  await assert.rejects(run(init),{code:'CLOUD_UNAVAILABLE'})
  assert.equal(creates,1)
  transport.create=async()=>{calls.push('create');return repo()}
  transport.read=async full=>{if(!reads++)throw failure('CLOUD_UNAVAILABLE');return read(full)}
  transport.probe=async full=>{if(!probes++)throw failure('CLOUD_UNREACHABLE');return probe(full)}
  assert.equal((await run(init)).verified,true)
  assert.equal(reads,2)
  assert.equal(probes,2)
  assert.equal(calls.filter(c=>c==='create').length,1)
})

test('offline probe leaves the confirmed pin retryable but never authorizes the project or duplicates creation',async t=>{
  const {calls,transport,run,pin,config}=await fixture(t)
  const before=await readFile(config)
  const {probe,read}=transport
  transport.probe=async()=>{throw failure('CLOUD_UNREACHABLE')}
  await assert.rejects(run(init),{code:'CLOUD_UNREACHABLE'})
  assert.equal(JSON.parse(await readFile(pin,'utf8')).repository,789)
  assert.deepEqual(await readFile(config),before)
  await assert.rejects(run(),{code:'CLOUD_REQUIRED'})
  transport.probe=probe
  assert.equal((await run(init)).created,false)
  transport.read=async()=>{throw failure('CLOUD_UNAVAILABLE')}
  await assert.rejects(run(),{code:'CLOUD_UNAVAILABLE'})
  transport.read=read
  assert.equal((await run()).verified,true)
  assert.deepEqual(calls.filter(c=>c.startsWith('create ')),['create maoe-alpha'])
})

test('unsafe remotes are rejected before transport and cannot overwrite local configuration',async t=>{
  const {calls,run,origin,config,pin}=await fixture(t)
  const base=await readFile(config)
  for(const [url,extra] of [
    ['https://other.invalid/'+full],['https://user@github.com/'+full],['file:///example'],
    ['https://github.com/'+full,'pushurl = https://github.com/'+full+'-other\n'],
    ['https://github.com/'+full,'url = https://github.com/'+full+'-other\n'],
    ['https://github.com/'+full,'[url "https://example.invalid/"]\ninsteadOf = https://github.com/\n'],
  ]){
    await writeFile(config,base)
    await origin(url,extra)
    const before=await readFile(config)
    await assert.rejects(run(init),{code:'CLOUD_ORIGIN'})
    assert.deepEqual(await readFile(config),before)
  }
  assert.deepEqual(calls,[])
  await missing(pin)
  await writeFile(config,base)
  await origin('https://github.com/foreign-owner/project.git')
  await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  assert.deepEqual(calls,['who'])
})

test('a swapped .git or parked project cannot inherit an existing pin',async t=>{
  const {p,git,local,run,calls}=await fixture(t)
  await run(init)
  calls.length=0
  p.parked=true
  await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  p.parked=false
  await rename(git,git+'-retired')
  Object.assign(local,await ensureProjectGit(p.root,init))
  await assert.rejects(run(init),{code:'CLOUD_MISMATCH'})
  assert.deepEqual(calls,[])
})

test('a candidate root may verify its existing origin against the original repository without repinning',async t=>{
  const {remoteOrigin,verifyRecordedGit}=await import('./cloud-git.mjs')
  const {p,run,pin,project,transport,calls}=await fixture(t)
  await run(init)
  const before=await readFile(pin,'utf8'),recorded=JSON.parse(before)
  const candidate=await project('candidate')
  const next={...candidate.p,id:p.id,parked:true}
  const verify=()=>verifyRecordedGit(next,candidate.local,recorded,{transport})
  calls.length=0
  assert.equal(await remoteOrigin(candidate.root),null)
  await assert.rejects(verify(),{code:'CLOUD_MISMATCH'})
  assert.deepEqual(calls,[])
  await candidate.origin('git@github.com:'+full+'.git')
  assert.equal(await remoteOrigin(candidate.root),full)
  assert.deepEqual(await verify(),{full,repository:789,private:true,created:false,verified:true})
  assert.deepEqual(calls,['who','read '+full,'probe '+full])
  for(const changed of [{private:false},{owner:{id:234}},{id:232},{permissions:{push:false}}]){
    transport.read=async()=>repo(changed)
    await assert.rejects(verify(),{code:'CLOUD_MISMATCH'})
  }
  assert.equal(await readFile(pin,'utf8'),before)
  await missing(candidate.pin)
})
