import test from 'node:test'
import assert from 'node:assert/strict'
import {chmodSync,copyFileSync,existsSync,linkSync,mkdirSync,mkdtempSync,readFileSync,realpathSync,rmSync,
  symlinkSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {buildH5,canvasProbe420} from './build.mjs'

const supported=process.platform==='darwin'&&process.arch==='arm64'
const binary=new URL('../../tools/spatial/node_modules/@esbuild/darwin-arm64/bin/esbuild',import.meta.url)
const sandbox=(name,run)=>test(name,{skip:!supported},run)
function fixture(t){
  const base=mkdtempSync(join(realpathSync(tmpdir()),'candidate-'))
  t.after(()=>rmSync(base,{recursive:true,force:true}))
  const source=join(base,'original'),modules=join(source,'node_modules')
  const cli=join(modules,'.pnpm/@tarojs+cli@4.2.1/node_modules/@tarojs/cli')
  mkdirSync(join(cli,'bin'),{recursive:true})
  mkdirSync(join(modules,'@tarojs'))
  symlinkSync('../.pnpm/@tarojs+cli@4.2.1/node_modules/@tarojs/cli',join(modules,'@tarojs/cli'))
  const manifest={name:'@tarojs/cli',version:'4.2.1',bin:{taro:'./bin/taro'}}
  writeFileSync(join(cli,'package.json'),JSON.stringify(manifest))
  const doctor=join(cli,'../plugin-doctor'),helper=join(cli,'../helper')
  mkdirSync(doctor)
  mkdirSync(join(helper,'dist/esbuild'),{recursive:true})
  writeFileSync(join(doctor,'package.json'),'{"name":"@tarojs/plugin-doctor","version":"0.0.13"}')
  writeFileSync(join(doctor,'js-binding.js'),[
    'exports.validateConfig=async(config,url,remote)=>{',
    ' if(remote!==false||url!=="schema")throw Error("unexpected schema request")',
    ' return {isValid:config==="valid",messages:["local"]}',
    '}'
  ].join('\n'))
  writeFileSync(join(helper,'package.json'),'{"name":"@tarojs/helper","version":"4.2.1"}')
  writeFileSync(join(helper,'dist/esbuild/index.js'),[
    'exports.defaultEsbuildLoader={".ts":"ts",".js":"js",".jsx":"tsx"}',
    'exports.requireWithEsbuild=(id,options)=>({id,...options})'
  ].join('\n'))
  const service=join(cli,'../service')
  mkdirSync(join(service,'dist'),{recursive:true})
  writeFileSync(join(service,'package.json'),'{"name":"@tarojs/service","version":"4.2.1"}')
  writeFileSync(join(service,'dist/index.js'),[
    'exports.Kernel=class { initPaths(){this.paths={outputPath:this.initialConfig.outputRoot}} }',
    'exports.Config=class { getConfigWithNamed(){return this.initialConfig} }'
  ].join('\n'))
  writeFileSync(join(source,'outside'),'unreadable outside dependency tree')
  writeFileSync(join(modules,'content'),'bound dependency')
  function candidate(){
    const root=mkdtempSync(join(base,'work-'))
    writeFileSync(join(root,'package.json'),JSON.stringify({
      scripts:{build:'never execute this',prebuild:'never execute this'},devDependencies:{'@tarojs/cli':'4.2.1'}
    }))
    return root
  }
  const root=candidate()
  const set=code=>writeFileSync(join(cli,'bin/taro'),code)
  set(success)
  return {source,root,cli,modules,candidate,set,doctor,helper}
}
const success=[
  'const fs=require("node:fs")',
  'fs.mkdirSync("dist",{recursive:true})',
  'fs.writeFileSync("dist/index.html", \'<script type="module" src="./app.js"></script>\')',
  'fs.writeFileSync("dist/app.js","globalThis.done = true")'
].join('\n')

sandbox('sandbox output can be verified by the host without exporting the dependency tree',async t=>{
  if(!existsSync('/opt/homebrew/bin/python3'))return t.skip('requires the offline preview runtime')
  const {buildPreview}=await import('../../web/composition-build.mjs')
  const {adapter}=await import('./acceptance.mjs')
  const {source,root}=fixture(t)
  const dir=mkdtempSync(join(realpathSync(tmpdir()),'host-output-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const file='package.json',bytes=readFileSync(join(root,file))
  const candidate={version:'1'.repeat(64),files:new Map([[file,bytes]])}
  let checks=0
  const result=await buildPreview({dir,source,candidate,seal:'2'.repeat(64),adapter,verify:async()=>{checks++}})
  assert.equal(result.ok,true,JSON.stringify(result))
  assert.equal(checks,3)
  assert.equal(result.files,2)
  assert.match(result.dist,/^[a-f0-9]{64}$/)
  assert.equal(existsSync(join(result.directory,'node_modules')),false)
  assert.equal(existsSync(join(source,'dist')),false)
  assert.deepEqual(readFileSync(join(root,file)),bytes)
})

sandbox('fixed CLI entry, private pnpm snapshot, no source reads, lifecycle or inherited HOME',async t=>{
  const f=fixture(t)
  const checks=[
    'const a=require("node:assert/strict")',
    'a.deepEqual(process.argv.slice(2),["build","--type","h5"])',
    'a.equal(process.env.HOME,process.cwd()+"/.maoe-h5")',
    'a.equal(process.env.npm_config_offline,"true")',
    'a.equal(fs.readFileSync("node_modules/content","utf8"),"bound dependency")',
    'a.equal(fs.statSync("node_modules/content").isFile(),true)',
    'a.throws(()=>fs.statSync('+JSON.stringify(join(f.source,'outside'))+'),{code:"ENOENT"})',
    'a.throws(()=>fs.lstatSync('+JSON.stringify(join(f.source,'outside'))+'),{code:"ENOENT"})',
    'a.throws(()=>fs.readFileSync('+JSON.stringify(join(f.source,'outside'))+'))',
    'a.throws(()=>fs.writeFileSync('+JSON.stringify(join(f.modules,'new'))+',"forbidden"))',
    'a.throws(()=>fs.writeFileSync("node_modules/content","forbidden"))',
    'a.throws(()=>fs.writeFileSync("package.json","forbidden"))',
    'a.ok(require("node:child_process").spawnSync("/usr/bin/true").error)',
    'fs.writeFileSync("node_modules/.cache/local","temp")',
    'fs.writeFileSync(process.env.TMPDIR+"/scratch","temp")'
  ]
  f.set(success+'\n'+checks.join('\n'))
  const out=await buildH5(f)
  assert.equal(out.code,'OK')
  assert.equal(out.ok,true)
  assert.match(out.dependencies,/^[a-f0-9]{64}$/)
  assert.equal(out.dist,join(f.root,'dist'))
  assert.equal(existsSync(join(f.modules,'new')),false)
  assert.equal(existsSync(join(f.modules,'.cache')),false)
  assert.equal(readFileSync(join(f.modules,'content'),'utf8'),'bound dependency')
  assert.equal((await buildH5(f)).code,'SCOPE')
  const repeat=await buildH5({...f,root:f.candidate()})
  assert.equal(repeat.dependencies,out.dependencies)
  writeFileSync(join(f.modules,'content'),'different')
  const different=await buildH5({...f,root:f.candidate()})
  assert.notEqual(different.dependencies,out.dependencies)
})

sandbox('use bundled doctor schema and exact config bytes without opening ancestor listings',async t=>{
  const f=fixture(t)
  mkdirSync(join(f.root,'src'))
  writeFileSync(join(f.root,'src/app.config.ts'),'export default {pages:["示例"]}\r\n')
  f.set([
    'const a=require("node:assert/strict")',
    'const doctor=require("@tarojs/plugin-doctor/js-binding.js")',
    'const helper=require("@tarojs/helper/dist/esbuild/index.js")',
    'const id=process.cwd()+"/src/app.config.ts"',
    'const opts={customConfig:{alias:{x:"y"},define:{a:"1"}},customSwcConfig:{module:"cjs"}}',
    'const parts=helper.requireWithEsbuild(id,opts)',
    success,
    'a.throws(()=>fs.readdirSync(".."))',
    'a.deepEqual(parts,{id,...opts,customConfig:{...opts.customConfig,entryPoints:[],stdin:{',
    ' contents:fs.readFileSync(id),sourcefile:id,resolveDir:process.cwd()+"/src",loader:"ts"}}})',
    'a.deepEqual(helper.requireWithEsbuild("untouched.ts",opts),{id:"untouched.ts",...opts})',
    'a.throws(()=>helper.requireWithEsbuild(id,{customConfig:{entryPoints:["wrong"]}}))',
    'a.throws(()=>helper.requireWithEsbuild(process.cwd()+"/../other.config.ts",opts))',
    'doctor.validateConfig("valid","schema",true).then(r=>a.deepEqual(r,{isValid:true,messages:["local"]}))'
  ].join('\n'))
  const result=await buildH5(f)
  assert.equal(result.ok,true,JSON.stringify(result))
})

sandbox('invalid configuration or incompatible compiler bindings cannot release an output',async t=>{
  const f=fixture(t)
  f.set(success+'\nrequire("@tarojs/plugin-doctor/js-binding.js").validateConfig("invalid","schema",true)')
  const invalid=await buildH5(f)
  assert.equal(invalid.reason,'CONFIG')
  assert.equal(invalid.dist,null)
  f.set(success)
  for(const [item,body] of [
    [join(f.doctor,'package.json'),'{"name":"@tarojs/plugin-doctor","version":"0.0.14"}'],
    [join(f.doctor,'js-binding.js'),'module.exports={}'],
    [join(f.helper,'dist/esbuild/index.js'),'module.exports={}']
  ]){
    const original=readFileSync(item)
    writeFileSync(item,body)
    const result=await buildH5({...f,root:f.candidate()})
    writeFileSync(item,original)
    assert.equal(result.code,'DEPENDENCIES')
    assert.equal(result.reason,'TARO_LAYOUT')
    assert.equal(result.dist,null)
  }
})

sandbox('bind Taro output to dist before mkdir and at H5 runner selection only',async t=>{
  const f=fixture(t)
  f.set([
    'const a=require("node:assert/strict"),{Kernel,Config}=require("@tarojs/service/dist/index.js")',
    'const project=process.cwd(),kernel=new Kernel(),config=new Config()',
    'const original=Object.freeze({outputRoot:"dist-h5",output:{path:project+"/out/h5"},publicPath:"/demo/"})',
    'kernel.initialConfig=config.initialConfig=original',
    'kernel.config=config;config.isInitSuccess=true',
    'kernel.initPaths()',
    'a.equal(kernel.paths.outputPath,project+"/dist")',
    'a.equal(config.initialConfig.outputRoot,"dist-h5")',
    'a.deepEqual(config.getConfigWithNamed("h5"),{outputRoot:"dist",output:{path:project+"/dist"},publicPath:"/demo/"})',
    'a.equal(config.getConfigWithNamed("other"),original)',
    success,
    'fs.mkdirSync(kernel.paths.outputPath,{recursive:true})',
    'a.throws(()=>fs.mkdirSync("dist-h5"))',
    'a.throws(()=>fs.mkdirSync("other"))',
    'for(const outputRoot of ["", ".", "..", "../out", "/tmp/out", "src/new", "dist/../src", "node_modules/out", ".git", ".maoe-h5/out"]){',
    '  kernel.initialConfig=config.initialConfig={outputRoot}',
    '  a.throws(()=>kernel.initPaths(),/MAOE_TARO_OUTPUT/)',
    '  a.throws(()=>config.getConfigWithNamed("h5"),/MAOE_TARO_OUTPUT/)',
    '}'
  ].join('\n'))
  mkdirSync(join(f.root,'src'))
  const out=await buildH5(f)
  assert.equal(out.ok,true,JSON.stringify(out))
  assert.equal(existsSync(join(f.root,'dist-h5')),false)
  assert.equal(existsSync(join(f.source,'dist')),false)
})

function nestedBabel(f){
  const names=['@babel/plugin-proposal-decorators','@babel/plugin-transform-class-properties']
  const pnpm=join(f.modules,'.pnpm/babel-preset-taro@4.2.0/node_modules')
  const preset=join(pnpm,'babel-preset-taro')
  mkdirSync(preset,{recursive:true})
  symlinkSync('.pnpm/babel-preset-taro@4.2.0/node_modules/babel-preset-taro',join(f.modules,'babel-preset-taro'))
  const dependencies=Object.fromEntries(names.map(name=>[name,'^7.24.1']))
  writeFileSync(join(preset,'package.json'),JSON.stringify({name:'babel-preset-taro',version:'4.2.0',dependencies}))
  for(const name of names){
    const path=join(pnpm,name)
    mkdirSync(path,{recursive:true})
    writeFileSync(join(path,'package.json'),JSON.stringify({name,version:'7.29.7'}))
    writeFileSync(join(path,'index.js'),'module.exports=1')
  }
  const code=[
    'const a=require("node:assert/strict"),{Config}=require("@tarojs/service/dist/index.js")',
    'const c=new Config(),names='+JSON.stringify(names),
    'const orig={framework:"react",outputRoot:"dist-h5",compiler:{type:"vite",vitePlugins:[{name:"existing"}]}}',
    'c.initialConfig=orig',
    'const selected=c.getConfigWithNamed("h5").compiler.vitePlugins',
    'const opts={plugins:[[names[0],{legacy:true}],[names[1],{loose:true}],["unrelated"]]}',
    'selected[1]?.api.reactBabel(opts)',
    'a.equal(selected[0].name,"existing")',
    'a.equal(orig.compiler.vitePlugins.length,1)',
    'a.equal(opts.plugins[2][0],"unrelated")'
  ].join('\n')
  return {names,pnpm,code}
}
sandbox('non-hoisted Taro Babel pair is resolved only for Vite React H5 inside the sandbox',async t=>{
  const f=fixture(t),{code,names}=nestedBabel(f)
  f.set([success,code,
    'for(const [i,name] of names.entries()){',
    '  a.equal(require(opts.plugins[i][0]),1)',
    '  a.throws(()=>require.resolve(name),{code:"MODULE_NOT_FOUND"})',
    '  a.equal(fs.existsSync("node_modules/"+name),false)',
    '}',
    'a.equal(c.getConfigWithNamed("tt"),orig)',
    'const other={plugins:[[names[0],{legacy:false}],[names[1],{loose:true}]]}',
    'selected[1].api.reactBabel(other);a.equal(other.plugins[0][0],names[0])',
    'c.initialConfig={...orig,framework:"vue3"}',
    'a.equal(c.getConfigWithNamed("h5").compiler,orig.compiler)'
  ].join('\n'))
  const result=await buildH5(f)
  assert.equal(result.ok,true,JSON.stringify(result))
  for(const name of names)assert.equal(existsSync(join(f.modules,name)),false)
})

sandbox('no substitution for declared, incompatible, missing or directly resolvable Babel plugins',async t=>{
  const f=fixture(t),{code,names,pnpm}=nestedBabel(f)
  const [first,second]=names
  writeFileSync(join(f.root,'package.json'),JSON.stringify({devDependencies:{[first]:'7.29.7'}}))
  writeFileSync(join(pnpm,second,'package.json'),JSON.stringify({name:second,version:'7.24.0'}))
  f.set([success,code,'a.deepEqual(opts.plugins.slice(0,2).map(x=>x[0]),names)',
    'require(opts.plugins[0][0])'].join('\n'))
  const missing=await buildH5(f)
  assert.equal(missing.reason,'MISSING_MODULE')
  assert.equal(missing.progress.tool,'BABEL_DECORATORS')
  assert.equal(missing.dist,null)
  mkdirSync(join(f.modules,first),{recursive:true})
  writeFileSync(join(f.modules,first,'index.js'),'module.exports=2')
  rmSync(join(pnpm,second,'index.js'))
  f.set([success,code,'a.equal(require(opts.plugins[0][0]),2)','require(opts.plugins[1][0])'].join('\n'))
  const bad=await buildH5({...f,root:f.candidate()})
  assert.equal(bad.reason,'MISSING_MODULE')
  assert.equal(bad.progress.tool,'BABEL_PROPERTIES')
  assert.equal(bad.dist,null)
})

sandbox('canvas preview rejects unknown profiles, missing hooks and modified framework modules',async t=>{
  const f=fixture(t),h5Profile='taro-canvas-420'
  assert.equal((await buildH5({...f,h5Profile:'custom'})).code,'SCOPE')
  const skipped=await buildH5({...f,h5Profile})
  assert.equal(skipped.ok,false)
  assert.equal(skipped.reason,'CANVAS_LAYOUT')
  assert.equal(skipped.dist,null)
  const noHost=await buildH5({...f,root:f.candidate(),h5Profile:'taro-canvas-host-420'})
  assert.equal(noHost.reason,'CANVAS_LAYOUT')
  assert.equal(noHost.dist,null)
  const noProbe=await buildH5({...f,root:f.candidate(),h5Profile:'taro-canvas-probe-420'})
  assert.equal(noProbe.reason,'CANVAS_LAYOUT')
  assert.equal(noProbe.dist,null)
  f.set([success,
    'const {Config}=require("@tarojs/service/dist/index.js"),c=new Config()',
    'c.initialConfig={framework:"react",compiler:"vite",outputRoot:"dist"}',
    'const plugin=c.getConfigWithNamed("h5").compiler.vitePlugins.at(-1)',
    'const name="/node_modules/@tarojs/taro-h5/dist/index.esm.js"',
    'if(plugin.transform("unrelated",process.cwd()+"/src"+name)!==undefined)throw Error("wrong source")',
    'plugin.transform("res.node = canvas;",process.cwd()+name)'
  ].join('\n'))
  const changed=await buildH5({...f,h5Profile,root:f.candidate()})
  assert.equal(changed.reason,'CANVAS_LAYOUT')
  assert.equal(changed.dist,null)
  const untrusted=await buildH5({...f,h5Profile:'taro-canvas-probe-420',root:f.candidate()})
  assert.equal(untrusted.reason,'CANVAS_LAYOUT')
  assert.equal(untrusted.dist,null)
})

const query={single:true,selector:'#chart',fields:{node:true,nodeCanvasType:true,size:true,rect:true}}
test('probe scope excludes batches, context requests, unbounded selectors and unrelated fields',()=>{
  for(const batch of [[],[query,query],[{...query,single:false}],...['canvas','.host','#id canvas','#a,#b']
    .map(selector=>[{...query,selector}]),...[{context:true},{size:false},{node:false},{rect:false},
      {nodeCanvasType:false},{properties:['type']},{computedStyle:['color']},{scrollOffset:true}]
    .map(extra=>[{...query,fields:{...query.fields,...extra}}])])
    assert.equal(canvasProbe420(batch),undefined)
})

// A deterministic SDK double, without a renderer or a graphics implementation.
function probeFixture(t){
  const events=[],calls=[],timers=[],attached=[]
  t.mock.method(globalThis,'setTimeout',(fn,ms)=>{assert.equal(ms,20);timers.push(fn)})
  globalThis.__maoeCanvasProbe=(...args)=>events.push(args)
  t.after(()=>{delete globalThis.__maoeCanvasProbe})
  class Canvas {}
  const node=new Canvas()
  node.isConnected=true
  const host={isConnected:true,localName:'taro-canvas-core',type:'',child:null,
    ownerDocument:{defaultView:{HTMLCanvasElement:Canvas}},contains:n=>n===host.child}
  const scope={host:null,querySelector:s=>{assert.equal(s,query.selector);return scope.host}}
  const filter=(fields,el)=>!el?null:fields.node?
    {node:el.type==='webgl'?el.child:null,nodeCanvasType:el.type}:el.bounds
  const start=()=>canvasProbe420([query],n=>attached.push(n))(scope.host,scope,filter,r=>calls.push(r))
  const next=()=>{assert.equal(timers.length,1);timers.shift()()}
  return {events,calls,timers,attached,scope,host,node,start,next}
}

test('probe waits for the same scope, host type and nonzero layout, forwards one actual result',t=>{
  const {events,calls,timers,attached,scope,host,node,start,next}=probeFixture(t)
  start()
  scope.host=host
  next()
  host.child=node
  next()
  host.type='webgl'
  host.bounds={width:0,height:12,left:0,right:0}
  next()
  assert.deepEqual(calls,[])
  assert.deepEqual(attached,[])
  assert.deepEqual(events,[['QUERY',0,0,0]])
  host.bounds={width:37,height:12,left:5,right:42}
  next()
  assert.deepEqual(calls,[[{node,nodeCanvasType:'webgl',...host.bounds}]])
  assert.equal(calls[0][0].node,node)
  assert.deepEqual(attached,[node])
  assert.deepEqual(timers,[])
  assert.deepEqual(events,[['QUERY',0,0,0],['CALLBACK',1,1,1]])
})

test('probe timeout does not invent a host, a size or a successful callback',t=>{
  const {events,calls,timers,attached,scope,host,node,start,next}=probeFixture(t)
  start()
  for(let i=0;i<90;i++)next()
  assert.deepEqual(timers,[])
  assert.deepEqual(attached,[])
  assert.deepEqual(calls,[[null]])
  assert.deepEqual(events.pop(),['CALLBACK',2,0,0])
  scope.host=host
  host.type='webgl'
  host.child=node
  host.bounds={width:0,height:12}
  start()
  for(let i=0;i<90;i++)next()
  assert.deepEqual(timers,[])
  assert.deepEqual(calls[1],[{node,nodeCanvasType:'webgl',...host.bounds}])
  assert.deepEqual(events.pop(),['CALLBACK',1,2,1])
})

sandbox('entry version, missing dependency and logs are never reported as successful or leaked',async t=>{
  const f=fixture(t)
  f.set('throw Error("Cannot find package PRIVATE_DETAIL")')
  let out=await buildH5(f)
  assert.equal(out.code,'DEPENDENCIES')
  assert.equal(out.dist,null)
  assert.equal(JSON.stringify(out).includes('PRIVATE_DETAIL'),false)
  writeFileSync(join(f.cli,'package.json'),'{"name":"@tarojs/cli","version":"4.1.0","bin":{"taro":"bin/taro"}}')
  out=await buildH5({...f,root:f.candidate()})
  assert.equal(out.code,'DEPENDENCIES')
  out=await buildH5({...f,root:f.candidate(),source:f.root+'/missing'})
  assert.equal(out.ok,false)
})

sandbox('reject outside links, hardlinks, previous dist, broad permissions and .git',async t=>{
  const f=fixture(t)
  for(const name of ['dist','node_modules','.git']){
    const root=f.candidate()
    mkdirSync(join(root,name))
    assert.equal((await buildH5({...f,root})).code,'SCOPE')
  }
  const loose=f.candidate()
  chmodSync(loose,0o755)
  assert.equal((await buildH5({...f,root:loose})).code,'SCOPE')
  symlinkSync('../outside',join(f.modules,'link'))
  const outside=await buildH5(f)
  assert.equal(outside.code,'SCOPE')
  assert.equal(outside.reason,'EXTERNAL_LINK')
  rmSync(join(f.modules,'link'))
  linkSync(join(f.source,'outside'),join(f.modules,'hard'))
  const alias=await buildH5({...f,root:f.candidate()})
  assert.equal(alias.code,'SCOPE')
  assert.equal(alias.reason,'HARDLINK')
  assert.equal(alias.stage,'DEPENDENCIES')
  symlinkSync(f.modules,join(loose,'external'))
  chmodSync(loose,0o700)
  assert.equal((await buildH5({...f,root:loose})).code,'SCOPE')
})

sandbox('exclude dot-env trees by name, never follow links or copy values, bind the excluded set',async t=>{
  const f=fixture(t)
  mkdirSync(join(f.modules,'.env.example'))
  writeFileSync(join(f.modules,'.env.example','fixture'),'not a render input')
  symlinkSync('../outside',join(f.modules,'.env.local'))
  const hidden=join(f.cli,'.env')
  writeFileSync(hidden,'synthetic-only')
  const first=await buildH5(f)
  assert.equal(first.code,'OK')
  assert.doesNotMatch(JSON.stringify(first),/\.env|synthetic-only|outside/)
  for(const item of ['.env.example','.env.local','@tarojs/cli/.env'])
    assert.equal(existsSync(join(f.root,'node_modules',item)),false)
  writeFileSync(hidden,'changed private data must not affect the verified input')
  const next=await buildH5({...f,root:f.candidate()})
  assert.equal(first.dependencies,next.dependencies)
  const root=f.candidate()
  f.set(success+'\nsetTimeout(()=>{},500)')
  afterOutput(t,root,()=>rmSync(hidden))
  assert.equal((await buildH5({...f,root})).code,'CHANGED')
})

sandbox('skip only the two exact pnpm backend aliases and detect their replacement',async t=>{
  const f=fixture(t)
  const base='.pnpm/node_modules',aliases=join(f.modules,base)
  mkdirSync(aliases)
  for(const name of ['server','closed-domain-server'])symlinkSync('../../../'+name,join(aliases,name))
  const result=await buildH5(f)
  assert.equal(result.code,'OK')
  for(const name of ['server','closed-domain-server'])
    assert.throws(()=>readFileSync(join(f.root,'node_modules',base,name)),{code:'ENOENT'})
  const alias=join(aliases,'server')
  for(const target of ['../../../other','../../../closed-domain-server','../../../../server',join(f.source,'server')]){
    rmSync(alias)
    symlinkSync(target,alias)
    assert.equal((await buildH5({...f,root:f.candidate()})).reason,'EXTERNAL_LINK')
  }
  rmSync(alias)
  symlinkSync('../../../server',alias)
  const root=f.candidate()
  f.set(success+'\nsetTimeout(()=>{},500)')
  afterOutput(t,root,()=>rmSync(alias))
  assert.equal((await buildH5({...f,root})).code,'CHANGED')
})

sandbox('failure diagnosis reports only closed categories and preserves build stage',async t=>{
  const f=fixture(t)
  for(const [reason,body] of [
    ['ACCESS_OPEN',"throw Error('EPERM: open PRIVATE_SOURCE')"],
    ['ACCESS_MKDIR',"throw Error('EPERM: mkdir PRIVATE_SOURCE')"],
    ['ACCESS_MKDIR_PROJECT_CACHE',"throw Error('EPERM: mkdir '+process.cwd()+'/.swc/PRIVATE_SOURCE')"],
    ['ACCESS_MKDIR_PROJECT',"require('node:fs').mkdirSync(process.cwd()+'/PRIVATE_SOURCE')"],
    ['OUTPUT_SCOPE',"throw Error('MAOE_TARO_OUTPUT PRIVATE_SOURCE')"],
    ['ACCESS_OPEN_CONFIG',"throw Error('EPERM: open '+process.cwd()+'/config/PRIVATE_SOURCE')"],
    ['ACCESS_SCANDIR_OUTSIDE',"throw Error('EACCES: scandir /PRIVATE_SOURCE')"],
    ['MISSING_MODULE',"throw Error('Cannot find module PRIVATE_SOURCE')"],
    ['MISSING_MODULE',"throw Error('Could not resolve PRIVATE_SOURCE')"],
    ['SYSTEM_CONFIG',"throw Error('PRIVATE_SOURCE/system-configuration-0.5.1/src/dynamic_store.rs:154')"],
    ['CHILD_PROCESS',"require('node:child_process').execSync('PRIVATE_SOURCE')"],
    ['UNCLASSIFIED',"console.error('PRIVATE_SOURCE');process.exit(1)"],
    ['EMPTY','process.exit(1)']
  ]){
    f.set(body)
    const result=await buildH5({...f,root:f.candidate()})
    assert.equal(result.stage,'BUILD')
    assert.equal(result.reason,reason)
    assert.equal(result.ok,false)
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE_SOURCE|\.pnpm|\/tmp\//)
  }
})

sandbox('module resolution reports only fixed categories and never releases partial output',async t=>{
  const f=fixture(t)
  for(const [message,resolver,request,tool,area,type] of [
    ["[vite:react-babel] Cannot find package '@babel/plugin-proposal-decorators' imported from /PRIVATE/babel-virtual-resolve-base.js",'BABEL','BARE','BABEL_DECORATORS','UNKNOWN','OTHER'],
    ['✘ [ERROR] Could not resolve "./PRIVATE"\nsrc/app.config.ts:1:1','ESBUILD','RELATIVE','OTHER','APP_CONFIG','OTHER'],
    ['[RollupError] Could not resolve "../PRIVATE.png" from "/PRIVATE/src/index.tsx"','ROLLUP','RELATIVE','OTHER','SOURCE','ASSET'],
    ["Cannot find module '/PRIVATE/secret.js'\nRequire stack: /node_modules/PRIVATE",'NODE','ABSOLUTE','OTHER','DEPENDENCY','SCRIPT'],
    ["[vite:load] Failed to resolve import '@/PRIVATE.scss'",'VITE','ALIAS','OTHER','UNKNOWN','STYLE'],
    ["Cannot find package 'PRIVATE' exported from /PRIVATE/src/index.html",'UNKNOWN','BARE','OTHER','HTML','OTHER'],
    ['MODULE_NOT_FOUND PRIVATE','NODE','UNKNOWN','OTHER','UNKNOWN','OTHER']
  ]){
    f.set(success+'\nconsole.error('+JSON.stringify(message)+');process.exitCode=1')
    const report=await buildH5({...f,root:f.candidate()})
    assert.equal(report.reason,'MISSING_MODULE')
    assert.equal(report.dist,null)
    assert.deepEqual(report.progress,{resolver,request,tool,area,type})
    assert.doesNotMatch(JSON.stringify(report),/PRIVATE|secret|@babel|\.png|\.ts|\.js|\.scss/)
  }
})

sandbox('a timeout after an index write retains only bounded observations, never a usable dist',async t=>{
  const timer=setTimeout
  t.mock.method(globalThis,'setTimeout',(fn,delay,...args)=>timer(fn,delay===180000?1300:delay,...args))
  const f=fixture(t)
  f.set(success+'\nconsole.error("compiled successfully PRIVATE_SOURCE")\n'+
    'require("node:child_process").spawnSync("PRIVATE_COMMAND")\nsetInterval(()=>{},1000)')
  const result=await buildH5(f)
  assert.equal(result.code,'TIMEOUT')
  assert.equal(result.reason,'DEADLINE')
  assert.deepEqual(result.progress,{output:'INDEX',activity:'FINISH_SIGNAL',denied:['spawnSync']})
  assert.equal(result.dist,null)
  assert.doesNotMatch(JSON.stringify(result),/PRIVATE|\.pnpm|\/tmp\//)
})

sandbox('successful exit requires fresh H5 with a local JS entry',async t=>{
  const f=fixture(t)
  for(const code of ['process.exit(0)',success.replace('./app.js','../outside.js'),
    success.replace('./app.js','https://invalid.invalid/app.js'),success.replace('./app.js','./missing.js')]){
    f.set(code)
    const out=await buildH5({...f,root:f.candidate()})
    assert.equal(out.ok,false)
    assert.equal(out.code,'OUTPUT')
  }
})

function afterOutput(t,root,fn){
    const timer=setInterval(()=>{
      if(existsSync(join(root,'dist/index.html'))){clearInterval(timer);fn()}
    },5)
    t.after(()=>clearInterval(timer))
}
sandbox('dependency drift invalidates the output, cancellation terminates the compiler',async t=>{
  const f=fixture(t)
  f.set(success+'\nsetTimeout(()=>{},600)')
  afterOutput(t,f.root,()=>writeFileSync(join(f.modules,'content'),'changed during build'))
  assert.equal((await buildH5(f)).code,'CHANGED')
  const controller=new AbortController(),root=f.candidate()
  afterOutput(t,root,()=>controller.abort())
  const out=await buildH5({...f,root,signal:controller.signal})
  assert.equal(out.code,'CANCELLED')
  assert.equal(out.dist,null)
  assert.equal((await buildH5({...f,root,signal:controller.signal})).code,'CANCELLED')
})

test('allow a packaged arm64 esbuild to transform synthetic TS, deny shell execution',{
  skip:!supported||!existsSync(binary)
},async t=>{
  const f=fixture(t)
  const exec='.pnpm/@esbuild+darwin-arm64@0.25.12/node_modules/@esbuild/darwin-arm64'
  const dir=join(f.modules,exec)
  mkdirSync(join(dir,'bin'),{recursive:true})
  copyFileSync(binary,join(dir,'bin/esbuild'))
  writeFileSync(join(dir,'package.json'),'{"name":"@esbuild/darwin-arm64","version":"0.25.12"}')
  f.set([
    success,
    'const cp=require("node:child_process")',
    'const exe=process.cwd()+"/node_modules/'+exec+'/bin/esbuild"',
    'const built=cp.spawnSync(exe,["--loader=ts"],{input:"const n: number = 3"})',
    'if(built.status!==0||!built.stdout.toString().includes("n = 3"))process.exit(2)',
    'if(!cp.spawnSync("/usr/bin/true").error)process.exit(3)',
    'if(!cp.spawnSync(process.execPath,["-v"]).error)process.exit(4)'
  ].join('\n'))
  assert.equal((await buildH5(f)).code,'OK')
})
