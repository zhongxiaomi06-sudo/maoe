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
  const write=async(path,data)=>{
    await guard()
    await writeFile(path,json(data),{mode:0o600,flag:'wx'})
    await guard()
  }
  return async(revision,verify)=>{
    await guard()
    check(digest(revision),'REVISION_REQUIRED')
    // The verifier must supply its own revision and file digest. The expected
    // answers cannot simply be copied out of the challenge.
    const binding=hash(json([revision,hash(json(candidate.manifest)),candidate.manifest.length]))
    const contract={schema:1,scope,pin:trust.pin,binding,surfaces:service.surfaces}
    if(!await exists(request)){
      check(!await exists(proof),'CHALLENGE')
      const issued=Date.now()
      await write(request,{...contract,nonce:randomUUID(),issued,expires:issued+45*60*1000})
    }
    const challenge=await read(request),{nonce,issued,expires,...stored}=challenge
    check(json(stored)===json(contract)&&typeof nonce==='string'&&/^[a-f0-9-]{36}$/.test(nonce),'CHALLENGE')
    const now=Date.now()
    check(Number.isSafeInteger(issued)&&issued<=now&&expires===issued+45*60*1000&&expires>now,'EXPIRED')
    const used=prefix+'.'+nonce+'.used'
    check(!await exists(used),'REPLAYED')
    if(!await exists(proof))return {pending:true,scope,expires}
    const envelope=await read(proof)
    check(only(envelope,['payload','signature'])&&
      verifySignature(null,Buffer.from(json(envelope.payload)),trust.key,decode(envelope.signature,64)),'SIGNATURE')
    const actions=inspect(envelope.payload,challenge,now)
    const receipt=hash(json(envelope))
    await verify()
    check(json(await read(request))===json(challenge)&&hash(json(await read(proof)))===receipt,'CHALLENGE')
    check(Date.now()<expires,'EXPIRED')
    // The owner lock serializes normal use; exclusive create also blocks a
    // racing read. The successful result is never a replayable grant.
    await write(used,{scope,receipt,consumed:Date.now()})
    return {receipt,actions,scope}
  }
}
