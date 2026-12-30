// Offline inspection of a signed-off MAOE download. Copy its exact bytes
// to a new private staging folder so Blender never opens unverified paths.
import {createHash} from 'node:crypto'
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {lstat,mkdtemp,readFile,rm,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {labEntry} from '../web/lab-entry.mjs'
import {homedir} from 'node:os'
import {validateGlb} from '../web/ark-seed3d.mjs'

const base=join(homedir(),'.maoe-independent','records','spatial')
const digest=b=>createHash('sha256').update(b).digest('hex')
const check=v=>{if(!v)throw Error('UNVERIFIED')}
const inspect=String.raw`import bpy,json,math,sys
bpy.ops.wm.read_factory_settings(use_empty=True)
if bpy.ops.import_scene.gltf(filepath=sys.argv[-1])!={'FINISHED'}:raise ValueError()
m=list(bpy.data.meshes)
if not m or not all(len(x.polygons)>0 for x in m):raise ValueError()
if not all(math.isfinite(v) for x in m for pt in x.vertices for v in pt.co):raise ValueError()
print("MAOE_MODEL "+json.dumps(dict(meshes=len(m),vertices=sum(len(x.vertices) for x in m),
 faces=sum(len(x.polygons) for x in m),materials=len(bpy.data.materials),images=len(bpy.data.images))))`
async function checkOrder(name) {
  check(typeof name==='string'&&/^[a-z0-9_-]+(?:\/[a-z0-9_-]+)?$/i.test(name))
  const dir=resolve(base,name)
  let root=base
  for(const part of name.split('/')){
    root=join(root,part)
    const s=await lstat(root)
    check(s.isDirectory()&&s.uid===process.getuid()&&!(s.mode&0o077))
  }
  const read=async (file,limit)=>{
    const path=join(dir,file),s=await lstat(path)
    check(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size<=limit)
    return readFile(path)
  }
  const order=JSON.parse(await read('asset.json',8192))
  check(order.state==='downloaded'&&order.offer.model==='doubao-seed3d-2-0-260328')
  const bytes=await read('object.glb',96*1024*1024)
  check(order.sha256===digest(bytes)&&order.hash===digest(await read('reference.png',30*1024*1024)))
  validateGlb(bytes)
  const scratch=await mkdtemp(join(tmpdir(),'maoe-glb-'))
  try{
    const path=join(scratch,'checked.glb')
    await writeFile(path,bytes,{mode:0o600,flag:'wx'})
    const {stdout}=await promisify(execFile)('/Applications/Blender.app/Contents/MacOS/Blender',[
      '--background','--factory-startup','--disable-autoexec','--offline-mode','--python-exit-code','1',
      '--python-expr',inspect,'--',path],{cwd:scratch,env:{HOME:scratch,PATH:'/usr/bin:/bin'},
      timeout:90000,maxBuffer:2*1024*1024,killSignal:'SIGKILL'})
    const stats=JSON.parse(stdout.split('\n').find(x=>x.startsWith('MAOE_MODEL ')).slice(11))
    console.log(JSON.stringify({...stats,bytes:bytes.length,model:order.offer.model,usage:order.tokens}))
  }finally{await rm(scratch,{recursive:true,force:true})}
}
try{
  await labEntry(import.meta.url,'replay')
  await checkOrder(process.argv[2])
}catch{console.error('MODEL_CHECK_FAILED');process.exitCode=1}
