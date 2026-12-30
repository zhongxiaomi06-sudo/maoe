// Synthetic TypeScript for both the scene and scope checks. Never evaluate it.
import test from 'node:test'
import assert from 'node:assert/strict'
import {inspectScope} from './helmet-room-scope.mjs'
import {inspectRoom} from './helmet-room-scene.mjs'
import {sceneFixture} from './helmet-room-scene.test.mjs'

export function scopeFixture(table){
  const lines=[]
  function add(name,args='',repeat=1){
    for(let i=0;i<repeat;i++)lines.push('new base.'+name+'('+args+')')
  }
  add('Scene')
  add('Color','0',6)
  add('PerspectiveCamera','1,2,3,4')
  add('WebGLRenderer','{}')
  lines.push('base.pixelRatio')
  add('AmbientLight','1,2')
  add('DirectionalLight','1,2',2)
  add('Group','',3)
  add('BoxGeometry','1,2,3',5)
  add('MeshStandardMaterial','{}',9)
  add('Mesh','a,b',11)
  add('SphereGeometry','1,2,3',2)
  add('MeshBasicMaterial','{}',3)
  add('TextureLoader')
  for(let i=0;i<7;i++)lines.push('base.RepeatWrapping')
  add('PlaneGeometry','1,2',2)
  add('CylinderGeometry','1,2,3,4')
  add('CapsuleGeometry','1,2,3,4')
  add('GLTFLoader','',2)
  add('Box3','',2)
  add('Vector3','',3)
  add('Vector3','1,2,3')
  add('AnimationMixer','a')
  add('Raycaster')
  add('Vector2')
  add('Plane','1,2')
  return sceneFixture(table).replace('const row=',';'+lines.join(';\n  ')+';\n  const row=')
    .replace('t:()=>4','t:()=>base.dispose()')
}

if(import.meta.main){
  const table={names:['tiles','panels','meshes'],keys:[10,2,2].map(n=>
    Array.from({length:n},(_,i)=>'k'+i))}
  const src=scopeFixture(table)
  const result={accesses:71,constructors:23,constants:1,host:2,returned:1}
  function edit(from,to){
    assert.ok(src.includes(from))
    return src.replace(from,to)
  }
  function insert(text){return edit('const row=',text+';const row=')}
  function reject(text){
    assert.throws(()=>inspectScope(text),e=>e.constructor===Error&&/^ROOM_SCOPE_[A-Z_]+$/.test(e.message))
  }

  test('T108 still accepts the fixture, T109 counts kinds and overloads independently',()=>{
    assert.equal(inspectRoom(src,table).imports,6)
    assert.deepEqual(inspectScope(src),result)
    assert.deepEqual(inspectScope(src.replaceAll('base','alternate')),result)
    assert.deepEqual(inspectScope(insert('const obj={base:0};void obj.base')),result)
    assert.deepEqual(inspectScope(insert('function nested(base){return base.anything}')),result)
    assert.deepEqual(inspectScope(insert('const copy=()=>{const base={};return base}')),result)
    assert.deepEqual(inspectScope(edit('new base.Scene()','(()=>new base.Scene())()')),result)
  })
  test('syntactic counts cannot substitute for resolved values',()=>{
    for(const replacement of ['new foreign.Scene()','(base=>new base.Scene())(a)',
      '(()=>{const base=a;return new base.Scene()})()',
      '(()=>{return new base.Scene();var base})()','other.base.Scene()',
      'new base.SceneAlias()','new base.Scene(1)','base.Scene()','new (base.Scene)()',
      'new base["Scene"]()','new base.Scene();new base.Scene()'])reject(edit('new base.Scene()',replacement))
    reject(edit('const base=openScope','const openScope=f;const base=openScope'))
    reject(edit('const base=openScope','const base=helper'))
    reject(edit('const base=openScope','const base=()=>openScope'))
    reject(edit('new base.Scene();\n  new base.Color(0)','new base.Color(0);\n  new base.Scene()'))
    reject(edit('new base.Vector3(1,2,3)','new base.Vector3()'))
    reject(edit('new base.Vector3()','new base.Vector3(1,2,3)'))
    reject(edit('new base.Vector3()','new base.Vector3(1,2)'))
    reject(edit('new base.Color(0)','new base.Color(...xs)'))
    reject(edit('new base.Mesh(a,b);',''))
  })
  test('only the terminal first shorthand returns the scope',()=>{
    for(const s of ['const copy=base','const {Scene}=base','leak(base)','base={}',
      'const x={base}','const x={other:base}','type X=typeof base.Scene',
      'const other=base.dispose','const ctor=base.Mesh','base.unknown','base.dispose()',
      'base.pixelRatio','delete base.RepeatWrapping'])reject(insert(s))
    reject(edit('{base,row','{row,base'))
    reject(edit('{base,row','{base:base,row'))
    reject(edit('{base,row','{other,row'))
    reject(edit('t:()=>base.dispose()}','t:()=>base.dispose()};return null'))
  })
  test('constants and host calls cannot be written, invoked indirectly or changed',()=>{
    for(const s of ['base?.pixelRatio','base[key]','base.pixelRatio++',
      '(base.pixelRatio as any)=1','delete (base.pixelRatio!)','[base.pixelRatio]=arr',
      '({a:base.pixelRatio}=obj)','base.pixelRatio()','base.pixelRatio.value',
      'base.pixelRatio+=1','base.RepeatWrapping'])reject(edit('base.pixelRatio',s))
    for(const s of ['base.dispose(1)','base?.dispose()','base.dispose?.()',
      'base.dispose.call(null)','new base.dispose()','base.dispose','foreign.dispose()'])
      reject(edit('base.dispose()',s))
    for(const bad of [null,{},'','invalid PRIVATE_SOURCE ???',sceneFixture(table)])reject(bad)
  })
}
