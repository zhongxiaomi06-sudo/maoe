// Only synthetic projects. The in-process remote is a stub and no work order
// or model invocation is created. Keep the privacy dictionary in a fresh home.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {link,mkdir,mkdtemp,readFile,realpath,rm,symlink,truncate,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,join} from 'node:path'
import {deliveryFiles,indexedDocument,proofVersion,validDocumentIndex} from './doc-index.mjs'
import {indexCategory,projectDirectory,projectProof,readBound,supplementaryEvidence} from './project-proof.mjs'
import {ensureProjectGit} from './git-policy.mjs'

const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const app='src/logic.mjs',handoff='docs/HANDOFF.md',spec='specs/001-demo/spec.md'
const guide='references/guides/读者指南.md',id='sample'
const documentIndex={version:1,references:[guide]}
const include=['docs','references','specs','src']
const legacy={include,id}
const profile={...legacy,documentIndex}

async function fixture(t){
  const dir=await realpath(await mkdtemp(join(tmpdir(),'maoe-docs-')))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const root=join(dir,'sample')
  await mkdir(root)
  const put=async(path,text='example')=>{
    const file=join(root,path)
    await mkdir(dirname(file),{recursive:true})
    await writeFile(file,text)
    return file
  }
  const p={...profile,root,identity:await projectDirectory(root)}
  return {dir,put,p}
}

test('025 legacy bytes are unchanged, document scope and reference names are versioned even with identical rows',async t=>{
  const {put,p}=await fixture(t)
  const {documentIndex:_,...old}=p
  await put(handoff)
  await put(spec)
  await put(guide)
  const rows=[{path:handoff,hash:hash('example')}]
  const before=await projectProof(old)
  assert.deepEqual(before,{version:hash(JSON.stringify({id,include,files:rows})),files:rows,skipped:{linked:0,large:0}})
  assert.equal(indexedDocument(old,handoff),false)
  const next=await projectProof(p)
  assert.deepEqual(next.documentIndex,documentIndex)
  assert.equal(next.version,hash(JSON.stringify({id,include,documentIndex,files:next.files})))
  assert.notEqual(proofVersion(p,rows),before.version)
  assert.notEqual(proofVersion({...p,documentIndex:{version:1,references:[]}},rows),proofVersion(p,rows))
  assert.notEqual(proofVersion({...p,include:[...include,'assets']},rows),proofVersion(p,rows))
  assert.equal(proofVersion({...p,documentIndex:{references:[guide],version:1}},rows),proofVersion(p,rows))
  assert.deepEqual(await projectProof(old),before)
})

test('025 indexes only selected roots, exact standard names and declared references, without reading old reference labels',async t=>{
  const {put,p}=await fixture(t)
  const names=[handoff,app,guide,spec,...['plan','tasks','research','data-model','quickstart','validation']
    .map(name=>'specs/001-demo/'+name+'.md')]
  const excluded=['docs/README.md','docs/old/HANDOFF.md','docs/notes.md','docs/demo.js','docs/config/index.ts',
    'specs/001-demo/sample.md','specs/001-demo/README.md','specs/001-demo/contracts/spec.md',
    'specs/001-demo/service.ts','specs/001-demo/assets/cover.png','specs/001-demo/.gitignore','specs/.hidden/tasks.md',
    'specs/001-SecretKeys/spec.md','specs/私密/plan.md','specs/credentials/plan.md','specs/contacts/tasks.md',
    'specs/002-demo/api-key.md','specs/001-demo/extra.md','specs/spec.md','references/unlisted.md',
    'references/README.md','references/guides/second.md','references/guides/a.ts','references/.secrets/a.md',
    'references/guides/config/index.ts','references/guides/asset.png','other/README.md']
  for(const file of [...names,...excluded])await put(file,'NEVER_INCLUDE_TEXT')
  const before=await projectProof({...p,references:['/outside','references/unlisted.md']})
  assert.deepEqual(before.files.map(f=>f.path),names.sort())
  assert.doesNotMatch(JSON.stringify(before),/NEVER_INCLUDE_TEXT|outside|unlisted/)
  assert.equal(indexCategory(spec),'SPEC')
  assert.equal(indexCategory(guide),'REFERENCE')
  assert.equal(indexCategory(handoff),'HANDOFF')
  for(const name of excluded)assert.equal(indexedDocument(p,name),false,name)
  for(const name of [spec,guide,handoff])assert.equal(indexedDocument(p,name),true)
  for(const name of excluded)await put(name,'UNBOUND')
  assert.deepEqual(await projectProof(p),before)
  const subset=await projectProof({...p,include:['references','src']})
  assert.deepEqual(subset.files.map(f=>f.path),[guide,app])
  for(const name of [spec,guide,handoff]){
    await put(name,'UPDATED')
    assert.notEqual((await projectProof(p)).version,before.version)
    await put(name,'NEVER_INCLUDE_TEXT')
  }
  // A digest alone does not give the old assembly reader access to new files.
  for(const name of [spec,guide])
    await assert.rejects(readBound(p.root,name,hash('NEVER_INCLUDE_TEXT'),p.identity,id),{code:'SCOPE'})
})

test('025 opt-in rejects extra fields, aliases, directory grants, private names and cross-project paths',async t=>{
  const {p}=await fixture(t)
  const invalid=[null,{},true,{version:0,references:[]},{...documentIndex,context:true},{version:1},
    {...documentIndex,references:'references/foo.md'},{version:1,references:[guide,guide]},
    {version:1,references:['references/A/x.md','references/a/y.md']},
    {version:1,references:Array.from({length:33},(_,i)=>'references/g'+i+'.md')}]
  const paths=['/outside.md','refs/guide.md','references/../guide.md','references/.hidden.md',
    'references/hidden/.git/demo.md','references//guide.md','references/guide.md/extra.md',
    'references/snapshot.md','references/secretKey.md','references/credential-list.md','references/私人资料.md',
    'references/authorization.md','references/凭证.md','references/id_ecdsa.md','references/customer-notes.md','references/private-files/guide.md','references/clientNotes.md',
    'references/ＰＲＩＶＡＴＥ.md','references/\u202eguide.md','references/contact-info.md','references/api_key.md',
    'references/.env','references/notes.txt','references/notes.js','references/guide.MD','references/g*.md',
    'references/guide.md\n','references/foo\\bar.md','references/guide.md.exe','references/a/b/c/d/e/q.md',null]
  for(const path of paths)invalid.push({version:1,references:[path]})
  for(const documentIndex of invalid){
    const candidate={...p,documentIndex}
    assert.equal(validDocumentIndex(candidate),false,JSON.stringify(documentIndex))
    assert.throws(()=>proofVersion(candidate,[]),{code:'INPUT'})
    await assert.rejects(projectProof(candidate),{code:'INPUT'})
  }
  for(const include of [['src'],['docs'],['refs'],['specs','Ｒｅｆｅｒｅｎｃｅｓ'],['Docs','references']])
    await assert.rejects(projectProof({...p,include}),{code:'INPUT'})
})

test('025 ignores linked and oversized index material and refuses nested repositories',async t=>{
  const {dir,put,p}=await fixture(t)
  const outside=join(dir,'outside')
  await writeFile(outside,'OUTSIDE')
  await mkdir(join(p.root,'docs'))
  await link(outside,join(p.root,handoff))
  await mkdir(join(p.root,'references'))
  await symlink(dir,join(p.root,'references/guides'))
  await truncate(await put(spec),2*1024*1024+1)
  const proof=await projectProof(p)
  assert.deepEqual(proof.files,[])
  assert.deepEqual(proof.skipped,{linked:2,large:1})
  await put('specs/001-demo/.git','gitdir: elsewhere')
  await assert.rejects(projectProof(p),{code:'SCOPE'})
})

test('025 index evidence stays local, only named clean context is read, no document can be written',async t=>{
  const {dir,put,p}=await fixture(t)
  const home=join(dir,'home'),record=join(home,'.maoe-independent','intake','projects',id)
  await mkdir(record,{recursive:true,mode:0o700})
  const original=process.env.HOME
  process.env.HOME=home
  t.after(()=>{if(original===undefined)delete process.env.HOME;else process.env.HOME=original})
  const {policy}=await import('./engineering-policy.mjs')
  const {contract,mergeFiles}=await import('./engineering-contract.mjs')
  const {assemble,materialize,verifyTree}=await import('./project-candidate.mjs')
  const {readSource,writeSource}=await import('./project-files.mjs')
  await put(handoff,'OWNER_INDEX_ONLY')
  await put(spec,'FROZEN_CHECKS')
  await put(guide,'APPROVED_GUIDE')
  await put('references/other.md','UNLISTED')
  await put('docs/extra.js','UNLISTED')
  await put('src/notes.md','UNINDEXED')
  await ensureProjectGit(p.root,{initialize:true})
  const proof=await projectProof(p)
  await writeFile(join(record,'project.json'),JSON.stringify({...p,parked:false,version:proof.version}),{mode:0o600})
  const account={home,id,linked:true,owner:home}
  let verifications=0
  const remote=async()=>{verifications++;return {verified:true,repository:42,full:'synthetic/example'}}
  const input={project:id,sourceMode:'scoped',files:[app],goal:'Implement logic',local:[handoff],
    context:[spec,guide],subscriptions:{kimi:1,codex:2},maxRepairs:0,timeoutMs:30000}
  const preview=patch=>contract(account,{...input,...patch},remote)
  const restricted={...p,id:['card','12345678','ext'].join('_')}
  for(const path of [handoff,spec,guide]){
    assert.deepEqual(policy(id,path,p),{external:true,writable:false,validation:'static'})
    assert.deepEqual(policy(restricted.id,path,restricted),{external:false,writable:false,validation:'local'})
    await assert.rejects(preview({files:[app,path],context:[],local:[]}),{code:'INPUT'})
  }
  for(const path of ['references/other.md','docs/extra.js','specs/001-demo/all.md','references/demo.test.mjs']){
    assert.deepEqual(policy(id,path,p),{external:false,writable:false,validation:'local'})
    await assert.rejects(preview({context:[path]}),{code:'INPUT'})
  }
  await assert.rejects(preview({context:['src/notes.md']}),{code:'INPUT'})
  await assert.rejects(preview({context:['specs/001-demo/plan.md']}),{code:'MISSING'})
  await assert.rejects(preview({sourceMode:'contract'}),{code:'INPUT'})
  await assert.rejects(preview({local:[spec]}),{code:'INPUT'})
  assert.equal(verifications,0)
  const run=await preview()
  assert.deepEqual(run.base,{[spec]:'FROZEN_CHECKS',[guide]:'APPROVED_GUIDE'})
  assert.doesNotMatch(JSON.stringify(run.base),/OWNER_INDEX_ONLY|UNLISTED|UNINDEXED/)
  assert.throws(()=>mergeFiles(run.base,{[guide]:'replacement'},run.spec),{code:'SCOPE'})
  const stage=join(dir,'stage')
  await mkdir(stage,{mode:0o700})
  for(const [path,text] of Object.entries(run.base)){
    await writeSource(stage,path,text,{createOnly:true})
    assert.equal(await readSource(stage,path),text)
  }
  const overlay={[app]:'export const answer = 42'}
  const candidate=await assemble(p,proof,overlay,undefined,run.base)
  assert.deepEqual([...candidate.files.keys()],[app])
  const material=await assemble(restricted,await projectProof(restricted),overlay)
  assert.deepEqual([...material.files.keys()],[app])
  await assert.rejects(assemble(restricted,proof,overlay,undefined,run.base),{code:'SCOPE'})
  assert.deepEqual(candidate.manifest,[{path:app,hash:hash(overlay[app])}])
  const output=join(dir,'candidate')
  await materialize(output,candidate)
  await verifyTree(output,candidate)
  for(const path of [handoff,spec,guide,'references/other.md','docs/extra.js']){
    await assert.rejects(assemble(p,proof,{[path]:'overwrite'}),{code:'SCOPE'})
  }
  await assert.rejects(assemble(p,proof,overlay,undefined,{'references/other.md':'extra'}),{code:'SCOPE'})
  await assert.rejects(assemble(p,proof,overlay,undefined,{...run.base,[guide]:'altered'}),{code:'CHANGED'})
  await assert.rejects(assemble(p,proof,overlay,undefined,{'specs/001-demo/plan.md':'absent'}),{code:'SCOPE'})
  const forged={...proof,files:[...proof.files,{path:'docs/extra.js',hash:hash('UNLISTED')}]}
  await assert.rejects(assemble(p,forged,overlay),{code:'SCOPE'})
  const synthetic=await preview({sourceMode:'contract',context:[]})
  assert.deepEqual(synthetic.base,{})
  await run.verify(account)
  await put(handoff,'LOCAL_CHANGED')
  await assert.rejects(run.verify(account),{code:'CHANGED'})
  await put(guide,'api_key = synthetic-never-send')
  await assert.rejects(preview(),{code:'TOOL_DENIED'})
  assert.equal(verifications,2)
})

test('025 existing standard guides are frozen but excluded from opted-in assembly, even without new roots',async t=>{
  const {dir,put,p}=await fixture(t)
  const home=join(dir,'home'),original=process.env.HOME
  await mkdir(home,{mode:0o700})
  process.env.HOME=home
  t.after(()=>{if(original===undefined)delete process.env.HOME;else process.env.HOME=original})
  const {assemble}=await import('./project-candidate.mjs')
  const {policy}=await import('./engineering-policy.mjs')
  const documents=['README.md','AGENTS.md','DESIGN.md','HANDOFF.md','src/docs/README.md']
  const next={...p,include:['src',...documents.slice(0,4)],documentIndex:{version:1,references:[]}}
  const {documentIndex:_,...old}=next
  await put(app,'export const answer = 42')
  for(const path of documents)await put(path,'LOCAL_DOCUMENT')
  const previous=await projectProof(old),current=await projectProof(next)
  assert.deepEqual(current.files,previous.files)
  assert.notEqual(current.version,previous.version)
  for(const path of documents){
    assert.equal(indexedDocument(next,path),true,path)
    assert.equal(indexedDocument(old,path),false,path)
    assert.deepEqual(policy(id,path,next),{external:true,writable:false,validation:'static'},path)
    assert.equal(policy(id,path,old).writable,true,path)
  }
  assert.deepEqual([...(await assemble(old,previous)).files.keys()].sort(),[...documents,app].sort())
  assert.deepEqual([...(await assemble(next,current,{},undefined,{'README.md':'LOCAL_DOCUMENT'})).files.keys()],[app])
  assert.equal(indexedDocument(next,'src/private/README.md'),false)
  assert.equal(indexedDocument(next,'other/README.md'),false)
  assert.equal(indexedDocument(next,'src/.hidden/DESIGN.md'),false)
})

test('025 unregistered handoff cannot be reintroduced via composition supplements',async t=>{
  const {p,put}=await fixture(t)
  await put(handoff,'OUT_OF_SCOPE')
  await put('tsconfig.json','{}')
  const next={...p,include:['src'],documentIndex:{version:1,references:[]}}
  const {documentIndex:_,...old}=next
  const proof=await projectProof(next)
  let called=false
  await assert.rejects(supplementaryEvidence(next,proof,[handoff],()=>{called=true}),{code:'SCOPE'})
  assert.equal(called,false)
  assert.equal((await supplementaryEvidence(next,proof,['tsconfig.json'])).count,1)
  assert.equal((await supplementaryEvidence(old,await projectProof(old),[handoff])).count,1)
})

test('025 neither delivery tree, the Git patch, manifest nor the ZIP contains read-only documents',async t=>{
  const {dir,p}=await fixture(t)
  const original=process.env.HOME
  process.env.HOME=dir
  t.after(()=>{if(original===undefined)delete process.env.HOME;else process.env.HOME=original})
  const {bundleProject,verifyBundle}=await import('./engineering-bundle.mjs')
  const base=Object.freeze({[spec]:'READ_ONLY',[handoff]:'LOCAL_ONLY',[guide]:'FROZEN_TEXT',
    'src/AGENTS.md':'BOUND_RULES',[app]:'export const value = 1\n'})
  const files=Object.freeze({...base,[app]:'export const value = 2\n','src/maoe.test.mjs':'// frozen test'})
  assert.equal(deliveryFiles(legacy,files),files)
  assert.equal(Object.keys(base).length,5)
  for(const path of ['docs/extra.js','references/unknown.md','src/unknown.md','specs/demo/script.mjs'])
    assert.throws(()=>deliveryFiles(p,{[path]:'tampered'}),{code:'SCOPE'})
  const injected=Object.defineProperty({},guide,{enumerable:true,get(){assert.fail('getter executed')}})
  assert.throws(()=>deliveryFiles(p,injected),{code:'SCOPE'})
  const options={dir:join(dir,'release'),base:deliveryFiles(p,base),files:deliveryFiles(p,files),
    head:null,approval:hash('synthetic-scope')}
  assert.deepEqual(Object.keys(options.base),[app])
  assert.deepEqual(Object.keys(options.files),[app,'src/maoe.test.mjs'])
  await mkdir(options.dir,{mode:0o700})
  const result=await bundleProject(options)
  assert.deepEqual(await verifyBundle(options),result)
  const inspect=(tool,...args)=>execFileSync('/usr/bin/'+tool,args,{
    cwd:join(options.dir,result.repository),encoding:'utf8',timeout:10000,
    env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0',GIT_OPTIONAL_LOCKS:'0'}
  }).trim().split('\n')
  assert.deepEqual(inspect('git','ls-tree','-r','--name-only',result.baseline),[app])
  assert.deepEqual(inspect('git','ls-tree','-r','--name-only',result.commit),[app,'src/maoe.test.mjs'])
  assert.deepEqual(inspect('unzip','-Z1',join(options.dir,result.zip.path)).filter(name=>!name.endsWith('/')),
    [app,'src/maoe.test.mjs'])
  for(const item of [result.patch,result.manifest])
    assert.doesNotMatch(await readFile(join(options.dir,item.path),'utf8'),/\.md|READ_ONLY|LOCAL_ONLY|FROZEN_TEXT|BOUND_RULES/)
  assert.equal(files[guide],'FROZEN_TEXT')
})
