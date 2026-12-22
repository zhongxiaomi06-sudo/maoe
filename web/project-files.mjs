// Only inventory receives host-approved paths. Models operate on relative
// names in a private staging directory. Git never checks out or executes code.
import {execFile} from 'node:child_process'
import {createHash,randomUUID} from 'node:crypto'
import {constants} from 'node:fs'
import {lstat,mkdir,open,readdir,realpath,rename,rm,unlink,writeFile} from 'node:fs/promises'
import {homedir} from 'node:os'
import {basename,dirname,isAbsolute,join,relative,resolve} from 'node:path'
import {sanitizeText} from './research-sources.mjs'

const maxFile = 160*1024
const maxBytes = 12*1024*1024
const maxFiles = 2048
const utf8 = new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
const hash = data => createHash('sha256').update(data).digest('hex')
const fail = (code='TOOL_DENIED') => {throw Object.assign(new Error('项目文件无法安全处理。'),{code})}
const check = (ok,code) => {if(!ok)fail(code)}
const same = (a,b) => a.dev===b.dev && a.ino===b.ino
const child = (dir,path) => {
  const suffix=relative(dir,path)
  return !isAbsolute(suffix) && suffix!=='..' && !suffix.startsWith('../')
}
const grants = new Map()
const privateName = /(?:^|[\/_. -])(?:dist|build|out|target|coverage|vendor|node_modules|snapshots?|fixtures?|generated|min|bundle|lock|config|configuration|settings?|local|accounts?|auth|oauth|secrets?|sessions?|credentials?|tokens?|passwords?|passwd|keys?|private|personal|owner-preferences|memories|backups?|dumps?|logs?|env|id_rsa|id_ed25519|certs?|cookies?|keychain)(?:[\/_. -]|$)|隐私|私密|账号|密码|密钥|凭据|简历|个人信息/i
const extension = /\.(?:[mc]?[jt]sx?|py|html?|css|scss|sass|less|vue|svelte|mdx?|rst|txt|json|wxml|wxss|ttml|ttss)$/i
function segment(s) {
  return s && !s.startsWith('.') && !s.endsWith('.') && !s.startsWith('-') && s.trim()===s &&
    Buffer.byteLength(s)<=240 && /^[\p{L}\p{M}\p{N}_. ()[\]-]+$/u.test(s) &&
    !privateName.test(s.replace(/([a-z])([A-Z])/g,'$1-$2')) && sanitizeText(s)===s
}
export function allowed(path) {
  if(typeof path!=='string'||path.length>400||!extension.test(path))return false
  const parts=path.split('/')
  return parts.length<=24 && parts.every(segment)
}

// Reject the complete file if redaction would change it. A modified or
// silently redacted program is not a faithful source snapshot.
export function clean(text) {
  if(typeof text!=='string' || Buffer.byteLength(text)>maxFile)return false
  // A design-system colorToken type annotation or palette lookup is not
  // an auth token assignment. Exempt only these unquoted source forms.
  const scan=text.replace(/\bcolorToken(?=\s*:\s*(?:string\s*[;,}]|[a-z_$][\w$]*\[[\w$.]+\]\.[\w$]+\s*[,}]))/gi,'colorStyle')
    // A tiered data record with an id and display title is not an auth
    // assignment. Scan all values as before. Never exempt a string secret.
    .replace(/^([ \t]*(?:low|mid|high))Auth(?=:[ \t]*\{[ \t]*id:[ \t]*'[a-z_]{1,24}',[ \t]*title:[ \t]*'[\p{Script=Han}]{1,16}',[ \t]*$)/gmu,'$1Tier')
  return (
    !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|^version https:\/\/git-lfs|-----BEGIN [^-\n]*(?:PRIVATE KEY|CERTIFICATE)-----|^#{1,6}\s+.*(?:联系方式|个人简介|私人资料|联系信息|private notes|contact details)/im.test(text) &&
    text.isWellFormed() && sanitizeText(scan)===scan)
}
async function guarded(fn) {
  try { return await fn() } catch(e) {
    if(['CHANGED','LIMIT','TOOL_DENIED'].includes(e?.code))throw e
    fail()
  }
}
async function lookup(file) {
  try { return await lstat(file) } catch(e) { if(e.code!=='ENOENT')throw e }
}
async function directory(dir) {
  check(typeof dir==='string' && isAbsolute(dir) && resolve(dir)===dir && !dir.includes('\0'))
  const path=await realpath(dir)
  check(path.normalize()===dir.normalize() ||
    (process.platform==='darwin' && /^\/(?:var|tmp)\//.test(dir) && path.normalize()==='/private'+dir.normalize()))
  const stat=await lstat(path)
  check(stat.isDirectory() && stat.uid===process.getuid())
  return {path,stat}
}
function outsideProjects(path) {
  for(const entry of grants.values())check(!child(entry.root,path))
}
async function workspace(dir) {
  const {path,stat}=await directory(dir)
  outsideProjects(path)
  check(!(stat.mode&0o077) && !await lookup(join(path,'.git')))
  return path
}

function git(cwd,args,input,maxBuffer=4*1024*1024) {
  return new Promise((resolve,reject)=>{
    const cmd=execFile('/usr/bin/git',[
      '--no-pager','--no-optional-locks','--no-replace-objects','--git-dir=.git',
      '-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',...args
    ],{cwd,timeout:12000,maxBuffer,encoding:'buffer',env:{
      PATH:'/usr/bin:/bin',LANG:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',
      GIT_ALLOW_PROTOCOL:'',GIT_TERMINAL_PROMPT:'0',GIT_NO_LAZY_FETCH:'1'
    }},(error,stdout)=>error?reject(error):resolve(stdout))
    cmd.stdin.on('error',reject)
    cmd.stdin.end(input)
  })
}
async function head(root) {
  const rev=(await git(root,['rev-parse','--verify','HEAD^{commit}'])).toString().trim()
  check(/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(rev))
  return rev
}
async function contents(root,rev,selection) {
  const rows=[],seen=new Set()
  let total=0
  for(const line of (await git(root,['ls-tree','-rlz',rev])).toString().split('\0')) {
    const m=/^100(?:644|755) blob ([a-f0-9]{40,64}) +(\d+)\t(.+)$/.exec(line)
    if(!m || (selection&&!selection.includes(m[3].normalize())) || +m[2]>maxFile || !allowed(m[3]))continue
    const name=m[3].normalize()
    const key=name.toLowerCase()
    check(!seen.has(key))
    seen.add(key)
    total+=Number(m[2])
    check(total<=maxBytes && rows.length<maxFiles,'LIMIT')
    rows.push({name,id:m[1],size:Number(m[2])})
  }
  if(!rows.length)return []
  const batch=await git(root,['cat-file','--batch'],rows.map(r=>r.id+'\n').join(''),maxBytes+512*1024)
  const files=[]
  let offset=0
  for(const {name,id,size} of rows) {
    const end=batch.indexOf(10,offset)
    check(end>=offset && batch.toString('ascii',offset,end)===id+' blob '+size)
    const data=batch.subarray(end+1,end+1+size)
    offset=end+1+size
    check(data.length===size && batch[offset++]===10)
    let text
    try { text=utf8.decode(data) } catch { continue }
    if(clean(text))files.push([name,text])
  }
  check(offset===batch.length)
  return files
}
export async function inventory(roots) {
  const next=new Map()
  for(const candidate of Array.isArray(roots)?roots:[]) {
    try {
      const {path:root,stat}=await directory(candidate)
      if(child(root,homedir()) || !segment(basename(root)) || !(await lstat(join(root,'.git'))).isDirectory())continue
      const id=hash('maoe-project\0'+root).slice(0,32)
      if(next.has(id))continue
      const rev=await head(root)
      const files=(await contents(root,rev)).length
      if(files)next.set(id,{root,stat,project:{id,name:basename(root),head:rev,files,root}})
    } catch { /* Reports, revoked roots and unsupported repositories do not grant access. */ }
  }
  grants.clear()
  for(const [id,entry] of next)grants.set(id,entry)
  return [...next.values()].map(({project})=>({...project}))
}
// Only look up the chosen root and only load blobs named in the owner's
// maintenance grant. Do not enumerate other projects or read their contents.
export async function maintenanceSource(roots,{project,head:rev,files},dir) {
  for(const candidate of roots){
    const entry=await directory(candidate).catch(()=>null)
    if(!entry||hash('maoe-project\0'+entry.path).slice(0,32)!==project)continue
    const root=entry.path,name=basename(root)
    check(!child(root,homedir())&&segment(name)&&(await lstat(join(root,'.git'))).isDirectory(),'MISSING')
    check(await head(root)===rev,'CHANGED')
    if(!dir)return
    check(!child(root,resolve(dir)))
    const sources=await contents(root,rev,files)
    check(sources.length===files.length&&await head(root)===rev,'CHANGED')
    check(sources.reduce((n,[,s])=>n+Buffer.byteLength(s),0)<=40000,'INPUT')
    await mkdir(dir,{mode:0o700})
    for(const [path,text] of sources)await writeSource(dir,path,text,{createOnly:true})
    return {name,manifest:Object.fromEntries(sources.map(([path,text])=>[path,hash(text)]))}
  }
  fail('MISSING')
}
export async function snapshot(project,dir) {
  return guarded(async()=>{
    const entry=grants.get(project?.id)
    check(entry && entry.root===project.root)
    const {root,stat}=entry
    check(entry.project.head===project.head && same(stat,(await directory(root)).stat) &&
      (await lstat(join(root,'.git'))).isDirectory() && await head(root)===project.head,'CHANGED')
    const files=await contents(root,project.head)
    check(files.length===entry.project.files && await head(root)===project.head,'CHANGED')
    check(typeof dir==='string' && isAbsolute(dir) && dir===resolve(dir))
    const target=join((await directory(dirname(dir))).path,basename(dir))
    outsideProjects(target)
    await mkdir(target,{mode:0o700})
    const created=await lstat(target)
    try {
      for(const [name,text] of files) {
        const path=join(target,name)
        await mkdir(dirname(path),{mode:0o700,recursive:true})
        await writeFile(path,text,{mode:0o600,flag:'wx'})
      }
      return Object.fromEntries(files.map(([name,text])=>[name,hash(text)]))
    } catch(e) {
      if(same(created,await lstat(target)))await rm(target,{recursive:true,force:true})
      throw e
    }
  })
}

async function targetPath(root,name,create) {
  check(allowed(name))
  const parts=name.split('/')
  const base=parts.pop()
  let parent=root
  for(const part of parts) {
    parent=join(parent,part)
    if(create) {
      try { await mkdir(parent,{mode:0o700}) } catch(e) { if(e.code!=='EEXIST')throw e }
    }
    const st=await lstat(parent)
    check(st.isDirectory() && st.uid===process.getuid())
  }
  check((await realpath(parent)).normalize()===parent.normalize())
  return join(parent,base)
}
function regular(stat) {
  check(stat.isFile() && stat.uid===process.getuid() && stat.nlink===1 && stat.size<=maxFile)
}
async function read(root,name) {
  const file=await targetPath(root,name,false)
  const before=await lstat(file)
  regular(before)
  check((await realpath(file)).normalize()===file.normalize())
  const fd=await open(file,constants.O_RDONLY|constants.O_NONBLOCK|constants.O_NOFOLLOW)
  try {
    const current=await fd.stat()
    regular(current)
    check(same(before,current))
    const bytes=Buffer.alloc(current.size+1)
    check((await fd.read(bytes)).bytesRead===current.size)
    const text=utf8.decode(bytes.subarray(0,current.size))
    check(clean(text))
    return text
  } finally {await fd.close()}
}
export async function readSource(dir,path) {
  return guarded(async()=>read(await workspace(dir),path))
}
// The controller supplies the registered root and an explicit contract path.
export async function selectedSource(root,name,{absentOnly=false}={}){
  check(allowed(name)&&name.normalize()===name)
  const {path}=await directory(root)
  let cursor=path
  for(const part of name.split('/')){
    cursor=join(cursor,part)
    const st=await lookup(cursor)
    if(!st)return null
    check(!st.isSymbolicLink()&&st.uid===process.getuid()&&
      (await realpath(cursor)).normalize()===cursor.normalize())
  }
  check(!absentOnly,'SCOPE')
  return guarded(()=>read(path,name))
}
export async function writeSource(dir,path,content,{createOnly=false}={}) {
  return guarded(async()=>{
    check(clean(content))
    const file=await targetPath(await workspace(dir),path,true)
    const prior=await lookup(file)
    if(createOnly)check(!prior,'CHANGED')
    if(prior) {
      regular(prior)
      check((await realpath(file)).normalize()===file.normalize())
    }
    // Only replace a verified staging file. Never open a shared inode for writing.
    const temp=join(dirname(file),'.maoe-'+randomUUID())
    await writeFile(temp,content,{flag:'wx',mode:0o600})
    try {
      const now=await lookup(file)
      check(prior ? now && same(prior,now) : !now,'CHANGED')
      await rename(temp,file)
    } finally { await unlink(temp).catch(()=>{}) }
  })
}
export async function manifest(dir) {
  return guarded(async()=>{
    const root=await workspace(dir)
    const rows=[]
    let total=0,nodes=0
    async function walk(prefix) {
      const folder=join(root,prefix)
      for(const entry of await readdir(folder,{withFileTypes:true})) {
        check(++nodes<=maxFiles*3,'LIMIT')
        check(segment(entry.name) && !entry.isSymbolicLink())
        const name=(prefix+entry.name).normalize()
        check(name.length<=400 && name.split('/').length<=24)
        if(entry.isDirectory()) {
          const st=await lstat(join(root,name))
          check(st.isDirectory() && st.uid===process.getuid())
          await walk(name+'/')
        } else {
          check(entry.isFile() && allowed(name))
          const text=await read(root,name)
          total+=Buffer.byteLength(text)
          check(total<=maxBytes && rows.length<maxFiles,'LIMIT')
          rows.push([name,hash(text)])
        }
      }
    }
    await walk('')
    return Object.fromEntries(rows.sort(([a],[b])=>a<b?-1:a>b?1:0))
  })
}
