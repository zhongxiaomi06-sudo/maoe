// A single limit for the prompt, freeze and authenticated failure replay.
// Do not trim or rewrite test code. Even a syntactically valid prefix may
// silently lose the most important assertion.
import {clean} from './project-files.mjs'

export const testProtocol='utf8-8000-v1'
export const testLimit=8000
// One bounded, numeric index per failed case. Details can still contain
// fewer messages. Preserve the established detail limit and legacy bytes.
export function repairDetail(protocol,diagnostic,output){
  const text=typeof output==='string'&&clean(output)?output:''
  const {failures,tests,loaded,stderr,kind}=diagnostic??{}
  if(protocol!==testProtocol||!loaded||stderr||!['ASSERTION','MIXED','RUNTIME'].includes(kind)||
    !Number.isSafeInteger(tests)||tests<1||tests>64||!Array.isArray(failures)||
    !failures.length||failures.length>tests||
    !failures.every(({index},i)=>Number.isSafeInteger(index)&&index>(i?failures[i-1].index:0)&&index<=tests))
    return text.slice(0,1600)
  const prefix='失败用例序号（共 '+tests+' 项） '+failures.map(r=>'#'+r.index).join(' ')+'。'
  return (prefix+text).slice(0,1600).replace(/[\uD800-\uDBFF]$/,'')
}
export const testInstruction=' content 解码后的完整测试源码以 5000 UTF-8 字节为目标，硬上限 '+testLimit+
  ' UTF-8 字节（不是字符数）。只交付单字段 JSON，不要 Markdown、解释或注释。用表驱动复用装置，合并重复准备步骤，保留关键验收和边界断言，不能删减应有行为、跳过测试或截断代码。'

export function testIssue(obj){
  if(!obj||typeof obj!=='object'||Array.isArray(obj)||Object.keys(obj).length!==1||
    !Object.hasOwn(obj,'content')||typeof obj.content!=='string')return {reason:'SHAPE'}
  const text=obj.content
  if(!text.isWellFormed()||!clean(text))return {reason:'UNSAFE'}
  const bytes=Buffer.byteLength(text)
  if(bytes>testLimit)return {reason:'BYTES',bytes,limit:testLimit}
  if(!text.includes('node:test')||!text.includes('node:assert'))return {reason:'IMPORTS'}
  return null
}
