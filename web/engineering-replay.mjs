// A separate host-only action AFTER a contract has been delivered. Replace
// target bytes, never the frozen tests. It cannot call a model or send feedback.
import {digest,insist} from './studio-delegate.mjs'
import {readBound} from './project-proof.mjs'
import {clean} from './project-files.mjs'
import {verifyLocal,localModule} from './project-local-tests.mjs'

const kind=path=>/\.(?:mjs|js)$/.test(path)?'esm':/\.(?:mts|ts)$/.test(path)?'ts':null
export async function replay({run,files,selection,signal}){
  const {spec,proof,profile,approval}=run
  insist(spec.sourceMode==='contract'&&selection&&Object.keys(selection).length===1,'SCOPE')
  const mapping=selection.replace
  insist(mapping&&Object.getPrototypeOf(mapping)===Object.prototype,'INPUT')
  const entries=Object.entries(mapping).sort()
  insist(entries.length>0&&entries.length===spec.files.length&&
    new Set(Object.values(mapping)).size===entries.length,'INPUT')
  const approved=new Map(proof.files.map(f=>[f.path,f.hash]))
  const inputs=new Map(spec.tests.map(path=>[path,Buffer.from(files[path])]))
  const fingerprints=[]
  for(const [alias,path] of entries){
    insist(spec.files.includes(alias)&&typeof path==='string'&&kind(alias)&&kind(alias)===kind(path)&&
      localModule(profile.id,path)&&localModule(profile.id,alias)&&approved.has(path)&&profile.include.includes(path.split('/')[0]),'SCOPE')
    const bytes=await readBound(profile.root,path,approved.get(path),profile.identity,profile.id)
    insist(clean(new TextDecoder('utf-8',{fatal:true}).decode(bytes)),'SCOPE')
    inputs.set(alias,bytes)
    fingerprints.push([alias,path,approved.get(path)])
  }
  const selectionId=digest(JSON.stringify({approval,base:proof.version,fingerprints,
    tests:spec.tests.map(path=>[path,digest(inputs.get(path))])}))
  const result=await verifyLocal({id:profile.id,files:inputs,selection:{tests:spec.tests,modules:spec.files},signal})
  return {selectionId,base:proof.version,ok:result.ok,tests:result.tests,modules:result.modules,report:result.report}
}
