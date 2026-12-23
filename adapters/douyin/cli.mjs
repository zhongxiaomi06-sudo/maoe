// Resolve without importing the CLI, running npm, or trusting PATH/NODE_PATH.
import fs from 'node:fs/promises'
import {constants as C} from 'node:fs'
import {dirname,isAbsolute,join,resolve} from 'node:path'
import {userInfo} from 'node:os'

const command='interest-card-cli', pkg='@open-dy/'+command
const main='dist/bin/interest-card-cli.js', brew='/opt/homebrew'
const denied=()=>Object.assign(Error('CLI_UNAVAILABLE'),{code:'CLI_UNAVAILABLE'})
const check=ok=>{if(!ok)throw denied()}
const trusted=s=>s.uid===0||s.uid===process.getuid()
const regular=(s,exec)=>s.isFile()&&s.nlink===1&&trusted(s)&&!(s.mode&0o6022)&&(!exec||(s.mode&0o111))

async function directory(path){
  const s=await fs.lstat(path)
  // On macOS these two Homebrew directories can be writable by admin (gid 80).
  const admin=process.platform==='darwin'&&s.gid===80&&[brew+'/bin',brew+'/lib'].includes(path)
  check(s.isDirectory()&&trusted(s)&&!(s.mode&(admin?0o002:0o022))&&await fs.realpath(path)===path)
}
async function file(path,exec=false){
  const s=await fs.lstat(path)
  check(regular(s,exec)&&await fs.realpath(path)===path)
  if(exec)await fs.access(path,C.X_OK)
  return s
}
async function metadata(folder){
  const path=join(folder,'package.json')
  const s=await file(path)
  check(s.size>0&&s.size<=128*1024)
  const fd=await fs.open(path,C.O_RDONLY|C.O_NONBLOCK|C.O_NOFOLLOW)
  try{
    const stable=async()=>{
      const t=await fd.stat()
      check(regular(t,false)&&s.dev===t.dev&&s.ino===t.ino&&s.ctimeMs===t.ctimeMs&&s.size===t.size)
    }
    await stable()
    const bytes=Buffer.alloc(s.size+1)
    check((await fd.read(bytes)).bytesRead===s.size)
    await stable()
    const data=JSON.parse(bytes.subarray(0,s.size).toString('utf8'))
    check(typeof data?.name==='string'&&typeof data.version==='string'&&/^\d+\.\d+\.\d+(?:-[\w.-]+)?$/.test(data.version))
    return data
  }finally{await fd.close()}
}

// Only the simple exact, tilde and caret requirements of this distribution.
function compatible(version,requirement){
  check(typeof requirement==='string'&&/^[~^]?\d+\.\d+\.\d+$/.test(requirement))
  if(!/^[~^]/.test(requirement))return version===requirement
  if(!/^\d+\.\d+\.\d+$/.test(version))return false
  const [major,minor,patch]=version.split('.').map(Number)
  const [a,b,c]=requirement.slice(1).split('.').map(Number)
  if(major!==a)return false
  if(requirement[0]==='^'&&a>0&&minor>b)return true
  if(minor!==b)return false
  return requirement[0]==='^'&&a===0&&b===0 ? patch===c : patch>=c
}
async function entry(root,relative){
  check(typeof relative==='string')
  const parts=relative.replace(/^\.\//,'').split('/')
  check(parts.length<=12&&parts.every(n=>/^[\w-][\w.-]*$/.test(n)))
  for(const part of parts.slice(0,-1))await directory(root=join(root,part))
  await file(join(root,parts.at(-1)))
}

// Search only nested or hoisted node_modules *inside* the verified package.
// Plain siblings of the package scope are not Node dependency locations.
async function dependencies(root,manifest){
  const visited=new Set()
  async function visit(data,parents){
    check(parents.length<=16)
    const deps=data.dependencies??{}
    check(typeof deps==='object'&&!Array.isArray(deps)&&Object.keys(deps).length<=128)
    for(const [name,range] of Object.entries(deps)){
      check(/^(?:@[\w-]+\/)?[\w-][\w.-]*$/.test(name))
      let folder,ancestors
      for(const [i,parent] of parents.entries()){
        const modules=join(parent,'node_modules')
        try{
          await directory(modules)
          if(name.startsWith('@'))await directory(join(modules,dirname(name)))
          await directory(join(modules,name))
          folder=join(modules,name)
          ancestors=parents.slice(i)
          break
        }catch(e){if(e.code!=='ENOENT')throw e}
      }
      if(!folder)return false
      const child=await metadata(folder)
      check(child.name===name&&compatible(child.version,range))
      if(visited.has(folder))continue
      visited.add(folder)
      check(visited.size<=128)
      const exp=child.exports?.['.']??child.exports
      const runtime=typeof exp==='string'?exp:exp?.import??exp?.require??exp?.default
      await entry(folder,runtime??child.main??'index.js')
      if(exp?.require&&exp.require!==runtime)await entry(folder,exp.require)
      if(!await visit(child,[folder,...ancestors]))return false
    }
    return true
  }
  try{return await visit(manifest,[root])}
  catch(e){if(e.code==='ENOENT')return false;throw e}
}

async function target(link){
  const s=await fs.lstat(link)
  check(s.isSymbolicLink()&&trusted(s))
  return resolve(dirname(link),await fs.readlink(link))
}
async function installation(modules,launcher,version){
  const root=join(modules,pkg),script=join(root,main)
  await directory(modules)
  let path=await target(launcher)
  if(!version&&path===join(modules,'.bin',command)){
    await directory(dirname(path))
    path=await target(path)
  }
  check(path===script)
  for(const dir of [join(modules,'@open-dy'),root,join(root,'dist'),join(root,'dist/bin'),join(root,'dist/src')])
    await directory(dir)
  // The entry and the official import sites must resolve from the same
  // node_modules we checked, never a shadow copy closer to the source.
  for(const sub of ['dist','dist/bin','dist/src','dist/src/card']){
    const site=join(root,sub)
    try{
      await directory(site)
      await fs.lstat(join(site,'node_modules'))
      throw denied()
    }catch(e){if(e.code!=='ENOENT')throw e}
  }
  check(await fs.realpath(launcher)===script)
  await file(script,true)
  await file(join(root,'dist/src/cli.js'))
  const data=await metadata(root)
  check(data.name===pkg&&data.bin?.[command]===main&&data.dependencies?.qrcode&&
    data.dependencies['playwright-core']&&(!version||version===data.version))
  return {version:data.version,complete:await dependencies(root,data)}
}

export async function resolveCli(owner){
  try{
    check(typeof owner==='string'&&isAbsolute(owner)&&resolve(owner)===owner&&owner!=='/')
    const home=join(owner,'.maoe-independent'),primary=join(home,'bin',command)
    for(const dir of [owner,home,dirname(primary)])await directory(dir)
    if((await fs.lstat(primary)).isFile()){
      // Disposable hosts can provide a self-contained CLI fixture. The real
      // owner must use the verified installation, not an arbitrary wrapper.
      check(owner!==userInfo().homedir)
      await file(primary,true)
      return primary
    }
    const local=await installation(join(home,'card-cli-modules'),primary)
    if(local.complete)return primary
    const fallback=join(brew,'bin',command)
    for(const dir of ['/opt',brew,dirname(fallback),join(brew,'lib')])await directory(dir)
    const other=await installation(join(brew,'lib/node_modules'),fallback,local.version)
    check(other.complete)
    return fallback
  }catch{throw denied()}
}
