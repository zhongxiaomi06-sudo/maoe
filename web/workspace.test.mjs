import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const browser = {};
vm.runInNewContext(readFileSync(new URL('./workspace.js', import.meta.url), 'utf8'), {
  window: browser,
});
const { markdownProject, packProject } = browser;

const project = {
  name: '城市骑行',
  source: '策划周末活动',
  versions: [
    { doc: [{ title: '过期正文', text: '旧版全文' }], label: '初稿', why: '确认线路', at: 1000 },
    {
      doc: [{ title: '路线', text: '经过码头\n终点为公园' }, { title: '补给', text: '自带水壶' }],
      label: '调整路线', why: '避开施工区', at: 2000,
    },
  ],
  tasks: {
    version: 1,
    items: [{ text: '通知领队', done: true }, { text: '联系志愿者', done: false }],
  },
  notes: [{ name: '沿路公告', body: '绝不导出的原文' }],
};

test('both formats keep the entire latest version, history, and reference names only', () => {
  for (const render of [packProject, markdownProject]) {
    const text = render(project);
    for (const value of ['城市骑行', 'V2', '初稿', '确认线路', '调整路线', '避开施工区',
      '路线', '经过码头', '终点为公园', '补给', '自带水壶', '沿路公告', '基于旧版 V1']) {
      assert.ok(text.includes(value), value);
    }
    assert.doesNotMatch(text, /绝不导出的原文|旧版全文|过期正文/);
  }
});

test('checklist has editable controls, and markdown retains completion state', () => {
  const html = packProject(project);
  assert.equal(html.match(/<input type="checkbox"/g).length, 2);
  assert.equal(html.match(/<input type="checkbox" checked>/g).length, 1);
  assert.doesNotMatch(html, /disabled|readonly/);
  assert.match(markdownProject(project), /- \[x\] 通知领队\n- \[ \] 联系志愿者/);
  const current = { ...project, tasks: { ...project.tasks, version: 2 } };
  assert.match(packProject(current), /基于当前版本 V2/);
  assert.doesNotMatch(markdownProject(current), /基于旧版/);
});

test('both exports suppress absent sections', () => {
  for (const render of [packProject, markdownProject]) {
    const text = render({ ...project, versions: [], source: '', tasks: null, notes: [] });
    assert.doesNotMatch(text, /实施清单|依据资料|版本记录|原始需求/);
    assert.match(text, /尚无版本/);
  }
});

test('initial idea appears once and the undated demo has no epoch timestamp', () => {
  const idea = '一条最初想法';
  const seed = { ...project, source: idea, tasks: null, versions: [
    { at: 0, doc: [{ title: '目标', text: idea }], why: idea, label: '第一次记录' },
  ] };
  for (const render of [packProject, markdownProject]) {
    const text = render(seed);
    assert.equal(text.split(idea).length, 2);
    assert.doesNotMatch(text, /1970|1969/);
  }
});

test('markup and resource references cannot escape text, print script is static', () => {
  const attack = '</title><img src="x" onerror="eval(1)"><script>x</script>![a](https://bad)';
  const hostile = {
    name: attack, source: attack,
    versions: [{ label: attack, why: attack, doc: [{ title: attack, text: attack }], at: NaN }],
    notes: [{ name: attack, body: 'private' }],
    tasks: { version: attack, items: [{ done: attack, text: attack }] },
  };
  const html = packProject(hostile);
  assert.doesNotMatch(html, /<img|<link|<iframe|<script src| checked>|private|Invalid Date/i);
  assert.match(html, /&lt;img src=&quot;x&quot;/);
  const scripts = [...html.matchAll(/<script>(.*?)<\/script>/gs)];
  assert.equal(scripts.length, 1);
  const script = scripts[0][1];
  assert.match(script, /window\.print\(\)/);
  const hash = createHash('sha256').update(script).digest('base64');
  assert.ok(html.includes(`script-src 'sha256-${hash}'`));
  assert.doesNotMatch(markdownProject(hostile), /<script|<img|!\[a\]|https:\/\/|private/);
});
