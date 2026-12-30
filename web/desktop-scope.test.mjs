import test,{before,after} from 'node:test'
import {mkdtemp,rmdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import assert from 'node:assert/strict'

// The host privacy list must never affect a synthetic counter fixture.
const home=process.env.HOME
let scratch,desktopScopeIssue,mergeFiles,clean
before(async()=>{
  scratch=await mkdtemp(join(tmpdir(),'maoe-counter-'))
  process.env.HOME=scratch
  ;({desktopScopeIssue}=await import('./desktop-scope.mjs'))
  ;({mergeFiles}=await import('./engineering-contract.mjs'))
  ;({clean}=await import('./project-files.mjs'))
})
after(async()=>{
  if(home===undefined)delete process.env.HOME
  else process.env.HOME=home
  if(scratch)await rmdir(scratch)
})

const game='src/desktop/game.js',suite='src/desktop/maoe.test.mjs',style='src/desktop/style.css'
const spec={files:[game,style],tests:[suite]}
const current=Object.freeze({[game]:'void 0',[style]:'body{}',[suite]:'// frozen'})
const sample='let epoch=0; function restart(){ epoch++; const token = epoch; return () => token !== epoch; }'
const report=source=>desktopScopeIssue(current,{files:{[game]:source}},spec)

test('recognizes a possible generation guard without changing the rejected input or granting a merge',()=>{
  for(const source of [sample,sample.replace('epoch++','++epoch').replace('!==','==='),
    sample.replace('token !== epoch','epoch === token').replaceAll('epoch','generation')]){
    const changes=Object.freeze({[game]:source})
    assert.equal(clean(source),false)
    assert.throws(()=>mergeFiles(current,changes,spec),{code:'SCOPE'})
    assert.deepEqual(desktopScopeIssue(current,Object.freeze({files:changes}),spec),{issue:'COUNTER_PATTERN'})
    assert.equal(changes[game],source)
    assert.throws(()=>mergeFiles(current,changes,spec),{code:'SCOPE'})
  }
})

test('literal and mixed credential assignments remain policy failures even on the same line',()=>{
  for(const source of ['const token="synthetic";',sample+' const password="synthetic";',
    sample.replace('return','const secret="synthetic";return'),sample+' // token = synthetic',
    'const line="const token = epoch";',sample+' }']){
    assert.deepEqual(report(source),{issue:'SOURCE_POLICY'})
  }
  assert.deepEqual(desktopScopeIssue(current,{files:{[game]:sample,[style]:'/* token=synthetic */'}},spec),
    {issue:'SOURCE_POLICY'})
})

test('rejects ambiguous, rebound, shadowed, missing and externally used counters',()=>{
  for(const source of [sample.replace('epoch++','epoch = input'),sample.replace('epoch++',''),
    sample.replace('epoch++','epoch++; consume(epoch)'),sample.replace('epoch++','send(epoch++)'),
    sample.replace('epoch=0','epoch=input'),sample.replace('epoch; return','epoch; send(token); return'),
    sample.replace('() =>','(epoch) =>'),sample.replace('() =>','(token) =>'),
    sample.replace('!==','=='),sample.replace('token !== epoch','token !== different'),
    sample.replace('const token','let token'),sample+' eval("epoch=3")']){
    assert.deepEqual(report(source),{issue:'SOURCE_POLICY'})
  }
})

test('initial pages only report structural hints, never credentials, program text or exemptions',async()=>{
  const {desktopPageIssue}=await import('./desktop-scope.mjs')
  const diagnostic=source=>{
    const files={[game]:source}
    assert.throws(()=>mergeFiles(current,files,spec),{code:'SCOPE'})
    const result=desktopPageIssue(current,{files},spec)
    assert.throws(()=>mergeFiles(current,files,spec),{code:'SCOPE'})
    assert.equal(result.issue,'SOURCE_POLICY')
    return result.identifierSites
  }
  const candidate='let loadToken=0; const myToken=loadToken; if(myToken===loadToken) ready()'
  assert.deepEqual(diagnostic(candidate),['ALIAS','COMPARISON','ZERO'])
  for(const src of [candidate+'; const password="dummy"',candidate+'; // token=x',
    'const mountToken="dummy"', 'const line="xToken === y"', 'if(apiToken==="dummy")go()',
    'let loadToken=getSecret()',candidate+';if('])assert.equal(diagnostic(src),undefined)
})

test('authenticated page diagnostic reports fixed coarse areas without echoing any data',async()=>{
  const {desktopPageIssue}=await import('./desktop-scope.mjs')
  const html='src/desktop/index.html'
  const files=Object.freeze({
    [game]:'const keyName="\u200b"; let token="dummy-value"',
    [style]:'.test{opacity:0.13500000000}',
    [html]:'<p>sample@example.invalid</p>'
  })
  const page={...spec,files:[...spec.files,html]}
  const blocked=()=>assert.throws(()=>mergeFiles(current,files,page),{code:'SCOPE'})
  blocked()
  assert.deepEqual(desktopPageIssue(current,{files},page),{
    issue:'SOURCE_POLICY',areas:[
      {area:'SCRIPT',signals:['CONTROL','ASSIGNMENT']},
      {area:'MARKUP',signals:['OTHER']},
      {area:'STYLE',signals:['NUMBER']}
    ]
  })
  blocked()
  assert.deepEqual(desktopPageIssue(current,{files:{...files,[suite]:'x'}},page),
    {issue:'FROZEN_TEST'})
  assert.deepEqual(desktopPageIssue(current,{files:{...files,other:'x'}},page),
    {issue:'EXTRA_PATH'})
})

test('distinguishes contract shape, frozen suite, paths, UTF-8 limit and unproven refusals',()=>{
  for(const [answer,issue] of [[{files:{[game]:'x'},extra:true},'OUTPUT_SHAPE'],
    [{files:{[suite]:'attempt'}},'FROZEN_TEST'],[{files:{'private.js':'x'}},'EXTRA_PATH'],
    [{files:{[game]:'字'.repeat(16001)}},'FILE_BYTES'],[{files:{[game]:null}},'OUTPUT_SHAPE'],
    [{files:{[game]:'   '}},'OUTPUT_SHAPE'],[{files:{[game]:'void 0'}},'UNPROVEN'],
    [{files:{[game]:'void 1'}},'UNPROVEN']]){
    assert.deepEqual(desktopScopeIssue(current,answer,spec),{issue})
  }
})
