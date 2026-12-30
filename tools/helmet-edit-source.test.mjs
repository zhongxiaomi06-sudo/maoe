// All inputs here are throwaway TypeScript fixtures, not a saved project.
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
import test from 'node:test'
import {densityFixture} from './helmet-density-source.test.mjs'
import {editSpec} from './helmet-edit-source.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const four='x:number,y:number,z:number,r:number'
const anchor='const hit='
const entry='src/entry.ts'
const command='cut('+four+'){this.grid.write({x,y,z,r});return []}'
const wait='settle(top=-100){return new Promise(ok=>ok())}'
const usage='w.cut(x,y,z,1);w.cut(x,y,z,2);'
function fixture(override={}){
  const {height,bindings}=densityFixture()
  const input=height.host.original
  const worldStart=input.files[entry].indexOf('export class World')
  const end=input.files[entry].indexOf('\n',worldStart)
  const def=input.files[entry].slice(worldStart,end)
  assert.equal(bindings[3],sha(def))
  const slots=Array.from({length:18},(_,i)=>'m'+i+'('+
    ([4,5].includes(i)?'a:number,b:number,c:number,extra=false':'')+'){}').join('')
  const grid='src/grid.ts'
  const newType=input.files[grid].replace('class Grid{','class Grid{write(item:Point){}')
  input.files[grid]=newType
  input.sha256[grid]=sha(newType)
  bindings[5]=sha(newType.slice(newType.indexOf('export class')))
  const world=def.slice(0,-1)+slots+(override.wait??wait)+(override.command??command)+(override.more??'')+'}'
  input.files[entry]=input.files[entry].replace(def,world)
  input.sha256[entry]=sha(input.files[entry])
  bindings[3]=sha(world)
  height.caller=height.caller.replace(anchor,(override.usage??usage)+'\n'+anchor)
  height.sha256=sha(height.caller)
  return {height,bindings}
}
if(import.meta.main){
  const run=({height,bindings})=>editSpec(height,bindings)
  const reject=obj=>assert.throws(()=>run(fixture(obj)),/^Error: EDIT_[A-Z_]+$/)
  test('select only the original field owner, public edit and wait',()=>{
    const f=fixture(),orig=JSON.stringify(f)
    assert.deepEqual(run(f),{edit:'cut',wait:'settle'})
    assert.equal(JSON.stringify(f),orig)
    f.height.caller+=';'
    assert.throws(()=>run(f),/EDIT_SOURCE/)
  })
  test('reject alternate and duplicated world methods',()=>{
    reject({more:'slice('+four+'){return []}'})
    reject({more:'cut(){return []}'})
    reject({more:'settle(){return null}'})
    reject({command:'static '+command})
    reject({command:'private '+command})
    reject({command:'async '+command})
    reject({command:command.replace('r:number','r=1')})
    reject({command:command.replace('this.grid','this.other')})
    reject({command:'cut('+four+'){function f(){this.grid.write({})}return []}'})
    reject({wait:''})
  })
  test('do not confuse edited names, calls and receivers',()=>{
    reject({usage:''})
    reject({usage:'{const w={};'+usage+'}'})
    reject({usage:usage.replace('w.cut','alternate.cut')})
    reject({wait:wait.replace('Promise','Object')})
    reject({usage:usage.replace('cut(','other(')})
    reject({usage:usage.replace('cut(','cut?.(')})
    reject({usage:usage.replace('cut(','cut(...')})
  })
}
