// Local project registry. The browser never supplies a path, shell action or grant.
import {createHash, randomUUID} from 'node:crypto'
import {constants as C} from 'node:fs'
import {lstat, mkdir, open, opendir, readdir, realpath, rename, unlink, writeFile} from 'node:fs/promises'
import {basename, dirname, isAbsolute, join, resolve, sep} from 'node:path'
import {homedir} from 'node:os'
import {fileURLToPath} from 'node:url'
import {ensureProjectGit,gitBaseline} from './git-policy.mjs'
import {feedbackReceipt} from './feedback-receipt.mjs'
import {lockStore,namedLock,withProjectLock} from './project-lock.mjs'

export const defaultStore=()=>join(homedir(),'.maoe-independent','intake')
const sha=s=>createHash('sha256').update(s).digest('hex')
const check=(ok,code='INPUT')=>{if(!ok)throw Object.assign(Error(code),{code})}
const idOK=id=>typeof id==='string'&&/^[a-z][a-z0-9_-]{1,60}$/.test(id)
const field=(s,n)=>typeof s==='string'&&s.length<=n&&s.trim()&&!/[\x00-\x1f]/.test(s)
const overlap=(a,b)=>a===b||a.startsWith(b+sep)||b.startsWith(a+sep)
const exists=async p=>lstat(p).catch(e=>{if(e.code!=='ENOENT')throw e})
const json=x=>JSON.stringify(x,null,2)+'\n'
const opts={flag:'wx',mode:0o600}
const hashOK=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s)
const sensitive=/(?:^|[-_.])(?:auth|passwords?|tokens?|creds?|credentials?|secrets?|private|secrets?key|api[-_]?key|cookies?|certs?|config|[a-z]+lock)(?:[-_.]|$)/i
const excluded=/^(?:node_modules|vendor|cache|coverage|target|out|output|generated|build|dist|tmp|venv|__pycache__|logs?|evidence|reports?|fixtures|archives?|backups?|data|uploads?|local|cache|runtime|third_party)$/i
const segment=s=>s!==''&&!s.startsWith('.')&&!/[\\/\x00-\x1f]/.test(s)&&!excluded.test(s)&&!sensitive.test(s)
const source=s=>/\.(?:[cm]?[jt]sx?|py|rs|sh|css|scss|less|html|vue|svelte|go|swift)$/i.test(s)||
  /^(?:AGENTS\.md|DESIGN\.md|README\.md|pyproject\.toml|Cargo\.toml|package\.json)$/.test(s)
async function privateDir(path,create=false) {
  if(create){
    const parent=dirname(path)
    if(!await exists(parent))await mkdir(parent,{recursive:true,mode:0o700})
    check(await realpath(parent)===parent,'STORAGE')
    await mkdir(path,{mode:0o700,recursive:true})
  }
  const info=await lstat(path)
  check(info.isDirectory()&&info.uid===process.getuid()&&!(info.mode&0o077)&&await realpath(path)===path,'STORAGE')
}
async function read(path,limit=8*1024*1024) {
  const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const s=await f.stat()
    check(s.isFile()&&s.uid===process.getuid()&&s.nlink===1&&!(s.mode&0o077)&&s.size<=limit&&
      await realpath(path)===path,'STORAGE')
    return JSON.parse(await f.readFile('utf8'))
  }finally{await f.close()}
}
async function replace(path,bytes){
  const tmp=join(dirname(path),'.tmp-'+randomUUID())
  await writeFile(tmp,bytes,opts)
  try{await rename(tmp,path)}finally{await unlink(tmp).catch(()=>{})}
}
async function lock(dir,name,fn){
  const release=await namedLock(dir,name)
  try{return await fn()}finally{await release()}
}
async function projectDirectory(root){
  check(isAbsolute(root)&&resolve(root)===root&&root!==sep&&root!==homedir()&&!homedir().startsWith(root+sep),'SCOPE')
  const st=await lstat(root)
  check(st.isDirectory()&&await realpath(root)===root,'SCOPE')
  return [st.dev,st.ino].join('-')
}

// Only explicitly selected source directories are indexed. No dependency installation,
// file content copies, Git hooks or project-owned scripts run during intake.
export async function scan(profile){
  const {root,include,identity}=profile
  check(await projectDirectory(root)===identity,'CHANGED')
  const files=[],skipped={linked:0,large:0}
  let total=0,visited=0
  async function walk(rel,depth){
    check(++visited<=35000&&depth<=20,'LIMIT')
    const path=join(root,rel)
    const st=await exists(path)
    if(!st)return
    if(st.isSymbolicLink()){skipped.linked++;return}
    check(await realpath(path)===path,'SCOPE')
    if(st.isDirectory()){
      for(const name of (await readdir(path)).sort()){
        if(segment(name))await walk(join(rel,name),depth+1)
      }
    }else if(st.isFile()&&source(basename(rel))){
      if(st.nlink!==1){skipped.linked++;return}
      if(st.size>2048*1024){skipped.large++;return}
      total+=st.size
      check(files.length<12000&&total<=128*1024*1024,'LIMIT')
      const f=await open(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
      try{
        const same=s=>s.dev===st.dev&&s.ino===st.ino&&s.nlink===1&&s.size===st.size&&s.ctimeMs===st.ctimeMs
        check(same(await f.stat())&&await realpath(path)===path,'CHANGED')
        const hash=sha(await f.readFile())
        check(same(await f.stat()),'CHANGED')
        files.push({path:rel,hash})
      }finally{await f.close()}
    }
  }
  for(const name of include)await walk(name,0)
  // A genuinely new project may reserve its first source path. A mistyped
  // include in a populated workspace must not create a cloud repository.
  if(!files.length){
    check((await readdir(root)).every(name=>name==='.git'),'EMPTY')
  }
  check(await projectDirectory(root)===identity,'CHANGED')
  const version=sha(JSON.stringify({id:profile.id,include,files}))
  return {version,files,skipped}
}

export function compare(before,after){
  const a=new Map(before.map(f=>[f.path,f.hash])),b=new Map(after.map(f=>[f.path,f.hash]))
  return {
    added:[...b.keys()].filter(p=>!a.has(p)),
    removed:[...a.keys()].filter(p=>!b.has(p)),
    changed:[...a.keys()].filter(p=>b.has(p)&&a.get(p)!==b.get(p))
  }
}
const questions={
  targeting:'分错项目或任务范围',context:'混入其他项目上下文',models:'模型分工不合适',
  quality:'验收漏掉了实际问题',recovery:'中断后恢复不正确',cost:'重复执行或费用异常',
  tool:'项目工具或构建出错',speech:'语音或任务续取异常',experience:'产品体验需要调整'
}
const channel={project:'留在本项目',engine:'提交引擎待复核'}
const stages={build:'构建',functional:'功能',visual:'视觉',device:'真机',performance:'性能',review:'复核'}
const outcomes={passed:'报告通过',failed:'报告失败',blocked:'报告阻塞'}
const evidenceName=name=>typeof name==='string'&&/^[a-zA-Z0-9_-]{1,64}\.(?:json|md|txt|png|jpg|pdf)$/.test(name)
async function evidenceHash(dir,name){
  check(evidenceName(name),'SCOPE')
  await privateDir(dir)
  const file=await open(join(dir,name),C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    const info=await file.stat()
    check(info.isFile()&&info.uid===process.getuid()&&info.nlink===1&&info.size>0&&info.size<=16*1024*1024,'SCOPE')
    const hash=sha(await file.readFile())
    check((await file.stat()).ctimeMs===info.ctimeMs,'CHANGED')
    return hash
  }finally{await file.close()}
}
const exact=(obj,keys)=>obj&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k))

// Read the outbound projection only. Never open another project's issues, source
// files, models or tool checkout. A malformed record cannot hide other reports.
const referralName=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}\.json$/
async function referrals(project){
  const dir=join(project,'referrals')
  if(!await exists(dir))return []
  await privateDir(dir)
  const rows=[]
  let visited=0
  for await(const entry of await opendir(dir)){
    // Bound each independent mailbox, including entries with malformed names.
    if(++visited>4096)break
    if(!entry.isFile()||!referralName.test(entry.name))continue
    try{
      const row=await read(join(dir,entry.name),256)
      if(!exact(row,['key','topic','at'])||typeof row.key!=='string'||row.key+'.json'!==entry.name||
        typeof row.topic!=='string'||!Object.hasOwn(questions,row.topic)||typeof row.at!=='string'||
        !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(row.at)||new Date(row.at).toISOString()!==row.at)continue
      rows.push({key:row.key,topic:row.topic,at:row.at})
    }catch{continue}
  }
  return rows
}

async function registeredLab(labs,engineRoot,p){
  if(p.id==='maoe'||p.parked!==false||overlap(p.root,labs)||overlap(p.root,engineRoot))return null
  const folder=join(labs,p.id)
  if(!await exists(folder))return null
  await privateDir(folder)
  const binding=await read(join(folder,'binding.json'),65536)
  if(binding.id!==p.id||binding.identity!==p.identity||binding.controller!==engineRoot||
    !Number.isInteger(binding.port)||binding.port<20000||binding.port>29999||
    await projectDirectory(p.root)!==p.identity)return null
  const home=join(folder,'home'),data=join(home,'.maoe-independent')
  const intake=join(data,'intake'),projects=join(intake,'projects'),entry=join(projects,p.id)
  for(const dir of [home,data,intake,projects,entry])await privateDir(dir)
  for await(const member of await opendir(projects))if(member.name!==p.id)return null
  const local=await read(join(entry,'project.json'),65536)
  // A code version may advance independently. The registered directory, identity
  // and allowed source areas must still match the controller's registration.
  if(local.id!==p.id||local.parked!==false||local.root!==p.root||local.identity!==p.identity||
    !hashOK(local.version)||!Array.isArray(local.references)||local.references.length||
    !Array.isArray(p.include)||JSON.stringify(local.include)!==JSON.stringify(p.include))return null
  return {entry,base:binding.base,version:local.version,port:binding.port}
}

function brief(p){
  const refs=p.references.map(x=>'- '+x).join('\n')
  return ['# '+p.name+' · 独立窗口交接','', '## 可复制到新窗口','',
    '本窗口只处理「'+p.name+'」。先读这份交接，确认项目和当前版本，等我给出本轮具体目标再开发。不要主动执行历史任务、切换其他项目或把资料发到模型和平台。'+
      (p.id==='maoe'?'单独复核去标识的问题类别，从最小样例开始。':'遇到调度问题先独立记录，禁止在业务窗口修改共享引擎。'),
    '', '## 本轮接入','', '- 项目标识 '+p.id, '- 主目录 '+p.root, '- 来源 '+p.origin,
    '- 登记仅建立独立 Git 和来源索引，不暂存或提交，也不授予业务修改权限。实测情况见本版本关联的功能记录。',
    '- 接入关注点 '+p.focus,'- 适用规则 '+p.rules,
    '- 本次窗口读取同目录 project.json 的 version 和 parked。停用、主目录不符或版本过期时先核对，勿沿用旧授权。',
    '- 只读核对命令（主仓根目录） `'+(process.env.MAOE_LAB_ID===p.id?'python3 -B tools/lab.py check ':'node tools/intake.mjs check ')+p.id+'`。',
    ...(process.env.MAOE_LAB_ID===p.id?['- 工具代码只在本项目的 ~/.maoe-labs/'+p.id+'/tool 改动。通用改进与业务代码分别提交，主窗口审核。']:[]),
    '- 索引切面 '+p.include.join('、'),'','## 只读参考，未复制或并入当前项目','',refs||'无附加目录。',
    '', '## 下一次迭代','',
    '1. 先核对主目录内的项目规则与最新状态。清单只记录选定代码和入口文档的相对路径及内容摘要，不含源码、依赖或素材备份。若任务涉及图像、字体或音频，另行冻结并核对这些资产。',
    '2. 收到具体开发指令后，用独立工作树或本项目专用副本保留原目录层级及未提交改动。不要覆盖原件。按任务另存版本、变更差异、测试命令、实测证据、未测项与回退办法。不能用此处的接入检查替代业务验收。',
    '3. 反馈先写实际操作、预期与现象。涉及引擎时只转交分类和匿名编号，在独立的 MAOE 窗口复现、评估改动并跨项目回归。未核实的反馈不自动改变任何规则。',
    '4. 按独立 MAOE 的 docs/项目接入与隔离.md 核对变更和实测证据。此目录中的 versions 保存路径清单，runs 保存版本差异及测试索引，evidence 只放对应版本的实测材料，issues 保留本项目的私有反馈。',''].join('\n')
}

export function createIntake(base=defaultStore(),engineRoot=resolve(fileURLToPath(new URL('..',import.meta.url))),cloud){
  const container=join(base,'projects')
  const exclusive=(p,work)=>withProjectLock(lockStore(base),p.identity,work)
  async function init(){
    await privateDir(base,true)
    await privateDir(container,true)
  }
  async function profile(id,allowParked=false){
    check(idOK(id))
    const path=join(container,id)
    await privateDir(path)
    const p=await read(join(path,'project.json'))
    check(p.id===id&&idOK(p.id)&&typeof p.root==='string'&&hashOK(p.version),'STORAGE')
    check(id!=='maoe'||p.root===engineRoot,'SCOPE')
    if(!allowParked)check(!p.parked,'PARKED')
    return p
  }
  async function configs(tolerate=false){
    const result=[]
    for(const id of (await readdir(container)).sort().filter(idOK)){
      try{result.push(await profile(id,true))}
      catch(e){
        if(!tolerate)throw e
        result.push({id,unavailable:true})
      }
    }
    return result
  }
  async function projectGit(p,initialize){
    check((p.id==='maoe')===(p.root===engineRoot)&&!overlap(p.root,base),'SCOPE')
    check(await projectDirectory(p.root)===p.identity,'CHANGED')
    const result=await ensureProjectGit(p.root,{initialize})
    check(await projectDirectory(p.root)===p.identity,'CHANGED')
    if(initialize&&cloud)result.cloud=await cloud({...p,parked:false},result)
    check(await projectDirectory(p.root)===p.identity,'CHANGED')
    return result
  }
  // Single-record migration only. Neither browse nor inspection calls init().
  async function git(id,{initialize=false}={}){
    check(idOK(id)&&typeof initialize==='boolean')
    await privateDir(base)
    await privateDir(container)
    const inspect=async()=>{
      const p=await profile(id)
      return initialize?exclusive(p,()=>projectGit(p,true)):projectGit(p,false)
    }
    return initialize?lock(base,id,inspect):inspect()
  }
  async function register(input){
    check(input&&idOK(input.id)&&Array.isArray(input.include)&&input.include.length>0&&input.include.length<=48&&
      input.include.every(x=>field(x,100)&&segment(x))&&new Set(input.include).size===input.include.length)
    for(const k of ['name','group','origin','rules','focus'])check(field(input[k],k==='rules'?600:160))
    check(field(input.root,1500)&&Array.isArray(input.references)&&input.references.length<=8&&
      input.references.every(x=>field(x,1500)))
    const {name,group,origin,rules,focus,id,root,references}=input
    check((id==='maoe')===(root===engineRoot),'SCOPE')
    const p={id,name,group,origin,rules,focus,root,references,include:[...input.include].sort(),identity:await projectDirectory(root)}
    check(!overlap(root,base),'SCOPE')
    await init()
    return lock(base,'registry',async()=>{
      let existing
      for(const x of await configs()){
        if(x.id===id){
          check(Object.keys(p).every(k=>JSON.stringify(p[k])===JSON.stringify(x[k])),'CONFLICT')
          existing=x
          continue
        }
        check(!overlap(x.root,root)&&x.identity!==p.identity,'CONFLICT')
      }
      if(existing){
        if(!existing.parked)await exclusive(existing,()=>projectGit(existing,true))
        return {id,version:existing.version,existing:true,parked:existing.parked}
      }
      return exclusive(p,async()=>{
        const v=await scan(p)
        await projectGit(p,true)
        const tmp=join(container,'.new-'+randomUUID())
        await privateDir(tmp,true)
        for(const name of ['versions','issues','runs','evidence'])await privateDir(join(tmp,name),true)
        await writeFile(join(tmp,'versions',v.version+'.json'),json(v),opts)
        const saved={...p,version:v.version,previous:null,parked:false,checked:new Date().toISOString()}
        await writeFile(join(tmp,'project.json'),json(saved),opts)
        await writeFile(join(tmp,'接手.md'),brief(saved),opts)
        await rename(tmp,join(container,id))
        return {id,version:v.version,count:v.files.length}
      })
    })
  }
  async function snapshot(p){
    const path=join(container,p.id,'versions')
    await privateDir(path)
    const v=await read(join(path,p.version+'.json'))
    check(v.version===p.version&&sha(JSON.stringify({id:p.id,include:p.include,files:v.files}))===p.version,'STALE')
    return v
  }
  async function update(id,mode){
    check(idOK(id)&&['check','save','park','restore','handoff'].includes(mode))
    // A read-only comparison must not leave a file at a legacy mkdir lock
    // path. Published snapshots are immutable and the profile is replaced
    // atomically. Discard the comparison if the registration changed.
    if(mode==='check'){
      await privateDir(base)
      await privateDir(container)
      const p=await profile(id)
      const old=await snapshot(p),v=await scan(p)
      check(json(await profile(id))===json(p),'STALE')
      return {id,changed:v.version!==p.version,count:v.files.length,version:v.version,diff:compare(old.files,v.files)}
    }
    await init()
    return lock(base,id,async()=>{
      const p=await profile(id,mode==='restore'||mode==='park')
      return exclusive(p,async()=>{
        const path=join(container,id)
        if(mode==='handoff'){
          await privateDir(join(path,'evidence'),true)
          await replace(join(path,'接手.md'),brief(p))
          return {id}
        }
        if(mode==='park'||mode==='restore'){
          if(mode==='restore')await projectGit(p,true)
          await replace(join(path,'project.json'),json({...p,parked:mode==='park'}))
          return {id,parked:mode==='park'}
        }
        const old=await snapshot(p)
        const v=await scan(p)
        const diff=compare(old.files,v.files)
        const changed=v.version!==p.version
        if(changed){
          const file=join(path,'versions',v.version+'.json')
          if(await exists(file))await snapshot({...p,version:v.version})
          else await writeFile(file,json(v),opts)
          const next={...p,version:v.version,previous:p.version,checked:new Date().toISOString()}
          const event={from:p.version,to:v.version,checked:next.checked,diff}
          await privateDir(join(path,'runs'))
          await writeFile(join(path,'runs',randomUUID()+'.json'),json(event),opts)
          await replace(join(path,'project.json'),json(next))
        }
        return {id,changed,count:v.files.length,version:v.version,diff}
      })
    })
  }
  async function reports(id){
    const path=join(container,id,'issues')
    await privateDir(path)
    const result=[]
    for(const name of (await readdir(path)).filter(s=>/^[a-f0-9-]{36}\.json$/.test(s))){
      const row=await read(join(path,name))
      check(row.key+'.json'===name&&row.id===id&&hashOK(row.version)&&Object.hasOwn(questions,row.topic)&&Object.hasOwn(channel,row.to),'STORAGE')
      result.push(row)
    }
    return result.sort((a,b)=>b.at.localeCompare(a.at))
  }
  // Only the local CLI can attach an existing artifact. No test is started here.
  async function record(id,version,stage,result,file){
    check(idOK(id)&&hashOK(version)&&Object.hasOwn(stages,stage)&&Object.hasOwn(outcomes,result)&&evidenceName(file))
    await init()
    return lock(base,id,async()=>{
      const p=await profile(id)
      return exclusive(p,async()=>{
        const baseline=sha(json(await gitBaseline(p.root)))
        check(p.version===version&&(await scan(p)).version===version,'STALE')
        const path=join(container,id),key=randomUUID()
        const digest=await evidenceHash(join(path,'evidence'),file)
        await privateDir(join(path,'runs'))
        check(sha(json(await gitBaseline(p.root)))===baseline,'STALE')
        const row={key,id,version,stage,result,file,digest,baseline,at:new Date().toISOString()}
        await writeFile(join(path,'runs','test-'+key+'.json'),json(row),opts)
        return {key,id,version,stage,result}
      })
    })
  }
  async function tests(p){
    const path=join(container,p.id,'runs')
    await privateDir(path)
    const names=(await readdir(path)).filter(s=>/^test-[a-f0-9-]{36}\.json$/.test(s))
    const baseline=names.length&&await gitBaseline(p.root).then(x=>sha(json(x)),()=>null)
    const results=[]
    for(const name of names){
      const row=await read(join(path,name))
      check(row.id===p.id&&name==='test-'+row.key+'.json'&&hashOK(row.version)&&hashOK(row.digest)&&
        Object.hasOwn(stages,row.stage)&&Object.hasOwn(outcomes,row.result)&&evidenceName(row.file),'STORAGE')
      const valid=await evidenceHash(join(container,p.id,'evidence'),row.file).then(d=>d===row.digest,()=>false)
      const git=!row.baseline?'unknown':baseline===row.baseline?'current':'changed'
      results.push({version:row.version,at:row.at,stage:stages[row.stage],result:outcomes[row.result],valid,git})
    }
    return results.sort((a,b)=>b.at.localeCompare(a.at))
  }
  async function engineInbox(p,privateBinding=false){
    const inbox=[]
    if(p.id==='maoe'&&!Object.hasOwn(process.env,'MAOE_LAB_ID')&&
       await projectDirectory(engineRoot).catch(()=>null)===p.identity){
      // A nonstandard/test store must never fall back to the user's home.
      const home=dirname(dirname(base)),labs=join(home,'.maoe-labs')
      const withLabs=base===join(home,'.maoe-independent','intake')&&
        await privateDir(labs).then(()=>true,()=>false)
      const seen=new Map(),conflict=new Set()
      const append=(rows,source)=>{
        for(const row of rows){
          const existing=seen.get(row.key)
          if(existing){
            if(source!=='component'&&(source!==existing.source||existing.topic!==row.topic||existing.at!==row.at))
              conflict.add(row.key)
          }else seen.set(row.key,{...row,source})
        }
      }
      for(const x of await configs(true)){
        if(x.parked||x.unavailable)continue
        if(await projectDirectory(x.root).catch(()=>null)!==x.identity)continue
        const source=sha(json([x.id,x.identity,x.include]))
        append(await referrals(join(container,x.id)).catch(()=>[]),source)
        if(withLabs){
          const lab=await registeredLab(labs,engineRoot,x).catch(()=>null)
          if(lab)append(await referrals(lab.entry).catch(()=>[]),source)
        }
      }
      // Older component registrations use a different category field. Only
      // import their public metadata, and prefer the original referral on ties.
      if(base===join(home,'.maoe-independent','intake')){
        const box=join(home,'.maoe-independent','component-intake')
        if(await privateDir(box).then(()=>true,()=>false)){
          let n=0
          for await(const entry of await opendir(box)){
            if(++n>4096)break
            if(!entry.isFile()||!referralName.test(entry.name))continue
            try{
              const path=join(box,entry.name),r=await read(path,4096)
              if(r.id!==entry.name.slice(0,-5)||r.status!=='recorded'||typeof r.category!=='string'||
                !Object.hasOwn(questions,r.category))continue
              append([{key:r.id,topic:r.category,at:(await lstat(path)).mtime.toISOString()}],'component')
            }catch{continue}
          }
        }
      }
      for(const {source,...row} of seen.values())
        if(!conflict.has(row.key))inbox.push(privateBinding?{...row,source}:row)
      inbox.sort((a,b)=>b.at.localeCompare(a.at))
    }
    return inbox
  }

  // Resolve only host-created identifiers. A referral cannot authorize the
  // originating project to issue an engine order or expose its private report.
  async function feedback(id,key){
    check(idOK(id)&&typeof key==='string'&&referralName.test(key+'.json'),'FEEDBACK')
    const p=await profile(id)
    if(id==='maoe'){
      const row=(await engineInbox(p,true)).find(r=>r.key===key)
      if(row)return {...row,to:'engine'}
    }
    const dir=join(container,id,'issues')
    const row=await privateDir(dir).then(()=>read(join(dir,key+'.json'),8192)).catch(()=>null)
    check(row?.key===key&&row.id===id&&row.to==='project'&&typeof row.topic==='string'&&
      Object.hasOwn(questions,row.topic)&&row.version===p.version,'FEEDBACK')
    return {key,topic:row.topic,to:'project',version:row.version}
  }
  async function request(body){
    check(body&&typeof body==='object'&&!Array.isArray(body))
    await init()
    if(body.action==='catalog'){
      check(exact(body,['action']))
      const all=await configs(true)
      const projects=all.filter(p=>!p.parked&&!p.unavailable).map(({id,name,group,origin})=>({id,name,group,origin}))
      const unavailable=all.filter(p=>p.unavailable).length
      return unavailable?{projects,unavailable}:{projects}
    }
    const {id,action}=body
    check(idOK(id))
    if(action==='report'){
      check(exact(body,['id','action','version','topic','to','note'])&&typeof body.topic==='string'&&Object.hasOwn(questions,body.topic)&&
        typeof body.to==='string'&&Object.hasOwn(channel,body.to)&&field(body.note,360))
      check(!/(?:\/Users\/|https?:\/\/|BEGIN.{0,25}PRIVATE|(?:key|passw|token|secret|sign|凭证|密钥|密码|cookie|bearer)|[A-Za-z0-9_=-]{30,})/i.test(body.note),'SENSITIVE')
      return lock(base,id,async()=>{
        const p=await profile(id)
        check(body.version===p.version&&(await scan(p)).version===p.version,'STALE')
        const row={id,version:p.version,topic:body.topic,to:body.to,note:body.note,key:randomUUID(),at:new Date().toISOString()}
        const where=join(container,id,'issues')
        await privateDir(where)
        const local=join(where,row.key+'.json')
        await writeFile(local,json(row),opts)
        if(row.to==='engine'){
          try{
            const outbound=join(container,id,'referrals')
            await privateDir(outbound,true)
            await replace(join(outbound,row.key+'.json'),json({key:row.key,topic:row.topic,at:row.at}))
          }catch(e){await unlink(local);throw e}
        }
        return {key:row.key}
      })
    }
    check(action==='open'&&exact(body,['action','id']))
    const p=await profile(id),v=await snapshot(p)
    const privateInbox=await engineInbox(p,true)
    const inbox=privateInbox.map(({source,...row})=>row)
    const receipts={}
    const local=lockStore(base)
    async function lookup(row,engine){
      try{
        const source=engine?(row.source??sha(json([p.id,p.identity,p.include]))):undefined
        const receipt=await feedbackReceipt(engine?local:dirname(base),row.key,engine?'maoe':id,source)
        if(receipt){
          // An originating window receives counts and status only, not the
          // approval used to execute a controller order.
          if(engine&&id!=='maoe')delete receipt.approval
          receipts[row.key]=receipt
        }
      }catch{receipts[row.key]={status:'unavailable'}}
    }
    for(const row of privateInbox)await lookup(row,true)
    const current=await scan(p).then(v=>v.version,()=>null)
    const ready=current===p.version
    let tool
    const host=dirname(dirname(base)),labs=join(host,'.maoe-labs')
    if(id!=='maoe'&&process.env.MAOE_LAB_ID===id){
      tool={mode:'local'}
    }else if(id!=='maoe'&&!Object.hasOwn(process.env,'MAOE_LAB_ID')&&
        base===join(host,'.maoe-independent','intake')){
      tool={mode:'none'}
      try{
        if(await exists(join(labs,id))){
          await privateDir(labs)
          const lab=await registeredLab(labs,engineRoot,p)
          tool=lab&&/^[0-9a-f]{40}$/.test(lab.base)
            ?{mode:'bound',base:lab.base,aligned:lab.version===current}
            :{mode:'unknown'}
          if(tool.mode==='bound'){
            const links=join(host,'.maoe-independent','accounts')
            if(await exists(links)){
              await privateDir(links)
              const file=join(links,id+'.json')
              if(await exists(file)){
                const link=await read(file,65536)
                if(link.id===id&&link.port===lab.port&&link.identity===p.identity&&
                  link.controller===engineRoot)tool.linked=true
              }
            }
          }
        }
      }catch{tool={mode:'unknown'}}
    }
    const issues=(await reports(id)).map(({key,at,topic,note,to,version})=>({key,at,topic,note,to,version}))
    for(const row of issues){
      if(row.to==='engine'||id==='maoe'||process.env.MAOE_LAB_ID===id)await lookup(row,row.to==='engine')
    }
    const {name,group,origin,rules,focus,version,previous,checked}=p
    return {id,name,group,origin,rules,focus,version,previous,checked,ready,...(tool?{tool}:{}),changed:!!current&&!ready,count:v.files.length,skipped:v.skipped,tests:await tests(p),
      areas:[...new Set(v.files.map(f=>f.path.split('/')[0]))],issues,inbox,receipts,questions,channel,
      prompt:ready?'请先只读打开 '+join(container,id,'接手.md')+'，核对「'+name+'」当前目录、结构版本 '+version.slice(0,12)+' 和规则。版本变化先说明。本窗口仅限这个项目，不执行旧任务，不外发，不开始开发。等我提出本轮目标。':''}
  }
  return {register,update,request,record,git,feedback}
}
