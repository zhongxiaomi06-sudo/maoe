// Read-only Ark preflight. Spending, reservations and reconciliation belong to
// the caller. A free balance is a snapshot, never a promise of zero cash cost.
import childProcess from 'node:child_process'
import {createHash} from 'node:crypto'
import {accountHome} from './account-link.mjs'

const name = 'doubao-seed3d-2-0'
const model = name + '-260328'
const deepseek = 'deepseek-v4-1-flash-261214'
const count = n => Number.isSafeInteger(n) && n >= 0
const failure = code => Object.assign(new Error(code), {code})

function readCLI(args) {
  const keyOnly = args.join(' ') === 'profile apikey get --plain'
  return new Promise((resolve, reject) => {
    childProcess.execFile('/opt/homebrew/bin/arkcli', [...args,'--env','prod','--format','json'], {
      encoding:'utf8', timeout:20_000, killSignal:'SIGKILL', maxBuffer:1024 * 1024,
      // No API keys, profile overrides, custom URLs or debug env inherited.
      env:{HOME:accountHome(), PATH:'/opt/homebrew/bin:/usr/bin:/bin'},
    }, (error, stdout) => {
      if (error) return reject(failure('ARK_CLI'))
      if (keyOnly) {
        // The login status mask may outlive a key switch. Only the selected
        // key identifies the data plane. Never return CLI secret bytes.
        const selected=stdout.trim()
        if(!/^ark-[a-zA-Z0-9_-]{30,128}$/.test(selected))return reject(failure('ARK_AUTH'))
        return resolve(createHash('sha256').update(selected).digest('hex'))
      }
      try { resolve(JSON.parse(stdout)) }
      catch { reject(failure('ARK_PROTOCOL')) }
    })
  })
}

function one(items, predicate, code) {
  const candidates = Array.isArray(items) ? items.filter(predicate) : []
  if (candidates.length !== 1) throw failure(code)
  return candidates[0]
}

export async function arkIdentity() {
  const j = await readCLI(['auth','status'])
  const profile = j?.active_profile
  const key = j?.ark_api_key
  if (j?.logged_in !== true || profile?.type !== 'platform' || profile.is_default !== true ||
      profile.region !== 'cn-beijing' || profile.project !== 'default' || j.project_name !== 'default' ||
      key?.status !== 'active' || typeof key.key !== 'string' ||
      !/^[A-Za-z0-9_-]{4}\*{4}[A-Za-z0-9_-]{4}$/.test(key.key)) throw failure('ARK_AUTH')
  return readCLI(['profile','apikey','get','--plain'])
}

function priceAndPack(card) {
  const tariff = card?.pricing
  if (card?.id !== model || card.name !== name || card.version !== '260328' ||
      tariff?.model_name !== name || tariff.state !== 'Available' ||
      one(tariff.sub_services, x => x?.sub_service === 'base', 'ARK_BASE').status !== 'Available')
    throw failure('ARK_BASE')
  // Seed3D uses asynchronous generation. The priced inference item is the
  // source of truth here, not the chat capability flag online_inference.
  const line = one(tariff.prices, x => x?.label === 'To3DCompletion' &&
    x.service_type === 'infer', 'ARK_PRICE')
  if (line.unit_code !== '千tokens' || line.usage_unit !== 'token' || line.price !== 0.08 ||
      one(line.dimensions, x => x?.name === 'service_type', 'ARK_PRICE').value !== 'infer')
    throw failure('ARK_PRICE')
  const pack = one(tariff.resource_pack_items, x => x?.type === 'FreeInference', 'ARK_QUOTA')
  return {unitPricePerThousand:line.price, total:pack.total}
}

function remainingTokens(balance, total, expected = name) {
  if (balance?.total_count !== 1 || balance?.items?.length !== 1) throw failure('ARK_QUOTA')
  const item = balance.items[0]
  if (item?.model !== expected || item.state !== 'Available') throw failure('ARK_QUOTA')
  const pack = one(item.resource_packs, x => x?.type === 'FreeInference', 'ARK_QUOTA')
  if (!count(total) || total !== pack.total || !count(pack.remaining) || !count(pack.consumed) ||
      total - pack.consumed !== pack.remaining) throw failure('ARK_QUOTA')
  return pack.remaining
}

// A versioned text model has its own balance. Never combine economy or video
// quota, or treat an absent pack as zero and fall through to paid inference.
export async function inspectTextAccount() {
  const accountSha256 = await arkIdentity()
  const family = 'deepseek-v4-1-flash'
  const [card,balance] = await Promise.all([
    readCLI(['models','get',deepseek,'--no-cache']),
    readCLI(['usage','balance','--type','free-quota','--model',family])
  ])
  if (card?.id !== deepseek || card.name !== family || card.pricing?.model_name !== family ||
      card.pricing.state !== 'Available' ||
      one(card.pricing.sub_services, s => s?.sub_service === 'base','ARK_BASE').status !== 'Available')
    throw failure('ARK_BASE')
  const pack = one(balance?.items?.[0]?.resource_packs,x=>x?.type==='FreeInference','ARK_QUOTA')
  const freeTokens = remainingTokens(balance,pack.total,family)
  if (accountSha256 !== await arkIdentity()) throw failure('ARK_IDENTITY')
  return {accountSha256,freeTokens}
}

export async function inspectFree3D(matches) {
  const account = await arkIdentity()
  let matched = false
  try { matched = matches(account) === true } catch {}
  if (!matched) throw failure('ARK_IDENTITY')
  const {unitPricePerThousand, total} = priceAndPack(
    await readCLI(['models','get',model,'--no-cache']))
  const balance = await readCLI(['usage','balance','--type','free-quota','--model',name])
  const remaining = remainingTokens(balance, total)
  if (account !== await arkIdentity()) throw failure('ARK_IDENTITY')
  return {model, remaining, unitPricePerThousand, checkedAt:new Date().toISOString(), estimateTokens:30_000}
}

// Read one unfiltered page rather than mixing balances from per-modality CLI
// views. Missing entries and non-free packs cannot authorize a call.
export async function mediaBalances(account,families) {
  if(await arkIdentity()!==account)throw failure('ARK_IDENTITY')
  const page=await readCLI(['usage','balance','--type','free-quota','--page-size','100'])
  if(!Array.isArray(page?.items)||await arkIdentity()!==account)throw failure('ARK_IDENTITY')
  return families.map(family=>{
    const items=page.items.filter(i=>i.model===family)
    if(items.length!==1)return null
    try{
      const pack=one(items[0].resource_packs,x=>x.type==='FreeInference','ARK_QUOTA')
      return remainingTokens({total_count:1,items},pack.total,family)
    }catch{return null}
  })
}

export function timestamp(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{3})?Z$/.test(value)) return NaN
  const ms = Date.parse(value)
  return Number.isFinite(ms) && new Date(ms).toISOString() === value.replace(/:\d\dZ$/, m => m.slice(0,-1) + '.000Z') ? ms : NaN
}

// plan is a trusted internal attestation checked by the host, never a browser
// payload. maxTokens and remainingTokens are conservative limits for this
// billing item. A wallet face value by itself cannot prove coverage.
export function chooseFunding(input) {
  const {provider, model:id, freeTokens, maxTokens, plan} = input ?? {}
  if (provider === 'kimi-code-cli' && id === 'kimi-code/k3.1-pro') return 'subscription'
  if (provider === 'codex-cli' && id === 'gpt-6.3-astra') return 'subscription'
  if (provider !== 'ark' || (id !== model && id !== deepseek) ||
      !count(maxTokens) || maxTokens === 0 || !count(freeTokens)) return 'blocked'
  if (id === model && maxTokens < 30_000) return 'blocked'
  if (freeTokens >= maxTokens) return 'free'
  if (id !== deepseek || plan?.approved !== true || plan.model !== id ||
      plan.billingItem !== 'online-inference' || typeof plan.evidenceSha256 !== 'string' ||
      !/^[a-f0-9]{64}$/.test(plan.evidenceSha256) ||
      !count(plan.remainingTokens) || plan.remainingTokens < maxTokens ||
      !count(plan.maxTokens) || plan.maxTokens < maxTokens) return 'blocked'
  const now = Date.now(), approved = timestamp(plan.approvedAt), expires = timestamp(plan.expiresAt)
  return approved <= now && now - approved < 86_400_000 && now < expires ? 'plan' : 'blocked'
}
