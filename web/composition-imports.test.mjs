import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {mkdtemp,mkdir,writeFile,readFile,realpath,rm,link,symlink,rename} from 'node:fs/promises'
import {join,dirname} from 'node:path'
import {tmpdir} from 'node:os'
import {NODE,SANDBOX,TYPESCRIPT} from './project-semantic.mjs'
import {compose,verifyImportEdges} from './composition.mjs'
import {boundLocalImports,projectDirectory,projectProof} from './project-proof.mjs'
import {assemble} from './project-candidate.mjs'
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const sandbox={skip:process.platform!=='darwin'||process.arch!=='arm64'||
  ![SANDBOX,NODE,TYPESCRIPT].every(p=>existsSync(p))}
const source='src/page.ts',config='src/config/palette/index.ts',data='src/config/palette/blue.json',
  reader='src/lib/vendor/decoder.js',card='opencard/src/main.ts',index='opencard/src/config/menu.json'
async function setup(t){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-bind-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const root=join(dir,'fixture')
  const files={
    [source]:"import p from './config/palette'\nimport decode from './lib/vendor/decoder'\nexport const n=1\n",
    [config]:"import blue from './blue.json'\nexport default blue",
    [data]:'[{"id":"blue","hex":"#336699"}]',
    [reader]:'export default function decode(input){return input.slice(1)}',
    [card]:"import menu from './config/menu.json'\nexport default menu",
    [index]:'[{"id":"one"}]',
  }
  for(const [path,text] of Object.entries(files)){
    await mkdir(dirname(join(root,path)),{recursive:true})
    await writeFile(join(root,path),text)
  }
  const profile={id:'card_123_ext',root,identity:await projectDirectory(root),include:['src','opencard']}
  const proof=await projectProof(profile)
  const entries=[[source,config],[config,data],[source,reader],[card,index]].map(([from,path])=>({from,path,sha256:hash(files[path])}))
  return {dir,root,entries,profile,proof,files}
}

test('local imports only bind explicit static edges, preserve proof and pin exact content',sandbox,async t=>{
  const {profile,proof,entries,files,root}=await setup(t)
  const base=await assemble(profile,proof)
  for(const {path} of entries)assert.equal(base.files.has(path),false)
  const add=await boundLocalImports(profile,proof,entries)
  assert.equal(add.size,4)
  const candidate=new Map([...base.files,...add])
  await verifyImportEdges(entries,base.files,candidate)
  const updated=new Map(candidate)
  updated.set(source,Buffer.from('export const n=2'))
  await assert.rejects(verifyImportEdges(entries,base.files,updated),{code:'IMPORT_UNPROVEN'})
  await assert.rejects(verifyImportEdges(entries,updated,candidate),{code:'SCOPE'})
  const absent=new Map(base.files).set(source,Buffer.from('export const n=2'))
  await assert.rejects(verifyImportEdges(entries,absent,candidate),{code:'IMPORT_UNPROVEN'})
  const read=(rows=entries,p=profile)=>boundLocalImports(p,proof,rows)
  for(const invalid of [[],entries.slice(1),[entries[0],entries[0]],Array(13).fill(entries[0]),
    [{...entries[0],extra:0}],[{...entries[0],from:'src/not-indexed.ts'}],
    [{...entries[0],path:'src/config/../hidden.json'}],[{...entries[0],path:'src/config/accounts.json'}]])
    await assert.rejects(read(invalid))
  await assert.rejects(read(entries,{...profile,id:'demo'}),{code:'SCOPE'})
  await assert.rejects(read(entries,{...profile,include:['src']}),{code:'SCOPE'})
  await writeFile(join(root,data),files[data]+' ')
  await assert.rejects(read(),{code:'CHANGED'})
  assert.equal((await projectProof(profile)).version,proof.version)
})
test('local import parent symlinks and multiply linked files are refused',sandbox,async t=>{
  const {profile,proof,entries,root}=await setup(t)
  const read=()=>boundLocalImports(profile,proof,[entries[2]])
  await link(join(root,reader),join(root,'same'))
  await assert.rejects(read())
  await rm(join(root,'same'))
  await rename(join(root,'src/lib'),join(root,'copy'))
  await symlink(join(root,'copy'),join(root,'src/lib'),'dir')
  await assert.rejects(read())
})
test('rejected local material yields a fixed category, never the rejected value or path',sandbox,async t=>{
  const {profile,proof,entries,root}=await setup(t)
  const marker='redacted-fixture'
  const attempt=async (row,text,code)=>{
    await writeFile(join(root,row.path),text)
    await assert.rejects(boundLocalImports(profile,proof,[{...row,sha256:hash(text)}]),e=>
      e.code===code&&e.message===code&&!JSON.stringify(e).includes(marker)&&!JSON.stringify(e).includes(row.path))
  }
  await attempt(entries[3],JSON.stringify({credential:marker}),'LOCAL_IMPORT_DATA_SENSITIVE')
  await attempt(entries[2],"const w = new Worker('"+marker+"')",'LOCAL_IMPORT_BINARY_WORKER')
  await attempt(entries[2],marker.repeat(2500),'LOCAL_IMPORT_SIZE')
})
test('local-only composition binds dependencies into a new seal without changing the original',sandbox,async t=>{
  const {profile,proof,entries,files,dir,root}=await setup(t)
  const order='c'.repeat(64),name='src/patch.ts'
  const block={order,source:name,targets:[source],first:3,last:3,beforeHash:hash('export const n=1')}
  const input={base:proof.version,blocks:[block],localImports:entries}
  const options={primary:order,input,dir,signal:new AbortController().signal,guard:async()=>{},
    load:async()=>({run:{stamp:{},proof,profile,spec:{files:[name],tests:['src/case.test.mjs']}},
      files:{[name]:'export const n=2\n'},frame:'d'.repeat(64)})}
  const plan=await compose(options)
  assert.equal(plan.localOnly,true)
  assert.equal(plan.boundImports,4)
  assert.equal(plan.canAccept,false)
  assert.equal(plan.changes.length,1)
  const changed={...input,confirm:plan.seal,localImports:entries.slice(0,2)}
  await assert.rejects(compose({...options,input:changed}),{code:'APPROVAL'})
  await assert.rejects(compose({...options,input:{...input,confirm:plan.seal,native:true,check:true},authorizeNative:true}),{code:'SCOPE'})
  assert.equal(await readFile(join(root,source),'utf8'),files[source])
})

test('a complete pinned group survives assembly, offline assertion replay and a drift check',sandbox,async t=>{
  const {dir,root,profile,files,entries}=await setup(t)
  const target='src/compute.mjs',old='export const increment=n=>n-1'
  await writeFile(join(root,target),old+'\n')
  const children=[entries[1]]
  let imports=files[config].split('\n')[0]
  for(let i=1;i<=6;++i){
    const path='src/config/palette/item'+i+'.json'
    const text=JSON.stringify([{id:'entry'+i}])
    await writeFile(join(root,path),text)
    imports+="\nimport item"+i+" from './item"+i+".json'"
    children.push({from:config,path,sha256:hash(text)})
  }
  const body=imports+'\nexport default {blue,item1,item2,item3,item4,item5,item6}'
  await writeFile(join(root,config),body)
  const proof=await projectProof(profile)
  const localImports=[{...entries[0],sha256:hash(body)},...children,entries[3]]
  await assert.rejects(boundLocalImports(profile,proof,localImports.slice(0,7)),{code:'LOCAL_IMPORT_SET'})
  const order='c'.repeat(64),name='src/change.mjs',suite='src/case.test.mjs'
  const block={order,source:name,targets:[target],first:1,last:1,beforeHash:hash(old)}
  const run={stamp:{},proof,profile,spec:{files:[name],tests:[suite]}}
  const input={base:proof.version,blocks:[block],localImports}
  const fixed='export const increment=n=>n+1'
  const spec="import {increment} from './change.mjs'\nimport test from 'node:test'\n"+
    "import assert from 'node:assert/strict'\ntest('count',()=>assert.equal(increment(0),1))"
  const execute=opts=>compose({primary:order,input:{...input,...opts},dir,signal:new AbortController().signal,
    guard:async()=>{},load:async()=>({run,files:{[name]:fixed+'\n',[suite]:spec},frame:'a'.repeat(64)})})
  const {seal:confirm,boundImports}=await execute()
  assert.equal(boundImports,9)
  const first=await execute({confirm})
  assert.equal(first.replay.rows[0].before.kind,'assertion')
  assert.equal(first.replay.rows[0].after.ok,true)
  const again=await execute({confirm,check:true})
  assert.equal(again.seal,confirm)
  assert.equal(again.canAccept,false)
  assert.equal(again.replay.ok,true)
  for(const row of localImports)assert.equal(hash(await readFile(join(again.directory,row.path))),row.sha256)
  await writeFile(join(root,data),files[data]+' ')
  await assert.rejects(execute({confirm,check:true}),{code:'CHANGED'})
  assert.equal(await readFile(join(root,target),'utf8'),old+'\n')
})

test('committed offline build evidence is opt-in, separately sealed and unavailable for deployment',sandbox,async t=>{
  const {dir,root,profile,entries}=await setup(t)
  profile.include.push('feed','config')
  const catalog=JSON.stringify({imageRoot:'src/assets/list',images:[{file:'blue/small.png'}]})
  for(const [path,text] of Object.entries({
    'src/index.ts':'export default 1','opencard/src/index.ts':'export default 2',
    'feed/feed-card.json':'{"title":"fixture"}',
    'config/card-routing.json':'{"server_deploy_mode":"none"}',
    'src/assets/list/blue/small.png':'synthetic binary fixture',[data]:catalog
  })){
    await mkdir(dirname(join(root,path)),{recursive:true})
    await writeFile(join(root,path),text)
  }
  entries.find(r=>r.path===data).sha256=hash(catalog)
  const target='src/count.mjs',old='export const count=n=>n-1'
  await writeFile(join(root,target),old+'\n')
  const git=(...args)=>execFileSync('/usr/bin/git',['-c','core.hooksPath=/dev/null',...args],{
    cwd:root,env:{HOME:dir,PATH:'/usr/bin:/bin',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_CONFIG_NOSYSTEM:'1',GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0'}})
  git('init','-q','--template=','--initial-branch=main')
  git('add','.')
  git('-c','user.name=Test','-c','user.email=test@example.invalid','-c','commit.gpgSign=false','commit','-q','-m','seed')
  const proof=await projectProof(profile)
  const order='b'.repeat(64),name='src/result.mjs',suite='src/case.test.mjs'
  const block={order,source:name,targets:[target],first:1,last:1,beforeHash:hash(old)}
  const run={stamp:{},proof,profile,spec:{files:[name],tests:[suite]}}
  const files={[name]:'export const count=n=>n+1\n',[suite]:"import {count} from './result.mjs'\n"+
    "import test from 'node:test'\nimport assert from 'node:assert/strict'\ntest('count',()=>assert.equal(count(1),2))"}
  const execute=(opts,auditNative=false,engineeringOnly=false)=>compose({primary:order,dir,owner:dir,auditNative,engineeringOnly,
    input:{base:proof.version,blocks:[block],localImports:entries,...opts},
    signal:new AbortController().signal,guard:async()=>{},load:async()=>({run,files,frame:'e'.repeat(64)})})
  const plain=await execute({}),bound=await execute({offlineProof:true})
  assert.equal(plain.structure.code,'ASSET_UNRESOLVED')
  assert.equal(bound.structure.ok,true)
  assert.equal(bound.structure.assets.local,1)
  assert.notEqual(plain.seal,bound.seal)
  assert.equal(bound.offlineProof,true)
  await assert.rejects(execute({offlineProof:true,confirm:plain.seal}),{code:'APPROVAL'})
  for(const opts of [{offlineProof:false},{offlineProof:true,localImports:[]},{offlineProof:true,
    deployment:{order,source:name}},{offlineProof:true,native:true,check:true,confirm:bound.seal}])
    await assert.rejects(execute(opts),{code:'SCOPE'})
  const result=await execute({offlineProof:true,confirm:bound.seal})
  assert.ok(result.replay.ok&&result.localOnly&&!result.canAccept&&!result.platform&&!result.device)
  const preflight=await execute({offlineProof:true,confirm:bound.seal,check:true},true)
  assert.equal(preflight.next,'REPLAN_NATIVE_INPUTS')
  assert.deepEqual(preflight.replan.inputs,{count:4,outsideEvidenceNames:4,scripts:2,data:2,other:0})
  assert.deepEqual(preflight.replan.assets,{reason:'DECLARED_ROOT',lists:1,references:1,uniqueAssets:1})
  assert.deepEqual(preflight.replan.stages,['REPLAN_INPUT_SCOPE','PROVE_NATIVE_ASSET_ROOT',
    'VERIFY_BOTH_SURFACES','VERIFY_PLATFORM_REVISION','VERIFY_SIGNED_DEVICE'])
  assert.equal(preflight.replan.canDispatch,false)
  assert.equal(preflight.replan.requiresNewApproval,true)
  assert.deepEqual(preflight.blockers,['LOCAL_IMPORTS','OFFLINE_PROOF','ASSET_UNRESOLVED','VERIFIER_REQUIRED'])
  const local=await execute({offlineProof:true,confirm:bound.seal,check:true},true,true)
  assert.equal(local.status,'blocked')
  assert.equal(local.next,'REPLAN_INPUT_SCOPE')
  assert.equal(local.verifierChecked,false)
  assert.deepEqual(local.blockers,['LOCAL_IMPORTS','OFFLINE_PROOF','ASSET_UNRESOLVED'])
  assert.deepEqual(local.replan.stages,['REPLAN_INPUT_SCOPE','PROVE_NATIVE_ASSET_ROOT','VERIFY_BOTH_SURFACES'])
  assert.deepEqual(local.laterRequires,['PLATFORM_PROOF','DEVICE_PROOF'])
  assert.equal(local.replan.canDispatch,false)
  assert.equal(local.accepted,false)
  await assert.rejects(execute({offlineProof:true,confirm:bound.seal,check:true},false,true),{code:'SCOPE'})
  assert.equal(preflight.nativeStructure,false)
  assert.equal(preflight.authorized,false)
  assert.equal(preflight.testsExecuted,false)
  assert.doesNotMatch(JSON.stringify(preflight),/blue|catalog|[a-f0-9]{32}/)
  await assert.rejects(execute({offlineProof:true,confirm:bound.seal},true),{code:'SCOPE'})
  const bytes='[{"id":"one","phase":"demo_user_ready"}]'
  await writeFile(join(root,index),bytes)
  const localImports=entries.map(e=>e.path===index?{...e,sha256:hash(bytes)}:e)
  await assert.rejects(execute({localImports,offlineProof:true}),{code:'BUILD_TRACKING'})
  git('add',index)
  git('-c','user.name=Test','-c','user.email=test@example.invalid','-c','commit.gpgSign=false','commit','-q','-m','types')
  await assert.rejects(execute({localImports}),{code:'LOCAL_IMPORT_DATA_SENSITIVE'})
  assert.equal((await execute({localImports,offlineProof:true})).status,'preview')
})
