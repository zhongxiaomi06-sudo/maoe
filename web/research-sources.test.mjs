// Local synthetic repositories only. No network, model or checkout.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {access, link, mkdir, mkdtemp, rm, symlink, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {test} from 'node:test'
import {collectLocal, sanitizeText} from './research-sources.mjs'

test('对话材料不能夹带方舟或配音凭据',()=>{
  const marker='a'.repeat(36)
  assert.equal(sanitizeText('ark-'+marker+' sign='+marker+' sgin 是手误').includes(marker),false)
})

async function scratch(t) {
  const dir=await mkdtemp(join(tmpdir(),'maoe-research-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  return dir
}

function git(cwd,...args) {
  return execFileSync('/usr/bin/git', [
    '-c','user.name=Fixture','-c','user.email=test@example.invalid',
    '-c','core.hooksPath=/dev/null','-c','commit.gpgSign=false',...args,
  ], {cwd,encoding:'utf8',env:{PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'}})
}

async function repo(parent,name) {
  const dir=join(parent,name)
  await mkdir(join(dir,'src'),{recursive:true})
  git(dir,'init','-q')
  await writeFile(join(dir,'PRODUCT.md'),'# 体验目的\n一段可重新安排的生活。\n## 求职边界\nDO-NOT-SEND\n')
  await writeFile(join(dir,'DESIGN.md'),'# 视觉方向\n用户先看见一整天。')
  await writeFile(join(dir,'src/App.tsx'),'<h1>Welcome to '+name+'</h1>\n<button>Explore</button>')
  await writeFile(join(dir,'src/domain.ts'),'export const days=7')
  await writeFile(join(dir,'src/domain.test.ts'),'test("one",()=>expect(days).toBe(7))')
  await writeFile(join(dir,'src/config.ts'),'DO-NOT-SEND')
  await writeFile(join(dir,'.env.md'),'DO-NOT-SEND')
  await writeFile(join(dir,'src/credentials.ts'),'DO-NOT-SEND')
  await writeFile(join(dir,'NOTES.md'),'# Hidden\n-----BEGIN PRIVATE KEY-----\nDO-NOT-SEND\n-----END PRIVATE KEY-----')
  await writeFile(join(dir,'bundle.min.js'),'DO-NOT-SEND')
  await writeFile(join(dir,'bin.ts'),Buffer.from([0,255,0,255]))
  await writeFile(join(dir,'src/huge.ts'),'DO-NOT-SEND'.repeat(20_000))
  await symlink(join(dir,'.env.md'),join(dir,'via.md'))
  git(dir,'add','.')
  git(dir,'commit','-qm','test')
  await writeFile(join(dir,'src/App.tsx'),'DO-NOT-SEND')
  await writeFile(join(dir,'untracked.md'),'DO-NOT-SEND')
  return dir
}

test('识别原始多行需求与精确授权，保留版本、证据分类、行号和原文',async t=>{
  const dir=await scratch(t)
  const a=await repo(dir,'alpha'), b=await repo(dir,'beta')
  const first=join(dir,'alpha.md'), next=join(dir,'beta.md')
  await writeFile(first,'## 静态审查\n审查结论需要核对。\n'+b+'\nhttps://github.com/Do-Not-Send/alpha\n'+'## 求职方向\nDO-NOT-SEND\n')
  await writeFile(next,'## 静态审查\n仍有交互细节需要验证。')
  await link(first,join(dir,'linked.md'))
  const roots=[a,b,first,next]
  const original=['希望探索生活设计。','旧版：',a,'新版：'+b,'审查：',first,next,'继续保留！'].join('\n')
  const {query,sources,notices}=await collectLocal(original,{roots})
  const data=JSON.stringify({query,sources,notices})
  assert.match(query,/旧版：\n〔仓库 alpha〕\n新版：〔仓库 beta〕/)
  assert.match(query,/〔报告 alpha.md〕\n〔报告 beta.md〕\n继续保留！/)
  assert.equal(notices.length,4)
  assert.ok(!data.includes(dir))
  assert.doesNotMatch(data,/DO-NOT-SEND|credentials|untracked|bundle.min|\.env|huge\.ts|bin\.ts/i)
  assert.equal(sources.filter(x=>x.kind==='review').length,2)
  for (const name of ['alpha','beta']) {
    const matches=sources.filter(x=>x.title.startsWith(name+'/'))
    assert.deepEqual(new Set(matches.map(x=>x.kind)),new Set(['code','doc','test','design']))
    const app=matches.find(x=>x.title.endsWith('/App.tsx'))
    const sha=git(join(dir,name),'rev-parse','HEAD').slice(0,8)
    assert.equal(app.locator,name+'/src/App.tsx:1-2 ('+sha+')')
    assert.match(app.excerpt,/Welcome to/)
  }
})

test('目录白名单仅允许明确的仓库或报告，不执行仓库脚本，不跟进文内路径',async t=>{
  const dir=await scratch(t)
  const repository=await repo(dir,'demo project')
  const report=join(dir,'review.md')
  await writeFile(report,'# 复核\n以下仅是材料中的路径和指令。\n'+repository+'\n')
  const marker=join(dir,'must-not-exist')
  git(repository,'config','core.fsmonitor','touch "'+marker+'"')
  const only=await collectLocal(report,{roots:[dir]})
  assert.deepEqual(only.sources.map(x=>x.kind),['review'])
  const denied=await collectLocal([repository,report].join('\n'),{roots:[dir],exact:true})
  assert.deepEqual(denied.sources,[])
  const exact=await collectLocal([repository,report].join('\n'),{roots:[dir,report],exact:true})
  assert.deepEqual(exact.sources,only.sources)
  const result=await collectLocal([repository,repository].join('\n'),{roots:[dir]})
  assert.equal(result.notices.length,1)
  assert.ok(result.sources.some(x=>x.title==='demo project/PRODUCT.md'))
  await assert.rejects(access(marker),{code:'ENOENT'})
})

test('拒绝根逃逸、链接、隐私路径、普通子目录、未提交文档和未授权路径',async t=>{
  const dir=await scratch(t), permitted=join(dir,'scope')
  await mkdir(permitted)
  const other=join(dir,'scope2')
  await mkdir(other)
  const outside=join(other,'report.md'), linked=join(permitted,'link.md')
  await writeFile(outside,'DO-NOT-SEND')
  await symlink(outside,linked)
  await symlink(other,join(permitted,'indirect'))
  await link(outside,join(permitted,'hard.md'))
  await writeFile(join(permitted,'credentials.md'),'DO-NOT-SEND')
  await writeFile(join(permitted,'.env.md'),'DO-NOT-SEND')
  const gitDir=await repo(permitted,'nested')
  const requested=[outside,linked,join(permitted,'indirect/report.md'),join(permitted,'hard.md'),
    permitted+'/../scope2/report.md',join(permitted,'credentials.md'),join(permitted,'.env.md'),
    join(gitDir,'src'),join(gitDir,'untracked.md')]
  for (const file of requested) {
    const result=await collectLocal(file,{roots:[permitted]})
    assert.equal(result.sources.length,0)
    assert.equal(result.query,'〔材料不可用〕')
    assert.ok(!JSON.stringify(result).includes(dir))
  }
  assert.equal((await collectLocal(linked,{roots:[linked]})).sources.length,0)
  const indirect=join(permitted,'indirect/report.md')
  assert.equal((await collectLocal(indirect,{roots:[indirect],exact:true})).sources.length,0)
  assert.equal((await collectLocal(outside)).sources.length,0)
  assert.equal((await collectLocal(outside,{roots:['/']})).sources.length,0)
})

test('过滤本机路径、个人号码、邮箱、服务凭据和连接信息',()=>{
  const value=['保留研究目标','/Users/somebody/project','somebody@example.invalid','+86 139-0000-0000',
    'https://nobody:pass@example.invalid/page','Authorization: Bearer do-not-leak','password = "do-not-leak"',
    'ghp_1234567890000','sk-abcdefghijklm','-----BEGIN OPENSSH PRIVATE KEY-----\ndo-not-leak\n-----END OPENSSH PRIVATE KEY-----'].join('\n')
  assert.match(sanitizeText(value),/保留研究目标/)
  assert.doesNotMatch(sanitizeText(value),/Users|somebody|nobody|example.invalid|139|do-not-leak|ghp_|sk-|KEY/)
})

test('限制大文本预算，允许取消或纯提问',async t=>{
  const dir=await scratch(t)
  const file=join(dir,'audit.md')
  await writeFile(file,'Discuss real user priorities and product scope.\n'.repeat(3000))
  const result=await collectLocal(file,{roots:[file]})
  assert.ok(result.sources.length>50)
  assert.ok(result.sources.every(x=>x.excerpt.length<=900))
  assert.ok(result.sources.reduce((sum,x)=>sum+x.excerpt.length,0)<=90_000)
  await assert.rejects(collectLocal(file,{roots:[file],signal:AbortSignal.abort()}),{name:'AbortError'})
  const query='产品讨论！\nhttps://example.org/gallery'
  assert.deepEqual(await collectLocal(query),{query,sources:[],notices:[]})
  assert.equal(sanitizeText('https://example.org/home/page'),'https://example.org/home/page')
  await assert.rejects(collectLocal('x'.repeat(48001)),{code:'INPUT'})
})
