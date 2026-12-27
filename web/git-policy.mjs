// The project root is already selected by the host. Never use Git's upward
// discovery to turn an enclosing repository into this project's authority.
import {execFile} from 'node:child_process'
import {constants} from 'node:fs'
import {createHash} from 'node:crypto'
import {lstat,mkdir,realpath,rmdir,open} from 'node:fs/promises'
import {homedir} from 'node:os'
import {dirname,isAbsolute,join,resolve,sep} from 'node:path'

const failure=code=>Object.assign(Error(code),{code})
const check=(ok,code='GIT_INVALID')=>{if(!ok)throw failure(code)}
const stat=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const identity=s=>s.dev+'-'+s.ino
const oid=/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/

function git(cwd,args,{missing=false,standalone=false,bytes=false}={}){
  const flags=['--no-pager','--no-optional-locks','--no-replace-objects',
    '-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false']
  if(!standalone)flags.push('--git-dir=.git')
  return new Promise((accept,reject)=>{
    const child=execFile('/usr/bin/git',[...flags,...args],{
      cwd,timeout:10000,maxBuffer:256*1024,killSignal:'SIGKILL',encoding:bytes?'buffer':'utf8',
      env:{PATH:'/usr/bin:/bin',LANG:'C',HOME:'/dev/null',XDG_CONFIG_HOME:'/dev/null',
        GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_ALLOW_PROTOCOL:'',
        GIT_TERMINAL_PROMPT:'0',GIT_NO_LAZY_FETCH:'1',GIT_TEMPLATE_DIR:''},
    },(error,out,err)=>{
      // Never expose a repository's configuration, diagnostics or absolute paths.
      if(missing&&error?.code===1&&!err)return accept(null)
      if(error)return reject(failure(error.code==='ENOENT'?'GIT_UNAVAILABLE':'GIT_INVALID'))
      accept(bytes?out:out.replace(/\n$/,''))
    })
    child.stdin.end()
  })
}

async function directory(path){
  const s=await lstat(path)
  check(s.isDirectory()&&s.uid===process.getuid()&&await realpath(path)===path)
  return identity(s)
}

async function checkLayout(dir){
  const id=await directory(dir)
  for(const name of ['HEAD','config','packed-refs','shallow','index']){
    const s=await stat(join(dir,name))
    if(!s&&!['HEAD','config'].includes(name))continue
    check(s?.isFile()&&s.nlink===1)
  }
  for(const name of ['objects','refs','refs/heads','objects/info','objects/pack']){
    const s=await stat(join(dir,name))
    if(!s&&!['objects','refs'].includes(name))continue
    check(s?.isDirectory())
  }
  for(const name of ['commondir','gitdir','objects/info/alternates','objects/info/http-alternates']){
    check(!await stat(join(dir,name)))
  }
  // Inspect key names only. Do this outside the work tree, without following
  // repository includes, before any Git command consumes the local config.
  const keys=await git(sep,['config','--file',join(dir,'config'),'--no-includes','--name-only','--list'],
    {standalone:true})
  check(!/^(?:include(?:if)?\.|core\.worktree$|extensions\.(?:worktreeconfig|partialclone)$)/im.test(keys))
  return id
}

async function readHead(root,dir){
  const layout=await git(root,['rev-parse','--is-inside-work-tree','--is-bare-repository',
    '--show-toplevel','--absolute-git-dir'])
  check(layout===['true','false',root,dir].join('\n'))
  const ref=await git(root,['symbolic-ref','--quiet','--no-recurse','HEAD'],{missing:true})
  let loose=false
  if(ref!==null){
    check(ref.startsWith('refs/heads/'))
    await git(root,['check-ref-format',ref])
    const parts=ref.split('/')
    let path=dir
    for(const [i,name] of parts.entries()){
      path=join(path,name)
      const s=await stat(path)
      if(!s)break
      loose=i===parts.length-1
      check(loose?s.isFile()&&s.nlink===1:s.isDirectory())
    }
  }
  const head=await git(root,['rev-parse','--verify','--quiet','HEAD'],{missing:true})
  if(head===null){
    // Only a genuinely unborn local branch qualifies. A broken file, detached
    // pointer or missing branch in a repository with existing heads does not.
    check(ref!==null&&!loose&&await git(root,['show-ref','--heads','--quiet'],{missing:true})===null)
    return null
  }
  check(oid.test(head)&&await git(root,['rev-parse','--verify','HEAD^{commit}'])===head)
  return head
}

// Only hashes leave this function. Reading the raw index avoids git status
// refreshing the very cache we are trying to protect, even for unborn HEAD.
async function metadata(path){
  const f=await open(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
    .catch(e=>{if(e.code!=='ENOENT')throw e})
  if(!f)return null
  try{
    const st=await f.stat()
    check(st.isFile()&&st.nlink===1&&st.size<=128*1024*1024)
    const digest=createHash('sha256')
    let n=0
    for await(const chunk of f.createReadStream({autoClose:false})){
      n+=chunk.length
      check(n<=st.size)
      digest.update(chunk)
    }
    const after=await lstat(path)
    check(n===st.size&&st.size===after.size&&identity(st)===identity(after)&&st.ctimeMs===after.ctimeMs,'CHANGED')
    return digest.digest('hex')
  }finally{await f.close()}
}

export async function gitBaseline(root){
  const {head,identity}=await ensureProjectGit(root)
  const dir=join(root,'.git')
  const [pointer,index,tracking]=await Promise.all([
    metadata(join(dir,'HEAD')),metadata(join(dir,'index')),
    git(root,['for-each-ref','--format=%(refname)%00%(objectname)%00%(symref)','refs/remotes/'])
  ])
  check(pointer&&await directory(dir)===identity,'CHANGED')
  const state=createHash('sha256').update(JSON.stringify([pointer,index,tracking])).digest('hex')
  return {identity,head,state}
}

// Offline additions have to match a normal, committed blob byte for byte.
// No filters, working-tree conversions, textconv or arbitrary pathspecs.
export async function committedInput(root,path,bytes){
  check(/^[a-zA-Z0-9_.\/-]+$/.test(path)&&!path.split('/').some(x=>!x||x.startsWith('.')))
  const {head}=await gitBaseline(root)
  check(head,'BUILD_TRACKING')
  const row=await git(root,['ls-tree','--full-tree','-z',head,'--',path])
  const object=createHash(head.length===64?'sha256':'sha1')
    .update('blob '+bytes.length+'\0').update(bytes).digest('hex')
  check(row==='100644 blob '+object+'\t'+path+'\0','BUILD_TRACKING')
}

// Additional approval evidence, not a relaxation of the raw gitBaseline.
// No path, branch or object content is included in the returned witness.
const sha=data=>createHash('sha256').update(data).digest('hex')
const records=out=>{
  check(!out.includes('\ufffd')&&(!out||out.endsWith('\0')))
  return out.split('\0').slice(0,-1)
}
export async function gitBoundary(root,expected){
  const dir=join(root,'.git')
  check(expected&&(expected.head===null||oid.test(expected.head)))
  for(const name of ['index.lock','HEAD.lock','MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD',
    'rebase-merge','rebase-apply','BISECT_START'])check(!await stat(join(dir,name)),'BUSY')
  for(const name of ['info/grafts','shallow'])check(!await stat(join(dir,name)))
  const ref=await git(root,['symbolic-ref','--quiet','--no-recurse','HEAD'])
  check(ref.startsWith('refs/heads/')&&!ref.includes('\ufffd'))
  const staged=records(await git(root,['ls-files','--cached','--stage','-v','-z']))
  // Ignore index stat-cache refreshes only. Conflict stages, skip-worktree,
  // assume-unchanged, symlinks and submodules cannot enter a reapproval.
  const entries=staged.map(row=>{
    const match=/^H (100(?:644|755)) ([a-f0-9]{40}|[a-f0-9]{64}) 0\t([^\t\n\r]+)$/.exec(row)
    check(match)
    return match[1]+' blob '+match[2]+'\t'+match[3]
  })
  const tree=expected.head&&records(await git(root,['ls-tree','--full-tree','-r','-z',expected.head]))
  const index=tree&&JSON.stringify(tree)===JSON.stringify(entries)?'TREE':sha(JSON.stringify(entries))
  check(JSON.stringify(await gitBaseline(root))===JSON.stringify(expected),'CHANGED')
  return {branch:sha(ref),index}
}

// Explicit reapproval can cover a descendant whose complete committed diff
// matches the exact changed, already-indexed document bytes on both sides.
// No work tree scan, external diff driver, text conversion or network fetch.
export async function verifyDocumentCommit(root,before,after,changes){
  check(oid.test(before)&&oid.test(after)&&changes.size&&changes.size<=32)
  await git(root,['merge-base','--is-ancestor',before,after])
  const rows=records(await git(root,['diff-tree','-r','--no-commit-id','--no-renames',
    '--no-ext-diff','--no-textconv','--no-abbrev','--raw','-z',before,after]))
  check(rows.length===changes.size*2)
  const pending=new Map(changes)
  for(let i=0;i<rows.length;i+=2){
    const match=/^:100644 100644 ([a-f0-9]{40}|[a-f0-9]{64}) ([a-f0-9]{40}|[a-f0-9]{64}) M$/.exec(rows[i])
    const entry=pending.get(rows[i+1])
    check(match&&entry)
    for(const n of [0,1]){
      const bytes=await git(root,['cat-file','blob',match[n+1]],{bytes:true})
      check(sha(bytes)===entry[n])
    }
    pending.delete(rows[i+1])
  }
  check(!pending.size)
}

export async function ensureProjectGit(root,{initialize=false}={}){
  try{
    check(typeof initialize==='boolean'&&typeof root==='string'&&isAbsolute(root)&&
      resolve(root)===root&&root!==sep&&root!==homedir()&&!homedir().startsWith(root+sep)&&
      !root.split(sep).includes('.git')&&!/[\x00-\x1f]/.test(root))
    const original=await directory(root)
    const dir=join(root,'.git')
    let created=false
    if(!await stat(dir)){
      for(let parent=dirname(root);parent!==sep;parent=dirname(parent)){
        check(!await stat(join(parent,'.git')),'GIT_NESTED')
      }
      check(!(await stat(join(root,'HEAD'))&&await stat(join(root,'objects'))&&await stat(join(root,'refs'))))
      check(initialize,'GIT_MISSING')
      check(await directory(root)===original)
      // An exclusive mkdir makes an existing (even empty) .git off limits.
      await mkdir(dir,{mode:0o700})
      const fresh=await directory(dir)
      try{
        await git(root,['--work-tree=.','init','--quiet','--template=','-b','main'])
      }catch(e){
        // Never recursively remove metadata, even if Git left a partial init.
        if(await directory(dir)===fresh)await rmdir(dir).catch(()=>{})
        throw e
      }
      check(await directory(dir)===fresh)
      created=true
    }
    const id=await checkLayout(dir)
    const head=await readHead(root,dir)
    check(await directory(root)===original&&await directory(dir)===id)
    return {head,created,identity:id}
  }catch(e){
    if(['GIT_MISSING','GIT_NESTED','GIT_UNAVAILABLE','GIT_INVALID'].includes(e?.code))throw e
    throw failure('GIT_INVALID')
  }
}
