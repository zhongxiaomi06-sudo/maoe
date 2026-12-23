// Locate the invoking module, not cwd. DSH runs from a private workspace.
import {constants as C} from 'node:fs'
import {lstat,open,readdir,realpath} from 'node:fs/promises'
import {basename,dirname,join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'

const check=ok=>{if(!ok)throw Object.assign(Error('SCOPE'),{code:'SCOPE'})}
const stat=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})

export async function directory(path,privateOnly=true){
  const s=await lstat(path)
  check(s.isDirectory()&&await realpath(path)===path)
  if(privateOnly)check(s.uid===process.getuid()&&!(s.mode&0o077))
  return s.dev+'-'+s.ino
}

export async function registration(file,maxBytes=65536){
  check(Number.isSafeInteger(maxBytes)&&maxBytes>=1&&maxBytes<=98304)
  const f=await open(file,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const s=await f.stat()
    check(s.isFile()&&s.nlink===1&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size<=maxBytes)
    return JSON.parse(await f.readFile('utf8'))
  }finally{await f.close()}
}

export async function labEntry(entry,mode){
  const tool=resolve(fileURLToPath(new URL('..',entry)))
  const env=process.env
  const runtime=dirname(env.HOME||'.')
  const controlled=basename(dirname(runtime))==='.maoe-labs'&&
    basename(dirname(dirname(tool)))!=='.maoe-labs'&&['launch','host','order','intake'].includes(mode)
  const folder=controlled?runtime:dirname(tool),parent=dirname(folder),file=join(folder,'binding.json')
  const marker=await stat(file)
  const staging=basename(dirname(parent))==='.maoe-labs'&&basename(parent).startsWith('.new-')
  if(!marker&&!staging&&basename(parent)!=='.maoe-labs'){
    check(!['MAOE_LAB_ID','MAOE_LAB_PORT','MAOE_LAB_MODELS'].some(key=>Object.hasOwn(env,key)))
    check(basename(dirname(dirname(env.HOME||'.')))!=='.maoe-labs')
    return null
  }
  const id=basename(folder),home=join(folder,'home'),base=join(home,'.maoe-independent')
  check(mode!=='replay'&&(controlled||basename(tool)==='tool')&&await realpath(tool)===tool)
  if(controlled&&mode==='intake')check(env.MAOE_LAB_MODELS==='0'&&!Object.hasOwn(env,'MAOE_LINKED'))
  else if(controlled)check(env.MAOE_LAB_MODELS==='0'?!env.MAOE_LINKED:env.MAOE_LINKED==='1')
  else check(!env.MAOE_LINKED)
  check(/^[a-z][a-z0-9_-]{1,60}$/.test(id)&&id!=='maoe'&&env.MAOE_LAB_ID===id&&env.HOME===home)
  check(/^2\d{4}$/.test(env.MAOE_LAB_PORT)&&[undefined,'0','1'].includes(env.MAOE_LAB_MODELS))
  check(!Object.hasOwn(env,'DSH_HOME')||env.DSH_HOME===join(base,'profile'))
  check(!Object.hasOwn(env,'MAOE_DELIVERY_DIR')||env.MAOE_DELIVERY_DIR===join(base,'records'))
  await Promise.all([directory(folder),directory(home)])
  // The controller imports a single registration before writing the binding
  // and atomically moving the new lab out of its temporary directory.
  if(staging){
    check(mode==='import'&&!marker&&!await stat(base)&&env.MAOE_LAB_MODELS!=='1')
    return {id,staging:true}
  }
  check(marker?.isFile()&&mode!=='import')
  const binding=await registration(file)
  if(controlled){
    check(binding.controller===tool)
    if(env.MAOE_LINKED==='1')check((await (await import('./account-link.mjs')).accountContext()).linked)
  }
  check(binding?.id===id&&binding.port===Number(env.MAOE_LAB_PORT))
  const store=join(base,'intake'),projects=join(store,'projects'),project=join(projects,id)
  await Promise.all([base,store,projects,project].map(path=>directory(path)))
  const names=await readdir(projects)
  check(names.length===1&&names[0]===id)
  const p=await registration(join(project,'project.json'))
  check(p.id===id&&p.parked===false&&p.identity===binding.identity&&
    Array.isArray(p.references)&&p.references.length===0&&p.identity===await directory(p.root,false))
  return {id,staging:false}
}
