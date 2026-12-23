// Fixture-only installations. No process launch, module import from the
// fixtures, global package resolution or access to an actual brew prefix.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import {dirname,join,relative} from 'node:path'
import {tmpdir} from 'node:os'
import {resolveCli} from './cli.mjs'

const command='interest-card-cli',pkg='@open-dy/'+command
const version='1.2.3',main='dist/bin/interest-card-cli.js'
const denied={code:'CLI_UNAVAILABLE'}
const put=async(path,data='throw Error("fixture never executes")',mode=0o600)=>{
  await fs.mkdir(dirname(path),{recursive:true,mode:0o700})
  await fs.writeFile(path,data,{mode})
}
async function link(path,dest){
  await fs.mkdir(dirname(path),{recursive:true,mode:0o700})
  await fs.symlink(relative(dirname(path),dest),path)
}
async function fixture(t){
  const base=await fs.realpath(await fs.mkdtemp(join(tmpdir(),'maoe-cli-')))
  const owner=join(base,'owner'),home=join(owner,'.maoe-independent')
  const local=join(home,'bin',command),brew=join(base,'opt/homebrew')
  const fallback='/opt/homebrew/bin/'+command
  const touches=[]
  t.after(()=>fs.rm(base,{recursive:true,force:true}))
  for(const method of ['lstat','realpath','readlink','open','access']){
    const original=fs[method]
    t.mock.method(fs,method,async(path,...args)=>{
      if(path!=='/opt'&&!path.startsWith('/opt/'))return original(path,...args)
      touches.push(method)
      const result=await original(base+path,...args)
      return method==='realpath'?result.slice(base.length):result
    })
  }
  const dependency=async(folder,name,version,deps={})=>{
    await put(join(folder,name,'package.json'),JSON.stringify({name,version,dependencies:deps}))
    await put(join(folder,name,'index.js'))
  }
  async function install(system=false,opts={}){
    const modules=system?join(brew,'lib/node_modules'):join(home,'card-cli-modules')
    const dir=join(modules,pkg),bin=join(dir,main)
    const deps=join(dir,'node_modules')
    await put(bin,undefined,0o700)
    await put(join(dir,'dist/src/cli.js'))
    await put(join(dir,'package.json'),JSON.stringify({
      name:opts.name??pkg,version:opts.version??version,bin:{[command]:opts.main??main},
      dependencies:{qrcode:'^1.5.4','playwright-core':'1.44.1'}
    }))
    if(system)await link(join(brew,'bin',command),bin)
    else{
      const shortcut=join(modules,'.bin',command)
      await link(shortcut,bin)
      await link(local,shortcut)
    }
    const location=opts.flat?modules:deps
    await dependency(location,'qrcode',opts.qr??'1.5.5',{helper:'~2.0.1'})
    await dependency(location,'playwright-core','1.44.1')
    if(!opts.partial)await dependency(location,'helper','2.0.3')
    return {dir,bin,deps}
  }
  return {owner,home,local,brew,fallback,install,touches}
}

test('a self-contained disposable CLI stays at its supplied fixed path',async t=>{
  const f=await fixture(t)
  await put(f.local,undefined,0o700)
  assert.equal(await resolveCli(f.owner),f.local)
  await fs.chmod(f.local,0o777)
  await assert.rejects(resolveCli(f.owner),denied)
  assert.deepEqual(f.touches,[])
})
test('complete primary is preferred without inspecting the system installation',async t=>{
  const f=await fixture(t)
  const {bin}=await f.install()
  assert.equal(await resolveCli(f.owner),f.local)
  await fs.chmod(bin,0o600)
  await assert.rejects(resolveCli(f.owner),denied)
  assert.deepEqual(f.touches,[])
})
test('non-resolving siblings and absent indirect dependencies allow a matching complete fallback',async t=>{
  for(const layout of [{flat:true},{partial:true}])await t.test(JSON.stringify(layout),async t=>{
    const f=await fixture(t)
    await f.install(false,layout)
    const {deps}=await f.install(true)
    assert.equal(await resolveCli(f.owner),f.fallback)
    assert.ok(f.touches.length)
    await fs.unlink(join(deps,'helper/index.js'))
    await assert.rejects(resolveCli(f.owner),denied)
  })
})
test('fallback cannot silently change version, package, binary declaration or dependencies',async t=>{
  for(const opts of [{version:'1.2.4'},{name:'unrelated'},{main:'dist/bin/other.js'},{qr:'2.0.0'},{partial:true}]){
    await t.test(JSON.stringify(opts),async t=>{
      const f=await fixture(t)
      await f.install(false,{flat:true})
      await f.install(true,opts)
      await assert.rejects(resolveCli(f.owner),denied)
    })
  }
})
test('an untrusted local installation cannot trigger fallback',async t=>{
  for(const kind of ['directory','alias','symlink','writable','missing','metadata','shadow'])await t.test(kind,async t=>{
    const f=await fixture(t)
    const {dir,deps,bin}=await f.install()
    if(kind==='directory')await fs.chmod(deps,0o777)
    if(kind==='shadow')await put(join(dir,'dist/src/node_modules/qrcode/index.js'))
    if(kind==='writable')await fs.chmod(bin,0o722)
    if(kind==='missing')await fs.unlink(f.local)
    if(kind==='metadata')await fs.writeFile(join(dir,'package.json'),Buffer.alloc(129*1024))
    if(kind==='alias'){
      await fs.unlink(f.local)
      await link(f.local,join(dir,'dist/src/cli.js'))
    }
    if(kind==='symlink'){
      const entry=join(deps,'qrcode','index.js')
      await fs.unlink(entry)
      await link(entry,bin)
    }
    await assert.rejects(resolveCli(f.owner),denied)
    assert.deepEqual(f.touches,[])
  })
})
