import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import test from 'node:test'
import {buildKit} from './kit.mjs'

const fields = [
  {label: '活动', type: 'text'}, {label: '人数', type: 'number'}, {label: '日期', type: 'date'},
]
const blueprint = {title: '社团活动', purpose: '记录每次活动的人数与日期。', fields}
const compile = changes => buildKit(JSON.stringify({...blueprint, ...changes}))

test('字段顺序、类型和说明保留在离线页面和独立字段文件中', () => {
  for (const defs of [fields.slice(0, 2), fields, [...fields, ...fields.map(f => ({...f, label: '原' + f.label}))]]) {
    const data = {...blueprint, fields: defs}
    const result = buildKit('\x60\x60\x60json\n' + JSON.stringify(data) + '\n\x60\x60\x60')
    assert.equal(result.ok, true)
    assert.deepEqual(result.files.map(x => x.name), ['index.html', 'fields.json'])
    assert.deepEqual(JSON.parse(result.files[1].content), data)
    assert.ok(result.files[0].content.includes(JSON.stringify(data)))
    assert.ok(result.report.includes(String(defs.length)))
  }
})

test('拒绝内容为空、类型越界、字段重复、首项不可输入名称的蓝图', () => {
  for (const changes of [
    {title: ''}, {purpose: '  '}, {title: 'A'.repeat(37)}, {purpose: '文'.repeat(121)},
    {fields: null}, {fields: fields.slice(0, 1)}, {fields: [null, fields[0]]},
    {fields: fields.slice().reverse()}, {fields: [fields[0], {...fields[1], label: ' 活动 '}]},
    {fields: [fields[0], {label: '长'.repeat(21), type: 'text'}]},
    {fields: Array.from({length: 7}, (_, n) => ({label: '列' + n, type: 'text'}))},
    ...['url', 'file', 'password', 'button', 'hidden', 'image'].map(type =>
      ({fields: [fields[0], {...fields[1], type}]})),
  ]) assert.throws(() => compile(changes))
  for (const raw of ['非 JSON', 'null', '[]', JSON.stringify(blueprint) + '其他说明']) {
    assert.throws(() => buildKit(raw))
  }
})

test('拒绝标签注入、方向控制符、额外脚本和未知属性', () => {
  for (const unsafe of ['</script>', '<img onerror=x>', '前\u0000后', '文字\n换行', '后缀\u202e']) {
    assert.throws(() => compile({title: unsafe}))
    assert.throws(() => compile({purpose: unsafe}))
    assert.throws(() => compile({fields: [fields[0], {...fields[1], label: unsafe}]}))
  }
  assert.throws(() => compile({script: 'fetch("https://unexpected.invalid")'}))
  assert.throws(() => compile({fields: [fields[0], {...fields[1], onclick: 'alert(1)'}]}))
  assert.throws(() => compile(JSON.parse('{"__proto__":{"key":"unexpected"}}')))
})

test('离线页面拒绝网络和任意内联脚本，仅放行模板本身，存储标识逐次隔离', () => {
  const page = compile({}).files[0].content
  assert.match(page, /default-src 'none'/)
  assert.match(page, /base-uri 'none'/)
  assert.match(page, /form-action 'none'/)
  assert.doesNotMatch(page, /\b(?:src|href)\s*=\s*["'](?:https?:|\/\/)|\b(?:fetch|XMLHttpRequest|WebSocket)\(/i)
  const scripts = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  assert.equal(scripts.length, 1)
  const hash = createHash('sha256').update(scripts[0][1]).digest('base64')
  assert.ok(page.includes("script-src 'sha256-" + hash + "';"))
  assert.notEqual(compile({}).files[0].content, page)
})
