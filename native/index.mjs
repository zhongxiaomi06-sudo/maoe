// Loaded as an ordinary Cordis plugin by the official "dsh web" profile.
// Never constructs another root context, listener, or fallback route.
import {createRequire} from 'node:module'
import {realpathSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {homedir} from 'node:os'
import {join} from 'node:path'
import {createHandler,localChat} from '../web/http.mjs'
import {createDelivery} from '../web/delivery.mjs'
import {nativeFoundation} from '../web/native-services.mjs'

export const name='maoe-dsh'
export const inject=['webServer','llm','piAiProviders','credentials','jobs','skills','storage']
const prefix='/maoe'

export function packages(bin) {
  const resolve=createRequire(realpathSync(bin))
  const version=resolve('@deepseek-ai/dsh/package.json').version
  if(version!=='0.3.0-rc.4')throw Error('请使用 MAOE 锁定的官方 DSH 版本')
  return {version,load:id=>import(pathToFileURL(resolve.resolve(id==='zod'?id:'@deepseek-ai/'+id)))}
}

export function ownerRoute(handler) {
  return {kind:'prefix',path:prefix,auth:'required',async handler(req,res,peer){
    if(peer?.principal?.kind!=='owner'){
      res.writeHead(403,{'Cache-Control':'no-store'});res.end();return
    }
    if(req.url.split('?')[0]===prefix){
      res.writeHead(303,{Location:prefix+'/','Cache-Control':'no-store'});res.end();return
    }
    await handler(req,res)
  }}
}

export async function apply(ctx) {
  const origin=new URL(ctx.webServer.getOrigin())
  if(origin.hostname!=='127.0.0.1'||origin.protocol!=='http:')throw Error('MAOE 仅允许本机回环地址')
  const {version,load}=packages(process.env.MAOE_DSH_BIN||process.argv[1])
  if(process.env.MAOE_LOCAL==='1'){
    // The official pi-ai client requires an Authorization header even for
    // keyless Ollama. This literal is only sent to the loopback server.
    ctx.piAiProviders.register('maoe-local',{
      displayName:'本机 Ollama',api:'openai-completions',baseURL:'http://127.0.0.1:11984/v1',
      headers:{Authorization:'Bearer ollama'},models:[{id:'qwen2.5:7b',name:'本机 Qwen 2.5 · 7B',contextWindow:16384}],
      compat:{supportsStore:false,supportsDeveloperRole:false,maxTokensField:'max_tokens'},
      retryPolicy:{mode:'normal',maxRetries:0}
    })
  }
  const {installNativeModel}=await import('../web/native-model.mjs')
  const engine=await installNativeModel(ctx,load)
  const dir=process.env.MAOE_DELIVERY_DIR||join(homedir(),'.maoe-deliveries')
  const gate={council:false}
  gate.delivery=await createDelivery({root:ctx,load,engine,dir,
    foundation:nativeFoundation,isCouncilBusy:()=>gate.council})
  ctx.effect(()=>()=>gate.delivery.close())
  const status={host:'dsh',native:true,version,council:true,delivery:true,local:process.env.MAOE_LOCAL==='1'}
  const serve=createHandler(status,origin,new URL('../web/',import.meta.url),localChat,engine,gate,prefix)
  ctx.effect(()=>ctx.webServer.register(ownerRoute(serve)))
}
