// Pure projection of already pinned bytes. Never search upward for routing,
// configuration, packages or a more convenient toolchain in the host project.
import {join,posix} from 'node:path'
import {constants} from 'node:fs'
import {lstat,open,readdir,realpath} from 'node:fs/promises'
import {createHash} from 'node:crypto'
import {safe} from '../../web/doc-index.mjs'

const check=(ok,code='FACE_OUTPUT')=>{if(!ok)throw Object.assign(Error(code),{code})}
const sha=b=>createHash('sha256').update(b).digest('hex')

// A TT page may statically import a PNG from this same registered
// project's assets. Never give the compiler access to the parent tree.
// Each private copy is addressed by its exact (importer, specifier) edge.
async function pinnedImages(files,candidate,proof,previous){
  const known=new Map(proof?.files?.map(row=>[row.path,row.hash]))
  const signature=Buffer.from('89504e470d0a1a0a','hex')
  let count=0,total=0
  for(const [name,bytes] of files){
    if(!/^src\/.+\.[jt]sx?$/.test(name)||name.endsWith('.d.ts')||
      !bytes.includes('../')||!bytes.includes('.png'))continue
    const source='opencard/'+name
    const {default:ts}=await import('../../web/node_modules/typescript/lib/typescript.js')
    const tree=ts.createSourceFile(name,new TextDecoder('utf8',{fatal:true}).decode(bytes),
      ts.ScriptTarget.Latest,false)
    check(!tree.parseDiagnostics.length,'FACE_INPUTS')
    for(const node of tree.statements){
      if(!ts.isImportDeclaration(node)||node.importClause?.isTypeOnly||!node.importClause?.name||
        node.importClause.namedBindings||node.attributes||!ts.isStringLiteral(node.moduleSpecifier))continue
      const ref=node.moduleSpecifier.text
      if(!/^(?:\.\.\/)+(?:src\/assets|upload-assets)\/.+\.png$/.test(ref))continue
      const dir=posix.dirname(source),target=posix.join(dir,ref)
      if(!/^(?:src\/assets|upload-assets)\//.test(target))continue
      const image=candidate.files.get(target)
      const key='maoe-tt-assets/'+sha(JSON.stringify([name,ref]))+'.png'
      check(node.moduleSpecifier.getText(tree).slice(1,-1)===ref&&posix.relative(dir,target)===ref&&
        target.split('/').every(s=>safe(s)&&!/^node_modules$/i.test(s))&&
        (previous?previous.has(key):known.get(source)===sha(bytes))&&
        Buffer.isBuffer(image)&&known.get(target)===sha(image)&&
        image.subarray(0,8).equals(signature)&&image.length>=33&&image.toString('hex',8,16)==='0000000d49484452',
        'FACE_INPUTS')
      if(files.has(key))continue
      check(++count<=64&&image.length<=8*1024**2&&(total+=image.length)<=32*1024**2,'LIMIT')
      files.set(key,image)
    }
  }
}

export async function projectFace(candidate,proof,original){
  const files=new Map()
  for(const [path,b] of candidate.files){
    if(!path.startsWith('opencard/'))continue
    const name=path.slice(9)
    check(!/^maoe-tt-assets(?:\/|$)/i.test(name)&&
      name.split('/').every(s=>safe(s)&&!/^node_modules$/i.test(s))&&!files.has(name),'SCOPE')
    files.set(name,b)
  }
  check(['package.json','config/index.ts','pnpm-lock.yaml'].every(n=>files.has(n))&&
    [...files.keys()].some(n=>n.startsWith('src/')),'FACE_INPUTS')
  // A tested edit may change a page containing existing asset imports, but
  // must not acquire or drop any parent image edge through that edit.
  let previous
  if(original){
    previous=new Map([...files].map(([name,b])=>[name,original.get('opencard/'+name)??b]))
    await pinnedImages(previous,candidate,proof)
  }
  await pinnedImages(files,candidate,proof,previous)
  if(previous)check(previous.size===files.size,'FACE_INPUTS')
  let data
  try{data=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(candidate.files.get('config/card-routing.json')))}
  catch{check(false,'FACE_ROUTING')}
  const cardType=data&&Object.hasOwn(data,'cardType')?data.cardType:'interest'
  const serviceDomain=data?.cardData?.serviceDomain
  check(['interest','post'].includes(cardType)&&['none','open','closed'].includes(serviceDomain),'FACE_ROUTING')
  const routing=Object.freeze({cardType,serviceDomain})
  const manifest=[...files.keys()].sort().map(path=>({path,hash:sha(files.get(path))}))
  const version=sha(JSON.stringify({scope:'tt-v1',candidate:candidate.version,routing,manifest}))
  return {files,version,manifest,routing}
}

export async function faceManifest(path){
  const rows=[],names=new Set()
  let bytes=0,entries=0
  const same=(s,t)=>s.dev===t.dev&&s.ino===t.ino&&s.ctimeMs===t.ctimeMs&&s.size===t.size
  async function walk(dir,prefix,depth){
    const before=await lstat(dir)
    check(depth<36&&before.isDirectory()&&before.uid===process.getuid()&&await realpath(dir)===dir)
    for(const name of (await readdir(dir)).sort()){
      check(++entries<=40000&&safe(name)&&!/^node_modules$/i.test(name))
      const rel=prefix+name,key=rel.normalize('NFKC').toLowerCase()
      check(!names.has(key));names.add(key)
      const file=join(dir,name),s=await lstat(file)
      if(s.isDirectory())await walk(file,rel+'/',depth+1)
      else{
        check(s.isFile()&&s.nlink===1&&s.uid===process.getuid()&&s.size<=128*1024*1024&&
          (bytes+=s.size)<=768*1024*1024)
        const f=await open(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
        try{
          check(same(s,await f.stat()))
          const data=await f.readFile()
          check(s.size===data.length&&same(s,await lstat(file)))
          rows.push([rel,sha(data),s.size])
        }finally{await f.close()}
      }
    }
    check(same(before,await lstat(dir)))
  }
  await walk(path,'',0)
  check(rows.some(([k,,n])=>k==='app.json'&&n>0)&&['.js','.ttml'].every(ext=>rows.some(([k,,n])=>k.endsWith(ext)&&n>0)))
  return {dist:sha(JSON.stringify(rows)),files:rows.length,bytes}
}

export const face=Object.freeze({
  includesChange(view,row){
    const b=row.path.startsWith('opencard/src/')&&view.files.get(row.path.slice(9))
    return Buffer.isBuffer(b)&&row.before!==row.after&&sha(b)===row.after
  },
  project:projectFace,source:root=>join(root,'opencard'),manifest:faceManifest,
  auditImports:async input=>(await import('./face-dependencies.mjs')).auditImports(input),
  prepare:async(...args)=>(await import('./locked-packages.mjs')).preparePackages(...args),
  compile:async input=>(await import('./build.mjs')).buildFace(input)
})
