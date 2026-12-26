// Host-only comparisons. No service, tool checkout or model receives these paths.
import {constants as C} from 'node:fs'
import {lstat,open,readdir,realpath} from 'node:fs/promises'
import {join} from 'node:path'
import {remoteOrigin,verifyRecordedGit} from './cloud-git.mjs'
import {validDocumentIndex,documentRoot,indexedDocument,proofVersion} from './doc-index.mjs'
import {gitBaseline} from './git-policy.mjs'
import {scan,compare} from './intake.mjs'
import {directory} from './lab-entry.mjs'
import {migrationProof,publicIndex,validInclude} from './project-proof.mjs'

const check=(ok,code='STALE')=>{if(!ok)throw Object.assign(Error(code),{code})}
const digest=/^[a-f0-9]{64}$/
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const policy=p=>({id:p.id,include:p.include,...(p.documentIndex?{
  documentIndex:{version:1,references:p.documentIndex.references}}:{})})

async function read(path,limit){
  const file=await open(path,C.O_RDONLY|C.O_NONBLOCK|C.O_NOFOLLOW)
  try{
    const s=await file.stat()
    check(s.isFile()&&s.size<=limit&&s.uid===process.getuid()&&s.nlink===1&&
      !(s.mode&0o077)&&await realpath(path)===path,'STORAGE')
    return JSON.parse(await file.readFile('utf8'))
  }finally{await file.close()}
}

// Index every historical version under its *own* scope. A new policy cannot
// authenticate a file written under a previous policy without this mapping.
async function history({dir,profile:p},next,proof){
  await directory(dir)
  check(p.id===next.id&&validInclude(p.include,p)&&validDocumentIndex(p))
  const names=new Set(await readdir(dir))
  const versions=new Set([...names].filter(n=>/^[a-f0-9]{64}\.json$/.test(n)))
  check(versions.has(p.version+'.json')&&(p.previous==null||
    digest.test(p.previous)&&versions.has(p.previous+'.json')),'HISTORY')
  check(versions.size+Number(!versions.has(proof.version+'.json'))<=12000,'LIMIT')
  const scopes={},skipped={}
  let diff
  for(const name of [...versions].sort()){
    const version=name.slice(0,64),key=version+'.scope.json'
    const scope=names.has(key)?await read(join(dir,key),65536):
      policy(version===proof.version?next:p)
    check(scope.id===p.id&&validInclude(scope.include,scope)&&validDocumentIndex(scope)&&
      Object.keys(scope).every(k=>['id','include','documentIndex'].includes(k)),'HISTORY')
    const row=await read(join(dir,name),8*1024*1024)
    const stored={...scope,documentIndex:row.documentIndex}
    check(validDocumentIndex(stored)&&same(policy(scope),policy(stored))&&
      row.skipped&&Object.keys(row.skipped).length===2&&
      ['linked','large'].every(k=>Number.isSafeInteger(row.skipped[k])&&row.skipped[k]>=0),'HISTORY')
    skipped[version]=row.skipped
    check(row.version===version&&Array.isArray(row.files)&&row.files.length<=12000&&
      row.files.every(f=>typeof f?.path==='string'&&typeof f.hash==='string'&&digest.test(f.hash)&&
        Object.keys(f).length===2&&(!documentRoot(scope,f.path)||indexedDocument(scope,f.path)))&&
      proofVersion(scope,row.files)===version,'HISTORY')
    if(version===p.version){
      check(same(policy(scope),policy(p)),'HISTORY')
      diff=Object.fromEntries(Object.entries(compare(row.files,proof.files)).map(([k,v])=>[k,v.length]))
    }
    if(version===proof.version)check(same(policy(scope),policy(next))&&same(row.files,proof.files)&&
      row.skipped?.linked===0&&row.skipped?.large===0,'HISTORY')
    scopes[version]=policy(scope)
  }
  const scopePath=proof.version+'.scope.json'
  if(names.has(scopePath)&&!versions.has(proof.version+'.json')){
    const reserved=await read(join(dir,scopePath),65536)
    check(validDocumentIndex(reserved)&&same(policy(reserved),policy(next))&&
      Object.keys(reserved).every(k=>['id','include','documentIndex'].includes(k)),'HISTORY')
  }
  scopes[proof.version]=policy(next)
  skipped[proof.version]=proof.skipped
  return {scopes,diff,skipped}
}

export async function inspectMigration({next,pin,stores,preserveScope=false}){
  check(validInclude(next.include,next)&&validDocumentIndex(next),'INPUT')
  if(next.include.includes('config'))check(await publicIndex(next.root),'SCOPE')
  const git=await gitBaseline(next.root)
  check(pin.full===await remoteOrigin(next.root),'CLOUD_ORIGIN')
  const prior=stores[0].profile
  let sourceGit=null
  if(prior.root!==next.root&&await lstat(prior.root).catch(e=>{
    if(e.code!=='ENOENT')throw e
  })){
    check(await directory(prior.root,false)===prior.identity,'OLD_IDENTITY')
    sourceGit=await gitBaseline(prior.root)
    check(sourceGit.identity===pin.git&&pin.full===await remoteOrigin(prior.root),'CLOUD_ORIGIN')
  }
  let before
  const imports=new Set()
  if(preserveScope){
    // Compare the same live tree under both policies. A historic source deletion
    // is not a permission to silently drop a file that is still present.
    check(prior.root===next.root&&prior.identity===next.identity&&
      prior.include.every(name=>next.include.includes(name)),'SCOPE_LOSS')
    before=next.documentIndex?await migrationProof(prior,next,imports):await scan(prior)
    if(imports.size){
      next={...next,include:[...new Set([...next.include,...imports])].sort()}
      check(validInclude(next.include,next),'LIMIT')
    }
  }
  // A raw replacement list may retain an existing grant but cannot add one.
  const additions=next.include.filter(n=>n.includes('/')&&!prior.include.includes(n))
  check(additions.every(path=>imports.has(path)),'SCOPE')
  const proof=await scan(next)
  check(!proof.skipped.linked&&!proof.skipped.large,'INCOMPLETE')
  const paths=new Set(proof.files.map(f=>f.path))
  check(additions.every(path=>paths.has(path)),'INCOMPLETE')
  if(preserveScope){
    const hashes=new Map(proof.files.map(f=>[f.path,f.hash]))
    check(!before.skipped.linked&&!before.skipped.large&&
      before.files.every(f=>hashes.get(f.path)===f.hash),'SCOPE_LOSS')
  }
  check(next.documentIndex?.references.every(f=>indexedDocument(next,f)&&paths.has(f))??true,'INCOMPLETE')
  const archives=[]
  for(const store of stores)archives.push(await history(store,next,proof))
  check(same(git,await gitBaseline(next.root))&&pin.full===await remoteOrigin(next.root))
  return {git,proof,archives,sourceGit,...(additions.length?{imageGrants:next.include}:{})}
}

export async function verifyMigration({next,pin,git},options){
  check(sameGit(git,await gitBaseline(next.root)))
  const recorded=await verifyRecordedGit(next,git,pin,options)
  check(recorded.verified===true&&sameGit(git,await gitBaseline(next.root)))
  return true
}

function sameGit(a,b){
  return a.identity===b.identity&&a.head===b.head&&a.state===b.state
}
