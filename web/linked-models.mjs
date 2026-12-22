import {join} from 'node:path'
import {accountContext} from './account-link.mjs'
import {readProfileSecret} from './deepseek.mjs'

// Explicit MAOE stores only. The user's general DSH settings, project .env,
// shell environment and other projects' profiles are never candidates.
export async function ownerSecrets(load,context=accountContext){
  const {parseCredentialsDocument,renderFlatLayoutMigration}=await load('dsh-credentials-local')
  const parse=(text,path)=>parseCredentialsDocument(renderFlatLayoutMigration(text)??text,path)
  return async ref=>{
    if(!['ARK_API_KEY','LIPVOICE_SIGN'].includes(ref))return
    const {owner,linked}=await context()
    if(!linked)return
    for(const profile of [join(owner,'.maoe-independent','profile'),join(owner,'.maoe-dsh')]){
      const value=await readProfileSecret(parse,ref,profile)
      if(value)return value
    }
  }
}

// The provider is private to this scope. It cannot be selected by an unrelated
// DSH turn, which would otherwise bypass the MAOE reservation middleware.
export async function linkedArk(ctx,load,secret,register){
  const {CredentialProvider}=await load('dsh-credentials')
  const {LlmRuntime}=await load('dsh-llm')
  const scope=ctx.isolate('credentials').isolate('settings').isolate('llm').isolate('piAiProviders')
  await scope.plugin(class ReadOnly extends CredentialProvider{
    async resolve(ref){
      const value=ref==='ARK_API_KEY'&&await secret(ref)
      return value?{value,source:'file'}:undefined
    }
    async describe(ref){return {configured:!!await this.resolve(ref),source:'file'}}
  })
  await scope.plugin(LlmRuntime)
  await scope.plugin(await load('dsh-llm-pi-ai'),{})
  let route
  await scope.plugin({name:'maoe-linked-ark',inject:['llm','credentials','piAiProviders'],
    async apply(host){route={...await register(host),llm:host.llm}}
  })
  if(!route)throw Error('ROUTES')
  return route
}
