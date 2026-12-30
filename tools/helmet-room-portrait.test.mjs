import {test} from 'node:test'
import assert from 'node:assert/strict'
import * as T from './spatial/node_modules/three/build/three.module.js'
import {portraitPose,portraitShadows} from './helmet-room-portrait.mjs'

function setup(side=1){
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(45,16/9,.1,100)
  camera.position.setFromSphericalCoords(8,T.MathUtils.degToRad(90-42),T.MathUtils.degToRad(7))
  camera.lookAt(0,0,0)
  scene.add(camera)
  function figure(x,z,angle){
    const parent=new T.Group(),root=new T.Group()
    parent.rotation.y=angle
    parent.position.set(z,0,x)
    scene.add(parent)
    parent.add(root)
    root.position.copy(parent.worldToLocal(new T.Vector3(x,0,z)))
    const body=new T.Mesh(new T.BoxGeometry(.4,1.3,.38))
    body.position.y=.65
    root.add(body)
    return root
  }
  const actor=figure(-.25*side,-.65,.7),guest=figure(.25*side,.65,-.45)
  actor.scale.setScalar(.85)
  scene.updateMatrixWorld(true)
  guest.matrixAutoUpdate=false
  const nodes=[]
  scene.traverse(node=>nodes.push(node))
  const coords=o=>[...o.position,...o.quaternion,...o.scale]
  const snapshot=()=>nodes.map(o=>[...coords(o),...o.matrix.elements,...o.matrixWorld.elements,
    o.matrixAutoUpdate,o.matrixWorldAutoUpdate,o.parent?.uuid])
  const original=snapshot()
  const pose=portraitPose(T,actor,guest,camera)
  function draw(){
    scene.updateMatrixWorld(true)
    for(const [i,node] of nodes.entries()){
      assert.deepEqual(coords(node),original[i].slice(0,coords(node).length))
      assert.ok(node.matrixWorld.elements.every(Number.isFinite))
    }
  }
  return {actor,guest,camera,pose,draw,restored:()=>assert.deepEqual(snapshot(),original)}
}

for(const side of [1,-1])test('the figures face inwards with the actor on the '+(side===1?'left':'right'),()=>{
  const {actor,guest,camera,pose,draw,restored}=setup(side)
  assert.equal(pose(0,()=>{draw();restored();return true}),true)
  restored()
  assert.equal(pose(.5,()=>{draw();return true}),true)
  restored()
  const right=new T.Vector3().setFromMatrixColumn(camera.matrixWorld,0).normalize()
  const toward=right.clone().cross(new T.Vector3(0,1,0))
  const result={}
  assert.equal(pose(1,function(){
    assert.equal(arguments.length,0)
    draw()
    const delta=new T.Vector3().setFromMatrixPosition(guest.matrixWorld)
      .sub(new T.Vector3().setFromMatrixPosition(actor.matrixWorld))
    assert.ok(side*delta.dot(right)>0)
    assert.ok(Math.abs(delta.dot(toward))<1e-6)
    const a=new T.Vector3(1,0,0).transformDirection(actor.matrixWorld)
    const b=new T.Vector3(0,0,1).transformDirection(guest.matrixWorld)
    assert.ok(a.dot(toward)>0&&b.dot(toward)>0)
    assert.ok(side*a.dot(right)>0&&side*b.dot(right)<0)
    const projection=new T.Matrix4().multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse)
    const bounds=root=>{
      const mesh=root.children[0]
      mesh.geometry.computeBoundingBox()
      return mesh.geometry.boundingBox.clone().applyMatrix4(projection.clone().multiply(mesh.matrixWorld))
    }
    const [left,rightmost]=side===1?[actor,guest]:[guest,actor]
    assert.ok(bounds(left).max.x<bounds(rightmost).min.x)
    return result
  }),result)
  restored()
})

test('a failed draw restores both model hierarchies and propagates the same error',()=>{
  const {pose,draw,restored}=setup()
  const failure=new Error('draw failed')
  assert.throws(()=>pose(1,()=>{draw();throw failure}),error=>error===failure)
  restored()
})

test('contact follows the feet, ignores a wide sleeve and releases the shared resources',()=>{
  const {actor,guest,camera,pose,draw}=setup()
  const scene=actor.parent.parent
  // This sleeve moves the full box centre, but none of the sole vertices.
  const sleeve=new T.Mesh(new T.BoxGeometry(1,.12,.12))
  sleeve.position.set(.8,.85,0)
  actor.add(sleeve)
  scene.updateMatrixWorld(true)
  const shade=portraitShadows(T,actor,guest,camera)
  const prior=scene.children.slice()
  const ref=new T.Vector3(),p=new T.Vector3()
  let leases,geometry,material
  const bare=()=>assert.deepEqual(scene.children.map(x=>x.uuid),prior.map(x=>x.uuid))
  const check=mix=>pose(mix,()=>shade.paint(scene,mix,()=>{
    draw()
    const shadows=scene.children.find(o=>!prior.includes(o)).children
    assert.equal(shadows.length,2)
    assert.equal(shadows[0].geometry,shadows[1].geometry)
    assert.equal(shadows[0].material,shadows[1].material)
    if(!leases){
      geometry=shadows[0].geometry
      material=shadows[0].material
      leases=[0,0,0]
      ;[geometry,material,material.map].forEach((obj,i)=>
        obj.addEventListener('dispose',()=>leases[i]++))
      const {data,width}=material.map.image
      const alpha=x=>data[4*(width*width/2+x)+3]
      assert.equal(alpha(0),0)
      assert.ok(alpha(width/4)>0&&alpha(width/4)<alpha(width/2))
    }
    assert.ok(material.opacity>0&&material.opacity<1&&material.depthTest&&!material.depthWrite)
    for(const [i,shape] of shadows.entries()){
      assert.equal(shape.material,material)
      ref.setFromMatrixPosition([actor,guest][i].matrixWorld)
      p.setFromMatrixPosition(shape.matrixWorld)
      assert.ok(Math.hypot(ref.x-p.x,ref.z-p.z)<1e-6)
      assert.ok(p.y>=ref.y&&p.y-ref.y<.02)
      assert.ok(new T.Vector3(0,0,1).transformDirection(shape.matrixWorld).y>.9999)
      const ray=new T.Raycaster(p.clone().add(new T.Vector3(0,1,0)),new T.Vector3(0,-1,0))
      assert.equal(ray.intersectObject(shape).length,0)
    }
    return material.opacity
  }))
  shade.paint(scene,0,bare)
  const alpha=check(.5)
  bare()
  assert.ok(check(1)>alpha)
  bare()
  assert.throws(()=>shade.paint(scene,1,()=>{throw Error('draw')}),/draw/)
  bare()
  shade.dispose()
  shade.dispose()
  assert.deepEqual(leases,[1,1,1])
  shade.paint(scene,1,bare)
})

test('a depth-writing lawn above the base takes precedence over the original foot plane',()=>{
  const {actor,guest,camera,pose}=setup()
  const scene=actor.parent.parent,bed=new T.Group()
  bed.renderOrder=6
  scene.add(bed)
  const map=new T.Texture()
  function ground(y,wide,settings={}){
    const tile=new T.Mesh(new T.PlaneGeometry(wide,wide),
      new T.MeshBasicMaterial({map,transparent:true,...settings}))
    tile.rotation.x=-Math.PI/2
    tile.position.y=y
    bed.add(tile)
    return tile
  }
  ground(0,12,{transparent:false})
  const lawn=ground(.035,12)
  ground(.12,12,{depthWrite:false})
  ground(.14,.1)
  ground(.85,12)
  ground(.15,5).position.x=8
  scene.updateMatrixWorld(true)
  const shade=portraitShadows(T,actor,guest,camera)
  const count=scene.children.length
  pose(1,()=>shade.paint(scene,1,()=>{
    scene.updateMatrixWorld(true)
    const layer=scene.children.at(-1)
    assert.ok(layer.renderOrder>bed.renderOrder)
    assert.equal(layer.children.length,2)
    for(const patch of layer.children){
      const y=new T.Vector3().setFromMatrixPosition(patch.matrixWorld).y
      assert.ok(y>lawn.position.y&&y<.045)
      assert.ok(patch.material.depthTest&&!patch.material.depthWrite)
    }
  }))
  assert.equal(scene.children.length,count)
  assert.ok(lawn.material.depthWrite)
  shade.dispose()
})
