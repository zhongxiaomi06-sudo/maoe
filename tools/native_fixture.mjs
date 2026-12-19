// Test-only DSH overlay. It never joins the normal MAOE launch.
import assert from 'node:assert/strict'
import {ownerRoute, packages} from '../native/index.mjs'

export const name = 'maoe-native-fixture'
export const inject = ['llm']

export async function apply(ctx) {
  if (process.env.MAOE_TEST_HOME !== process.cwd() || process.env.HOME !== process.cwd()) {
    throw new Error('Only mount from the isolated native smoke test')
  }
  // The network test also checks unauthenticated denial and real Owner access.
  // This additional unit check ensures authenticated non-owners stay denied.
  const route = ownerRoute(() => assert.fail('unexpected MAOE access'))
  assert.equal(route.auth, 'required')
  let status
  const response = {writeHead(code) {status = code}, end() {}}
  await route.handler({url:'/maoe/api/status'}, response, {principal:{kind:'guest'}})
  assert.equal(status, 403)

  const {load} = packages(process.env.MAOE_DSH_BIN)
  const {LlmAdapter} = await load('dsh-llm')
  class LocalReply extends LlmAdapter {
    providerInfo(id) { return {id, name: 'MAOE offline fixture'} }
    async listModels(provider) {
      return [{provider, id: 'probe', name: 'MAOE Probe', inputModalities: ['text']}]
    }
    async *stream({signal}) {
      signal?.throwIfAborted()
      const text = 'SYNTHETIC-HANDOFF'
      yield {type:'block-start', index:0, blockType:'text'}
      yield {type:'text-delta', index:0, text}
      yield {type:'block-end', index:0, block:{type:'text', text}}
      yield {type:'finish', reason:{kind:'stop'}}
    }
  }
  ctx.llm.registerAdapter(['maoe-probe'], new LocalReply())
}
