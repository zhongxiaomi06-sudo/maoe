import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {projectTable} from './helmet-room-table.mjs'

const sha=s=>createHash('sha256').update(s,'utf8').digest('hex')
const refs=Array.from({length:14},(_,i)=>'https://images.invalid/'+i+'/same?variant=完整')
const origins=refs.map(sha)
const bytes=refs.map((_,i)=>sha('synthetic-'+i))

function reject(source,ids=origins,hashes=bytes){
  assert.throws(()=>projectTable(source,ids,hashes),
    e=>e instanceof Error&&/^ROOM_TABLE_[A-Z_]+$/.test(e.message))
}

test('pins are two disjoint ordered sets of 14 own lowercase hashes',()=>{
  const source=fixture()
  const gap=origins.slice()
  delete gap[3]
  const extra=bytes.slice()
  extra.label='PRIVATE'
  for(const bad of [null,[],gap,extra,bytes.slice(1),[...bytes,'x'],[...origins.slice(1),bytes[3]]])
    reject(source,bad)
  for(const value of [origins[8],bytes[3],origins[0].toUpperCase(),'0'.repeat(63),0,{}])
    reject(source,[value,...origins.slice(1)])
  reject(source,origins,bytes.slice().fill(bytes[0],1))
  const accessor=origins.slice()
  let read=false
  Object.defineProperty(accessor,1,{get(){read=true;return origins[1]}})
  reject(source,accessor)
  assert.equal(read,false)
  reject(source,origins.slice().reverse())
  reject(source,origins,origins)
})

test('invalid source and parser failures have fixed anonymous messages',()=>{
  for(const bad of [null,{},'','\0','\ud800','! PRIVATE','X'.repeat(262145),fixture()+' throw "PRIVATE"'])
    reject(bad)
})

// All labels and addresses are synthetic. One shared leaf and a non-ASCII
// query make a basename or normalized-substring lookup insufficient.
const omitOne='https://omitted.invalid/a'
const omitTwo='https://omitted.invalid/b'
function fixture(){
  const rows=(start,count)=>'{'+refs.slice(start,start+count)
    .map((url,j)=>'item'+(start+j)+':'+JSON.stringify(url)).join(',')+'}'
  const summary=['Walls','Front','Actors'].map((key,i)=>
    '{id:"id'+i+'",label:"Section",files:Object.values('+key+')}').join(',')
  return [
    '// Fixture only',
    'export const Walls='+rows(0,10)+' as const;',
    'export const Front='+rows(10,2)+' as const;',
    'export const Skipped={src:"'+omitOne+'"} as const;',
    'export const Actors='+rows(12,2)+' as const;',
    'export const Other={src:"'+omitTwo+'",extra:"inactive"} as const;',
    'export const Summary=['+summary+'] as const;',
  ].join('\n')
}

function edits(cases){
  const source=fixture()
  for(const [from,to] of cases){
    const changed=source.replace(from,to)
    assert.notEqual(changed,source)
    reject(changed)
  }
}

test('exact source strings map to local content-hash references in declaration order',()=>{
  const value=projectTable(fixture(),origins,bytes)
  assert.deepEqual(Object.keys(value),['names','keys','data'])
  assert.deepEqual(value.names,['Walls','Front','Actors'])
  assert.deepEqual(value.keys,[10,2,2].map((n,i)=>Array.from({length:n},(_,j)=>
    'item'+([0,10,12][i]+j))))
  for(const [i,row] of value.data.entries()){
    assert.equal(Object.getPrototypeOf(row),null)
    assert.deepEqual(Object.keys(row),value.keys[i])
  }
  assert.deepEqual(value.data.flatMap(Object.values),bytes.map((d,i)=>
    './r/'+d+(i<11?'.webp':i===11?'.png':'.glb')))
  assert.doesNotMatch(JSON.stringify(value),/https|omitted|inactive|Section|完整/)
})

test('whole address, pin order, shape and spelling all matter',()=>{
  edits([
    [refs[0],refs[1]], [refs[8],refs[8].replace('完整','完整1')],
    [refs[11],refs[11].replace('images','another')], [refs[12],refs[13]],
    [JSON.stringify(refs[0]),'getValue()'], ['item5:', 'alias: "https://extra.invalid/u",item5:'],
    ['item4:', 'item2:'], ['item3:', '[key]:'], ['item6:', '"item6":'],
    [omitOne,'not-a-url'], [omitTwo,'http://omitted.invalid/b'],
    ['"Section"','"https://extra.invalid/other"'],
  ])
  for(const value of ['local/path','http://insecure.invalid/icon', 'https://x.invalid/'+ 'a'.repeat(257)]){
    const changed=fixture().replace(refs[0],value)
    reject(changed,[sha(value),...origins.slice(1)])
  }
  reject(fixture().replace(refs[0],refs[0].replace('完','\\u5b8c')))
  const changed=origins.slice()
  ;[changed[1],changed[2]]=[changed[2],changed[1]]
  reject(fixture(),changed)
})

test('reject prototype keys, ambiguous bindings and covert expression forms',()=>{
  for(const word of ['constructor','prototype','__proto__','__esModule','toString','default'])
    reject(fixture().replace('item3:',word+':'))
  edits([
    ['const Skipped','const Object'], ['const Other','const Front'],
    ['item1:','...item1,alias:'], ['item2:', 'get item2(){throw 2},another:'],
    ['item1:', 'item1?:'], ['item3:', 'item3!:'], ['const Front=', 'const Front!='],
    ['as const;', 'as const<>;'], ['as const;', 'as any;'],
    ['const Actors','let Actors'], ['const Walls=', 'const Walls:any='],
    ['as const;', 'as const satisfies any;'], ['as const;', ';'],
    ['export const Summary','const Summary'], ['const Summary','const extra=0,Summary'],
    ['export const Other','export default Other'],
    ['export const Walls', 'import x from "other";export const Walls'],
  ])
})

test('summary reads each chosen declaration directly once in its own row',()=>{
  edits([
    ['Object.values(Walls)','Object.values(Skipped)'], ['Object.values(Actors)','Object.values(Front)'],
    ['Object.values(Front)','Object.values?.(Front)'], ['Object.values(Actors)','Object?.values(Actors)'],
    ['Object.values(Front)','Object["values"](Front)'], ['Object.values(Walls)','Object.keys(Walls)'],
    ['Object.values(Front)','Object.values(Front,Actors)'], ['Object.values(Walls)','Object.values(...Walls)'],
    ['Object.values(Front)','"Front"'], ['"Section"', 'Object.values(Walls)'],
    ['Object.values(Front)','Object.values<string>(Front)'],
    ['id:"id0"','id:42'], ['label:"Section"','id:"other"'],
    ['Summary=[','Summary=[{id:0},'],
  ])
})

test('both excluded addresses must be distinct and summary fields stay in order',()=>{
  edits([
    [omitOne,refs[4]], [omitTwo,refs[13]], [omitTwo,omitOne],
    ['"inactive"', '123'], ['"inactive"', '"https://extra.invalid/x"'],
    ['"inactive"', 'makeLabel()'], ['label:"Section",files:Object.values(Walls)',
      'files:Object.values(Walls),label:"Section"'],
  ])
})
