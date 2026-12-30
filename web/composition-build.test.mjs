import {test} from 'node:test'
import {strict as assert} from 'node:assert'
import {existsSync} from 'node:fs'
import {mkdtemp,realpath,rm,mkdir,writeFile,readdir,readFile,symlink} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {buildPreview} from './composition-build.mjs'
import {digest} from './studio-delegate.mjs'

const options={skip:!existsSync('/opt/homebrew/bin/python3')}
async function setup(t,mutate=async()=>{}){
  const dir=await mkdtemp(join(await realpath(tmpdir()),'isolated-host-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const bytes=Buffer.from('<!doctype html><main>OK</main>'),dependencies=digest('dependencies')
  const candidate={version:digest('version'),files:new Map([['index.html',bytes]])}
  const adapter={async buildH5({root}){
    for(const name of ['.maoe-h5','node_modules','dist','dist/h5'])await mkdir(join(root,name))
    const dist=join(root,'dist/h5')
    await writeFile(join(dist,'index.html'),await readFile(join(root,'index.html')))
    await mutate(root)
    return {ok:true,code:'OK',dist,dependencies}
  }}
  return {dir,candidate,adapter,seal:digest('seal'),verify:async()=>{}}
}
test('only the verified output survives the staging sandbox, bound to proof and dependencies',options,async t=>{
  const input=await setup(t)
  const result=await buildPreview(input)
  assert.equal(result.ok,true)
  assert.equal(result.files,1)
  assert.deepEqual(await readdir(result.directory),['index.html'])
  const expected=digest(JSON.stringify([{path:'index.html',hash:digest(input.candidate.files.get('index.html'))}]))
  assert.equal(result.dist,expected)
  assert.equal(result.evidence,digest(JSON.stringify({seal:input.seal,candidate:input.candidate.version,
    dependencies:result.dependencies,dist:expected})))
  const second=await buildPreview({...input,seal:digest('other')})
  assert.notEqual(second.evidence,result.evidence)
  assert.notEqual(second.directory,result.directory)
})
test('only explicitly supported preview profiles can produce separately marked evidence',options,async t=>{
  const input=await setup(t)
  const h5Profile='sample-profile'
  await assert.rejects(buildPreview({...input,h5Profile}),{code:'SCOPE'})
  input.adapter.h5Profiles=[h5Profile]
  await assert.rejects(buildPreview({...input,h5Profile}),{code:'CHANGED'})
  const build=input.adapter.buildH5
  input.adapter.buildH5=async args=>({...await build(args),h5Profile:args.h5Profile})
  const base=await buildPreview(input)
  const alt=await buildPreview({...input,h5Profile})
  assert.equal(base.dist,alt.dist)
  assert.equal(base.observationOnly,undefined)
  assert.equal(alt.observationOnly,true)
  assert.equal(alt.h5Profile,h5Profile)
  assert.notEqual(alt.evidence,base.evidence)
})

test('unavailable output inspection after transfer is distinct from proven byte drift',async t=>{
  for(const missing of [true,false]){
    const input=await setup(t)
    input.face=input.candidate
    let calls=0
    input.adapter.face={
      source:()=>'/',
      async compile(args){
        return {...await input.adapter.buildH5(args),dist:join(args.root,'dist')}
      },
      async manifest(){
        if(++calls===2&&missing)return undefined
        return {dist:digest('manifest'+calls),files:1,bytes:5}
      }
    }
    if(missing){
      const failure=await buildPreview(input)
      assert.equal(failure.ok,false)
      assert.equal(failure.code,'PREVIEW_INPUT')
      assert.equal(failure.reason,'MANIFEST_UNAVAILABLE')
    }else await assert.rejects(buildPreview(input),{code:'CHANGED'})
    assert.equal(calls,2)
    assert.deepEqual(await readdir(input.dir),[])
  }
})

test('a rejected manifest still identifies an observation-only build without retaining it',options,async t=>{
  const input=await setup(t,root=>symlink('../../index.html',join(root,'dist/h5/linked.html')))
  const h5Profile='sample-profile'
  input.adapter.h5Profiles=[h5Profile]
  const build=input.adapter.buildH5
  input.adapter.buildH5=async args=>({...await build(args),h5Profile:args.h5Profile})
  const result=await buildPreview({...input,h5Profile})
  assert.deepEqual(result,{ok:false,code:'PREVIEW_INPUT',dependencies:digest('dependencies'),
    h5Profile,observationOnly:true})
  assert.deepEqual(await readdir(input.dir),[])
})

test('refuses source edits, linked outputs and stale receipts and leaves no candidate output',options,async t=>{
  for(const mutate of [root=>writeFile(join(root,'index.html'),'edited'),
    root=>symlink('../../index.html',join(root,'dist/h5/extra.html')),null]){
    const input=await setup(t,mutate??(async()=>{}))
    if(!mutate){
      let calls=0
      input.verify=async()=>{if(++calls===3)throw Object.assign(Error('CHANGED'),{code:'CHANGED'})}
    }
    if(!mutate)await assert.rejects(buildPreview(input),{code:'CHANGED'})
    else await buildPreview(input).then(r=>assert.equal(r.code,'PREVIEW_INPUT'),e=>assert.equal(e.code,'CHANGED'))
    assert.deepEqual(await readdir(input.dir),[])
  }
})
