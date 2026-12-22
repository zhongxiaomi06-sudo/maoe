// Local, synthetic repositories and no network, provider or dependency installs.
import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {link,mkdir,mkdtemp,readFile,rm,stat,symlink,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {allowed,inventory,manifest,readSource,snapshot,writeSource} from './project-files.mjs'

const denied = {code:'TOOL_DENIED'}
const sha = text => createHash('sha256').update(text).digest('hex')
const git = (cwd,...args) => execFileSync('/usr/bin/git',[
  '-c','core.hooksPath=/dev/null','-c','commit.gpgsign=false',
  '-c','user.name=Example','-c','user.email=example@example.invalid',...args,
],{cwd,encoding:'utf8',env:{PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1'}})

async function temporary(t) {
  const dir=await mkdtemp(join(tmpdir(),'maoe-case-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  return dir
}
async function setup(t) {
  const dir=await temporary(t)
  const repo=join(dir,'示例项目')
  await mkdir(join(repo,'src'),{recursive:true})
  git(repo,'init','-q')
  const files={
    'src/App.tsx':'export function App(){return <h1>Hello</h1>}\r\n',
    'src/domain.ts':'type Color = { colorToken: string }\nconst block = { colorToken: themes[item.id].color, }\n',
    'README.md':'# 设计文档\n',
    'package.json':'{"scripts":{"prepare":"do-not-run"}}',
    'src/logic.py':'print("example")\n',
    'src/tiers.js':"const tiers = {\n  highAuth: { id:'saint', title:'圣王遗言',\n    text: '故事' }\n}\n",
    'src/style.css':'body {display: grid}',
    'src/info.json':'{"demo":true}\n',
    'index.html':'<!DOCTYPE html>',
    'empty.js':'',
  }
  const skip = {
    '.env.json':'excluded','src/secrets.ts':'excluded','src/env.ts':'excluded',
    'src/private.md':'excluded','src/auth.ts':'excluded','src/key.ts':'excluded',
    'src/config.js':'excluded','src/bundle.min.js':'excluded','src/local.md':'excluded',
    'src/key-material.ts':'-----BEGIN PRIVATE KEY-----\nEXAMPLE\n-----END PRIVATE KEY-----',
    'notes.md':'-----BEGIN RSA PRIVATE KEY-----\nTEST\n-----END RSA PRIVATE KEY-----',
    'src/normal.json':'{"apiKey":"DEMO"}',
    'src/style.ts':'const data = { colorToken: "EXAMPLE" }',
    'src/blocked.js':'const data = { highAuth: "EXAMPLE" }',
    'src/nested.js':"  midAuth: { id:'test', title:'记录',\n  password: 'EXAMPLE' }",
    'src/also-blocked.js':"  lowAuth: { id:'sample', title:'记录', secret: 'EXAMPLE' }",
    'src/contacts.md':'example@example.invalid',
    'src/lg.md':'a'.repeat(160*1024+1),
    'src/not-text.ts':Buffer.from([0xff,0xb1,0x11]),
    'src/binary.ts':Buffer.from([0,1,2,3]),
    'src/media.png':'not permitted',
  }
  for(const [name,value] of Object.entries({...files,...skip}))await writeFile(join(repo,name),value)
  await symlink('../README.md',join(repo,'src/alias.md'))
  git(repo,'add','.')
  git(repo,'commit','-qm','one')
  await writeFile(join(repo,'README.md'),'uncommitted')
  await writeFile(join(repo,'local-edit.ts'),'untracked')
  return {repo,dir,target:join(dir,'workspace'),files}
}

test('project path policy rejects traversal, hidden files, secrets, build artifacts and non-source paths',()=>{
  for(const path of ['../leak.ts','dir/../leak.js','/root/a.md','a//b.ts','a/b/.x.py','a/.git/hooks/a.js',
    '\\tmp\\foo.ts','C:/repo/x.py','src/secretKey.ts','src/config.ts','node_modules/x/index.js',
    'dist/index.js','out/doc.md','package-lock.json','assets/movie.mp4','src/sign.pem','build/app.js',
    'src/demo.ts\0','src/demo.txt\n','a/\u202ex.js','notes/隐私.md','tmp/file.env.json','--arg.txt',null])
    assert.equal(allowed(path),false,path)
  for(const path of ['App.tsx','src/panel.css','js/hello.mjs','docs/讨论 (1).md','web/a.vue',
    'tests/foo.test.ts','src/x.py','index.html','types.d.ts','apps/ui/main.ttss','package.json'])
    assert.equal(allowed(path),true,path)
})

test('exact Git HEAD files only, opaque inventory and a reproducible byte manifest',async t=>{
  const {dir,target,repo,files}=await setup(t)
  const alias=join(dir,'alias')
  await symlink(repo,alias)
  const projects=await inventory([repo,repo,alias,join(repo,'README.md'),dir,join(dir,'unknown')])
  assert.equal(projects.length,1)
  const [p]=projects
  assert.equal(p.name,'示例项目')
  assert.ok(!p.id.includes(p.name))
  assert.equal(p.head,git(repo,'rev-parse','HEAD').trim())
  assert.equal(p.files,Object.keys(files).length)
  const state=git(repo,'status','--porcelain')
  const selected=await snapshot(p,target)
  assert.deepEqual(selected,Object.fromEntries(Object.entries(files).map(([path,text])=>[path,sha(text)])))
  assert.deepEqual(await manifest(target),selected)
  for(const [path,text] of Object.entries(files))assert.equal(await readSource(target,path),text)
  assert.equal((await stat(target)).mode&0o777,0o700)
  assert.equal((await stat(join(target,'src/domain.ts'))).mode&0o777,0o600)
  assert.equal(git(repo,'status','--porcelain'),state)
  await assert.rejects(snapshot(p,target),denied)
  await assert.rejects(snapshot(p,join(repo,'new')),denied)
  await assert.rejects(snapshot({...p,root:alias},join(dir,'alternate')),denied)
  await assert.rejects(writeSource(repo,'README.md','overwrite'),denied)
  await assert.rejects(readSource(repo,'README.md'),denied)
  assert.equal(await readFile(join(repo,'README.md'),'utf8'),'uncommitted')
})

test('stale revisions and withdrawn grants cannot silently select a different commit',async t=>{
  const {repo,target}=await setup(t)
  const [first]=await inventory([repo])
  git(repo,'add','README.md')
  git(repo,'commit','-qm','two')
  await assert.rejects(snapshot(first,target),{code:'CHANGED'})
  const [second]=await inventory([repo])
  assert.equal(second.id,first.id)
  assert.notEqual(second.head,first.head)
  await assert.rejects(snapshot(first,target),{code:'CHANGED'})
  await inventory([])
  await assert.rejects(snapshot(second,target),denied)
})

test('writes preserve exact contents, change only staged files and reject sensitive replacements',async t=>{
  const {repo,target,files}=await setup(t)
  const [project]=await inventory([repo])
  const initial=await snapshot(project,target)
  const text='export const n = 42\n'
  await writeSource(target,'src/App.tsx',text)
  await writeSource(target,'src/new/新页面.ts',text)
  assert.equal(await readSource(target,'src/new/新页面.ts'),text)
  assert.deepEqual(await manifest(target),{...initial,'src/App.tsx':sha(text),'src/new/新页面.ts':sha(text)})
  assert.equal(await readFile(join(repo,'src/App.tsx'),'utf8'),files['src/App.tsx'])
  for(const name of ['../other.md','src/../../outside.ts','src/.env.ts','/tmp/leak.ts','src/key.ts']) {
    await assert.rejects(readSource(target,name),denied)
    await assert.rejects(writeSource(target,name,text),denied)
  }
  for(const secret of ['-----BEGIN PRIVATE KEY-----','password: EXAMPLE','a\0b','x'.repeat(160*1024+1)]) {
    await assert.rejects(writeSource(target,'src/App.tsx',secret),denied)
    assert.equal(await readSource(target,'src/App.tsx'),text)
  }
})

test('staged symlinks, directory aliases, hard links and unknown files all fail closed',async t=>{
  const dir=await temporary(t)
  const outside=join(dir,'outside')
  const target=join(dir,'workspace')
  await mkdir(outside,{mode:0o700})
  await mkdir(target,{mode:0o700})
  const file=join(outside,'doc.md')
  await writeFile(file,'outside')
  for(const [attach,entry,key] of [[symlink,file,'link.md'],[link,file,'link.md'],[symlink,outside,'folder']]) {
    await attach(entry,join(target,key))
    const path=entry===outside?'folder/doc.md':key
    await assert.rejects(readSource(target,path),denied)
    await assert.rejects(writeSource(target,path,'replace'),denied)
    await assert.rejects(manifest(target),denied)
    assert.equal(await readFile(file,'utf8'),'outside')
    await unlink(join(target,key))
  }
  await writeFile(join(target,'.hidden'),'anything')
  await assert.rejects(manifest(target),denied)
})
