import assert from 'node:assert/strict'
import {test} from 'node:test'
import childProcess from 'node:child_process'
import {createHash} from 'node:crypto'
import {inspectFree3D, chooseFunding} from './ark-cost.mjs'

const name = 'doubao-seed3d-2-0'
const model = name + '-260328'
const ds = 'deepseek-v4-1-flash-261214'
const auth = () => ({
  logged_in:true, project_name:'default',
  active_profile:{type:'platform', is_default:true, region:'cn-beijing', project:'default'},
  ark_api_key:{status:'active', key:'fake****test'},
})
const card = () => ({
  name, model, id:model, version:'260328', capabilities:{online_inference:false},
  pricing:{
    model_name:name, state:'Available',
    prices:[{label:'Completion', price:0.08}, {
      service_type:'infer', label:'To3DCompletion', price:0.08, unit_code:'千tokens',
      usage_unit:'token', dimensions:[{name:'service_type',value:'infer'}],
    }],
    resource_pack_items:[{total:2000000,type:'FreeInference'}],
    sub_services:[{sub_service:'base',status:'Available'}],
  },
})
const balance = () => ({
  total_count:1, items:[{
    model:name, state:'Available',
    resource_packs:[{total:2000000,consumed:2000000,remaining:0,type:'FreeInference'}],
  }],
})
const chosen='ark-'+'a'.repeat(42)
function cli(t) {
  const samples = [auth(),card(),balance(),auth()]
  const keys=[chosen,chosen]
  const args = []
  let cursor=0
  t.mock.method(childProcess,'execFile', (_,command,options,done) => {
    assert.ok(options.timeout > 0 && options.timeout <= 20000)
    assert.deepEqual(Object.keys(options.env).sort(),['HOME','PATH'])
    args.push(command)
    if(command[0]==='profile') return done(null,keys.shift()+'\n')
    const sample = samples[cursor++]
    done(sample instanceof Error ? sample : null, JSON.stringify(sample))
  })
  return {samples,args,keys}
}
const expected = code => err => err.code === code && err.message === code

test('preflight checks the precise production tariff, returns zero without granting spend',async t => {
  const {args} = cli(t)
  const result = await inspectFree3D(hash => hash === createHash('sha256').update(chosen).digest('hex'))
  assert.deepEqual(result,{model,remaining:0,checkedAt:result.checkedAt,unitPricePerThousand:0.08,estimateTokens:30000})
  assert.equal(new Date(result.checkedAt).toISOString(),result.checkedAt)
  assert.deepEqual(args,[
    ['auth','status'],['profile','apikey','get','--plain'],['models','get',model,'--no-cache'],
    ['usage','balance','--type','free-quota','--model',name],['auth','status'],['profile','apikey','get','--plain'],
  ].map(cmd => [...cmd,'--env','prod','--format','json']))
})

test('preflight rejects absent, throwing or async account match without querying prices',async t => {
  for (const fn of [undefined,() => false,() => {throw Error('private')},async () => true]) {
    await t.test(async t => {
      const {args} = cli(t)
      await assert.rejects(inspectFree3D(fn),expected('ARK_IDENTITY'))
      assert.equal(args.length,2)
    })
  }
})

test('preflight fails closed on identity, schema and pricing drift', async t => {
  for (const [code,mutate] of [
    ['ARK_CLI',s => s[0] = Error('private')],
    ['ARK_AUTH',s => s[0].ark_api_key.key = 'unmasked'],
    ['ARK_AUTH',s => s[0].active_profile.region = 'other'],
    ['ARK_AUTH',s => s[0].active_profile.type = 'agent-plan'],
    ['ARK_AUTH',s => s[0].ark_api_key.status = 'disabled'],
    ['ARK_BASE',s => s[1].id = 'other'],
    ['ARK_BASE',s => s[1].pricing.sub_services[0].status = 'Unavailable'],
    ['ARK_PRICE',s => s[1].pricing.prices[1].price = 0.09],
    ['ARK_PRICE',s => s[1].pricing.prices[1].unit_code = 'tokens'],
    ['ARK_PRICE',s => s[1].pricing.prices[1].label = 'Completion'],
    ['ARK_QUOTA',s => s[1].pricing.resource_pack_items[0].total++],
    ['ARK_QUOTA',s => s[2].items[0].resource_packs[0].remaining++],
    ['ARK_QUOTA',s => s[2].items[0].resource_packs[0].type = 'Other'],
    ['ARK_AUTH',(_,k)=>k[0]='ark-****test'],
    ['ARK_IDENTITY',(_,k)=>k[1]='ark-b'+chosen.slice(5)],
  ]) await t.test(code, async t => {
    const {samples,keys} = cli(t)
    mutate(samples,keys)
    await assert.rejects(inspectFree3D(() => true),expected(code))
  })
})

test('subscription-only Kimi and Codex never route to Ark', () => {
  for (const [provider,model] of [['kimi-code-cli','kimi-code/k3.1-pro'],['codex-cli','gpt-6.3-astra']]) {
    assert.equal(chooseFunding({provider,model}),'subscription')
    assert.equal(chooseFunding({provider:'ark',model,freeTokens:999999,maxTokens:1000}),'blocked')
    assert.equal(chooseFunding({provider,model:ds}),'blocked')
  }
})

test('free requires sufficient whole tokens on an allowlisted Ark model',() => {
  const sample = {provider:'ark',model,freeTokens:30000,maxTokens:30000}
  assert.equal(chooseFunding(sample),'free')
  assert.equal(chooseFunding({...sample,model:ds}),'free')
  for (const change of [
    {maxTokens:0},{maxTokens:29999},{maxTokens:30001},{freeTokens:29999},
    {freeTokens:Infinity},{freeTokens:'30000'},{freeTokens:30000.5},
    {model:'doubao-seed3d-3-0-261128'},{provider:'other'},
  ]) assert.equal(chooseFunding({...sample,...change}),'blocked')
})

test('only matching, recent, bounded DeepSeek approvals permit plan funding',() => {
  const request = {provider:'ark',model:ds,freeTokens:0,maxTokens:4000}
  const iso = offset => new Date(Date.now()+offset).toISOString()
  const plan = {
    approved:true, model:ds, billingItem:'online-inference', evidenceSha256:'a'.repeat(64),
    approvedAt:iso(-12000),expiresAt:iso(60000),remainingTokens:8000,maxTokens:4000,
  }
  assert.equal(chooseFunding({...request,plan}),'plan')
  assert.equal(chooseFunding({...request,model,maxTokens:30000,plan:{...plan,model,maxTokens:50000,remainingTokens:50000}}),'blocked')
  for (const change of [
    {approved:false},{model:'other'},{billingItem:'batch'},{evidenceSha256:'proof'},
    {approvedAt:iso(-86400000)},{approvedAt:iso(50000)},{expiresAt:iso(-10)},
    {expiresAt:'invalid'},{maxTokens:3999},{remainingTokens:3999},{remainingTokens:Infinity},
  ]) assert.equal(chooseFunding({...request,plan:{...plan,...change}}),'blocked')
})
