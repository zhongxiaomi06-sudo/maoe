import test from 'node:test'
import assert from 'node:assert/strict'
import {copyFileSync,existsSync,mkdirSync,mkdtempSync,readFileSync,readdirSync,realpathSync,rmSync,
  symlinkSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {dirname,join,relative} from 'node:path'
import {buildFace,buildH5} from './build.mjs'
import {createHash} from 'node:crypto'
import {projectFace} from './offline-face.mjs'

const supported=process.platform==='darwin'&&process.arch==='arm64'
const sandbox=(name,run)=>test(name,{skip:!supported},run)
// Optional local fixture: a preverified offline extract, never fetched by
// these tests. Only fingerprinted entries enter disposable synthetic trees.
const packages=process.env.MAOE_TEST_OPENCARD_BYTES
const pinned=(name,run)=>test(name,{skip:!supported||!packages},run)
const routing={cardType:'interest',serviceDomain:'none'}
function put(path,body){
  mkdirSync(dirname(path),{recursive:true})
  writeFileSync(path,typeof body==='string'||Buffer.isBuffer(body)?body:JSON.stringify(body))
}
function link(path,target){
  mkdirSync(dirname(path),{recursive:true})
  symlinkSync(relative(dirname(path),target),path)
}
function fixture(t){
  const base=mkdtempSync(join(realpathSync(tmpdir()),'card-target-'))
  t.after(()=>rmSync(base,{recursive:true,force:true}))
  const source=join(base,'original/opencard'),modules=join(source,'node_modules')
  mkdirSync(modules,{recursive:true})
  put(join(source,'private'),'hidden')
  put(join(base,'original/node_modules/outside'),'hidden')
  function input(route=routing){
    const root=mkdtempSync(join(base,'project-'))
    put(join(root,'package.json'),{scripts:{build:'exit 1',prebuild:'exit 1'}})
    put(join(root,'config/index.ts'),'export default {}')
    put(join(root,'src/app.config.ts'),'export default {cards:["pages/one"]}')
    return {source,root,routing:route}
  }
  return {modules,source,input}
}

function deps(modules,service,face){
  const doctor=join(modules,'@tarojs/plugin-doctor')
  put(join(doctor,'package.json'),{name:'@tarojs/plugin-doctor',version:'0.0.13'})
  put(join(doctor,'js-binding.js'),
    'exports.validateConfig=async(a,b,network)=>({isValid:network===false})')
  const helper=face?join(face,'compiler/tarojs-helper'):join(modules,'@tarojs/helper')
  const svc=face?join(face,'compiler/tarojs-service'):join(modules,'@tarojs/service')
  put(join(helper,'package.json'),{name:'@tarojs/helper',version:'4.2.0'})
  put(join(helper,'dist/esbuild/index.js'),
    'exports.requireWithEsbuild=()=>{};exports.defaultEsbuildLoader={".ts":"ts"}')
  put(join(helper,'index.js'),'exports.dotenvParse=()=>({});exports.patchEnv=()=>({})')
  put(join(svc,'package.json'),{name:'@tarojs/service',version:'4.2.0',main:'dist/index.js'})
  put(join(svc,'dist/index.js'),service)
}

const pinnedEntries=['runtime/build.mjs','runtime/resolver.cjs','modules.json',
  'compiler/tarojs-plugin-platform-tt/dist/components-react.js',
  ...['package.json','index.js','dist/index.js','dist/runtime.js'].map(n=>'compiler/tarojs-plugin-inject/'+n)]
function install(f,version,body,{sdk=true,pins=true,packed=false}={}){
  const name='@open-dy/opencard-taro'
  const label=packed?'@open-dy+opencard-taro@file+..+tarballs+'+'a'.repeat(128)+'.tgz':'kit'
  const kit=sdk?join(f.modules,'.pnpm',label,'node_modules',name):join(f.modules,name)
  if(sdk){
    const sdkName='@open-dy/vibecoding-sdk-opencard'
    const host=join(f.modules,'.pnpm/sdk/node_modules')
    put(join(host,sdkName,'package.json'),{name:sdkName,dependencies:{[name]:version}})
    link(join(f.modules,sdkName),join(host,sdkName))
    link(join(host,name),kit)
  }
  put(join(kit,'package.json'),{name,version,bin:{'opencard-taro':'./runtime/build.mjs'},
    dependencies:{'@tarojs/plugin-doctor':'0.0.13'}})
  if(pins){
    for(const part of pinnedEntries){
      const path=join(packages,'opencard-taro-'+version,part.replaceAll('/','__'))
      put(join(kit,part),readFileSync(path))
    }
  }
  put(join(kit,'compiler/tarojs-shared/index.js'),[
    'exports.isArray=Array.isArray;exports.isObject=x=>!!x&&typeof x==="object"',
    'exports.isFunction=x=>typeof x==="function";exports.isString=x=>typeof x==="string"',
    'exports.hasOwn=Object.hasOwn',
    'exports.mergeInternalComponents=c=>globalThis.internal=c',
    'exports.mergeReconciler=c=>globalThis.recon=c',
    'exports.processApis=(t,g,o)=>globalThis.apis=o'
  ].join('\n'))
  put(join(kit,'compiler/tarojs-cli/package.json'),{name:'@tarojs/cli',version:'4.2.0'})
  for(const plugin of ['platform-tt','framework-react'])
    put(join(kit,'compiler/tarojs-plugin-'+plugin+'/index.js'),'module.exports={}')
  deps(f.modules,[
    'const fs=require("node:fs"),a=require("node:assert/strict")',
    'exports.Config=class {async init(){this.isInitSuccess=true;',
    'this.initialConfig={framework:"react",compiler:"vite",outputRoot:"card-build"}}',
    'getConfigWithNamed(){return this.initialConfig}}',
    'exports.Kernel=class {constructor({config}){this.config=config;this.initialConfig=config.initialConfig}',
    'initPaths(){this.paths={}}',
    'async run(args){',
    'this.initPaths();a.equal(this.paths.outputPath,process.cwd()+"/dist")',
    'a.equal(this.config.getConfigWithNamed("tt","mini").outputRoot,"dist")',
    'a.deepEqual(process.argv.slice(2),["build","--type","tt"])',
    'a.equal(args.opts.options.platform,"tt");a.equal(args.opts.options.noCheck,false)',
    'a.equal(process.env.TARO_ENV,"tt");a.equal(process.env.npm_config_offline,"true")',
    'a.equal(process.env.HOME,process.cwd()+"/.maoe-h5")',
    'a.throws(()=>fs.readFileSync('+JSON.stringify(join(f.source,'private'))+'))',
    'a.throws(()=>fs.readFileSync('+JSON.stringify(join(f.source,'../node_modules/outside'))+'))',
    'a.throws(()=>fs.writeFileSync("package.json","bad"))',
    'a.ok(require("node:child_process").spawnSync("/usr/bin/true").error)',
    body,
    '}}'
  ].join('\n'),kit)
  return kit
}

const emit=[
  'fs.mkdirSync("dist/pages")',
  'fs.writeFileSync("dist/app.json",JSON.stringify({compileType:"card",cards:["pages/one"]}))',
  'fs.writeFileSync("dist/pages/one.ttml","<view>one</view>")',
  'fs.writeFileSync("dist/pages/one.json","{}")',
  'fs.writeFileSync("dist/pages/one.js","Component({})")'
].join('\n')

const hash=x=>createHash('sha256').update(x).digest('hex')
const name='src/pages/item/view.tsx',ref='../../../../src/assets/icons/blue.png'
const picture=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')
const privateCopy='maoe-tt-assets/'+hash(JSON.stringify([name,ref]))+'.png'
function imageCase(){
  const files=new Map([
    ['opencard/config/index.ts',Buffer.from('export default {}')],
    ['opencard/package.json',Buffer.from('{}')],['opencard/pnpm-lock.yaml',Buffer.from('lockfileVersion: "9.0"')],
    ['config/card-routing.json',Buffer.from('{"cardData":{"serviceDomain":"none"}}')],
    ['src/assets/icons/blue.png',picture],['upload-assets/pin.png',picture],
    ['src/assets/unused.png',picture],['other.png',picture],
    ['opencard/'+name,Buffer.from("import blue from '"+ref+"'; import pin from '../../../../upload-assets/pin.png';"+
      "import type Unused from '../../../../src/assets/unused.png'; import other from '../../../../other.png'")]
  ])
  const proof={files:[...files].map(([path,b])=>({path,hash:hash(b)}))}
  return {files,proof,project:()=>projectFace({files,version:'a'.repeat(64)},proof)}
}

test('TT: accepted page edits keep only the registered original image edges',async()=>{
  const {files,proof,project}=imageCase(),original=new Map(files),page='opencard/'+name
  const changed=original.get(page).toString()+'; export const fixed=1'
  const next=()=>projectFace({files,version:'b'.repeat(64)},proof,original)
  files.set(page,Buffer.from(changed))
  await assert.rejects(project(),{code:'FACE_INPUTS'})
  const view=await next()
  assert.deepEqual(view.files.get(privateCopy),picture)
  assert.deepEqual(view.files.get(name),files.get(page))
  for(const edit of [changed.replace(ref,'../../../../src/assets/unused.png'),
    changed.replace("import blue from '"+ref+"';","")]){
    files.set(page,Buffer.from(edit))
    await assert.rejects(next(),{code:'FACE_INPUTS'})
  }
  files.set(page,Buffer.from(changed))
  original.set(page,files.get(page))
  await assert.rejects(next(),{code:'FACE_INPUTS'})
})

test('TT: only exact static image edges already pinned at both ends are materialized',async()=>{
  const base=imageCase(),out=await base.project()
  assert.deepEqual(out.files.get(privateCopy),picture)
  assert.equal(out.files.get(name),base.files.get('opencard/'+name))
  assert.equal([...out.files.keys()].filter(p=>p.endsWith('.png')).length,2)
  assert.ok(out.manifest.some(row=>row.path===privateCopy&&row.hash===hash(picture)))
  assert.ok(!out.files.has('src/assets/icons/blue.png'))
  assert.equal(base.files.size,9)
  for(const path of ['opencard/'+name,'src/assets/icons/blue.png']){
    const f=imageCase()
    f.proof.files=f.proof.files.filter(row=>row.path!==path)
    await assert.rejects(f.project(),{code:'FACE_INPUTS'})
  }
  for(const img of [Buffer.from('not a picture'),Buffer.concat([picture,Buffer.alloc(8*1024**2)])]){
    const f=imageCase(),key='src/assets/icons/blue.png'
    f.files.set(key,img)
    f.proof.files.find(row=>row.path===key).hash=hash(img)
    await assert.rejects(f.project(),{code:img.length>100?'LIMIT':'FACE_INPUTS'})
  }
  base.files.set('opencard/'+privateCopy,picture)
  await assert.rejects(base.project(),{code:'SCOPE'})
})

pinned('TT: private image resolver cannot match a second importer, path guess or unbound asset',async t=>{
  const f=fixture(t),input=f.input()
  const view=await imageCase().project()
  for(const [path,bytes] of view.files)if(path===name||path.endsWith('.png'))put(join(input.root,path),bytes)
  install(f,'0.1.25',[
    'const m=this.config.getConfigWithNamed("tt","mini").compiler.vitePlugins[0]',
    'const file=process.cwd()+"/'+name+'",spec="'+ref+'"',
    'a.equal(m.resolveId(spec,file),process.cwd()+"/'+privateCopy+'")',
    'a.equal(m.resolveId(spec,file+"x"),null)',
    'a.equal(m.resolveId(spec+"?raw",file),null)',
    'a.equal(m.resolveId("../"+spec,file),null)',
    'a.equal(m.resolveId("../../../../src/assets/unused.png",file),null)',
    emit
  ].join('\n'))
  const result=await buildFace(input)
  assert.equal(result.ok,true,JSON.stringify(result))
})

pinned('TT: direct and pnpm SDK entries use real pinned dispatch and only the face tree',async t=>{
  for(const [version,sdk,route] of [['0.1.25',true,routing],['0.1.26',false,routing],['0.1.27',true,
    {cardType:'post',serviceDomain:'closed'}],['0.1.26',true,
    {cardType:'interest',serviceDomain:'open'}]]){
    const f=fixture(t)
    install(f,version,[
      'a.equal(process.env.VIBECODING_CARD_TYPE,'+JSON.stringify(route.cardType)+')',
      'a.equal(process.env.IS_CARD_CLOSED_DOMAIN,'+JSON.stringify(String(route.serviceDomain==='closed'))+')',
      emit
    ].join('\n'),{sdk})
    const request=f.input(route),before=readdirSync(request.root)
    const result=await buildFace(request)
    assert.equal(result.ok,true,JSON.stringify(result))
    assert.equal(result.code,'OK')
    assert.equal(result.dist,join(request.root,'dist'))
    assert.match(result.dependencies,/^[a-f0-9]{64}$/)
    assert.deepEqual(readdirSync(request.root).sort(),[...before,'node_modules','.maoe-h5','dist'].sort())
    assert.equal(existsSync(join(f.source,'dist')),false)
    assert.equal((await buildFace(request)).code,'SCOPE')
  }
})

pinned('TT: pinned SDK inject emits into existing private cache, Vite resolves only the generated imports',async t=>{
  for(const [version,sdk,packed] of [['0.1.25',true,false],['0.1.26',false,false],['0.1.27',true,true]]){
    const f=fixture(t)
    const kit=install(f,version,[
      'const resolver=require("../../../runtime/resolver.cjs")',
      'const plugin=resolver.loadModule("@tarojs/plugin-inject").default',
      'const platform={template:{mergeComponents(){}},runtimePath:"test"}',
      'const ctx={helper:{fs},registerMethod({fn}){fn(platform)}}',
      'plugin(ctx,{syncApis:["syncEntry"],asyncApis:["asyncEntry"],components:{PRIVATE:{}}})',
      'const runtime=resolver.resolveModule(platform.runtimePath[1])',
      'const m=this.config.getConfigWithNamed("tt","mini").compiler.vitePlugins[0]',
      'a.equal(m.resolveId("./components",runtime+"X"),null)',
      'a.equal(m.resolveId("./external",runtime),null)',
      'a.equal(m.resolveId("@tarojs/plugin-inject/dist/runtime",runtime),null)',
      'const cache=process.cwd()+"/.maoe-h5/taro-inject/"',
      'for(const id of ["components","apis-list"]){',
      ' const path=m.resolveId("./"+id,runtime)',
      ' a.equal(path,cache+id+".js")',
      ' a.throws(()=>fs.writeFileSync(require("node:path").dirname(runtime)+"/"+id+".js","bad"))',
      ' const data=await import(require("node:url").pathToFileURL(path).href)',
      ' if(id==="components")a.deepEqual(data.components,{PRIVATE:{}})',
      ' else {a.ok(data.noPromiseApis.has("syncEntry"));a.ok(data.needPromiseApis.has("asyncEntry"))}',
      '}',
      emit
    ].join('\n'),{sdk,packed})
    const folder=join(kit,'compiler/tarojs-plugin-inject/dist')
    const input=f.input(),result=await buildFace(input)
    assert.equal(result.ok,true,JSON.stringify(result))
    assert.equal(result.dist,join(input.root,'dist'))
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE|node_modules|\.pnpm|opencard-taro/)
    assert.deepEqual(readdirSync(join(input.root,'.maoe-h5/taro-inject')).sort(),['apis-list.js','components.js'])
    const copy=join(input.root,'node_modules',relative(f.modules,folder))
    assert.deepEqual(readdirSync(folder).sort(),['index.js','runtime.js'])
    assert.deepEqual(readdirSync(copy).sort(),['index.js','runtime.js'])
    for(const part of readdirSync(folder))assert.deepEqual(readFileSync(join(copy,part)),readFileSync(join(folder,part)))
  }
})

const esbuildRoot=new URL('../../tools/spatial/node_modules/',import.meta.url)
const esbuildBinary=new URL('@esbuild/darwin-arm64/bin/esbuild',esbuildRoot)
test('TT: real esbuild bundles the relocated React map and the SDK runtime with generated imports',{
  skip:!supported||!packages||!existsSync(esbuildBinary)
},async t=>{
  const f=fixture(t),kit=install(f,'0.1.27',[
    'const resolver=require("../../../runtime/resolver.cjs")',
    'const plugin=resolver.loadModule("@tarojs/plugin-inject").default',
    'const platform={template:{mergeComponents(){}},runtimePath:"test",taroComponentsPath:"@tarojs/plugin-platform-tt/dist/components-react"}',
    'const ctx={helper:{fs},registerMethod({fn}){fn(platform)}}',
    'plugin(ctx,{componentsMap:{Custom:"private"},components:{Custom:{}},syncApis:["entry"]})',
    'const sdk=resolver.vitePlugin()',
    'const m=this.config.getConfigWithNamed("tt","mini").compiler.vitePlugins[0]',
    'const entry=platform.runtimePath[1],map=platform.taroComponentsPath',
    'const contents="import "+JSON.stringify(entry)+"; export * from "+JSON.stringify(map)',
    'const result=await require("esbuild").build({stdin:{contents,resolveDir:process.cwd()},',
    ' bundle:true,write:false,format:"cjs",plugins:[{name:"test",setup(build){',
    '  build.onResolve({filter:/.*/},async({path,importer})=>{',
    '   const local=m.resolveId(path,importer)',
    '   if(local)return {path:local}',
    '   if(path==="../../tarojs-shared/")return {path:require("node:module").createRequire(importer).resolve(path)}',
    '   return await sdk.resolveId.call({resolve:s=>({path:require.resolve(s)})},path,importer)||undefined',
    '  })',
    ' }}]})',
    'const out=process.cwd()+"/.maoe-h5/result.cjs"',
    'fs.writeFileSync(out,result.outputFiles[0].contents)',
    'const app=require(out);a.equal(app.Custom,"private");a.equal(app.View,"view")',
    'a.deepEqual(globalThis.internal,{Custom:{}})',
    'globalThis.recon.initNativeApi({});a.ok(globalThis.apis.noPromiseApis.has("entry"))',
    emit
  ].join('\n'),{packed:true})
  const bin=join(f.modules,'.pnpm/@esbuild+darwin-arm64@file+..+tarballs+'+'c'.repeat(128)+
    '.tgz/node_modules/@esbuild/darwin-arm64')
  mkdirSync(join(bin,'bin'),{recursive:true})
  copyFileSync(esbuildBinary,join(bin,'bin/esbuild'))
  copyFileSync(new URL('@esbuild/darwin-arm64/package.json',esbuildRoot),join(bin,'package.json'))
  link(join(f.modules,'@esbuild/darwin-arm64'),bin)
  for(const part of ['package.json','lib/main.js'])
    put(join(f.modules,'esbuild',part),readFileSync(new URL('esbuild/'+part,esbuildRoot)))
  const helper=join(kit,'compiler/tarojs-helper/index.js')
  put(helper,readFileSync(helper,'utf8')+'\nexports.esbuild=require("esbuild")')
  const input=f.input(),result=await buildFace(input)
  assert.equal(result.ok,true,JSON.stringify(result))
  assert.deepEqual(readdirSync(join(input.root,'.maoe-h5/taro-inject')).sort(),
    ['apis-list.js','components-react.js','components.js'])
})

pinned('TT: packed React manifests are read-only, uncorrelated hints do not imply a write',async t=>{
  for(const packed of [false,true]){
    const f=fixture(t)
    const path=(packed?'.pnpm/react@file+..+tarballs+'+'a'.repeat(128)+'.tgz/node_modules/':'')+'react/package.json'
    put(join(f.modules,path),'{}')
    install(f,'0.1.27',[
      'const file=process.cwd()+"/node_modules/'+path+'"',
      'a.equal(fs.readFileSync(file,"utf8"),"{}")',
      'fs.writeFileSync(file,"PRIVATE")',
      emit
    ].join('\n'))
    const input=f.input(),result=await buildFace(input)
    assert.equal(result.reason,'ACCESS_OPEN_MODULES',JSON.stringify(result))
    assert.equal(result.dist,null)
    assert.deepEqual(result.progress,{operation:'OPEN',area:'DEPENDENCY',layout:packed?'PNPM_FILE':'DIRECT',
      mode:'WRITE',target:'REACT',type:'MANIFEST',caller:'TARO'})
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE|node_modules|\.pnpm|tarballs|aaaaaaa/)
    assert.equal(readFileSync(join(f.modules,path),'utf8'),'{}')
    assert.equal(readFileSync(join(input.root,'node_modules',path),'utf8'),'{}')
  }
  const f=fixture(t)
  install(f,'0.1.27',[
    'console.error("Error: EPERM: open \\""+process.cwd()+"/node_modules/PRIVATE/opaque\\"")',
    'console.error("unrelated\\n    at Object.writeFileSync (node:fs:1:1)")',
    'process.exitCode=1'
  ].join('\n'))
  const result=await buildFace(f.input())
  assert.equal(result.reason,'ACCESS_OPEN_MODULES',JSON.stringify(result))
  assert.deepEqual(result.progress,{operation:'OPEN',area:'DEPENDENCY',layout:'DIRECT',
    mode:'UNKNOWN',target:'OTHER',type:'OTHER',caller:'UNKNOWN'})
  assert.doesNotMatch(JSON.stringify(result),/PRIVATE|opaque|node_modules/)
})

pinned('TT: dependency drift and cancellation cannot publish a partial output',async t=>{
  const f=fixture(t)
  install(f,'0.1.27',emit+'\nawait new Promise(resolve=>setTimeout(resolve,600))')
  for(const cancel of [false,true]){
    const input=f.input(),controller=new AbortController()
    const timer=setInterval(()=>{
      if(!existsSync(join(input.root,'dist/pages/one.ttml')))return
      clearInterval(timer)
      if(cancel)controller.abort()
      else put(join(f.modules,'fixture-change'),'drift')
    },5)
    try{
      const result=await buildFace({...input,signal:controller.signal})
      assert.equal(result.code,cancel?'CANCELLED':'CHANGED')
      assert.equal(result.dist,null)
    }finally{clearInterval(timer)}
  }
})

pinned('TT: dependency, caller and prior artifacts cannot shadow the selected CLI',async t=>{
  const f=fixture(t)
  const kit=install(f,'0.1.27',emit)
  const request=f.input()
  put(join(request.root,'dist/app.json'),{cards:['pages/one']})
  assert.equal((await buildFace(request)).code,'SCOPE')
  put(join(f.modules,'@open-dy/opencard-taro/package.json'),{version:'0.1.27'})
  assert.equal((await buildFace(f.input())).code,'OK')
  const meta=JSON.parse(readFileSync(join(kit,'package.json')))
  put(join(kit,'package.json'),{...meta,version:'0.1.26'})
  assert.equal((await buildFace(f.input())).reason,'FACE_LAYOUT')
  put(join(kit,'package.json'),{...meta,bin:{'opencard-taro':'./runtime/alternate.mjs'}})
  assert.equal((await buildFace(f.input())).reason,'FACE_LAYOUT')
})

sandbox('TT: no parent fallback, shell, alternate command or caller-supplied compiler',async t=>{
  const f=fixture(t)
  put(join(f.source,'../node_modules/@open-dy/opencard-taro/package.json'),{})
  const missing=await buildFace(f.input())
  assert.equal(missing.reason,'FACE_MISSING')
  for(const route of [undefined,null,{...routing,extra:'tt'},{...routing,cardType:'other'},
    {...routing,serviceDomain:'other'}]){
    const input={...f.input(),routing:route}
    assert.equal((await buildFace(input)).code,'SCOPE')
  }
  for(const extra of [{command:'run'},{h5Profile:'custom'},{entry:'custom'}])
    assert.equal((await buildFace({...f.input(),...extra})).code,'SCOPE')
  install(f,'0.1.28',emit,{pins:false})
  assert.equal((await buildFace(f.input())).reason,'FACE_LAYOUT')
  link(join(f.modules,'escape'),join(f.source,'../node_modules'))
  assert.equal((await buildFace(f.input())).reason,'EXTERNAL_LINK')
})

pinned('TT: changing any pinned entry, resolver or module map blocks before dispatch',async t=>{
  for(const part of pinnedEntries){
    const f=fixture(t),kit=install(f,'0.1.27',emit)
    put(join(kit,part),'throw Error("PRIVATE")')
    const result=await buildFace(f.input())
    assert.equal(result.stage,'DEPENDENCIES')
    assert.equal(result.reason,'FACE_PIN')
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE|opencard-taro|node_modules/)
  }
})

pinned('TT: empty, HTML-only, inconsistent or escaping card bundles never pass',async t=>{
  for(const code of [
    'fs.writeFileSync("dist/index.html","not a card")',
    emit+'\nfs.writeFileSync("dist/pages/one.js"," ")',
    emit+'\nfs.writeFileSync("dist/pages/one.ttml","missing")',
    emit+'\nfs.writeFileSync("dist/pages/one.json","[]")',
    emit+'\nfs.writeFileSync("dist/app.json",JSON.stringify({cards:["../pages/one"]}))',
    emit+'\nfs.writeFileSync("dist/app.json",JSON.stringify({cards:["pages/one","pages/one"]}))',
    emit+'\nfs.writeFileSync("dist/app.json",JSON.stringify({cards:["pages/one","pages/two"]}))'
  ]){
    const f=fixture(t)
    install(f,'0.1.27',code)
    const result=await buildFace(f.input())
    assert.equal(result.ok,false)
    assert.equal(result.stage,'OUTPUT')
    assert.equal(result.dist,null)
  }
})

sandbox('H5 missing files expose only fixed classes without reading reported paths',async t=>{
  const f=fixture(t),cli=join(f.modules,'@tarojs/cli')
  put(join(cli,'package.json'),{name:'@tarojs/cli',version:'4.2.0',bin:{taro:'bin/taro'}})
  deps(f.modules,'exports.Kernel=class{initPaths(){}};exports.Config=class{getConfigWithNamed(){}}')
  for(const [path,area,type] of [
    ['package.json','MANIFEST','JSON'],['src/index.html','HTML','HTML'],
    ['src/assets/PRIVATE.jpg','ASSET','ASSET'],['src/PRIVATE.tsx','SOURCE','SCRIPT'],
    ['config/card-routing.json','DEPLOYMENT','JSON'],['node_modules/PRIVATE/package.json','DEPENDENCY','JSON'],
    ['vefaas/PRIVATE.json','DEPLOYMENT','JSON'],
    ['config/index.ts','BUILD_CONFIG','SCRIPT'],['src/app.config.ts','APP_CONFIG','SCRIPT'],
    ['../PRIVATE.js','OUTSIDE','UNKNOWN'],['src/PRIVATE.css','SOURCE','STYLE']
  ]){
    put(join(cli,'bin/taro'),'require("node:fs").readFileSync(process.cwd()+"/'+path+'")')
    const input=f.input()
    if(existsSync(join(input.root,path)))put(join(cli,'bin/taro'),
      `throw Error("ENOENT: no such file or directory, open '"+process.cwd()+"/${path}'")`)
    const result=await buildH5(input)
    assert.equal(result.reason,'MISSING_FILE',JSON.stringify(result))
    assert.deepEqual(result.progress,{operation:'OPEN',area,type})
    assert.doesNotMatch(JSON.stringify(result),/PRIVATE|node_modules|src\/|\/tmp\//)
  }
})
