import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {join,dirname} from 'node:path'
import {tmpdir} from 'node:os'
import {realpath,mkdtemp,mkdir,writeFile,rm,readFile,readdir} from 'node:fs/promises'
import {inspectRegistered} from './project-audit.mjs'
import {directory} from './lab-entry.mjs'
import {projectProof} from './project-proof.mjs'
import {assemble,materialize,verifyTree} from './project-candidate.mjs'
import {policy} from './engineering-policy.mjs'

const id=['card','1234567891234','ext'].join('_')
const cloud=async()=>({verified:true,repository:222})
async function fixture(t,routing=true){
  const owner=await realpath(await mkdtemp(join(tmpdir(),'maoe-audit-')))
  t.after(()=>rm(owner,{recursive:true,force:true}))
  const root=join(owner,'sample'),store=join(owner,'.maoe-independent','intake','projects',id)
  for(const dir of [store,root])await mkdir(dir,{mode:0o700,recursive:true})
  execFileSync('/usr/bin/git',['init','--quiet','--template=','--initial-branch=main'],{cwd:root,
    env:{HOME:owner,PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'}})
  const put=async(path,data)=>{
    await mkdir(dirname(join(root,path)),{recursive:true,mode:0o700})
    await writeFile(join(root,path),data)
  }
  await put('feed/feed-card.json','{"title":"test"}')
  await put('src/app.config.ts','export default defineAppConfig({pages:["pages/sample/index"]})')
  await put('src/pages/sample/index.tsx','export const src="./x.png"')
  await put('src/pages/sample/x.png',Buffer.from([0,254,1]))
  await put('opencard/src/index.tsx','export default ()=> null')
  await put('src/.env','NEVER_SHARE')
  await put('src/credentials.json','NEVER_SHARE')
  const p={id,root,include:['src','opencard','feed'],identity:await directory(root,false),parked:false}
  if(routing){
    p.include.push('config')
    await put('config/card-routing.json','{"server_deploy_mode":"none"}')
  }
  const proof=await projectProof(p)
  await writeFile(join(store,'project.json'),JSON.stringify({...p,version:proof.version}),{mode:0o600})
  return {owner,root,proof,p,put}
}

test('registered audit assembles the real bound bytes, never calls native by default',async t=>{
  const {owner,root,proof,put}=await fixture(t)
  const before=await readdir(root)
  const report=await inspectRegistered({owner,id},cloud)
  assert.equal(report.status,'inspected',JSON.stringify(report))
  assert.equal(report.base,proof.version)
  assert.equal(report.count,6)
  assert.equal(report.native,null)
  assert.equal(report.coverage.interaction,false)
  assert.equal(report.coverage.device,false)
  assert.equal(report.coverage.registeredVersionMatches,true)
  assert.doesNotMatch(JSON.stringify(report),/NEVER_SHARE|pages\/sample/)
  assert.deepEqual(await readdir(root),before)
  await put('src/pages/sample/x.png',Buffer.from([0,254,2]))
  await assert.rejects(inspectRegistered({owner,id,platform:true,expected:proof.version},cloud),{code:'STALE'})
  const changed=await inspectRegistered({owner,id},cloud)
  assert.equal(changed.coverage.registeredVersionMatches,false)
  assert.notEqual(changed.candidate,report.candidate)
  await put('src/app.config.ts','export default {pages:["missing"]}')
  assert.equal((await inspectRegistered({owner,id},cloud)).status,'blocked')
})

test('whole-candidate preflight binds version and never runs scripts or grants acceptance',async t=>{
  const {owner,proof,put}=await fixture(t)
  const request={owner,id,preflight:true,expected:proof.version}
  const r=await inspectRegistered(request,cloud)
  assert.equal(r.status,'inspected')
  assert.equal(r.code,'OK')
  assert.deepEqual(r.syntax.counts,{script:3,css:0,other:3})
  assert.equal(r.canAccept||r.platform||r.build||r.interaction||r.device,false)
  await assert.rejects(inspectRegistered({...request,platform:true},cloud),{code:'INPUT'})
  await put('src/main.css','x { color:blue }}')
  await assert.rejects(inspectRegistered(request,cloud),{code:'STALE'})
})

test('an unresolved asset blocks the project even with valid syntax and a same-name file',async t=>{
  const {owner,proof,p,put}=await fixture(t)
  await put('src/pages/sample/index.tsx','export const src="./not-here/x.png"')
  const current=await projectProof(p)
  assert.notEqual(current.version,proof.version)
  await writeFile(join(owner,'.maoe-independent','intake','projects',id,'project.json'),
    JSON.stringify({...p,version:current.version}))
  const result=await inspectRegistered({owner,id,preflight:true,expected:current.version},cloud)
  assert.equal(result.syntax.code,'OK')
  assert.equal(result.code,'STRUCTURE')
  assert.equal(result.status,'blocked')
  assert.equal(result.canAccept,false)
  assert.equal(result.structure.code,'ASSET_UNRESOLVED')
  assert.doesNotMatch(JSON.stringify(result),/not-here|x\.png/)
})

test('large inert script batches keep adjacent syntax diagnostics and do not execute',async()=>{
  const {scanSyntax}=await import('./project-tests.mjs')
  const files=new Map([['library.js',Buffer.from('throw Error("SYNTHETIC");'+'void 0;'.repeat(115000))],
    ['after.ts',Buffer.from('export const broken = ;')]])
  const r=await scanSyntax(files)
  assert.equal(r.code,'SCRIPT_SYNTAX')
  assert.equal(r.item,2)
  assert.doesNotMatch(JSON.stringify(r),/SYNTHETIC|library|after/)
})

test('batch syntax parses inert tests, catches TSX and CSS, refuses empty claims',async()=>{
  const {scanSyntax}=await import('./project-tests.mjs')
  const files=new Map([['x.test.mjs',Buffer.from('throw Error("secret")')]])
  for(let i=0;i<48;i++)files.set(i+'.ts',Buffer.from('export const n:number=0'))
  assert.equal((await scanSyntax(files)).ok,true)
  files.set('private/view.tsx',Buffer.from('export default <X>'))
  const r=await scanSyntax(files)
  assert.equal(r.code,'SCRIPT_SYNTAX')
  assert.equal(r.item,50)
  assert.doesNotMatch(JSON.stringify(r),/private|secret|view/)
  files.set('main.css',Buffer.from('a { color:red }}'))
  assert.equal((await scanSyntax(files)).code,'CSS_STRUCTURE')
  assert.equal((await scanSyntax(new Map([['x.md',Buffer.from('')]]))).ok,false)
})

test('candidate rejects unexpected additions, altered assets and unregistered overlays',async t=>{
  const {owner,p,proof}=await fixture(t)
  const c=await assemble(p,proof,{'src/extra.js':'export default 1'})
  const dest=join(owner,'isolated')
  await materialize(dest,c)
  assert.deepEqual(await readFile(join(dest,'src/pages/sample/x.png')),Buffer.from([0,254,1]))
  assert.equal(c.files.has('src/.env'),false)
  await assert.rejects(assemble(p,proof,{'server/hidden.js':'x'}),{code:'SCOPE'})
  await assert.rejects(assemble(p,proof,{'src/index.config.ts':'x'}),{code:'SCOPE'})
  await writeFile(join(dest,'src/pages/sample/x.png'),Buffer.from([0,254,3]))
  await assert.rejects(verifyTree(dest,c),{code:'CHANGED'})
  await writeFile(join(dest,'src/pages/sample/x.png'),Buffer.from([0,254,1]))
  await writeFile(join(dest,'injected.js'),'x')
  await assert.rejects(verifyTree(dest,c),{code:'CHANGED'})
})

test('policy disallows platform-protected writes without blocking unrelated projects',()=>{
  for(const file of ['server/scripts/start-server.js','scripts/verify.mjs','package.json','src/app.config.ts'])
    assert.equal(policy(id,file).writable,false)
  assert.equal(policy('generic','server/scripts/start-server.js').writable,true)
  for(const file of ['src/a.scss','src/a.less','src/a.jsx','src/a.tsx'])
    assert.equal(policy(id,file).writable,true)
  for(const file of ['src/.env','src/credentials.json','src/global.d.ts','src/app.config.ts','package.json','pnpm-lock.yaml'])
    assert.equal(policy(id,file).external,false)
})

test('additional owner evidence is a one-off fingerprint, never an expanded project grant',async t=>{
  const {owner,proof,put}=await fixture(t,false)
  const evidence=['config/card-routing.json','pnpm-lock.yaml','docs/HANDOFF.md']
  for(const path of evidence)await put(path,'FINGERPRINT_ONLY')
  const audit=paths=>inspectRegistered({owner,id,evidence:paths,expected:proof.version},cloud)
  const result=await audit(evidence)
  assert.equal(result.supplement.count,3)
  assert.equal(result.status,'blocked')
  assert.equal(result.supplement.review.ok,false)
  await put(evidence[0],'{"server_deploy_mode":"vefaas"}')
  const reviewed=await audit(evidence)
  assert.equal(reviewed.status,'inspected')
  assert.ok(reviewed.supplement.review.ok)
  assert.doesNotMatch(JSON.stringify(result),/FINGERPRINT_ONLY|HANDOFF/)
  for(const path of ['config/auth.json','config/../danger-routing.json','src/app.config.ts','server/a.ts','config/index.ts'])
    await assert.rejects(audit([path]),{code:'SCOPE'})
  await put('pnpm-lock.yaml','CHANGED')
  const next=await audit(evidence)
  assert.equal(result.base,next.base)
  assert.notEqual(reviewed.supplement.version,next.supplement.version)
  const plan=await inspectRegistered({owner,id,expected:proof.version,proposal:{action:'add',target:'root',name:'fixture@1.0.0'}},cloud)
  assert.ok(plan.plan.requiresApproval&&!plan.plan.executed)
})

test('a command or screenshot alone cannot upgrade an engineering decision',async()=>{
  const {combineNative}=await import('./project-acceptance.mjs')
  const evidence={candidate:'sample',adapter:'example',structure:{ok:true},canAccept:false,reasons:[],
    levels:['L3','L4','L5'].map(id=>({id,status:'unverified'}))}
  const receipt={candidate:'sample',result:{commandPassed:true,verified:false,ok:true,report:'synthetic'}}
  assert.equal(combineNative(evidence,receipt).canAccept,false)
  receipt.result.verified=true
  assert.equal(combineNative(evidence,receipt).canAccept,false)
  receipt.result.interactive=true
  assert.equal(combineNative(evidence,receipt).canAccept,false)
  assert.deepEqual(combineNative(evidence,receipt).levels,evidence.levels)
  assert.throws(()=>combineNative({...evidence,partial:true},receipt),{code:'CHANGED'})
  assert.throws(()=>combineNative({...evidence,candidate:'stale'},receipt),{code:'CHANGED'})
})
