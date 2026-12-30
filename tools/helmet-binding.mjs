// Private pipe to the desktop controller. Never import or run the game here.
import {join,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {directory,registration,labEntry} from '../web/lab-entry.mjs'
import {gitBaseline} from '../web/git-policy.mjs'
import {cloudProject} from '../web/cloud-git.mjs'
import {projectProof} from '../web/project-proof.mjs'
import {incomplete} from '../web/project-candidate.mjs'
import {localSnapshot} from '../web/engineering-contract.mjs'
import {caps} from '../web/engineering-policy.mjs'
import {verifyBundle} from '../web/engineering-bundle.mjs'
import {digest,insist} from '../web/studio-delegate.mjs'

const json=JSON.stringify
const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x)
const match=(a,b)=>json(a)===json(b)

export async function desktopPatch(dir,account,approval,git,version,remote){
  insist(hash(approval),'APPROVAL')
  await directory(dir)
  const meta=await registration(join(dir,'preview.json'))
  const {stamp,spec}=meta
  insist(meta.approval===approval&&digest(json({stamp,spec}))===approval&&spec.desktop===true&&
    spec.sourceMode==='contract'&&spec.acceptance==='patch'&&spec.project===account.id&&
    stamp.project===account.id&&stamp.binding.version===version&&match(git,stamp.git)&&
    (!remote||remote.repository===stamp.repository&&remote.full===stamp.remote),'SCOPE')
  const state=await registration(join(dir,'state.json'))
  const {steps,frame}=state
  const last=phase=>steps.findLast(s=>s.phase===phase)
  insist(state.status==='accepted'&&!state.pending&&!state.continuation&&hash(frame)&&
    steps.at(-1)?.phase==='accept'&&steps.at(-1).ok===true&&last('package')?.ok===true&&
    last('implement')?.ok===true&&last('review')?.ok===true&&
    ['kimi','codex'].every(id=>[last('implement').id,last('review').id].includes(id)),'UNACCEPTED')
  const {summary,profile}=await localSnapshot(account,meta)
  insist(summary.match&&stamp.root===profile.identity,'CHANGED')
  const files=await registration(join(dir,frame+'.files.json'),caps.assembled)
  const paths=[...spec.files,...spec.tests]
  insist(digest(json(files))===frame&&match(Object.keys(files).sort(),paths.sort())&&
    paths.every(k=>typeof files[k]==='string'),'CHANGED')
  if(spec.priorRevision){
    const {checkRevision}=await import('../web/engineering-loop.mjs')
    await checkRevision(dir,meta,files,state)
  }
  const bundle=await verifyBundle({dir:join(dir,'release'),base:{},files,head:git.head,approval})
  insist(match(state.bundle,bundle)&&match(state,await registration(join(dir,'state.json'))),'CHANGED')
  const prefix='src/desktop/'
  insist(spec.files.every(f=>f.startsWith(prefix)),'SCOPE')
  return {frame,files:Object.fromEntries(spec.files.map(f=>[f.slice(prefix.length),files[f]]))}
}

async function main(){
  const lab=await labEntry(import.meta.url,'order')
  insist(lab&&!lab.staging&&process.env.MAOE_LAB_MODELS==='0'&&!process.env.MAOE_LINKED,'SCOPE')
  const home=process.env.HOME,store=join(home,'.maoe-independent')
  const owner=dirname(dirname(dirname(home)))
  const {id}=lab
  const [mode,...orders]=process.argv.slice(2)
  insist(['preview','confirm'].includes(mode)&&orders.length<=6&&orders.every(hash)&&
    new Set(orders).size===orders.length,'INPUT')
  const p=await registration(join(store,'intake','projects',id,'project.json'))
  const master=await registration(join(owner,'.maoe-independent','intake','projects',id,'project.json'))
  insist(['id','identity','root','include','documentIndex','parked'].every(k=>match(p[k],master[k]))&&
    !Object.hasOwn(master,'activationRequired')&&!Object.hasOwn(p,'activationRequired'),'CHANGED')
  const git=await gitBaseline(p.root),proof=await projectProof(p)
  insist(!incomplete(proof)&&proof.files.length,'CHANGED')
  const remote=mode==='confirm'?await cloudProject(p,git,{owner}):undefined
  if(mode==='confirm')insist(remote.verified===true&&!remote.created&&Number.isSafeInteger(remote.repository),'CLOUD_REQUIRED')
  const patches=[]
  if(orders.length)await directory(join(store,'engineering'))
  for(const order of orders)patches.push(await desktopPatch(join(store,'engineering',order),
    {owner,home,id},order,git,proof.version,remote))
  insist(match(git,await gitBaseline(p.root))&&proof.version===(await projectProof(p)).version,'CHANGED')
  const binding=digest(json([id,p.identity,p.include,git,proof.version,p.documentIndex??null]))
  process.stdout.write(json({binding,patches}))
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  process.umask(0o077)
  main().catch(e=>{
    const code=/^[A-Z_]{2,40}$/.test(e?.code)?e.code:'BINDING'
    process.stdout.write(json({code}))
    process.exitCode=2
  })
}
