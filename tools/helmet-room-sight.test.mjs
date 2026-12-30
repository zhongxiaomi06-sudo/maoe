import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInThisContext} from 'node:vm'
import * as T from './spatial/node_modules/three/build/three.module.js'

const clear=runInThisContext(readFileSync(new URL('./helmet-room-sight.js',import.meta.url),'utf8'))
function layout(){
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(45,1.77,.1,100)
  camera.position.set(0,.65,6)
  const original=new T.MeshStandardMaterial()
  const mesh=(parent,geo,x,y,z)=>{
    const m=new T.Mesh(geo,original)
    m.position.set(x,y,z)
    parent.add(m)
    return m
  }
  const actor=mesh(scene,new T.BoxGeometry(.18,1.2,.18),0,.6,0)
  const guest=mesh(scene,new T.BoxGeometry(.18,1.2,.18),2.5,.6,0)
  const unrelated=mesh(scene,new T.BoxGeometry(1,1,1),4,0,0)
  function table(x){
    const group=new T.Group()
    group.position.set(x,0,2)
    scene.add(group)
    const slab=mesh(group,new T.BoxGeometry(2,.12,1.1),0,.96,0)
    const leg=mesh(group,new T.CylinderGeometry(.1,.12,.9),0,.45,0)
    return [slab,leg]
  }
  const [slab,leg]=table(0)
  const filter=clear(T,actor,guest)
  const update=()=>{
    camera.updateMatrixWorld()
    scene.updateMatrixWorld()
    filter.update(camera)
  }
  return {actor,guest,original,unrelated,slab,leg,filter,table,update}
}
test('garden table clears the view without touching the original material or interaction',()=>{
  const {actor,guest,original,unrelated,slab,leg,filter,update}=layout()
  const geo=slab.geometry,cast=leg.raycast,meta=leg.userData
  let disposals=0
  original.addEventListener('dispose',()=>assert.fail('shared material disposed'))
  update()
  const pair=[slab.material,leg.material]
  for(const m of pair){
    assert.notEqual(m,original)
    assert.ok(m.transparent&&m.opacity>0&&m.opacity<.25&&m.depthTest&&!m.depthWrite)
    m.addEventListener('dispose',()=>disposals++)
  }
  assert.notEqual(pair[0],pair[1])
  assert.equal(slab.geometry,geo)
  assert.equal(leg.raycast,cast)
  assert.equal(leg.userData,meta)
  assert.ok(slab.visible&&leg.visible)
  for(const m of [actor,guest,unrelated])assert.equal(m.material,original)
  assert.ok(!original.transparent&&original.opacity===1&&original.depthWrite)
  actor.position.x=3
  update()
  assert.equal(leg.material,original)
  assert.equal(slab.material,original)
  actor.position.set(0,.6,4)
  update()
  assert.equal(leg.material,original)
  actor.position.z=0
  update()
  assert.equal(slab.material,pair[0])
  assert.equal(leg.material,pair[1])
  filter.release()
  filter.release()
  assert.equal(disposals,2)
  assert.equal(leg.material,original)
  assert.equal(slab.material,original)
})
test('ambiguous, incomplete or externally replaced furniture is left alone',()=>{
  for(const state of ['hidden','multiple','elsewhere']){
    const {leg,slab,original,update,filter,table}=layout()
    if(state==='hidden')leg.visible=false
    if(state==='multiple')table(5)
    if(state==='elsewhere')leg.position.x=2
    update()
    assert.equal(slab.material,original)
    assert.equal(leg.material,original)
    filter.release()
  }
  const {slab,update,filter}=layout()
  update()
  const next=new T.MeshStandardMaterial()
  slab.material=next
  update()
  filter.release()
  assert.equal(slab.material,next)
})
