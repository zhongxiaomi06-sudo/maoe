import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const code = readFileSync(new URL('./knowledge.js', import.meta.url), 'utf8')
const example = {name: '活动复盘', body: '记录到场人数和问卷回收数。', source: '活动小结'}

// Simulate app.js's shared dialog and save contract in an empty browser realm.
// No browser profile, network, or user workspace is opened.
function workspace(initial = {}) {
  const ui = {
    state: initial, p: {name: '社团', notes: []}, writes: 0, result: true,
    toast(message) { ui.last = message },
    render() {},
    save() {
      ui.writes++
      if (ui.result === 'throw') throw new Error('quota')
      if (ui.result === true) ui.disk = JSON.stringify(ui.state)
      return ui.result
    },
    esc: v => String(v).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
    btn: (cmd, label) => '<button data-do="' + cmd + '">' + label + '</button>',
    modal: {
      open: false,
      close() { this.open = false },
      querySelector(selector) { return this.nodes.get(selector) ?? null },
    },
    dialog(title, html) {
      ui.title = title
      ui.html = html
      ui.modal.open = true
      ui.alert = {}
      ui.modal.nodes = new Map([['[role="alert"]', ui.alert]])
      for (const [, cmd] of html.matchAll(/data-do="([^"]+)"/g)) {
        assert.match(cmd, /^knowledge:[a-z]+(?:-\d+)?$/)
        ui.modal.nodes.set('[data-do="' + cmd + '"]', {})
      }
    },
    askForm(title, fields, submit, label, extra) {
      ui.dialog(title, extra)
      ui.values = Object.fromEntries(fields.map(([key, , value]) => [key, value]))
      ui.submit = patch => {
        ui.modal.close()
        submit({...ui.values, ...patch})
      }
    },
    window: {},
  }
  vm.runInNewContext(code, ui)
  const api = ui.window
  const act = api.knowledgeAction
  function click(verb = 'approve') {
    const match = ui.html.match(new RegExp('data-do="knowledge:(' + verb + '-[0-9]+)"'))
    assert.ok(match, ui.html)
    act(match[1])
    return match[1]
  }
  return Object.assign(ui, {
    act, click, propose: api.knowledgePropose, panel: api.knowledgePanel,
    matches: text => structuredClone(api.knowledgeMatches(text)),
    add(value) { api.knowledgePropose(value); ui.submit(); click() },
  })
}

test('默认没有个人知识，提取资料只产生可编辑的本地草稿', () => {
  const w = workspace()
  w.p.notes.push({name: '复盘资料', body: '文'.repeat(602) + '不得出现'})
  assert.match(w.panel(), /个人知识库/)
  assert.deepEqual(w.matches('复盘资料'), [])
  w.act('notes')
  assert.match(w.html, /knowledge:note-0/)
  w.act('note-0')
  assert.equal(w.values.source, '社团 · 复盘资料')
  assert.equal(w.values.body.length, 600)
  assert.match(w.html, /截取/)
  w.submit({body: '核对数据来源。'})
  assert.match(w.html, /作用范围.*所有项目/)
  assert.match(w.html, /社团 · 复盘资料/)
  assert.match(w.html, /核对数据来源/)
  assert.doesNotMatch(w.html, /不得出现/)
  w.modal.close()
  w.click()
  assert.equal(w.writes, 0)
  assert.ok(!Object.hasOwn(w.state, 'library'))
})

test('交付建议允许重编，过期、关闭和已使用的批准动作均不再生效', () => {
  const w = workspace()
  const proposal = {...example}
  w.propose(proposal)
  w.submit()
  const stale = w.click('back').replace('back-', 'approve-')
  assert.deepEqual(w.values, proposal)
  w.submit({name: '手动标题'})
  w.act(stale)
  assert.equal(w.writes, 0)
  assert.deepEqual(w.matches('活动'), [])
  const used = w.click()
  w.act(used)
  assert.equal(w.writes, 1)
  assert.deepEqual(w.matches(''), [{...proposal, name: '手动标题'}])
  assert.deepEqual(proposal, example)
})

test('编辑与撤下均保留差异、来源、作用域和历史，批准范围跨项目', () => {
  const w = workspace()
  w.act('add')
  assert.equal(w.values.source, '手动记录')
  w.submit(example)
  w.click()
  w.p = {name: '另一项目', notes: []}
  assert.deepEqual(w.matches('人数'), [example])
  w.act('edit-0')
  assert.deepEqual(w.values, example)
  const revised = {...example, body: '分别记录报名数和到场数。', source: '人工核对'}
  w.submit(revised)
  for (const text of [example.body, example.source, revised.body, revised.source, '所有项目']) {
    assert.ok(w.html.includes(text))
  }
  assert.deepEqual(w.matches(''), [example])
  w.click()
  w.act('remove-0')
  assert.match(w.html, /所有项目都不再推荐/)
  assert.ok(w.html.includes(revised.source))
  w.click('back')
  assert.deepEqual(w.matches(''), [revised])
  w.act('remove-0')
  w.click()
  const reloaded = workspace(JSON.parse(w.disk))
  assert.deepEqual(reloaded.matches(''), [])
  assert.doesNotMatch(reloaded.panel(), /分别记录报名数/)
  reloaded.act('history')
  for (const text of ['新增', '更新', '撤下', example.body, revised.body, example.source, revised.source]) {
    assert.ok(reloaded.html.includes(text))
  }
  assert.equal(w.writes, 3)
})

test('只有 save 严格返回 true 才能提交，失败时完整还原或保留字段缺省', () => {
  for (const failure of [false, undefined, 1, 'throw']) {
    const w = workspace()
    w.result = failure
    w.add(example)
    assert.ok(!Object.hasOwn(w.state, 'library'))
    assert.match(w.alert.textContent, /未能保存/)
    w.result = true
    w.click()
    const original = w.state.library
    w.result = failure
    w.act('edit-0')
    w.submit({name: '不应保存'})
    w.click()
    assert.equal(w.state.library, original)
    w.act('remove-0')
    w.click()
    assert.equal(w.state.library, original)
    assert.equal(JSON.stringify(w.state), w.disk)
    assert.deepEqual(w.matches(''), [example])
  }
})

test('查询按实际内容排序，最多 12 条，只输出独立的名称、正文和来源', () => {
  const w = workspace()
  w.add(example)
  w.add({name: 'QA', body: 'Write a minimal test.', source: 'Guidelines'})
  for (let i = 0; i < 13; i++) w.add({name: '知识' + i, body: '其他', source: '文本'})
  const matches = w.matches('社团活动复盘方案')
  assert.equal(matches.length, 12)
  assert.deepEqual(matches[0], example)
  assert.equal(w.matches('qa test')[0].name, 'QA')
  w.window.knowledgeMatches('活动复盘')[0].body = '外部修改'
  assert.deepEqual(w.matches('活动复盘')[0], example)
  w.act('remove-0')
  w.click()
  assert.ok(!w.matches('活动复盘').some(x => x.name === example.name))
})

test('知识和来源文本在预览、目录、历史中均被转义，异常记录不会自动激活', () => {
  const w = workspace()
  w.propose({name: '<img>', body: '<script>提示</script>', source: '<a>原文</a>'})
  w.submit()
  assert.doesNotMatch(w.html, /<img>|<a>|<script>/)
  w.click()
  assert.doesNotMatch(w.panel(), /<img>|<a>|<script>/)
  w.act('history')
  assert.doesNotMatch(w.html, /<img>|<a>|<script>/)
  const damaged = JSON.parse(w.disk)
  damaged.library[0][0].approved = false
  const other = workspace(damaged)
  assert.deepEqual(other.matches('提示'), [])
  assert.match(other.panel(), /暂停/)
  other.act('add')
  assert.equal(other.writes, 0)
})
