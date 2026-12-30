// Read-only planning over already admitted candidate bytes. No OS module
// resolver, project configuration, test execution, emitted JS or file output.
import {dependencies} from './static-imports.mjs'
import {possibleEvidenceName} from './project-proof.mjs'
import {digest,insist} from './studio-delegate.mjs'

const script=/\.(?:[cm]?[jt]s|[jt]sx)$/
const isLocal=s=>/^(?:\.{1,2}|@)\//.test(s)

function hosts(before,after,blocks){
  const paths=new Set(blocks.filter(b=>b.fragment==='body').flatMap(b=>b.targets))
  const out={targets:paths.size,tsx:0,local:0,other:0,types:0,indirect:false,changed:false,unparsed:0}
  for(const path of paths){
    if(path.endsWith('.tsx'))out.tsx++
    if(!script.test(path)){out.unparsed++;continue}
    let a,b
    try{a=dependencies(path,before.get(path));b=dependencies(path,after.get(path))}
    catch{out.unparsed++;continue}
    if(!a||!b){out.unparsed++;continue}
    if(JSON.stringify(a)!==JSON.stringify(b))out.changed=true
    if(a.indirect||b.indirect)out.indirect=true
    out.types+=b.types.length
    for(const ref of b.statics)out[isLocal(ref)?'local':'other']++
  }
  return out
}

export async function nextScope({profile,candidate,receipt,inspection,service,source,engineeringOnly=false}){
  const {original,blocks,proof,imports=[]}=source
  const files=candidate.files, indexed=new Map(proof.files.map(f=>[f.path,f.hash]))
  const extra={count:imports.length,outsideEvidenceNames:0,scripts:0,data:0,other:0}
  for(const {path,sha256} of imports){
    insist(!indexed.has(path)&&files.has(path)&&digest(files.get(path))===sha256,'CHANGED')
    if(!possibleEvidenceName(profile,path))extra.outsideEvidenceNames++
    extra[script.test(path)?'scripts':path.endsWith('.json')?'data':'other']++
  }
  const host=hosts(original,files,blocks)
  const stages=[]
  if(engineeringOnly&&receipt.partial!==false)stages.push('VERIFY_INDEX_COVERAGE')
  if(extra.count)stages.push(extra.outsideEvidenceNames?'REPLAN_INPUT_SCOPE':'VERIFY_EVIDENCE_INPUTS')
  let assets
  if(!inspection.ok){
    if(inspection.code==='ASSET_UNRESOLVED'&&receipt.offlineProof===true&&
      receipt.structure?.ok===true&&imports.length&&service.auditAssets){
      const offline={indexed,imports:new Map(imports.map(x=>[x.path,x.sha256]))}
      const {catalogs,references,uniqueAssets}=await service.auditAssets({files,offline})
      if([catalogs,references,uniqueAssets].every(n=>Number.isSafeInteger(n)&&n>0)&&
        catalogs<=imports.length&&catalogs<=references&&references<=catalogs*256&&uniqueAssets<=references)
        assets={reason:'DECLARED_ROOT',lists:catalogs,references,uniqueAssets}
    }
    stages.push(assets?'PROVE_NATIVE_ASSET_ROOT':'REVIEW_NATIVE_STRUCTURE')
  }
  const dependencies=host.tsx&&service?.face?.auditImports
    ?await service.face.auditImports({files,targets:blocks.filter(b=>b.fragment==='body').flatMap(b=>b.targets)})
    :undefined
  if(host.targets){
    if(host.unparsed||host.changed||host.indirect)stages.push('REVIEW_HOST_IMPORTS')
    if(dependencies)stages.push(dependencies.next)
    stages.push(host.tsx?'TEST_FRAMEWORK_HOST':host.local||host.other||host.types||host.indirect||host.unparsed||host.changed?
      'TEST_MODULE_WITH_DEPENDENCIES':'TEST_WHOLE_MODULE')
  }
  stages.push('VERIFY_BOTH_SURFACES')
  if(!engineeringOnly)stages.push('VERIFY_PLATFORM_REVISION','VERIFY_SIGNED_DEVICE')
  return {advisory:true,canDispatch:false,requiresNewApproval:true,inputs:extra,host,
    ...(assets?{assets}:{}),...(dependencies?{dependencies}:{}),stages}
}
