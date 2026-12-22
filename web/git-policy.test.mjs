import test from 'node:test'
import assert from 'node:assert/strict'
import {appendFile,lstat,mkdir,mkdtemp,readFile,readdir,realpath,rename,rm,symlink,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {createHash} from 'node:crypto'
import {deflateSync} from 'node:zlib'
import {ensureProjectGit} from './git-policy.mjs'
import {createIntake} from './intake.mjs'

const init={initialize:true}
const missing=path=>assert.rejects(lstat(path),{code:'ENOENT'})
async function fixture(t){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-local-git-')))
  t.after(()=>rm(dir,{force:true,recursive:true}))
  const root=join(dir,'project'),git=join(root,'.git')
  await mkdir(root)
  return {dir,root,git}
}

test('read-only inspection cannot create a repository, opt-in creates only a local empty main',async t=>{
  const {dir,root,git}=await fixture(t)
  const template=join(dir,'template')
  await mkdir(template)
  await writeFile(join(template,'copy-me'),'untrusted')
  await writeFile(join(dir,'config'),'invalid global configuration')
  for(const [name,value] of Object.entries({
    GIT_DIR:join(dir,'foreign'),GIT_WORK_TREE:dir,GIT_CONFIG_GLOBAL:join(dir,'config'),
    GIT_TEMPLATE_DIR:template,GIT_CONFIG_COUNT:'1',GIT_CONFIG_KEY_0:'init.defaultBranch',GIT_CONFIG_VALUE_0:'foreign',
  })){
    const original=process.env[name]
    t.after(()=>{if(original===undefined)delete process.env[name];else process.env[name]=original})
    process.env[name]=value
  }
  await writeFile(join(root,'notes'),'unchanged')
  await assert.rejects(ensureProjectGit(root),{code:'GIT_MISSING'})
  await missing(git)
  const first=await ensureProjectGit(root,init),s=await lstat(git)
  assert.deepEqual(first,{created:true,head:null,identity:s.dev+'-'+s.ino})
  assert.equal(await readFile(join(git,'HEAD'),'utf8'),'ref: refs/heads/main\n')
  for(const file of ['copy-me','index','hooks'])await missing(join(git,file))
  await missing(join(dir,'foreign'))
  assert.deepEqual(await ensureProjectGit(root),{...first,created:false})
  assert.deepEqual(await ensureProjectGit(root,init),{...first,created:false})
  assert.deepEqual((await readdir(root)).sort(),['.git','notes'])
  assert.equal(await readFile(join(root,'notes'),'utf8'),'unchanged')
})

// Construct a tiny repository fixture without staging files or invoking git commit.
async function object(git,type,body){
  const data=Buffer.from(type+' '+Buffer.byteLength(body)+'\0'+body)
  const id=createHash('sha1').update(data).digest('hex')
  const dir=join(git,'objects',id.slice(0,2))
  await mkdir(dir,{recursive:true})
  await writeFile(join(dir,id.slice(2)),deflateSync(data))
  return id
}
test('normal branch and detached HEAD resolve to a commit, missing objects and non-commits fail',async t=>{
  const {root,git}=await fixture(t)
  const first=await ensureProjectGit(root,init)
  const tree=await object(git,'tree','')
  const who='Fixture <fixture@example.invalid> 1234567000 +0000\n'
  const head=await object(git,'commit','tree '+tree+'\nauthor '+who+'committer '+who+'\nfixture\n')
  const branch=join(git,'refs/heads/main')
  await writeFile(branch,head+'\n')
  assert.deepEqual(await ensureProjectGit(root,init),{...first,head,created:false})
  await writeFile(join(git,'HEAD'),head+'\n')
  assert.equal((await ensureProjectGit(root)).head,head)
  for(const pointer of ['f'.repeat(40),tree,'ref: refs/heads/missing']){
    await writeFile(join(git,'HEAD'),pointer+'\n')
    await assert.rejects(ensureProjectGit(root,init),{code:'GIT_INVALID'})
    assert.equal(await readFile(join(git,'HEAD'),'utf8'),pointer+'\n')
  }
})

test('rejects parent repositories, symlinks, linked worktrees and damaged metadata without overwriting',async t=>{
  const {root,dir,git}=await fixture(t)
  await ensureProjectGit(root,init)
  const nested=join(root,'child')
  await mkdir(nested)
  await assert.rejects(ensureProjectGit(nested,init),{code:'GIT_NESTED'})
  await missing(join(nested,'.git'))
  const alias=join(dir,'alias')
  await symlink(root,alias)
  await assert.rejects(ensureProjectGit(alias,init),{code:'GIT_INVALID'})
  const cases=[
    path=>mkdir(path),path=>symlink(git,path),path=>writeFile(path,'gitdir: '+git+'\n'),
  ]
  for(const [index,setup] of cases.entries()){
    const other=join(dir,'other-'+index),path=join(other,'.git')
    await mkdir(other)
    await setup(path)
    const before=await lstat(path)
    await assert.rejects(ensureProjectGit(other,init),{code:'GIT_INVALID'})
    assert.equal((await lstat(path)).ctimeMs,before.ctimeMs)
  }
  const branch=join(git,'refs/heads/main')
  await writeFile(branch,'not a commit\n')
  await assert.rejects(ensureProjectGit(root,init),{code:'GIT_INVALID'})
  await rm(branch)
  await mkdir(join(git,'objects/info'),{recursive:true})
  const alternates=join(git,'objects/info/alternates')
  await writeFile(alternates,'../untrusted\n')
  await assert.rejects(ensureProjectGit(root,init),{code:'GIT_INVALID'})
  await rm(alternates)
  await appendFile(join(git,'config'),'\n[core]\nworktree = ../foreign\n')
  await assert.rejects(ensureProjectGit(root,init),{code:'GIT_INVALID'})
})

test('intake checks conflict and file selection before init, only explicit migration and restore repair old records',async t=>{
  const {root,dir,git}=await fixture(t)
  const calls=[]
  const api=createIntake(join(dir,'store'),join(dir,'engine'),async p=>{calls.push(p.id);return 'mock'})
  const config={root,id:'alpha',name:'test',group:'test',rules:'test',origin:'test',focus:'test',
    references:[],include:['src']}
  await mkdir(join(root,'src'))
  await assert.rejects(api.register(config),{code:'EMPTY'})
  await missing(git)
  await writeFile(join(root,'src/file.ts'),'export {}')
  await api.register(config)
  assert.equal((await api.git('alpha')).head,null)
  const other=join(dir,'other')
  await mkdir(other)
  await assert.rejects(api.register({...config,root:other}),{code:'CONFLICT'})
  await missing(join(other,'.git'))
  await rename(git,join(dir,'original'))
  await api.request({action:'open',id:'alpha'})
  assert.equal((await api.update('alpha','check')).changed,false)
  await assert.rejects(api.git('alpha'),{code:'GIT_MISSING'})
  await missing(git)
  assert.deepEqual(calls,['alpha'])
  const result=await api.git('alpha',init)
  assert.equal(result.created,true)
  assert.equal(result.cloud,'mock')
  await api.update('alpha','park')
  await rename(git,join(dir,'second'))
  await assert.rejects(api.git('alpha',init),{code:'PARKED'})
  await missing(git)
  await api.update('alpha','restore')
  assert.equal((await api.git('alpha')).created,false)
  await rename(root,join(dir,'moved'))
  await mkdir(root)
  await assert.rejects(api.git('alpha',init),{code:'CHANGED'})
  await missing(git)
  assert.deepEqual(calls,['alpha','alpha','alpha'])
})
