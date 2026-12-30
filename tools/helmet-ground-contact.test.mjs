// The expression runs only on synthetic geometry from the pinned Three core.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync,lstatSync} from 'node:fs'
import {join,isAbsolute} from 'node:path'
import {runInThisContext} from 'node:vm'

const source=readFileSync(new URL('./helmet-ground-contact.js',import.meta.url),'utf8')
const contact=runInThisContext('('+source+')')
const yes={hit:true,above:true,upward:true,consistent:true}
const no={hit:false,above:false,upward:false,consistent:false}
const dir=process.env.MAOE_PINNED_LIBRARY

test('single expression with no module entry point',()=>{
  assert.equal(typeof contact,'function')
  assert.equal(contact.length,3)
  assert.throws(()=>contact(null,null,null),/^Error: GROUND_RUNTIME$/)
})

test('pinned r187 static triangle support',{skip:!dir},async t=>{
  assert.ok(isAbsolute(dir)&&lstatSync(dir).isDirectory()&&lstatSync(join(dir,'build')).isDirectory())
  const path=join(dir,'build/three.core.js')
  assert.ok(lstatSync(path).isFile())
  const bytes=readFileSync(path)
  assert.ok(createHash('sha256').update(bytes).digest('hex')===
    '613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578')
  const core=await import('data:text/javascript;base64,'+bytes.toString('base64'))
  const {Group,Mesh,Vector3,Matrix3,Raycaster}=core
  const lib=Object.freeze({Group,Mesh,Vector3,Matrix3,Raycaster})
  const point=(x=0,y=2,z=0)=>new Vector3(x,y,z)
  const sample=(g,x,y,z)=>contact(lib,g,point(x,y,z))
  function triangle(y=0,side=core.FrontSide,flip=false){
    const g=new core.BufferGeometry()
    const attribute=a=>new core.BufferAttribute(new Float32Array(a),3)
    g.setAttribute('position',attribute([-1,0,-1, 0,0,1, 1,0,-1]))
    g.setAttribute('normal',attribute([0,1,0, 0,1,0, 0,1,0]))
    g.setIndex(new core.BufferAttribute(new Uint32Array(flip?[2,1,0]:[0,1,2]),1))
    g.computeBoundingBox()
    g.computeBoundingSphere()
    const m=new Mesh(g,new core.MeshBasicMaterial({side}))
    m.position.y=y
    return m
  }
  await t.test('exact point, edge, zero distance, outside and below',()=>{
    const g=new Group().add(triangle())
    assert.deepEqual(sample(g),yes)
    assert.deepEqual(sample(g,0,2,1),yes)
    assert.deepEqual(sample(g,0,0),{...yes,above:false})
    assert.deepEqual(sample(g,0,2,1.01),no)
    assert.deepEqual(sample(g,0,-2),no)
  })
  await t.test('side, winding and nearest depth, independent of vertex normals',()=>{
    const m=triangle(1,core.FrontSide,true),g=new Group().add(m)
    assert.deepEqual(sample(g),no)
    m.material.side=core.BackSide
    assert.deepEqual(sample(g),{...yes,upward:false})
    m.material.side=core.DoubleSide
    g.add(triangle())
    assert.deepEqual(sample(g),{...yes,upward:false})
    m.position.y=-1
    assert.deepEqual(sample(g),yes)
    const up=triangle(1,core.BackSide)
    assert.deepEqual(sample(new Group().add(up)),no)
  })
  await t.test('only direct visible material and mesh within drawn range',()=>{
    const a=triangle(),b=triangle(),c=triangle()
    a.visible=false
    b.material.visible=false
    c.geometry.setDrawRange(0,0)
    const g=new Group().add(a,b,c,new Group().add(triangle()))
    assert.deepEqual(sample(g),no)
    c.geometry.setDrawRange(0,3)
    c.layers.set(3)
    assert.deepEqual(sample(g),yes)
  })
  await t.test('world rotation and translation, scaling and immutable data',()=>{
    const m=triangle(),g=new Group().add(m)
    m.rotation.x=Math.PI/6
    m.position.set(1,2,3)
    m.scale.set(1,2,0.75)
    g.position.set(11,12,13)
    g.rotation.y=Math.PI/2
    const origin=point(14,18,12)
    const data=m.geometry
    const before=JSON.stringify([origin,data.toJSON(),data.boundingBox,m.material.side])
    assert.deepEqual(contact(lib,g,origin),yes)
    assert.equal(JSON.stringify([origin,data.toJSON(),data.boundingBox,m.material.side]),before)
    assert.deepEqual(sample(g),no)
    m.rotation.x=Math.PI
    m.material.side=core.DoubleSide
    assert.deepEqual(contact(lib,g,origin),{...yes,upward:false})
  })
  await t.test('degenerate face does not establish support',()=>{
    const m=triangle(),g=new Group().add(m)
    m.geometry.index.array[2]=1
    assert.deepEqual(sample(g),no)
  })
  await t.test('reject invalid origin, missing bounds, malformed draw and singular transform',()=>{
    const m=triangle(),g=new Group().add(m)
    assert.throws(()=>sample(g,NaN),/^Error: GROUND_INPUT$/)
    const sphere=m.geometry.boundingSphere
    m.geometry.boundingSphere=null
    assert.throws(()=>sample(g),/^Error: GROUND_MESH$/)
    assert.equal(m.geometry.boundingSphere,null)
    m.geometry.boundingSphere=sphere
    m.geometry.setDrawRange(1,3)
    assert.throws(()=>sample(g),/^Error: GROUND_INDEX$/)
    m.geometry.setDrawRange(0,3)
    m.scale.y=0
    assert.throws(()=>sample(g),/^Error: GROUND_MATRIX$/)
  })
  await t.test('inconsistent hit records raise only classified errors',()=>{
    const g=new Group().add(triangle())
    function corrupt(edit,code){
      class Broken extends Raycaster {
        intersectObject(obj,recursive,target){
          const [hit]=super.intersectObject(obj,recursive)
          edit(hit)
          target.push(hit)
          return target
        }
      }
      assert.throws(()=>contact({...lib,Raycaster:Broken},g,point()),
        err=>err.message==='GROUND_'+code)
    }
    corrupt(h=>{h.distance=NaN},'HIT')
    corrupt(h=>{h.faceIndex=1},'INDEX')
    corrupt(h=>{h.face.a=2},'INDEX')
    corrupt(h=>{h.face.normal.negate()},'NORMAL')
    corrupt(h=>{h.normal.y=Infinity},'NORMAL')
    corrupt(h=>{h.distance=1},'POINT')
    corrupt(h=>{h.point.x+=0.1},'POINT')
    corrupt(h=>{h.barycoord.set(1,0,0)},'POINT')
  })
})
