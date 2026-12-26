// Owner-only, exact historical comparison. Never create a replacement binding.
import {compare} from './intake.mjs'
import {indexCategory} from './project-proof.mjs'
import {insist} from './studio-delegate.mjs'
import {proofVersion} from './doc-index.mjs'

const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const count=paths=>{
  const result={}
  for(const path of paths){
    const category=indexCategory(path)
    result[category]=(result[category]??0)+1
  }
  return result
}

export async function classifyDrift(intake,p,prior,current,files,documentHash,original){
  const {id}=p
  const fields=Object.fromEntries(['version','count','skipped','adapter'].map(k=>[k,same(prior[k],current[k])]))
  const verified=rows=>rows.length===prior.count&&
    proofVersion(p,rows)===prior.version
  function summary(evidence,old){
    insist(verified(old),'STALE')
    const diff=compare(old,files)
    return {fields,evidence,changes:{added:count(diff.added),removed:count(diff.removed),changed:count(diff.changed)}}
  }
  if(fields.version)return summary('IDENTICAL',files)
  if(original)return summary('ORDER',original)
  const snapshot=await intake.historicalIndex(id,prior.version)
  if(snapshot!==null)return summary('SNAPSHOT',snapshot)
  if(fields.count&&documentHash){
    // Only substitute a single historical digest into the *in-memory* list.
    // Bound the cost for very large projects. No names or files from stdin.
    const docs=files.filter(f=>['DESIGN','HANDOFF','README','AGENTS'].includes(indexCategory(f.path)))
    if(docs.length<=32){
      for(const doc of docs){
        const old=files.map(f=>f===doc?{path:f.path,hash:documentHash}:f)
        if(verified(old))return summary('DOCUMENT_HASH',old)
      }
    }
  }
  return {fields,evidence:'UNPROVEN'}
}
