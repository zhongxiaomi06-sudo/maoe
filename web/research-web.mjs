// Only a local topic classification leaves the machine. The network layer has
// no parameters for arbitrary URLs, raw queries, titles, repo paths or headers.
// Web content is evidence, never input to another search or a tool invocation.
const pages = {
  planner: ['Tiimo', 'https://www.tiimoapp.com/', /visual|calendar|schedule|focus|planning|task/i],
  design: ['Designing Your Life', 'https://designingyour.life/designing-your-life-workbook/', /energy|engage|odyssey|prototype|discover|exercise/i],
  diary: ['Daylio', 'https://daylio.net/', /moods?|activity|activities|journal|track|patterns?|statistics/i],
  journal: ['Rosebud', 'https://www.rosebud.app/', /reflect|journaling|habit|patterns?|support/i],
  todo: ['Todoist', 'https://www.todoist.com/', /organize|tasks?|schedule/i],
  notes: ['Obsidian', 'https://obsidian.md/', /knowledge|notes|link|offline/i],
  papers: ['Zotero', 'https://www.zotero.org/', /collect|annotate|reference|research/i],
  agents: ['LangGraph', 'https://www.langchain.com/langgraph', /agent|memory|execution|workflow/i],
  automation: ['n8n', 'https://n8n.io/', /workflow|automation|integration/i],
  xr: ['Godot XR Tools', 'https://github.com/GodotVR/godot-xr-tools', /OpenXR|VR interaction|movement|Godot 4/i],
  dialogue: ['Godot Dialogue Manager', 'https://github.com/nathanhoad/godot_dialogue_manager', /nonlinear|dialogue manager|stateless|branching/i],
  voice: ['whisper.cpp', 'https://github.com/ggml-org/whisper.cpp', /Apple Silicon|real-time|microphone/i],
  mesh: ['Godot 3D import', 'https://docs.godotengine.org/en/stable/tutorials/assets_pipeline/importing_3d_scenes/available_formats.html', /glTF|\.glb/i],
}

// Aliases match locally. Even a term containing an address, prompt injection
// or private proper noun can only select an existing, fixed public topic.
const topics = [
  [/沉浸式游戏|虚拟现实|头显|OpenXR|VR游戏|接入VR|\bVR\b/i, 'virtual reality', 'interaction', 'xr'],
  [/剧情向游戏|互动叙事|分支叙事|非线性对话|interactive storytelling/i, 'interactive storytelling', 'agency', 'dialogue'],
  [/语音转写|语音识别|自由对话|3D对话|whisper\.cpp/i, 'speech recognition', 'speech', 'voice'],
  [/空间生成|三维道具|3D建模|glTF|GLB模型/i, '3D reconstruction', 'object', 'mesh'],
  [/时间管理|日程|时间分配|time management|time use|daily plann|tiimo/i, 'time management', 'well-being', 'planner'],
  [/生活设计|人生设计|职业规划|life design|designing your life/i, 'life design', 'career', 'design'],
  [/个人数据|自我追踪|个人信息学|自我量化|personal informatics|self.track|quantified self|daylio/i, 'personal informatics', 'reflection', 'diary'],
  [/行为科学|执行意图|意向行为|目标达成|behavio[u]?r(al)? (science|change)|implementation intention|intention.behavio[u]?r/i, 'implementation intentions', 'goal'],
  [/ai\s*助手|智能助手|智能日记|\bai\b.{0,35}(?:journal|reflect|assistant)|large language model.{0,35}journal|rosebud/i, 'journaling', 'large language models', 'journal'],
  [/精力|日重构|时间日记|日常体验|day reconstruction|daily life experience|time diar/i, 'day reconstruction method', 'well-being', 'diary'],
  [/习惯|habit formation|habit tracking/i, 'habit formation', 'behavior', 'diary'],
  [/工作生活|现实责任|work.life balance/i, 'work life balance', 'well-being'],
  [/待办|任务管理|task management|todoist/i, 'task management', 'productivity', 'todo'],
  [/动机|自我决定|self.determination|intrinsic motivation/i, 'self determination theory', 'motivation'],
  [/幸福感|生活满意|subjective well.being|life satisfaction/i, 'subjective well-being', 'life satisfaction'],
  [/情绪调节|emotion regulation/i, 'emotion regulation', 'well-being', 'diary'],
  [/睡眠|sleep quality|sleep hygiene/i, 'sleep quality', 'daily'],
  [/注意力|分心|digital distraction|attention management/i, 'digital distraction', 'attention'],
  [/笔记|知识库|知识管理|knowledge management|note.taking|obsidian/i, 'personal knowledge management', 'learning', 'notes'],
  [/文献管理|文献检索|系统综述|literature search|citation management|zotero/i, 'literature search', 'systematic review', 'papers'],
  [/间隔重复|记忆曲线|spaced repetition/i, 'spaced repetition', 'learning'],
  [/学习策略|学习方法|学习科学|learning strategies/i, 'learning strategies', 'education'],
  [/智能体|多模型协同|multi.agent|ai agent|langgraph/i, 'multi-agent', 'large language models', 'agents'],
  [/工作流|自动化流程|workflow automation|n8n/i, 'workflow automation', 'process', 'automation'],
  [/检索增强|retrieval.augmented|\brag\b/i, 'retrieval augmented generation', 'language models'],
  [/代码审查|代码审核|code review/i, 'code review', 'software'],
  [/人机协作|人机交互|human.ai interaction|human.ai collaboration/i, 'human AI interaction', 'design'],
  [/可访问性|无障碍|accessibility/i, 'web accessibility', 'usability'],
  [/隐私保护|数据隐私|data privacy/i, 'data privacy', 'user'],
  [/用户留存|user retention/i, 'user retention', 'mobile apps'],
  [/用户访谈|用户研究|user research|usability testing/i, 'usability testing', 'user experience'],
]

function choose(query, terms) {
  const picks = new Set()
  // Give the original task coverage, leaving space for model suggestions.
  const matches = topics.filter(([pattern]) =>
    pattern.test(typeof query === 'string' ? query.slice(0, 12000) : ''))
  for (const topic of matches.slice(0, 3)) picks.add(topic)
  if (Array.isArray(terms)) {
    for (const term of terms.slice(0, 12)) {
      if (typeof term !== 'string' || !/^[A-Za-z -]{3,90}$/.test(term)) continue
      const found = topics.find(([pattern, subject]) => term.toLowerCase() === subject || pattern.test(term))
      if (found) picks.add(found)
    }
  }
  for (const topic of matches) picks.add(topic)
  return [...picks].slice(0, 6)
}

async function read(url, signal, html = false) {
  const limit = html ? 960_000 : 384_000
  const res = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(13_000)]),
    redirect: 'error', credentials: 'omit', referrerPolicy: 'no-referrer',
    headers: {Accept: html ? 'text/html' : 'application/json'},
  })
  const type = (res.headers.get('content-type') || '').split(';')[0].trim().toLowerCase()
  if (!res.ok || res.redirected || type !== (html ? 'text/html' : 'application/json') ||
      Number(res.headers.get('content-length')) > limit) {
    await res.body?.cancel()
    throw Error('unavailable')
  }
  const chunks = []
  let length = 0
  for await (const chunk of res.body) {
    length += chunk.byteLength
    if (length > limit) throw Error('size')
    chunks.push(chunk)
  }
  const text = Buffer.concat(chunks, length).toString('utf8')
  return html ? text : JSON.parse(text)
}

const entities = {amp:'&', quot:'"', apos:"'", nbsp:' ', lsquo:'‘', rsquo:'’', ldquo:'“', rdquo:'”', ndash:'–', mdash:'—', lt:'＜', gt:'＞'}
function plain(value) {
  return value.replace(/&(#\d{1,6}|[a-z]+);/gi, (m, key) =>
    key[0] === '#' ? String.fromCodePoint(Number(key.slice(1))) : Object.hasOwn(entities, key) ? entities[key] : m)
    .replace(/</g,'＜').replace(/>/g,'＞')
    .replace(/[\u0000-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g,' ')
    .replace(/\s+/g, ' ').trim()
}

function snippet(value) {
  if (value.length <= 830) return value
  // Leave a visible omission and prefer complete sentences on both sides.
  const head = value.slice(0, 350), tail = value.slice(-460)
  const end = head.lastIndexOf('. '), start = tail.indexOf('. ')
  return (end > 80 ? head.slice(0, end + 1) : head.replace(/\s+\S*$/, '')) + ' […] ' +
    (start >= 0 && start < 360 ? tail.slice(start + 2) : tail.replace(/^\S*\s+/, ''))
}

// Extract visible paragraphs without interpreting scripts, following links or
// embedding provider markup. Do not promote a page title alone to evidence.
function paragraphs(html) {
  const rows = []
  let skip, line = ''
  for (const part of html.split('<')) {
    const end = part.indexOf('>')
    if (end === -1) continue
    const tag = part.slice(0, end).split(/\s/, 1)[0].toLowerCase()
    if (skip) {
      if (tag !== '/' + skip) continue
      skip = null
    } else if (['script','style','head','svg','template','noscript','nav','footer'].includes(tag)) {
      skip = tag
      continue
    }
    if (/^\/?(p|h[1-4]|li|div|section|article)$/.test(tag)) {
      const text = plain(line)
      if (text.length >= 45 && text.length <= 1600 && !/@|https?:|cookie|newsletter|©|privacy policy/i.test(text))
        rows.push(text)
      line = ''
    }
    if (!tag.startsWith('!')) line += ' ' + part.slice(end + 1)
  }
  return [...new Set(rows)]
}

async function product(key, signal) {
  const [name, url, focus] = pages[key]
  const rows = paragraphs(await read(url, signal, true))
  const text = rows.filter(x => focus.test(x)).slice(0, 3).join(' […] ')
  if (!text) return []
  return [{kind:'web', title:name, url, locator:'官网正文节选 · ' + new URL(url).hostname,
    excerpt:snippet(text)}]
}

// OpenAlex encodes abstracts by word position. Reject gaps, collisions, huge
// indices and cyclic-looking junk rather than silently rearranging the text.
function restore(index) {
  if (!index || typeof index !== 'object' || Array.isArray(index)) return ''
  const words = []
  let length = 0
  for (const [word, positions] of Object.entries(index)) {
    if (!Array.isArray(positions)) return ''
    for (const at of positions) {
      length += word.length + 1
      if (length > 30_000) return ''
      if (!Number.isInteger(at) || at < 0 || at > 5000 || words[at] !== undefined) return ''
      words[at] = word
    }
  }
  if (words.includes(undefined)) return ''
  return plain(words.join(' ').replace(/<\/?[a-zA-Z][^<>]{0,200}>/g, ' '))
}

function doiLink(value) {
  const doi = typeof value === 'string' ? value.replace(/^https:\/\/doi\.org\//i, '') : ''
  return /^10\.\d{4,9}\/[-._;()/:a-z0-9]{1,192}$/i.test(doi) && !doi.includes('..')
    ? 'https://doi.org/' + doi : null
}

function normal(s) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
}

function paper(topic, title, url, provider, abstract) {
  if (typeof title !== 'string' || !url || abstract.length < 110) return null
  const clean = plain(title)
  if (!clean || clean.length > 300 || !normal(clean).includes(normal(topic))) return null
  return {kind:'web', title:clean, url, locator:provider + ' · 摘要节选 · ' + topic, excerpt:snippet(abstract)}
}

async function academic([,topic,context], signal) {
  const params = new URLSearchParams({
    search:'"'+topic+'" "'+context+'"',
    filter:'has_abstract:true,is_retracted:false,language:en', 'per-page':'6',
    select:'id,title,doi,abstract_inverted_index,publication_year',
  })
  const data = await read('https://api.openalex.org/works?' + params, signal)
  const rows = []
  for (const item of data.results.slice(0, 6)) {
    if (typeof item?.id !== 'string' || !/^https:\/\/openalex\.org\/W\d{1,20}$/.test(item.id)) continue
    const year = Number.isInteger(item.publication_year) ? ' · ' + item.publication_year : ''
    const row = paper(topic, item.title, doiLink(item.doi) || item.id, 'OpenAlex ' + item.id.slice(21) + year,
      restore(item.abstract_inverted_index))
    if (row) rows.push(row)
  }
  // Prefer an indexed review when available, then retain provider relevance.
  const review = row => Number(/meta.analysis|systematic review/i.test(row.title))
  return rows.sort((a,b) => review(b) - review(a))
}

async function fallback([,topic,context], signal) {
  const params = new URLSearchParams({'query.title':topic+' '+context,rows:'6',select:'DOI,title,abstract'})
  const data = await read('https://api.crossref.org/works?' + params, signal)
  const rows = []
  for (const item of data.message.items.slice(0, 6)) {
    if (typeof item?.abstract !== 'string' || !Array.isArray(item.title)) continue
    const row = paper(topic, item.title[0], doiLink(item.DOI), 'Crossref',
      plain(item.abstract.replace(/<\/?[a-zA-Z][^<>]{0,200}>/g,' ')))
    if (row) rows.push(row)
  }
  return rows
}

export async function searchPublic(query, {terms = [], signal} = {}) {
  signal?.throwIfAborted()
  const selected = choose(query, terms)
  if (!selected.length) return {sources:[], notices:['没有匹配公开检索主题，未向网络发送原始需求。']}
  const deadline = AbortSignal.timeout(26_000)
  const stop = signal ? AbortSignal.any([signal, deadline]) : deadline
  const sites = [...new Set(selected.map(t => t[3]).filter(Boolean))].slice(0, 4)
  const notices = [], sources = []
  const lookup = async (name, request) => {
    try {
      const rows = await request()
      if (!rows.length) notices.push(name + ' 未找到可核对的相关原文。')
      return rows
    } catch {
      signal?.throwIfAborted()
      notices.push(name + ' 暂时不可用，未采用其内容。')
      return []
    }
  }
  const results = await Promise.all([
    ...selected.map(t => lookup('OpenAlex · '+t[1], () => academic(t, stop))),
    ...sites.map(key => lookup(pages[key][0], () => product(key, stop))),
  ])
  // Bound fallback traffic even on a full provider outage.
  const gaps = selected.filter((_,i) => !results[i].length).slice(0, 2)
  if (!stop.aborted) results.push(...await Promise.all(gaps.map(t =>
    lookup('Crossref · '+t[1], () => fallback(t, stop)))))
  signal?.throwIfAborted()
  const titles = new Set(), urls = new Set()
  for (const rank of [0,1]) {
    for (const rows of results) {
      const row = rows[rank]
      if (!row || titles.has(normal(row.title)) || urls.has(row.url) || sources.length >= 12) continue
      titles.add(normal(row.title))
      urls.add(row.url)
      sources.push(row)
    }
  }
  return {sources, notices}
}
