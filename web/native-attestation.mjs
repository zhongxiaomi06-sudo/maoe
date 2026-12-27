// Host process only. Project data and the CLI cannot choose a signer, a
// receipt path or an executable. A public key must be pinned out of band.
import {createHash,createPublicKey,randomUUID,verify as verifySignature} from 'node:crypto'
import {lstat,realpath,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {directory,registration} from './lab-entry.mjs'

const json=JSON.stringify
const hash=value=>createHash('sha256').update(value).digest('hex')
const digest=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
const blocked=code=>Object.assign(Error(code),{code})
const check=(value,code='ATTESTATION')=>{if(!value)throw blocked(code)}
const only=(value,keys)=>value&&Object.getPrototypeOf(value)===Object.prototype&&
  Object.keys(value).length===keys.length&&keys.every(k=>Object.hasOwn(value,k))
const exists=path=>lstat(path).catch(e=>{if(e.code!=='ENOENT')throw e})
const decode=(v,n)=>{
  check(typeof v==='string'&&v.length<=128)
  const bytes=Buffer.from(v,'base64')
  check(bytes.length===n&&bytes.toString('base64')===v)
  return bytes
}
async function read(path){
  check(await realpath(path)===path)
  const before=await lstat(path)
  check(before.isFile()&&before.size<=65536)
  const value=await registration(path)
  const after=await lstat(path)
  check(before.ino===after.ino&&before.dev===after.dev&&before.ctimeMs===after.ctimeMs&&await realpath(path)===path)
  return value
}
async function signer(base){
  const path=join(base,'verifier.json')
  const config=await read(path)
  check(only(config,['schema','publicKey'])&&config.schema===1)
  const der=decode(config.publicKey,44)
  const key=createPublicKey({key:der,type:'spki',format:'der'})
  check(key.asymmetricKeyType==='ed25519'&&key.export({type:'spki',format:'der'}).equals(der))
  return {key,pin:hash(der)}
}

// A physical observer must return actual state transitions and an independent,
// named-by-digest assertion for each adapter surface. Never consume screenshots
// or boolean flags alone. Reject the whole transcript on any failing action.
function inspect(payload,challenge,now){
  const {surfaces}=challenge
  check(only(payload,['challenge','started','finished','readback','device','build','steps'])&&
    payload.challenge===hash(json(challenge)),'CHALLENGE')
  check([payload.started,payload.finished].every(Number.isSafeInteger)&&
    challenge.issued<=payload.started&&payload.started<payload.finished&&payload.finished<=now,'EXPIRED')
  const data=payload.readback
  check(only(data,['kind','revision','manifest','count'])&&data.kind==='remote'&&
    digest(data.revision)&&digest(data.manifest)&&Number.isSafeInteger(data.count)&&data.count>0&&
    hash(json([data.revision,data.manifest,data.count]))===challenge.binding,'READBACK')
  check(['physical-ios','physical-android'].includes(payload.device),'DEVICE_REQUIRED')
  const b=payload.build
  check(only(b,['exitCode','status','artifact','typeCheck'])&&b.exitCode===0&&b.status==='completed'&&
    b.typeCheck==='passed'&&digest(b.artifact),'NATIVE_BUILD')
  const {steps}=payload
  check(Array.isArray(steps)&&steps.length>=surfaces.length&&steps.length<=64,'INTERACTION_REQUIRED')
  const seen=new Set(),transitions=new Set()
  for(const s of steps){
    check(only(s,['surface','action','before','after','assertion','result','artifact'])&&
      surfaces.includes(s.surface)&&['tap','drag','hold','swipe'].includes(s.action)&&
      digest(s.before)&&digest(s.after)&&digest(s.assertion)&&s.artifact===b.artifact,'INTERACTION_REQUIRED')
    check(s.result==='passed'&&s.before!==s.after&&!transitions.has(s.before+s.after),'INTERACTION_FAILED')
    transitions.add(s.before+s.after)
    seen.add(s.surface)
  }
  check(surfaces.every(x=>seen.has(x)),'INTERACTION_REQUIRED')
  return steps.length
}

export async function verifier({owner,profile,approval,candidate,service}){
  check(typeof owner==='string'&&service?.matches(profile.id)&&digest(approval)&&digest(candidate.version))
  const privateRoot=join(owner,'.maoe-independent'),parent=join(privateRoot,'acceptance'),base=join(parent,profile.id)
  check(!base.startsWith(profile.root+'/')&&!profile.root.startsWith(base+'/')&&base!==profile.root)
  const scope=hash(json([service.id,profile.id,approval,candidate.version]))
  const store=async()=>json(await Promise.all([privateRoot,parent,base].map(path=>directory(path))))
  let identity,trust
  try{
    identity=await store()
    trust=await signer(base)
  }catch{throw blocked('VERIFIER_REQUIRED')}
  const guard=async()=>check(await store()===identity&&(await signer(base)).pin===trust.pin,'VERIFIER_CHANGED')
  const prefix=join(base,scope)
  const request=prefix+'.request.json',proof=prefix+'.proof.json'
  const write=async(path,data,expires)=>{
    await guard()
    check(Date.now()<expires,'EXPIRED')
    await writeFile(path,json(data),{mode:0o600,flag:'wx'})
    await guard()
  }
  const manifest=hash(json(candidate.manifest)),count=candidate.manifest.length
  const bind=revision=>hash(json([revision,manifest,count]))
  const contract=binding=>({schema:1,scope,pin:trust.pin,binding,surfaces:service.surfaces})
  const pending=expires=>({pending:true,scope,expires})
  // Before a platform check the stored binding is only a constraint. Acceptance
  // requires re-reading everything against the independently observed revision.
  const local=async revision=>{
    if(!await exists(request)){
      check(!await exists(proof),'CHALLENGE')
      return null
    }
    const challenge=await read(request),{nonce,issued,expires,...stored}=challenge
    const binding=revision===undefined?stored.binding:bind(revision)
    check(digest(binding)&&json(stored)===json(contract(binding))&&
      typeof nonce==='string'&&/^[a-f0-9-]{36}$/.test(nonce),'CHALLENGE')
    const now=Date.now()
    check(Number.isSafeInteger(issued)&&issued<=now&&expires===issued+45*60*1000&&expires>now,'EXPIRED')
    const used=prefix+'.'+nonce+'.used'
    check(!await exists(used),'REPLAYED')
    if(!await exists(proof))return pending(expires)
    const envelope=await read(proof)
    check(only(envelope,['payload','signature'])&&
      verifySignature(null,Buffer.from(json(envelope.payload)),trust.key,decode(envelope.signature,64)),'SIGNATURE')
    const actions=inspect(envelope.payload,challenge,now)
    const {readback}=envelope.payload
    check(readback.manifest===manifest&&readback.count===count,'READBACK')
    return {challenge,used,actions,receipt:hash(json(envelope))}
  }
  let before
  const consume=async(revision,verify,beforeConsume)=>{
    await guard()
    check(digest(revision),'REVISION_REQUIRED')
    const current=await local(revision)
    // A request cannot disappear, appear, or exchange signed answers while
    // the platform is running. Only a fresh first visit can issue a challenge.
    if(before!==undefined)check(before===null?current===null:
      !!before.receipt&&before.receipt===current?.receipt,'CHALLENGE')
    if(!current){
      const issued=Date.now(),expires=issued+45*60*1000
      const challenge={...contract(bind(revision)),nonce:randomUUID(),issued,expires}
      await write(request,challenge,expires)
      check(json(await read(request))===json(challenge),'CHALLENGE')
      check(Date.now()<expires,'EXPIRED')
      return pending(expires)
    }
    if(current.pending)return current
    const {challenge,used,actions,receipt}=current
    await verify()
    // Close the owner stop window before the irreversible single-use marker.
    // This callback originates exclusively in the live owner process.
    await beforeConsume?.()
    check(json(await read(request))===json(challenge)&&hash(json(await read(proof)))===receipt,'CHALLENGE')
    // The owner lock serializes normal use; exclusive create also blocks a
    // racing read. The successful result is never a replayable grant.
    await write(used,{scope,receipt,consumed:Date.now()},challenge.expires)
    return {receipt,actions,scope}
  }
  consume.preflight=async()=>{
    await guard()
    before=await local()
    await guard()
    if(before?.pending)return before
  }
  return consume
}
