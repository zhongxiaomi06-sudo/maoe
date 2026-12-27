// Disposable owner, local Git metadata only. Model and remote are doubles.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdir,mkdtemp,readFile,readdir,realpath,rm,stat,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'

const key=(stamp,spec)=>createHash('sha256').update(JSON.stringify({stamp,spec})).digest('hex')
async function isolated(t){
  const home=await realpath(await mkdtemp(join(tmpdir(),'maoe-alias-')))
  const previous=process.env.HOME
  process.env.HOME=home
  t.after(async()=>{
    if(previous===undefined)delete process.env.HOME
    else process.env.HOME=previous
    await rm(home,{recursive:true,force:true})
  })
  return home
}

test('a prior-protocol order cannot continue into an existing new preview with the same Git witness',async t=>{
  const home=await isolated(t)
  const {engineer}=await import('./engineering-loop.mjs')
  const {contract}=await import('./engineering-contract.mjs')
  const root=join(home,'project'),id='example',base=join(home,'.maoe-independent')
  const store=join(base,'engineering'),registry=join(base,'intake','projects',id)
  for(const dir of [registry,join(root,'src')])await mkdir(dir,{recursive:true,mode:0o700})
  execFileSync('/usr/bin/git',['init','-q','--template=','-b','main'],{cwd:root,env:{
    HOME:home,PATH:'/usr/bin:/bin',GIT_ALLOW_PROTOCOL:'',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1'}})
  const doc=join(root,'src','DESIGN.md')
  await writeFile(doc,'first')
  const st=await stat(root)
  await writeFile(join(registry,'project.json'),JSON.stringify({
    id,root,identity:st.dev+'-'+st.ino,include:['src'],parked:false,version:'a'.repeat(64),
  }),{mode:0o600})
  const account={home,id,owner:home,linked:true},calls=[]
  const fixture={context:async()=>account,remote:async()=>({verified:true,repository:73,full:'example/test'}),
    driver:async({model,prompt})=>{
      calls.push(prompt.split(' ')[0])
      if(calls.length!==1)throw Object.assign(Error(),{code:'LIMIT',stage:'RECEIPT',journal:'PRESENT',
        journalHint:'TRUNCATED',observed:{partialInput:87,partialOutput:16384}})
      assert.doesNotMatch(prompt,/8000 UTF-8/)
      const content="import test from 'node:test';import assert from 'node:assert/strict';"+
        "import {inc} from './n.mjs';test('inc',()=>assert.equal(inc(1),2))"
      return {text:JSON.stringify({content}),threadModel:model,harness:'native-v1',rerouted:false,input:73,output:41}
    }}
  const input={project:id,goal:'Export inc(n) adding one.',files:['src/n.mjs'],
    subscriptions:{kimi:2,codex:2},timeoutMs:600000,maxRepairs:1}
  // Seed the old preview before any call. Only the protocol field is different.
  const {stamp,spec}=await contract(account,input,fixture.remote)
  assert.ok(stamp.gitBoundary&&spec.testProtocol)
  delete spec.testProtocol
  const approval=key(stamp,spec),dir=join(store,approval)
  await mkdir(dir,{mode:0o700,recursive:true})
  await writeFile(join(dir,'preview.json'),JSON.stringify({approval,stamp,spec,at:Date.now()}),{mode:0o600})
  const send=action=>engineer({action,approval},fixture)
  assert.equal((await send('run')).status,'check_usage')
  const state=await readFile(join(dir,'state.json'))
  await writeFile(doc,'second')
  assert.equal((await send('planContinuation')).status,'confirm_required')
  const newer=await engineer({action:'preview',input},fixture)
  const preview=JSON.parse(await readFile(join(store,newer.approval,'preview.json')))
  assert.deepEqual(preview.stamp.gitBoundary,stamp.gitBoundary)
  assert.ok(preview.spec.testProtocol)
  assert.deepEqual(preview.stamp,{...stamp,binding:preview.stamp.binding})
  assert.notEqual(preview.approval,key(preview.stamp,spec))
  assert.equal((await send('planContinuation')).reason,'LINKED_ORDER')
  assert.deepEqual(await readFile(join(dir,'state.json')),state)
  assert.deepEqual(calls,['TEST','IMPLEMENT'])
})

test('either protocol recognizes the other ledger or reservation across all Git formats',async t=>{
  const root=await isolated(t)
  const {assertUnlinked}=await import('./engineering-continuation.mjs')
  const {testProtocol}=await import('./engineering-test-format.mjs')
  const spec={sourceMode:'contract',acceptance:'patch',context:[],local:[],files:['src/n.mjs']}
  const tests=['src/maoe.test.mjs']
  const versions=[{...spec,tests},{...spec,testProtocol,tests}]
  const legacy={version:3,git:{head:null}},stamp={...legacy,gitBoundary:{branch:'synthetic',index:'TREE'}}
  for(const [i,current] of versions.entries()){
    const run={spec:current,stamp,approval:key(stamp,current)}
    await assertUnlinked(root,run)
    for(const variant of [stamp,legacy,{...legacy,gitBoundary:null}]){
      const alt=key(variant,versions[1-i])
      for(const marker of [false,true]){
        const path=join(root,marker?'linked-'+alt+'.json':alt)
        if(marker)await writeFile(path,JSON.stringify({to:alt}),{mode:0o600})
        else await mkdir(path,{mode:0o700})
        await assert.rejects(assertUnlinked(root,run),{code:'LINKED_ORDER'})
        await rm(path,{recursive:true})
      }
    }
    assert.deepEqual(await readdir(root),[])
  }
})
