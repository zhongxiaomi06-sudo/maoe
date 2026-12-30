// Kimi Code 2.8.1 serializes TurnEnded.error. Only closed categories leave
// the disposable home. Do not persist messages, trace IDs or response text.
const labels=Object.freeze({
  UPSTREAM_TIMEOUT:'上游请求超时',CONNECTION:'上游连接异常',RATE_LIMIT:'上游限流',
  QUOTA:'上游报告额度耗尽',AUTH:'上游认证失败',OVERLOADED:'上游过载',FILTERED:'上游过滤',
  CONTEXT:'上下文超限',REQUEST_SIZE:'请求过大',SERVER_ERROR:'服务端错误',API_ERROR:'接口错误',
  STEPS:'CLI 步数耗尽',OUTPUT_LIMIT:'输出截断',INCOMPLETE_STREAM:'响应流缺少结束事件',
  NO_VISIBLE_OUTPUT:'仅有思考内容，无最终正文',EMPTY_RESPONSE:'上游未返回内容',REPEAT:'上游因重复输出中止',
  NO_FINAL_MESSAGE:'没有最终消息',BLOCKED:'回合被阻止',CANCELLED:'回合取消'
})
export const kimiTurnLabel=key=>typeof key==='string'&&Object.hasOwn(labels,key)?labels[key]:undefined
const truncated=new Set(['length','max_tokens','truncated'])
export const isTruncated=e=>truncated.has(e?.finish_reason)||truncated.has(e?.finishReason)||
  truncated.has(e?.providerFinishReason)||truncated.has(e?.rawFinishReason)

export function failedTurn(wire){
  if(wire.some(r=>!r||typeof r!=='object'||r.agentId&&r.agentId!=='main'))return
  const turns=wire.filter(r=>r.type==='turn.ended')
  if(turns.length!==1)return
  const {reason,error}=turns[0]
  if(reason==='blocked')return 'BLOCKED'
  if(reason==='cancelled')return 'CANCELLED'
  if(reason!=='failed'||!error)return
  const {name,details}=error
  switch(error.code){
    case 'loop.max_steps_exceeded':return 'STEPS'
    case 'agent.max_tokens_exceeded':return 'OUTPUT_LIMIT'
    case 'agent.no_final_message':return 'NO_FINAL_MESSAGE'
    case 'context.overflow':return 'CONTEXT'
    case 'provider.connection_error':return name==='APITimeoutError'?'UPSTREAM_TIMEOUT':'CONNECTION'
    case 'provider.filtered':return 'FILTERED'
    case 'provider.rate_limit':return 'RATE_LIMIT'
    case 'provider.overloaded':return 'OVERLOADED'
    case 'provider.auth_error':return 'AUTH'
    case 'provider.api_error':{
      if(name==='APIProviderQuotaExhaustedError')return 'QUOTA'
      if(name==='APIRequestTooLargeError')return 'REQUEST_SIZE'
      if(name==='APITimeoutError')return 'UPSTREAM_TIMEOUT'
      if(isTruncated(details))return 'OUTPUT_LIMIT'
      const msg=typeof error.message==='string'?error.message:''
      if(msg.startsWith('The API stream ended without a finish event.'))return 'INCOMPLETE_STREAM'
      if(msg.startsWith('The API returned a response containing only thinking content without any text or tool calls.'))return 'NO_VISIBLE_OUTPUT'
      if(msg.startsWith('The API stopped the response because it detected repeated output.'))return 'REPEAT'
      if(name==='APIEmptyResponseError'||msg.startsWith('The API returned an empty response (no content, no tool calls).'))return 'EMPTY_RESPONSE'
      const status=details?.statusCode
      return Number.isInteger(status)&&status>=500&&status<600?'SERVER_ERROR':'API_ERROR'
    }
  }
}
