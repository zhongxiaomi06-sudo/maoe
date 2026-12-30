import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {runInThisContext} from 'node:vm'

const bridge=runInThisContext(readFileSync(new URL('./helmet-room-visitor.js',import.meta.url),'utf8'))

function fixture({miss=false,drawn=true}={}){
  const camera={},ids=['a','b','c']
  const objects=ids.map(id=>({userData:{item:id}}))
  const hit={isMesh:true,userData:{extra:7}}
  const other={isMesh:true,userData:{}}
  const root={isObject3D:true,userData:{},traverse(fn){fn(this);fn(hit);fn(other)}}
  const scene={isScene:true,userData:{},traverse(fn){fn(this);root.traverse(fn)},
    traverseVisible(fn){this.traverse(fn)}}
  root.parent=scene
  hit.parent=other.parent=root
  class Raycaster{
    setFromCamera(v,c){assert.equal(c,camera)}
    intersectObjects(list,recursive){
      assert.equal(recursive,false)
      assert.deepEqual(list,[hit])
      return miss?[]:[{distance:4,object:hit}]
    }
  }
  const checker=bridge({Raycaster,Vector2:class{}})
  checker.remember(root)
  checker.learn(objects,ids,'visitor')
  checker.frame(new Set(drawn?[hit]:[]),camera)
  return {checker,hit,other,run:fn=>checker.pick('visitor',.4,.6,camera,fn)}
}

test('a missed or undrawn model cannot call the original picker',()=>{
  for(const [options,code] of [[{miss:true},/MESH_MISS/],[{drawn:false},/VISIBLE/]]){
    const {checker,run}=fixture(options)
    assert.throws(()=>run(()=>assert.fail()),code)
    assert.equal(checker.result(),null)
  }
})
test('the original picker can fail without leaving the temporary key behind',()=>{
  const {run,hit,other}=fixture()
  assert.throws(()=>run(()=>{
    assert.equal(hit.userData.item,'visitor')
    assert.ok(!Object.hasOwn(other.userData,'item'))
    throw Error('Original failed')
  }),/Original failed/)
  assert.deepEqual(hit.userData,{extra:7})
})
test('conflicting or shared metadata is never written',()=>{
  const {hit,run,other}=fixture()
  other.userData=hit.userData
  assert.throws(()=>run(()=>assert.fail()),/CONFLICT/)
  assert.deepEqual(hit.userData,{extra:7})
  other.userData={item:'old'}
  assert.throws(()=>run(()=>assert.fail()),/CONFLICT/)
  assert.deepEqual(other.userData,{item:'old'})
})
