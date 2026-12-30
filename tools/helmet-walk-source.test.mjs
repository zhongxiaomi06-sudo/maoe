// Only synthetic text enters the compiler. The surrounding TSX deliberately
// contains an unresolvable import and a throwing top-level statement.
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
import test from 'node:test'
import {densityFixture} from './helmet-density-source.test.mjs'
import {walkSource} from './helmet-walk-source.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
function fixture(edit=()=>{},wrap=s=>s){
  const {height,bindings}=densityFixture()
  const [before,tail]=height.caller.split('const hit=')
  const ray=tail.slice(0,tail.indexOf(';\n'))
  const rest=tail.slice(ray.length+2).split('return hit<')[0]
  const rows=Array.from({length:80},(_,i)=>'void '+i+';')
  rows[0]='const speed=point.pos.x*dt;'
  rows[1]='point.pos.y-=dt;'
  rows[2]='let moves=0;'
  rows[3]='moves++;'
  rows[4]='const axes=[speed].map(n=>n+speed).map(n=>Math.abs(n));'
  rows[5]='/* 土 🌱 */ const options={point};'
  rows[20]='const hit='+ray+';'
  rows[21]='const floor=hit<eye+0.25;'
  rows[26]='if(floor){point.pos.x+=axes[0];point.pos.z+=speed;}'
  rows[28]='w.update(options);'
  rows[42]='if(camera){camera.y=Math.max(point.pos.y,sky.y)+safe();}'
  edit(rows)
  const block=n=>rows.slice(0,n).join('\r\n    ')
  const ranges=[29,43].map(n=>sha(block(n)))
  const frame='useFrame(({camera},dt)=>{\r\n    '+block(80)+'\r\n  },-1);'
  height.caller='import {useFrame,sky} from "absent";\n'+before+rest+wrap(frame)+'\n}'
  height.sha256=sha(height.caller)
  return {height,bindings,ranges}
}
export function walkFixture(edit){return fixture(edit)}

if(import.meta.main){
  const run=({height,bindings,ranges})=>walkSource(height,bindings,ranges)
  const reject=(f,code)=>assert.throws(()=>run(f),e=>
    e.constructor===Error&&/^WALK_[A-Z_]+$/.test(e.message)&&(!code||e.message==='WALK_'+code))

  test('bind both original UTF-8 ranges, lexical uses and writes without leaking text',()=>{
    const f=fixture(),saved=JSON.stringify(f)
    const {proof,...stats}=run(f)
    assert.match(proof,/^[a-f0-9]{64}$/)
    assert.deepEqual(stats,{statements:80,parameters:2,arguments:2,ground:21,collision:27,
      update:29,camera:43,spans:[
        {count:29,outer:3,globals:1,writes:4,sha256:f.ranges[0]},
        {count:43,outer:4,globals:2,writes:5,sha256:f.ranges[1]},
      ]})
    assert.equal(JSON.stringify(f),saved)
    assert.equal(run(JSON.parse(saved)).proof,proof)
    const tail=fixture(rows=>{rows[79]='void 700;'})
    assert.deepEqual(tail.ranges,f.ranges)
    assert.notEqual(run(tail).proof,proof)
  })

  test('the compiler intrinsic counts once per span and requires exact source spelling',()=>{
    const f=fixture(rows=>{
      rows[22]='const missing=undefined;'
      rows[30]='void (missing===undefined);'
    })
    assert.deepEqual(run(f).spans.map(s=>[s.outer,s.globals]),[[3,2],[4,3]])
    reject(fixture(rows=>{rows[22]='void undef\\u0069ned;'}),'BINDING')
  })

  test('a local or captured undefined keeps its own lexical identity',()=>{
    const read=rows=>{rows[22]='void undefined;'}
    const local=fixture(rows=>{rows[8]='const undefined=0;';read(rows)})
    const captured=fixture(read,s=>'const undefined=0;\n'+s)
    assert.deepEqual(run(local).spans.map(s=>[s.outer,s.globals]),[[3,1],[4,2]])
    assert.deepEqual(run(captured).spans.map(s=>[s.outer,s.globals]),[[4,1],[5,2]])
  })

  test('other declarationless symbols and multiply declared names still fail closed',()=>{
    reject(fixture(rows=>{rows[22]='void globalThis;'}),'BINDING')
    for(const key of ['undefined','repeated']){
      reject(fixture(rows=>{
        rows[7]='var '+key+'=1;'
        rows[8]='var '+key+'=2;'
        rows[22]='void '+key+';'
      }),'BINDING')
    }
  })

  test('the original density input and both independent digests are mandatory',()=>{
    const f=fixture()
    for(const ranges of [null,[],[f.ranges[0]],f.ranges.toReversed(),[f.ranges[0],f.ranges[0]],
      [sha('different'),f.ranges[1]],[f.ranges[0],sha('different')],['X'.repeat(64),f.ranges[1]]])
      reject({...f,ranges})
    for(const [a,b] of [['\r\n','\n'],['🌱','🌾'],['sky.y','sky.x']]){
      const changed=f.height.caller.replaceAll(a,b)
      reject({...f,height:{...f.height,caller:changed,sha256:sha(changed)}},'RANGE')
    }
    f.bindings[0]=sha('different')
    reject(f,'SOURCE')
    const drift=fixture()
    drift.height.caller+=' '
    reject(drift,'SOURCE')
  })

  test('a freshly hashed substitute must still match frame registration and statement identity',()=>{
    for(const [a,b] of [['useFrame(','other('],['useFrame(','const r=useFrame('],
      ['useFrame(','useFrame(async '],['dt)=>','dt=0)=>'],['dt)=>','dt:number)=>'],
      ['dt)=>','dt,x)=>'],['},-1);','});'],['},-1);','},-1,0);']])
      reject(fixture(undefined,s=>s.replace(a,b)))
    for(const [i,row] of [[0,'void 0;'],[4,'void 4;'],[26,'void 26;'],[28,'if(w)w.tick();'],
      [42,'void 42;']])reject(fixture(rows=>{rows[i]=row}))
    reject(fixture(rows=>rows.pop()))
    reject(fixture(rows=>{rows[20]=rows[20].replace('const','let')}),'GROUND')
    reject(fixture(rows=>{rows[20]='{'+rows[20]+'}'}))
    reject(fixture(rows=>{[rows[19],rows[20]]=[rows[20],rows[19]]}),'LAYOUT')
  })

  test('use the bound world, not a spelling or property, and keep the original control boundary',()=>{
    run(fixture(rows=>{rows[28]='advance(w,dt);'}))
    for(const expr of ['other.update();','other.w.update();','((w)=>w.update())(other);'])
      reject(fixture(rows=>{rows[28]=expr}),'WORLD')
    for(const text of ['if(speed)return;','for(;;){}','while(speed){}','const work=async()=>0;'])
      reject(fixture(rows=>{rows[10]=text}),'CONTROL')
    reject(fixture(rows=>{rows[10]='later();';rows[29]='function later(){}'}),'FORWARD')
  })
}
