(() => {
  'use strict';

  const html = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);

  // Keep user text literal even in renderers that allow raw HTML and task lists.
  const md = value => String(value ?? '')
    .replace(/([\\!#$()*+\-.\[\]_`{}|~:@])/g, '\\$1')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/\r\n?|\n/g, '  \n');
  const inline = value => md(value).replace(/  \n/g, ' ');

  function timestamp(ms) {
    if (!Number.isFinite(ms) || ms <= 0) return '';
    const date = new Date(ms);
    if (Number.isNaN(date.valueOf())) return '';
    const two = n => String(n).padStart(2, '0');
    return `${date.getFullYear()}.${two(date.getMonth() + 1)}.${two(date.getDate())} ` +
      `${two(date.getHours())}:${two(date.getMinutes())}`;
  }

  function brief(p) {
    const n = p.versions.length;
    const latest = p.versions.at(-1);
    const items = p.tasks?.items ?? [];
    const v = p.tasks?.version;
    const taskNote = v === n ? `基于当前版本 V${n}`
      : Number.isInteger(v) && v > 0 && v < n
        ? `基于旧版 V${v}，请按当前版本 V${n} 复核后再执行。`
        : '清单版本未知，请先核对。';
    return {
      name: p.name || '未命名项目',
      version: n ? `V${n}` : '尚无版本',
      label: latest?.label || '',
      time: timestamp(latest?.at),
      source: latest?.doc.some(section => section.text === p.source) ? '' : p.source,
      doc: latest?.doc ?? [],
      items, taskNote, outdated: v !== n,
      // Deliberately exclude document bodies and superseded drafts from the export.
      references: (p.notes ?? []).map(note => note.name),
      changes: p.versions.map((version, index) => ({
        tag: `V${index + 1}`,
        label: version.label,
        why: index === 0 && p.source && version.why === p.source
          ? '保留项目最初的想法。' : version.why,
        time: timestamp(version.at),
      })).reverse(),
    };
  }

  window.markdownProject = function markdownProject(p) {
    const b = brief(p);
    const blocks = [
      'MAOE · 项目交付简报',
      '# ' + inline(b.name),
      [b.version, inline(b.label), b.time].filter(Boolean).join(' · '),
    ];
    if (b.source) blocks.push('## 原始需求', md(b.source));
    for (const section of b.doc) {
      if (section.title) blocks.push('## ' + inline(section.title));
      blocks.push(md(section.text));
    }
    if (b.items.length) {
      blocks.push('## 实施清单', b.taskNote, b.items.map(item =>
        `- [${item.done === true ? 'x' : ' '}] ${inline(item.text)}`
      ).join('\n'));
    }
    if (b.references.length) {
      blocks.push('## 依据资料', b.references.map(name => '- ' + inline(name)).join('\n'));
    }
    if (b.changes.length) {
      blocks.push('## 版本记录');
      for (const change of b.changes) {
        blocks.push('### ' + [change.tag, inline(change.label), change.time].filter(Boolean).join(' · '));
        blocks.push(md(change.why || '未记录变更理由'));
      }
    }
    return blocks.join('\n\n') + '\n';
  };

  window.packProject = function packProject(p) {
    const b = brief(p);
    const body = b.doc.map(section => `
      <section>
        ${section.title ? `<h2>${html(section.title)}</h2>` : ''}
        <p>${html(section.text)}</p>
      </section>`).join('');
    const tasks = b.items.length ? `
      <section>
        <h2>实施清单</h2>
        <p class="context${b.outdated ? ' stale' : ''}">${html(b.taskNote)}</p>
        <ul class="tasks">${b.items.map(item => `
          <li><label><input type="checkbox"${item.done === true ? ' checked' : ''}><span>${html(item.text)}</span></label></li>`).join('')}
        </ul>
      </section>` : '';
    const references = b.references.length ? `
      <section>
        <h2>依据资料</h2>
        <ul class="references">${b.references.map(name => `<li>${html(name)}</li>`).join('')}</ul>
      </section>` : '';
    const changes = b.changes.length ? `
      <section>
        <h2>版本记录</h2>
        ${b.changes.map(change => `
          <article>
            <b>${html(change.tag)}</b>
            <div>
              <h3>${html(change.label)}<time>${html(change.time)}</time></h3>
              <p>${html(change.why || '未记录变更理由')}</p>
            </div>
          </article>`).join('')}
      </section>` : '';
    return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-FVbRt47Sj39SssrZTysno5Nj69ntCeF1TZXoVWQFK24='; base-uri 'none'; form-action 'none'">
<title>${html(b.name)} · ${html(b.version)} · 项目交付简报</title>
<style>
:root{--ink:#142f2e;--muted:#536c69;--teal:#12756c;--line:#d7e5e2}
*{box-sizing:border-box}
body{margin:0;background:white;color:var(--ink);font:16px/1.9 system-ui,"PingFang SC","Microsoft Yahei",sans-serif}
main{max-width:820px;margin:auto;padding:32px clamp(22px,5vw,58px) 70px;overflow-wrap:anywhere}
header,.meta,footer,h3{display:flex;gap:8px 16px;align-items:center;flex-wrap:wrap}
header,footer{justify-content:space-between;font-size:13px;color:var(--muted)}
header{padding-bottom:18px;border-bottom:1px solid var(--teal)}
strong{color:var(--teal);font-size:15px;letter-spacing:.16em;margin-right:12px}
button{border:1px solid var(--line);border-radius:7px;background:#fff;color:var(--teal);font:inherit;padding:4px 12px;cursor:pointer}
button:hover{border-color:var(--teal)}
h1{font-size:clamp(29px,5vw,42px);line-height:1.3;letter-spacing:-.02em;margin:44px 0 15px}
.meta,time,.context{font-size:14px;color:var(--muted);font-variant-numeric:tabular-nums}
b{color:var(--teal);font-weight:650}
p,li{margin:0;white-space:pre-wrap}
aside{border-left:2px solid var(--teal);margin:32px 0 0;padding-left:18px}
aside p,article p{font-size:15px;color:var(--muted)}
section{margin-top:36px}
h2{font-size:21px;line-height:1.5;margin:0 0 14px;padding-bottom:10px;border-bottom:1px solid var(--line)}
h3{margin:0;font-size:16px;font-weight:600;justify-content:space-between}
time{font-size:13px;font-weight:400}
ul{margin:0;padding:0}
.context{margin-bottom:8px}
.stale{color:var(--teal);font-weight:650}
.tasks{list-style:none}
label{display:flex;align-items:flex-start;gap:12px;cursor:pointer;padding:6px 0}
input{width:17px;height:17px;flex:none;margin:7px 0 0;accent-color:var(--teal)}
input:checked+span{color:var(--muted);text-decoration:line-through}
.references{padding-left:20px}
.references li::marker{color:var(--teal)}
article{display:grid;grid-template-columns:3em minmax(0,1fr);gap:8px;padding:10px 0}
article+article{border-top:1px solid var(--line)}
footer{border-top:1px solid var(--line);padding-top:16px;margin-top:42px}
@page{size:A4;margin:18mm 20mm}
@media print{
  body{font-size:11pt;line-height:1.75;print-color-adjust:exact;-webkit-print-color-adjust:exact}
  main{padding:0;max-width:none}
  button{display:none}
  header,h1,h2,h3,.meta,.context{break-after:avoid}
  h1{font-size:24pt;margin-top:24px}
  h2{font-size:15pt}
  section{margin-top:22px}
  p{widows:3;orphans:3}
  article,li,footer{break-inside:avoid}
}
</style>
</head>
<body>
<main>
  <header><div><strong>MAOE</strong>项目交付简报</div><button type="button">打印 / 保存为 PDF</button></header>
  <h1>${html(b.name)}</h1>
  <div class="meta"><b>${html(b.version)}</b><span>${html(b.label)}</span><time>${html(b.time)}</time></div>
  ${b.source ? `<aside><b>原始需求</b><p>${html(b.source)}</p></aside>` : ''}
  ${body}
  ${tasks}
  ${references}
  ${changes}
  <footer><span>MAOE · 项目交付简报</span><span>${html(b.version)}</span></footer>
</main>
<script>document.querySelector('button').onclick=()=>window.print()</script>
</body>
</html>`;
  };
})();
