import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {link,lstat,mkdir,mkdtemp,readFile,readdir,realpath,rename,rm,symlink,truncate,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {createIntake,scan} from './intake.mjs'
import {projectProof,projectDirectory,readBound} from './project-proof.mjs'
import {allowed,selectedSource} from './project-files.mjs'
import {policy} from './engineering-policy.mjs'

const sha=data=>createHash('sha256').update(data).digest('hex')
async function fixture(t,include=['src']){
  const temp=await realpath(await mkdtemp(join(tmpdir(),'maoe-proof-')))
  t.after(()=>rm(temp,{recursive:true,force:true}))
  const root=join(temp,'project')
  await mkdir(root)
  const path=file=>join(root,file)
  async function put(file,data='demo'){
    const dest=path(file)
    await mkdir(dirname(dest),{recursive:true})
    await writeFile(dest,data)
    return dest
  }
  const p={id:'example',identity:await projectDirectory(root),root,include,
    group:'test',name:'example',origin:'fixture',rules:'local',focus:'test',references:[]}
  const store=join(temp,'store')
  const api=createIntake(store,join(temp,'engine'))
  return {temp,root,path,p,put,api,store}
}

test('proof and intake share one version including local assets, docs, routes, dependencies and declared public configuration',async t=>{
  const selected=[
    'HANDOFF.md','docs/HANDOFF.md','src/app.config.ts','src/pages/read/read.config.ts',
    'pages/entry/index.config.js','app.config.js','tsconfig.json',
    'server/routes/entry.json','server/index.ts','routes/entry.json','routes/sub/user.ts',
    'config/index.ts','config/card-routing.json','src/other-routing.json',
    'workspace/src/app.config.ts','workspace/src/pages/main/index.config.ts','workspace/config/menu-routing.json',
    'package.json','package-lock.json','pnpm-lock.yaml','yarn.lock','bun.lock','Cargo.lock',
    'assets/image.png','assets/clip.mp4','assets/scene.glb','assets/voice.mp3','assets/font.woff2'
  ]
  const {p,put,root}=await fixture(t,[...new Set(selected.map(name=>name.split('/')[0]))].sort())
  const bytes=Buffer.from([0,255,31,0,65,98,127,193])
  for(const file of selected)await put(file,file.startsWith('assets/')?bytes:'local fixture')
  await put('unregistered/app.config.ts')
  const proof=await projectProof(p)
  assert.deepEqual(proof,await scan(p))
  assert.deepEqual(proof.skipped,{linked:0,large:0})
  assert.deepEqual(proof.files.map(f=>f.path).sort(),[...selected].sort())
  assert.doesNotMatch(JSON.stringify(proof),/local fixture|unregistered|identity/)
  for(const {path,hash} of proof.files){
    const data=await readBound(root,path,hash,p.identity)
    assert(Buffer.isBuffer(data))
    assert.deepEqual(data,path.startsWith('assets/')?bytes:Buffer.from('local fixture'))
  }
  let version=proof.version
  for(const file of ['docs/HANDOFF.md','workspace/src/app.config.ts','config/card-routing.json','pnpm-lock.yaml','assets/image.png']){
    await put(file,Buffer.from([0,1,2,255]))
    const next=await projectProof(p)
    assert.notEqual(next.version,version)
    version=next.version
  }
  await put('unregistered/app.config.ts','drift')
  assert.equal((await projectProof(p)).version,version)
  assert.equal((await readdir(root)).includes('.git'),false)
})

test('adapter metadata is indexed only for the matching project and exact path',async t=>{
  const {p,put,root}=await fixture(t,['feed','src'])
  const target='feed/feed-card.json'
  await put(target)
  await put('src/feed-card.json')
  assert.deepEqual((await projectProof(p)).files,[])
  const id=['card','12345678','ext'].join('_')
  assert.deepEqual((await projectProof({...p,id})).files,[{path:target,hash:sha('demo')}])
  await assert.rejects(readBound(root,target,sha('demo'),p.identity,p.id),{code:'SCOPE'})
  assert.deepEqual(await readBound(root,target,sha('demo'),p.identity,id),Buffer.from('demo'))
})

test('no wildcard grant for configuration, private paths, hidden names or credentials',async t=>{
  const {p,root,put}=await fixture(t,['src','config','server','routes','docs'])
  await put('src/app.config.ts')
  await put('config/web-routing.json')
  const blocked=['src/app.private.config.ts','src/unknown.config.ts','src/config/index.ts',
    'src/config.js','src/pages/main/other.config.ts','src/pages/private/index.config.ts',
    'src/pages/profile/apiKey.config.ts','src/pages/account/account.config.ts',
    'config/secret-routing.json','config/apiKey-routing.json','config/owner.json',
    'config/service.js','config/index.js','config/dev/index.ts','config/.env',
    'src/.git/hook.js','src/.env.ts','src/secretsKey.ts','src/secretkey.ts','src/auth.js','src/api_key.js',
    'server/credentials/index.ts','server/routes/tokens.json','server/secret.ts',
    'routes/sessions.json','routes/.local.json','docs/credentials.png','docs/unrelated.md']
  for(const path of blocked)await put(path)
  const {files}=await projectProof(p)
  assert.deepEqual(files.map(f=>f.path),['src/app.config.ts','config/web-routing.json'])
  for(const path of blocked)await assert.rejects(readBound(root,path,sha('demo')),{code:'SCOPE'})
})

test('one privacy rule protects proof, host assembly and explicit model selection in both directions',async t=>{
  const {p,root,put}=await fixture(t)
  const denied=[
    'src/creds.ts','src/secretkey.ts','src/APISecret.ts','src/ApiKey.ts','src/certificates/client.ts',
    'src/keychain.ts','src/memories/reader.ts','src/owner-preferences/profile.ts',
    'src/ownerPreferences.md','src/dumps/extract.ts','src/账号/avatar.png','src/简历/profile.ts',
    'src/[token].js','src/ＳＥＣＲＥＴ.ts','src/accountStore/cache.ts','src/credentials/HANDOFF.md',
    'src/keychain/package-lock.json','src/private/src/app.config.ts','src/creds/config/card-routing.json'
  ]
  for(const name of denied){
    await put(name,'export default 1')
    assert.equal(allowed(name),false,name)
    assert.deepEqual(policy(p.id,name),{external:false,writable:false,validation:'local'},name)
    await assert.rejects(selectedSource(root,name),{code:'TOOL_DENIED'})
    await assert.rejects(readBound(root,name,sha('export default 1')),{code:'SCOPE'})
  }
  assert.deepEqual((await projectProof(p)).files,[])
  const publicSources=['src/clock.ts','src/block.ts','src/keyframe.ts','src/tokenizer.ts','src/routes.json']
  for(const name of publicSources){
    await put(name)
    assert.equal(policy(p.id,name).writable,true,name)
  }
  assert.deepEqual((await projectProof(p)).files.map(f=>f.path),publicSources.sort())
})

test('only fixed public metadata is fingerprinted locally and remains outside model permissions',async t=>{
  const {p,root,put}=await fixture(t,['src','config'])
  const names=['src/package.json','src/package-lock.json','src/yarn.lock','src/bun.lock','src/pnpm-lock.yaml',
    'src/tsconfig.json','src/app.json','src/app.config.ts','src/pages/demo/index.config.js',
    'config/index.ts','config/card-routing.json']
  for(const name of names){
    await put(name)
    assert.deepEqual(policy(p.id,name),{external:false,writable:false,validation:'local'},name)
  }
  const proof=await projectProof(p)
  assert.deepEqual(proof.files.map(f=>f.path).sort(),names.sort())
  for(const {path,hash} of proof.files)assert.deepEqual(await readBound(root,path,hash),Buffer.from('demo'))
})

test('config registration requires a regular public entry and does not open arbitrary siblings',async t=>{
  const {p,put,api}=await fixture(t,['config'])
  await put('config/private.ts')
  await put('config/service.config.ts')
  await assert.rejects(api.register(p),{code:'INPUT'})
  await put('config/routes-routing.json')
  assert.equal((await api.register(p)).count,1)
  await put('config/index.ts')
  assert.deepEqual((await api.update(p.id,'check')).diff.added,['config/index.ts'])
})

test('empty future target has a proof but a mismatched registration cannot create Git',async t=>{
  const {p,root,put,api}=await fixture(t)
  assert.deepEqual((await projectProof(p)).files,[])
  await put('other/main.mjs')
  assert.deepEqual((await projectProof(p)).files,[])
  await assert.rejects(api.register(p),{code:'EMPTY'})
  assert.deepEqual(await readdir(root),['other'])
  await put('src/maoe.test.mjs')
  assert.deepEqual((await projectProof(p)).files,[{path:'src/maoe.test.mjs',hash:sha('demo')}])
})

test('unchanged older snapshots remain readable, new file classes make old versions stale without overwriting them',async t=>{
  const {p,put,api,store}=await fixture(t)
  await put('src/main.ts','base')
  const legacy=[{path:'src/main.ts',hash:sha('base')}]
  const version=sha(JSON.stringify({id:p.id,include:p.include,files:legacy}))
  assert.equal((await api.register(p)).version,version)
  const snapshot=join(store,'projects',p.id,'versions',version+'.json')
  const original=await readFile(snapshot)
  await put('src/docs/HANDOFF.md','next')
  const drift=await api.update(p.id,'check')
  assert.deepEqual(drift.diff.added,['src/docs/HANDOFF.md'])
  assert.notEqual(drift.version,version)
  assert.equal((await api.request({action:'open',id:p.id})).ready,false)
  assert.equal((await api.update(p.id,'save')).version,drift.version)
  assert.deepEqual(await readFile(snapshot),original)
})

test('same content under different project identities, traversals and case collisions fail closed',async t=>{
  const {p,path,put,root,temp}=await fixture(t)
  const file=await put('src/main.ts')
  const {hash}=((await projectProof(p)).files)[0]
  for(const include of [['src','SRC'],['src/main.ts'],['..'],['.git'],['/tmp'],['src\\child'],['node_modules']]){
    await assert.rejects(projectProof({...p,include}),{code:'INPUT'})
  }
  for(const target of ['/main.ts','../src/main.ts','src//main.ts','src\\main.ts','src/./main.ts','src/../src/main.ts']){
    await assert.rejects(readBound(root,target,hash),{code:'SCOPE'})
  }
  const other=join(temp,'other')
  await rename(root,other)
  await put('src/main.ts')
  assert.notEqual(await projectDirectory(root),p.identity)
  await assert.rejects(projectProof(p),{code:'CHANGED'})
  await assert.rejects(readBound(root,'src/main.ts',hash,p.identity),{code:'CHANGED'})
  await writeFile(file,'modified')
  await assert.rejects(readBound(root,'src/main.ts',hash),{code:'CHANGED'})
  await writeFile(path('src/ｍain.ts'),'ambiguous')
  await assert.rejects(projectProof({...p,identity:await projectDirectory(root)}),{code:'COLLISION'})
})

test('linked entries and large files cannot make a matching version ready or be assembled',async t=>{
  const {p,put,path,root,temp,api}=await fixture(t)
  await put('src/main.ts')
  const {version}=await api.register(p)
  const another=join(temp,'outside.ts')
  await writeFile(another,'demo')
  await link(another,path('src/alias.ts'))
  await symlink(another,path('src/symbolic.ts'))
  await symlink(temp,path('src/outside'))
  await truncate(await put('src/large.ts'),2*1024*1024+1)
  await truncate(await put('src/large.png'),32*1024*1024+1)
  const result=await projectProof(p)
  assert.deepEqual(result.skipped,{linked:3,large:2})
  assert.equal(result.version,version)
  const view=await api.request({action:'open',id:p.id})
  assert.deepEqual(view.skipped,result.skipped)
  assert.equal(view.ready,false)
  assert.equal(view.prompt,'')
  for(const file of ['src/alias.ts','src/symbolic.ts','src/outside/outside.ts']){
    await assert.rejects(readBound(root,file,sha('demo')),{code:'SCOPE'})
  }
  await assert.rejects(readBound(root,'src/large.ts',sha('demo')),{code:'LIMIT'})
  assert.equal((await lstat(another)).nlink,2)
})
