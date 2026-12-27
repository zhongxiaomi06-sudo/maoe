import test from 'node:test'
import assert from 'node:assert/strict'
import {symlink,link,chmod} from 'node:fs/promises'
import {assemblePackages} from './offline-pnpm.mjs'
import {createHash} from 'node:crypto'
import {gzipSync} from 'node:zlib'
import {mkdtemp,realpath,mkdir,writeFile,readFile,readdir,rm,lstat} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'

const pkg='maoe-imaginary-offline-pkg'
function tgz(exposesNode=false){
  const pieces=[]
  function add(name,text){
    const head=Buffer.alloc(512),data=Buffer.from(text)
    const oct=(n,len)=>n.toString(8).padStart(len-1,'0')+'\0'
    head.write('package/'+name)
    head.write(oct(0o644,8)+oct(0,8)+oct(0,8)+oct(data.length,12)+oct(0,12)+'        0',100)
    head.write('ustar\0'+'00',257)
    head.write(oct(head.reduce((a,b)=>a+b,0),7)+' ',148)
    pieces.push(head,data,Buffer.alloc((512-data.length%512)%512))
  }
  add('package.json',JSON.stringify({name:pkg,version:'1.0.0',scripts:{postinstall:'exit 77'},
    ...(exposesNode?{bin:{node:'./index.js'}}:{})}))
  add('index.js','throw Error("never run")\n')
  return gzipSync(Buffer.concat([...pieces,Buffer.alloc(1024)]))
}
async function fixture(exposesNode){
  const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-pnpm-')))
  const bytes=tgz(exposesNode),digest=createHash('sha512').update(bytes).digest(),name=digest.toString('hex')+'.tgz'
  const cwd=join(root,'assembly'),tarballs=join(root,'tarballs')
  await mkdir(cwd,{mode:0o700})
  await mkdir(tarballs,{mode:0o700})
  const tar=join(tarballs,name)
  const manifest=join(cwd,'package.json'),lock=join(cwd,'pnpm-lock.yaml')
  await writeFile(tar,bytes)
  await writeFile(manifest,JSON.stringify({dependencies:{[pkg]:'1.0.0'}}))
  const yaml=["lockfileVersion: '9.0'","settings:","  autoInstallPeers: true","  excludeLinksFromLockfile: false",
    "importers:", "  .:", "    dependencies:", "      "+pkg+":", "        specifier: 1.0.0","        version: 1.0.0",
    "packages:", "  "+pkg+"@1.0.0:","    resolution:", "      integrity: sha512-"+digest.toString('base64'),
    "      tarball: file:../tarballs/"+name,"snapshots:", "  "+pkg+"@1.0.0: {}",""].join('\n')
  const local='file:../tarballs/'+name
  await writeFile(lock,yaml.replaceAll(pkg+'@1.0.0:',pkg+'@'+local+':')
    .replace('      version: 1.0.0','      version: '+local)
    .replace('    resolution:',(exposesNode?'    hasBin: true\n':'')+"    version: 1.0.0\n    resolution:"))
  return {root,tar,cwd,manifest,lock,yaml}
}
async function setup(t){
  const f=await fixture()
  t.after(()=>rm(f.root,{recursive:true,force:true}))
  return f
}
const mac={skip:process.platform!=='darwin'||process.arch!=='arm64'}

test('an executable alias for node must not expand the read-only directory link policy',mac,async t=>{
  const {root}=await fixture(true)
  t.after(()=>rm(root,{recursive:true,force:true}))
  assert.deepEqual(await assemblePackages(root),{ok:false,code:'LINK_SHAPE'})
})

test('pinned pnpm installs a synthetic local tarball without running its failing postinstall',mac,async t=>{
  const {root,cwd,manifest,lock,tar}=await setup(t)
  const inputs=()=>Promise.all([manifest,lock,tar].map(p=>readFile(p)))
  const before=await inputs()
  assert.deepEqual(await assemblePackages(root),{ok:true})
  assert.deepEqual(await inputs(),before)
  const modules=join(cwd,'node_modules')
  const installed=await realpath(join(modules,pkg))
  const id=createHash('sha512').update(before[2]).digest('hex')
  assert.equal(installed,join(modules,'.pnpm',pkg+'@file+..+tarballs+'+id+'.tgz','node_modules',pkg))
  assert.equal(await readFile(join(installed,'index.js'),'utf8'),'throw Error("never run")\n')
  assert.equal((await lstat(join(installed,'index.js'))).nlink,1)
  assert.deepEqual((await readdir(root)).sort(),['assembly','tarballs'])
  assert.deepEqual(await assemblePackages(root),{ok:false,code:'SCOPE'})
})

test('rejects cancellation, untrusted work areas, linked files and altered bytes',async t=>{
  const {root,cwd,manifest,tar}=await setup(t)
  const blocked=async expected=>assert.deepEqual(await assemblePackages(root),{ok:false,code:expected})
  assert.deepEqual(await assemblePackages(root,AbortSignal.abort()),{ok:false,code:'CANCELLED'})
  await chmod(root,0o755)
  await blocked('SCOPE')
  await chmod(root,0o700)
  const config=join(cwd,'.npmrc')
  await writeFile(config,'synthetic-only')
  await blocked('SCOPE')
  await rm(config)
  const extra=join(root,'tarballs','a'.repeat(128)+'.tgz')
  await link(manifest,extra)
  await blocked('SCOPE')
  await rm(extra)
  await rm(tar)
  await symlink(manifest,tar)
  await blocked('SCOPE')
  await rm(tar)
  await writeFile(tar,'tampered')
  await blocked('INTEGRITY')
})

test('rejects registry shapes, untrusted paths and settings before launch',async t=>{
  const {root,manifest,lock,yaml}=await setup(t)
  const text=await readFile(lock,'utf8')
  for(const invalid of [yaml,text.replace('sha512-','sha256-'),text.replace('tarball: file:../','tarball: file:../../'),
    text.replace("version: 1.0.0","version: 1.0.0\n    resolution: {}")]){
    await writeFile(lock,invalid)
    const result=await assemblePackages(root)
    assert.equal(result.ok,false)
    assert.ok(['INTEGRITY','LOCK'].includes(result.code))
    assert.deepEqual(Object.keys(result),['ok','code'])
  }
  await writeFile(lock,text)
  await writeFile(manifest,JSON.stringify({scripts:{install:'exit 1'}}))
  assert.deepEqual(await assemblePackages(root),{ok:false,code:'LOCK'})
})

import {spawnSync} from 'node:child_process'
test('Python projection and fake download feed pinned offline installer',mac,async()=>{
const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-pnpm-integrate-')))
try{
 const py=[
 'import sys,os,json,base64,hashlib,socket',
 'sys.path.insert(0,sys.argv[1]); import face_packages as fp',
 'socket.socket=lambda *args: (_ for _ in ()).throw(RuntimeError())',
 'name=sys.argv[2]; key=name+"@1.0.0"; data=sys.stdin.buffer.read()',
 'sri="sha512-"+base64.b64encode(hashlib.sha512(data).digest()).decode()',
 'manifest=json.dumps({"dependencies":{name:"1.0.0"}})',
 'lock=json.dumps(dict(lockfileVersion="9.0",settings=dict(autoInstallPeers=True,excludeLinksFromLockfile=False),importers={".":{"dependencies":{name:dict(specifier="1.0.0",version="1.0.0")}}},packages={key:dict(resolution=dict(integrity=sri))},snapshots={key:{}}))',
 'graph=json.loads(lock)',
 'graph["snapshots"][key]={"optionalDependencies":{"other-os":"1.0.0"}}',
 'graph["packages"]["other-os@1.0.0"]=dict(resolution=dict(integrity=sri),os=["win32"])',
 'graph["snapshots"]["other-os@1.0.0"]={"optional":True}',
 'report=fp.run(dict(manifest=manifest,lock=json.dumps(graph)),False,lambda k:[data] if k==key else [])',
 'assert report["verified"]==1 and report["skipped"]==1',
 'print(report["code"])'
 ].join('\n')
 const out=spawnSync('/opt/homebrew/bin/python3',['-IB','-c',py,new URL('../../tools',import.meta.url).pathname,pkg],{cwd:root,input:tgz(),env:{HOME:root,PATH:''},encoding:'utf8'})
 const result=await assemblePackages(root)
 assert.equal(out.stdout.trim(),'DOWNLOADED')
 assert.deepEqual(result,{ok:true})
 assert.equal((await readFile(join(root,'assembly','pnpm-lock.yaml'),'utf8')).includes('other-os'),false)
}finally{await rm(root,{recursive:true,force:true})}
})

test('failure reports use only fixed categories even on untrusted package text',async()=>{
  const {installFailure}=await import('./offline-pnpm.mjs')
  for(const [text,expected] of [
    ['ERR_PNPM_OUTDATED_LOCKFILE','FROZEN'],['ERR_PNPM_TARBALL_INTEGRITY','INTEGRITY'],
    ['ERR_PNPM_NO_OFFLINE_TARBALL','OFFLINE'],['ENOENT','MISSING'],['ENOSPC','STORAGE'],
    ['ERR_PNPM_RESOLUTION_SHAPE_MISMATCH','SHAPE'],['PRINT_THIS_TO_MODEL','INSTALL']
  ])assert.equal(installFailure(text+' /sensitive/path'),expected)
})
