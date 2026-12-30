// Only this synthetic mount is transpiled and run. No real scene or browser is used.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'
import {runInNewContext} from 'node:vm'
import ts from '../web/node_modules/typescript/lib/typescript.js'
import {fitPlane} from './helmet-plane.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const group='const knob=new three.Group();'
const position='knob.position.set(0,0,5);'
const result='return {x:hit.x-knob.position.x,y:hit.y-knob.position.y};'
const down='down:(x,y)=>project(x,y)'
const move='move:(x,y)=>project(x,y)'

// Re-pin even the malformed variants, so structural refusals cannot pass on stale hashes.
function fixture(options={}){
  const g=options.group??group, p=options.position??position, r=options.result??result
  const source=[
    '/* 合成舞台 🧭 */',
    'export function mount(three){',
    '  /* 固定声明 */ '+g,
    '  '+p,
    '  '+(options.extra??''),
    '  function project(x:number,y:number){',
    '    const hit={x,y};',
    '    if(x<0)return null;',
    '    '+(options.before??''),
    '    /* 逆变换 */ '+r,
    '  }',
    '  return {'+[options.down??down,options.move??move,'knob'].filter(Boolean).join(',')+'};',
    '}',
  ].join('\r\n')
  const rule={sceneSha256:sha(source),groupSha256:sha(g),positionSha256:sha(p),returnSha256:sha(r),
    center:[0,0,5],scale:0.25,down:2}
  return {source,rule}
}
function refuse(options){
  const {source,rule}=fixture(options)
  assert.throws(()=>fitPlane(source,rule),/PLANE_/,JSON.stringify(options))
}

function mount(source,types={},globals={}){
  const runtime=ts.transpile(source,{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS})
  const exports={}
  class Group{
    constructor(){
      this.position={set(x,y,z){Object.assign(this,{x,y,z});return this}}
      this.rotation={z:0}
      this.children=[]
      this.scales=[]
      this.scale={setScalar:n=>{this.scales.push(n);return this.scale}}
    }
    add(...children){for(const child of children){this.children.push(child);child.parent=this}return this}
  }
  runInNewContext(runtime,{exports,...globals},{timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  return exports.mount({Group,...types})
}

test('one local scale and the same inverse for press and motion, preserving null',()=>{
  const {source,rule}=fixture(), original=structuredClone(rule)
  const fitted=fitPlane(source,rule)
  assert.deepEqual(rule,original)
  assert.equal(fitPlane(source,rule),fitted)
  assert.ok(fitted.startsWith('/* 合成舞台 🧭 */\r\n'))
  assert.ok(fitted.includes('/* 逆变换 */'))
  const before=mount(source),after=mount(fitted)
  const xyz=({knob:{position:{x,y,z}}})=>[x,y,z]
  assert.deepEqual(xyz(before),[0,0,5])
  assert.deepEqual(before.knob.scales,[])
  assert.deepEqual(xyz(after),[0,-2,5])
  assert.deepEqual(after.knob.scales,[0.25])
  for(const action of ['down','move']){
    for(const [x,y] of [[0,0],[4,8],[1.5,-7.25],[12.125,3.25]]){
      const local=before[action](x,y)
      const transformed=after[action](x*0.25,y*0.25-2)
      assert.deepEqual({...local},{x,y})
      assert.deepEqual({...transformed},{x,y})
    }
    assert.equal(after[action](-1,-2),null)
  }
  assert.deepEqual(xyz(after),[0,-2,5])
  assert.deepEqual(after.knob.scales,[0.25])
  assert.throws(()=>fitPlane(fitted,{...rule,sceneSha256:sha(fitted)}),/PLANE_/)
})

test('a nonzero origin preserves depth and the original local thresholds',()=>{
  const {source,rule}=fixture({position:'knob.position.set(4,-1,7);'})
  const fitted=fitPlane(source,{...rule,center:[4,-1,7],down:1.5,scale:0.5})
  const {knob,move,down}=mount(fitted)
  const {x,y,z}=knob.position
  assert.deepEqual([x,y,z],[4,-2.5,7])
  assert.deepEqual(knob.scales,[0.5])
  for(const project of [move,down]){
    assert.deepEqual({...project(4,-2.5)},{x:0,y:0})
    assert.deepEqual({...project(3,-1)},{x:-2,y:3})
    assert.deepEqual({...project(5,-4)},{x:2,y:-3})
  }
})

test('existing rotation, parent link and child attachment retain their own transforms',()=>{
  const extra=[
    'const parent=new three.Group();',
    'const child=new three.Group();',
    'knob.rotation.z=-0.75;',
    'knob.add(child);',
    'parent.add(knob);',
  ].join('\r\n  ')
  const {source,rule}=fixture({extra})
  const fitted=fitPlane(source,rule)
  assert.ok(fitted.includes(extra))
  const {knob,down,move}=mount(fitted)
  assert.equal(knob.rotation.z,-0.75)
  assert.deepEqual(knob.scales,[0.25])
  assert.equal(knob.parent.children.length,1)
  assert.equal(knob.parent.children[0],knob)
  assert.equal(knob.children.length,1)
  assert.equal(knob.children[0].parent,knob)
  for(const other of [knob.parent,knob.children[0]]){
    assert.equal(other.rotation.z,0)
    assert.deepEqual(other.scales,[])
  }
  for(const project of [down,move])assert.deepEqual({...project(1,-1.5)},{x:4,y:2})
})

test('pins cover exact source bytes and complete statements, excluding leading trivia',()=>{
  const {source,rule}=fixture()
  for(const name of ['sceneSha256','groupSha256','positionSha256','returnSha256']){
    assert.throws(()=>fitPlane(source,{...rule,[name]:'f'.repeat(64)}),/PLANE_/)
    const missing={...rule}
    delete missing[name]
    assert.throws(()=>fitPlane(source,missing),/PLANE_/)
  }
  for(const changed of [source.replace('🧭',''),source.replaceAll('\r\n','\n'),source+' ']){
    assert.throws(()=>fitPlane(changed,rule),/PLANE_/)
  }
  for(const change of [
    {groupSha256:sha('/* 固定声明 */ '+group)},{positionSha256:sha(position.slice(0,-1))},
    {returnSha256:sha(result.slice(0,-1))},{returnSha256:rule.positionSha256},
    {center:[1,0,5]},{center:[0,0,5,0]},{scale:0},{scale:NaN},{scale:1.1},{down:Infinity},
    {down:-0.1},{extra:true},
  ])assert.throws(()=>fitPlane(source,{...rule,...change}),/PLANE_/)
})

test('axis, receiver, return shape and call arity cannot be changed by re-pinning',()=>{
  for(const options of [
    {group:'let knob=new three.Group();'},
    {group:'const knob=new three.Group(1);'},
    {position:'knob.position.set(0,0,5,1);'},
    {position:'knob.position.set(0,0,6);'},
    {position:'knob.position.set(0,0,readZ());'},
    {position:'knob.position.set?.(0,0,5);'},
    {result:result.replace('position.y','position.x')},
    {result:result.replace('hit.x','hit.y')},
    {result:result.replace('hit.y','other.y')},
    {result:result.replace('hit.x-','hit.x+')},
    {result:result.replace('position.x','position["x"]')},
    {result:result.replace('};',',z:hit.z};')},
    {down:''},{move:''},
    {extra:'project(2,3);'},
    {move:'move:(x,y)=>project?.(x,y)'},
    {move:'move:(x,y)=>project(x,...[y])'},
    {down:'down:(x,y)=>project(x,y,1)'},
    {move:'move:(x,y)=>project(x)'},
  ])refuse(options)
})

test('other transforms, hidden receivers and shadowed calls fail closed',()=>{
  for(const extra of [
    group,position,
    'knob.scale.setScalar(2);',
    'knob.scale.y=0.5;',
    'knob.position.x+=1;',
    'knob.position.y++;',
    'knob.position.set(0,0,4);',
    'knob["position"].y=7;',
    'const alias=knob.position;alias.x=9;',
    'const scale=knob.scale;scale.setScalar(2);',
    'const hidden=project;',
    'project=()=>null;',
  ])refuse({extra})
  for(const options of [
    {before:'const knob=new three.Group();'},
    {before:'const knob={position:hit};'},
    {before:'if(y<0)return hit;'},
    {before:'hit={x:y,y:x};'},
    {move:'move:(x,y)=>{const project=(a,b)=>null;return project(x,y)}'},
    {down:'down:(x,y)=>{const hidden=project;return hidden(x,y)}'},
  ])refuse(options)
})

test('group and contact aliases, destructuring and component writes are rejected',()=>{
  for(const extra of [
    'const hidden=knob;hidden.scale.setScalar(2);',
    'const {position}=knob;position.x++;',
    'const {scale:hidden}=knob;hidden.setScalar(2);',
  ])refuse({extra})
  for(const before of [
    'const alias=hit;alias.y=1;',
    'const {x:first}=hit;',
    'hit.x+=1;',
    'hit.y++;',
  ])refuse({before})
})

const plane='const ground=new three.Plane(new three.Vector3(0,0,1),-knob.position.z);'
const ray='const picker=new three.Raycaster();'
const point='const hit=new three.Vector3();'
const intersect='if(!picker.ray.intersectPlane(ground,hit))return null;'
function depthFixture(options={}){
  const {source,rule}=fixture({extra:options.outer??ray})
  const decl=options.plane??plane
  const body=[
    options.pre??'',
    'picker.setFromCamera({x,y});',
    decl,options.point??point,options.check??intersect,
    options.after??'',
  ].join('\r\n    ')
  const scene=source.replace('const hit={x,y};\r\n    if(x<0)return null;',body)
  return {source:scene,rule:{...rule,sceneSha256:sha(scene),depthSha256:sha(decl),
    down:-1.5,forward:2.5}}
}
function refuseDepth(options){
  const {source,rule}=depthFixture(options)
  assert.throws(()=>fitPlane(source,rule),/PLANE_/,JSON.stringify(options))
}

test('legacy output stays byte-exact and the extended rule changes only the additional Z literal',()=>{
  const {source,rule}=depthFixture()
  const {depthSha256,forward,...legacy}=rule
  const expected=source.replace(position,'knob.position.set(0,-2,5);;knob.scale.setScalar(0.25);')
    .replace(result,'return {x:(hit.x-knob.position.x)/0.25,y:(hit.y-knob.position.y)/0.25};')
  assert.equal(fitPlane(source,{...legacy,down:2}),expected)
  assert.equal(fitPlane(source,{...rule,down:2}),expected.replace('set(0,-2,5)','set(0,-2,7.5)'))
  const fitted=fitPlane(source,rule)
  assert.equal(fitted,expected.replace('set(0,-2,5)','set(0,1.5,7.5)'))
  const depths=[]
  class Vector3{
    constructor(x,y,z){Object.assign(this,{x,y,z})}
  }
  class Plane{
    constructor(normal,offset){Object.assign(this,{normal,offset})}
  }
  class Raycaster{
    setFromCamera({x,y}){
      this.ray={intersectPlane({normal,offset},out){
        assert.deepEqual({...normal},{x:0,y:0,z:1})
        depths.push(-offset)
        if(x<0)return null
        return Object.assign(out,{x,y,z:-offset})
      }}
    }
  }
  const model=mount(fitted,{Vector3,Plane,Raycaster})
  assert.equal(model.knob.position.z,7.5)
  for(const action of ['down','move']){
    assert.deepEqual({...model[action](1,2.5)},{x:4,y:4})
    assert.equal(model[action](-1,0),null)
  }
  assert.deepEqual(depths,[7.5,7.5,7.5,7.5])
})

test('local constant ray and direct block miss retain the original ray setup',()=>{
  const {source,rule}=depthFixture({outer:'knob.rotation.z=-0.75;',pre:ray,
    check:intersect.replace('return null;','{return null;}')})
  const fitted=fitPlane(source,rule)
  assert.ok(fitted.includes(ray+'\r\n    picker.setFromCamera({x,y});'))
  assert.ok(fitted.includes('knob.rotation.z=-0.75;'))
})

test('depth seal and forward distance are indivisible, bounded and pinned to the full statement',()=>{
  const {source,rule}=depthFixture()
  for(const key of ['depthSha256','forward']){
    const reduced={...rule}
    delete reduced[key]
    assert.throws(()=>fitPlane(source,reduced),/PLANE_/)
  }
  for(const patch of [
    {extra:true},{depthSha256:rule.returnSha256},{depthSha256:sha(plane.slice(0,-1))},
    {depthSha256:sha(plane).toUpperCase()},{forward:0},{forward:-1},{forward:'2'},
    {forward:1e6+1},{forward:1e6},{forward:Infinity},{forward:NaN},{forward:Number.MIN_VALUE},
    {down:-1e6-1},{down:1e6+1},{down:-Infinity},
  ])assert.throws(()=>fitPlane(source,{...rule,...patch}),/PLANE_/)
  const shifted=source.replace(position,'knob.position.set(0,1,5);')
  const shiftedRule={...rule,sceneSha256:sha(shifted),positionSha256:sha('knob.position.set(0,1,5);'),
    down:-1e6,center:[0,1,5]}
  assert.throws(()=>fitPlane(shifted,shiftedRule),/PLANE_RANGE/)
  assert.ok(fitPlane(source,{...rule,forward:999995,down:-1e6}).includes('set(0,1000000,1000000)'))
})

test('re-pinned fixed depth, shadowed constructors and side effects cannot substitute for the plane',()=>{
  for(const changed of [
    plane.replace('const','let'),plane.replace('-knob.position.z','-5'),
    plane.replace('-knob.position.z','-knob.position.x'),plane.replace('-knob','knob'),
    plane.replace('-knob','-other'),plane.replace('0,0,1','0,1,0'),
    plane.replace('0,0,1','0,0,(effect(),1)'),plane.replace('three.Vector3','other.Vector3'),
    plane.replace('three.Plane','other.Plane'),plane.replace('position.z','position["z"]'),
    plane.replace('position.z','position.z++'),plane.replace('position.z','position.z,sideEffect()'),
    plane.replace(';',',second=effect();'),
  ])refuseDepth({plane:changed})
  for(const pre of ['const three=other;','const knob=other;','const picker=other;',
    'delete knob.position.z;','(knob as any).position.set(0,0,5);','(knob).scale.setScalar(1);'])
    refuseDepth({pre})
  refuseDepth({plane:'if(x){'+plane+'}'})
  for(const changed of [
    point.replace('const','let'),point.replace('three','other'),point.replace('()','(x,y,0)'),
    'const hit={x,y};',
  ])refuseDepth({point:changed})
})

test('only the sealed plane and returned vector may be consumed by the direct intersection',()=>{
  for(const changed of [
    'if(x<0)return null;',intersect.replace('ground','unused'),intersect.replace('hit','unused'),
    intersect.replace('ground,hit','hit,ground'),intersect.replace('!',''),
    intersect.replace('!','!other||!'),'if(!(sideEffect(),picker.ray.intersectPlane(ground,hit)))return null;',
    intersect.replace('ray.','ray?.'),intersect.replace('ray.',''),
    intersect.replace('Plane(','Plane?.('),intersect.replace('return null;','{effect();return null;}'),
    'if(false){'+intersect+'}',intersect+'else effect();',
  ])refuseDepth({check:changed})
  for(const after of [
    'mutate(ground);','const alias=ground;','ground.constant=-5;','ground.normal.z=2;',
    'mutate(hit);','hit.add(delta);','const alias=hit;','hit.x++;','delete hit.y;',
    'picker.ray.intersectPlane(ground,hit);','picker.ray=another;','picker.ray.intersectPlane=stub;',
    'const alias=picker.ray;','Object.assign(picker.ray,{intersectPlane:stub});','three.Plane=stub;',
  ])refuseDepth({after})
  for(const outer of ['',ray.replace('const','let'),ray.replace('const','var')])
    refuseDepth({outer})
})

const fog='scene.fog=new three.FogExp2(0x123456,0.05);'
const helper='function keep<T extends {dispose():void}>(value:T):T{cache.push(value);return value;}'
const sphere='const shared=keep(new three.SphereGeometry(0.52,20,16));'
const cone='const pointy=keep(new three.ConeGeometry(0.13,0.3,10));'
const loop=[
  'for(let i=0;i<3;i++){',
  '  const flock=new three.Group();',
  '  const body=new three.Mesh(shared,material);',
  '  const bill=new three.Mesh(pointy,material);',
  '  flock.add(body,bill);',
  '  flock.position.set(i,2,3);',
  '  flock.scale.setScalar(0.8);',
  '  /* 入场 */ scene.add(flock);',
  '}',
].join('\r\n')
function decorFixture(changes={}){
  const f=changes.fog??fog,l=changes.loop??loop,r=changes.helper??helper
  const outer=[
    ray,changes.cache??'const cache: Array<{dispose():void}>=[];',r,
    changes.scene??'const scene=new three.Scene();',changes.before??'',f,
    changes.sphere??sphere,changes.cone??cone,
    'const material=keep(new three.MeshStandardMaterial());',l,
    'function recolor(){scene.fog.color.set(0x654321)}',
    'function dispose(){for(const value of cache)value.dispose()}',
    changes.after??'',
  ].join('\r\n  ')
  const {source:text,rule}=depthFixture({outer})
  const source=text.replace(',knob};',',recolor,dispose,knob};')
  return {source,rule:{...rule,sceneSha256:sha(source),
    decor:{fogSha256:sha(f),loopSha256:sha(l),retainSha256:sha(r)}}}
}
function refuseDecor(changes){
  const {source,rule}=decorFixture(changes)
  assert.throws(()=>fitPlane(source,rule),/PLANE_/,JSON.stringify(changes))
}

test('two reversible insertions keep the fog live, decorate the sphere before entry and use the original cleanup',()=>{
  const {source,rule}=decorFixture(),copy=structuredClone(rule)
  const {decor,...legacy}=rule
  const before=fitPlane(source,legacy)
  const after=fitPlane(source,rule)
  assert.deepEqual(rule,copy)
  assert.equal(after,fitPlane(source,rule))
  assert.equal(after,before.replace(fog,fog+';scene.background=scene.fog.color;')
    .replace('scene.add(flock);',';globalThis.MAOEPlumage(three,body,keep);scene.add(flock);'))
  assert.equal(after.replace(';scene.background=scene.fog.color;','')
    .replace(';globalThis.MAOEPlumage(three,body,keep);',''),before)
  const trace=[],allocated=[],groups=[]
  let instance
  class Scene{
    constructor(){instance=this}
    add(g){trace.push('add');groups.push(g)}
  }
  class FogExp2{
    constructor(value){this.color={value,set(next){this.value=next}}}
  }
  class Resource{
    constructor(...args){this.args=args;this.releases=0;allocated.push(this)}
    dispose(){this.releases++}
  }
  class Mesh{
    constructor(geometry,material){Object.assign(this,{geometry,material,children:[]})}
    add(child){this.children.push(child)}
  }
  const types={Scene,FogExp2,Mesh,SphereGeometry:class extends Resource{},
    ConeGeometry:class extends Resource{},MeshStandardMaterial:class extends Resource{},Raycaster:class{}}
  const model=mount(after,types,{MAOEPlumage(ns,body,keep){
    trace.push('decorate')
    assert.equal(ns.Mesh,Mesh)
    assert.equal(body.parent.children.length,2)
    assert.ok(body.geometry instanceof types.SphereGeometry)
    body.add(new ns.Mesh(keep(new ns.SphereGeometry(0.03)),keep(new ns.MeshStandardMaterial())))
  }})
  assert.deepEqual(trace,['decorate','add','decorate','add','decorate','add'])
  assert.equal(instance.background,instance.fog.color)
  assert.equal(instance.background.value,0x123456)
  model.recolor()
  assert.equal(instance.background.value,0x654321)
  assert.equal(groups.length,3)
  for(const [i,g] of groups.entries()){
    assert.equal(g.position.x,i)
    assert.deepEqual(g.scales,[0.8])
    assert.equal(g.children.length,2)
    assert.equal(g.children[0].children.length,1)
    assert.equal(g.children[1].children.length,0)
    assert.ok(g.children[1].geometry instanceof types.ConeGeometry)
    assert.equal(g.children[0].geometry,groups[0].children[0].geometry)
    assert.equal(g.children[1].geometry,groups[0].children[1].geometry)
  }
  assert.equal(allocated.length,9)
  model.dispose()
  assert.ok(allocated.every(r=>r.releases===1))
})

test('declaration equivalents retain lexical identity and insertion positions',()=>{
  const {source,rule}=decorFixture({
    helper:'const keep=<T,>(v:T)=>{cache.push(v);return v};',
    before:'const mist=new three.Fog(0x101010,0.3,8);',
    fog:'scene.fog=mist;',
    loop:loop.replace('i<3;i++','i<=2;++i').replace('flock.add(body,bill);',
      'flock.add(bill);flock.add(body);'),
  })
  const after=fitPlane(source,rule)
  assert.ok(after.includes('scene.fog=mist;;scene.background=scene.fog.color;'))
  assert.ok(after.includes('globalThis.MAOEPlumage(three,body,keep);scene.add(flock);'))
})

test('decoration requires the verified depth mode and exactly three independent statement pins',()=>{
  const {source,rule}=decorFixture()
  const {depthSha256,forward,...plain}=rule
  assert.throws(()=>fitPlane(source,{...plain,down:0}),/PLANE_DECOR_PIN/)
  for(const decor of [null,{},[],{...rule.decor,hook:'text'},
    {...rule.decor,fogSha256:rule.sceneSha256},{...rule.decor,loopSha256:rule.positionSha256},
    {...rule.decor,retainSha256:rule.decor.loopSha256},{...rule.decor,loopSha256:sha(loop.slice(1))},
    {...rule.decor,retainSha256:sha(helper.replace('value:T','item:T'))}]){
    assert.throws(()=>fitPlane(source,{...rule,decor}),/PLANE_/)
  }
  assert.throws(()=>fitPlane(source+' ',rule),/PLANE_PIN/)
  refuseDecor({after:loop})
})

test('background replacement, colliding hook, changed namespace or untrusted retain fail closed',()=>{
  for(const after of [
    'scene.background=null;','scene["background"]=null;','delete scene.background;',
    'const alias=scene;alias.background=0;','Object.assign(scene,{background:0});',
    'scene.fog=null;','scene.fog.color=new three.Color();','const same=new three.Scene();',
    'const MAOEPlumage=()=>{};','function inert(globalThis){}','globalThis.MAOEPlumage=()=>{};',
  ])refuseDecor({after})
  for(const field of ['scene.fog=makeFog();','scene.fog=new other.Fog(1,2,3);'])
    refuseDecor({fog:field})
  for(const code of [
    helper.replace('push','unshift'),helper.replace('return value','return clone(value)'),
    helper.replace('cache.push(value);','cache.push(1);'),
    helper.replace('return value','cache.push(value);return value'),
    helper.replace('value:T','value:T,k:number'),helper.replace('cache.push','other.push'),
  ])refuseDecor({helper:code})
  refuseDecor({cache:'const cache=makeList();'})
  refuseDecor({after:'cache.push=alternate;'})
  refuseDecor({after:'keep=alternate;'})
})

test('only the three direct groups with both retained primitive meshes can be decorated',()=>{
  for(const [prior,change] of [
    ['i<3','i<4'],['i++','i+=2'],['i=0','i=1'],['i<3','test(i)'],
    ['scene.add(flock);','if(i)scene.add(flock);'],['scene.add(flock);','scene.add?.(flock);'],
    ['scene.add(flock);','scene.add(flock);scene.add(flock);'],
    ['scene.add(flock);','if(i)break;scene.add(flock);'],
    ['scene.add(flock);','i++;scene.add(flock);'],
    ['scene.add(flock);','const keep=other;scene.add(flock);'],
    ['new three.Group();','new different.Group();'],
    ['new three.Mesh(shared','new other.Mesh(shared'],
    ['flock.add(body,bill);','flock.add(body);'],
    ['flock.add(body,bill);','flock.add(body,body);'],
    ['flock.add(body,bill);','flock.add(body,bill);flock.clear();'],
    ['flock.add(body,bill);','flock.add(body,bill);flock.add(body);'],
    ['flock.add(body,bill);','flock.add(body,bill);flock.remove(bill);'],
    ['flock.add(body,bill);','flock.add(body,bill);other.add(body);'],
    ['flock.add(body,bill);','flock.add(body,bill);bill.removeFromParent();'],
    ['flock.add(body,bill);','flock.add(body,bill);body.geometry=pointy;'],
  ])refuseDecor({loop:loop.replace(prior,change)})
  for(const changed of [sphere.replace('0.52','0.51'),sphere.replace('20,16','16,20'),
    sphere.replace('keep','other'),sphere.replace('three','other'),sphere.replace('20','sideEffect()')])
    refuseDecor({sphere:changed})
  refuseDecor({cone:cone.replace('0.3','0.4')})
})

test('the actual static linker mounts the thirteen-statement synthetic loop and retains each disposable',()=>{
  const retention='const keep=<T extends {dispose():void}>(value:T):T=>{cache.push(value);return value;};'
  const haze='scene.fog=new three.Fog(tint,18,60);'
  const layers=[
    'const flock=new three.Group();',
    'const first=keep(new three.MeshStandardMaterial({color:tint}));',
    'const second=keep(new three.MeshStandardMaterial({color:0x123456}));',
    'const body=new three.Mesh(shared,first);',
    'flock.add(body);',
    'const bill=new three.Mesh(pointy,second);',
    'bill.position.set(0,0.1,0.5);',
    'bill.rotation.x=1.55;',
    'flock.add(bill);',
    'flock.position.set(i,1,3);',
    'flock.scale.setScalar(0.7);',
    'scene.add(flock);',
    'motion.push({flock,body,bill});',
  ]
  assert.equal(layers.length,13)
  const triplet=['for(let i=0;i<3;i++){',...layers,'}'].join('\n  ')
  const outer=[ray,'const scene=new three.Scene();',
    'const cache:Array<{dispose():void}>=[];',retention,haze,sphere,cone,
    'const motion:any[]=[];',triplet,
    'function frame(color:any){scene.fog.color.copy(color).multiplyScalar(0.25);',
    '  motion.forEach(({flock},i)=>{flock.rotation.z=i/10});}',
    'function dispose(){cache.forEach(value=>value.dispose())}',
  ].join('\n  ')
  const base=depthFixture({outer})
  const scene='import {tint} from "./core";\n'+base.source.replace(',knob};',',knob,frame,dispose};')
  const decor={fogSha256:sha(haze),loopSha256:sha(triplet),retainSha256:sha(retention)}
  const plane={...base.rule,sceneSha256:sha(scene),decor}
  const files={'core.ts':'export const tint:number=0x789abc;', 'scene.ts':scene}
  const request={entry:'core.ts',scene:'scene.ts',files,plane}
  const linked=spawnSync(process.execPath,
    [fileURLToPath(new URL('./helmet-modules.mjs',import.meta.url))],{
      input:JSON.stringify(request),encoding:'utf8',cwd:'/',timeout:30000,
      env:{HOME:'/dev/null',PATH:'/usr/bin:/bin'},
    })
  assert.ifError(linked.error)
  assert.equal(linked.stderr,'')
  const result=JSON.parse(linked.stdout)
  assert.equal(linked.status,0,result.code)
  assert.deepEqual(Object.keys(result),['script'])
  assert.equal(result.script.match(/globalThis\.MAOEPlumage\(/g)?.length,1)
  assert.doesNotMatch(result.script,/\brequire\s*\(|\bimport\s*\(|sourceMappingURL/)
  const assets=[],order=[],models=[]
  let world
  class Scene{
    constructor(){world=this}
    add(group){models.push(group);order.push('enter')}
  }
  class Fog{
    constructor(value,near,far){
      this.color={value,copy(rgb){this.value=rgb.value;return this},
        multiplyScalar(k){this.value*=k;return this}}
      Object.assign(this,{near,far})
    }
  }
  class Asset{
    constructor(...args){this.args=args;this.released=0;assets.push(this)}
    dispose(){this.released++}
  }
  class Group{
    constructor(){
      this.children=[]
      this.position={set(x,y,z){Object.assign(this,{x,y,z})}}
      this.scale={setScalar:k=>{this.size=k}}
      this.rotation={x:0,z:0}
    }
    add(child){this.children.push(child);child.parent=this}
  }
  class Mesh extends Group{
    constructor(geometry,material){super();Object.assign(this,{geometry,material})}
  }
  class Raycaster{
    setFromCamera(coords){
      this.ray={intersectPlane(plane,hit){
        assert.equal(plane.offset,-7.5)
        return Object.assign(hit,coords)
      }}
    }
  }
  const ns={Scene,Fog,Group,Mesh,Raycaster,MeshStandardMaterial:class extends Asset{},
    SphereGeometry:class extends Asset{},ConeGeometry:class extends Asset{},
    Vector3:class{},Plane:class{constructor(normal,offset){this.offset=offset}}}
  const sandbox={}
  Object.defineProperty(sandbox,'MAOEPlumage',{value(namespace,body,retain){
    assert.equal(namespace,ns)
    assert.equal(body.parent.children[0],body)
    assert.equal(body.parent.children.length,2)
    assert.equal(body.parent.size,0.7)
    order.push('decorate')
    body.add(new Mesh(retain(new ns.SphereGeometry(0.04)),retain(new ns.MeshStandardMaterial())))
  }})
  runInNewContext(result.script,sandbox,{timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  assert.equal(assets.length,0)
  const control=sandbox.MAOEScene.mount(ns)
  assert.equal(world.background,world.fog.color)
  assert.equal(world.background.value,sandbox.MAOECore.tint)
  assert.deepEqual([world.fog.near,world.fog.far],[18,60])
  assert.deepEqual(order,['decorate','enter','decorate','enter','decorate','enter'])
  assert.deepEqual({...control.down(1,2.5)},{x:4,y:4})
  assert.deepEqual({...control.move(2,3.5)},{x:8,y:8})
  control.frame({value:32})
  assert.equal(world.background.value,8)
  control.frame({value:64})
  assert.equal(world.background.value,16)
  for(const [i,group] of models.entries()){
    assert.equal(group.position.x,i)
    assert.equal(group.rotation.z,i/10)
    const [body,bill]=group.children
    assert.equal(body.geometry,models[0].children[0].geometry)
    assert.equal(bill.geometry,models[0].children[1].geometry)
    assert.notEqual(body.material,bill.material)
    assert.deepEqual(body.geometry.args,[0.52,20,16])
    assert.deepEqual(bill.geometry.args,[0.13,0.3,10])
    assert.deepEqual([body.rotation.x,bill.rotation.x,bill.position.z],[0,1.55,0.5])
    assert.equal(body.children.length,1)
    assert.equal(bill.children.length,0)
  }
  assert.equal(assets.length,14)
  control.dispose()
  assert.ok(assets.every(a=>a.released===1))
})
