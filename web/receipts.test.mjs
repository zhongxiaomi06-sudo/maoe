// Offline consistency checks for the three archived, synthetic runs. These
// records are local observations, not independent attestations from vendors.
import { redactNames } from './private-names.mjs'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const read = name => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'))
const load = id => read('../docs/evidence/council/'+id+'.json')
const rates = load('b15b63a9-26cd-4f09-b07d-21bb490c5ade')
const save = load('bce54430-0478-4a5c-bb3e-9e2559853b42')
const failure = load('b08bb6ad-fc1b-4037-9524-b4dd98c82ace')

test('archived trials retain separate DSH children, stored dependencies and measured usage', () => {
  const children = new Set()
  for (const [rec,lead,input,output] of [[rates,'deepseek',38495,933],[save,'codex',11419,1014]]) {
    const {rows,sent,status} = rec.complete
    assert.equal(rec.host.host,'dsh')
    assert.equal(status,'complete')
    assert.equal(sent,6)
    assert.equal(rec.complete.lead.id,lead)
    assert.deepEqual(rows.map(r=>r.sequence),[1,2,3,4,5,6])
    assert.deepEqual(rows.map(r=>r.reads),[[],[],[],[1,2,3],[1,2,3],[1,2,3,4,5]])
    assert.deepEqual(rows.map(r=>r.phase),['blind','blind','blind','challenge','challenge','revision'])
    assert.deepEqual(rows.slice(0,3).map(r=>r.provider),['ark','maoe-kimi','maoe-codex'])
    assert.deepEqual(rows.slice(3,5).map(r=>r.id),rows.slice(0,3).map(r=>r.id).filter(id=>id!==lead))
    assert.equal(rows.at(-1).id,lead)
    for (const row of rows) {
      assert.ok(row.childId && !children.has(row.childId))
      children.add(row.childId)
      const profile=rec.profiles.find(p=>p.id===row.id)
      assert.equal(row.provider,profile.provider)
      assert.equal(row.model,profile.model)
      assert.ok(!row.code && row.text && row.input>0 && row.output>0)
      assert.ok(redactNames(row.text)===row.text)
      assert.doesNotMatch(row.text,/\/Users\/|@/)
    }
    assert.equal(rows.reduce((n,r)=>n+r.input,0),input)
    assert.equal(rows.reduce((n,r)=>n+r.output,0),output)
  }
})

test('browser replay matches redacted archive and the arithmetic can be checked independently',()=>{
  assert.deepEqual(read('meeting-proof.json'),rates)
  assert.ok(rates.redactions)
  const rows = rates.complete.rows
  assert.match(rows[0].text,/两组均按80%/)
  for(const row of rows.slice(3)){
    assert.ok(row.text.includes(String(14/20*100)+'%'))
    if(row.phase==='challenge')assert.match(row.text,/DeepSeek/)
  }
  assert.doesNotMatch(JSON.stringify(save),/称呼已隐去/)
  assert.match(save.complete.rows.at(-1).text,/并发重试/)
})

test('failed run retains unknown costs and ends before the paid review stages',()=>{
  const {rows,status,sent,changed} = failure.complete
  assert.equal(status,'incomplete')
  assert.equal(sent,3)
  assert.equal(changed,false)
  assert.deepEqual(rows.map(r=>r.phase),['blind','blind','blind'])
  assert.deepEqual(rows.map(r=>r.code),[null,'PROTOCOL','PROTOCOL'])
  assert.equal(rows[0].input+rows[0].output,330)
  assert.ok(rows.slice(1).every(r=>r.input===null && r.output===null && r.text===null))
})
