import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {realpath,mkdtemp,mkdir,writeFile,readdir,rm,symlink,readFile,rename,cp} from 'node:fs/promises'
import {dirname,join} from 'node:path'
import {tmpdir} from 'node:os'
import {buildRegistered,auditRegisteredPair,previewRegisteredPair} from './registered-build.mjs'
import {buildPreview} from './composition-build.mjs'
import {projectProof,boundLocalImports} from './project-proof.mjs'
import {directory} from './lab-entry.mjs'
import {digest} from './studio-delegate.mjs'
import {face} from '../adapters/douyin/offline-face.mjs'

const food='src/components/cherry-cookie-panel.tsx',child='src/ui/cookie-view.ts'
const index='src/config/layout/index.ts',table='src/config/layout/rows.json'
const page='src/page.ts',routing='config/card-routing.json'
async function setup(t,more={}){
  const store=await mkdtemp(join(await realpath(tmpdir()),'surface-'))
  t.after(()=>rm(store,{force:true,recursive:true}))
  const root=join(store,'project')
  await mkdir(root,{mode:0o700})
  const git=(...args)=>execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null',...args],{
    cwd:root,env:{HOME:store,PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_CONFIG_NOSYSTEM:'1',GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0'}})
  git('init','-q','--template=','--initial-branch=main')
  const data={
    [page]:"export const n=1",
    'config/index.ts':'export default {}','package.json':'{}',
    [routing]:'{"cardData":{"serviceDomain":"open"}}',
    'opencard/package.json':'{}','opencard/pnpm-lock.yaml':'lockfileVersion: "9.0"',
    'opencard/config/index.ts':'export default {}',
    'opencard/src/view.tsx':'export const view = <div/>',
    ...more
  }
  async function put(k,v){
    await mkdir(dirname(join(root,k)),{recursive:true})
    await writeFile(join(root,k),v)
  }
  for(const [k,v] of Object.entries(data))await put(k,v)
  git('add','.')
  git('-c','user.name=Test','-c','user.email=test@example.invalid','-c','commit.gpgSign=false','commit','-q','-m','test')
  const profile={id:'card_1234567_ext',identity:await directory(root),root,
    include:['src','config','package.json','opencard',...(more['shared/rows.ts']?['shared']:[])],parked:false}
  const proof=await projectProof(profile)
  const input={base:proof.version,buildInputs:['opencard/config/index.ts']}
  const noop=async()=>{}
  const calls=[]
  const props={profile,store,release:'a'.repeat(40),guard:noop,verifyRelease:noop,
    verifyRemote:async()=>({verified:true,repository:12,created:false}),
    compile:opts=>buildPreview({...opts,adapter:{buildH5:async({root})=>{
      calls.push('landing')
      for(const name of ['node_modules','.maoe-h5','dist'])await mkdir(join(root,name))
      const dist=join(root,'dist')
      await writeFile(join(dist,'index.html'),'<main>synthetic</main>')
      return {ok:true,code:'OK',dist,dependencies:digest('landing')}
    },face:{...face,compile:async args=>{
      calls.push('face')
      assert.equal(args.source,join(root,'opencard'))
      assert.deepEqual(args.routing,{cardType:'interest',serviceDomain:'open'})
      assert.deepEqual((await readdir(args.root)).sort(),['config','package.json','pnpm-lock.yaml','src'])
      for(const name of ['node_modules','.maoe-h5','dist'])await mkdir(join(args.root,name))
      const dist=join(args.root,'dist')
      for(const k of ['app.json','card.js','card.ttml','card.json'])await writeFile(join(dist,k),'{}')
      return {ok:true,code:'OK',dist,dependencies:digest('deps')}
    }}}})
  }
  const pin=(from,path)=>({from,path,sha256:digest(data[path])})
  return {profile,proof,pin,put,calls,root,props,input,
    go:(v,options={})=>buildRegistered({...props,...options,input:{...input,...v}})}
}

async function pairFixture(t,{cross=false,locked=false}={}){
  const extras=locked?{
    'opencard/package.json':'{"dependencies":{"demo":"1.0.0"}}',
    'opencard/pnpm-lock.yaml':JSON.stringify({lockfileVersion:'9.0',
      importers:{'.':{dependencies:{demo:{specifier:'1.0.0',version:'1.0.0'}}}},
      packages:{'demo@1.0.0':{resolution:{integrity:'sha512-'+Buffer.alloc(64,9).toString('base64')}},
        'unused@1.0.0':{resolution:{integrity:'sha512-'+Buffer.alloc(64,8).toString('base64')}}},
      snapshots:{'demo@1.0.0':{},'unused@1.0.0':{}}})
  }:{}
  const {props,input:source,go,calls,put}=await setup(t,extras)
  const landing=await go()
  const first=await go({confirm:landing.seal})
  const options=cross?{release:'b'.repeat(40)}:{}
  if(locked){
    // Only run the real offline plan. The synthetic archive is never fetched.
    options.publicPackages=true
    options.compile=async opts=>({...await props.compile({...opts,publicPackages:false}),
      packages:{ok:true,code:'ASSEMBLED',count:1,packages:2,skipped:1,verified:1,bytes:200}})
  }
  const face=await go({surface:'face'},options)
  const second=await go({surface:'face',confirm:face.seal},options)
  assert.deepEqual(calls,['landing','face'])
  calls.length=0
  const input={source,landing:landing.seal,face:face.seal}
  const forbidden=()=>assert.fail('audit started an external action')
  const audit=(value={},options={})=>auditRegisteredPair({...props,input:{...input,...value},
    verifyRemote:forbidden,compile:forbidden,...options})
  const preview=(release,overrides={})=>previewRegisteredPair({...props,input,release,
    verifyRemote:forbidden,compile:forbidden,...overrides})
  return {first,second,props,calls,put,input,audit,preview,go}
}

test('pair preview: advances only missing surfaces and never borrows an old approval',async t=>{
  const {preview,input,props,go,calls}=await pairFixture(t,{cross:true})
  const buildRoot=join(props.store,'builds')
  const initial=await readdir(buildRoot)
  const release='c'.repeat(40)
  const both=await preview(release)
  assert.equal(both.status,'preview')
  assert.equal(both.history.pair,'CROSS_RELEASE')
  assert.equal(both.history.artifactVerified,true)
  assert.equal(both.artifactVerified,false)
  assert.equal(both.readOnly,true)
  for(const k of ['authorized','built','accepted','canAccept','device','platform'])assert.equal(both[k],false)
  for(const surface of ['landing','face']){
    assert.equal(both[surface].state,'MISSING')
    assert.notEqual(both[surface].seal,input[surface])
    assert.equal(both[surface].seal,(await go({surface},{release})).seal)
    assert.equal(JSON.stringify(both).includes(input[surface]),false)
  }
  assert.equal(both.face.packages,'installed')
  assert.deepEqual(await readdir(buildRoot),initial)
  assert.deepEqual(calls,[])
  await assert.rejects(go({confirm:input.landing},{release}),{code:'APPROVAL'})
  const first=await go({confirm:both.landing.seal},{release})
  const next=await preview(release)
  assert.equal(next.landing.state,'VERIFIED')
  assert.equal(next.landing.files,1)
  assert.equal(Object.hasOwn(next.landing,'seal'),false)
  assert.deepEqual(next.face,both.face)
  assert.equal(next.artifactVerified,false)
  const forbidden=()=>assert.fail('duplicate request got past the local reservation')
  await assert.rejects(go({confirm:both.landing.seal},{release,verifyRemote:forbidden}),{code:'BUILD_REPLAYED'})
  await go({surface:'face',confirm:next.face.seal},{release})
  const done=await preview(release)
  assert.equal(done.status,'checked')
  assert.equal(done.artifactVerified,true)
  assert.equal(done.face.state,'VERIFIED')
  assert.equal(done.face.files,4)
  assert.equal(Object.hasOwn(done.face,'seal'),false)
  assert.equal(done.next,'VERIFY_RUNTIME')
  assert.equal(done.accepted,false)
  assert.deepEqual(calls,['landing','face'])
  let checks=0
  await assert.rejects(preview(release,{verifyRelease:async()=>{
    if(++checks===2)await writeFile(join(first.build.directory,'index.html'),'changed')
  }}),{code:'ARTIFACT_CHANGED'})
})

test('pair preview: public mode is an offline plan and cannot be swapped after confirmation',async t=>{
  const {preview,input,go,calls,props}=await pairFixture(t,{locked:true})
  const release='c'.repeat(40)
  const r=await preview(release)
  assert.equal(r.face.packages,'public-locked')
  assert.equal(r.face.packageCount,1)
  const single=await go({surface:'face'},{release,publicPackages:true})
  assert.equal(single.seal,r.face.seal)
  assert.deepEqual(calls,[])
  for(const v of [{confirm:r.face.seal},{surface:'landing'},{publicPackages:true},
    {source:{...input.source,confirm:r.landing.seal}},{source:{...input.source,surface:'face'}}]){
    await assert.rejects(preview(release,{input:{...input,...v}}),{code:'INPUT'})
  }
  const other=await go({surface:'face'},{release})
  assert.notEqual(other.seal,r.face.seal)
  await go({surface:'face',confirm:other.seal},{release})
  await assert.rejects(preview(release),{code:'BUILD_CONFLICT'})
  await assert.rejects(go({surface:'face',confirm:r.face.seal},{release,publicPackages:true,
    verifyRemote:()=>assert.fail('conflict reached network')}),{code:'BUILD_CONFLICT'})
  assert.deepEqual(calls,['face'])
  assert.equal((await readdir(join(props.store,'builds'))).length,3)
})

test('pair preview: capacity must cover both missing surfaces before offering either',async t=>{
  const {props,preview,first,calls}=await pairFixture(t)
  const folder=join(props.store,'builds')
  const c=JSON.parse(await readFile(join(first.receipt,'intent.json')))
  for(let i=0;i<125;i++){
    const seal=digest('other'+i)
    const dir=join(folder,'baseline-'+seal)
    await mkdir(dir,{mode:0o700})
    await writeFile(join(dir,'intent.json'),JSON.stringify({...c,seal,candidate:digest('other')}),{mode:0o600})
  }
  await assert.rejects(preview('c'.repeat(40)),{code:'BUILD_CAPACITY'})
  assert.deepEqual(calls,[])
  assert.equal((await readdir(folder)).length,127)
})

test('pair preview: retained input is local and bound to both seals, never a reconstruction',async t=>{
  const {first,second,preview,input,audit,props,calls}=await pairFixture(t)
  const file=side=>join(side.receipt,'maoe-source-v1.json')
  const request={...input,source:'retained'}
  const release='c'.repeat(40)
  const archived=await readFile(file(first))
  assert.deepEqual(JSON.parse(archived),{seal:input.landing,source:input.source})
  const explicit=await preview(release)
  const recover=opts=>preview(release,{input:request,...opts})
  const restored=await recover()
  assert.deepEqual(restored,explicit)
  for(const raw of [props.profile.root,input.source.buildInputs[0],input.source.base,input.landing])
    assert.equal(JSON.stringify(restored).includes(raw),false)
  await assert.rejects(audit(request),{code:'INPUT'})
  let checks=0
  await assert.rejects(recover({verifyRelease:async()=>{
    if(++checks===2)await writeFile(file(first),archived)
  }}),{code:'SOURCE_UNPROVEN'})
  await writeFile(file(first),JSON.stringify({seal:input.landing,source:{...input.source,confirm:input.face}}))
  await assert.rejects(recover(),{code:'SOURCE_UNPROVEN'})
  await rm(file(first))
  await assert.rejects(recover(),{code:'SOURCE_REQUIRED'})
  await symlink(file(second),file(first))
  await assert.rejects(recover(),{code:'SOURCE_UNPROVEN'})
  await rm(file(first))
  await rm(file(second))
  assert.deepEqual(await preview(release),explicit)
  assert.deepEqual(calls,[])
})

test('pair: verifies both bytes against current input without confirmation, compilation or acceptance',async t=>{
  const {audit,input,first,second,props,calls}=await pairFixture(t)
  const builds=join(props.store,'builds')
  const before=await readdir(builds)
  const r=await audit()
  assert.equal(r.status,'checked')
  assert.equal(r.pair,'CURRENT_RELEASE')
  assert.equal(r.sealRecomputed,true)
  assert.equal(r.artifactVerified,true)
  assert.equal(r.dependenciesRechecked,false)
  assert.equal(r.landing.files,1)
  assert.equal(r.face.files,4)
  for(const k of ['accepted','authorized','built','device','platform'])assert.equal(r[k],false)
  for(const s of [first.receipt,second.receipt,props.profile.id,input.landing,input.source.base])
    assert.equal(JSON.stringify(r).includes(s),false)
  assert.equal((await audit({},{release:'b'.repeat(40)})).pair,'HISTORICAL_RELEASE')
  assert.deepEqual(await readdir(builds),before)
  assert.deepEqual(calls,[])
  await assert.rejects(audit({face:input.landing}),{code:'INPUT'})
  await assert.rejects(audit({landing:input.face,face:input.landing}))
  for(const v of [{confirm:input.face},{root:props.store},{surface:'face'},{publicPackages:true},
    {source:{...input.source,confirm:input.landing}},{source:{...input.source,surface:'face'}}]){
    await assert.rejects(audit(v),{code:'INPUT'})
  }
})

test('pair: old random dir and different releases stay historical, duplicate seal fails closed',async t=>{
  const {audit,first,props}=await pairFixture(t,{cross:true})
  const dir=join(props.store,'builds','baseline-Qux123')
  await rename(first.receipt,dir)
  const p=join(dir,'receipt.json')
  const receipt=JSON.parse(await readFile(p))
  receipt.build.directory=receipt.build.directory.replace(first.receipt,dir)
  await writeFile(p,JSON.stringify(receipt))
  const r=await audit()
  assert.equal(r.pair,'CROSS_RELEASE')
  assert.equal(r.next,'REVIEW_RELEASE_GAP')
  assert.equal(r.accepted,false)
  await cp(dir,first.receipt,{recursive:true})
  await assert.rejects(audit(),{code:'BUILD_UNPROVEN'})
})

test('pair: public lock is only planned locally, stale package counters do not qualify',async t=>{
  const {audit,second}=await pairFixture(t,{locked:true})
  const result=await audit()
  assert.equal(result.artifactVerified,true)
  assert.equal(result.dependenciesRechecked,false)
  const path=join(second.receipt,'receipt.json')
  const r=JSON.parse(await readFile(path))
  r.build.packages.verified=0
  await writeFile(path,JSON.stringify(r))
  await assert.rejects(audit(),{code:'EVIDENCE'})
})

// Both altered values satisfy the receipt's numeric bounds, but disagree
// with the actual offline plan. The verified archive count stays unchanged.
for(const [key,value] of [['packages',3],['skipped',0]]){
  test('pair: public lock rejects a plausible but incorrect '+key+' count',async t=>{
    const {audit,second,calls}=await pairFixture(t,{locked:true})
    const path=join(second.receipt,'receipt.json')
    const receipt=JSON.parse(await readFile(path))
    receipt.build.packages[key]=value
    const bytes=JSON.stringify(receipt)
    await writeFile(path,bytes)
    await assert.rejects(audit(),{code:'EVIDENCE'})
    assert.deepEqual(calls,[])
    assert.equal(await readFile(path,'utf8'),bytes)
  })
}

test('pair: legacy reservations cannot qualify as a current release',async t=>{
  const {audit,first,props}=await pairFixture(t)
  const legacy=join(props.store,'builds','baseline-Ran123')
  await rename(first.receipt,legacy)
  const p=join(legacy,'receipt.json')
  const old=JSON.parse(await readFile(p))
  old.build.directory=old.build.directory.replace(first.receipt,legacy)
  await writeFile(p,JSON.stringify(old))
  assert.equal((await audit()).pair,'HISTORICAL_RELEASE')
})

test('pair: reject altered evidence selection before opening any proposed extra files',async t=>{
  const {audit,input}=await pairFixture(t)
  await assert.rejects(audit({source:{...input.source,supplement:['missing.json']}}),{code:'SEAL_MISMATCH'})
})

test('pair: recheck input and actual bytes across controller verification',async t=>{
  const {audit,first,put}=await pairFixture(t)
  const artifact=join(first.build.directory,'index.html'),original=await readFile(artifact)
  let checks=0
  await assert.rejects(audit({},{verifyRelease:async()=>{
    if(++checks===2)await writeFile(artifact,Buffer.alloc(original.length,65))
  }}),{code:'ARTIFACT_CHANGED'})
  await writeFile(artifact,original)
  checks=0
  await assert.rejects(audit({},{verifyRelease:async()=>{
    if(++checks===2)await put(page,'export const n=3')
  }}),{code:'CHANGED'})
})

test('pair: installed controller CLI only checks the linked lab, holds busy slots and never confirms',async t=>{
  const {props,input:source,go}=await setup(t)
  const owner=props.store,id=props.profile.id
  const dir=join(owner,'.maoe-labs',id),home=join(dir,'home'),tool=join(dir,'tool')
  const controller=join(owner,'controller'),store=join(home,'.maoe-independent')
  const env={HOME:owner,PATH:'/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin',
    GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_NOSYSTEM:'1',GIT_ALLOW_PROTOCOL:'file',GIT_TERMINAL_PROMPT:'0'}
  const git=(cwd,...args)=>execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null',...args],
    {cwd,env,encoding:'utf8'}).trim()
  const write=async(path,data)=>{
    await mkdir(dirname(path),{recursive:true,mode:0o700})
    await writeFile(path,JSON.stringify(data),{mode:0o600})
  }
  // An isolated, tracked synthetic release built from the actual controller sources.
  for(const folder of ['tools','web','adapters/douyin']){
    const from=fileURLToPath(new URL('../'+folder+'/',import.meta.url))
    await mkdir(join(controller,folder),{recursive:true,mode:0o700})
    for(const entry of await readdir(from,{withFileTypes:true})){
      if(!entry.isFile()||!(/^(?:lab|composed_ui)\.py$/.test(entry.name)||
        (entry.name.endsWith('.mjs')&&!entry.name.endsWith('.test.mjs'))))continue
      await writeFile(join(controller,folder,entry.name),await readFile(join(from,entry.name)))
    }
  }
  git(controller,'init','-q','--template=','--initial-branch=main')
  git(controller,'add','.')
  git(controller,'-c','user.name=Test','-c','user.email=fixture@example.invalid','commit','-qm','fixture')
  const release=git(controller,'rev-parse','HEAD')
  git(controller,'update-ref','refs/maoe/releases/'+release,release)
  const branch='lab/'+'a'.repeat(16)
  const binding={id,identity:props.profile.identity,controller,port:25001}
  await write(join(dir,'binding.json'),{...binding,branch,base:release})
  await write(join(owner,'.maoe-independent/accounts',id+'.json'),binding)
  for(const base of [owner,home]){
    await write(join(base,'.maoe-independent/intake/projects',id,'project.json'),{...props.profile,references:[]})
  }
  await mkdir(join(home,'tmp'),{mode:0o700})
  git(dir,'clone','-q','--no-hardlinks','--template=',controller,tool)
  git(tool,'switch','-qc',branch)
  const input={source}
  for(const surface of ['landing','face']){
    const {seal}=await go({surface},{release,store})
    await go({surface,confirm:seal},{release,store})
    input[surface]=seal
  }
  const run=(payload,status,mode='--audit-pair')=>{
    const p=spawnSync('/usr/bin/python3',['-IB','tools/lab.py','build',id,'--release',release,mode],
      {cwd:controller,env,input:JSON.stringify(payload),encoding:'utf8',timeout:60000})
    assert.equal(p.status,status,p.stdout+' '+p.stderr)
    const result=JSON.parse(p.stdout)
    assert.equal(result.readOnly,true)
    assert.equal(result.accepted,false)
    assert.equal(result.modelCalls,0)
    return result
  }
  const before=await readdir(join(store,'builds'))
  assert.equal(run(input,0).pair,'CURRENT_RELEASE')
  const planned=run({...input,source:'retained'},0,'--preview-pair')
  assert.equal(planned.status,'checked')
  assert.equal(planned.artifactVerified,true)
  assert.equal(planned.next,'VERIFY_RUNTIME')
  assert.equal(run({...input,confirm:input.face},2,'--preview-pair').code,'INPUT')
  const engineerAudit=()=>spawnSync('/usr/bin/python3',
    ['-IB','tools/lab.py','engineer',id,'--audit-engineering',digest('unissued')],
    {cwd:controller,env,input:'{"project":true}',encoding:'utf8',timeout:30000})
  // Keep the tool on the right commit and change only its registration.
  await write(join(dir,'binding.json'),{...binding,branch,base:'b'.repeat(40)})
  const mismatch=spawnSync('/usr/bin/python3',['-IB','tools/lab.py','build',id,'--release',release,'--audit-pair'],
    {cwd:controller,env,input:JSON.stringify(input),encoding:'utf8',timeout:30000})
  assert.equal(mismatch.status,1)
  assert.equal(mismatch.stdout,'')
  assert.equal(engineerAudit().status,1)
  await write(join(dir,'binding.json'),{...binding,branch,base:release})
  // A clean-looking index can hide an edited tool. Both paths must refuse it.
  git(tool,'update-index','--assume-unchanged','tools/lab.py')
  const old=await readFile(join(tool,'tools/lab.py'))
  await writeFile(join(tool,'tools/lab.py'),'# masked edit')
  assert.equal(git(tool,'status','--porcelain'),'')
  assert.equal(run(input,2).code,'CONTROLLER_CHANGED')
  const blocked=engineerAudit()
  assert.equal(blocked.status,1)
  assert.ok(blocked.stdout,blocked.stderr)
  assert.equal(JSON.parse(blocked.stdout).code,'CONTROLLER_CHANGED')
  await writeFile(join(tool,'tools/lab.py'),old)
  git(tool,'update-index','--no-assume-unchanged','tools/lab.py')
  assert.equal(run({...input,confirm:input.landing},2).code,'INPUT')
  const marker=join(store,'engineering/active.json')
  await write(marker,{pid:process.pid})
  assert.equal(run(input,2).code,'BUSY')
  assert.equal(run(input,2,'--preview-pair').code,'BUSY')
  await rm(marker)
  git(tool,'switch','-qc','wrong-branch')
  assert.equal(run(input,2).code,'CONTROLLER_CHANGED')
  git(tool,'switch','-q',branch)
  await writeFile(join(tool,'drift'),'synthetic')
  assert.equal(run(input,2).code,'CONTROLLER_CHANGED')
  assert.deepEqual(await readdir(join(store,'builds')),before)
})

test('pair: rejects changed H5, TT, foreign folders and inconsistent evidence',async t=>{
  const {audit,first,second,props}=await pairFixture(t)
  for(const [side,file] of [[first,'index.html'],[second,'card.ttml']]){
    const p=join(side.build.directory,file), original=await readFile(p)
    await writeFile(p,Buffer.alloc(original.length,65))
    await assert.rejects(audit(),{code:'ARTIFACT_CHANGED'})
    await writeFile(p,original)
  }
  const receipt=join(second.receipt,'receipt.json'), old=await readFile(receipt)
  for(const diff of [{files:2},{bytes:10},{directory:first.build.directory},{extra:true}]){
    const r=JSON.parse(old)
    Object.assign(r.build,diff)
    await writeFile(receipt,JSON.stringify(r))
    await assert.rejects(audit())
    await writeFile(receipt,old)
  }
  await assert.rejects(audit({},{profile:{...props.profile,id:'card_7654321_ext'}}))
  await symlink(join(first.build.directory,'index.html'),join(second.build.directory,'foreign'))
  await assert.rejects(audit(),{code:'ARTIFACT_UNPROVEN'})
})

test('pair: refuses stale scope, changes during review, missing and unfinished receipts',async t=>{
  const {first,put,input,audit}=await pairFixture(t)
  await assert.rejects(audit({landing:'c'.repeat(64)}),{code:'BUILD_UNPROVEN'})
  await assert.rejects(audit({source:{base:input.source.base}}))
  await assert.rejects(audit({},{verifyRelease:async()=>{throw Object.assign(Error(),{code:'CONTROLLER_CHANGED'})}}),
    {code:'CONTROLLER_CHANGED'})
  const f=join(first.receipt,'receipt.json')
  const bytes=await readFile(f)
  await rm(f)
  await assert.rejects(audit(),{code:'BUILD_UNPROVEN'})
  await writeFile(f,bytes,{mode:0o600})
  await put(page,'export const n=2')
  await assert.rejects(audit(),{code:'CHANGED'})
})

test('TT face projects one subtree and binds host routing, cannot reuse a landing confirmation',async t=>{
  const {go,calls}=await setup(t)
  const landing=await go()
  const request={surface:'face'}
  const p=await go(request)
  assert.notEqual(p.seal,landing.seal)
  assert.equal(landing.candidate,p.candidate)
  await assert.rejects(go({...request,confirm:landing.seal}),{code:'APPROVAL'})
  const out=await go({...request,confirm:p.seal})
  assert.equal(out.status,'built')
  assert.equal(out.build.files,4)
  assert.equal(out.accepted,false)
  assert.equal(out.platform,false)
  assert.equal(out.projection,p.projection)
  await assert.rejects(go({...request,confirm:p.seal}),{code:'BUILD_REPLAYED'})
  assert.deepEqual(calls,['face'])
  await symlink('card.js',join(out.build.directory,'extra.js'))
  await assert.rejects(face.manifest(out.build.directory))
})
test('surface names and routing are finite and never inferred from missing values',async t=>{
  const {go}=await setup(t,{[routing]:'{}'})
  await assert.rejects(go({surface:'post'}),{code:'INPUT'})
  await assert.rejects(go({surface:'face'}),{code:'FACE_ROUTING'})
  assert.equal((await go()).status,'preview')
})
test('tracked alias chain may supplement local compilation only, never expand inventory',async t=>{
  const {pin,go,profile,proof,put}=await setup(t,{
    [page]:"import Widget from '@/components/cherry-cookie-panel'; export default Widget",
    [food]:"import {count} from '@/ui/cookie-view'; export default function Panel(){return <div>{count}</div>}",
    [child]:'export const count=5'
  })
  const localImports=[pin(page,food),pin(food,child)]
  await assert.rejects(boundLocalImports(profile,proof,localImports))
  const ok=await go({localImports})
  assert.equal(ok.status,'preview')
  assert.equal(ok.files,(await go()).files+2)
  const forged=[pin(page,child)]
  await assert.rejects(go({localImports:forged}),{code:'IMPORT_UNPROVEN'})
  await put(child,'export const count=6')
  localImports[1].sha256=digest('export const count=6')
  await assert.rejects(go({localImports}),{code:'BUILD_TRACKING'})
})
test('a pure erased type needs an unambiguous proven TypeScript source',async t=>{
  const example={
    [page]:"import {list} from './config/layout'; export default list",
    [index]:'import type {Row} from "../../../shared/rows"\nimport rows from "./rows.json"\nexport const list=rows as Row[]',
    [table]:'[{"phase":"demo_user_ready"}]',
    'shared/rows.ts':'export type Row={phase:string}'
  }
  for(const ambiguous of [false,true]){
    const {go,pin}=await setup(t,{...example,...(ambiguous?{'shared/rows.js':'export default null'}:{})})
    const req={localImports:[pin(page,index),pin(index,table)]}
    if(ambiguous)await assert.rejects(go(req),{code:'LOCAL_IMPORT_TYPE_SCOPE'})
    else assert.equal((await go(req)).status,'preview')
  }
})
test('erased table types may use a proven sibling of the card source, never extend the registered tree',async t=>{
  const type='opencard/common-types/rows'
  for(const variant of ['present','missing','conflict','runtime']){
    const {go,pin}=await setup(t,{
      [page]:"import {list} from './config/layout'; export default list",
      [index]:'import '+(variant==='runtime'?'':'type ')+'{Row} from "../../../'+type+'"\n'+
        'import rows from "./rows.json"\nexport const list=rows as Row[]',
      [table]:'[{"phase":"demo_user_ready"}]',
      ...(variant==='missing'?{}:{[type+'.ts']:'export type Row={phase:string}'}),
      ...(variant==='conflict'?{[type+'.js']:'export default false'}:{})
    })
    const req={localImports:[pin(page,index),pin(index,table)]}
    if(variant==='present')assert.equal((await go(req)).status,'preview')
    else await assert.rejects(go(req),e=>e.code.startsWith('LOCAL_IMPORT_'))
  }
})
test('offline palette needs a static side-effect import, Git and a declarations-only sheet',async t=>{
  const from='opencard/src/view.tsx',path='opencard/src/tokens.generated.css'
  for(const [statement,sheet,code] of [
    ["import '@/tokens.generated.css'",'/* @generated */ page { --primary: #123; }',null],
    ["import '@/tokens.generated.css'",'page { --primary: url(./image.png); }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --secret: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --sessionId: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --localUserID: abc; }','LOCAL_IMPORT_SOURCE_POLICY'],
    ["import '@/tokens.generated.css'",'page { --menuBackground: #abc; }',null],
    ["import colors from '@/tokens.generated.css'",'page { --fg: #123; }','IMPORT_UNPROVEN'],
    ["import '@/other.css'",'page { --fg: #123; }','IMPORT_UNPROVEN']
  ]){
    const {go,proof,profile,pin}=await setup(t,{[from]:statement+';export const view=<div/>',[path]:sheet})
    const localImports=[pin(from,path)]
    await assert.rejects(boundLocalImports(profile,proof,localImports))
    if(code)await assert.rejects(go({surface:'face',localImports}),{code})
    else{
      const p=await go({surface:'face',localImports})
      assert.equal(p.status,'preview')
      assert.equal(p.candidate,(await go({localImports})).candidate)
      assert.equal(p.canAccept,false)
    }
  }
})
test('the graphics type exemption is bound to a unique proven card file in the host',async t=>{
  const importer='opencard/src/view.tsx',module='opencard/src/ui/cherry-cookie-view.ts'
  const type='opencard/model-types/fruit'
  for(const present of [true,false]){
    const {go,pin}=await setup(t,{
      [importer]:"import {color} from './ui/cherry-cookie-view'; export const view=<div>{color}</div>",
      [module]:"import type {Fruit} from '../../model-types/fruit'\nexport const color=(f:Fruit)=>f.hue",
      ...(present?{[type+'.ts']:'export type Fruit={hue:string}'}:{})
    })
    const req={surface:'face',localImports:[pin(importer,module)]}
    if(present)assert.equal((await go(req)).status,'preview')
    else await assert.rejects(go(req),{code:'LOCAL_IMPORT_SOURCE_POLICY'})
  }
})
test('one bounded data join with local string formatting is offline only and cannot call arbitrary parameters',async t=>{
  const other='src/config/layout/colors.json'
  const body=[
    'import rows from "./rows.json"; import colors from "./colors.json"',
    'const palette=colors as {items:{id:number,code:string}[]}',
    'export const joined=rows.map(r=>({...r,tint:palette.items.find(c=>c.id===r.id)?.code}))',
    'export function display(label: string | undefined, value: number){',
    ' if (!label) return ""',
    ' if (label.includes("A")) return rows[0].title.replace("{n}", String(value))',
    ' return label',
    '}'
  ].join('\n')
  for(const variant of ['ok','large','untyped','unguarded','callback','repeat','target','inline','wrongType']){
    const data=Array.from({length:variant==='large'?1024:2},(_,i)=>({id:i,title:'A'}))
    const {go,pin,profile,proof}=await setup(t,{
      [page]:"import {joined} from './config/layout'; export default joined",
      [index]:variant==='inline'?body.replace('rows.map','['+'0,'.repeat(1025)+'].map'):
        variant==='untyped'?body.replace('label: string','label: any'):
        variant==='callback'?body.replace('String(value)','()=>value'):
          variant==='repeat'?body.replace('items.find','items.map'):
          variant==='unguarded'?body.replace('if (!label)','if (!value)'):
            variant==='target'?body.replace('rows[0].title.replace','label.replace'):body,
      [table]:JSON.stringify(data),[other]:variant==='wrongType'?'{"items":"blue"}':'{"items":[{"id":0,"code":"blue"}]}'
    })
    const entries=[pin(page,index),pin(index,table),pin(index,other)]
    if(variant==='ok'){
      await assert.rejects(boundLocalImports(profile,proof,entries))
      assert.equal((await go({localImports:entries})).status,'preview')
    }else await assert.rejects(go({localImports:entries}),
      {code:['large','wrongType'].includes(variant)?'LOCAL_IMPORT_DATA_LIMIT':'LOCAL_IMPORT_TABLE_POLICY'})
  }
})
