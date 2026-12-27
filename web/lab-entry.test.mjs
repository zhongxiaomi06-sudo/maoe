import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {copyFile,mkdir,mkdtemp,readdir,realpath,rename,rm,stat,symlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import test from 'node:test'

async function fixture(t,staging=false){
  const base=await realpath(await mkdtemp(join(tmpdir(),'maoe-bound-')))
  t.after(()=>rm(base,{recursive:true,force:true}))
  const id='sample',port=27123
  const folder=join(base,'.maoe-labs',staging?'.new-abc':'',id)
  const home=join(folder,'home'),tool=join(folder,'tool'),root=join(base,'project')
  for(const p of [home,root,...['native','web','tools','adapters/douyin'].map(dir=>join(tool,dir))])
    await mkdir(p,{recursive:true,mode:0o700})
  const modules=async dir=>(await readdir(new URL('../'+dir+'/',import.meta.url),{withFileTypes:true}))
    .filter(p=>p.isFile()&&p.name.endsWith('.mjs')&&!p.name.endsWith('.test.mjs'))
    .map(p=>dir+'/'+p.name)
  for(const file of ['native/launch.mjs','native/index.mjs','tools/intake.mjs',
    ...await modules('adapters/douyin'),...await modules('web')])
    await copyFile(new URL('../'+file,import.meta.url),join(tool,file))
  await writeFile(join(root,'source.js'),'export const value=1')
  const s=await stat(root),record={id,port,identity:s.dev+'-'+s.ino}
  const item={id,name:'Sample',group:'Test',root,include:['source.js'],focus:'scope',
    origin:'local',rules:'only this project',references:[]}
  const env={HOME:home,MAOE_LAB_ID:id,MAOE_LAB_PORT:String(port),MAOE_LAB_MODELS:'0'}
  const run=(args,env,input,checkout=tool)=>spawnSync(process.execPath,[join(checkout,args[0]),...args.slice(1)],{
    cwd:base,env,encoding:'utf8',timeout:5000,input:JSON.stringify(input)
  })
  const intake=(args,vars=env,input)=>run(['tools/intake.mjs',...args],vars,input)
  return {base,id,item,tool,folder,home,env,record,run,intake}
}

test('missing binding cannot turn a project tool into the main launcher, replay server or registry',async t=>{
  const f=await fixture(t)
  for(const env of [{HOME:f.base},f.env]){
    assert.equal(f.run(['native/launch.mjs','--no-open'],env).status,2)
    assert.equal(f.run(['web/server.mjs'],{...env,PORT:'0'}).status,1)
    assert.equal(f.intake(['list'],env).status,1)
    assert.equal(f.intake(['import'],env,[f.item]).status,1)
  }
  assert.equal(existsSync(join(f.home,'.maoe-independent')),false)
  assert.equal(existsSync(join(f.base,'.maoe-independent')),false)
})

test('only the controller staging directory can import one matching project, then private CLI stays scoped',async t=>{
  const f=await fixture(t,true)
  assert.equal(f.intake(['list']).status,1)
  for(const items of [[f.item,f.item],[{...f.item,id:'other'}],[{...f.item,references:['outside']}]])
    assert.equal(f.intake(['import'],f.env,items).status,1)
  const imported=f.intake(['import'],f.env,[f.item])
  assert.equal(imported.status,0,imported.stderr)
  assert.equal(f.intake(['import'],f.env,[f.item]).status,1)
  const binding=join(f.folder,'binding.json')
  const controller=fileURLToPath(new URL('..',import.meta.url)).replace(/\/$/,'')
  await writeFile(binding,JSON.stringify({...f.record,controller}),{mode:0o600})
  const dest=join(f.base,'.maoe-labs',f.id)
  await rename(f.folder,dest)
  const env={...f.env,HOME:join(dest,'home')}
  const run=(args,vars=env)=>f.run(args,vars,undefined,join(dest,'tool'))
  const cli=(args,vars=env)=>run(['tools/intake.mjs',...args],vars)
  // A detached clone cannot create or silently fall back from the owner's
  // shared lock namespace. Model an installed host for the rest of the test.
  assert.equal(cli(['save',f.id]).status,1)
  const master=join(f.base,'.maoe-independent')
  assert.equal(existsSync(master),false)
  await mkdir(master,{mode:0o700})
  const trusted=(key,extra={})=>f.run(['tools/intake.mjs','handoff',key],{...env,...extra},undefined,controller)
  assert.equal(trusted(f.id).status,0)
  assert.equal(trusted('other').status,1)
  assert.equal(trusted(f.id,{MAOE_LAB_MODELS:'1'}).status,1)
  assert.equal(trusted(f.id,{MAOE_LINKED:'1'}).status,1)
  for(const action of ['show','check','save','handoff']){
    const result=cli([action,f.id])
    assert.equal(result.status,0,result.stderr)
    assert.equal(cli([action,'other']).status,1)
  }
  assert.deepEqual(JSON.parse(cli(['list']).stdout).projects.map(p=>p.id),[f.id])
  for(const change of [{HOME:f.base},{MAOE_LAB_ID:'other'},{MAOE_LAB_PORT:'27321'},
    {DSH_HOME:f.base},{MAOE_DELIVERY_DIR:f.base},{MAOE_LAB_MODELS:'true'}]){
    assert.equal(cli(['list'],{...env,...change}).status,1)
    assert.equal(run(['native/launch.mjs','--no-open'],{...env,...change}).status,2)
  }
  for(const flag of ['--local','--ark-profile','--check'])
    assert.equal(run(['native/launch.mjs',flag]).status,2)
  assert.equal(run(['web/server.mjs'],{...env,PORT:'0'}).status,1)
  assert.equal(existsSync(join(env.HOME,'.maoe-independent','profile')),false)
  assert.equal(cli(['register',f.id]).status,1)
  assert.deepEqual(await readdir(master),['project-locks'])
  assert.deepEqual(await readdir(join(master,'project-locks')),[f.record.identity+'.lock'])
  const file=join(dest,'binding.json')
  await rename(file,file+'.bak')
  await symlink(file+'.bak',file)
  assert.equal(cli(['list']).status,1)
})
