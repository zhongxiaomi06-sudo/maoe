import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {mkdir,mkdtemp,open,realpath,rm,truncate,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {projectDirectory,projectProof,migrationProof,readBound} from './project-proof.mjs'
import {proofVersion} from './doc-index.mjs'
import {assemble} from './project-candidate.mjs'
import {selectedSource} from './project-files.mjs'

const MiB=1024*1024
const digest=bytes=>createHash('sha256').update(bytes).digest('hex')
async function fixture(t){
  const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-local-proof-')))
  t.after(()=>rm(root,{force:true,recursive:true}))
  await mkdir(join(root,'src'))
  const prior={id:'demo',include:['src'],root,identity:await projectDirectory(root)}
  const next={...prior,documentIndex:{version:1,references:[]}}
  const path=name=>join(root,'src',name)
  async function make(name,size){
    await writeFile(path(name),'')
    await truncate(path(name),size)
  }
  return {root,path,prior,next,make}
}

test('026 256 MiB local asset boundary applies only after opt-in and to a same-identity migration',async t=>{
  const {path,prior,next,make}=await fixture(t)
  for(let i=0;i<8;i++)await make(i+'.mp4',32*MiB)
  await assert.rejects(projectProof(prior),{code:'LIMIT'})
  const accepted=await projectProof(next)
  assert.equal(accepted.files.length,8)
  assert.equal(accepted.skipped.large,0)
  assert.deepEqual((await migrationProof(prior,next)).files,accepted.files)
  for(const profile of [prior,{...next,root:next.root+'x'},{...next,id:'other'},{...next,identity:'0-0'},
    {...next,include:['other']},{...next,documentIndex:{version:2,references:[]}}])
    await assert.rejects(migrationProof(prior,profile),{code:'SCOPE_LOSS'})
  await make('x.html',1)
  await assert.rejects(projectProof(next),{code:'LIMIT'})
  await truncate(path('7.mp4'),32*MiB+1)
  const partial=await projectProof(next)
  assert.equal(partial.skipped.large,1)
  assert.equal(partial.files.some(f=>f.path==='src/7.mp4'),false)
  await assert.rejects(readBound(next.root,'src/7.mp4',accepted.files[7].hash,next.identity,next.id,next),{code:'LIMIT'})
})

test('026 ordinary text is bounded independently even with local media indexing',async t=>{
  const {make,next}=await fixture(t)
  for(let i=0;i<64;i++)await make(i+'.ts',2*MiB)
  await make('extra.html',1)
  assert.equal((await projectProof(next)).files.length,65)
  await make('extra.ts',1)
  await assert.rejects(projectProof(next),{code:'LIMIT'})
})

test('026 streaming proof preserves hashes, local HTML readback and model limits are independent',async t=>{
  const {make,path,root,prior,next}=await fixture(t)
  const target='src/index.html',file=path('index.html'),body=Buffer.alloc(2*MiB,65)
  await writeFile(file,body)
  const files=[{path:target,hash:digest(body)}]
  for(const p of [prior,next]){
    const proof=await projectProof(p)
    assert.deepEqual(proof.files,files)
    assert.equal(proof.version,proofVersion(p,files))
  }
  const page=Buffer.alloc(8*MiB,66)
  page.write('tail',page.length-4)
  await writeFile(file,page)
  assert.equal((await projectProof(prior)).skipped.large,1)
  const proof=await projectProof(next),hash=digest(page)
  assert.deepEqual(proof.files,[{path:target,hash}])
  const read=profile=>readBound(root,target,hash,next.identity,next.id,profile)
  await assert.rejects(read(),{code:'LIMIT'})
  await assert.rejects(read({...next,include:['docs']}),{code:'SCOPE'})
  await assert.rejects(read({...next,identity:'0-0'}),{code:'SCOPE'})
  await assert.rejects(selectedSource(root,target),{code:'TOOL_DENIED'})
  const candidate=await assemble(next,proof)
  assert(candidate.files.get(target).equals(page))
  const fd=await open(file,'r+')
  try{await fd.write(Buffer.from('x'),0,1,page.length-1)}finally{await fd.close()}
  await assert.rejects(read(next),{code:'CHANGED'})
  assert.notEqual((await projectProof(next)).version,proof.version)
  await truncate(file,8*MiB+1)
  await make('large.ts',2*MiB+1)
  assert.equal((await projectProof(next)).skipped.large,2)
  await assert.rejects(read(next),{code:'LIMIT'})
})
