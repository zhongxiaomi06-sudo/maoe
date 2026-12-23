import {engineer} from './engineering-loop.mjs'
import {insist} from './studio-delegate.mjs'

// One live operation per host, also locked on disk against other processes.
// The caller receives "running" only after the approval and first checkpoint.
export function engineeringService({occupied=()=>false,execute=engineer}={}){
  let closed=false,live
  async function request(body){
    const {action,approval,input}=body??{}
    insist(['preview','history','status','stop','run','resume','accept','withdraw'].includes(action),'INPUT')
    if(!['preview','history'].includes(action))
      insist(typeof approval==='string'&&/^[a-f0-9]{64}$/.test(approval),'INPUT')
    const fields=action==='history'?['action']:action==='preview'?['action','input']:['action','approval']
    insist(body&&Object.keys(body).length===fields.length&&fields.every(k=>Object.hasOwn(body,k)),'INPUT')
    insist(!closed,'CLOSED')
    if(!['run','resume','accept','withdraw'].includes(action))return execute({action,approval,input})
    insist(!live&&!occupied(),'BUSY')
    const controller=new AbortController()
    let announce
    const started=new Promise(resolve=>{announce=resolve})
    const done=execute({action,approval,signal:controller.signal,onStart:['accept','withdraw'].includes(action)?undefined:announce})
      .finally(()=>{live=null})
    live={controller,done}
    return Promise.race([started,done])
  }
  return {request,busy:()=>!!live,async close(){
    closed=true
    const job=live
    job?.controller.abort()
    await job?.done.catch(()=>{})
  }}
}
