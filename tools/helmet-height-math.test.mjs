// Synthetic modules only. Expected results are independent hand computations.
import test from 'node:test'
import assert from 'node:assert/strict'
import {sample} from './helmet-height-math.mjs'

const src=
  'export function entry(x,z){return both(x,z)}\n'+
  'const terms={inc:2,sub:-1,unit:1,scale:4};\n'+
  'function both(x,z){return fold(x,z,3)+fold(z,x,2)}\n'+
  'export function fold(x,z,n){let sum=x;for(let i=0;i<n;i++){{const step=z+i*terms.inc;sum+=half(step,terms.unit,terms.sub)}}return sum}\n'+
  'export const half=(a,b,c)=>{return (a+b+c)/2};\n'+
  'export function mix(x,z){let v=x;v^=z;v*=2;v=v|1;return Math.imul(v,-1)>>>1}\n'+
  'export function face(x,z){return Math.max(Math.min(x,z),Math.floor(Math.hypot(x,z)))}\n'+
  'function angle(x,z){return Math.sin(Math.atan2(x,z))+Math.exp(0)}'
function reject(text,entry='entry',x=3,z=4,offset=0){
  assert.throws(()=>sample(text,entry,x,z,offset),
    err=>err.constructor===Error&&/^HEIGHT_[A-Z_]+$/.test(err.message))
}
function edit(from,to){
  assert.ok(src.includes(from))
  return src.replace(from,to)
}

test('independent frames, nested locals, forward references, effective counts and offsets',()=>{
  // 3+(4+6+8)/2=12, 4+(3+5)/2=8.
  assert.deepEqual(sample(src,'entry',3,4,-2),{height:20,vertical:18,iterations:5,divisions:5})
  const other=edit('fold(x,z,3)','fold(x,z,0)')
  assert.deepEqual(sample(other,'entry',3,4,2),{height:11,vertical:13,iterations:2,divisions:2})
  assert.deepEqual(sample(edit('fold(x,z,3)','fold(x,z,1024)'),'entry',0,0,0),
    {height:523777,vertical:523777,iterations:1026,divisions:1026})
})
test('numeric operations preserve signed zero, Math methods and 32-bit JS conversions',()=>{
  assert.equal(sample(src,'mix',3,4,0).height,2147483640)
  assert.equal(sample(src,'face',3,4,0).height,5)
  assert.equal(sample(src,'angle',0,1,0).height,1)
  const zero=edit('return both(x,z)','return -x')
  assert.equal(sample(zero,'entry',0,0,0).height,-0)
})
test('bad input, missing declarations, invalid arithmetic and nonfinite intermediates',()=>{
  for(const value of [NaN,Infinity,-Infinity,null,'3',{},1n]){
    reject(src,'entry',value)
    reject(src,'entry',1,value)
    reject(src,'entry',1,2,value)
  }
  assert.throws(()=>sample(src,'entry',3,4),/^Error: HEIGHT_NUMBER$/)
  for(const name of ['absent','fold','terms','__proto__'])reject(src,name)
  for(const expr of ['1/0','3/(x-3)','1/-0','Math.exp(9999)|0','(1e308*2)>>>2',
    '2n','1e400','null','true','"2"','sum','terms.absent','half(x,z)','missing(x,z)']){
    reject(edit('return both(x,z)','return '+expr))
  }
  reject(edit('return both(x,z)','return x'),'entry',1e308,0,1e308)
  reject('not a module!')
  reject(' '.repeat(65537))
})
test('whole-tree checks include unused functions and loops with no iterations',()=>{
  for(const expr of ['Math.random()','Math.pow(x,z)','Math.exp(x,z)','Math.PI','Math["sin"](1)',
    'terms["inc"]','terms.constructor','terms.inc.valueOf()','terms','both','x?.a','x[0]',
    'x && z','x?1:2','x%z','eval("x")','import("x")','new Date()','x++','typeof x']){
    reject(src+'\nfunction unused(x,z){return '+expr+'}')
  }
  for(const stmt of ['x=0','terms.inc=0','half=both','const f=half','let a=terms',
    'let a=a','let a=b;let b=2','const a=1;a+=2','{let x=4}','{let a=1}let a=2',
    'const Math=1','const both=2','let a=1,b=2','const {inc}=terms','return 0',
    'function inner(){}','if(false){process.exit()}']){
    reject(src+'\nfunction unused(x,z){'+stmt+';return x}')
  }
  for(const stmt of ['import "./unused.js"','export default 1','export {entry as alias}',
    'const alias=entry','(function(){})()','const a={get inc(){return 1}}','const a={__proto__:0}',
    'const a={t:1,t:2}','const a={...terms}','const a={[1]:0}','const a={x:Math.random()}',
    'async function unused(x){return x}','function* unused(x){return x}'])reject(src+'\n'+stmt)
  reject(edit('sum+=','process.exit();sum+=').replaceAll(/fold\((x,z,3|z,x,2)\)/g,'fold(x,z,0)'))
})
test('loop must have one immutable induction variable and statically bounded call sites',()=>{
  for(const value of ['-1','1.5','1025','1e99','x','2+1','terms.inc'])reject(edit('fold(x,z,3)','fold(x,z,'+value+')'))
  for(const head of ['let i=0;i<=n;i++','let i=0;i<x;i++','let i=0;i<n;++i',
    'let i=0;i<n;i--','let i=0;i<n;i+=1','let i=x;i<n;i++','let i=0;i<n;n++']){
    reject(edit('let i=0;i<n;i++',head))
  }
  reject(edit('sum+=','i=1;sum+='))
  reject(edit('sum+=','n=2;sum+='))
  reject(src+'\nfunction extra(a,b,n){for(let i=0;i<n;i++){}return 0}')
  reject(src+'\nfunction extra(a,b){return fold(a,b,b)}')
  reject('function entry(x,z){return x+z}')
})
test('cycle detection includes disconnected graphs and a budget caps acyclic expansion',()=>{
  reject(src+'\nfunction start(a){return end(a)}function end(a){return start(a)}')
  reject(edit('return both(x,z)','return entry(x,z)'))
  let large=edit('return both(x,z)','return layer0(x)')
  for(let i=0;i<24;i++)large+='\nfunction layer'+i+'(a){return layer'+(i+1)+'(a)+layer'+(i+1)+'(a)}'
  assert.throws(()=>sample(large+'\nfunction layer24(a){return a}','entry',1,2,0),/^Error: HEIGHT_LIMIT$/)
})
