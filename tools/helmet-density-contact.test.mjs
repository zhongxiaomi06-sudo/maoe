import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {runInThisContext} from 'node:vm'

const query=runInThisContext(readFileSync(new URL('./helmet-density-contact.js',import.meta.url),'utf8'))
const spec=Object.freeze({field:'target',method:'probe',eye:1.5,threshold:1.8,limit:3})

function fixture(){
  class Field{
    probe(x,y,z,u,v,w,limit){
      calls.push([this,x,y,z,u,v,w,limit])
      return this.answer()
    }
  }
  class World{}
  const calls=[],world=new World(),arg={x:-0,y:123.75,z:1.25}
  const point=[arg.x,arg.y,arg.z],field=new Field(),active=[{sent:2,received:1},{sent:0,received:0}]
  world.target=field
  field.answer=()=>1
  const run=()=>query(world,World,arg,point,spec,active)
  return {calls,world,arg,point,field,active,run}
}

test('one direct invocation at the original eye, strict threshold, boolean output only',()=>{
  for(const [value,hit,inside,within] of [
    [-1,false,false,false],[-Number.MIN_VALUE,false,false,false],[0,true,true,true],
    [Number.MIN_VALUE,true,false,true],[spec.threshold-.01,true,false,true],
    [spec.threshold,true,false,false],
    [spec.threshold+.01,true,false,false],[spec.limit,true,false,false]
  ]){
    const {field,point,calls,run}=fixture()
    field.answer=()=>value
    assert.deepEqual(run(),{hit,inside,within})
    assert.equal(calls.length,1)
    assert.equal(calls[0][0],field)
    assert.deepEqual(calls[0].slice(1),[...point,0,-1,0,spec.limit])
  }
})

test('reject inherited fields, accessors, shadowing and non-direct instances without lookup calls',()=>{
  let reads=0
  const getter={get(){++reads}}
  for(const [mutate,code] of [
    [({world})=>Object.setPrototypeOf(world,Object.create(Object.getPrototypeOf(world))),'INSTANCE'],
    [({world})=>Object.defineProperty(world,'target',getter),'FIELD'],
    [({world,field})=>{delete world.target;Object.getPrototypeOf(world).target=field},'FIELD'],
    [({world})=>{world.target=world},'FIELD'],
    [({world})=>{world.target=Object.create(null)},'METHOD'],
    [({field})=>Object.defineProperty(field,'probe',getter),'METHOD'],
    [({field})=>Object.defineProperty(Object.getPrototypeOf(field),'probe',getter),'METHOD'],
    [({field})=>{Object.getPrototypeOf(field).probe=()=>1},'METHOD'],
    [({field})=>{Object.getPrototypeOf(field).probe=async function(a,b,c,d,e,f,g){++reads}},'METHOD'],
    [({field})=>{Object.getPrototypeOf(field).probe=function*(a,b,c,d,e,f,g){++reads}},'METHOD'],
    [({world,field})=>{world.target=new (class extends field.constructor{})()},'METHOD']
  ]){
    const f=fixture()
    mutate(f)
    assert.throws(f.run,{message:'DENSITY_'+code})
    assert.equal(f.calls.length,0)
  }
  assert.equal(reads,0)
})

test('reject non-finite and asynchronous results; do not unwrap, await or disclose failures',()=>{
  let reads=0
  for(const value of [true,'1',Infinity,-Infinity,NaN,null,spec.limit+.01,Promise.resolve(1),{get then(){++reads}}]){
    const {field,run}=fixture()
    field.answer=()=>value
    assert.throws(run,{message:'DENSITY_RESULT'})
  }
  assert.equal(reads,0)
  const {field,run}=fixture()
  field.answer=()=>{throw Error('private detail')}
  assert.throws(run,{message:'DENSITY_RUNTIME'})
})

test('reject pre-existing and in-call eye drift, including signed zero',()=>{
  const f=fixture()
  f.arg.x=0
  assert.throws(f.run,{message:'DENSITY_DRIFT'})
  assert.equal(f.calls.length,0)
  for(const k of ['x','y','z']){
    const {field,arg,run}=fixture()
    field.answer=()=>{arg[k]++;return 1}
    assert.throws(run,{message:'DENSITY_DRIFT'})
  }
})

test('worker sends, replies or membership changes invalidate the observation',()=>{
  for(const change of [a=>a[0].sent++,a=>a[1].received++,a=>a.pop(),a=>a.reverse()]){
    const {field,active,run}=fixture()
    field.answer=()=>{change(active);return 1}
    assert.throws(run,{message:'DENSITY_MESSAGES'})
  }
})
