'use strict'

// Only approved revisions belong to the workspace. A preview lives on its
// dialog button, so closing or replacing that dialog invalidates the action.
;(() => {
  const limits = {name: 80, body: 600, source: 180}
  const labels = {name: '名称', body: '知识内容', source: '来源'}
  const previews = new WeakMap()
  let serial = 0

  const valid = item => Object.entries(limits).every(([field, limit]) =>
    typeof item?.[field] === 'string' && item[field].trim() && item[field].length <= limit)
  const latest = item => item?.at(-1)?.value
  const button = (cmd, text, icon, cls = 'link') => btn('knowledge:' + cmd, text, icon, cls)
  const scope = '适用于当前浏览器中的所有项目。每次交付前需单独勾选，默认不发送。'

  function library() {
    if (!Object.hasOwn(state, 'library')) return []
    // Never replace a damaged log with an empty one or revive an older value.
    const rows = state.library
    if (!Array.isArray(rows) || !rows.every(row => Array.isArray(row) && row.length &&
        row.every((r, i) => r?.scope === 'personal' && r.approved === true &&
          Number.isSafeInteger(r.at) && (valid(r.value) ||
            (r.value === null && i > 0 && i === row.length - 1))))) return null
    return rows
  }

  function terms(text) {
    const words = new Set()
    for (const word of text.normalize('NFKC').toLowerCase().match(/[\p{Script=Han}]+|[a-z0-9]+/gu) || []) {
      if (/^[a-z0-9]/.test(word) || word.length === 1) words.add(word)
      else for (let i = 1; i < word.length; i++) words.add(word.slice(i - 1, i + 1))
    }
    return words
  }

  window.knowledgeMatches = function (text) {
    const query = terms(String(text ?? ''))
    const score = s => [...terms(s)].filter(w => query.has(w)).length
    return (library() || []).map(row => row.at(-1)).filter(r => r.value)
      .map(({at, value: {name, body, source}}) => ({
        at, score: 3 * score(name) + score(body) + score(source), item: {name, body, source},
      }))
      .sort((a, b) => b.score - a.score || b.at - a.at).slice(0, 12).map(x => x.item)
  }

  window.knowledgePanel = function () {
    const rows = library()
    const heading = '<h2 class="stageHeading">个人知识库</h2>'
    if (!rows) return heading + '<p class="notice warn">知识记录格式异常，已暂停读取和修改。</p>'
    const entries = rows.map((row, i) => {
      const item = latest(row)
      if (!item) return ''
      return `<div class="entry"><h3>${esc(item.name)}</h3>
        <p>${esc(item.body)}</p><small>来源 · ${esc(item.source)}</small>
        <div class="row">${button("edit-" + i, "编辑", "pencil")}${button("remove-" + i, "撤下", "x")}</div></div>`
    }).reverse().join('')
    return heading + `<p class="explain">${scope} 仅在本机保存你批准的内容和变更记录。</p>
      <div class="actions">${button("add", "添加知识", "plus", "line")}
      ${p.notes.length ? button("notes", "从资料提炼", "notebook-text") : ""}
      ${rows.length ? button("history", "变更历史", "history") : ""}</div>` +
      (entries || '<p class="tiny">尚无可复用的个人知识。可先记下一条下次还会用到的经验。</p>')
  }

  function difference(before, after) {
    const old = before ? '' : '<p class="tiny">原记录为空，将新增一条知识。</p>'
    const diff = Object.entries(labels).map(([field, title]) => {
      const a = before?.[field], b = after?.[field]
      if (a === b) return `<small>${title} · 未变</small><p>${esc(a)}</p>`
      return `<h3>${title}</h3>` +
        (a ? `<small>原内容</small><p class="old">${esc(a)}</p>` : '') +
        (b ? `<small>新内容</small><p class="fresh">${esc(b)}</p>` : '')
    }).join('')
    const effect = after ? scope : '撤下后所有项目都不再推荐此条。原内容仍保留在本机变更历史中。'
    return `<p class="notice">作用范围 · ${effect}</p><div class="comparison">${old + diff}</div>`
  }

  function showHistory(rows) {
    const changes = rows.flatMap(row => row.map(({at, value}, i) =>
      ({at, before: row[i - 1]?.value, after: value})))
    const items = changes.reverse().sort((a, b) => b.at - a.at).map(({at, before, after}) =>
      `<details><summary>${esc(new Date(at).toLocaleString("zh-CN"))} ·
      ${!after ? "撤下" : before ? "更新" : "新增"} · ${esc((after || before).name)}</summary>
      ${difference(before, after)}</details>`)
    dialog('个人知识变更历史', items.join(''), true)
  }

  function preview(index, value) {
    const before = latest(library()?.[index])
    if (index !== null && !before) return
    if (value && before && Object.keys(labels).every(k => value[k] === before[k])) {
      toast('内容没有变化。')
      return
    }
    const id = ++serial
    const title = !value ? '撤下' : before ? '更新' : '新增'
    dialog('确认' + title + '个人知识', difference(before, value) +
      `<p role="alert"></p><div class="modalFoot">${button("back-" + id, value ? "返回编辑" : "取消", "", "line")}
      ${button("approve-" + id, "批准" + title, "check", "primary")}</div>`, true)
    previews.set(modal.querySelector('[data-do="knowledge:approve-' + id + '"]'),
      {index, value, base: state.library, workspace: state})
  }

  function edit(index, initial = {}) {
    const fields = Object.entries(limits).map(([key, limit]) => [
      key, labels[key], String(initial[key] ?? '').trim().slice(0, limit).replace(/[\ud800-\udbff]$/, ''),
      limit, key === 'body' ? 6 : 0,
    ])
    const clipped = Object.keys(limits).some(key => String(initial[key] ?? '').trim().length > limits[key])
    const hint = clipped ? '已截取开头，请先核对并删去无关内容。' : ''
    const base = state.library
    askForm(index === null ? '添加个人知识' : '编辑个人知识', fields, ({name, body, source}) => {
      if (base !== state.library || !valid({name, body, source})) return toast('记录已变化或内容无效，请重新编辑。')
      preview(index, {name, body, source})
    }, '预览变更', `<p class="tiny">${hint}知识内容最多 600 字。请勿写入密钥或敏感资料。${scope}</p>`)
  }

  function review(action, id, rows) {
    if (!modal.open) return
    const button = modal.querySelector('[data-do="knowledge:approve-' + id + '"]')
    const draft = previews.get(button)
    if (!draft || draft.workspace !== state || draft.base !== state.library) return
    const {index, value} = draft
    if (action === 'back') return value ? edit(index, value) : modal.close()
    const next = rows.slice()
    const revision = {at: Date.now(), scope: 'personal', approved: true, value}
    if (index === null) next.push([revision])
    else next[index] = [...rows[index], revision]
    const hadLibrary = Object.hasOwn(state, 'library')
    state.library = next
    let saved = false
    try { saved = save() === true } catch { /* Restore the full prior state below. */ }
    if (!saved) {
      if (hadLibrary) state.library = draft.base
      else delete state.library
      modal.querySelector('[role="alert"]').textContent = '未能保存，原记录未变。请检查存储空间或其他窗口的修改。'
      return
    }
    previews.delete(button)
    modal.close()
    render()
    toast(value ? '个人知识已保存。' : '已撤下，变更历史仍可查看。')
  }

  window.knowledgePropose = function (proposal) {
    if (!library()) return toast('知识记录格式异常，已暂停修改。')
    edit(null, proposal)
  }

  window.knowledgeAction = function (arg) {
    const rows = library()
    if (!rows || typeof arg !== 'string') return
    if (arg === 'add') return edit(null, {source: '手动记录'})
    if (arg === 'history') return showHistory(rows)
    if (arg === 'notes') {
      return dialog('选择本项目的参考资料', p.notes.map((n, i) =>
        button('note-' + i, esc(n.name), 'file-text', 'option')).join(''))
    }
    const match = /^(approve|back|note|edit|remove)-(\d+)$/.exec(arg)
    if (!match) return
    const action = match[1], i = Number(match[2])
    if (action === 'approve' || action === 'back') return review(action, i, rows)
    if (action === 'note') {
      const note = p.notes[i]
      if (note) edit(null, {name: note.name, body: note.body, source: p.name + ' · ' + note.name})
      return
    }
    const value = latest(rows[i])
    if (value) return action === 'edit' ? edit(i, value) : preview(i, null)
  }
})()
