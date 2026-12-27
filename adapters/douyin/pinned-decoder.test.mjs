import {test} from 'node:test'
import assert from 'node:assert/strict'
import {join} from 'node:path'
import {readFileSync} from 'node:fs'
import {parse} from '../../web/node_modules/acorn/dist/acorn.mjs'
import {publicDecoder} from './pinned-decoder.mjs'
import {localImportIssue} from './local-imports.mjs'
const folder=process.env.MAOE_TEST_OPENCARD_BYTES
test('a worker string, a guessed name or payload alone cannot establish vendor identity',()=>{
  assert.equal(publicDecoder('new Worker("x")'),false)
  assert.equal(publicDecoder('// This file is part of meshoptimizer\nvar MeshoptDecoder=1'),false)
})
test('pinned 0.20 decoder: only the two fresh counters can change, local build only',{skip:!folder},async()=>{
  const ref=readFileSync(join(folder,'meshoptimizer-0.20.0/meshopt_decoder.js'),'utf8')
  const body=parse(ref,{ecmaVersion:2022}).body[0].declarations[0].init.callee.body.body
  const rename=name=>[[16,4],[9,3]].reduce((source,[f,i])=>{
    const {start,end}=body[f].body.body[i]
    return source.slice(0,start)+source.slice(start,end).replace(/\bi\b/g,name)+source.slice(end)
  },ref)
  const clean=rename('j')
  assert.equal(publicDecoder(ref),true)
  assert.equal(publicDecoder(clean),true)
  for(const modified of [rename('data'),rename('write'),clean+'\n;fetch("x")',clean+'// a',
    clean.replace('++j','--j'),clean.replace('b9H79T','b9H78T'),clean.replace('result[j]','result[i]')])
    assert.equal(publicDecoder(modified),false)
  for(const [file,ctx,reason] of [
    ['src/lib/vendor/decoder.js',undefined,'BINARY_WORKER'],
    ['src/config/x/index.ts',{offlineBuild:true},'BINARY_WORKER'],
    ['src/lib/vendor/decoder.js',{offlineBuild:true},null],
  ])assert.equal(await localImportIssue(file,Buffer.from(clean),[],ctx),reason)
})
