import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {link,mkdir,mkdtemp,realpath,rename,rm,symlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {assemble} from '../../web/project-candidate.mjs'
import {compose} from '../../web/composition.mjs'
import {migrationProof,projectDirectory,projectProof,readBound,validInclude} from '../../web/project-proof.mjs'
import {policy} from '../../web/engineering-policy.mjs'

const active='upload-assets/cover.png'
const unused='upload-assets/other.png'
const documentIndex={version:1,references:[]}

async function fixture(t){
  const root=await realpath(await mkdtemp(join(tmpdir(),'maoe-images-')))
  t.after(()=>rm(root,{recursive:true,force:true}))
  const file=name=>join(root,name)
  const put=(name,data)=>writeFile(file(name),data)
  for(const name of ['src','opencard/src','upload-assets'])await mkdir(file(name),{recursive:true})
  await put('src/index.ts',"import cover from '../upload-assets/cover.png'")
  await put('opencard/src/main.tsx',"import cover from '../../upload-assets/cover.png'")
  await put(active,'fixture')
  await put(unused,'not referenced')
  const prior={root,id:'card_1234_ext',identity:await projectDirectory(root),include:['opencard','src']}
  const next={...prior,documentIndex}
  const exact={...next,include:[...prior.include,active]}
  return {prior,next,exact,file,put}
}

test('only a direct static image import yields a proposal, with no automatic grant',async t=>{
  const {prior,next,exact,put}=await fixture(t)
  await put('src/extra.ts',[
    "// import image from '../upload-assets/comment.png'",
    "const x = \"import b from '../upload-assets/quote.png'\"",
    "import type A from '../upload-assets/type.png'",
    "import {type C} from '../upload-assets/typeOnly.png'",
    "const lazy = import('../upload-assets/lazy.png')",
    "import k from '../upload-assets/secret.png'",
    "import z from '../upload-assets/.hidden.png'",
    "import bad from '../upload-assets/code.ts'",
    "import n from '../upload-assets/folder/child.png'",
    "import a from '../upload-assets/folder/../escaped.png'",
    "import e from '../../upload-assets/outside.png'"
  ].join('\n'))
  await put('src/extra.test.ts',"import a from '../upload-assets/test.png'")
  await put('src/image.d.ts',"import a from '../upload-assets/declared.png'")
  const imports=new Set()
  const original=await migrationProof(prior,next,imports)
  assert.deepEqual([...imports],[active])
  for(const proof of [original,await projectProof(prior),await projectProof(next)]){
    assert.equal(proof.files.some(f=>f.path.endsWith('.png')),false)
  }
  assert.equal(validInclude(exact.include),false)
  assert.equal(validInclude(exact.include,exact),true)
  for(const name of ['.hidden.png','secret.png','test.ts','sub/child.png','a.svg','x.txt.png']){
    assert.equal(validInclude(['src','upload-assets/'+name],exact),false)
  }
  const proof=await projectProof(exact)
  const candidate=await assemble(exact,proof)
  assert.equal(candidate.files.get(active).toString(),'fixture')
  assert.equal(candidate.files.has(unused),false)
  assert.deepEqual(policy(exact.id,active,exact),{external:false,writable:false,validation:'local'})
  await assert.rejects(assemble(exact,proof,{[active]:'text'}),{code:'SCOPE'})
  const hash=proof.files.find(f=>f.path===active).hash
  await assert.rejects(readBound(exact.root,unused,hash,exact.identity,exact.id,exact),{code:'SCOPE'})
  await put(unused,'irrelevant change')
  assert.equal((await projectProof(exact)).version,proof.version)
  await put(active,'changed')
  assert.notEqual((await projectProof(exact)).version,proof.version)
  await assert.rejects(assemble(exact,proof),{code:'CHANGED'})
  await put('src/index.ts','export {}')
  await put('opencard/src/main.tsx',"import other from '../../upload-assets/other.png'")
  assert.equal((await projectProof(exact)).files.some(f=>f.path.endsWith('.png')),false)
})

test('overlay and block composition drop an exact image only after its last import disappears',async t=>{
  const {exact,prior}=await fixture(t)
  const proof=await projectProof(exact)
  const original=await assemble(exact,proof)
  const targets=['src/index.ts','opencard/src/main.tsx']
  const text='export const answer = 42'
  const primary='a'.repeat(64),source='src/rule.ts'
  const load=async()=>({frame:'b'.repeat(64),files:{[source]:text},
    run:{profile:exact,proof,spec:{files:[source]}}})
  for(const count of [1,2]){
    const replace=targets.slice(0,count)
    const overlay=Object.fromEntries(replace.map(path=>[path,text]))
    const final=await assemble(exact,proof,overlay)
    assert.equal(final.files.has(active),count===1)
    assert.equal(final.manifest.some(row=>row.path===active),count===1)
    const blocks=replace.map(target=>({order:primary,source,targets:[target],first:1,last:1,
      beforeHash:createHash('sha256').update(original.files.get(target)).digest('hex')}))
    const preview=await compose({primary,input:{base:proof.version,blocks},load,guard:async()=>{}})
    assert.equal(preview.count,final.files.size)
    assert.equal(preview.candidate,final.version)
  }
  const changed=await assemble(exact,proof,{[targets[0]]:"import img from '../upload-assets/other.png'",
    [targets[1]]:text})
  assert.equal(changed.files.has(active)||changed.files.has(unused),false)
  const legacy={...prior,include:[...prior.include,'upload-assets']}
  const all=await assemble(legacy,await projectProof(legacy),Object.fromEntries(targets.map(path=>[path,text])))
  assert.ok(all.files.has(active)&&all.files.has(unused))
})

test('non-card projects cannot opt in and existing directory grants keep their scope',async t=>{
  const {prior,next,exact}=await fixture(t)
  const id='demo',imports=new Set()
  await migrationProof({...prior,id},{...next,id},imports)
  assert.equal(imports.size,0)
  await assert.rejects(projectProof({...exact,id}),{code:'INPUT'})
  const include=[...prior.include,'upload-assets']
  const proof=await migrationProof({...prior,include},{...next,include},imports)
  assert.equal(imports.size,0)
  assert.deepEqual(proof.files.filter(f=>f.path.endsWith('.png')).map(f=>f.path),[active,unused])
  assert.equal(validInclude([...include,active],exact),false)
  assert.equal(validInclude([...exact.include,'UPLOAD-ASSETS'],exact),false)
})

test('image grants reject links, directories and nested repositories',async t=>{
  const {file,exact}=await fixture(t)
  await rm(file(active))
  await symlink(file(unused),file(active))
  assert.equal((await projectProof(exact)).skipped.linked,1)
  await rm(file(active))
  await link(file(unused),file(active))
  assert.equal((await projectProof(exact)).skipped.linked,1)
  await rm(file(active))
  await mkdir(file(active))
  await assert.rejects(projectProof(exact),{code:'SCOPE'})
  await rm(file(active),{recursive:true})
  await mkdir(file('upload-assets/.git'))
  await assert.rejects(projectProof(exact),{code:'SCOPE'})
  await rename(file('upload-assets'),file('elsewhere'))
  await symlink(file('elsewhere'),file('upload-assets'))
  await assert.rejects(projectProof(exact),{code:'SCOPE'})
})
