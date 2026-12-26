import test from 'node:test'
import assert from 'node:assert/strict'
import {chmod,mkdtemp,mkdir,readFile,realpath,rename,rm,symlink,link,writeFile,readdir} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {createIntake} from './intake.mjs'

async function fixture(t,withLabs=false){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-spaces-')))
  t.after(()=>rm(dir,{force:true,recursive:true}))
  const store=withLabs?join(dir,'.maoe-independent','intake'):join(dir,'local')
  const engine=join(dir,'maoe')
  const api=createIntake(store,engine)
  const path=(id,...parts)=>join(store,'projects',id,...parts)
  const cfg=async id=>{
    const root=join(dir,id)
    await mkdir(join(root,'src'),{recursive:true})
    await writeFile(join(root,'src','main.ts'),'// NEVER_COPY_'+id)
    return {id,root,include:['src'],name:'同名项目',group:'独立组',rules:'仅读',origin:'临时样例',focus:'结构',references:[]}
  }
  const load=id=>api.request({action:'open',id})
  return {api,dir,path,cfg,load,store,engine}
}

async function labFixture(t){
  const ctx=await fixture(t,true)
  const labs=join(ctx.dir,'.maoe-labs')
  await mkdir(labs,{mode:0o700})
  await ctx.api.register(await ctx.cfg('maoe'))
  async function bind(id,port){
    const cfg=await ctx.cfg(id)
    const {version}=await ctx.api.register(cfg)
    const master=JSON.parse(await readFile(ctx.path(id,'project.json')))
    const folder=join(labs,id),home=join(folder,'home')
    await mkdir(home,{recursive:true,mode:0o700})
    const store=join(home,'.maoe-independent','intake')
    const api=createIntake(store,join(folder,'tool'))
    await api.register(cfg)
    const binding=join(folder,'binding.json')
    const pinned={id,port,controller:ctx.engine,identity:master.identity,version,
      branch:'lab/0123456789abcdef',base:'a'.repeat(40)}
    await writeFile(binding,JSON.stringify(pinned),{mode:0o600})
    const path=(...parts)=>join(store,'projects',id,...parts)
    const report=(topic,to='engine')=>api.request({
      action:'report',id,topic,to,version,note:'PRIVATE_'+id+'_DESCRIPTION',
    })
    return {cfg,api,binding,pinned,report,path,home,folder}
  }
  const inbox=async()=>(await ctx.load('maoe')).inbox
  return {...ctx,labs,inbox,a:await bind('aa',20123),b:await bind('bb',20456)}
}

test('component and referral IDs merge once, only the correct host can resolve tickets',async t=>{
  const {api,dir,a,b,inbox}=await labFixture(t)
  const forwarded=await a.report('quality')
  const local=await b.report('speech','project')
  const box=join(dir,'.maoe-independent','component-intake'),key=randomUUID()
  await mkdir(box,{mode:0o700})
  for(const id of [key,forwarded.key])await writeFile(join(box,id+'.json'),JSON.stringify({
    id,category:'speech',status:'recorded',note:'NEVER_EXPOSE'}),{mode:0o600})
  const rows=await inbox()
  assert.equal(rows.length,2)
  assert.equal(rows.find(r=>r.key===forwarded.key).topic,'quality')
  assert.equal((await api.feedback('maoe',key)).topic,'speech')
  assert.equal((await b.api.feedback('bb',local.key)).to,'project')
  assert.doesNotMatch(JSON.stringify(rows),/NEVER_EXPOSE|PRIVATE/)
  await assert.rejects(a.api.feedback('aa',forwarded.key),{code:'FEEDBACK'})
  await assert.rejects(a.api.feedback('aa',local.key),{code:'FEEDBACK'})
  await assert.rejects(api.feedback('maoe',local.key),{code:'FEEDBACK'})
})

test('identical ticket numbers from different registrations are quarantined',async t=>{
  const {api,a,b,inbox}=await labFixture(t)
  const issued=await a.report('tool')
  await b.report('speech')
  const file=issued.key+'.json'
  const data=await readFile(a.path('referrals',file))
  await writeFile(b.path('referrals',file),data,{mode:0o600})
  assert.equal((await inbox()).some(r=>r.key===issued.key),false)
  await assert.rejects(api.feedback('maoe',issued.key),{code:'FEEDBACK'})
})

test('main shows the validated tool baseline and notices project drift without disclosing paths',async t=>{
  const {load,a}=await labFixture(t)
  assert.deepEqual((await load('aa')).tool,{mode:'bound',base:a.pinned.base,aligned:true})
  await writeFile(join(a.cfg.root,'src/main.ts'),'changed')
  assert.equal((await load('aa')).tool.aligned,false)
  await writeFile(a.binding,JSON.stringify({...a.pinned,controller:'other'}))
  assert.deepEqual((await load('aa')).tool,{mode:'unknown'})
})

test('only the MAOE entry combines explicit anonymous referrals, without copying private reports',async t=>{
  const {a,b,path,inbox,api,load}=await labFixture(t)
  const privateReport=await a.report('experience','project')
  assert.deepEqual(await inbox(),[])
  const one=await a.report('context'),two=await b.report('recovery')
  // A damaged private issue body must never be opened to reconstruct an outbound row.
  await writeFile(a.path('issues',privateReport.key+'.json'),'{')
  await writeFile(a.path('issues',one.key+'.json'),'{')
  for(const id of ['aa','bb','maoe']){
    assert.deepEqual(await readdir(path(id,'issues')),[])
    assert.ok(!(await readdir(path(id))).includes('referrals'))
  }
  assert.deepEqual((await load('aa')).inbox,[])
  assert.deepEqual((await load('bb')).inbox,[])
  assert.deepEqual((await b.api.request({action:'open',id:'bb'})).inbox,[])
  await assert.rejects(b.api.request({action:'open',id:'maoe'}))
  await assert.rejects(api.request({action:'open',id:'aa',inbox:true}))
  const rows=await inbox()
  assert.deepEqual(rows.map(r=>r.key).sort(),[one.key,two.key].sort())
  assert.deepEqual(rows.map(r=>r.topic).sort(),['context','recovery'])
  assert.ok(rows[0].at>=rows[1].at)
  for(const row of rows)assert.deepEqual(Object.keys(row).sort(),['at','key','topic'])
  assert.doesNotMatch(JSON.stringify(rows),/PRIVATE|DESCRIPTION|maoe-labs/)
  assert.deepEqual(await inbox(),rows)
  await writeFile(join(a.cfg.root,'src','main.ts'),'// changed in this project only')
  assert.equal((await a.api.update('aa','save')).changed,true)
  assert.deepEqual(await inbox(),rows)
  const direct=await api.request({action:'report',id:'bb',version:b.pinned.version,
    topic:'cost',to:'engine',note:'LOCAL_BODY'})
  assert.deepEqual((await inbox()).map(r=>r.key).sort(),[one.key,two.key,direct.key].sort())
})

test('a mismatched binding, changed directory, suspended or extra project cannot report for another lab',async t=>{
  const {a,b,api,inbox,cfg}=await labFixture(t)
  const first=await a.report('quality'),second=await b.report('context')
  const unaffected=async()=>assert.deepEqual((await inbox()).map(row=>row.key),[second.key])
  const all=async()=>assert.deepEqual((await inbox()).map(row=>row.key).sort(),[first.key,second.key].sort())
  await all()
  for(const patch of [{id:'bb'},{identity:b.pinned.identity},{controller:b.folder},{port:30000},{port:'21111'}]){
    await writeFile(a.binding,JSON.stringify({...a.pinned,...patch}))
    await unaffected()
  }
  await writeFile(a.binding,'{')
  await unaffected()
  await writeFile(a.binding,JSON.stringify(a.pinned))
  const registration=a.path('project.json')
  const local=JSON.parse(await readFile(registration))
  for(const patch of [{parked:true},{id:'bb'},{root:b.cfg.root},{include:['other']},
    {references:['other']},{identity:'0-0'}]){
    await writeFile(registration,JSON.stringify({...local,...patch}))
    await unaffected()
  }
  await writeFile(registration,JSON.stringify(local))
  await api.update('aa','park')
  await unaffected()
  await api.update('aa','restore')
  await all()
  await a.api.register(await cfg('extra'))
  await unaffected()
  await rm(join(a.path(),'..','extra'),{recursive:true})
  await all()
  await rename(a.cfg.root,a.cfg.root+'-old')
  await cfg('aa')
  await unaffected()
})

test('private ownership and canonical paths are checked across the lab, even for linked metadata',async t=>{
  const {a,b,inbox,labs}=await labFixture(t)
  const first=await a.report('tool'),second=await b.report('quality')
  const unaffected=async()=>assert.deepEqual((await inbox()).map(row=>row.key),[second.key])
  for(const dir of [a.folder,a.home,join(a.home,'.maoe-independent'),a.path(),a.path('referrals')]){
    await chmod(dir,0o755)
    await unaffected()
    await chmod(dir,0o700)
    await rename(dir,dir+'-real')
    await symlink(dir+'-real',dir)
    await unaffected()
    await rm(dir)
    await rename(dir+'-real',dir)
  }
  for(const file of [a.binding,a.path('project.json'),a.path('referrals',first.key+'.json')]){
    await chmod(file,0o644)
    await unaffected()
    await chmod(file,0o600)
    await link(file,file+'-linked')
    await unaffected()
    await rm(file+'-linked')
    await rename(file,file+'-original')
    await symlink(file+'-original',file)
    await unaffected()
    await rm(file)
    await rename(file+'-original',file)
  }
  assert.equal((await inbox()).length,2)
  await chmod(labs,0o755)
  assert.deepEqual(await inbox(),[])
  await chmod(labs,0o700)
  assert.equal((await inbox()).length,2)
})

test('a malformed referral cannot smuggle extra fields or block a valid sibling',async t=>{
  const {a,inbox}=await labFixture(t)
  const valid=await a.report('models')
  const expected=await inbox()
  assert.deepEqual(expected.map(row=>row.key),[valid.key])
  for(const override of [{note:'private'},{id:'aa'},{topic:['cost']},{topic:'__proto__'},
    {topic:'other'},{at:'2026-02-31T00:00:00.000Z'},{at:'invalid'},{key:randomUUID()},
    {topic:'x'.repeat(300)}]){
    const key=randomUUID()
    await writeFile(a.path('referrals',key+'.json'),
      JSON.stringify({key,topic:'cost',at:new Date().toISOString(),...override}),{mode:0o600})
  }
  await writeFile(a.path('referrals',randomUUID()+'.json'),'{',{mode:0o600})
  assert.deepEqual(await inbox(),expected)
})
test('an empty, explicitly designated root can reserve its first approved paths before any commit',async t=>{
  const {api,dir,cfg,load}=await fixture(t)
  const p=await cfg('greenfield')
  await rm(join(p.root,'src'),{recursive:true})
  const saved=await api.register(p)
  assert.equal(saved.count,0)
  assert.equal((await api.git(p.id)).head,null)
  assert.deepEqual(await readdir(p.root),['.git'])
  assert.equal((await load(p.id)).count,0)
  await mkdir(join(dir,p.id,'src'))
  await writeFile(join(p.root,'src/main.mjs'),'export const count=0')
  assert.deepEqual((await api.update(p.id,'check')).diff.added,['src/main.mjs'])
})

test('zero registrations and same-name non-Git roots can be onboarded independently',async t=>{
  const {api,cfg,load,path}=await fixture(t)
  assert.deepEqual(await api.request({action:'catalog'}),{projects:[]})
  const a=await cfg('aa'),b=await cfg('bb')
  const one=await api.register(a),two=await api.register(b)
  assert.notEqual(one.version,two.version)
  assert.equal((await api.register(a)).existing,true)
  assert.equal((await load('aa')).ready,true)
  assert.doesNotMatch(JSON.stringify(await load('aa')),/NEVER_COPY|\/bb\//)
  assert.doesNotMatch(await readFile(path('aa','versions',one.version+'.json'),'utf8'),/NEVER_COPY/)
  assert.deepEqual((await readdir(a.root)).sort(),['.git','src'])
  await assert.rejects(api.register({...b,id:'cc'}),{code:'CONFLICT'})
  await assert.rejects(api.register({...a,id:'dd',root:join(a.root,'src')}),{code:'CONFLICT'})
  await assert.rejects(api.register({...a,id:'maoe'}),{code:'SCOPE'})
})
test('paths, hidden configuration, symlinks and hard links cannot grant a source',async t=>{
  const {api,cfg,path}=await fixture(t)
  const a=await cfg('aa'),b=await cfg('bb')
  const f=join(b.root,'src','main.ts'),src=join(a.root,'src')
  await symlink(f,join(src,'external.ts'))
  await link(f,join(src,'hard.ts'))
  for(const name of ['.env.js','credentials.js','secrets.ts','auth.ts','config.js','api-key.js','cookie.json']){
    await writeFile(join(src,name),'fake')
  }
  const r=await api.register(a)
  const list=JSON.parse(await readFile(path('aa','versions',r.version+'.json')))
  assert.deepEqual(list.files.map(f=>f.path),['src/main.ts'])
  assert.equal(list.skipped.linked,2)
  for(const x of ['..','/tmp','../bb','.git','config','node_modules','src/foo']){
    await assert.rejects(api.register({...a,include:[x]}),{code:'INPUT'})
  }
  for(const id of ['..','../aa','aa/../bb','__proto__',{},null])await assert.rejects(api.request({action:'open',id}))
  for(const action of ['start','write','register','save','park','record','listen'])await assert.rejects(api.request({action,id:'aa'}))
  await assert.rejects(api.request({action:'open',id:'aa',root:b.root}))
  await assert.rejects(api.request({action:'catalog',source:true}))
})
test('025 pending migration blocks competing metadata writes and parked adoption requires explicit activation',async t=>{
  const {api,cfg,store,path}=await fixture(t,true)
  const p=await cfg('aa')
  await api.register(p)
  const pending=join(store,'..','registry-migrations','aa','pending')
  await mkdir(pending,{recursive:true,mode:0o700})
  for(const op of ['park','save','handoff','restore'])
    await assert.rejects(api.update('aa',op),{code:'MIGRATION_PENDING'})
  await assert.rejects(api.git('aa',{initialize:true}),{code:'MIGRATION_PENDING'})
  assert.equal((await api.update('aa','check')).changed,false)
  await rm(pending,{recursive:true})
  const record=path('aa','project.json')
  const paused={...JSON.parse(await readFile(record)),parked:true,activationRequired:true}
  await writeFile(record,JSON.stringify(paused))
  await assert.rejects(api.update('aa','restore'),{code:'ACTIVATION_REQUIRED'})
  assert.deepEqual(JSON.parse(await readFile(record)),paused)
})
test('saved versions retain original relative paths, block stale approval and detect tampering',async t=>{
  const {api,cfg,load,path}=await fixture(t)
  const a=await cfg('aa')
  const first=await api.register(a)
  const src=join(a.root,'src')
  await mkdir(join(src,'nested'))
  await writeFile(join(src,'nested','view.js'),'// new')
  await writeFile(join(src,'main.ts'),'// new version')
  const pending=await load('aa')
  assert.equal(pending.ready,false)
  assert.equal(pending.changed,true)
  await assert.rejects(api.request({action:'report',id:'aa',topic:'quality',to:'engine',version:first.version,note:'体验缺失'}),{code:'STALE'})
  const diff=await api.update('aa','check')
  assert.deepEqual(diff.diff,{added:['src/nested/view.js'],removed:[],changed:['src/main.ts']})
  assert.equal((await load('aa')).version,first.version)
  const next=await api.update('aa','save')
  assert.equal((await load('aa')).previous,first.version)
  assert.equal((await load('aa')).ready,true)
  assert.equal((await readdir(path('aa','versions'))).length,2)
  await rm(join(src,'nested','view.js'))
  assert.deepEqual((await api.update('aa','check')).diff.removed,['src/nested/view.js'])
  await writeFile(path('aa','versions',next.version+'.json'),'{}')
  await assert.rejects(load('aa'))
})
test('private report stays with its own project, only explicit classification reaches MAOE',async t=>{
  const {api,cfg,load,store,engine,path}=await fixture(t)
  const a=await api.register(await cfg('aa'))
  await api.register(await cfg('bb'))
  await api.register(await cfg('maoe'))
  const body={action:'report',id:'aa',version:a.version,topic:'recovery',to:'project',note:'PRIVATE_DESCRIPTION'}
  await api.request(body)
  assert.equal((await load('maoe')).inbox.length,0)
  await api.request({...body,to:'engine'})
  assert.equal((await load('aa')).issues.length,2)
  const inbox=(await load('maoe')).inbox
  assert.equal(inbox.length,1)
  assert.deepEqual(Object.keys(inbox[0]).sort(),['at','key','topic'])
  assert.doesNotMatch(JSON.stringify(inbox),/PRIVATE_DESCRIPTION/)
  assert.doesNotMatch(await readFile(path('aa','referrals',inbox[0].key+'.json'),'utf8'),/PRIVATE_DESCRIPTION/)
  assert.deepEqual((await load('bb')).issues,[])
  for(const extra of [{note:'Bearer sample'},{topic:'__proto__'},{path:'any'},{note:'https://private.invalid'}]){
    await assert.rejects(api.request({...body,...extra}))
  }
  const again=createIntake(store,engine)
  assert.equal((await again.request({action:'open',id:'aa'})).issues.length,2)
})
test('a broken registration cannot hide another project or silently grant a new root',async t=>{
  const {api,cfg,path,load}=await fixture(t)
  await api.register(await cfg('aa'))
  await api.register(await cfg('bb'))
  await writeFile(path('aa','project.json'),'{')
  const data=await api.request({action:'catalog'})
  assert.equal(data.unavailable,1)
  assert.deepEqual(data.projects.map(p=>p.id),['bb'])
  assert.equal((await load('bb')).ready,true)
  await assert.rejects(load('aa'))
  await assert.rejects(api.register(await cfg('cc')))
})
test('parking and changing the original root never reassign old history',async t=>{
  const {api,cfg,load}=await fixture(t)
  const a=await cfg('aa')
  await api.register(a)
  const b=await api.register(await cfg('bb'))
  await api.update('aa','park')
  await assert.rejects(load('aa'),{code:'PARKED'})
  assert.equal((await load('bb')).version,b.version)
  assert.equal((await api.request({action:'catalog'})).projects.length,1)
  await api.update('aa','restore')
  assert.equal((await load('aa')).ready,true)
  await rename(a.root,a.root+'-moved')
  await cfg('aa')
  assert.equal((await load('aa')).ready,false)
  await assert.rejects(api.update('aa','save'),{code:'CHANGED'})
})
test('different project locks are independent and identical requests are bounded',async t=>{
  const {api,cfg,store}=await fixture(t)
  for(const id of ['aa','bb'])await api.register(await cfg(id))
  await mkdir(join(store,'.lock-aa'))
  await assert.rejects(api.update('aa','save'),{code:'BUSY'})
  assert.equal((await api.update('bb','check')).changed,false)
})
test('only project-owned evidence can be attached to its exact version, later changes invalidate it',async t=>{
  const {api,cfg,path,load,dir}=await fixture(t)
  const a=await api.register(await cfg('aa'))
  const b=await api.register(await cfg('bb'))
  const f=path('aa','evidence','case.md')
  await writeFile(f,'synthetic fixture')
  await assert.rejects(api.record('aa',b.version,'review','passed','case.md'),{code:'STALE'})
  await assert.rejects(api.record('aa',a.version,'review','passed','../case.md'))
  await symlink(f,path('bb','evidence','case.md'))
  await assert.rejects(api.record('bb',b.version,'review','passed','case.md'))
  await api.record('aa',a.version,'review','failed','case.md')
  assert.equal((await load('aa')).tests[0].valid,true)
  assert.equal((await load('aa')).tests[0].git,'current')
  const refs=join(dir,'aa','.git','refs','remotes','origin')
  await mkdir(refs,{recursive:true})
  await writeFile(join(refs,'main'),'2'.repeat(40)+'\n')
  assert.equal((await load('aa')).tests[0].git,'changed')
  assert.equal((await load('bb')).tests.length,0)
  await writeFile(f,'tampered')
  assert.equal((await load('aa')).tests[0].valid,false)
})
