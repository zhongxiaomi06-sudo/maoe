// Pure host transform. The caller binds both the input bytes and the explicit
// decision to approved receipts. No inference, project access or file writes.
export const deploymentPath='config/card-routing.json'
const field='server_deploy_mode'
const limit=2*1024*1024
const reserved=new Set(['__proto__','constructor','prototype'])
const check=(ok,code='INPUT')=>{if(!ok)throw Object.assign(Error(code),{code})}
const space=c=>c===' '||c==='\t'||c==='\n'||c==='\r'
function afterSpace(text,i){
  while(space(text[i]))i++
  return i
}
function afterString(text,i){
  for(i++;i<text.length;i++){
    if(text[i]==='"')return i+1
    if(text[i]==='\\')i++
  }
  check(false)
}

// JSON.parse has already validated the grammar, but it silently coalesces
// duplicate keys. Walk the original tokens to check each object's own keys,
// including escaped names, and locate exactly the root scalar to replace.
function layout(text){
  const frames=[]
  let position,first
  for(let i=0;i<text.length;){
    const token=text[i++]
    if(token==='{'||token==='['){
      check(frames.length<128)
      frames.push(token==='{'?new Set():null)
    }else if(token==='}'||token===']'){
      frames.pop()
    }else if(token==='"'){
      const start=i-1
      i=afterString(text,start)
      const colon=afterSpace(text,i)
      if(text[colon]!==':')continue
      const key=JSON.parse(text.slice(start,i)),seen=frames.at(-1)
      check(!reserved.has(key),'SCOPE')
      check(!seen.has(key))
      seen.add(key)
      if(frames.length!==1)continue
      const value=afterSpace(text,colon+1)
      if(!first)first={start,separator:text.slice(i,value)}
      if(key===field)position=value
    }
  }
  return {position,first}
}

export function applyDeployment(bytes,decision){
  check(decision==='none'||decision==='vefaas')
  check(Buffer.isBuffer(bytes)&&bytes.length>0&&bytes.length<=limit)
  let text,config
  try{
    // Preserve the optional UTF-8 signature accepted by the platform reader.
    text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)
    config=JSON.parse(text.startsWith('\ufeff')?text.slice(1):text)
  }catch{check(false)}
  check(config!==null&&typeof config==='object'&&!Array.isArray(config))
  const {position,first}=layout(text)
  check(!Object.hasOwn(config,'isCardTypeUpdating')||config.isCardTypeUpdating!==true,'SCOPE')
  const value=JSON.stringify(decision)
  let result
  if(position!==undefined){
    const old=config[field]
    check(old===null||typeof old!=='object','SCOPE')
    if(old===decision)return Buffer.from(bytes)
    let end=position
    if(text[position]==='"')end=afterString(text,position)
    else while(!space(text[end])&&text[end]!==','&&text[end]!=='}')end++
    result=text.slice(0,position)+value+text.slice(end)
  }else{
    // Append after the final member without reserializing numbers, escape
    // sequences, key order, whitespace or any nested deployment decisions.
    const open=text.indexOf('{')+1,close=text.lastIndexOf('}')
    let at=close
    while(space(text[at-1]))at--
    const indent=text.slice(open,first?.start??close)
    const prefix=first?',':''
    const separator=first?.separator??(indent?': ':':')
    result=text.slice(0,at)+prefix+indent+JSON.stringify(field)+separator+value+text.slice(at)
  }
  check(Buffer.byteLength(result)<=limit)
  return Buffer.from(result)
}
