// 021/T004. Git only runs in a new scratch repository. In particular, verification
// never asks Git to parse the delivered repository's config, index or objects.
import {execFile} from 'node:child_process'
import {createHash} from 'node:crypto'
import {constants} from 'node:fs'
import {lstat,mkdir,mkdtemp,open,readFile,readdir,realpath,rm,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {dirname,isAbsolute,join,resolve} from 'node:path'
import {promisify,types} from 'node:util'
import {allowed,clean} from './project-files.mjs'

const exec = promisify(execFile)
const sha = data => createHash('sha256').update(data).digest('hex')
const info = (path,data) => ({path,sha256:sha(data),bytes:Buffer.byteLength(data)})
const check = (ok,code='CHANGED') => {
  if (!ok) throw Object.assign(Error('工程交付核验未通过。'),{code})
}
const privateFile = {mode:0o600,flag:'wx'}

function sources(value) {
  check(value && typeof value === 'object' && !types.isProxy(value) &&
    [null,Object.prototype].includes(Object.getPrototypeOf(value)), 'INPUT')
  const names = Reflect.ownKeys(value)
  check(names.length <= 2048 && names.every(name => allowed(name) && name.normalize() === name),'INPUT')
  const files = new Map(), paths = new Map()
  let bytes = 0
  for (const name of names.sort()) {
    const {value:text,enumerable} = Object.getOwnPropertyDescriptor(value,name)
    check(enumerable && clean(text) && (bytes += Buffer.byteLength(text)) <= 12*1024*1024,'INPUT')
    // A filename must mean the same thing on case-sensitive and macOS volumes.
    let path = ''
    for (const part of name.split('/')) {
      path = path ? path+'/'+part : part
      const key = path.toLowerCase(), entry = path === name ? path : path+'/'
      check(!paths.has(key) || paths.get(key) === entry,'INPUT')
      paths.set(key,entry)
    }
    files.set(name,text)
  }
  return files
}

async function privateDir(path) {
  const s = await lstat(path)
  check(s.isDirectory() && s.uid === process.getuid() && (s.mode & 0o7777) === 0o700 &&
    (await realpath(path)).normalize() === path.normalize(),'SCOPE')
  return s.dev+'-'+s.ino
}

async function build(root,base,files,head,approval,changed) {
  const repository = 'repository', cwd = join(root,repository)
  await mkdir(cwd,{mode:0o700})
  // No caller environment, templates, owner identity, helpers or inherited
  // repositories. A fixed synthetic date makes the two commits reproducible.
  const date = '2000-01-01T00:00:00+0000'
  const env = {
    HOME:root, PATH:'/usr/bin:/bin', LANG:'C', TZ:'UTC', GIT_CONFIG_NOSYSTEM:'1',
    GIT_CONFIG_GLOBAL:'/dev/null', GIT_ATTR_NOSYSTEM:'1', GIT_TERMINAL_PROMPT:'0',
    GIT_ALLOW_PROTOCOL:'', GIT_NO_LAZY_FETCH:'1', GIT_INDEX_VERSION:'2',
    GIT_AUTHOR_DATE:date, GIT_COMMITTER_DATE:date, GIT_AUTHOR_NAME:'MAOE', GIT_COMMITTER_NAME:'MAOE',
    GIT_AUTHOR_EMAIL:'maoe@example.invalid', GIT_COMMITTER_EMAIL:'maoe@example.invalid',
  }
  const git = async (...args) => (await exec('/usr/bin/git',[
    '--no-pager','--no-optional-locks','--no-replace-objects','--git-dir=.git','--work-tree=.',
    '-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null','-c','core.logAllRefUpdates=false',
    '-c','core.autocrlf=false','-c','core.attributesFile=/dev/null','-c','commit.gpgSign=false',
    ...args,
  ],{cwd,env,encoding:'buffer',maxBuffer:64*1024*1024,timeout:20000})).stdout
  const oid = async (...args) => {
    const value = (await git(...args)).toString().trim()
    check(/^[a-f0-9]{40}$/.test(value),'GIT')
    return value
  }
  await git('init','--quiet','--initial-branch=main','--object-format=sha1','--template=')
  const index = join(cwd,'.git/index')
  async function commitFiles(snapshot,parent) {
    for (const [name,text] of snapshot) {
      const path = join(cwd,name)
      if (parent && base.get(name) === text) continue
      await mkdir(dirname(path),{recursive:true,mode:0o700})
      if (parent && base.has(name)) await unlink(path)
      await writeFile(path,text,privateFile)
    }
    // Always rebuild the index so a rapid same-length edit cannot be missed.
    if (snapshot.size) await git('add','--force','--all','--','.')
    else await git('read-tree','--empty')
    const tree = await oid('write-tree')
    await unlink(index)
    const title = parent ? 'MAOE delivery' : 'MAOE synthetic baseline'
    return oid('commit-tree',tree,...(parent ? ['-p',parent] : []),
      '-m',title+'\n\nOrigin-HEAD: '+(head ?? 'unborn')+'\nApproval: '+approval)
  }
  const baseline = await commitFiles(base)
  const commit = await commitFiles(files,baseline)
  await git('update-ref','refs/heads/main',commit)
  const diff = await git('diff','--binary','--full-index','--no-renames','--no-ext-diff','--no-textconv',baseline,commit,'--')
  const patch = info('changes.patch',diff)
  await writeFile(join(root,patch.path),diff,privateFile)
  await git('read-tree',baseline)
  await git('apply','--cached','--check','--whitespace=nowarn','../changes.patch')
  await unlink(index)
  await git('read-tree',commit)
  const archive = await git('archive','--format=zip',commit)
  const zip = info('source.zip',archive)
  await writeFile(join(root,zip.path),archive,privateFile)
  const record = {version:1,approval,head,repository,baseline,commit,changed,patch,zip}
  const list = [...files].map(([path,text]) => ({
    ...info(path,text),baseSha256:base.has(path) ? sha(base.get(path)) : null,
  }))
  const data = JSON.stringify({...record,files:list},null,2)+'\n'
  const manifest = info('manifest.json',data)
  await writeFile(join(root,manifest.path),data,privateFile)
  return {...record,manifest}
}

// "git status" refreshes the v2 index's filesystem stat cache. Derive every
// offset from the trusted copy only. Modes, staged objects, flags, names and
// extensions must still match, and the refreshed index checksum must be valid.
function refreshedIndex(expected,actual) {
  if (expected.length !== actual.length || expected.readUInt32BE(4) !== 2) return false
  const sum = createHash('sha1').update(actual.subarray(0,-20)).digest()
  if (!sum.equals(actual.subarray(-20))) return false
  let start = 12
  for (let i=0; i<expected.readUInt32BE(8); i++) {
    expected.copy(actual,start,start,start+24)
    expected.copy(actual,start+28,start+28,start+40)
    const end = expected.indexOf(0,start+62)
    if (end < 0) return false
    start += Math.ceil((end+1-start)/8)*8
  }
  return expected.subarray(0,-20).equals(actual.subarray(0,-20))
}

// Only enumerate trusted names when opening a delivered file. Reject extra
// names (including empty directories), links and non-regular files.
async function compare(source,target,create,prefix='') {
  const identity = await privateDir(target)
  const entries = await readdir(source,{withFileTypes:true})
  const sameNames = async () => {
    const actual = (await readdir(target)).map(s => s.normalize()).sort()
    const expected = entries.map(e => e.name.normalize()).sort()
    check(actual.length === expected.length && actual.every((name,i) => name === expected[i]))
  }
  if (!create) await sameNames()
  for (const entry of entries) {
    const path = join(target,entry.name), original = join(source,entry.name)
    if (entry.isDirectory()) {
      if (create) await mkdir(path,{mode:0o700})
      await compare(original,path,create,prefix+entry.name+'/')
    } else {
      check(entry.isFile())
      const expected = await readFile(original)
      if (create) await writeFile(path,expected,privateFile)
      const before = await lstat(path), mode = before.mode & 0o7777
      const index = prefix+entry.name === 'repository/.git/index'
      check(before.isFile() && before.nlink === 1 && before.uid === process.getuid() &&
        (mode === 0o600 || index && (mode === 0o644 || mode === 0o640)) && before.size === expected.length)
      const fd = await open(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
      try {
        const stat = await fd.stat()
        check(stat.dev === before.dev && stat.ino === before.ino && stat.nlink === 1)
        const actual = await fd.readFile()
        check(actual.equals(expected) || (index && refreshedIndex(expected,actual)))
      } finally { await fd.close() }
    }
  }
  await sameNames()
  check(await privateDir(target) === identity)
}

async function deliver({dir,base,files,head,approval},create) {
  check(typeof dir === 'string' && isAbsolute(dir) && resolve(dir) === dir && !dir.split('/').includes('.git') &&
    typeof approval === 'string' && /^[a-f0-9]{64}$/i.test(approval) &&
    (head === null || typeof head === 'string' && /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/i.test(head)),'INPUT')
  base = sources(base)
  files = sources(files)
  check([...base.keys()].every(name => files.has(name)),'INPUT')
  const changed = [...files.keys()].filter(name => base.get(name) !== files.get(name))
  check(changed.length,'NO_CHANGE')
  if (process.platform === 'darwin' && /^\/(var|tmp)\//.test(dir)) dir = '/private'+dir
  const identity = await privateDir(dir)
  if (create) check(!(await readdir(dir)).length,'SCOPE')
  const scratch = await mkdtemp(join(await realpath(tmpdir()),'maoe-engineering-'))
  try {
    const receipt = await build(scratch,base,files,head,approval,changed)
    check(await privateDir(dir) === identity)
    await compare(scratch,dir,create)
    return receipt
  } finally {
    await rm(scratch,{recursive:true,force:true})
  }
}

async function guarded(options,create) {
  try { return await deliver(options,create) }
  catch (error) {
    // Suppress subprocess stderr, local paths and source excerpts.
    const known = ['INPUT','NO_CHANGE','SCOPE','CHANGED','GIT']
    check(false,known.includes(error?.code) ? error.code : create ? 'BUNDLE' : 'CHANGED')
  }
}

export const bundleProject = options => guarded(options,true)
export const verifyBundle = options => guarded(options,false)
