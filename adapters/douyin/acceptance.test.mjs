import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {lstat,link,mkdir,mkdtemp,readFile,readdir,realpath,rename,rm,symlink,writeFile} from 'node:fs/promises'
import {dirname,join} from 'node:path'
import {tmpdir} from 'node:os'
import {adapter} from './acceptance.mjs'

// Non-production ids are assembled to keep public-source scans unambiguous.
const id=['card','123456789012','ext'].join('_')
const project={platform:'ext',version:1,remoteRoot:'card-app',projectId:id,conversationId:'conv_synthetic_ext'}
const data=raw=>Buffer.from(typeof raw==='string'?raw:JSON.stringify(raw))
function candidate(){
  return new Map([
    ['opencard/src/index.tsx',data("export const face = <Image src='./logo.png'/>")],
    ['opencard/src/logo.png',Buffer.from([1,2,3])],
    ['src/app.config.ts',data("throw Error('not executed'); export default defineAppConfig({pages:['pages/main'],subPackages:[{root:'more',pages:['index']}]})")],
    ['src/pages/main.tsx',data('export default () => null')],
    ['src/more/index.js',data('export default true')],
    ['config/card-routing.json',data({cardType:'post',server_deploy_mode:'none'})],
    ['feed/feed-card.json',data({PlanName:'合成测试',CardBackgroundUrl:'https://fixture.invalid/test.webp'})]
  ])
}

test('matches card ids; writes exclude platform, script, alias and credential paths',()=>{
  assert.ok(adapter.matches(id))
  for(const key of ['other',id+'/foo','card_demo_ext','card__ext',123])assert.equal(adapter.matches(key),false)
  for(const name of ['scripts/pack.sh','scripts/lint.sh','scripts/dev_run.sh','scripts/verify.mjs',
    'scripts/check-routes.js','scripts/validate-feed-card.js','server/scripts/init-mysql-db.js',
    'server/scripts/start-server.js','package.json','opencard/package.json','src/.env.js',
    'server/src/credentials.json','server/src/auth/index.ts','src/scripts/start.js',
    'src/token.ts','src/../scripts/pack.sh','src/Secrets.ts','src/a%2fb.js','src\\foo.ts',
    '.dycard/project.json','src/Package.json','src/key.pem','src/node_modules/pkg/a.ts',
    'src/.git/hooks/a.js','src/babel.config.js'])assert.equal(adapter.protectedPath(name),true,name)
  for(const name of ['src/home.tsx','opencard/src/index.tsx','server/src/api.ts','feed/feed-card.json'])
    assert.equal(adapter.protectedPath(name),false,name)
})

test('design tokens stay private and only exact local style declarations can be bound',async()=>{
  const file='src/styles/tokens.css',valid='/* palette */ :root, page { --accent: #123456; --bg: rgba(3,4,5,.5); --gap:calc(2px + var(--base)); }'
  assert.equal(adapter.protectedPath(file),true)
  assert.equal(await adapter.validateBuildFile(file,Buffer.from(valid)),true)
  const notes='/* source commit '+'abc01234'.repeat(5)+' @media sample env(x) */'
  assert.equal(await adapter.validateBuildFile(file,Buffer.from(notes+valid)),true)
  for(const edge of ['bottom','left','top','right']){
    const sheet=notes+':root{--inset: calc(4px + env(safe-area-inset-'+edge+'));}'
    assert.equal(await adapter.validateBuildFile(file,Buffer.from(sheet)),true)
  }
  for(const header of ['/* password=x */','/* access_token: abc */','/* '+'g'.repeat(40)+' */',
    '/* https://example.invalid */','/* unterminated','/* @media */ @import "x";'])
    assert.equal(await adapter.validateBuildFile(file,Buffer.from(header+valid)),false)
  assert.equal(await adapter.validateBuildFile(file,Buffer.from(':root{--x:"/**/";}')),false)
  assert.equal(await adapter.validateBuildFile('src/token.css',Buffer.from(valid)),false)
  for(const rule of ['--auth: abc','--token: abc','--key:abc','--x:u/**/rl(x)','--x:url("abc")',
    '--x: u\\72l(x)','--x:image-set("a.png")','color:red','--broken:(x','--x:env(foo)',
    '--x:env(safe-area-inset-bottom-bad)','--x:env(safe-area-inset-bottom,url(x))']){
    assert.equal(await adapter.validateBuildFile(file,Buffer.from(':root{'+rule+'}')),false)
  }
  assert.equal(await adapter.validateBuildFile(file,Buffer.from('@import "x";'+valid)),false)
})

test('a missing deployment declaration only allows offline observation after all other checks',async()=>{
  const files=candidate()
  const route='config/card-routing.json'
  files.set(route,data({}))
  assert.equal((await adapter.inspect({files,observation:true})).ok,false)
  assert.equal(await adapter.canObserveLanding(files),true)
  assert.equal(files.get(route).toString(),data({}).toString())
  for(const cfg of [{server_deploy_mode:'unknown'},{isCardTypeUpdating:true}]){
    files.set(route,data(cfg))
    assert.equal(await adapter.canObserveLanding(files),false)
  }
  files.delete(route)
  assert.equal(await adapter.canObserveLanding(files),false)
  files.set(route,data({}))
  files.delete('feed/feed-card.json')
  assert.equal(await adapter.canObserveLanding(files),false)
})

test('offline inspection follows static routes and literal assets only, cannot certify a build or interaction',async()=>{
  const files=candidate()
  const receipt=await adapter.inspect({files})
  assert.ok(receipt.ok,receipt.report)
  assert.deepEqual([receipt.pages,receipt.assets,receipt.external],[3,1,1])
  assert.deepEqual([receipt.verified,receipt.interactive,receipt.device],[false,false,false])
  assert.doesNotMatch(receipt.report,/fixture\.invalid/)
  files.delete('src/app.config.ts')
  files.set('src/app.json',data({pages:['pages/main']}))
  assert.ok((await adapter.inspect({files})).ok)
  files.delete('src/app.json')
  files.set('src/index.tsx',data('export default true'))
  assert.ok((await adapter.inspect({files})).ok)
})
test('asset findings distinguish unresolved, empty and unsafe without disclosing references',async()=>{
  for(const [ref,code] of [['./private.png','ASSET_UNRESOLVED'],['./logo.png','ASSET_EMPTY'],
    ['../../../private.png','ASSET_PATH'],['https://fixture.invalid/private.png?k=v','ASSET_ADDRESS']]){
    const files=candidate()
    files.set('opencard/src/index.tsx',data('export const face=<Image src="'+ref+'"/>'))
    files.set('opencard/src/logo.png',Buffer.alloc(0))
    const result=await adapter.inspect({files})
    assert.equal(result.ok,false)
    assert.equal(result.code,code)
    assert.doesNotMatch(JSON.stringify(result),/private|logo|fixture\.invalid/)
  }
})
test('incomplete surfaces, missing routes or assets and unsupported dynamic targets fail closed',async()=>{
  for(const [path,content] of [
    ['src/pages/main.tsx'],['opencard/src/index.tsx'],['feed/feed-card.json'],
    ['src/app.config.ts','export default {pages:[dynamic()]}'],['src/app.config.ts','export default {pages:["../other"]}'],
    ['config/card-routing.json'],['config/card-routing.json',{}],['config/card-routing.json',{server_deploy_mode:'auto'}],
    ['config/card-routing.json','{'],['config/card-routing.json',{isCardTypeUpdating:true}],
    ['opencard/src/logo.png'],['src/pages/main.tsx','export const f=<iframe/>'],
    ['src/more/a.css','a{background:url(./missing.svg)}'],
    ['src/more/index.js','const url="http://fixture.invalid/private.png"'],
    ['src/more/index.js','const url="https://fixture.invalid/logo.png?expires=now"']
  ]){
    const files=candidate()
    if(content===undefined)files.delete(path)
    else files.set(path,data(content))
    const r=await adapter.inspect({files})
    assert.equal(r.ok,false,path)
    assert.ok(r.report.length>0)
    assert.doesNotMatch(r.report,/fixture\.invalid|expires=|missing.svg/)
  }
})
test('dependency and transfer requests are inert plans, never free-form CLI operations',()=>{
  const a=adapter.plan({action:'add',name:'@demo/tiny@1.0.1',target:'opencard'})
  assert.deepEqual(a.args,['deps','add','@demo/tiny@1.0.1','--target','opencard','--json'])
  const b=adapter.plan({action:'transfer',path:'.tmp/hero.glb'})
  assert.deepEqual(b.args,['transfer-file','.tmp/hero.glb','--json'])
  for(const p of [a,b])assert.ok(p.ok&&p.requiresApproval&&!p.executed)
  for(const invalid of [{action:'push'},{action:'add',name:'file:../escape'},
    {action:'remove',name:'--help'},{action:'add',name:'x',target:'other'},{action:'add',name:'x',force:true},
    {action:'transfer',path:'.tmp/../asset.png'},{action:'transfer',path:'.tmp/asset.svg'}]){
    assert.equal(adapter.plan(invalid).ok,false)
  }
})

// This executable only speaks synthetic CLI JSON. No network, provider,
// platform installation, sign-in, user directory or project script is used.
function fakeCLI(mode,project,remote) {
  const fs=require('node:fs'),path=require('node:path')
  const args=process.argv.slice(2),command=args[0]
  const log=path.join(__dirname,'operations')
  fs.appendFileSync(log,args.join(' ')+'\n')
  const operations=fs.readFileSync(log,'utf8')
  const after=operations.includes('verify ')
  if(args.at(-1)!=='--json'||process.env.NODE_OPTIONS||process.env.MAOE_PRIVATE_TEST)process.exit(1)
  let data
  if(command==='upgrade')data={updateAvailable:mode==='upgrade'}
  else if(command==='status'){
    data={...project,loggedIn:true,sandboxOnline:mode!=='offline',unsynced:{changed:[],deleted:[]},pendingCommit:false,conflicts:[],remoteRevision:'a'}
    if(mode==='dirty'||mode==='after'&&after)data.unsynced.changed.push('PRIVATE')
    if(mode==='added')data.unsynced.added=['PRIVATE']
    if(mode==='missing')delete data.unsynced.deleted
    if(mode==='drift'&&after)data.remoteRevision='b'
    if(mode==='noVersion')delete data.remoteRevision
    if(mode==='wrong')data.projectId='other'
    if(mode==='logout')data.loggedIn=false
  }else if(command==='verify'){
    data={full:mode!=='partial',exitCode:0,status:mode==='pending'?'started':'completed',conversationId:project.conversationId}
    // Positive case for the optional evidence contract. A real CLI that
    // returns only the full command exit status is deliberately insufficient.
    const files=[]
    function walk(base=''){
      for(const name of fs.readdirSync(base||'.')){
        if(name==='.dycard')continue
        const p=path.join(base,name)
        if(fs.lstatSync(p).isDirectory())walk(p)
        else files.push({path:p,hash:require('node:crypto').createHash('sha256').update(fs.readFileSync(p)).digest('hex')})
      }
    }
    if(remote){
      if(fs.readdirSync('.').some(n=>n!=='.dycard'))process.exit(3)
      files.push(...remote)
    }else walk()
    data.remoteRevision='a'
    data.manifest=files.reverse()
    if(mode==='noVersion'||mode==='unbound')delete data.remoteRevision
    if(mode==='otherVersion')data.remoteRevision='b'
    if(mode==='noManifest')delete data.manifest
    if(mode==='missingFile')files.pop()
    if(mode==='extraFile')files.push({...files[0],path:'unexpected.js'})
    if(mode==='duplicate')files.push(files[0])
    if(mode==='changedFile')files[0].hash='0'.repeat(64)
    if(mode==='wrongVerify')data.conversationId='conv_other_ext'
    if(mode==='tamper')fs.appendFileSync('.dycard/project.json',' ')
    if(mode==='refused'){
      process.stdout.write(JSON.stringify({ok:false,error:{code:'CARD_VERIFY_FAILED',details:{...data,exitCode:1}}}))
      process.exit(1)
    }
    if(mode==='stderr'){process.stderr.write('PRIVATE');process.exit(2)}
  }else if(command==='browser'){
    const verb=args[1],session=args[3]
    if(args[2]!=='--session'||!session.startsWith('maoe-'))process.exit(1)
    if(verb==='open'||verb==='close'){
      const conditions=args.filter((arg,i)=>args[i-1]==='--expect')
      if(verb==='open'&&args.includes('landing')&&conditions.join()!=='ms:8000,stable')process.exit(1)
      process.stdout.write(JSON.stringify({protocol:1,verb,session,ok:true,artifacts:[],
        outcome:verb==='open'?'opened':'closed',expect:conditions.map(cond=>({cond,ok:mode!=='unsettled'}))}))
      return
    }
    if(verb!=='shot')process.exit(1)
    const {crc32,deflateSync}=require('node:zlib')
    const chunk=(type,body)=>{
      const packet=Buffer.alloc(body.length+12)
      packet.writeUInt32BE(body.length)
      packet.write(type,4)
      body.copy(packet,8)
      packet.writeUInt32BE(crc32(packet.subarray(4,-4)),body.length+8)
      return packet
    }
    const n=mode==='same'?1:operations.split('browser ').length
    const info=Buffer.alloc(13)
    info.writeUInt32BE(375,0)
    info.writeUInt32BE(812,4)
    info[8]=8
    const pixels=Buffer.alloc(376*812)
    pixels[1]=n
    const img=Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),chunk('IHDR',info),chunk('IDAT',deflateSync(pixels)),chunk('IEND',Buffer.alloc(0))])
    const dir=path.join(process.cwd(),'.dycard','artifacts','browser',session)
    fs.mkdirSync(dir,{recursive:true})
    const file=path.join(dir,mode==='stale'?'old.png':args.at(-2)+'.png')
    fs.writeFileSync(file,mode==='badPNG'?'bad':img)
    process.stdout.write(JSON.stringify({protocol:mode==='old'?0:1,verb:mode==='verb'?'open':verb,ok:true,
      session:mode==='wrongSession'?'other':session,page:{in:args.includes('--full')?'landing':'card'},
      data:{area:args.includes('--area')?'face':'page',truncated:mode==='truncated'},
      artifacts:[{path:mode==='outside'?log:file,downloadError:mode==='download'?'private':undefined}]}))
    return
  }else process.exit(1)
  process.stdout.write(JSON.stringify({ok:true,command:'card-'+command,data}))
}

async function setup(t,mode='ok'){
  const home=await realpath(await mkdtemp(join(tmpdir(),'maoe-douyin-test-')))
  t.after(()=>rm(home,{recursive:true,force:true}))
  const source=join(home,'source'),root=join(home,'stage'),cli=join(home,'interest-card-cli')
  await mkdir(join(source,'.dycard'),{recursive:true,mode:0o700})
  await mkdir(root,{mode:0o700})
  const from=join(source,'.dycard/project.json')
  const before=data({...project,other:'NEVER_COPY',credential:'SYNTHETIC_FIELD'})
  await writeFile(from,before,{mode:0o600})
  const manifest=[]
  for(const path of ['a.js','b.js']){
    const bytes=data('export default '+JSON.stringify(path))
    await writeFile(join(root,path),bytes)
    manifest.push({path,hash:createHash('sha256').update(bytes).digest('hex')})
  }
  await writeFile(cli,'#!/usr/bin/env node\n('+fakeCLI.toString()+')('+JSON.stringify(mode)+','+JSON.stringify(project)+')\n',{mode:0o700})
  const log=()=>readFile(join(home,'operations'),'utf8').catch(()=>'')
  const stage=()=>adapter.stage({id,root,source})
  const verify=(extra={})=>adapter.verify({id,root,authorize:true,cli,manifest,...extra})
  return {source,root,cli,from,before,log,stage,verify}
}

test('only a fresh 0700 candidate is admitted; five public fields projected without modifying the source',async t=>{
  const f=await setup(t)
  assert.equal((await f.verify()).ok,false)
  assert.ok((await f.stage()).ok)
  assert.equal((await f.stage()).ok,false)
  const file=join(f.root,'.dycard/project.json')
  assert.deepEqual(JSON.parse(await readFile(file,'utf8')),project)
  assert.equal((await lstat(file)).mode&0o777,0o600)
  assert.deepEqual(await readdir(join(f.root,'.dycard')),['project.json'])
  assert.equal((await f.verify({authorize:false})).ok,false)
  assert.equal(await f.log(),'')
  const r=await f.verify()
  assert.ok(r.ok&&r.commandPassed&&r.versionObserved&&r.verified&&!r.interactive&&!r.device,r.report)
  assert.deepEqual((await f.log()).trim().split('\n'),['upgrade --check --json','status --json','verify --full --timeout 600 --json','status --json'])
  assert.equal((await f.verify()).ok,false)
  assert.deepEqual(await readFile(f.from),f.before)
  assert.doesNotMatch(JSON.stringify(r),/conv_|PRIVATE|NEVER_COPY/)
})

test('reject aliases and hard-linked binding, mismatched ids, overlap, changed origin and untrusted executable',async t=>{
  for(const kind of ['symlink','hardlink','id','overlap','origin','inside','cancel']){
    const f=await setup(t)
    if(kind==='symlink'){
      await rename(f.from,f.from+'.moved')
      await symlink(f.from+'.moved',f.from)
    }else if(kind==='hardlink')await link(f.from,f.from+'.linked')
    else if(kind==='id')await writeFile(f.from,data({...project,projectId:'other'}))
    if(kind==='overlap')assert.ok(!(await adapter.stage({id,root:f.source,source:f.source})).ok)
    else if(['symlink','hardlink','id'].includes(kind))assert.equal((await f.stage()).ok,false)
    else{
      assert.ok((await f.stage()).ok)
      const opts={}
      if(kind==='origin')await writeFile(f.from,Buffer.concat([f.before,data(' ')]))
      if(kind==='inside'){
        opts.cli=join(f.root,'interest-card-cli')
        await rename(f.cli,opts.cli)
      }
      if(kind==='cancel')opts.signal=AbortSignal.abort()
      assert.equal((await f.verify(opts)).ok,false)
    }
    assert.equal(await f.log(),'')
  }
})
test('an upgrade, unclean, unbound, stale, incomplete or noisy CLI cannot certify the candidate',async t=>{
  for(const mode of ['offline','upgrade','dirty','added','missing','logout','wrong','partial','pending','wrongVerify','after','drift','tamper','stderr']){
    const f=await setup(t,mode)
    assert.ok((await f.stage()).ok)
    const r=await f.verify()
    assert.equal(r.ok,false,mode)
    assert.equal(r.verified,false,mode)
    assert.equal(r.commandPassed,['after','drift'].includes(mode),mode)
    assert.doesNotMatch(JSON.stringify(r),/PRIVATE|conv_|SYNTHETIC/)
    const commands=await f.log()
    if(['offline','upgrade','dirty','logout','wrong','added','missing'].includes(mode))assert.doesNotMatch(commands,/verify/)
    else assert.match(commands,/verify --full --timeout 600 --json/)
    if(mode==='after'||mode==='drift')assert.equal(commands.trim().split('\n').at(-1),'status --json')
  }
})
test('a successful command alone, stable remote version alone or partial file evidence cannot verify a candidate',async t=>{
  const invalid=await setup(t)
  assert.ok((await invalid.stage()).ok)
  const refused=await invalid.verify({manifest:[]})
  assert.equal(refused.commandPassed,false)
  assert.equal(await invalid.log(),'')
  for(const mode of ['noVersion','unbound','otherVersion','noManifest','missingFile','extraFile','duplicate','changedFile']){
    const f=await setup(t,mode)
    assert.ok((await f.stage()).ok)
    const r=await f.verify({preview:true})
    assert.equal(r.commandPassed,true,mode)
    assert.equal(r.ok,false,mode)
    assert.equal(r.verified,false,mode)
    assert.equal(r.versionObserved,mode!=='noVersion',mode)
    assert.match(r.report,/平台全量命令已通过，候选验收未通过/)
    assert.doesNotMatch(await f.log(),/browser/)
  }
})
test('three separate bounded PNG receipts do not count as interaction or a physical device',async t=>{
  for(const mode of ['ok','same','outside','badPNG','stale','old','verb','download','wrongSession','truncated','unsettled']){
    const f=await setup(t,mode)
    assert.ok((await f.stage()).ok)
    const r=await f.verify({preview:true})
    assert.equal(r.ok,mode==='ok',mode+' '+r.report)
    assert.ok(!r.interactive&&!r.device)
    const ops=(await f.log()).trim().split('\n')
    const sessions=action=>ops.filter(x=>x.startsWith('browser '+action+' ')).map(x=>x.split(' ')[3])
    assert.deepEqual(sessions('open'),sessions('close'))
    if(r.ok)assert.equal(new Set(sessions('open')).size,2)
    if(r.ok){
      assert.equal(r.screenshots.length,3)
      assert.doesNotMatch(JSON.stringify(r),/artifacts|\.png/)
      assert.equal((await f.log()).trim().split('\n').at(-1),'status --json')
    }
  }
})

test('the registered-project audit builds a private candidate and leaves source and platform untouched by default',async t=>{
  const {createIntake}=await import('../../web/intake.mjs')
  const {inspectRegistered}=await import('../../web/project-audit.mjs')
  const f=await setup(t)
  const owner=dirname(f.source),base=join(owner,'.maoe-independent')
  const files=candidate()
  for(const [file,bytes] of files){
    const out=join(f.source,file)
    await mkdir(dirname(out),{recursive:true,mode:0o700})
    await writeFile(out,bytes)
  }
  await mkdir(join(base,'bin'),{mode:0o700,recursive:true})
  const remoteFiles=[...files].map(([path,bytes])=>({path,hash:createHash('sha256').update(bytes).digest('hex')}))
  const install=mode=>writeFile(join(base,'bin',adapter.cliName),'#!/usr/bin/env node\n('+fakeCLI.toString()+')('+
    [mode,project,remoteFiles].map(x=>JSON.stringify(x)).join(',')+')\n',{mode:0o700})
  await install('ok')
  const intake=createIntake(join(base,'intake'),join(owner,'controller'))
  await intake.register({id,root:f.source,name:'Fixture',group:'synthetic',origin:'synthetic',focus:'audit',
    rules:'local',references:[],include:['src','opencard','feed','config']})
  const remote=async()=>({full:'fixture/offline',repository:1,verified:true})
  const local=await inspectRegistered({owner,id},remote)
  assert.equal(local.coverage.structure,true)
  assert.equal(local.coverage.platform,false)
  assert.equal(local.native,null)
  await assert.rejects(inspectRegistered({owner,id,platform:true,expected:'0'.repeat(64)},remote),{code:'STALE'})
  await assert.rejects(lstat(join(base,'bin','operations')),{code:'ENOENT'})
  const online=await inspectRegistered({owner,id,platform:true,expected:local.base},remote)
  assert.ok(online.coverage.platform,online.native.report)
  assert.ok(online.native.commandPassed&&online.native.versionObserved)
  assert.ok(!online.coverage.interaction&&!online.coverage.device)
  assert.equal(online.candidate,local.candidate)
  const request={owner,id,platform:true,preview:true,sandboxOnly:true,expected:local.base}
  await assert.rejects(inspectRegistered({...request,platform:false},remote),{code:'INPUT'})
  for(const mode of ['noVersion','refused']){
    await install(mode)
    const sandbox=await inspectRegistered(request,remote)
    assert.equal(sandbox.status,mode==='noVersion'?'sandbox_checked':'blocked',sandbox.native.report)
    assert.equal(sandbox.native.commandPassed,mode==='noVersion')
    assert.equal(sandbox.coverage.platform,false)
    assert.equal(sandbox.native.verified,false)
    const dir=sandbox.previewDirectory
    assert.ok(dir)
    t.after(()=>rm(dir,{recursive:true,force:true}))
    assert.equal((await lstat(dir)).mode&0o777,0o700)
    assert.equal(sandbox.native.screenshots.length,3)
    for(const {area,sha256} of sandbox.native.screenshots){
      const target=join(dir,area+'.png')
      assert.equal((await lstat(target)).mode&0o777,0o600)
      assert.equal(createHash('sha256').update(await readFile(target)).digest('hex'),sha256)
    }
  }
  for(const [file,bytes] of files)assert.deepEqual(await readFile(join(f.source,file)),bytes)
  assert.deepEqual(await readFile(f.from),f.before)
})
