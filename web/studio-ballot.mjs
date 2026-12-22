// Fresh observations and frozen ballots must pass the same validation.
import {isDeepStrictEqual as same} from 'node:util'
import {fail} from './project-tools.mjs'
import {clean} from './project-files.mjs'

export const targets=Object.freeze({core:'core.js',art:'art.js',interface:'index.html',trailer:'trailer.html'})

function placeholder(reason){
  // Compare only. Retain the unmodified answer and digest on valid receipts.
  const key=reason.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'')
  return !/\p{L}/u.test(key)||key.includes('这里填写确切阻断依据')||
    key.includes('这里填写通过的可复查依据')||
    /^(?:待填写|待填|待补充|占位符|tbd|todo|placeholder|na|x)+$/.test(key)
}

// Mirror studio_delivery_gate.conflicting_approval. Only positive ballots
// are screened. A negative ballot must retain its exact objection.
function conflict(s){
  return /\b(?:cannot approve|must reject|insufficient evidence|unresolved conflict)\b/i.test(s)||
    /仍有矛盾|不撤回|无法判断|不能通过|不通过|证据不足|不予通过|应退回/.test(s)||
    /仍(?:然)?(?:不(?:足以|能|可|清楚)|无法|缺|存(?:在)?(?:矛盾|冲突|问题))/.test(s)||
    /(?<!无)(?<!不)(?<!没有)(?<!并非)与(?:原文|证词|事实|旁白|台词)(?:相|有)?冲突/.test(s)||
    /无物可对|尚需修正|不能自洽|无法自洽|不自洽|维持异议/.test(s)
}

export function ballot(text){
  if(typeof text!=='string'||Buffer.byteLength(text)>900)fail('NO_VOTE')
  // Reject duplicate keys, extra content and contradictory votes.
  const tokens=text.replace(/"(?:[^"\\]|\\.)*"/gu,'_')
  if((tokens.match(/:/g)||[]).length!==3)fail('NO_VOTE')
  let v
  try{v=JSON.parse(text)}catch{fail('NO_VOTE')}
  if(!v||typeof v!=='object'||!same(Object.keys(v).sort(),['pass','reason','target'])||
    typeof v.pass!=='boolean'||typeof v.target!=='string'||
    (v.pass?v.target!=='none':!Object.hasOwn(targets,v.target))||
    typeof v.reason!=='string')fail('NO_VOTE')
  // This is an evidence failure, not a formatting miss eligible for a reissue.
  if(placeholder(v.reason)||(v.pass&&conflict(v.reason)))fail('NO_EVIDENCE')
  if(!clean(text)||v.reason.trim().length<6||v.reason.length>180||
    /[<>\u0000-\u001f]/.test(v.reason)||!clean(v.reason))fail('NO_VOTE')
  return v
}
