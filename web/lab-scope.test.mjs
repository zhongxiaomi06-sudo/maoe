import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {copyFile,mkdir,mkdtemp,readFile,realpath,rename,rm,stat,symlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {Readable} from 'node:stream'
import test from 'node:test'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {loadHarness} from './harness.mjs'
import {createIntake} from './intake.mjs'
import {labScope} from './lab-scope.mjs'

async function fixture(t,id='sample',git=false){
  const base=await realpath(await mkdtemp(join(tmpdir(),'maoe-lab-')))
  t.after(()=>rm(base,{recursive:true,force:true}))
  const folder=join(base,id),home=join(folder,'home'),data=join(home,'.maoe-independent')
  const env={HOME:home,MAOE_LAB_ID:id,MAOE_LAB_PORT:'27123',
    DSH_HOME:join(data,'profile'),MAOE_DELIVERY_DIR:join(data,'records')}
  for(const p of [folder,home,data,env.DSH_HOME,env.MAOE_DELIVERY_DIR])await mkdir(p,{mode:0o700})
  const root=join(base,'example')
  await mkdir(root)
  await writeFile(join(root,'source.js'),'export const visible = "only in '+id+'"')
  if(git){
    function run(...args){
      execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null','-c','user.name=Test',
        '-c','user.email=fixture@example.invalid','-c','commit.gpgSign=false',...args],{
        cwd:root,env:{HOME:home,PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'}})
    }
    run('init','-q')
    run('add','source.js')
    run('commit','-qm','fixture')
  }
  const cfg={root,id,name:'Fixture',group:'Test',origin:'local',include:['source.js'],
    references:[],rules:'single project',focus:'isolation'}
  const registry=createIntake(join(data,'intake'))
  await registry.register(cfg)
  const st=await stat(root),binding=join(folder,'binding.json')
  const record={id,port:27123,identity:st.dev+'-'+st.ino}
  await writeFile(binding,JSON.stringify(record),{mode:0o600})
  return {id,root,env,base,cfg,binding,record,registry}
}

test('main window keeps ordinary routing, malformed or mismatched lab settings fail closed',async t=>{
  assert.equal(await labScope({}),null)
  const {env,binding,record}=await fixture(t)
  for(const extra of [{MAOE_LAB_ID:''},{MAOE_LAB_ID:'../sample'},{MAOE_LAB_ID:'maoe'},
    {MAOE_LAB_ID:'other'},{MAOE_LAB_PORT:'27124'},{DSH_HOME:env.HOME},{MAOE_DELIVERY_DIR:env.HOME},
    {MAOE_ARK_PROFILE:'1'},{MAOE_LOCAL:'1'},{MAOE_LAB_MODELS:'yes'}]){
    await assert.rejects(labScope({...env,...extra}),{code:'SCOPE'})
  }
  await writeFile(binding,JSON.stringify({...record,identity:'0-0'}))
  await assert.rejects(labScope(env),{code:'SCOPE'})
})

test('one live project per private home, no inherited picker, second registration disables the instance',async t=>{
  const f=await fixture(t)
  const lab=await labScope(f.env)
  assert.deepEqual(lab.roots,[f.root])
  const list=()=>lab.intake.request({action:'catalog'})
  assert.deepEqual((await list()).projects.map(p=>p.id),[f.id])
  assert.equal((await lab.intake.request({action:'open',id:f.id})).ready,true)
  await assert.rejects(lab.intake.request({action:'open',id:'other'}),{code:'SCOPE'})
  const other=join(f.base,'other')
  await mkdir(other)
  await writeFile(join(other,'source.js'),'// other')
  await f.registry.register({...f.cfg,id:'other',root:other})
  await assert.rejects(list(),{code:'CHANGED'})
  await assert.rejects(labScope(f.env),{code:'SCOPE'})
})

test('only one Git root is available to research, no public searches or command access after a swap',async t=>{
  const a=await fixture(t,'alpha',true),b=await fixture(t,'beta',true)
  const first=await labScope(a.env),second=await labScope(b.env)
  assert.notEqual(first.dir,second.dir)
  assert.deepEqual(first.roots,[a.root])
  const collect=root=>first.collect('Review\n'+root,second.roots,{signal:new AbortController().signal})
  const report=await collect(a.root)
  assert.equal(report.fetched,0)
  assert.match(JSON.stringify(report.sources),/only in alpha/)
  await assert.rejects(collect(b.root),{code:'SCOPE'})
  const room=first.service({command:()=>assert.fail('no stale access'),request:()=>assert.fail('no stale access')})
  await rename(a.root,a.root+'-saved')
  await mkdir(a.root)
  await assert.rejects(room.request({action:'list'}),{code:'CHANGED'})
  await assert.rejects(room.command('recent'),{code:'CHANGED'})
  await assert.rejects(labScope(a.env),{code:'SCOPE'})
  await second.verify()
})

test('retired, linked and changed registrations never grant model or tool execution',async t=>{
  const f=await fixture(t)
  const lab=await labScope(f.env)
  const blocked=await lab.engine(()=>assert.fail('no CLI probes or profile access'))
  assert.equal(blocked.profiles.some(p=>p.ready),false)
  await assert.rejects(blocked.dispatch('codex','offline'),{code:'ROUTES'})
  const enabled=await labScope({...f.env,MAOE_LAB_MODELS:'1'})
  const engine=await enabled.engine(async()=>({
    profiles:[],project:async(id,{invoke})=>{
      await f.registry.update(f.id,'park')
      return invoke('read_file',{})
    }
  }))
  await assert.rejects(engine.project('codex',{invoke:()=>assert.fail('no tools after revocation')}),{code:'CHANGED'})
  await assert.rejects(labScope(f.env),{code:'SCOPE'})
  await f.registry.update(f.id,'restore')
  await rename(f.binding,f.binding+'.old')
  await symlink(f.binding+'.old',f.binding)
  await assert.rejects(labScope(f.env),{code:'SCOPE'})
})

test('a modified include cannot expand the project boundary after registration',async t=>{
  const f=await fixture(t)
  const lab=await labScope(f.env)
  const file=join(f.env.HOME,'.maoe-independent','intake','projects',f.id,'project.json')
  const p=JSON.parse(await readFile(file,'utf8'))
  await writeFile(file,JSON.stringify({...p,include:['../outside']}))
  await assert.rejects(lab.intake.request({id:f.id,action:'open'}),{code:'CHANGED'})
  await assert.rejects(labScope(f.env),{code:'SCOPE'})
})

const bin=fileURLToPath(new URL('../native/runtime/node_modules/.bin/dsh',import.meta.url))
test('DSH plugin isolates the owner APIs and denies all platform and media actions in a lab',
  {skip:!existsSync(bin)&&'requires bundled DSH'},async t=>{
    const f=await fixture(t,'beta',true)
    // Load the actual plugin from its bound checkout. The DSH host's cwd
    // does not need to be the tool directory.
    const tool=join(dirname(f.binding),'tool'),entry=join(tool,'native','index.mjs')
    await mkdir(dirname(entry),{recursive:true})
    await copyFile(new URL('../native/index.mjs',import.meta.url),entry)
    await symlink(new URL('./',import.meta.url),join(tool,'web'),'dir')
    const {apply}=await import(pathToFileURL(entry))
    await assert.rejects(apply({}),{code:'SCOPE'})
    const vars={...f.env,MAOE_DSH_BIN:bin,MAOE_LAB_MODELS:'0',MAOE_ARK_PROFILE:'0',MAOE_LOCAL:'0'}
    for(const [key,value] of Object.entries(vars)){
      const old=process.env[key]
      t.after(()=>{if(old===undefined)delete process.env[key];else process.env[key]=old})
      process.env[key]=value
    }
    const {Context,load}=await loadHarness(bin)
    const root=new Context()
    t.after(()=>root.fiber.dispose())
    await root.plugin((await load('dsh-storage')).default)
    await root.plugin(await load('dsh-storage-json'),{root:join(f.base,'store')})
    await root.plugin(await load('dsh-storage-domain'),{backend:'json'})
    await root.plugin((await load('dsh-jobs-local')).default,{})
    await root.plugin((await load('dsh-skill')).default,{})
    const host='127.0.0.1:'+f.env.MAOE_LAB_PORT,origin='http://'+host
    let route
    await root.plugin({name:'lab-test',inject:['jobs','skills','storage'],async apply(ctx){
      const child=Object.create(ctx)
      Object.defineProperties(child,{
        commands:{value:{register(){}}},
        webServer:{value:{getOrigin:()=>origin,register:r=>{route=r;return ()=>{}}}}
      })
      await apply(child)
    }})
    assert.ok(route)
    async function ask(service,body={action:'list'},owner=true){
      const req=Readable.from([Buffer.from(JSON.stringify(body))])
      Object.assign(req,{url:'/maoe/api/'+service,method:'POST',setTimeout(){},
        headers:{host,origin,'x-maoe-request':service,'content-type':'application/json'}})
      const result={}
      const res={writeHead:code=>{result.code=code},end:data=>{if(data)result.data=JSON.parse(data)}}
      await route.handler(req,res,owner?{principal:{kind:'owner'}}:null)
      return result
    }
    assert.equal((await ask('projects',{},false)).code,403)
    const r=await ask('projects')
    assert.equal(r.code,200)
    assert.equal(r.data.picker,false)
    assert.equal(r.data.projects.length,1)
    assert.equal(r.data.profiles.some(p=>p.ready),false)
    assert.equal((await ask('projects',{action:'pick'})).code,400)
    for(const endpoint of ['cards','speech','media'])assert.equal((await ask(endpoint)).code,503)
    const intake=await ask('intake',{action:'catalog'})
    assert.deepEqual(intake.data.projects.map(p=>p.id),[f.id])
    await f.registry.update(f.id,'park')
    assert.equal((await ask('projects')).data.error,'CHANGED')
  })
