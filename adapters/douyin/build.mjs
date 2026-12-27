// 024: host-only. The controller owns the approved candidate, project lock
// and removal of the entire disposable directory. Never run npm scripts.
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {constants as C,closeSync,fstatSync,lstatSync,mkdirSync,openSync,
  readdirSync,readFileSync,readlinkSync,readSync,realpathSync,symlinkSync,writeFileSync} from 'node:fs'
import {homedir,tmpdir} from 'node:os'
import {createRequire} from 'node:module'
import {dirname,isAbsolute,join,resolve,sep} from 'node:path'
import {setImmediate as pause} from 'node:timers/promises'
import {NODE,PROFILE,SANDBOX} from '../../web/project-semantic.mjs'

class Blocked extends Error {}
const check=(ok,code='SCOPE',reason)=>{if(!ok)throw Object.assign(new Blocked(code),{reason})}
const inside=(p,dir)=>p.startsWith(dir+sep)
const owned=s=>s.uid===process.getuid()
const same=(a,b)=>a.dev===b.dev&&a.ino===b.ino&&a.ctimeMs===b.ctimeMs&&a.size===b.size
const lookup=p=>lstatSync(p,{throwIfNoEntry:false})
const make=path=>mkdirSync(path,{mode:0o700})
const abort=signal=>check(!signal?.aborted,'CANCELLED')
const MB=1024*1024
const pinned=createRequire(import.meta.url)('../../native/runtime/package.json').optionalDependencies['node-bin-darwin-arm64']

function directory(path){
  check(typeof path==='string'&&isAbsolute(path)&&resolve(path)===path&&path!==sep&&
    path!==homedir()&&!inside(homedir(),path)&&!/[\\\0-\x1f]/.test(path),'SCOPE','ROOT')
  const s=lstatSync(path)
  check(s.isDirectory()&&owned(s)&&realpathSync(path)===path,'SCOPE','DIRECTORY')
  return s
}
function runtime(){
  check(process.platform==='darwin'&&process.arch==='arm64','SANDBOX')
  for(const path of [SANDBOX,NODE]){
    const s=lstatSync(path)
    check(s.isFile()&&(owned(s)||s.uid===0)&&!(s.mode&0o6022)&&(s.mode&0o111)&&
      realpathSync(path)===path,'SANDBOX')
  }
}
function bytes(path,s){
  check(s.isFile()&&s.nlink===1&&owned(s),'SCOPE',s.nlink>1?'HARDLINK':'FILE')
  const fd=openSync(path,C.O_RDONLY|C.O_NOFOLLOW|C.O_NONBLOCK)
  try{
    check(same(s,fstatSync(fd)),'CHANGED')
    const data=Buffer.allocUnsafe(s.size)
    let i=0
    while(i<data.length){
      const n=readSync(fd,data,i,data.length-i,null)
      check(n>0,'CHANGED')
      i+=n
    }
    check(same(s,fstatSync(fd))&&same(s,lstatSync(path)),'CHANGED')
    return data
  }finally{closeSync(fd)}
}

const caches=new Set(['.cache','.vite','.vite-temp'])
const binary=/^(?:\.pnpm\/@esbuild\+darwin-arm64@\d+\.\d+\.\d+\/node_modules\/)?@esbuild\/darwin-arm64\/bin\/esbuild$/
const ignore=/^(?:\.env(?:\..*)?|\.npmrc|\.yarnrc(?:\.yml)?|\.netrc|\.git|\.ssh|\.aws|\.dycard)$/i
// Hash exactly the regular bytes copied. pnpm's internal relative links are
// recreated only after all real files have been copied, never followed in
// the source tree. No global store, package manager, lifecycle or old cache.
const packedBinary=/^\.pnpm\/@esbuild\+darwin-arm64@file\+\.\.\+tarballs\+[a-f0-9]{128}\.tgz\/node_modules\/@esbuild\/darwin-arm64\/bin\/esbuild$/
async function snapshot(from,to,signal,packed=false){
  const hash=createHash('sha256'),links=[],programs=[]
  let count=0,size=0
  const add=record=>hash.update(JSON.stringify(record)+'\n')
  async function visit(dir,rel,depth){
    check(depth<64,'LIMIT')
    const before=directory(dir)
    const names=readdirSync(dir).sort()
    for(const name of names){
      if(!rel&&caches.has(name))continue
      check(++count<=250000,'LIMIT')
      if(count%128===0){await pause();abort(signal)}
      const part=rel?rel+'/'+name:name,path=join(dir,name),out=to&&join(to,part)
      check(!/[\\\0-\x1f\ufffd]/.test(name),'SCOPE','PRIVATE_NAME')
      // Packaged examples routinely ship dot-env fixtures. Bind the
      // exclusion set on both passes. Never stat, follow or copy an entry.
      if(/^\.env(?:\..*)?$/i.test(name)){
        add(['excluded',part])
        continue
      }
      check(!ignore.test(name),'SCOPE','PRIVATE_NAME')
      const s=lstatSync(path)
      check(owned(s),'SCOPE','OWNER')
      if(s.isSymbolicLink()){
        const dest=readlinkSync(path)
        // Never resolve backend workspace aliases into the H5 build. Even
        // an omitted alias has to match exactly and stay put on both passes.
        if(rel==='.pnpm/node_modules'&&['server','closed-domain-server'].includes(name)&&dest==='../../../'+name){
          check(same(s,lstatSync(path)),'CHANGED')
          add(['excluded-workspace',part,dest,s.dev,s.ino,s.ctimeMs])
          continue
        }
        check(!isAbsolute(dest)&&!/[\\\0-\x1f]/.test(dest)&&inside(resolve(dirname(path),dest),from),'SCOPE','EXTERNAL_LINK')
        // Do not let ../../ leave and then re-enter under the source's
        // basename, or traverse another symlink followed by a parent step.
        const parts=dest.replace(/^(?:\.\/)+/,'').split('/')
        let parents=0
        while(parts[parents]==='..')parents++
        check(parents<=depth&&parts.slice(parents).every(n=>n&&n!=='.'&&n!=='..'),'SCOPE','LINK_SHAPE')
        check(same(s,lstatSync(path)),'CHANGED')
        add(['l',part,dest])
        links.push([part,dest])
      }else if(s.isDirectory()){
        add(['d',part])
        if(out)make(out)
        await visit(path,part,depth+1)
      }else{
        check(s.size<=128*MB&&(size+=s.size)<=2048*MB,'LIMIT')
        const data=bytes(path,s)
        add(['f',part,s.mode&0o777,createHash('sha256').update(data).digest('hex')])
        const exe=binary.test(part)||packed&&packedBinary.test(part)
        if(exe){
          check(programs.length<12&&(s.mode&0o111)&&!(s.mode&0o6022)&&data.length>32&&
            data.readUInt32LE(0)===0xfeedfacf&&data.readUInt32LE(4)===0x0100000c,'DEPENDENCIES')
          programs.push(part)
        }
        if(out)writeFileSync(out,data,{flag:'wx',mode:exe?0o500:0o400})
      }
    }
    check(same(before,directory(dir)),'CHANGED')
  }
  await visit(from,'',0)
  if(to){
    for(const [part,dest] of links)symlinkSync(dest,join(to,part))
    for(const [part] of links)check(inside(realpathSync(join(to,part)),to),'SCOPE','LINK_TARGET')
  }
  return {digest:hash.digest('hex'),programs}
}

function manifest(folder){
  const path=join(folder,'package.json'),s=lstatSync(path)
  check(s.isFile()&&s.size<=MB,'DEPENDENCIES')
  return JSON.parse(bytes(path,s).toString('utf8'))
}
function compiler(modules,programs){
  const cli=realpathSync(join(modules,'@tarojs/cli'))
  check(inside(cli,modules))
  const pkg=manifest(cli)
  check(pkg.name==='@tarojs/cli'&&/^4\.2\.\d+$/.test(pkg.version)&&
    typeof pkg.bin?.taro==='string'&&/^(?:\.\/)?bin\/taro(?:\.js)?$/.test(pkg.bin.taro),'DEPENDENCIES')
  const entry=join(cli,pkg.bin.taro)
  check(realpathSync(entry)===entry&&lstatSync(entry).isFile(),'DEPENDENCIES')
  return {entry,allowed:executables(modules,programs)}
}

function executables(modules,programs,packed=false){
  return programs.map(p=>{
    const path=join(modules,p),meta=manifest(dirname(dirname(path)))
    check(meta.name==='@esbuild/darwin-arm64'&&/^\d+\.\d+\.\d+$/.test(meta.version)&&
      (!p.startsWith('.pnpm/')||p.startsWith('.pnpm/@esbuild+darwin-arm64@'+meta.version+'/')||
        packed&&packedBinary.test(p)),'DEPENDENCIES')
    return path
  })
}

// The OpenCard compiler is a private dependency of the SDK under pnpm.
// Resolve only named package directories in the copy. Never consult Node's
// ancestor search paths, the host installation, a shell shim or a script.
const faceVersions=['0.1.25','0.1.26','0.1.27']
const facePins={
  'runtime/build.mjs':'9251979b1c63a54d6d840dcaecacf78564afa3e0f528dedbee69cd8c7d3045ec',
  'runtime/resolver.cjs':'795f0cd2fd4d2034ada9e9dec66f4b0722e9fad195c02e95064a23090a9e20f8',
  'modules.json':'c32a1a4fb70f16c3f630dab5d5b55e44ef8d463ad8225e0a99c8397950921f03',
  'compiler/tarojs-plugin-inject/package.json':'0da4b99e40d3cb4cedadbf8054a8eccf96925e64afdd39aed50839327dcb29b5',
  'compiler/tarojs-plugin-inject/index.js':'a801ab6700bc7bff747dbf91f49f759ed186a79ec630ff70866ffaa5e2794e2e',
  'compiler/tarojs-plugin-inject/dist/index.js':'d19dc34b2dddaaff03950d281062a0e65bd29378bb0bd201e93b9f2848129e95',
  'compiler/tarojs-plugin-inject/dist/runtime.js':'f6ef344778a76e48b42d47311895606faa236f0e00dc8893c7209d820264b142',
  'compiler/tarojs-plugin-platform-tt/dist/components-react.js':'f15bfd1865ae55c2e8fd08accb412d1fe98b080d5a534a4afe5147de46c6326c'
}
function faceCompiler(modules,programs){
  const name='@open-dy/opencard-taro',sdkName='@open-dy/vibecoding-sdk-opencard'
  function installed(path){
    const dir=realpathSync(path)
    check(inside(dir,modules)&&lstatSync(dir).isDirectory(),'DEPENDENCIES','FACE_LAYOUT')
    return dir
  }
  let owner=modules,expected
  if(lookup(join(modules,sdkName))){
    const sdk=installed(join(modules,sdkName)),pkg=manifest(sdk)
    expected=pkg.dependencies?.[name]
    check(pkg.name===sdkName&&faceVersions.includes(expected),'DEPENDENCIES','FACE_LAYOUT')
    // Match the nearest package visible to this physical SDK, stopping
    // before the copied top-level node_modules would be left.
    for(let dir=sdk;inside(dir,modules);dir=dirname(dir)){
      const nested=join(dir,'node_modules')
      if(lookup(join(nested,name))){owner=nested;break}
    }
  }
  check(lookup(join(owner,name)),'DEPENDENCIES','FACE_MISSING')
  const cli=installed(join(owner,name)),pkg=manifest(cli)
  check(pkg.name===name&&faceVersions.includes(pkg.version)&&
    (!expected||pkg.version===expected)&&pkg.bin?.['opencard-taro']==='./runtime/build.mjs',
    'DEPENDENCIES','FACE_LAYOUT')
  for(const [part,hash] of Object.entries(facePins)){
    const file=join(cli,part),s=lookup(file)
    check(s?.isFile()&&s.size<=MB&&realpathSync(file)===file&&
      createHash('sha256').update(bytes(file,s)).digest('hex')===hash,'DEPENDENCIES','FACE_PIN')
  }
  return {entry:join(cli,'runtime/build.mjs'),allowed:executables(modules,programs,true)}
}

// TT only. The exact plugin hardcodes three generated module paths relative
// to its read-only __dirname. Relocate just those literals in the module's
// private CommonJS load, retaining the original filename and dependency
// resolution. Nothing is rewritten on disk and no fs API is intercepted.
function faceInjection(hash){
  const modules=process.getBuiltinModule('node:module')
  const fs=process.getBuiltinModule('node:fs')
  const {resolve}=process.getBuiltinModule('node:path')
  const fromCli=modules.createRequire(process.argv[1])
  const dist=resolve(process.argv[1],'../../compiler/tarojs-plugin-inject/dist')
  const entry=dist+'/index.js'
  const url=process.getBuiltinModule('node:url').pathToFileURL(entry).href
  const cache=process.cwd()+'/.maoe-h5/taro-inject'
  const fail=()=>{throw Error('MAOE_TARO_LAYOUT')}
  if(fromCli.cache[entry]||fs.realpathSync(entry)!==entry)fail()
  let source=fs.readFileSync(entry,'utf8')
  if(process.getBuiltinModule('node:crypto').createHash('sha256').update(source).digest('hex')!==hash)fail()
  for(const name of ['components','components-react','apis-list']){
    const literal="path__namespace.resolve(__dirname, '../dist/"+name+".js')"
    if(source.split(literal).length!==2)fail()
    source=source.replace(literal,()=>JSON.stringify(cache+'/'+name+'.js'))
  }
  // Absolute esbuild entry discovery walks hidden ancestors. Feed only the
  // just-generated React map via stdin. Its single TT re-export belongs
  // to the SDK, not the app's node_modules. Retain that import for the
  // SDK's own resolver in the final bundle instead of searching ancestors.
  const entryPoints='entryPoints: [filePath],'
  if(source.split(entryPoints).length!==2)fail()
  source=source.replace(entryPoints,'stdin: { contents: fs.readFileSync(filePath), '+
    'sourcefile: filePath, resolveDir: path__namespace.dirname(filePath), loader: "js" }, '+
    'external: ["@tarojs/plugin-platform-tt/dist/components-react"],')
  fs.mkdirSync(cache,{mode:0o700})
  let loaded=false
  const hook=modules.registerHooks({load(id,context,next){
    if(id!==url)return next(id,context)
    loaded=true
    return {shortCircuit:true,format:'commonjs',source}
  }})
  try{
    if(typeof fromCli(entry).default!=='function'||!loaded)fail()
  }finally{hook.deregister()}
  // Preserve the SDK's own runtime and its sibling shared library. Only the
  // two imports from that runtime and the explicit React target are synthetic
  // files, all produced by the real plugin (including its esbuild step).
  const root=process.cwd()+'/'
  const images=root+'maoe-tt-assets/'
  const bound=fs.existsSync(images)
  return {name:'maoe:tt-inject',enforce:'pre',resolveId(id,importer){
    // The relative request is only a digest input. Never join it to a
    // filesystem path and never search the host's source/asset directories.
    if(bound&&importer?.startsWith(root+'src/')&&id.startsWith('../')&&id.endsWith('.png')){
      const key=process.getBuiltinModule('node:crypto').createHash('sha256')
        .update(JSON.stringify([importer.slice(root.length),id])).digest('hex')
      const asset=images+key+'.png'
      if(fs.existsSync(asset))return asset
    }
    if(importer===dist+'/runtime.js'&&(id==='./components'||id==='./apis-list'))
      return cache+id.slice(1)+'.js'
    if(id==='@tarojs/plugin-inject/dist/components-react'||id===dist+'/components-react')
      return cache+'/components-react.js'
    return null
  }}
}

// Serialized into the pinned SDK only in the explicit probe profile.
// Keep the SDK's original container, selection, field filter and callback.
// No application selector, node, size or error is sent to the observer.
export function canvasProbe420(queue,attachHost){
  if(queue.length!==1)return
  const {selector,single,fields}=queue[0]
  if(single!==true||typeof selector!=='string'||!/^#[A-Za-z_][A-Za-z0-9_-]{0,127}$/.test(selector)||
    fields?.node!==true||fields.nodeCanvasType!==true||fields.rect!==true||fields.size!==true||
    fields.context||fields.scrollOffset||fields.id||fields.dataset||fields.properties?.length||
    fields.computedStyle?.length)return
  const emit=(phase,node,width,height)=>{
    try{globalThis.__maoeCanvasProbe?.(phase,node,width,height)}catch{}
  }
  emit('QUERY',0,0,0)
  return function observe(el,container,filter,cb){
    const deadline=performance.now()+1800
    let retries=0
    const dimension=n=>Number.isFinite(n)?n>0?1:2:0
    function check(){
      const host=el?.localName==='taro-canvas-core'&&el.isConnected
      const result=filter(fields,el,selector)
      const node=result?.node,win=el?.ownerDocument?.defaultView
      const real=!!win&&node instanceof win.HTMLCanvasElement
      const canvas=host&&real&&node.isConnected&&el.contains(node)&&
        /^(2d|webgl)$/i.test(result.nodeCanvasType)
      if(canvas)Object.assign(result,filter({size:true,rect:true},el,selector))
      const width=dimension(result?.width),height=dimension(result?.height)
      // A connected host can precede its type, child and layout. A selector
      // can also run before this host mounts. Do not search another scope,
      // rebind a removed host, replay a batch or wait on unrelated elements.
      const pending=!el||host&&(!result.nodeCanvasType||
        /^(2d|webgl)$/i.test(result.nodeCanvasType)&&(!canvas||width!==1||height!==1))
      if(pending&&retries++<90&&performance.now()<deadline){
        setTimeout(()=>{
          if(!el)el=container.querySelector(selector)
          check()
        },20)
        return
      }
      if(canvas)attachHost(node)
      emit('CALLBACK',real?1:2,width,height)
      cb([result])
    }
    check()
  }
}

// The OS also needs to allow the initial pinned Node exec. Refuse a
// secondary invocation via the normal JS child process APIs. The profile
// below remains the authority even for native addons or workers.
function guard(version,allowed,canvasProfile,probe,face=false,inject,injectHash){
  if(process.versions.node!==version)process.exit(125)
  const cp=process.getBuiltinModule('node:child_process')
  const fs=process.getBuiltinModule('node:fs')
  const markers=new Set()
  const mark=tag=>{
    if(markers.has(tag))return
    markers.add(tag)
    process.stderr.write('\nMAOE_LIMITED_'+tag+'\n')
  }
  for(const name of ['spawn','spawnSync','exec','execSync','execFile','execFileSync','fork']){
    const original=cp[name]
    cp[name]=function(command,...args){
      const deny=()=>Object.assign(new Error('MAOE_CHILD_DENIED_'+name),{code:'EACCES'})
      let path
      try{if(typeof command==='string'&&command.startsWith('/'))path=fs.realpathSync(command)}catch{}
      if(!allowed.includes(path)||['exec','execSync','fork'].includes(name)){
        mark(name)
        if(name==='spawnSync')return {status:null,error:deny()}
        throw deny()
      }
      return Reflect.apply(original,this,[command,...args])
    }
  }
  const modules=process.getBuiltinModule('node:module')
  modules.syncBuiltinESMExports()
  if(!process.getBuiltinModule('node:worker_threads').isMainThread)return

  // Explicit observation profile only. Taro 4.2.0 returns the node before
  // its own size/rect block. Run that block for the same DOM host as well.
  // Match exact framework bytes, never project sources or generated chunks.
  let rendered=false
  if(canvasProfile)process.on('exit',code=>{
    if(!code&&!rendered){process.stderr.write('MAOE_CANVAS_LAYOUT\n');process.exitCode=1}
  })
  function canvasPlugin(){
    // Only install absent methods on the actual canvas returned to a
    // combined node+geometry query. Do not fake a GPU, frame, bitmap,
    // network response, size or permission. CSP still governs image loads.
    function attachHost(canvas){
      const win=canvas.ownerDocument.defaultView
      if(!win||!(canvas instanceof win.HTMLCanvasElement))return
      for(const key of ['requestAnimationFrame','cancelAnimationFrame']){
        if(!(key in canvas)&&typeof win[key]==='function')
          Object.defineProperty(canvas,key,{value:win[key].bind(win),configurable:true,writable:true})
      }
      if(!('createImage' in canvas)&&typeof win.Image==='function')
        Object.defineProperty(canvas,'createImage',{value:()=>new win.Image(),configurable:true,writable:true})
    }
    const targets=new Map([
      ['api/wxml/selectorQuery.js','93e6f90cd245c7f4701654d5f3652a838b8226777116af3fad624576c1e60c51'],
      ['index.esm.js','af11d61a72522dc4e3542b7be7eff2e345fb3484413935ff7e2933d33e62528c']
    ])
    const matched=new Set()
    return {name:'maoe:taro-canvas-420',enforce:'pre',
      transform(source,id){
        if(!id.startsWith(project+'/node_modules/'))return
        const target=id.split('/node_modules/@tarojs/taro-h5/dist/')
        if(target.length!==2||!targets.has(target[1]))return
        const hash=process.getBuiltinModule('node:crypto').createHash('sha256').update(source).digest('hex')
        if(hash!==targets.get(target[1]))throw Error('MAOE_CANVAS_LAYOUT')
        const needle='res.node = canvas;'
        if(source.split(needle).length!==2)throw Error('MAOE_CANVAS_LAYOUT')
        matched.add(id)
        const signature='function queryBat(queue, cb) {'
        const single='result.push(filter(fields, el, selector));'
        const done='cb(result);'
        if(canvasProfile===3){
          if([signature,single,done].some(token=>source.split(token).length!==2))throw Error('MAOE_CANVAS_LAYOUT')
          const code=source.replace(signature,()=>signature+'const observeCanvas=('+
            probe.toString()+')(queue,'+attachHost.toString()+');')
            .replace(single,'if(observeCanvas)return observeCanvas(el,container,filter,cb);'+single)
            .replace(done,'if(!observeCanvas)'+done)
          return {code,map:null}
        }
        const host=canvasProfile===2?'('+attachHost.toString()+')(canvas);':''
        let code=source.replace(needle,()=>needle+
          'if(size||rect){Object.assign(res,filter({size,rect},dom,selector));'+host+'}')
        // A single canvas query can precede custom-element hydration. Wait
        // only for its real child, not for arbitrary selectors or a success
        // value. Never replay a mixed batch or call an app callback twice.
        if(canvasProfile===2){
          if([signature,single,done].some(token=>code.split(token).length!==2))throw Error('MAOE_CANVAS_LAYOUT')
          code=code.replace(signature,'function queryBat(queue, cb, deadline=performance.now()+1800) { let pending=false;')
            .replace(single,'if(queue.length===1 && fields.node && (fields.size||fields.rect) && '+
              'el?.localName==="taro-canvas-core" && el.isConnected && !el.querySelector("canvas"))pending=true;'+single)
            .replace(done,'if(pending && performance.now()<deadline){'+
              'setTimeout(()=>queryBat(queue,cb,deadline),20);return;}'+done)
        }
        return {code,map:null}
      },
      generateBundle(_,bundle){
        rendered=Object.values(bundle).some(chunk=>chunk.type==='chunk'&&
          [...matched].some(id=>chunk.modules[id]?.renderedLength>0))
        if(!rendered)throw Error('MAOE_CANVAS_LAYOUT')
      }}
  }

  // Resolve the CLI's own copies, including pnpm peers. Load these only in
  // the confined process, after the child policy is active. Never patch disk.
  const fromCli=modules.createRequire(process.argv[1])
  const project=process.cwd()
  function dependency(name,version){
    // The pinned TT resolver owns its bundled helper and service. Resolve
    // the same physical modules for the two existing sandbox hooks.
    const bundled=face&&['@tarojs/helper','@tarojs/service'].includes(name)
    const path=bundled?process.getBuiltinModule('node:path').resolve(
      process.argv[1],'../../compiler/tarojs-'+name.slice('@tarojs/'.length)+'/package.json'):
      fromCli.resolve(name+'/package.json')
    if(!path.startsWith(project+'/node_modules/'))throw Error('MAOE_TARO_LAYOUT')
    const pkg=fromCli(path)
    if(pkg.name!==name||!version.test(pkg.version))throw Error('MAOE_TARO_LAYOUT')
    return modules.createRequire(path)
  }
  // Doctor 0.0.13's JS wrapper replaces a false preference with true.
  // Use the real native validator's bundled schema. Do not use --no-check.
  const doctor=dependency('@tarojs/plugin-doctor',/^0\.0\.13$/)('./js-binding.js')
  const validate=doctor.validateConfig
  if(typeof validate!=='function')throw Error('MAOE_TARO_LAYOUT')
  doctor.validateConfig=async(config,url)=>{
    const result=await validate(config,url,false)
    if(result?.isValid!==true)throw Error('MAOE_TARO_CONFIG')
    return result
  }

  // esbuild resolves an absolute entry by walking ancestor directory
  // listings, which are deliberately hidden. For Taro's script configs
  // feed the exact file to esbuild's stdin API. Keep the helper's bundle,
  // aliases, transforms, source filename and relative import base intact.
  const helper=dependency('@tarojs/helper',/^4\.2\.\d+$/)('./dist/esbuild/index.js')
  const compile=helper.requireWithEsbuild
  if(typeof compile!=='function'||!helper.defaultEsbuildLoader)throw Error('MAOE_TARO_LAYOUT')
  const {dirname,extname}=process.getBuiltinModule('node:path')
  helper.requireWithEsbuild=function(id,options){
    if(typeof id!=='string'||!id.startsWith(project+'/')||
      !(face?/\.config(?:\.tt)?\.(?:ts|js|jsx)$/:/\.config(?:\.h5)?\.(?:ts|js|jsx)$/).test(id))
      return compile.call(this,id,options)
    const local=id.slice(project.length+1)
    const config=options?.customConfig??{}
    const loader=helper.defaultEsbuildLoader[extname(id)]
    if(!loader||local.split('/').some(n=>!n||n.startsWith('.')||n==='node_modules')||
      local.startsWith('dist/')||fs.realpathSync(id)!==id||!fs.lstatSync(id).isFile()||
      config.entryPoints!==undefined||config.stdin!==undefined||config.loader!==undefined)
      throw Error('MAOE_TARO_CONFIG')
    const stdin={contents:fs.readFileSync(id),sourcefile:id,resolveDir:dirname(id),loader}
    return compile.call(this,id,{...options,customConfig:{...config,entryPoints:[],stdin}})
  }

  // Taro creates the kernel output path *before* the platform runner
  // starts. Bind both stages to the same disposable dist. Do not change
  // initialConfig (Doctor checks it), shim fs, or grant an extra write.
  const {Kernel,Config}=dependency('@tarojs/service',/^4\.2\.\d+$/)('./dist/index.js')
  const templates=face&&inject(injectHash)
  const init=Kernel?.prototype?.initPaths,named=Config?.prototype?.getConfigWithNamed
  if(typeof init!=='function'||typeof named!=='function')throw Error('MAOE_TARO_LAYOUT')
  function output(value){
    if(typeof value!=='string')throw Error('MAOE_TARO_OUTPUT')
    const path=value.startsWith(project+'/')?value.slice(project.length+1):value
    const parts=path.replace(/^\.\//,'').replace(/\/$/,'').split('/')
    if(parts.some(p=>!p||p.startsWith('.')||p==='node_modules'||/[:\\\0-\x1f]/.test(p))||
      (parts[0]!=='dist'&&fs.existsSync(project+'/'+parts[0])))throw Error('MAOE_TARO_OUTPUT')
    return 'dist'
  }
  Kernel.prototype.initPaths=function(...args){
    const result=init.apply(this,args)
    if(this.config.isInitSuccess)this.paths.outputPath=project+'/'+output(this.initialConfig.outputRoot)
    return result
  }
  // Taro's React preset passes bare Babel plugin names to Vite. In a
  // non-hoisted pnpm tree only babel-preset-taro owns the two dependencies.
  // Bind that pair via Vite's reactBabel hook, never via a global resolver
  // or filesystem alias. Preserve missing direct deps as genuine failures.
  function reactPreset(){
    const names=['@babel/plugin-proposal-decorators','@babel/plugin-transform-class-properties']
    const base=project+'/node_modules/'
    const preset=base+'babel-preset-taro/package.json'
    if(!fs.existsSync(preset))return
    const json=file=>JSON.parse(fs.readFileSync(file,'utf8'))
    const pkg=json(project+'/package.json')
    const missing=names.filter(name=>!fs.existsSync(base+name)&&
      !['dependencies','devDependencies','optionalDependencies','peerDependencies']
        .some(group=>Object.hasOwn(pkg[group]??{},name)))
    if(!missing.length)return
    const file=fs.realpathSync(preset),meta=json(file)
    if(!file.startsWith(base)||meta.name!=='babel-preset-taro'||!/^4\.2\.\d+$/.test(meta.version))return
    const fromPreset=modules.createRequire(file)
    const locations=new Map()
    for(const name of missing){
      if(meta.dependencies?.[name]!=='^7.24.1')continue
      try{
        const manifest=fromPreset.resolve(name+'/package.json'),entry=fromPreset.resolve(name)
        if(!manifest.startsWith(base)||!manifest.endsWith('/node_modules/'+name+'/package.json')||
          !entry.startsWith(dirname(manifest)+'/'))continue
        const dep=json(manifest)
        const v=/^7\.(\d+)\.(\d+)$/.exec(dep.version)
        if(dep.name===name&&v&&(+v[1]>24||(+v[1]===24&&+v[2]>=1)))locations.set(name,entry)
      }catch(error){if(error.code!=='MODULE_NOT_FOUND')throw error}
    }
    if(!locations.size)return
    return {name:'maoe:taro-react-preset',api:{reactBabel(options){
      const list=options.plugins
      if(!Array.isArray(list)||!names.every((name,i)=>Array.isArray(list[i])&&list[i][0]===name)||
        list[0][1]?.legacy!==true||list[1][1]?.loose!==true)return
      options.plugins=list.map((item,i)=>i<2&&locations.has(item[0])?
        [locations.get(item[0]),...item.slice(1)]:item)
    }}}
  }
  Config.prototype.getConfigWithNamed=function(...args){
    const config=named.apply(this,args)
    if(face?!['mini','tt'].includes(args[0]):args[0]!=='h5')return config
    const bound={...config,outputRoot:output(config.outputRoot)}
    if(config.output?.path)bound.output={...config.output,path:project+'/'+output(config.output.path)}
    const compiler=config.compiler==='vite'?{type:'vite'}:config.compiler
    if(face){
      if(compiler?.type==='vite')bound.compiler={...compiler,vitePlugins:[templates,...(compiler.vitePlugins??[])]}
      return bound
    }
    if(compiler?.type==='vite'&&config.framework==='react'){
      const bridge=reactPreset()
      const plugins=[bridge,canvasProfile&&canvasPlugin()].filter(Boolean)
      if(plugins.length)bound.compiler={...compiler,vitePlugins:[...(compiler.vitePlugins??[]),...plugins]}
    }
    return bound
  }
}

// Compiler output is private, can contain source and may be forged by a
// plugin. These hints are never trusted as admission or commands.
function denial(text){
  return /Error:\s*(?:EACCES|EROFS|EPERM|operation not permitted|permission denied)[^\r\n]{0,4096}/i.exec(text)??
    /(?:EACCES|EROFS|EPERM|operation not permitted|permission denied)[^\r\n]{0,4096}/i.exec(text)
}
function deniedOperation(text,root){
  const line=denial(text)?.[0]
  if(!line)return
  const operation=/\b(scandir|readlink|lstat|stat|realpath|access|open|read|mkdir|rmdir|symlink|chmod|rename|copyfile|unlink|write|connect|listen|bind|spawn|kill|uv_interface_addresses)\b/i.exec(line)?.[1]
  if(!operation)return 'ACCESS'
  const kind=operation.toUpperCase()
  if(!line.includes('/'))return 'ACCESS_'+kind
  const path=line.slice(line.indexOf('/')).split(/['"\r\n]/)[0]
  const area=path===root?'WORK':path===dirname(root)?'PARENT':
    /^\/\.(?:cache|swc|taro|vite|temp)(?:\/|$)/.test(path.slice(root.length))&&path.startsWith(root+'/')?'PROJECT_CACHE':
    path.startsWith(root+'/node_modules/')?'MODULES':path.startsWith(root+'/.maoe-h5')?'CACHE':
    path===root+'/dist'||path.startsWith(root+'/dist/')?'OUTPUT':path.startsWith(root+'/config/')?'CONFIG':
    path.startsWith(root+'/')?'PROJECT':path.startsWith('/dev/')?'DEVICE':
    path==='/'?'ROOT':path.startsWith('/usr/')||path.startsWith('/System/')?'SYSTEM':'OUTSIDE'
  return 'ACCESS_'+kind+'_'+area
}
// Associate the denied open with only its own contiguous stack. An open
// without an explicit read/write frame gives no evidence of its flags.
// All fields are fixed hints, never paths to probe, rewrite or unblock.
function moduleOpenReport(text,root){
  const match=denial(text)
  const report={operation:'OPEN',area:'DEPENDENCY',mode:'UNKNOWN',layout:'UNKNOWN',
    target:'UNKNOWN',type:'UNKNOWN',caller:'UNKNOWN'}
  if(!match)return report
  const file=/\bopen[ \t]+(['"])([^'"\\\0-\x1f]+)\1/i.exec(match[0])?.[2]
  if(!file||!file.startsWith(root+'/node_modules/')||resolve(file)!==file)return report
  const rel=file.slice(root.length+'/node_modules/'.length)
  report.layout=/^\.pnpm\/[^/]*@file\+\.\.\+tarballs\+/.test(rel)?'PNPM_FILE':
    rel.startsWith('.pnpm/')?'PNPM':'DIRECT'
  function owner(path){
    const pkg=path.slice(path.lastIndexOf('/node_modules/')+'/node_modules/'.length)
      .replace(/^@open-dy\/opencard-taro\/compiler\/tarojs-/,'@tarojs/')
    return /^@tarojs\/plugin-inject\//.test(pkg)?'TARO_INJECT':
      /^@tarojs\/plugin-framework-react\//.test(pkg)?'TARO_REACT':
      /^@tarojs\/vite-runner\//.test(pkg)?'TARO_VITE':
      /^@tarojs\/helper\//.test(pkg)?'TARO_HELPER':
      /^@tarojs\/plugin-doctor\//.test(pkg)?'DOCTOR':/^@tarojs\//.test(pkg)?'TARO':
      /^@open-dy\/opencard-taro\//.test(pkg)?'COMPILER':/^@open-dy\//.test(pkg)?'SDK':
      /^react\//.test(pkg)?'REACT':/^react-dom\//.test(pkg)?'REACT_DOM':
      /^(?:esbuild|@esbuild)\//.test(pkg)?'ESBUILD':/^vite\//.test(pkg)?'VITE':
      /^@babel\//.test(pkg)?'BABEL':/^\.(cache|vite|vite-temp)\//.test(pkg)?'CACHE':'OTHER'
  }
  report.target=owner(file)
  report.type=report.target==='TARO_INJECT'&&file.endsWith('/dist/components.js')?'INJECT_COMPONENTS':
    report.target==='TARO_INJECT'&&file.endsWith('/dist/components-react.js')?'INJECT_REACT':
    report.target==='TARO_INJECT'&&file.endsWith('/dist/apis-list.js')?'INJECT_APIS':
    file.endsWith('/package.json')?'MANIFEST':file.endsWith('/bin/esbuild')?'BINARY':
    /\.json$/i.test(file)?'JSON':/\.[cm]?[jt]sx?$/i.test(file)?'SCRIPT':
    /\.(?:css|scss|sass|less|ttss)$/i.test(file)?'STYLE':
    /\.(?:tmp|log|lock)$/i.test(file)?'TEMP':'OTHER'
  const start=match.index+match[0].length
  for(const frame of text.slice(start,start+8192).split(/\r?\n/,17).slice(1)){
    if(!/^[ \t]+at /.test(frame))break
    if(report.mode==='UNKNOWN'){
      const method=/^\s+at (?:async )?(?:\w+\.)*(readFile|writeFile|appendFile|writeJson|outputFile)(?:Sync)?\b/.exec(frame)?.[1]
      if(method)report.mode=method==='readFile'?'READ':'WRITE'
    }
    if(report.caller==='UNKNOWN'&&frame.includes(root+'/node_modules/')){
      const caller=owner(frame)
      if(caller!=='OTHER')report.caller=caller
    }
  }
  return report
}
function diagnostic(text,root){
  const access=deniedOperation(text,root)
  const hints=[
    ['CANVAS_LAYOUT',/MAOE_CANVAS_LAYOUT/],
    ['TARO_LAYOUT',/MAOE_TARO_LAYOUT/],
    ['OUTPUT_SCOPE',/MAOE_TARO_OUTPUT/],
    ['CONFIG',/MAOE_TARO_CONFIG/],
    ['SYSTEM_CONFIG',/system-configuration-[\d.]+\/src\/dynamic_store\.rs/],
    ['CHILD_PROCESS',/MAOE_CHILD_DENIED_/],
    ['NATIVE_BINARY',/ERR_DLOPEN_FAILED|not a valid Mach-O|incompatible architecture|native binding/i],
    ['PROCESS',/spawn[^\n]{0,420}(?:EPERM|EACCES|ENOENT)|(?:failed to start|cannot start) (?:service|worker)/i],
    [access,/EACCES|EROFS|EPERM|operation not permitted|permission denied/i],
    ['NETWORK',/EAI_AGAIN|ENOTFOUND|ECONN|network access/i],
    ['MISSING_MODULE',/MODULE_NOT_FOUND|Cannot find (?:module|package)|Can't resolve|failed to resolve import|Could not resolve/i],
    ['CONFIG',/failed to load config|config not found|找不到配置|配置文件[^\n]{0,150}错误|config is not a function/i],
    ['MISSING_FILE',/ENOENT|not a directory|no such file/i],
    ['ESM',/ERR_REQUIRE_ESM|ERR_PACKAGE_PATH_NOT_EXPORTED|Cannot use import statement|require is not defined|ERR_UNKNOWN_FILE_EXTENSION/i],
    ['MEMORY',/out of memory|heap limit/i],
    ['STYLES',/CssSyntaxError|SassError|less error/i],
    ['SYNTAX',/SyntaxError|Unexpected token|Parse error/i],
    ['RUNTIME',/ReferenceError|TypeError|RangeError|UnhandledPromiseRejection/i],
    ['COMPILE',/failed to compile|build failed|编译失败|编译错误/i]
  ]
  return hints.find(([,test])=>test.test(text))?.[0]
}

// Diagnostic text may be forged. Never use reported strings to probe files,
// select a package or perform a retry. Only fixed categories leave this module.
function resolutionReport(text){
  const match=/(?:Cannot find (?:module|package)|Can't resolve|failed to resolve import|Could not resolve|failed to resolve)\s{1,12}['"]([^'"\r\n]{1,1024})['"]/i.exec(text)
  const spec=match?.[1]??''
  const request=!spec?'UNKNOWN':/^\.{1,2}\//.test(spec)?'RELATIVE':
    spec.startsWith('/')?'ABSOLUTE':/^(@\/|~|#)/.test(spec)?'ALIAS':'BARE'
  const tool=new Map([
    ['@babel/plugin-proposal-decorators','BABEL_DECORATORS'],
    ['@babel/plugin-transform-class-properties','BABEL_PROPERTIES'],
    ['@babel/plugin-transform-runtime','BABEL_RUNTIME'],
    ['@babel/preset-react','BABEL_REACT'],['babel-preset-taro','BABEL_TARO'],
    ['@tarojs/plugin-doctor','DOCTOR'],['@tarojs/plugin-framework-react','FRAMEWORK'],
    ['@tarojs/plugin-platform-h5','PLATFORM'],['@tarojs/vite-runner','VITE_RUNNER'],
    ['@tarojs/components','COMPONENTS'],['@tarojs/taro','TARO'],
    ['@tarojs/helper','HELPER'],['@tarojs/service','SERVICE'],
    ['@swc/core','SWC'],['react','REACT'],['react-dom','REACT_DOM'],
    ['react/jsx-runtime','JSX_RUNTIME'],['vite','VITE'],['esbuild','ESBUILD'],
  ]).get(spec)??(/\/style-inject\/dist\/style-inject\.es\.js$/.test(spec)?'STYLE_INJECT':
    spec.startsWith('@babel/')?'BABEL_OTHER':spec.startsWith('@tarojs/')?'TARO_OTHER':
    spec.startsWith('@swc/')?'SWC_OTHER':'OTHER')
  const context=text.slice(Math.max(0,(match?.index??0)-240),(match?.index??0)+4096)
  const resolver=/babel-virtual-resolve-base|vite:react-babel|@babel\/core\//.test(context)?'BABEL':
    /esbuild\/lib|✘ \[ERROR\]|Build failed with \d+ error/.test(context)?'ESBUILD':
    /RollupError|UNRESOLVED_IMPORT|rollup\/dist/.test(context)?'ROLLUP':
    /vite:|vite\/dist/.test(context)?'VITE':/Require stack|MODULE_NOT_FOUND|node:internal/.test(context)?'NODE':'UNKNOWN'
  const area=/\bapp\.config(?:\.h5)?\.[jt]s\b/.test(context)?'APP_CONFIG':
    /\.config(?:\.h5)?\.[jt]sx?\b/.test(context)?'SCRIPT_CONFIG':
    /\/config\/(?:index|dev|prod)\.ts\b/.test(context)?'BUILD_CONFIG':
    /src\/index\.html/.test(context)?'HTML':/\/src\//.test(context)?'SOURCE':
    /node_modules\//.test(context)?'DEPENDENCY':'UNKNOWN'
  const type=/\.(?:scss|less|sass|css)(?:[?#]|$)/i.test(spec)?'STYLE':
    /\.(?:png|jpe?g|webp|svg|gif|woff2?|mp[34]|wav|glb)(?:[?#]|$)/i.test(spec)?'ASSET':
    /\.json$/i.test(spec)?'JSON':/\.[cm]?[jt]sx?$/i.test(spec)?'SCRIPT':'OTHER'
  return {resolver,request,tool,area,type}
}

// An error string is untrusted. Inspect one bounded diagnostic in memory,
// never stat a reported path and never echo a path, extension or excerpt.
function missingFileReport(text,root){
  const index=text.search(/\bENOENT\b|not a directory|no such file/i)
  const block=text.slice(Math.max(index,0),Math.max(index,0)+8192)
  const match=/\b(open|stat|lstat|scandir|readlink|realpath|access|copyfile|rename|mkdir|unlink)[ \t]+['"]([^'"\r\n]{1,2048})['"]/i.exec(block)
  const operation=match?match[1].toUpperCase():'UNKNOWN'
  const path=match?.[2]??''
  if(!path)return {operation,area:'UNKNOWN',type:'UNKNOWN'}
  const full=resolve(root,path)
  if(!inside(full,root))return {operation,area:'OUTSIDE',type:'UNKNOWN'}
  const local=full.slice(root.length+1)
  const area=local.startsWith('node_modules/')?'DEPENDENCY':
    local.startsWith('dist/')?'OUTPUT':local.startsWith('.maoe-h5/')?'CACHE':
    /^(?:config\/card-routing\.json$|feed\/feed-card\.json$|(?:deploy|vefaas|server|closed-domain-server)\/)/.test(local)?'DEPLOYMENT':
    /^(?:package\.json|(?:pnpm-lock\.yaml|package-lock\.json|yarn\.lock))$/.test(local)?'MANIFEST':
    /^(?:index\.html|src\/index\.html)$/.test(local)?'HTML':
    /^(?:config\/|tsconfig\.json|babel\.config\.)/.test(local)?'BUILD_CONFIG':
    /^(?:src\/)?app\.config(?:\.h5|\.tt)?\.[jt]s$/.test(local)?'APP_CONFIG':
    /(?:^|\/)(?:assets|images|static|public|fonts)\//.test(local)?'ASSET':
    local.startsWith('src/')?'SOURCE':'PROJECT'
  const type=/\.html?$/i.test(local)?'HTML':/\.json$/i.test(local)?'JSON':
    /\.(?:scss|sass|less|css|ttss)$/i.test(local)?'STYLE':/\.[cm]?[jt]sx?$/i.test(local)?'SCRIPT':
    /\.(?:png|jpe?g|webp|avif|svg|gif|woff2?|ttf|mp[34]|wav|glb|gltf|bin)$/i.test(local)?'ASSET':'OTHER'
  return {operation,area,type}
}

// These are observations, not an assertion that the compiler finished.
// An output written before a deadline must never be exported as a build.
function timeoutReport(root,text){
  let output='UNKNOWN'
  try{
    const path=join(root,'dist')
    const dir=directory(path)
    const entries=readdirSync(path)
    output=entries.length?'PARTIAL':'EMPTY'
    for(const candidate of [path,join(path,'h5')]){
      if(!lookup(candidate)?.isDirectory()||realpathSync(candidate)!==candidate)continue
      if(lookup(join(candidate,'index.html'))?.isFile())output='INDEX'
    }
    if(!same(dir,directory(path)))output='UNKNOWN'
  }catch{output='UNKNOWN'}
  const denied=['exec','execSync','fork','spawn','spawnSync','execFile','execFileSync']
    .filter(k=>text.includes('MAOE_LIMITED_'+k+'\n'))
  const activity=/compiled successfully|编译成功|编译完成|built in \d/i.test(text)?'FINISH_SIGNAL':
    /webpack|compiling|编译中|开始编译|vite v\d|transforming|building for/i.test(text)?'COMPILER':
    text.trim()?'STARTUP':'SILENT'
  return {output,activity,denied}
}

// Nothing from the user's environment is inherited. Only fixed executables
// may run. The os sandbox, not the behavior of a plugin, confines all children.
function run(root,{entry,allowed},signal,h5Profile,routing){
  const cache=join(root,'.maoe-h5')
  const params={PROGRAM:NODE,WORK:root,DIST:join(root,'dist'),CACHE:cache}
  // Package discovery probes ancestor metadata. Keep the denial in the
  // kernel but present forbidden metadata as absent to the resolver. No
  // additional directories, reads, writes or subprocesses are authorized.
  // Use the same operation class as the allowlist. A more specific
  // unconditional metadata deny would also hide the approved compiler.
  const hidden=PROFILE.replace('(deny default)','(deny default)\n(deny file-read* (with errno ENOENT))')
  check(hidden!==PROFILE,'SANDBOX')
  let profile=hidden+'\n(deny network*)\n(allow file-write* (subpath (param "DIST")) (subpath (param "CACHE")))\n'
  for(const [i,name] of [...caches].entries()){
    params['TEMP'+i]=join(root,'node_modules',name)
    profile+='(allow file-write* (subpath (param "TEMP'+i+'")))\n'
  }
  if(allowed.length)profile+='(allow process-fork)\n'
  for(const [i,path] of allowed.entries()){
    params['TOOL'+i]=path
    profile+='(allow process-exec (literal (param "TOOL'+i+'")))\n'
  }
  const args=Object.entries(params).flatMap(([k,v])=>['-D',k+'='+v])
  const mode=h5Profile==='taro-canvas-probe-420'?3:h5Profile==='taro-canvas-host-420'?2:h5Profile==='taro-canvas-420'?1:0
  const preload='('+guard.toString()+')('+JSON.stringify(pinned)+','+JSON.stringify(allowed)+','+mode+
    (routing?',undefined,true,'+faceInjection.toString()+','+JSON.stringify(facePins['compiler/tarojs-plugin-inject/dist/index.js']):
      mode===3?','+canvasProbe420.toString():'')+')'
  args.push('-p',profile,NODE,'--disable-sigusr1','--no-global-search-paths','--max-old-space-size=1536',
    '--import=data:text/javascript;base64,'+Buffer.from(preload).toString('base64'),
    entry,'build','--type',routing?'tt':'h5')
  const env={HOME:cache,TMPDIR:cache,PATH:'',LANG:'en_US.UTF-8',CI:'1',NO_UPDATE_NOTIFIER:'1',
    npm_config_offline:'true',NODE_ENV:'production',TARO_ENV:routing?'tt':'h5',NODE_DISABLE_COMPILE_CACHE:'1',
    XDG_CACHE_HOME:cache,BROWSERSLIST_IGNORE_OLD_DATA:'1'}
  if(routing){
    env.VIBECODING_CARD_TYPE=routing.cardType
    env.IS_CARD_CLOSED_DOMAIN=String(routing.serviceDomain==='closed')
  }
  abort(signal)
  return new Promise(resolve=>{
    const child=spawn(SANDBOX,args,{cwd:root,env,detached:true,shell:false,stdio:['ignore','pipe','pipe']})
    let failure,total=0
    const fragments=[]
    const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL')}catch{}}
    const stop=code=>{failure??=code;kill()}
    const cancel=()=>stop('CANCELLED')
    const timer=setTimeout(()=>stop('TIMEOUT'),180000)
    signal?.addEventListener('abort',cancel,{once:true})
    for(const stream of [child.stdout,child.stderr])stream.on('data',chunk=>{
      if((total+=chunk.length)>4*MB)stop('LIMIT')
      else fragments.push(chunk)
    })
    child.once('error',()=>stop('SANDBOX'))
    child.once('exit',kill)
    child.once('close',code=>{
      clearTimeout(timer)
      signal?.removeEventListener('abort',cancel)
      const failed=failure==='TIMEOUT'||(!failure&&code!==0)
      const text=failed?Buffer.concat(fragments).toString('utf8').replace(/\x1b\[[0-9;]*m/g,''):''
      const reason=failed?diagnostic(text,root)??(failure==='TIMEOUT'?'DEADLINE':
        code===null?'SIGNAL':total?'UNCLASSIFIED':'EMPTY'):undefined
      const dependency=['MISSING_MODULE','TARO_LAYOUT'].includes(reason)
      const status=failure??(code===0?'OK':code===125?'SANDBOX':dependency?'DEPENDENCIES':'BUILD')
      const progress=failure==='TIMEOUT'?timeoutReport(root,text):
        reason==='MISSING_MODULE'?resolutionReport(text):
        reason==='ACCESS_OPEN_MODULES'?moduleOpenReport(text,root):
        reason==='MISSING_FILE'?missingFileReport(text,root):undefined
      resolve({code:status,reason,progress})
    })
  })
}

// Candidate and compiled output must be plain, bounded trees. Do not
// certify rendering or a device interaction from a successful build.
function plain(dir,output=false){
  let count=0,total=0
  function visit(folder,depth){
    check(depth<48,'LIMIT')
    directory(folder)
    for(const name of readdirSync(folder)){
      check(++count<=40000,'LIMIT')
      check(!name.startsWith('.')&&!/^node_modules$/i.test(name)&&
        (output||depth!==0||!/^dist$/i.test(name))&&!/[\\\0-\x1f]/.test(name))
      const path=join(folder,name),s=lstatSync(path)
      if(s.isDirectory())visit(path,depth+1)
      else{
        check(s.isFile()&&s.nlink===1&&owned(s))
        check(s.size<=128*MB&&(total+=s.size)<=768*MB,'LIMIT')
      }
    }
  }
  visit(dir,0)
}
function outputPath(dist){
  plain(dist,true)
  const matches=[dist,join(dist,'h5')].filter(dir=>lookup(join(dir,'index.html'))?.isFile())
  check(matches.length===1,'OUTPUT')
  const path=matches[0],index=join(path,'index.html')
  check(lstatSync(index).size<=4*MB,'OUTPUT')
  const html=readFileSync(index,'utf8')
  const scripts=[...html.matchAll(/<script\b[^>]*?\bsrc\s*=\s*["']([^"']+)["']/gi)]
  check(scripts.length>0&&scripts.every(([,src])=>{
    const local=src.split(/[?#]/)[0].replace(/^\/(?!\/)/,'')
    if(!local||isAbsolute(local)||/[:\\%]/.test(local))return false
    const file=resolve(path,local),s=inside(file,path)&&lookup(file)
    return s&&s.isFile()&&s.size>0&&/\.[cm]?js$/i.test(file)
  }),'OUTPUT')
  return path
}

// The OpenCard TT emitter normalizes its inputs to app.json.cards. It may
// omit the bootstrap JS and pages without styles do not need a .ttss file.
// Check every declared page, never infer it from HTML or an old dist.
function faceOutput(dist){
  plain(dist,true)
  function read(rel){
    const file=join(dist,rel),s=lookup(file)
    check(inside(file,dist)&&s?.isFile()&&s.size>0&&s.size<=32*MB&&realpathSync(file)===file,'OUTPUT')
    const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes(file,s))
    check(text.trim().length>0,'OUTPUT')
    return text
  }
  function config(rel){
    const obj=JSON.parse(read(rel))
    check(obj&&Object.getPrototypeOf(obj)===Object.prototype,'OUTPUT')
    return obj
  }
  const {cards,compileType}=config('app.json')
  check((compileType===undefined||compileType==='card')&&Array.isArray(cards)&&
    cards.length>0&&cards.length<=256,'OUTPUT')
  const seen=new Set()
  for(const card of cards){
    check(typeof card==='string'&&card.length<=260&&
      card.split('/').every(s=>/^[\p{L}\p{N}_-][\p{L}\p{N}_.-]*$/u.test(s)),'OUTPUT')
    const key=card.normalize('NFKC').toLowerCase()
    check(!seen.has(key),'OUTPUT')
    seen.add(key)
    read(card+'.js')
    config(card+'.json')
    check(/<[A-Za-z][^<>]*>/.test(read(card+'.ttml')),'OUTPUT')
  }
  return dist
}

export function buildH5({source,root,signal,h5Profile}={}){
  return buildTarget({source,root,signal,h5Profile},false)
}
export function buildFace(input={}){
  return buildTarget(input,true)
}
async function buildTarget(input,face){
  let dependencies=null,stage='SANDBOX',progress
  try{
    const {source,root,signal,h5Profile}=input
    abort(signal)
    runtime()
    stage='SCOPE'
    let routing
    if(face){
      check(Object.getPrototypeOf(input)===Object.prototype&&
        Object.keys(input).every(k=>['source','root','signal','routing'].includes(k)))
      const r=input.routing
      check(r&&Object.getPrototypeOf(r)===Object.prototype&&
        Object.keys(r).sort().join(',')==='cardType,serviceDomain'&&
        ['interest','post'].includes(r.cardType)&&['none','open','closed'].includes(r.serviceDomain))
      routing={cardType:r.cardType,serviceDomain:r.serviceDomain}
    }
    check(h5Profile===undefined||h5Profile==='taro-canvas-420'||h5Profile==='taro-canvas-host-420'||
      h5Profile==='taro-canvas-probe-420')
    const s=directory(root)
    directory(source)
    check((s.mode&0o777)===0o700&&inside(root,realpathSync(tmpdir()))&&root!==source&&
      !inside(root,source)&&!inside(source,root))
    plain(root)
    check(lookup(join(root,'package.json'))?.isFile(),'DEPENDENCIES')
    const modules=join(root,'node_modules'),original=join(source,'node_modules'),dist=join(root,'dist')
    make(join(root,'.maoe-h5'))
    stage='DEPENDENCIES'
    const id=directory(original)
    make(modules)
    const first=await snapshot(original,modules,signal,face)
    dependencies=first.digest
    const cli=face?faceCompiler(modules,first.programs):compiler(modules,first.programs)
    for(const name of caches)make(join(modules,name))
    make(dist)
    stage='BUILD'
    const result=await run(root,cli,signal,h5Profile,routing)
    const {code,reason}=result
    progress=result.progress
    abort(signal)
    stage='CHANGED'
    check(same(id,directory(original))&&(await snapshot(original,null,signal,face)).digest===dependencies,'CHANGED')
    abort(signal)
    stage='BUILD'
    check(code==='OK',code,reason)
    stage='OUTPUT'
    if(face)return {ok:true,code,stage,dependencies,dist:faceOutput(dist)}
    return {ok:true,code,dist:outputPath(dist),dependencies,h5Profile}
  }catch(e){
    return {ok:false,code:e instanceof Blocked?e.message:stage,stage,
      reason:e instanceof Blocked?e.reason:undefined,progress,dist:null,dependencies}
  }
}
