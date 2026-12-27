// Host-only, disposable dependency projection. No project tree, command,
// package-manager config, registry, inherited HOME or application code.
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {constants as C,lstatSync,readdirSync,readlinkSync,realpathSync} from 'node:fs'
import {open,mkdtemp,rm} from 'node:fs/promises'
import {dirname,isAbsolute,join,resolve,sep} from 'node:path'
import {setImmediate as pause} from 'node:timers/promises'
import {NODE,PROFILE,SANDBOX} from '../../web/project-semantic.mjs'

const pnpm='/opt/homebrew/lib/node_modules/pnpm'
const pins={
  [pnpm+'/dist/pnpm.mjs']:'7109582cb675eaf1743925f27ac4cfd04f2a81d4af974b9bf2229ea359a7be7a',
  [pnpm+'/dist/worker.js']:'63472bc53649a9da69144038a5ad789e3b3def7d4c5bb951804bebb94bc876a1',
  [pnpm+'/package.json']:'d3beaab0550d21253e6223ff9ba63501f937863968c2185f1af2c55b791cefe5',
}
const [tool,worker,metadata]=Object.keys(pins)
const MB=1024**2
const hash=(bytes,algorithm='sha256')=>createHash(algorithm).update(bytes).digest('hex')
const owned=s=>s.uid===process.getuid()
const same=(s,t)=>s.dev===t.dev&&s.ino===t.ino
const stable=(s,t)=>same(s,t)&&s.ctimeMs===t.ctimeMs&&s.size===t.size
const record=v=>v&&typeof v==='object'&&Object.getPrototypeOf(v)===Object.prototype
class Refusal extends Error {}
const check=(ok,code='SCOPE')=>{if(!ok)throw new Refusal(code)}
const abort=signal=>check(!signal?.aborted,'CANCELLED')
const sorted=dir=>readdirSync(dir).sort().join(',')
const tarName=/^[0-9a-f]{128}\.tgz$/
const name=/^(?:@[a-zA-Z0-9~-][\w.~-]*\/)?[a-zA-Z0-9~-][\w.~-]*$/

function directory(path){
  const s=lstatSync(path)
  check(s.isDirectory()&&owned(s)&&!(s.mode&0o022)&&realpathSync(path)===path)
  return s
}

async function read(path,max,trusted=false){
  const s=lstatSync(path)
  check(s.isFile()&&s.nlink===1&&(owned(s)||trusted&&s.uid===0)&&!(s.mode&0o6022)&&
    s.size>0&&s.size<=max&&realpathSync(path)===path)
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    check(stable(s,await f.stat()),'CHANGED')
    const bytes=await f.readFile()
    check(bytes.length===s.size&&stable(s,await f.stat())&&stable(s,lstatSync(path)),'CHANGED')
    return bytes
  }finally{await f.close()}
}

async function runtime(){
  check(process.platform==='darwin'&&process.arch==='arm64','SANDBOX')
  for(const path of [NODE,SANDBOX]){
    const s=lstatSync(path)
    check(s.isFile()&&(owned(s)||s.uid===0)&&(s.mode&0o111)&&!(s.mode&0o6022)&&realpathSync(path)===path,'SANDBOX')
  }
  for(const [path,pin] of Object.entries(pins)){
    const bytes=await read(path,32*MB,true)
    check(hash(bytes)===pin&&(path!==metadata||JSON.parse(bytes).version==='11.12.0'),'SANDBOX')
  }
}

// Only the host-produced, single-importer v9 file projection is accepted.
// Registry-shaped keys with file resolutions are NOT valid pnpm 11 locks.
async function projection(pkg,lock){
  const {parseDocument}=await import('../../native/runtime/node_modules/yaml/dist/index.js')
  const utf8=new TextDecoder('utf-8',{fatal:true})
  const manifest=JSON.parse(utf8.decode(pkg))
  const fields=['dependencies','devDependencies','optionalDependencies','peerDependencies']
  check(record(manifest)&&Object.keys(manifest).every(k=>fields.includes(k)),'LOCK')
  for(const deps of Object.values(manifest))check(record(deps)&&Object.entries(deps).every(([k,v])=>
    name.test(k)&&typeof v==='string'&&v.length<=512&&!/[\\\x00-\x1f]|:\/\/|(?:file|link|git|workspace):/i.test(v)),'LOCK')
  const doc=parseDocument(utf8.decode(lock),{schema:'core',uniqueKeys:true})
  check(!doc.errors.length&&!doc.warnings.length,'LOCK')
  const data=doc.toJS({maxAliasCount:0})
  check(record(data)&&data.lockfileVersion==='9.0'&&record(data.importers)&&
    Object.keys(data.importers).join('')==='.'&&record(data.importers['.'])&&
    record(data.packages)&&record(data.snapshots)&&!data.patchedDependencies,'LOCK')
  const tarballs=new Set(),refs=new Set()
  for(const [id,p] of Object.entries(data.packages)){
    const i=id.indexOf('@',1),res=p?.resolution
    check(i>0&&name.test(id.slice(0,i))&&record(p)&&typeof p.version==='string'&&record(res)&&
      Object.keys(res).sort().join(',')==='integrity,tarball'&&
      /^sha512-[A-Za-z0-9+/]{86}==$/.test(res.integrity),'LOCK')
    const file=Buffer.from(res.integrity.slice(7),'base64').toString('hex')+'.tgz'
    check(tarName.test(file)&&res.tarball==='file:../tarballs/'+file&&
      id.slice(i+1)===res.tarball,'INTEGRITY')
    tarballs.add(file)
    refs.add(id)
  }
  check(refs.size>0&&refs.size<=12000,'LOCK')
  for(const key of Object.keys(data.snapshots))check(refs.has(key.split('(',1)[0]),'LOCK')
  return tarballs
}

// Fixed labels only. Output text may be package-controlled and is never a
// source of credentials, flags, package references or automatic retries.
export function installFailure(text){
  for(const [pattern,reason] of [
    [/ERR_PNPM_(?:BROKEN_LOCKFILE|OUTDATED_LOCKFILE|LOCKFILE_CONFIG_MISMATCH|FROZEN_LOCKFILE)/,'FROZEN'],
    [/ERR_PNPM_RESOLUTION_SHAPE_MISMATCH/,'SHAPE'],
    [/ERR_PNPM_(?:NO_OFFLINE|OFFLINE|MISSING_PACKAGE)/,'OFFLINE'],
    [/ERR_PNPM_(?:TARBALL_INTEGRITY|UNEXPECTED_STORE|UNEXPECTED_PKG_CONTENT)/,'INTEGRITY'],
    [/ERR_PNPM_(?:PEER_DEP_ISSUES|UNSUPPORTED_ENGINE|UNSUPPORTED_PLATFORM)/,'INCOMPATIBLE'],
    [/ERR_PNPM_(?:IGNORED_BUILDS|BUILD|REPOSITORY_NOT_FOUND)/,'SCRIPT_POLICY'],
    [/\bENAMETOOLONG\b/,'NAME_LIMIT'],[/\bENOSPC\b/,'STORAGE'],
    [/\b(?:EPERM|EACCES|EROFS)\b/,'ACCESS'],[/\bENOENT\b/,'MISSING'],
  ])if(pattern.test(text))return reason
  return 'INSTALL'
}

function install(root,cwd,scratch,signal){
  const params={PROGRAM:NODE,WORK:root,MODULES:join(cwd,'node_modules'),SCRATCH:scratch,
    TOOL:tool,WORKER:worker,PKG:metadata}
  // Missing ancestor configuration is reported as absent. No process-fork,
  // helpers, shared package stores or network operations are granted.
  const profile=PROFILE.replace('(deny default)','(deny default)\n(deny file-read* (with errno ENOENT))')+String.raw`
(deny network*)
(allow file-read* (literal (param "TOOL")) (literal (param "WORKER")) (literal (param "PKG")))
(allow file-read-metadata file-test-existence (path-ancestors (param "TOOL")))
(allow file-write* (subpath (param "MODULES")) (subpath (param "SCRATCH")))`
  const args=Object.entries(params).flatMap(([k,v])=>['-D',k+'='+v])
  args.push('-p',profile,NODE,'--disable-sigusr1','--no-global-search-paths','--no-addons',
    '--max-old-space-size=1024',tool,'install','--frozen-lockfile','--offline','--ignore-scripts',
    '--ignore-pnpmfile','--ignore-workspace','--package-import-method=copy','--node-linker=isolated',
    '--config.virtual-store-dir-max-length=220','--config.fetch-retries=0',
    '--store-dir='+join(scratch,'store'),'--reporter=append-only')
  const env={HOME:scratch,TMPDIR:scratch,PATH:'',PNPM_HOME:scratch,CI:'1',NO_UPDATE_NOTIFIER:'1',
    PNPM_MAX_WORKERS:'2',NODE_DISABLE_COMPILE_CACHE:'1',LANG:'en_US.UTF-8',
    XDG_DATA_HOME:scratch,XDG_CONFIG_HOME:scratch,XDG_CACHE_HOME:scratch}
  abort(signal)
  return new Promise(resolve=>{
    const child=spawn(SANDBOX,args,{cwd,env,stdio:['ignore','pipe','pipe'],shell:false})
    let tail=''
    for(const stream of [child.stdout,child.stderr])stream.on('data',chunk=>{
      tail=(tail+chunk.toString('utf8')).slice(-16384)
    })
    let failure
    const stop=code=>{failure??=code;child.kill('SIGKILL')}
    const cancel=()=>stop('CANCELLED')
    const timer=setTimeout(()=>stop('TIMEOUT'),180000)
    signal?.addEventListener('abort',cancel,{once:true})
    child.once('error',()=>{failure??='SANDBOX'})
    child.once('close',code=>{
      signal?.removeEventListener('abort',cancel)
      clearTimeout(timer)
      resolve(failure??(code===0?null:code===125?'SANDBOX':installFailure(tail)))
    })
  })
}

// Verify links lexically before resolving anything. Only relative links
// to existing directories inside this exact node_modules tree may survive.
async function output(modules,signal){
  let count=0,size=0
  const links=[]
  async function walk(dir,depth){
    const before=directory(dir)
    check(depth<64,'LIMIT')
    for(const item of readdirSync(dir)){
      check(++count<=250000,'LIMIT')
      if(count%256===0){await pause();abort(signal)}
      const path=join(dir,item),s=lstatSync(path)
      check(owned(s),'OWNER')
      check(!/[\\\0-\x1f\ufffd]/.test(item),'NAME')
      if(s.isSymbolicLink()){
        const link=readlinkSync(path),parts=link.replace(/^(\.\/)+/,'').split('/')
        let up=0
        while(parts[up]==='..')up++
        check(s.nlink===1&&up<=depth&&!isAbsolute(link)&&!/[\\\0-\x1f]/.test(link)&&
          parts.slice(up).every(p=>p&&p!=='.'&&p!=='..')&&
          resolve(dirname(path),link).startsWith(modules+sep),'LINK_SHAPE')
        links.push([path,s])
      }else if(s.isDirectory())await walk(path,depth+1)
      else {
        check(s.isFile()&&!(s.mode&0o6000),'FILE')
        check(s.nlink===1,'HARDLINK')
        check(s.size<=128*MB&&(size+=s.size)<=2048*MB,'SIZE')
      }
    }
    check(stable(before,directory(dir)),'CHANGED')
  }
  await walk(modules,0)
  for(const [path,s] of links){
    const real=realpathSync(path)
    check(real.startsWith(modules+sep),'ESCAPE')
    check(lstatSync(real).isDirectory(),'LINK_FILE')
    check(stable(s,lstatSync(path)),'CHANGED')
  }
  check(count>0&&size>0,'EMPTY')
}

export async function assemblePackages(root,signal){
  let code='SCOPE'
  try{
    abort(signal)
    check(typeof root==='string'&&isAbsolute(root)&&resolve(root)===root&&root!==sep&&!/[\0-\x1f\\]/.test(root))
    const parent=directory(root)
    check((parent.mode&0o777)===0o700&&sorted(root)==='assembly,tarballs')
    const cwd=join(root,'assembly'),tar=join(root,'tarballs'),assembly=directory(cwd),cache=directory(tar)
    check(sorted(cwd)==='package.json,pnpm-lock.yaml')
    const pkg=join(cwd,'package.json'),lock=join(cwd,'pnpm-lock.yaml')
    const meta=await read(pkg,MB),yaml=await read(lock,12*MB)
    code='LOCK'
    const expected=await projection(meta,yaml)
    const pins=new Map()
    let total=0
    for(const file of readdirSync(tar)){
      abort(signal)
      check(tarName.test(file)&&expected.has(file),'INTEGRITY')
      const path=join(tar,file),st=lstatSync(path)
      check((total+=st.size)<=2048*MB,'LIMIT')
      check(hash(await read(path,128*MB),'sha512')+'.tgz'===file&&stable(st,lstatSync(path)),'INTEGRITY')
      pins.set(path,st)
    }
    check(pins.size>0,'INTEGRITY')
    code='SANDBOX'
    await runtime()
    const scratch=await mkdtemp(join(root,'pnpm-'))
    try{
      const failure=await install(root,cwd,scratch,signal)
      check(!failure,failure)
    }finally{
      check(same(parent,directory(root)),'CHANGED')
      await rm(scratch,{recursive:true,force:true})
    }
    abort(signal)
    code='CHANGED'
    check(sorted(root)==='assembly,tarballs'&&same(assembly,directory(cwd))&&stable(cache,directory(tar))&&
      sorted(cwd)==='node_modules,package.json,pnpm-lock.yaml'&&meta.equals(await read(pkg,MB))&&
      yaml.equals(await read(lock,12*MB)),'CHANGED')
    for(const [path,s] of pins)check(stable(s,lstatSync(path)),'CHANGED')
    code='OUTPUT'
    await output(join(cwd,'node_modules'),signal)
    abort(signal)
    return {ok:true}
  }catch(e){
    if(code==='OUTPUT'&&!(e instanceof Refusal)){
      const issue={ENAMETOOLONG:'NAME_LIMIT',ENOENT:'DANGLING',ELOOP:'LOOP',EACCES:'ACCESS',ENOTDIR:'NOT_DIR'}
      if(Object.hasOwn(issue,e?.code))return {ok:false,code:issue[e.code]}
    }
    return {ok:false,code:e instanceof Refusal?e.message:code}
  }
}
