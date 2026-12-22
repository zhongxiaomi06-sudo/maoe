import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {chmod,link,mkdir,mkdtemp,readFile,readdir,realpath,rm,stat,symlink,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {bundleProject,verifyBundle} from './engineering-bundle.mjs'

const hash = value => createHash('sha256').update(value).digest('hex')
const approval = 'a'.repeat(64)
const base = {'src/code.js':'export const n = 1\r\n','index.html':'<p>Test</p>\n'}
const files = {...base,'src/code.js':'export const n = 2\r\n','src/文字 (2).js':'','note.md':'hello'}

async function example(t) {
  const home = await realpath(await mkdtemp(join(tmpdir(),'maoe-bundle-test-')))
  t.after(() => rm(home,{recursive:true,force:true}))
  const dir = join(home,'proof')
  await mkdir(dir,{mode:0o700})
  const invoke = (cwd,tool,...args) => execFileSync('/usr/bin/'+tool,args,{
    cwd,env:{PATH:'/usr/bin:/bin',HOME:home,GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_CEILING_DIRECTORIES:home,LANG:'C'},stdio:['ignore','pipe','pipe'],
  })
  return {home,dir,invoke,spec:{dir,base,files,head:'b'.repeat(40),approval}}
}

test('合成提交、独立 ZIP 和基线补丁可由原生工具交叉检查',async t => {
  const {spec,home,dir,invoke} = await example(t)
  const receipt = await bundleProject(spec)
  const repo = join(dir,receipt.repository)
  const git = (...args) => invoke(repo,'git',...args).toString().trim()
  assert.equal(git('rev-parse','HEAD'),receipt.commit)
  assert.equal(git('rev-parse','HEAD^'),receipt.baseline)
  assert.equal(git('rev-list','--count','HEAD'),'2')
  assert.equal(git('remote'),'')
  assert.equal(git('status','--porcelain'),'')
  assert.ok(!git('config','--local','--list').includes(home))
  assert.deepEqual(receipt.changed,['note.md','src/code.js','src/文字 (2).js'])
  const diff = invoke(repo,'git','diff','--binary','--full-index','--no-renames','HEAD^','HEAD')
  assert.equal(hash(diff),receipt.patch.sha256)
  const before = join(home,'before')
  await mkdir(join(before,'src'),{recursive:true})
  for (const [name,text] of Object.entries(base)) await writeFile(join(before,name),text)
  invoke(before,'git','apply','--check',join(dir,receipt.patch.path))
  invoke(before,'git','apply',join(dir,receipt.patch.path))
  for (const [name,text] of Object.entries(files)) {
    assert.ok((await readFile(join(before,name))).equals(Buffer.from(text)))
    assert.ok((await readFile(join(repo,name))).equals(Buffer.from(text)))
  }
  for (const item of [receipt.zip,receipt.patch,receipt.manifest]) {
    const path = join(dir,item.path)
    const bytes = await readFile(path)
    assert.equal(bytes.length,item.bytes)
    assert.equal(hash(bytes),item.sha256)
    assert.equal((await stat(path)).mode & 0o777,0o600)
  }
  invoke(dir,'unzip','-tqq',receipt.zip.path)
  assert.ok(invoke(dir,'unzip','-p',receipt.zip.path,'src/code.js').equals(Buffer.from(files['src/code.js'])))
  assert.ok(!invoke(dir,'unzip','-Z1',receipt.zip.path).includes('.git/'))
  const manifest = JSON.parse(await readFile(join(dir,receipt.manifest.path),'utf8'))
  assert.equal(manifest.files.length,Object.keys(files).length)
  assert.ok(manifest.files.every(file => file.sha256 === hash(files[file.path])))
  assert.deepEqual(await verifyBundle(spec),receipt)
})

test('空基线和无 HEAD 有确定的两个提交，外部 Git 环境不参与',async t => {
  const a = await example(t), b = await example(t)
  const custom = join(a.home,'external')
  await mkdir(custom)
  const outer = {HOME:a.home,GIT_DIR:custom,GIT_WORK_TREE:a.home,GIT_CONFIG_GLOBAL:join(a.home,'external.cfg'),
    GIT_AUTHOR_NAME:'External',GIT_TEMPLATE_DIR:custom,GIT_OBJECT_DIRECTORY:custom,GIT_EXTERNAL_DIFF:'false'}
  await writeFile(outer.GIT_CONFIG_GLOBAL,'[invalid\n')
  const saved = {...process.env}
  let first
  try {
    Object.assign(process.env,outer)
    first = await bundleProject({...a.spec,base:{},head:null})
  } finally {
    for (const name of Object.keys(outer)) {
      if (saved[name] === undefined) delete process.env[name]
      else process.env[name] = saved[name]
    }
  }
  assert.deepEqual(await readdir(custom),[])
  assert.equal(first.head,null)
  assert.deepEqual(await bundleProject({...b.spec,base:{},head:null}),first)
  await assert.rejects(verifyBundle({...a.spec,base:{},head:'f'.repeat(64)}),{code:'CHANGED'})
  await assert.rejects(verifyBundle({...a.spec,base:{},head:null,approval:'b'.repeat(64)}),{code:'CHANGED'})
})

test('拒绝删除、敏感内容、歧义路径、越权输入、非空和不私密的目标',async t => {
  const {spec,dir,home} = await example(t)
  const obj = Object.defineProperty({},'name.js',{get() { assert.fail() },enumerable:true})
  for (const patch of [
    {head:'unsafe'}, {approval:'not-a-digest'}, {dir:'relative'}, {files:{}}, {files:base},
    {files:obj}, {base:{'x.js':'password: not-a-secret'},files:{'x.js':'text'}},
    ...['../note.js','.git/hooks/foo.js','a/.env.js','auth.json','INDEX.html','note.md/app.js'].map(name => (
      {files:{...files,[name]:'test'}})),
    {files:{...files,'mail.txt':'test@example.invalid'}},
  ]) await assert.rejects(bundleProject({...spec,...patch}))
  assert.deepEqual(await readdir(dir),[])
  await symlink(dir,join(home,'alias'))
  await assert.rejects(bundleProject({...spec,dir:join(home,'alias')}))
  await chmod(dir,0o755)
  await assert.rejects(bundleProject(spec),{code:'SCOPE'})
  await chmod(dir,0o700)
  await writeFile(join(dir,'existing'),'keep')
  await assert.rejects(bundleProject(spec),{code:'SCOPE'})
  assert.deepEqual(await readdir(dir),['existing'])
})

test('拒绝篡改、额外内容、软硬链接和被替换的 Git 配置或索引',async t => {
  const {spec,home,dir} = await example(t)
  const r = await bundleProject(spec)
  const file = join(dir,r.repository,'note.md')
  const linkName = join(home,'alias')
  await link(file,linkName)
  await assert.rejects(verifyBundle(spec))
  await unlink(linkName)
  await mkdir(join(dir,'extra'),{mode:0o700})
  await assert.rejects(verifyBundle(spec))
  await rm(join(dir,'extra'),{recursive:true})
  const config = join(dir,r.repository,'.git/config')
  const marker = join(home,'unexpected')
  const original = await readFile(config)
  await writeFile(config,'[core]\nfsmonitor = touch '+marker+'\n')
  await assert.rejects(verifyBundle(spec))
  assert.ok(!(await readdir(home)).includes('unexpected'))
  await writeFile(config,original)
  for (const item of [r.patch.path,r.zip.path,r.manifest.path,'repository/.git/index','repository/note.md']) {
    const path = join(dir,item)
    const data = await readFile(path)
    const edited = Buffer.from(data)
    edited[0] ^= 1
    await writeFile(path,edited)
    await assert.rejects(verifyBundle(spec))
    await writeFile(path,data)
  }
  await unlink(file)
  await writeFile(linkName,files['note.md'],{mode:0o600})
  await symlink(linkName,file)
  await assert.rejects(verifyBundle(spec))
})
