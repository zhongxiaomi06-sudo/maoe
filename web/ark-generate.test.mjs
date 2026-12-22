import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,writeFile,rm,realpath,readdir,unlink,symlink,mkdir,copyFile} from 'node:fs/promises'
import {spawnSync} from 'node:child_process'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {generator,mediaJob} from './ark-generate.mjs'

async function setup(t){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-dry-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const x={dir,sent:0,free:4000000}
  const status=async()=>['image','sound','movie'].map(action=>({
    model:'doubao-test-'+action,adapter:'arkcli',action,free:x.free,
  }))
  const call=async(args,cwd)=>{
    const kind=args[args.indexOf('--modality')+1]
    const target={image:'CreateImageGeneration',audio:'CreateContentsGenerations',video:'CreateContentsGenerationsTasks'}[kind]
    if(args.includes('--dry-run')){
      assert.ok(!args.includes('授权内容'))
      return {dry_run:true,effects:{network:'blocked'},steps:[{target,payload:{model:args[args.indexOf('--model')+1]}}]}
    }
    x.sent++
    assert.equal(args[1],'授权内容')
    if(x.lost)throw Error('timeout')
    await writeFile(join(cwd,'demo.'+({image:'png',audio:'wav',video:'mp4'}[kind])),Buffer.alloc(90))
    return {}
  }
  const deps={dir,status,call,identity:async()=>'owner'}
  x.submit=generator(deps).run
  x.project=(project,verify)=>generator({...deps,project,verify,
    dir:join(dir,project),ledger:join(dir,'shared')}).run
  return x
}
test('isolated output, matching approval and no accidental repeat across modes',async t=>{
  const x=await setup(t)
  for(const action of ['image','sound','movie']){
    const task={action,prompt:'授权内容'}
    const preview=await x.submit(task)
    assert.equal(preview.preview,true)
    await assert.rejects(x.submit({...task,approved:preview.id}),{code:'INPUT'})
    await assert.rejects(x.submit({...task,prompt:'换稿'},preview.id),{code:'CHANGED'})
    assert.equal((await x.submit(task,preview.id)).received,true)
    await assert.rejects(x.submit(task,preview.id),{code:'PENDING'})
  }
  assert.equal(x.sent,3)
})
test('uncertain task, missing quota and command injection cannot start another creation',async t=>{
  const x=await setup(t)
  const task={action:'sound',prompt:'授权内容'}
  for(const prompt of ['@file','hello --api-key any','https://invalid','token: 123'])
    await assert.rejects(x.submit({...task,prompt}),{code:'INPUT'})
  await assert.rejects(x.submit({...task,action:'kimi'}),{code:'INPUT'})
  x.free=0
  await assert.rejects(x.submit(task),{code:'QUOTA'})
  x.free=3600000
  const {id}=await x.submit(task)
  x.lost=true
  await assert.rejects(x.submit(task,id))
  await assert.rejects(x.submit(task,id),{code:'PENDING'})
  assert.equal(x.sent,1)
})

test('approvals bind project, output stays local and reservations survive cross-project retries',async t=>{
  const x=await setup(t),task={action:'image',prompt:'授权内容'}
  const a=x.project('alpha'),b=x.project('beta')
  const [{id:first},{id:second}]=await Promise.all([a(task),b(task)])
  assert.notEqual(first,second)
  await assert.rejects(b(task,first),{code:'CHANGED'})
  assert.equal(x.sent,0)
  const results=await Promise.allSettled([a(task,first),b(task,second)])
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1)
  assert.equal(results.find(r=>r.status==='rejected').reason.code,'PENDING')
  const [winner,loser,id]=results[0].status==='fulfilled'?['alpha','beta',first]:['beta','alpha',second]
  assert.deepEqual((await readdir(join(x.dir,winner,id))).sort(),['demo.png','receipt.json'])
  assert.deepEqual(await readdir(join(x.dir,loser)),[])
  const ledger=join(x.dir,'shared')
  const files=await readdir(ledger)
  assert.equal(files.filter(f=>f.endsWith('.hold')).length,1)
  assert.equal(files.filter(f=>f.endsWith('.submitted')).length,1)
  await unlink(join(ledger,files.find(f=>f.endsWith('.hold'))))
  await assert.rejects(a(task,first),{code:'PENDING'})
  await assert.rejects(b(task,second),{code:'PENDING'})
  assert.equal(x.sent,1)
})

test('revocation or linked output directories block the billable submission',async t=>{
  const x=await setup(t),task={action:'movie',prompt:'授权内容'}
  let active=true
  const run=x.project('alpha',async()=>{if(!active)throw Object.assign(Error(),{code:'SCOPE'})})
  const {id}=await run(task)
  active=false
  await assert.rejects(run(task,id),{code:'SCOPE'})
  active=true
  await symlink(x.dir,join(x.dir,'alpha'))
  await assert.rejects(run(task,id),{code:'STORAGE'})
  assert.equal(x.sent,0)
})

const media='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='
test('strict PNG or text recipes never accept approval or provider fields',()=>{
  const object={action:'object',media}
  const image={action:'image',prompt:'授权内容'}
  assert.deepEqual(mediaJob(object,true),object)
  assert.throws(()=>mediaJob(object),{code:'INPUT'})
  for(const input of [null,[],{...object,media:'not PNG'},{...object,media:media+' '},
    {...object,media:'a'.repeat(2_800_001)},{...object,approved:'a'.repeat(64)},
    {...object,prompt:'other'},{...image,model:'unchecked'},{...image,confirm:true},
    {...image,action:'image-premium'},{...image,action:'constructor'}]){
    assert.throws(()=>mediaJob(input,true),{code:'INPUT'})
  }
})

test('CLI reads approval only from the supervisor arguments, including for PNG objects',async t=>{
  const {dir}=await setup(t)
  await mkdir(join(dir,'tools'))
  await mkdir(join(dir,'web'))
  await copyFile(new URL('../tools/ark_generate.mjs',import.meta.url),join(dir,'tools/ark_generate.mjs'))
  // Only the CLI and its input validation run. No real credentials, SDK or executable.
  const modules={
    'lab-entry':"export const labEntry=(_,mode)=>{if(mode!=='order')throw Error()}",
    'account-link':"export const accountContext=()=>({linked:true,id:'alpha',home:process.env.HOME,ledger:'shared'})",
    'cloud-gate':"export const verifyProjectCloud=account=>{if(account.id!=='alpha')throw Error()}",
    'linked-models':"export const ownerSecrets=()=>async()=>true",
    'deepseek':"export const readKey=()=>{throw Error()}",
    'ark-media':"export const createMedia=()=>({})",
    'ark-generate':`export {mediaJob} from ${JSON.stringify(new URL('./ark-generate.mjs',import.meta.url).href)}
      export const generator=({project,ledger})=>({run:({action},approved)=>({action,approved,project,ledger})})`,
    'linked-object':`export async function linkedObject({account,secret,media,approved}){
      return {project:account.id,approved,length:media.length,ok:await secret()}
    }`,
  }
  for(const [name,code] of Object.entries(modules))await writeFile(join(dir,'web',name+'.mjs'),code)
  const run=(job,...args)=>spawnSync(process.execPath,['tools/ark_generate.mjs',...args],{
    cwd:dir,env:{HOME:dir,MAOE_LINKED:'1'},input:JSON.stringify(job),encoding:'utf8',timeout:5000,
  })
  const sha='c'.repeat(64),image={action:'image',prompt:'合成测试'},object={action:'object',media}
  assert.deepEqual(JSON.parse(run(image).stdout),{
    project:'alpha',ledger:'shared/generation',action:'image',
  })
  assert.deepEqual(JSON.parse(run(object,'--approve',sha).stdout),{
    project:'alpha',approved:sha,length:media.length,ok:true,
  })
  for(const result of [run({...image,approved:sha}),run({...object,approved:sha},'--approve',sha),
    run(image,'--approve','short'),run(image,'--approve',sha,'extra')]){
    assert.equal(result.status,1)
    assert.equal(result.stderr.trim(),'INPUT')
    assert.equal(result.stdout,'')
  }
  await writeFile(join(dir,'web/cloud-gate.mjs'),
    "export const verifyProjectCloud=()=>{throw Object.assign(Error(),{code:'UNBOUND'})}")
  for(const job of [image,object]){
    const blocked=run(job,'--approve',sha)
    assert.equal(blocked.status,1)
    assert.equal(blocked.stdout,'')
    assert.equal(blocked.stderr.trim(),'UNBOUND')
  }
})
