import assert from 'node:assert/strict'
import test from 'node:test'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdtemp,mkdir,realpath,rm,writeFile,symlink,chmod,stat,lstat,readdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createIntake} from './intake.mjs'
import {projectLock,withProjectLock,namedLock} from './project-lock.mjs'
import {directory} from './lab-entry.mjs'

async function sample(t){
  const home=await realpath(await mkdtemp(join(tmpdir(),'maoe-owner-')))
  t.after(()=>rm(home,{recursive:true,force:true}))
  const base=join(home,'.maoe-independent'),intake=createIntake(join(base,'intake'),join(home,'controller'))
  const ids={}
  for(const id of ['alpha','beta']){
    const root=join(home,id)
    await mkdir(join(root,'src'),{recursive:true})
    await writeFile(join(root,'src/app.mjs'),'export const n=1')
    await intake.register({id,root,include:['src'],name:id,group:'sample',origin:'test',
      rules:'isolated',focus:'review',references:[]})
    ids[id]=await directory(root,false)
    await writeFile(join(root,'src/app.mjs'),'export const n=2')
  }
  return {home,base,intake,...ids}
}

test('a second host cannot update the same project, unrelated projects proceed and process death unlocks',async t=>{
  const {base,intake,alpha,home}=await sample(t)
  const code="import {projectLock} from "+JSON.stringify(new URL('./project-lock.mjs',import.meta.url).href)+
    ";globalThis.release=await projectLock(process.argv[1],process.argv[2]);console.log('held');setInterval(()=>{},10000)"
  const child=spawn(process.execPath,['--input-type=module','-e',code,base,alpha],{env:{HOME:home},stdio:['ignore','pipe','ignore']})
  const exited=once(child,'exit')
  t.after(()=>{if(child.exitCode===null&&!child.signalCode)child.kill()})
  await Promise.race([once(child.stdout,'data'),exited.then(()=>{throw Error('child lock failed')})])
  assert.equal((await intake.update('alpha','check')).changed,true)
  for(const op of ['save','handoff','park'])await assert.rejects(intake.update('alpha',op),{code:'BUSY'})
  await assert.rejects(intake.git('alpha',{initialize:true}),{code:'BUSY'})
  assert.equal((await intake.update('beta','save')).changed,true)
  child.kill('SIGKILL')
  await exited
  assert.equal((await intake.update('alpha','save')).changed,true)
})

test('read-only checks never create or replace either generation of registry lock',async t=>{
  const {base,intake}=await sample(t)
  const dir=join(base,'intake'),path=join(dir,'.lock-alpha')
  const before=(await readdir(dir)).sort()
  assert.equal((await intake.update('alpha','check')).changed,true)
  assert.deepEqual((await readdir(dir)).sort(),before)
  // A legacy reader can still acquire its directory after a current check.
  await mkdir(path,{mode:0o700})
  const old=await lstat(path)
  assert.equal((await intake.update('alpha','check')).changed,true)
  await assert.rejects(intake.update('alpha','save'),{code:'BUSY'})
  assert.equal((await lstat(path)).ino,old.ino)
  const release=await namedLock(dir,'beta')
  try{
    const modern=join(dir,'.lock-beta'),current=await lstat(modern)
    await assert.rejects(mkdir(modern),{code:'EEXIST'})
    assert.equal((await intake.update('beta','check')).changed,true)
    assert.equal((await lstat(modern)).ino,current.ino)
    await assert.rejects(intake.update('beta','handoff'),{code:'BUSY'})
  }finally{await release()}
})

test('locks reject link redirection and unsafe permissions and release exceptions',async t=>{
  const {base,alpha}=await sample(t)
  await assert.rejects(withProjectLock(base,alpha,()=>{throw Error('synthetic')}),/synthetic/)
  const path=join(base,'project-locks',alpha+'.lock')
  assert.equal((await stat(path)).mode&0o777,0o600)
  await symlink(path,join(base,'project-locks','2-3.lock'))
  await assert.rejects(projectLock(base,'2-3'))
  await chmod(path,0o644)
  await assert.rejects(projectLock(base,alpha),{code:'LOCK_UNAVAILABLE'})
  await assert.rejects(projectLock(base,'../invalid'),{code:'SCOPE'})
})

test('private claim locks reject unsafe storage and never replace a legacy lock',async t=>{
  const home=await realpath(await mkdtemp(join(tmpdir(),'maoe-claim-')))
  t.after(()=>rm(home,{recursive:true,force:true}))
  const path=join(home,'.lock-claim')
  const release=await namedLock(home,'claim')
  try{
    const st=await lstat(path)
    assert.ok(st.isFile()&&st.nlink===1&&st.size===0&&st.uid===process.getuid())
    assert.equal(st.mode&0o7777,0o600)
    await assert.rejects(namedLock(home,'claim'),{code:'BUSY'})
  }finally{await release()}
  await chmod(path,0o700)
  await assert.rejects(namedLock(home,'claim'),{code:'LOCK_UNAVAILABLE'})
  await assert.rejects(namedLock(home,'../outside'),{code:'SCOPE'})
  const link=join(home,'.lock-bad')
  await symlink(path,link)
  await assert.rejects(namedLock(home,'bad'))
  assert.ok((await lstat(link)).isSymbolicLink())
  const legacy=join(home,'.lock-registry')
  await mkdir(legacy,{mode:0o700})
  const before=await lstat(legacy)
  await assert.rejects(namedLock(home,'registry'),{code:'BUSY'})
  assert.equal((await lstat(legacy)).ino,before.ino)
})

for(const op of ['register','git-init'])test('process death during '+op+' releases both registry and physical locks',
  {timeout:20000},async t=>{
    const {base,intake,home}=await sample(t)
    const root=join(home,'new-project')
    await mkdir(root)
    await writeFile(join(root,'index.mjs'),'export const n=3')
    const project={id:'gamma',root,include:['index.mjs'],name:'three',group:'sample',origin:'test',
      rules:'isolated',focus:'review',references:[]}
    const store=join(base,'intake')
    const path=join(store,op==='register'?'.lock-registry':'.lock-alpha')
    const run=()=>op==='register'?intake.register(project):intake.git('alpha',{initialize:true})
    // Stop the real registration in the remote verification callback. Nothing
    // in this child can call the real transport or load an account.
    const code=[
      "import {createIntake} from "+JSON.stringify(new URL('./intake.mjs',import.meta.url).href),
      "const hold=()=>new Promise(()=>{setInterval(()=>{},10000);console.log('held')})",
      "const intake=createIntake(process.argv[1],process.argv[2],hold)",
      op==='register'?'await intake.register(JSON.parse(process.argv[3]))':"await intake.git('alpha',{initialize:true})"
    ].join('\n')
    const child=spawn(process.execPath,['--input-type=module','-e',code,store,join(home,'controller'),JSON.stringify(project)],
      {cwd:home,env:{HOME:home},stdio:['ignore','pipe','ignore']})
    const exited=once(child,'exit')
    t.after(()=>{if(child.exitCode===null&&!child.signalCode)child.kill('SIGKILL')})
    await Promise.race([once(child.stdout,'data'),exited.then(()=>{throw Error('registration did not start')})])
    await assert.rejects(run(),{code:'BUSY'})
    const held=await lstat(path)
    child.kill('SIGKILL')
    await exited
    await run()
    const current=await lstat(path)
    assert.ok(held.isFile()&&held.nlink===1&&held.size===0&&held.uid===process.getuid())
    assert.equal(held.mode&0o7777,0o600)
    assert.equal(current.ino,held.ino)
    const names=await readdir(join(base,'project-locks'))
    assert.ok(names.every(n=>/^\d+-\d+\.lock$/.test(n)))
  })
