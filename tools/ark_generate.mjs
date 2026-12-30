// Supervisor only. JSON on stdin, never an API key. Default is preview.
import {createRequire} from 'node:module'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {readKey} from '../web/deepseek.mjs'
import {createMedia} from '../web/ark-media.mjs'
import {generator} from '../web/ark-generate.mjs'

process.umask(0o077)
try{
  const resolve=createRequire(new URL('../native/runtime/package.json',import.meta.url))
  const {parseCredentialsDocument,renderFlatLayoutMigration}=await import(pathToFileURL(resolve.resolve('@deepseek-ai/dsh-credentials-local')))
  const parse=(text,path)=>parseCredentialsDocument(renderFlatLayoutMigration(text)??text,path)
  const dir=fileURLToPath(new URL('../.maoe/ark/generation/',import.meta.url))
  const {status}=createMedia({dir,resolveKey:()=>readKey(parse,'ARK_API_KEY',true)})
  let input=''
  for await(const chunk of process.stdin){
    input+=chunk
    if(input.length>4096)throw Error()
  }
  console.log(JSON.stringify(await generator({dir,status}).run(JSON.parse(input))))
}catch(e){
  console.error(['PENDING','CHANGED','QUOTA','INPUT','ARK_CLI','ROUTES','UNCERTAIN','STORAGE'].includes(e?.code)?e.code:'STOP')
  process.exitCode=1
}
