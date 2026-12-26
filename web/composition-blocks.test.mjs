// All inputs are synthetic byte arrays. No project registration or model.
import {createHash} from 'node:crypto'
import test from 'node:test'
import assert from 'node:assert/strict'
import {applyBlocks} from './composition-blocks.mjs'

const id='card_123_ext',source='src/add.mjs',order='a'.repeat(64)
const a='src/one.tsx',b='opencard/src/two.jsx'
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const old='const n=1\r\nconst m=2\r'
const before='// 中文🙂\r\n'+old+'\nexport const value=n+m'
const replacement='const n=3\r\nconst m=5\r'
function plan(){
  return {
    id,files:new Map([[a,Buffer.from(before)],[b,Buffer.from('前\n'+old+'\n后\n')]]),
    blocks:[{order,source,targets:[a,b],first:2,last:3,beforeHash:hash(old)}],
    getSource:(key,name)=>{
      assert.equal(key,order)
      assert.equal(name,source)
      return replacement+'\n'
    },
  }
}
const denied=(input,code)=>assert.throws(()=>applyBlocks(input),code?{code}:
  error=>['INPUT','CHANGED','SCOPE'].includes(error.code)&&error.message===error.code)

test('whole frozen source preserves CR, Unicode, surrounding bytes and each target final LF',()=>{
  const input=plan()
  input.files.set('unrelated.png',Buffer.from([0xff]))
  const originals=new Map([...input.files].map(([p,data])=>[p,Buffer.from(data)]))
  const block=structuredClone(input.blocks)
  const out=applyBlocks(input)
  assert.ok(out instanceof Map)
  assert.deepEqual([...out.keys()],[a,b])
  assert.deepEqual(out.get(a),Buffer.from(before.replace(old,replacement)))
  assert.deepEqual(out.get(b),Buffer.from('前\n'+replacement+'\n后\n'))
  out.get(a).fill(0)
  assert.deepEqual(input.files,originals)
  assert.deepEqual(input.blocks,block)
})

test('out-of-order blocks use initial offsets and pick only exact inclusive source lines',()=>{
  const input=plan()
  input.files.set(a,Buffer.from('one\ntwo\nthree\nfour\n'))
  const make=(first,last,old,pickFirst,pickLast)=>({
    order,source,targets:[a],first,last,beforeHash:hash(old),pickFirst,pickLast,
  })
  input.blocks=[make(3,4,'three\nfour',4,4),make(1,1,'one',2,3)]
  let calls=0
  input.getSource=()=>{calls++;return 'not selected\nalpha\nbeta\ngamma\nnot selected\n'}
  const out=applyBlocks(input)
  assert.equal(calls,1)
  assert.deepEqual(out,new Map([[a,Buffer.from('alpha\nbeta\ntwo\ngamma\n')]]))
  assert.equal(input.files.get(a).toString(),'one\ntwo\nthree\nfour\n')
})

test('removes exactly one terminal LF and does not normalize BOM or mixed endings',()=>{
  const input=plan()
  input.files.set(a,Buffer.from('\uFEFFone\nword\nword-suffix'))
  Object.assign(input.blocks[0],{targets:[a],first:2,last:2,beforeHash:hash('word')})
  input.getSource=()=> 'next\n\n'
  assert.equal(applyBlocks(input).get(a).toString(),'\uFEFFone\nnext\n\nword-suffix')
})

test('a source name is bound to its own order and alternate spellings are not aliases',()=>{
  const input=plan()
  const other='b'.repeat(64)
  input.blocks.push({...input.blocks[0],order:other,first:4,last:4,targets:[a],
    beforeHash:hash('export const value=n+m')})
  input.getSource=key=>key===other?'export const value=n-m':replacement
  assert.equal(applyBlocks(input).get(a).toString(),'// 中文🙂\r\n'+replacement+'\nexport const value=n-m')
  input.blocks[1].source='src/Add.mjs'
  input.blocks[1].order=order
  denied(input,'SCOPE')
  const alias=plan()
  alias.files.set('SRC/unrelated.ts',Buffer.from('unselected'))
  denied(alias,'SCOPE')
})

test('ambiguous, overlapping, stale and unchanged blocks never yield partial results',()=>{
  for(const bytes of [old+'\n'+old,'前\n'+old+'\n'+old+'\n','前\nconst n=2\r\nconst m=2\r\n后']){
    const input=plan()
    input.files.set(b,Buffer.from(bytes))
    denied(input,'CHANGED')
    assert.equal(input.files.get(a).toString(),before)
  }
  const input=plan()
  input.blocks.push({...input.blocks[0],targets:[a],first:3,last:4,beforeHash:hash('const m=2\r\nexport const value=n+m')})
  denied(input,'INPUT')
  input.blocks.pop()
  input.getSource=()=>old+'\n'
  denied(input,'CHANGED')
  input.blocks[0].beforeHash='0'.repeat(64)
  denied(input,'CHANGED')
})

test('bounds and both ends of the source range are mandatory and no terminal phantom line exists',()=>{
  const patches=[{first:0},{first:3,last:2},{first:1.2},{last:99},{first:'2'},{pickFirst:1},
    {pickLast:2},{pickFirst:0,pickLast:1},{pickFirst:3,pickLast:3},{pickFirst:1,pickLast:Infinity},
    {pickFirst:undefined,pickLast:undefined},{beforeHash:'a'.repeat(63)},{order:'B'.repeat(64)}]
  for(const patch of patches){
    const input=plan()
    Object.assign(input.blocks[0],patch)
    denied(input,'INPUT')
  }
  const input=plan()
  Object.assign(input.blocks[0],{targets:[b],first:5,last:5,beforeHash:hash('')})
  denied(input,'INPUT')
})

test('only registered writable code paths and executable source modules are considered',()=>{
  const paths=['src/../one.tsx','src/.env','scripts/admin.mjs','src/thing.d.ts','src/thing.d.mts',
    'src/a.test.mjs','src/credentials.ts','src/app.config.ts','src/a.json','src/style.css',
    'src/README.md','src/../../x.ts','/absolute.js','src/ｆoo.js']
  for(const path of paths){
    const input=plan()
    input.files.set(path,Buffer.from(before))
    input.blocks[0].targets=[path]
    denied(input,'SCOPE')
  }
  for(const path of [...paths,'src/view.tsx','src/view.jsx']){
    const input=plan()
    input.blocks[0].source=path
    input.getSource=()=>replacement
    denied(input,'SCOPE')
  }
  const missing=plan()
  missing.files.delete(b)
  denied(missing,'SCOPE')
  const alias=plan()
  alias.files.set('src/ONE.tsx',Buffer.from(before))
  denied(alias,'SCOPE')
  const duplicate=plan()
  duplicate.blocks[0].targets=[a,a]
  denied(duplicate,'INPUT')
})

test('invalid UTF-8, NUL, broken strings and unapproved delivery never leak supplied details',()=>{
  for(const data of [Buffer.from([0xff,0x0a]),Buffer.from('x\0\n'+old),before]){
    const input=plan()
    input.files.set(a,data)
    denied(input,'SCOPE')
  }
  for(const value of [null,Buffer.from('x'),'x\0y','\ud800',undefined]){
    const input=plan()
    input.getSource=()=>value
    denied(input,'SCOPE')
  }
  const unauthorized=plan()
  unauthorized.getSource=()=>{throw Error('untrusted diagnostic')}
  denied(unauthorized,'SCOPE')
})

test('unknown fields, getters, proxies, inherited properties and sparse arrays are rejected as data',()=>{
  const extra=plan()
  extra.blocks[0].content='arbitrary'
  denied(extra,'INPUT')
  denied({...plan(),apply:true},'INPUT')
  denied({...plan(),blocks:[]},'INPUT')
  denied({...plan(),blocks:new Array(1)},'INPUT')
  let invoked=false
  const trap=()=>{invoked=true;throw Error()}
  const input=plan()
  const sample=input.blocks[0]
  input.blocks=[Object.create(sample)]
  denied(input,'INPUT')
  input.blocks=[new Proxy(sample,{ownKeys:trap})]
  denied(input,'INPUT')
  input.blocks=[Object.defineProperty({...sample},'first',{get:trap})]
  denied(input,'INPUT')
  input.blocks=[{...sample,targets:Object.defineProperty([a],'0',{get:trap})}]
  denied(input,'INPUT')
  assert.equal(invoked,false)
})
