// Synthetic in-memory packages only. Sources are opaque data.
import test from 'node:test'
import assert from 'node:assert/strict'
import {resolve} from './helmet-vendor-paths.mjs'

const item=(name,meta,files)=>[name,{
  manifest:{name,...meta},files:new Map(files.map(p=>[p,'throw new Error("unreachable")'])),
}]
function sample(){
  return new Map([
    item('host',{module:'./lib/main.mjs',main:'index.cjs'},
      ['lib/main.mjs','lib/util.js','index.cjs','shared/index.js','empty.json']),
    item('react',{exports:{
      '.':{'react-server':'./server.js',default:'./index.js'},
      './jsx-runtime':'./jsx-runtime.js',
    }},['index.js','jsx-runtime.js','server.js','private.js']),
    item('react-dom',{exports:{'./client':'./client.js'},browser:{'./server.js':'./browser.js'}},
      ['client.js','server.js','browser.js']),
    item('three',{exports:{
      '.':{import:'./build/core.mjs',require:'./build/core.cjs'},
      './addons/*':'./examples/jsm/*','./webgpu':'./build/gpu.js','./tsl':'./build/tsl.js',
    }},['build/core.mjs','build/core.cjs','build/gpu.js','build/tsl.js','examples/jsm/foo/bar.js']),
    item('zustand',{exports:{
      '.':{import:{types:'./index.d.ts',default:'./esm/index.mjs'},default:'./index.js'},
      './*':{import:{default:'./esm/*.mjs'},default:'./*.js'},
    }},['index.js','esm/index.mjs','esm/tools/x.mjs','tools/x.js']),
    item('@babel/runtime',{exports:{
      './helpers/*':[{node:'./helpers/*.js',import:'./helpers/esm/*.js'},'./helpers/*.js'],
      './regenerator':'./regenerator/index.js',
    }},['helpers/p.js','helpers/esm/p.js','regenerator/index.js','index.js']),
    item('tslib',{main:'tslib.js',exports:{
      '.':{module:{types:'./t.d.ts',default:'./tslib.es6.mjs'},
        import:{node:'./node.mjs',default:'./other.mjs'},default:'./tslib.js'},
      './*':'./*','./':'./',
    }},['tslib.es6.mjs','node.mjs','tslib.js']),
    item('buffer',{},['index.js']),
  ])
}
const parent={name:'host',path:'lib/main.mjs'}
function rejects(packages,spec,from=null,kind='import',code=/^VENDOR_[A-Z_]+$/){
  assert.throws(()=>resolve(packages,from,spec,kind),e=>e instanceof Error&&code.test(e.message))
}
test('maps relative edges only inside their verified parent package',()=>{
  const p=sample(),before=structuredClone(p)
  for(const [s,path] of [['./util','lib/util.js'],['../shared','shared/index.js'],
    ['../index.cjs','index.cjs'],['../shared/index.js','shared/index.js']]){
    assert.deepEqual(resolve(p,parent,s,'import'),{name:'host',path})
  }
  for(const s of ['../shared','./util'])rejects(p,s)
  for(const s of ['../../x','./../index.cjs','./util/../util.js','../','../empty.json','./util/'])
    rejects(p,s,parent)
  rejects(p,'react',{name:'host',path:'lib/no.js'})
  rejects(p,'react',{name:'host',path:'empty.json'})
  assert.deepEqual(before,p)
})
test('exact entries, scoped helpers and nested production conditions',()=>{
  const p=sample()
  for(const [spec,esm,cjs=esm] of [
    ['host','lib/main.mjs','index.cjs'],['react','index.js'],['react/jsx-runtime','jsx-runtime.js'],
    ['react-dom/client','client.js'],['three','build/core.mjs','build/core.cjs'],
    ['three/webgpu','build/gpu.js'],['three/tsl','build/tsl.js'],
    ['three/addons/foo/bar.js','examples/jsm/foo/bar.js'],
    ['zustand','esm/index.mjs','index.js'],['zustand/tools/x','esm/tools/x.mjs','tools/x.js'],
    ['@babel/runtime/helpers/p','helpers/esm/p.js','helpers/p.js'],
    ['@babel/runtime/regenerator','regenerator/index.js'],['tslib','tslib.es6.mjs','tslib.js'],
    ['buffer/index.js','index.js'],
  ]){
    const name=spec.startsWith('@')?'@babel/runtime':spec.split('/')[0]
    for(const from of [null,parent]){
      assert.deepEqual(resolve(p,from,spec,'import'),{name,path:esm})
      assert.deepEqual(resolve(p,from,spec,'require'),{name,path:cjs})
    }
  }
  for(const s of ['react/private.js','react/index.js','@babel/runtime','react-dom','three/build/core.cjs'])
    rejects(p,s,null,'import',/^VENDOR_PRIVATE$/)
})
test('condition order is preserved and a missing target does not trigger a fallback',()=>{
  const p=sample(),meta=p.get('host').manifest
  for(const [entry,path] of [
    [{development:'./none.js',production:{browser:'./index.cjs'},default:'./lib/util.js'},'index.cjs'],
    [{default:'./lib/util.js',browser:'./index.cjs'},'lib/util.js'],
    [{import:{node:'./missing.js'},default:'./index.cjs'},'index.cjs'],
    [[{node:'./missing.js'},'./lib/util.js'],'lib/util.js'],
  ]){
    meta.exports=entry
    assert.equal(resolve(p,null,'host','import').path,path)
  }
  for(const entry of [null,[],{node:'./lib/util.js'},{import:null,default:'./index.cjs'},
    {browser:'./none.js',default:'./index.cjs'},['./none.js','./index.cjs'],
    {'.':'./lib/util.js',default:'./lib/util.js'},{'1':'./lib/util.js',default:'./index.cjs'}]){
    meta.exports=entry
    rejects(p,'host')
  }
})
test('subpath patterns rank by prefix and suffix, preserving explicit denials',()=>{
  const p=sample(),meta=p.get('host').manifest
  meta.exports={'./*':'./lib/*.js','./x/*':'./lib/*','./x/*.js':'./index.cjs',
    './x/private/*':null,'./x/denied.js':null,'./x/over.js':'./lib/util.js'}
  assert.equal(resolve(p,null,'host/x/util.js','import').path,'index.cjs')
  assert.equal(resolve(p,null,'host/x/over.js','import').path,'lib/util.js')
  for(const s of ['host/x/private/util.js','host/x/denied.js'])rejects(p,s)
  for(const target of ['../lib/util.js','./lib/../lib/util.js','./lib/*/*.js','./lib/*',
    'lib/util.js','./node_modules/x/index.js','./empty.json','./lib/util.js?worker']){
    meta.exports={'./*':target}
    rejects(p,'host/util')
  }
})
test('legacy index must be unique and browser overrides cannot silently rewrite a dependency',()=>{
  const p=sample()
  p.set(...item('old',{},['index.js','web.js','lib/index.mjs']))
  const {manifest,files}=p.get('old')
  assert.equal(resolve(p,null,'old','require').path,'index.js')
  assert.equal(resolve(p,null,'old/lib','import').path,'lib/index.mjs')
  files.set('INDEX.js','')
  rejects(p,'old',null,'import',/^VENDOR_AMBIGUOUS$/)
  files.delete('INDEX.js')
  p.set(...item('nested',{},['index/index.js']))
  rejects(p,'nested')
  p.set(...item('closed',{exports:{'./':'./'}},['index.js','x.js']))
  rejects(p,'closed/x.js')
  files.set('lib.js','')
  rejects(p,'old/lib',null,'import',/^VENDOR_AMBIGUOUS$/)
  manifest.browser='web.js'
  assert.equal(resolve(p,null,'old','import').path,'web.js')
  manifest.browser={'./index.js':false}
  rejects(p,'old')
  p.get('host').manifest.browser={react:'other','./lib/util.js':false}
  rejects(p,'react',parent)
  rejects(p,'./util',parent)
  p.get('host').manifest.browser=true
  rejects(p,'three',parent)
})
test('rejects dangerous, nonliteral or native specifiers with anonymous errors',()=>{
  const p=sample()
  for(const x of ['','.',null,41,{},'fs','node:fs','buffer','fs/promises','crypto',
    '/x','@pkg','https://other/path','data:text/javascript,body','//a','../x',
    'host/%2e%2e','host/../host','host/lib\\util.js','host/lib//util.js','host/lib/util.js?x',
    'host/lib/util.js#f','host/lib/util.js\u0000','host/node_modules/react',
    'host/lib/constructor','host/lib/__proto__','host/.private','host/CON.js','x'.repeat(500)])
    rejects(p,x)
  rejects(p,'host',null,'eval')
  rejects({},'x')
  p.get('host').manifest.name='other'
  rejects(p,'host')
  let read=false
  Object.defineProperty(p.get('react').manifest,'exports',{get(){read=true;return './index.js'}})
  rejects(p,'react')
  assert.equal(read,false)
})
