// The author supplies data only. No paths, scripts, external textures or units
// conversions. Keep the Y axis and the shared origin of all submitted parts.
import {createRequire} from 'node:module'
const {LatheGeometry, Vector2, Color} = createRequire(
  new URL('../tools/spatial/package.json', import.meta.url))('three')

function check(ok) {
  if (!ok) throw Object.assign(Error('INVALID_GEOMETRY'), {code:'INVALID_GEOMETRY'})
}
function fields(obj, names) {
  check(obj && Object.getPrototypeOf(obj) === Object.prototype &&
    Object.keys(obj).length === names.length && names.every(k => Object.hasOwn(obj,k)))
}
const range = (n, min, max) => Number.isFinite(n) && n >= min && n <= max

function pointsFor(part) {
  fields(part, ['profile','color','metalness','roughness'])
  const {profile, color, metalness, roughness} = part
  check(typeof color === 'string' && /^#[a-fA-F0-9]{6}$/.test(color))
  check(range(metalness,0,1) && range(roughness,0,1))
  check(Array.isArray(profile) && range(profile.length,2,96))
  const points = []
  for (const pair of profile) {
    check(Array.isArray(pair) && pair.length === 2 && range(pair[0],0,2) && range(pair[1],-2,2))
    const p = new Vector2(Math.fround(pair[0]),Math.fround(pair[1]))
    check(!p.equals(points.at(-1) ?? {x:-1}))
    points.push(p)
  }
  check(points.some(p => p.x > 0))
  return points
}

function words(...values) {
  const bytes = Buffer.alloc(values.length * 4)
  values.forEach((n,i) => bytes.writeUInt32LE(n,i*4))
  return bytes
}

// A synchronous GLB subset for indexed, texture-free meshes. Three's browser
// GLTFExporter would require a global FileReader polyfill in a Node host.
export function geometryGlb(input) {
  fields(input,['parts'])
  const {parts} = input
  check(Array.isArray(parts) && range(parts.length,1,32))
  const profiles = Array.from(parts,pointsFor)
  const bufferViews=[], accessors=[], meshes=[], materials=[], nodes=[], chunks=[]
  let length=0
  function append(array,type,width,bounds={}) {
    const bytes = Buffer.from(array.buffer,array.byteOffset,array.byteLength)
    const pad = Buffer.alloc((4-bytes.length%4)%4)
    const bufferView = bufferViews.push({buffer:0,byteOffset:length,byteLength:bytes.length}) - 1
    chunks.push(bytes,pad)
    length += bytes.length + pad.length
    return accessors.push({bufferView,type,count:array.length/width,
      componentType:array instanceof Uint16Array ? 5123 : 5126,...bounds}) - 1
  }

  for (const [i,points] of profiles.entries()) {
    const g = new LatheGeometry(points,96)
    const {position,normal,uv} = g.attributes
    g.normalizeNormals() // the last meridian normal can have non-unit length
    for (let j=0; j<points.length; j++) {
      check(Math.hypot(normal.getX(j),normal.getY(j),normal.getZ(j)) > 0.99)
    }
    // Remove collapsed triangles where rings meet the rotation axis.
    const idx = g.index.array, triangles=[]
    for (let j=0; j<idx.length; j+=3) {
      const ring = idx[j] % points.length
      if (points[ring].x > 0) triangles.push(idx[j],idx[j+1],idx[j+2])
    }
    g.computeBoundingBox()
    const {min,max} = g.boundingBox
    const attributes = {
      POSITION:append(position.array,'VEC3',3,{min:min.toArray(),max:max.toArray()}),
      NORMAL:append(normal.array,'VEC3',3),
      TEXCOORD_0:append(uv.array,'VEC2',2),
    }
    const indices = append(new Uint16Array(triangles),'SCALAR',1)
    const {color,metalness,roughness} = parts[i]
    materials.push({doubleSided:true,pbrMetallicRoughness:{
      baseColorFactor:[...new Color(color).toArray(),1],
      metallicFactor:metalness,roughnessFactor:roughness,
    }})
    nodes.push({mesh:i})
    meshes.push({primitives:[{attributes,indices,material:i}]})
  }
  const json = JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:nodes.map((_,i)=>i)}],
    nodes,meshes,materials,buffers:[{byteLength:length}],bufferViews,accessors})
  const header = Buffer.from(json.padEnd(Math.ceil(json.length/4)*4,' '))
  return Buffer.concat([words(0x46546c67,2,28+header.length+length,header.length,0x4e4f534a),
    header,words(length,0x004e4942),...chunks])
}
