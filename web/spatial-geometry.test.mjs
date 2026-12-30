import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import {geometryGlb} from './spatial-geometry.mjs'

const resolve = createRequire(new URL('../tools/spatial/package.json',import.meta.url)).resolve
const {GLTFLoader} = await import(pathToFileURL(resolve('three/addons/loaders/GLTFLoader.js')))
const part = {profile:[[1,0],[1,0.25]],color:'#808080',metalness:0.75,roughness:0.45}
async function load(bytes) {
  assert.ok(Buffer.isBuffer(bytes))
  assert.equal(bytes.readUInt32LE(8),bytes.length)
  const data = bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.length)
  return (await new GLTFLoader().parseAsync(data,'')).scene.children
}

test('GLTFLoader reads the same Y-up geometry, materials, unit normals and UVs offline',async()=>{
  const design = {parts:[part,{...part,profile:[[0,-2],[1,-2],[2,2],[0,2]]}]}
  const glb = geometryGlb(design)
  assert.deepEqual(glb,geometryGlb(design))
  const meshes = await load(glb)
  assert.equal(meshes.length,2)
  const [{geometry:g,material:m},cap] = meshes
  assert.equal(m.side,2)
  assert.equal(m.color.getHexString(),'808080')
  assert.equal(m.metalness,part.metalness)
  assert.equal(m.roughness,part.roughness)
  assert.deepEqual(g.boundingBox.min.toArray(),[-1,0,-1])
  assert.deepEqual(g.boundingBox.max.toArray(),[1,0.25,1])
  assert.deepEqual(cap.geometry.boundingBox.min.toArray(),[-2,-2,-2])
  assert.deepEqual(cap.geometry.boundingBox.max.toArray(),[2,2,2])
  assert.equal(g.index.count,96*6)
  assert.equal(cap.geometry.index.count,96*12)
  for (const {geometry} of meshes) {
    const {normal,position,uv} = geometry.attributes
    assert.equal(normal.count,position.count)
    assert.equal(uv.count,position.count)
    assert.ok(uv.array.every(v=>v>=0 && v<=1))
    for(let i=0;i<normal.count;i++){
      const len = Math.hypot(normal.getX(i),normal.getY(i),normal.getZ(i))
      assert.ok(Math.abs(len-1)<1e-5)
    }
    assert.ok(geometry.index.array.every(i=>i<position.count))
  }
})

test('closed profile retains both inner and outer faces',async()=>{
  const [mesh] = await load(geometryGlb({parts:[{...part,
    profile:[[1,0],[1,1],[0.5,1],[0.5,0],[1,0]]}]}))
  assert.equal(mesh.geometry.index.count,96*24)
  assert.ok(mesh.geometry.attributes.normal.getZ(0)>0)
  assert.ok(mesh.geometry.attributes.normal.getZ(3)<0)
})

test('reject non-data fields, unsafe component counts, invalid surfaces and materials',()=>{
  const reject = v=>assert.throws(()=>geometryGlb(v),{code:'INVALID_GEOMETRY'})
  for(const v of [undefined,null,{},[],{parts:[]},{parts:[part],uri:'file:'},
      {parts:[null]},{parts:Array(33).fill(part)}]) reject(v)
  for(const change of [{source:'() => 42'},{color:'red'},{color:'#123456ff'},
    {metalness:NaN},{metalness:1.1},{roughness:-0.01},{roughness:'0.5'}])
    reject({parts:[{...part,...change}]})
  for(const profile of [[],[[1,0]],Array(97).fill([1,1]),[[1,0],[1,0]],
    [[0,0],[0,1]], [[1,0],[1,1],[1,0]],[[1,0],[-1,1]],[[1,0],[2.1,1]],
    [[1,0],[1,2.2]],[[1,0],[1,-Infinity]],[[1,0],[1,'1']],[[1,0],[1,1,2]]])
    reject({parts:[{...part,profile}]})
})
