import test from 'node:test'
import assert from 'node:assert/strict'
import {applyDeployment,deploymentPath} from './deployment.mjs'

const apply=(text,decision)=>applyDeployment(Buffer.from(text),decision).toString()
const rejects=(text,code='INPUT')=>assert.throws(()=>apply(text,'none'),{code})

test('an explicit decision updates only its top-level scalar without reformatting or precision loss',()=>{
  assert.equal(deploymentPath,'config/card-routing.json')
  const before='\ufeff{\r\n  "id":90071992547409931234567890, "nested":{"server_deploy_mode":"none"},\r\n'+
    '  "server_deploy_\\u006dode"\t:  '
  const after=' \t, "price":-0.0000, "exponent":9.8712300E+403, "escaped":"\\u56db\\/🌙"\r\n}\r\n'
  const bytes=Buffer.from(before+'"none"'+after)
  const baseline=Buffer.from(bytes)
  const result=applyDeployment(bytes,'vefaas')
  assert.ok(Buffer.isBuffer(result))
  assert.deepEqual(result,Buffer.from(before+'"vefaas"'+after))
  assert.deepEqual(bytes,baseline)
  assert.deepEqual(applyDeployment(result,'none'),baseline)
})

test('already equal values, including escaped spellings, are byte-identical and independent',()=>{
  const bytes=Buffer.from(' \n{"server_deploy_mode":"v\\u0065faas", "name":"原样"}\t')
  const before=Buffer.from(bytes)
  const result=applyDeployment(bytes,'vefaas')
  assert.deepEqual(result,before)
  result.fill(0)
  assert.deepEqual(bytes,before)
})

test('a missing root entry is appended without following nested, quoted or escaped lookalikes',()=>{
  assert.equal(apply('{}','none'),'{"server_deploy_mode":"none"}')
  assert.equal(apply('{ }','vefaas'),'{ "server_deploy_mode": "vefaas" }')
  const body='{\r\n  "cards" : [{"server_deploy_mode":"none"},{"server_deploy_mode":42}],'+
    '\r\n  "text" : "\\"server_deploy_mode\\": {quoted}, [ ] \\\\"'
  const end='\r\n}\r\n'
  const result=apply(body+end,'vefaas')
  assert.equal(result,body+',\r\n  "server_deploy_mode" : "vefaas"'+end)
  assert.equal(JSON.parse(result).server_deploy_mode,'vefaas')
  assert.equal(apply(result,'vefaas'),result)
})

test('historical invalid scalars may be corrected, containers and active switches may not',()=>{
  for(const old of ['null','false','true','-14.007e+6','""','"wrong"','"stray }, \\"quote\\" : \\\\"']){
    assert.equal(apply('{"a":1,"server_deploy_mode":'+old+' }','none'),'{"a":1,"server_deploy_mode":"none" }')
  }
  for(const old of ['{}','[]','[{"k":1}]'])rejects('{"server_deploy_mode":'+old+'}','SCOPE')
  rejects('{"isCardTypeUpdating":true,"server_deploy_mode":"none"}','SCOPE')
  assert.equal(apply('{"isCardTypeUpdating":false}','none'),'{"isCardTypeUpdating":false,"server_deploy_mode":"none"}')
})

test('invalid or implicit decisions and non-Buffer sources are rejected',()=>{
  for(const value of [undefined,null,true,0,'NONE',' none','vefaas ','auto',{},['none'],new String('none')]){
    assert.throws(()=>applyDeployment(Buffer.from('{}'),value),{code:'INPUT'})
  }
  for(const bytes of [null,'{}',new Uint8Array([123,125]),Buffer.alloc(0),Buffer.from([123,34,97,34,58,34,255,34,125])]){
    assert.throws(()=>applyDeployment(bytes,'none'),{code:'INPUT'})
  }
})

test('malformed JSON, duplicate decoded keys and object pollution fail before an equal-value shortcut',()=>{
  for(const text of ['   ','[]','null','1','"text"','{','{"a":1,}','{"x":NaN}','{}{}','{} // extra',
    '{"server_deploy_mode":"none","server_deploy_\\u006dode":"none"}',
    '{"server_deploy_mode":"none","children":[{"k":0,"\\u006b":1}]}',
    '{"x":1,"x":2}','{"nested":{"a":0,"a":[]}}'])rejects(text)
  for(const evil of ['__proto__','__pro\\u0074o__','constructor','prototype']){
    rejects('{"server_deploy_mode":"none","list":[{"'+evil+'":{"key":true}}]}','SCOPE')
  }
  const safe='{"note":"__proto__","a":{"id":1},"b":{"id":2}}'
  assert.equal(JSON.parse(apply(safe,'vefaas')).note,'__proto__')
})

test('input, nesting and result are bounded by the host routing contract',()=>{
  const limit=2*1024*1024
  rejects('{"a":1}'+' '.repeat(limit))
  rejects('{"a":1}'+' '.repeat(limit-7))
  rejects('{"a":'+'['.repeat(130)+'0'+']'.repeat(130)+'}')
})
