import {test} from 'node:test'
import assert from 'node:assert/strict'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {chmod,link,lstat,mkdir,mkdtemp,readFile,realpath,rename,rm,symlink,writeFile} from 'node:fs/promises'
import {digest} from './studio-delegate.mjs'
import {beginBuild,attestBuild} from './registered-receipt.mjs'

const json=JSON.stringify
const hidden={mode:0o600,flag:'wx'}
async function store(t){
  const root=await mkdtemp(join(await realpath(tmpdir()),'maoe-receipt-'))
  t.after(()=>rm(root,{recursive:true,force:true}))
  return root
}
function common(label='one',surface='landing'){
  return {scope:'baseline',surface,accepted:false,canAccept:false,platform:false,device:false,
    interactions:0,modelCalls:0,release:'a'.repeat(40),base:digest('base'),candidate:digest('full'),
    seal:digest(label),files:7,...(surface==='face'?{projection:digest('subset')}:{})}
}
const failed=c=>({...c,status:'blocked',built:false,build:{ok:false,code:'BUILD',reason:'TIMEOUT'}})
async function manifest(path){
  const bytes=await readFile(join(path,'index.html'))
  return {dist:digest(bytes),files:1,bytes:bytes.length}
}
async function fixture(t,surface='landing'){
  const root=await store(t),c=common('one',surface)
  const {dir,check}=await beginBuild(root,c)
  const folder=await mkdtemp(join(dir,surface+'-')),path=join(folder,'dist')
  await mkdir(path,{mode:0o700})
  await writeFile(join(path,'index.html'),'<p>synthetic</p>',hidden)
  const data=await manifest(path),dependencies=digest('deps')
  const mode=surface==='face'?{surface,projection:c.projection}:{}
  const evidence=digest(json({seal:c.seal,candidate:c.candidate,dependencies,dist:data.dist,...mode}))
  const build={ok:true,code:'OK',dependencies,...data,directory:path,evidence}
  return {root,c,dir,check,path,result:{...c,status:'built',built:true,build}}
}
const missing=file=>assert.rejects(lstat(file),{code:'ENOENT'})

for(const surface of ['landing','face'])test('publish a verified private '+surface+' build only once',async t=>{
  const {root,c,dir,check,path,result}=await fixture(t,surface)
  await check()
  let calls=0
  await attestBuild(dir,result,async p=>{
    calls++
    assert.equal(p,path)
    await missing(join(dir,'receipt.json'))
    return manifest(p)
  })
  assert.equal(calls,1)
  assert.equal((await lstat(dir)).mode&0o777,0o700)
  for(const name of ['intent','receipt']){
    const file=join(dir,name+'.json'),s=await lstat(file)
    assert.equal(s.nlink,1)
    assert.equal(s.mode&0o777,0o600)
    assert.deepEqual(JSON.parse(await readFile(file)),name==='intent'?c:result)
  }
  await assert.rejects(beginBuild(root,c),{code:'BUILD_REPLAYED'})
  await assert.rejects(attestBuild(dir,result,manifest),{code:'BUILD_UNPROVEN'})
  await assert.rejects(beginBuild(root,{...c,release:'b'.repeat(40)}),{code:'BUILD_UNPROVEN'})
})

test('same-seal contenders cannot both start, unrelated seals and stores stay independent',async t=>{
  const root=await store(t),other=await store(t),c=common()
  const both=await Promise.allSettled([beginBuild(root,c),beginBuild(root,c)])
  assert.equal(both.filter(x=>x.status==='fulfilled').length,1)
  assert.equal(both.find(x=>x.status==='rejected').reason.code,'BUILD_UNPROVEN')
  await assert.rejects(beginBuild(root,c),{code:'BUILD_UNPROVEN'})
  const two=common('two'),{dir}=await beginBuild(root,two)
  await attestBuild(dir,failed(two),()=>assert.fail('failed build has no dist'))
  assert.deepEqual(JSON.parse(await readFile(join(dir,'receipt.json'))),failed(two))
  await assert.rejects(beginBuild(root,two),{code:'BUILD_REPLAYED'})
  await (await beginBuild(other,c)).check()
})

test('legacy random directories retain completed and interrupted evidence without following links',async t=>{
  const root=await store(t),dest=join(root,'builds'),c=common()
  await mkdir(dest,{mode:0o700})
  const old=await mkdtemp(join(dest,'baseline-'))
  await writeFile(join(old,'intent.json'),json(c),hidden)
  await assert.rejects(beginBuild(root,c),{code:'BUILD_UNPROVEN'})
  await writeFile(join(old,'receipt.json'),json(failed(c)),hidden)
  await assert.rejects(beginBuild(root,c),{code:'BUILD_REPLAYED'})
  await (await beginBuild(root,common('elsewhere'))).check()
  const outside=await store(t)
  await symlink(outside,join(dest,'baseline-123456'))
  await assert.rejects(beginBuild(root,common('another')),{code:'BUILD_UNPROVEN'})
  await missing(join(outside,'intent.json'))
})

test('a damaged old success is unproven and cannot authorize another build',async t=>{
  const {root,dir,result,c}=await fixture(t)
  result.build.evidence=digest('invalid')
  await writeFile(join(dir,'receipt.json'),json(result),hidden)
  await assert.rejects(beginBuild(root,c),{code:'BUILD_UNPROVEN'})
  const old=join(root,'builds','baseline-123456')
  await rename(dir,old)
  await assert.rejects(beginBuild(root,c),{code:'BUILD_UNPROVEN'})
  await (await beginBuild(root,common('unrelated'))).check()
})

test('attestation requires the right directory, surface, projection and exact manifest bytes',async t=>{
  for(const tamper of [
    async f=>{delete f.result.build.directory},
    async f=>{f.result.build.directory=join(f.root,'face-123456','dist')},
    async f=>{f.result.build.evidence=digest('bogus')},
    async f=>{f.result.projection=digest('other')},
    async f=>{f.result.build.files++},
    async f=>{f.result.build.bytes++},
    async f=>{f.result.build.observationOnly=true},
    async f=>{await writeFile(join(f.path,'index.html'),'<p>different</p>')},
    async f=>{await rename(f.path,f.path+'-saved');await symlink(f.path+'-saved',f.path)},
  ]){
    const f=await fixture(t,'face')
    await tamper(f)
    await assert.rejects(attestBuild(f.dir,f.result,manifest),{code:'EVIDENCE'})
    await missing(join(f.dir,'receipt.json'))
    await assert.rejects(beginBuild(f.root,f.c),{code:'BUILD_UNPROVEN'})
  }
})

test('recheck detects private mode, hard link, inode, content and directory changes',async t=>{
  for(const change of [
    path=>chmod(path,0o644),
    path=>link(path,path+'.copy'),
    path=>writeFile(path,'{}'),
    async path=>{await rename(path,path+'.old');await writeFile(path,json(common()),hidden)},
    async (path,dir)=>{await rename(dir,dir+'.old');await symlink(dir+'.old',dir)}
  ]){
    const {dir,check}=await beginBuild(await store(t),common())
    await change(join(dir,'intent.json'),dir)
    await assert.rejects(check(),{code:'CHANGED'})
  }
})

test('mid-manifest drift and pre-existing receipts cannot publish a new successful record',async t=>{
  const a=await fixture(t)
  await assert.rejects(attestBuild(a.dir,a.result,async p=>{
    await writeFile(join(a.dir,'intent.json'),'{}')
    return manifest(p)
  }),{code:'CHANGED'})
  await missing(join(a.dir,'receipt.json'))
  const b=await fixture(t),prior=join(b.dir,'receipt.json')
  await writeFile(prior,'preserve',hidden)
  await assert.rejects(attestBuild(b.dir,b.result,manifest),{code:'BUILD_UNPROVEN'})
  assert.equal(await readFile(prior,'utf8'),'preserve')
})
