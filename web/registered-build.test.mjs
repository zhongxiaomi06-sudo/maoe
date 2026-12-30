import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {realpath,mkdtemp,mkdir,writeFile,readFile,readdir,rm} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {buildRegistered} from './registered-build.mjs'
import {beginBuild} from './registered-receipt.mjs'
import {buildPreview} from './composition-build.mjs'
import {projectProof} from './project-proof.mjs'
import {directory} from './lab-entry.mjs'
import {digest} from './studio-delegate.mjs'

async function setup(t){
  const store=await mkdtemp(join(await realpath(tmpdir()),'baseline-check-'))
  t.after(()=>rm(store,{force:true,recursive:true}))
  const root=join(store,'project')
  await mkdir(root,{mode:0o700})
  execFileSync('/usr/bin/git',['init','-q','--template=','--initial-branch=main'],{cwd:root})
  for(const name of ['src','config'])await mkdir(join(root,name))
  for(const [k,v] of Object.entries({'src/page.ts':'export const x=1','config/index.ts':'export default {}',
    'package.json':'{}','babel.config.js':'module.exports={}','.env':'EXCLUDED'}))
    await writeFile(join(root,k),v)
  const profile={id:'card_1234567_ext',identity:await directory(root),root,include:['src'],parked:false}
  const proof=await projectProof(profile)
  const input={base:proof.version,buildInputs:['config/index.ts','package.json','babel.config.js']}
  const calls=[]
  const guard=async()=>{}
  const verifyRemote=async()=>{calls.push('git');return {verified:true,repository:12,created:false}}
  const adapter={async buildH5({root:temp}){
    calls.push('compiler')
    assert.notEqual(temp,root)
    assert.deepEqual((await readdir(temp)).sort(),['babel.config.js','config','package.json','src'])
    for(const name of ['node_modules','.maoe-h5','dist'])await mkdir(join(temp,name))
    const dist=join(temp,'dist')
    await writeFile(join(dist,'index.html'),'<html></html>')
    return {ok:true,dist,dependencies:digest('deps'),code:'OK'}
  }}
  const compile=opts=>buildPreview({...opts,adapter})
  const props={profile,store,release:'a'.repeat(40),guard,verifyRemote,compile,verifyRelease:guard}
  return {calls,input,store,root,go:(v={},o={})=>buildRegistered({...props,...o,input:{...input,...v}})}
}

test('baseline: explicit preview, private build and sealed result never assert acceptance',async t=>{
  const {calls,go,root}=await setup(t)
  const previous=await readdir(root)
  const preview=await go()
  assert.equal(preview.status,'preview')
  assert.deepEqual(calls,[])
  const result=await go({confirm:preview.seal})
  assert.equal(result.status,'built')
  assert.equal(result.scope,'baseline')
  assert.equal(result.accepted,false)
  assert.equal(result.modelCalls,0)
  assert.equal(result.platform,false)
  assert.equal(result.build.files,1)
  assert.deepEqual(calls,['git','compiler'])
  assert.equal((await readFile(join(result.build.directory,'index.html'),'utf8')),'<html></html>')
  assert.equal(JSON.parse(await readFile(join(result.receipt,'receipt.json'))).seal,preview.seal)
  assert.deepEqual(await readdir(root),previous)
})
test('baseline: conflicting reservation during remote verification stops before compilation',async t=>{
  const {calls,store,go}=await setup(t)
  const {status,built,...common}=await go()
  assert.equal(status,'preview')
  assert.equal(built,false)
  await assert.rejects(go({confirm:common.seal},{verifyRemote:async()=>{
    await beginBuild(store,{...common,seal:digest('same candidate, other seal')})
    return {verified:true,repository:12,created:false}
  }}),{code:'BUILD_CONFLICT'})
  assert.deepEqual(calls,[])
  assert.equal((await readdir(join(store,'builds'))).length,1)
})

test('baseline: refusal before compiler on scope, approval, proof, Git or version drift',async t=>{
  const {calls,go,root}=await setup(t)
  for(const extra of [{confirm:true},{root},{command:'run'},{native:true},{buildInputs:['.env']},
    {localImports:[]},{supplement:['private.txt']},{buildInputs:[]},{base:'a'.repeat(64)}])
    await assert.rejects(go(extra))
  const {seal:confirm}=await go()
  await assert.rejects(go({confirm},{release:'c'.repeat(40)}),{code:'APPROVAL'})
  await assert.rejects(go({confirm},{verifyRemote:async()=>({verified:false})}),{code:'CLOUD_REQUIRED'})
  await writeFile(join(root,'babel.config.js'),'module.exports={a:1}')
  await assert.rejects(go({confirm}),{code:'APPROVAL'})
  await writeFile(join(root,'src/page.ts'),'export const x=2')
  await assert.rejects(go({confirm}),{code:'CHANGED'})
  assert.deepEqual(calls,[])
})
test('baseline: manifest claims and changed inputs cannot produce a build receipt',async t=>{
  const {go,root}=await setup(t)
  const {seal:confirm}=await go()
  await assert.rejects(go({confirm},{compile:async()=>({ok:true,code:'OK'})}),{code:'EVIDENCE'})
  await assert.rejects(go({confirm}),{code:'BUILD_UNPROVEN'})
})
test('baseline: original bytes changing during compile invalidate the terminal receipt',async t=>{
  const {go,root}=await setup(t)
  const {seal:confirm}=await go()
  await assert.rejects(go({confirm},{compile:async()=>{
    await writeFile(join(root,'src/page.ts'),'export const x=3')
    return {ok:false,code:'TIMEOUT'}
  }}),{code:'CHANGED'})
})
