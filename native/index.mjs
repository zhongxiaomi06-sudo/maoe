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
import {projectPicker} from '../web/project-picker.mjs'
import {createIntake} from '../web/intake.mjs'
import {createProjects as createCardQueue} from '../web/project-queue.mjs'
import {createProjects} from '../web/projects.mjs'
import {createSpeech} from '../web/speech.mjs'
import {createMedia} from '../web/ark-media.mjs'
import {createResearch,approvedRoots} from '../web/research.mjs'
import {labScope} from '../web/lab-scope.mjs'
import {labEntry} from '../web/lab-entry.mjs'
import {accountContext} from '../web/account-link.mjs'
import {projectCloudGate} from '../web/cloud-gate.mjs'
import {ownerSecrets} from '../web/linked-models.mjs'

export const name='maoe-dsh'
export const inject=['webServer','llm','piAiProviders','credentials','jobs','skills','storage','commands','fs']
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
  await labEntry(import.meta.url,'host')
  const origin=new URL(ctx.webServer.getOrigin())
  if(origin.hostname!=='127.0.0.1'||origin.protocol!=='http:')throw Error('MAOE 仅允许本机回环地址')
  const lab=await labScope()
  if(lab&&origin.port!==process.env.MAOE_LAB_PORT)throw Error('SCOPE')
  const {version,load}=packages(process.env.MAOE_DSH_BIN||process.argv[1])
  const account=await accountContext()
  const secret=account.linked?await ownerSecrets(load):undefined
  if(process.env.MAOE_LOCAL==='1'){
    // The official pi-ai client requires an Authorization header even for
    // keyless Ollama. This literal is only sent to the loopback server.
    ctx.piAiProviders.register('maoe-local',{
      displayName:'本机 Ollama',api:'openai-completions',baseURL:'http://127.0.0.1:11985/v1',
      headers:{Authorization:'Bearer ollama'},models:[{id:'qwen2.5:7b',name:'本机 Qwen 2.5 · 7B',contextWindow:16384}],
      compat:{supportsStore:false,supportsDeveloperRole:false,maxTokensField:'max_tokens'},
      retryPolicy:{mode:'normal',maxRetries:0}
    })
  }
  async function install(){
    const {installNativeModel}=await import('../web/native-model.mjs')
    return installNativeModel(ctx,load,undefined,secret)
  }
  const engine=lab?await lab.engine(install):await install()
  const dir=lab?.dir||process.env.MAOE_DELIVERY_DIR||join(homedir(),'.maoe-independent','records')
  const gate={council:false,intake:lab?.intake??createIntake()}
  // Preserve the pre-merge queue location. Repository reviews have separate DSH records.
  const occupied=except=>gate.council||
    (except!=='engineer'&&gate.engineer?.busy())||
    (except!=='cards'&&gate.cards?.writing())||
    (except!=='delivery'&&gate.delivery?.busy())||
    (except!=='research'&&gate.research?.busy())||
    (except!=='projects'&&gate.projects?.busy())||false
  if(!lab){
    gate.cards=await createCardQueue({dir:join(dir,'projects'),engine,occupied:()=>occupied('cards')})
    ctx.effect(()=>()=>gate.cards.close())
  }
  gate.delivery=await createDelivery({root:ctx,load,engine,dir,
    foundation:nativeFoundation,isCouncilBusy:()=>occupied('delivery')})
  ctx.effect(()=>()=>gate.delivery.close())
  const researchStore=await nativeFoundation(ctx,load,{dir:join(dir,'research'),research:true})
  gate.research=await createResearch({store:researchStore,engine,roots:lab?.roots??await approvedRoots(),collect:lab?.collect,
    occupied:()=>occupied('research')})
  ctx.effect(()=>()=>gate.research.close())
  const projectStore=await nativeFoundation(ctx,load,{dir:join(dir,'collaboration'),projects:true})
  gate.projects=await createProjects({store:projectStore,engine,roots:lab?.roots??await approvedRoots(),
    picker:lab?undefined:projectPicker(dir),web:lab?.web,authorize:projectCloudGate(account),
    dir:join(dir,'copies'),occupied:()=>occupied('projects')})
  ctx.effect(()=>()=>gate.projects.close())
  if(account.linked){
    const {engineeringService}=await import('../web/engineering-service.mjs')
    gate.engineer=engineeringService({occupied:()=>occupied('engineer')})
    if(lab)gate.engineer=lab.service(gate.engineer)
    ctx.effect(()=>()=>gate.engineer.close())
  }
  if(lab){
    for(const name of ['delivery','projects','research'])gate[name]=lab.service(gate[name])
  }
  if(!lab||secret){
    gate.speech=createSpeech({dir:join(dir,'voice'),
      isConfigured:async()=>secret?!!await secret('LIPVOICE_SIGN'):(await ctx.credentials.describe('LIPVOICE_SIGN')).configured,
      saveSecret:lab?undefined:async value=>ctx.credentials.set('LIPVOICE_SIGN',value),
      resolveSecret:async()=>secret?secret('LIPVOICE_SIGN'):(await ctx.credentials.resolve('LIPVOICE_SIGN'))?.value})
    if(lab)gate.speech=lab.service(gate.speech)
    ctx.effect(()=>()=>gate.speech.close())
  }
  if(secret?!!await secret('ARK_API_KEY'):!lab&&process.env.MAOE_ARK_PROFILE==='1'){
    gate.media=createMedia({dir:join(dir,'ark-media'),
      ledger:account.mediaLedger,
      resolveKey:async()=>secret?secret('ARK_API_KEY'):(await ctx.credentials.resolve('ARK_API_KEY'))?.value})
    if(lab)gate.media=lab.service(gate.media)
    ctx.effect(()=>()=>gate.media.close())
  }
  if(gate.media)gate.billing=async()=>{
    const {inspectTextFunding}=await import('../web/ark-plan.mjs')
    const {quota}=await import('../web/spatial-asset.mjs')
    const [text,spatial,media]=await Promise.all([inspectTextFunding(),quota(secret).catch(()=>null),gate.media.status().catch(()=>null)])
    return {text,spatial,media,kimi:'kimi-code-cli',speech:'lipvoice'}
  }
  ctx.commands.register({
    name:'maoe',description:'多人协作 · 创意探索、原生查证或协作创作',
    input:{hint:'projects 项目协作 · inspect 查证 · explore 讨论 · build 创作 · recent 最近结果'},
    recordInput:false,
    async handler({rawInput,signal}){
      try {
        if(lab)await lab.verify()
        const command=rawInput.trim().replace(/^\/?maoe\s+/i,'')
        if(command==='projects'||/^project [\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/.test(command))
          return {kind:'success',text:'MAOE '+command}
        const id=await gate.research.command(rawInput,signal)
        return {kind:'success',text:'MAOE '+id}
      }catch(e){
        return {kind:'error',text:({BUSY:'另有任务正在处理，请稍后再试。',MISSING:'没有找到已开始的协作。',INPUT:'请在模式后写下问题，项目的完整路径各占一行。'})[e.code]||'材料准备失败，请重新检查授权与服务。'}
      }
    },
  })
  const status={host:'dsh',native:true,version,council:true,delivery:true,research:true,speech:!!gate.speech,
    linked:account.linked,profiles:engine.profiles,media:!!gate.media,engineering:!!gate.engineer,
    speechConfigured:!!gate.speech&&await gate.speech.request({action:'status'}).then(v=>v.configured===true,()=>false),
    projects:true,intake:true,cards:!!gate.cards,local:process.env.MAOE_LOCAL==='1',
    ...(lab?{lab:lab.id,models:lab.models}:{})}
  const serve=createHandler(status,origin,new URL('../web/',import.meta.url),localChat,engine,gate,prefix)
  ctx.effect(()=>ctx.webServer.register(ownerRoute(serve)))
}
