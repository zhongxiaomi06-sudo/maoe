import test from 'node:test'
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {buildKit} from './kit.mjs'

const folder = new URL('../docs/evidence/native/', import.meta.url)
async function read(file) {
  const raw=await readFile(new URL(file,folder),'utf8')
  assert.doesNotMatch(raw,/\?token=|\/Users\/|Bearer\s|["'](?:cookie|ticket|apiKey|authorization)["']\s*:/i)
  const data=JSON.parse(raw)
  assert.equal(data.mode,'live')
  assert.equal(data.host.native,true)
  assert.equal(data.host.version,'0.3.0-rc.4')
  assert.equal(data.run.status,'complete')
  return data.run
}

test('已存档三方会审核对独立作答、质疑依赖、计量和最终算式',async()=>{
  const {rows,sent}=await read('ad5e91a2-0d79-43df-b301-3fefb55f2c96.json')
  assert.equal(sent,6)
  assert.deepEqual(rows.map(r=>r.id),['deepseek','kimi','codex','kimi','codex','deepseek'])
  assert.equal(new Set(rows.slice(0,3).map(r=>r.provider)).size,3)
  assert.deepEqual(rows.map(r=>r.reads),[[],[],[],[1,2,3],[1,2,3],[1,2,3,4,5]])
  for(const row of rows){
    assert.equal(row.code,null)
    assert.ok(row.input>0 && row.output>0 && row.ms>=0)
  }
  assert.equal(rows.reduce((n,x)=>n+x.input+x.output,0),18630)
  const final=rows[5].text
  for(const [n,d] of [[32,40],[18,20]])assert.ok(final.includes(String(n/d*100)+'%'))
  assert.match(final,/测试条件/)
})

test('已存档交付核对独立存储标识、网页模板、内容策略和文件原文',async()=>{
  const run=await read('b8b1c67d-50bb-44e2-bc6c-3e903569fc77.json')
  assert.match(run.jobId,/^maoe-/)
  assert.deepEqual(run.log.map(r=>r.skill),['build-tracker','package-tracker'])
  assert.equal(run.log[0].input+run.log[0].output,257)
  assert.equal(run.log[1].route,null)
  const files = buildKit(run.log[0].text).files
  assert.deepEqual(files[1],run.work.files[1])
  const artifact=await readFile(new URL(run.id+'.html',folder),'utf8')
  assert.equal(artifact,run.work.files[0].content)
  function normalize(html){
    const script=html.match(/<script>([\s\S]+)<\/script>/)[1]
    const digest=createHash('sha256').update(script).digest('base64')
    assert.ok(html.includes("'sha256-"+digest+"'"))
    return html.replace(digest,'<hash>').replace(/\}\)\("[a-f0-9-]{36}"/,'})("<id>"')
  }
  assert.notEqual(artifact,files[0].content)
  assert.equal(normalize(artifact),normalize(files[0].content))
})
