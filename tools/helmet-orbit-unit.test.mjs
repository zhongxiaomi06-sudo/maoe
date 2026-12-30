// Synthetic source strings only. Even the non-pinned launcher throws if run.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {example} from './helmet-heating-fixture.mjs'
import {analyze,analyzeHold,analyzeHoldSources,analyzeHoldIsolation} from './helmet-gesture.mjs'
import {orbitUnit} from './helmet-orbit-unit.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const base=example().data
const line='sampleTable.spin=function(value){/* 内部 🍂 */throw "NEVER_RUN"};'
const anchor='throw "DISCARDED_START"'
function fixture(extra=line,at=anchor){
  const original=structuredClone(base.original)
  original.source=original.source.replace(at,()=>extra+'\n'+at)
  original.sha256=sha(original.source)
  const r=analyze(original,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(x=>x.proof)
  const data={original,proofs,hold:base.hold}
  data.history=analyzeHold(data).proof
  data.sources=analyzeHoldSources(data).proof
  return {data,isolation:analyzeHoldIsolation(data).proof}
}
const ok=fixture('// 前导 🍃\n'+line+'\nsampleTable.four=function(x){};\n'+
  'function dispatch(key){return sampleTable[key]}')
function deny({data,isolation},pin=sha(line),message=/^Error: ORBIT_[A-Z_]+$/){
  assert.throws(()=>orbitUnit(data,isolation,pin),message)
}

test('one original unit, six selected display statements and one registration in source order',()=>{
  const {data,isolation}=ok
  const before=JSON.stringify(ok)
  const result=orbitUnit(data,isolation,sha(line))
  assert.deepEqual(Object.keys(result).sort(),['declarations','fn','ports','sources','stmt','u'])
  const {u,stmt,fn,declarations,sources,ports}=result
  assert.equal(u.file.text,data.original.source)
  assert.equal(stmt.getText(u.file),line)
  assert.equal(fn,stmt.expression.right)
  assert.ok(u.bound(stmt.expression.left.expression,declarations.get('registry')))
  assert.equal(declarations.size,11)
  for(const [key,pin] of Object.entries(data.original.display)){
    const d=declarations.get(key),object=['registry','audio'].includes(key)
    assert.ok(object?ts.isVariableDeclaration(d):ts.isFunctionDeclaration(d))
    assert.equal(sha((object?d.parent.parent:d).getText(u.file)),pin)
  }
  assert.deepEqual(ports,['node','image','makePulse','sound','complete'])
  assert.deepEqual(sources.map(s=>sha(s.getText(u.file))),[
    ...['registry','background','layer','position','meter','ambience'].map(k=>data.original.display[k]),
    sha(line),
  ])
  assert.ok(sources.every((s,i)=>s.parent===stmt.parent&&(!i||sources[i-1].end<=s.getStart(u.file))))
  assert.equal(JSON.stringify(ok),before)
})

test('earlier registration remains at its physical position among the declarations',()=>{
  const {data,isolation}=fixture(line,'function position(')
  const {sources,stmt}=orbitUnit(data,isolation,sha(line))
  assert.equal(sources[3],stmt)
})

test('revalidates all nine proofs, the source and prior pins against the same original',()=>{
  for(let i=0;i<9;i++){
    const item=structuredClone(ok)
    const invalid='0'.repeat(64)
    if(i<6)item.data.proofs[i]=invalid
    else if(i===8)item.isolation=invalid
    else item.data[i===6?'history':'sources']=invalid
    deny(item,sha(line),/^Error: ORBIT_HISTORY$/)
  }
  for(const change of [
    d=>{d.original.source+=' '},
    d=>{d.original.pins[2]=sha(line)},
    d=>{d.original.display.image=d.original.display.node},
    d=>{d.hold=sha(line)},
  ]){
    const item=structuredClone(ok)
    change(item.data)
    deny(item)
  }
})

test('a complete unique sibling is required, with UTF-8 content and semicolon intact',()=>{
  for(const pin of [null,'',sha(line).toUpperCase(),sha(line.slice(0,-1)),
    sha(line.replace('🍂','🍃')),sha(' '+line),ok.data.hold,...ok.data.original.pins,
    ok.data.original.display.registry])deny(ok,pin)
  deny(fixture('function nested(){'+line+'}'))
  deny(fixture(line+'\n'+line))
  deny(fixture(line,'const sampleTable={};'))
})

test('the new slot must be on the original table and take one ordinary anonymous parameter',()=>{
  const expressions=['x=>x','function named(x){}','async function(x){}','function*(x){}',
    'function(){}','function(a,b){}','function(x=0){}','function(...x){}',
    'function({x}){}','function(x){var x}']
  const variants=expressions.map((rhs,i)=>'sampleTable.slot'+i+'='+rhs+';')
  variants.push('otherTable.spin=function(x){};')
  const malformed=fixture(variants.join('\n'))
  for(const s of variants)deny(malformed,sha(s))
  for(const key of ['constructor','prototype','__proto__','then','toString','collect']){
    const s=line.replace('.spin=','.'+key+'=')
    deny(fixture(s),sha(s))
  }
})

test('reject overwrites, computed writes, updates, deletes and aliases of the table',()=>{
  for(const fragment of [
    'sampleTable.spin=function(x){};','sampleTable.spin+=1;','sampleTable.spin++;',
    'delete sampleTable.spin;','delete (sampleTable.spin);','[sampleTable.spin]=[];',
    'const alias=sampleTable;','publish(sampleTable);','const copy={sampleTable};',
    'Object.defineProperty(sampleTable,"spin",{});','delete sampleTable[unknown];',
    'for(sampleTable.spin of []){}','({x:sampleTable.spin}={});',
    'sampleTable.__proto__.spin=null;','sampleTable["constructor"];','sampleTable[key].x=1;',
  ])deny(fixture(line+'\n'+fragment))
  // Computed assignments are blocked even earlier by the inherited proof.
  assert.throws(()=>fixture(line+'\nsampleTable[unknown]++;'),/GESTURE_HOLD_KEY/)
})
