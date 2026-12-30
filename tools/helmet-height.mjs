// Bind one indexed caller to the eight already-verified world inputs. This
// entry never imports a game module or prints the caller, coordinates or code.
import {createHash} from 'node:crypto'
import {tokenizer} from '../web/node_modules/acorn/dist/acorn.mjs'
import {loadSealed} from './helmet-modules.mjs'
import {partition} from './helmet-dual-graph.mjs'
import {measureHeight} from './helmet-height-source.mjs'

const limit=9_001_024
const sha=s=>createHash('sha256').update(s).digest('hex')
const check=(ok,code)=>{if(!ok)throw Error('HEIGHT_'+code)}
const digest=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s)

function parse(bytes){
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)
  const input=JSON.parse(text)
  check(input&&Object.getPrototypeOf(input)===Object.prototype&&
    Object.keys(input).sort().join(',')==='caller,host,name,pins,sha256','INPUT')
  let fields=0
  for(const t of tokenizer(text,{ecmaVersion:'latest'})){
    if(t.type.label===':')check(++fields<=58,'FIELDS')
  }
  check(fields===58,'FIELDS')
  const {name,caller,sha256,pins}=input
  check(typeof name==='string'&&typeof caller==='string'&&caller.isWellFormed()&&
    !caller.includes('\0')&&Buffer.byteLength(caller)<=1_000_000&&
    digest(sha256)&&sha(caller)===sha256,'CALLER')
  check(Array.isArray(pins)&&pins.length===19&&pins.every(digest),'PINS')
  return input
}

async function main(){
  check(process.argv.length===3&&process.argv[2]==='--spawn-height','MODE')
  const parts=[]
  let size=0
  for await(const chunk of process.stdin){
    size+=chunk.length
    check(size<=limit,'SIZE')
    parts.push(chunk)
  }
  return (await recoverHeight(Buffer.concat(parts))).receipt
}

// In-memory engine pipe only. No additional CLI flags or user-selected output.
export async function recoverHeight(bytes){
  check(Buffer.isBuffer(bytes)&&bytes.length<=limit,'SIZE')
  const {host,name,caller,sha256,pins}=parse(bytes)
  const {roles,script}=await loadSealed(JSON.stringify(host))
  const {entry,mesh,detail,files,sha256:hashes}=host.original
  const partsByRole=partition({entry,mesh,detail,files,sha256:hashes})
  const {observation,numbers}=measureHeight(partsByRole.host,name,caller,pins,roles)
  const proof=sha(JSON.stringify(['spawn-height',1,host.binding,host.hostSha256,
    name,sha256,pins,observation]))
  const receipt={status:'observed',proof,observation,factoryCalled:false,workers:0,accepted:false}
  return {script,roles,numbers:numbers.toString('hex'),receipt}
}
if(import.meta.main){
  try{process.stdout.write(JSON.stringify(await main())+'\n')}
  catch(e){
    const code=/^HEIGHT_[A-Z_]{1,40}$/.test(e.message)?e.message:'HEIGHT_INPUT'
    process.stdout.write(JSON.stringify({code})+'\n')
    process.exitCode=2
  }
}
