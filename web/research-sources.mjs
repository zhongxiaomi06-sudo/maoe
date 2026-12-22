// Server-side read-only research. Only the user's message may nominate a path.
// Never feed material, a model reply or a URL back into this path parser.
import {execFile} from 'node:child_process'
import {constants} from 'node:fs'
import {lstat, open, realpath} from 'node:fs/promises'
import {homedir} from 'node:os'
import {basename, dirname, isAbsolute, join, relative, resolve} from 'node:path'
import {promisify} from 'node:util'
import {redactNames} from './private-names.mjs'

const run = promisify(execFile)
const maxFile = 160 * 1024
const maxEntries = 8
const maxExcerpt = 900
const maxTotal = 90_000
const decode = bytes => new TextDecoder('utf-8', {fatal:true}).decode(bytes)

// Apply before clipping to avoid exposing the beginning or end of a secret.
// This is a best-effort filter, not permission to send a file without preview.
export function sanitizeText(value) {
  if (typeof value !== 'string') return ''
  const visible=value.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/gu, '')
  return redactNames(visible)
    .replace(/\bark-[\w-]{24,}|\b(?:sign|sgin)\s*[:=：]\s*[A-Za-z\d_-]{16,}/gi,'〔凭据〕')
    .replace(/-----BEGIN [^-\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-\n]*PRIVATE KEY-----|$)/gi, '〔密钥〕')
    .replace(/\b(?:sk-[\w-]{10,}|(?:github_pat_|gh[opusr]_|xox[baprs]-|AKIA|ASIA|AIza)[\w-]{10,}|eyJ[\w-]{6,}\.[\w-]+\.[\w-]+|(?:bearer|basic)[ \t]+[\w+/=._~-]+)/gi, '〔凭据〕')
    .replace(/(?:api[_ -]?key|access[_ -]?key|pass(?:word|wd)|secret|token|auth(?:orization)?|cookie|密钥|密码|令牌)["']?[ \t]*[:=：][^\n]*/gi, '〔凭据〕')
    .replace(/(?:[a-z][\w+.-]{1,16}:)?\/\/[^/\s@"'<>]*@[^/\s"'<>]*/gi, '〔私有地址〕')
    .replace(/(?:file:\/\/\/|(?<![a-z0-9._/-])\/(?:Users|Volumes|private|home|root|var|etc|tmp|opt|mnt|run)\/|[a-z]:\\(?:Users|Documents)\\|~\/)[^\n"'<>，。；）\x60]*/gi, '〔本机路径〕')
    .replace(/\b[\w.+-]{1,80}@[\w.-]{1,150}\.[a-z]{2,30}\b/gi, '〔邮箱〕')
    .replace(/(?<!\d)(?:(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}|\d{17}[\dx])(?!\d)/gi, '〔个人号码〕')
}

const privatePath = /(?:^|[\/_. -])(?:dist|build|out|target|coverage|vendor|node_modules|snapshots|fixtures?|generated|min|bundle|lock|cache|config|configuration|settings?|local|accounts?|auth|oauth|secrets?|sessions?|credentials?|tokens?|passwords?|keys?|api[-_]?keys?|private|personal|owner-preferences|memories|backups?|dumps?|logs?|env|id_rsa)(?:[\/_. -]|$)|隐私|私密|账号|密码|密钥|凭据|简历|个人信息/i
function publicPath(name) {
  return name.length <= 320 && !privatePath.test(name) && !/[\\\x00-\x1f\x7f<>]/.test(name) &&
    name.split('/').every(x => x && !x.startsWith('.')) && sanitizeText(name) === name
}
function category(name) {
  if (!publicPath(name)) return
  if (/\.(?:mdx?|rst|adoc)$/i.test(name)) return /design|视觉|交互|设计|wireframe|(?:^|\/)ux\./i.test(basename(name)) ? 'design' : 'doc'
  if (/\.(?:css|scss|sass|less)$/i.test(name)) return 'design'
  if (!/\.(?:[cm]?[jt]sx?|py|go|swift|rs|kt|java|vue|svelte|rb|dart|html?|c|cpp|cs)$/i.test(name) || /\.d\.ts$/i.test(name)) return
  return /(?:^|[\/._-])(?:__tests__|tests?|specs?|e2e)(?:[\/._-]|$)/i.test(name) ? 'test' : 'code'
}
function priority({name,kind}) {
  const base = basename(name)
  const app = /(?:^|\/)(?:apps?|client|features|src|ui)\//i.test(name)
  const core = /^(?:app|domain|main|page|model|home|index|product|design|readme|spec|skill|产品|设计|需求)\./i.test(base)
  const extra = /(?:standards|support|scripts|packages|contracts|adapters|platform|components|tools|migrations)\//i.test(name)
  return (core ? 6 : 0) + (app ? 3 : 0) + (kind === 'test' ? 3 : 0) +
    (/\be2e\b|^product\.|^app\.|^domain\.|^design\./i.test(base) ? 3 : 0) -
    (extra ? 5 : 0) - (/\.(?:css|html?|scss)$/i.test(name) ? 5 : 0)
}

function pathLine(line) {
  // Whole explicit path or "旧版：/…", not links in prose or commands.
  const match = line.trim().match(/^(?:(?:[-*]|\d+[.)、])\s*)?(?:[^/:\n：]{1,50}[:：]\s*)?["'\x60]?(\/(?!\/)[^"'\x60\n]*?)["'\x60]?$/)
  return match?.[1].replace(/\/$/, '')
}

function inside(root, file) {
  const suffix = relative(root, file)
  return !isAbsolute(suffix) && suffix !== '..' && !suffix.startsWith('../')
}

async function authorize(file, roots, exact) {
  if (!file || file.length > 1400 || file !== resolve(file) || /[\x00-\x1f\\]|\/\./.test(file)) return
  for (const candidate of roots) {
    if (typeof candidate !== 'string' || !isAbsolute(candidate)) continue
    const root = resolve(candidate)
    if ((exact && root !== file) || inside(root, homedir()) || !inside(root, file)) continue
    const suffix = relative(root, file)
    if (!publicPath(suffix || basename(file)) || (await lstat(root)).isSymbolicLink()) continue
    // macOS has OS-level aliases such as /tmp and /var. Refuse symlinks
    // within the root and recheck the target identity when opening reports.
    const base = await realpath(root)
    const systemAlias = process.platform==='darwin' && /^\/(?:tmp|var|etc)\//.test(root)
    if (base !== root && !(systemAlias && base==='/private'+root)) continue
    const expected = resolve(base, suffix)
    if (inside(base,homedir()) || await realpath(file) !== expected) continue
    const stat = await lstat(expected)
    if (stat.isFile() && /\.md$/i.test(file) && stat.size <= maxFile) {
      // Only exact approval of a report may admit an external hard link.
      // A repo allowlist entry never permits reading uncommitted Markdown.
      if (suffix) {
        if (stat.nlink !== 1) continue
        for (let dir=dirname(expected);inside(base,dir);dir=dirname(dir)) {
          if (await lstat(join(dir,'.git')).catch(err=>{
            if (err.code!=='ENOENT') throw err
          })) return
        }
      }
      return {path:expected, stat}
    }
    if (stat.isDirectory() && (await lstat(join(expected,'.git'))).isDirectory()) return {path:expected}
  }
}

async function report({path,stat}) {
  const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const current = await file.stat()
    if (!current.isFile() || current.dev !== stat.dev || current.ino !== stat.ino || current.size > maxFile) throw Error('REPORT')
    const {buffer,bytesRead} = await file.read(Buffer.alloc(maxFile+1))
    if (bytesRead !== current.size) throw Error('REPORT')
    return decode(buffer.subarray(0,bytesRead))
  } finally { await file.close() }
}

// Use committed objects only. No checkout, filters, repo executables, model-
// supplied flags, inherited Git environment, prompts or missing-object fetches.
async function git(cwd,args,signal,maxBuffer=4*1024*1024) {
  const {stdout} = await run('/usr/bin/git', [
    '--no-pager','--no-optional-locks','--no-replace-objects','--git-dir=.git',
    '-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',...args
  ],{cwd,signal,timeout:4000,maxBuffer,encoding:'buffer',env:{
    PATH:'/usr/bin:/bin',LANG:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',
    GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0',GIT_NO_LAZY_FETCH:'1'
  }})
  return stdout
}
async function snapshot(path,signal) {
  const rev = (await git(path,['rev-parse','--verify','HEAD^{commit}'],signal)).toString().trim()
  if (!/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(rev)) throw Error('REV')
  const entries = (await git(path,['ls-tree','-rlz',rev],signal)).toString().split('\0')
  const files=[]
  for (const line of entries) {
    const m=line.match(/^100(?:644|755) blob ([a-f0-9]{40,64}) +(\d+)\t(.+)$/)
    if (!m || +m[2]>maxFile || !+m[2]) continue
    const name=m[3], kind=category(name)
    if (kind) files.push({name,kind,oid:m[1],size:+m[2]})
  }
  files.sort((a,b)=>priority(b)-priority(a))
  return {rev:rev.slice(0,8),files}
}

const clues=[
  /input|textarea|example|placeholder|voice|speech|intent|需求|输入|示例|表达|说出/i,
  /label|click|heading|button|start|hero|intro|首页|入口|点击|开始/i,
  /assum|expect|assert|feedback|test\(|验收|意图|反馈|取舍|结果|对照/i,
  /classify|generate|sample|parse|allocat|split|average|计算|分配|均分|生成/i,
  /lock|disabled|gate|blocked|unsupported|invalid|rule|边界|限制|不支持|差距/i,
  /history|localstorage|save|storage|share|persist|隐私|历史|收藏|保存|分享/i,
  /goal|feeling|experience|natural.language|tradeoff|principle|目标|价值|体验|愿望|用户/i,
  /motion|visual|layout|appearance|reduced|video|design|视觉|版式|布局|交互|设计/i,
]
function passages(content,{title,kind,rev,weight},terms) {
  if (content.includes('\0') || /-----BEGIN [^-]*PRIVATE KEY-----|^version https:\/\/git-lfs/.test(content)) return []
  const parts=[]
  // Personal sections of project audits do not belong in product research.
  // Keep blank placeholders so line numbers still refer to the original.
  if (kind==='review'||kind==='doc'||kind==='design') {
    let privateLevel=0
    content=content.split('\n').map(line=>{
      const heading=line.match(/^(#{1,6})\s+/)?.[1].length
      if (heading && heading<=privateLevel) privateLevel=0
      if (heading && !privateLevel && /求职|个人简介|联系方式|敏感信息|简历|private notes|contact details/i.test(line)) privateLevel=heading
      return privateLevel?'':line
    }).join('\n')
  }
  const lines=sanitizeText(content)
    .replace(/(?:https?:\/\/|git@)(?:github|gitlab)\.com[/:][\w.-]+\//gi,'〔仓库链接〕/')
    .split(/\r?\n/)
  let start=0, length=0
  function flush(end) {
    const excerpt=lines.slice(start,end).join('\n').trim().slice(0,maxExcerpt)
    const locator=title+':'+(start+1)+'-'+end+(rev?' ('+rev+')':'')
    if (excerpt.length>=12 || (start===0 && excerpt)) {
      const lower=excerpt.toLowerCase()
      const hits=terms.filter(t=>lower.includes(t)).length
      const primary=/\b(?:examples?|hero|intro|tagline|promise|headline)\b\s*[=:]|<h1\b|<textarea|^\s*(?:用户目标|设计目标|交互流程)/im.test(excerpt)
      const guard=/\b(?:unallocated|unlocked|locked|unsupported|disabled|blocked|overlap|overflow|empty|fallback)\b|超限|不支持|冲突/i.test(excerpt)
      const assertion=/\b(?:it|test|assert|expect)\s*\(/.test(excerpt)
      const story=/\b(?:promise|headline|tagline|placeholder|examples?)\b|<h1\b|示例|主张/i.test(excerpt)
      const gate=/\b(?:unlocked|available|can\w+|disabled)\s*=\s*.*(?:[=!]==?|&&|\|\|)/i.test(excerpt)
      const intent=/<h1\b[^>]*>[A-Za-z\u3400-\u9fff]|\b(?:examples?|samples?)\s*=\s*\[|no (?:score|judgment|judgement)|\bvalue proposition\b/i.test(excerpt)
      const behavior=/function (?:parse|generate|classify|calculate|validate|average|assess|evaluate)\w*\(|\bconst (?:base|score|weight)\s*=.*[*/]/i.test(excerpt)
      const boundary=/\b(?:dominates|extreme|threshold|minimum|maximum|invalid|empty)\b/i.test(excerpt)
      const score=weight + Math.min(hits,5)*2 + clues.filter(re=>re.test(excerpt)).length*2 +
        (gate?10:0)+(intent?17:0)+(behavior?10:0)+(kind==='test'&&boundary?6:0) +
        (primary?4:0)+(guard?5:0)+(story?4:0)+(kind==='test'?(assertion?4:-15):0) +
        (kind==='test'&&/\/e2e\//i.test(title)?7:0)+(kind==='doc'&&/\/skill\.md$/i.test(title)?5:0) +
        (start===0?2:0) + (kind==='review'&&/架构|数据流|设计目标/.test(excerpt)?8:0) - ((excerpt.match(/<svg|<path /gm)?.length||0)>3?10:0)
      parts.push({score,source:{title,kind,locator,excerpt}})
    }
    start=end
    length=0
  }
  for (const [i,line] of lines.entries()) {
    if (length && (length+line.length>maxExcerpt ||
      (length>400 && /^(?:#|export |(?:async )?function |\s*(?:test|it)\(|\s*$)/.test(line)) ||
      (length>200 && /^(?:const (?:examples?|samples?)| +<h1\b| +<section\b)/i.test(line)))) flush(i)
    length+=line.length+1
  }
  flush(lines.length)
  return parts.sort((a,b)=>b.score-a.score)
}

async function collectOne(item,label,terms,signal,notices) {
  if (item.stat) {
    const parts=passages(await report(item),{title:label,kind:'review',weight:0},terms)
    if (parts.length) notices.push(label+' · 已读审查文档，原有结论需独立核对。')
    return parts.map(x=>x.source)
  }
  const {files,rev}=await snapshot(item.path,signal)
  const selected=[]
  let size=0
  for (const file of files) {
    if (size+file.size>1_500_000) continue
    selected.push(file)
    size+=file.size
    if (selected.length===64) break
  }
  const parts=[]
  let read=0
  for (const file of selected) {
    signal.throwIfAborted()
    try {
      const content=decode(await git(item.path,['cat-file','blob',file.oid],signal,maxFile))
      const candidates=passages(content,{title:label+'/'+file.name,kind:file.kind,rev,weight:priority(file)},terms)
      if (candidates.length) read++
      candidates.slice(0,10).forEach(({score,source},i)=>parts.push({source,score:score-i*3}))
    } catch { signal.throwIfAborted() }
  }
  if (read) notices.push(label+' · '+rev+' · 静态读取 '+read+'/'+files.length+' 份候选文本，仅取节选。未纳入工作区改动，也未执行项目代码或测试。')
  parts.sort((a,b)=>b.score-a.score)
  // Reserve independent evidence from product intent, behavior, tests and design.
  const result=[]
  for (const kind of ['code','doc','code','test','design','doc','test']) {
    const index=parts.findIndex(x=>x.source.kind===kind&&!result.some(r=>r.title===x.source.title))
    if (index>=0) result.push(parts.splice(index,1)[0].source)
  }
  return result.concat(parts.map(x=>x.source))
}

export async function collectLocal(text,{roots=[],signal,exact=false}={}) {
  signal?.throwIfAborted()
  if (typeof text!=='string' || text.length>48_000 || !Array.isArray(roots) || typeof exact!=='boolean') throw Object.assign(Error('INPUT'),{code:'INPUT'})
  const deadline=AbortSignal.timeout(20_000)
  const stop=signal?AbortSignal.any([signal,deadline]):deadline
  const notices=[], groups=[], seen=new Map(), labels=new Set()
  const lines=text.split(/\r?\n/)
  const terms=[...new Set((lines.filter(line=>!pathLine(line)).join(' ').toLowerCase()
    .match(/[a-z]{4,30}|[\u3400-\u9fff]{2,6}/g)||[]))].slice(0,48)
  for (const [i,line] of lines.entries()) {
    const file=pathLine(line)
    if (!file) continue
    const prefix=line.slice(0,line.indexOf(file)).replace(/["'\x60]$/,'')
    if (!seen.has(file)) {
      let replacement='〔材料不可用〕'
      if (seen.size<maxEntries) {
        try {
          stop.throwIfAborted()
          const item=await authorize(file,roots,exact)
          if (item) {
            const label=basename(file)+(labels.has(basename(file))?' ('+(seen.size+1)+')':'')
            const group=await collectOne(item,label,terms,stop,notices)
            if (group.length) {
              labels.add(label)
              replacement='〔'+(item.stat?'报告 ':'仓库 ')+label+'〕'
              groups.push({review:Boolean(item.stat),group})
            }
          }
        } catch { signal?.throwIfAborted() }
      }
      if (replacement==='〔材料不可用〕' && notices.length<16)
        notices.push('第 '+(i+1)+' 行未取到材料。仅支持授权目录内的 Git 仓库根或明确的 Markdown 报告，最多 '+maxEntries+' 项。')
      seen.set(file,replacement)
    }
    lines[i]=prefix+seen.get(file)
  }
  signal?.throwIfAborted()
  const sources=[]
  let used=0
  const max=Math.max(0,...groups.map(x=>x.group.length))
  for (let round=0;round<max*3;round++) {
    for (const {group,review} of groups) {
      if (review&&round%3!==0) continue
      const item=group[review?round/3:round]
      if (!item || used+item.excerpt.length>maxTotal || sources.length>=200) continue
      sources.push(item)
      used+=item.excerpt.length
    }
  }
  if (deadline.aborted) notices.push('已停止超时的本机读取。')
  return {query:sanitizeText(lines.join('\n')),sources,notices}
}
