// Structure only. No property database, selector engine, import resolution,
// URL loading or rendering. Diagnostics never echo the source.
const groupRules = /^@(?:media|supports|container|layer|scope|(?:-\w+-)?keyframes|starting-style|document)\b/i
const singleRules = /^@(?:charset|import|namespace)\b/i
const property = /^-?(?:[\p{L}_]|-[\p{L}\p{N}_-])[\p{L}\p{M}\p{N}_-]*$/u

export function checkCSS(text) {
  const stack = []
  let rules = true, start = -1, part = '', count = 0
  function issue(offset, message) {
    const rows = text.slice(0,offset).split(/\r\n|[\r\n\f]/)
    return 'CSS ' + rows.length + ':' + (rows.at(-1).length + 1) + ' ' + message
  }
  function finish() {
    const body = part.trim()
    if (!body) return
    if (body.startsWith('@')) {
      if (/^@layer\s+\S/i.test(body)) return
      if (groupRules.test(body) || !/^@[-\w]+(?:\s+\S.*)?$/s.test(body) ||
        singleRules.test(body) && !/\s/.test(body)) return issue(start,'规则结构不完整')
      return
    }
    if (rules) return issue(start,'选择器后缺少规则块')
    const colon = body.indexOf(':')
    if (colon < 1 || !property.test(body.slice(0,colon).trim())) return issue(start,'声明缺少合法属性名或冒号')
    if (!body.slice(colon+1).trim() && !body.startsWith('--')) return issue(start,'属性值为空')
    if (!body.startsWith('--') && body.includes(':',colon+1)) return issue(start,'声明之间可能缺少分号')
  }
  for (let i=0; i<text.length; i++) {
    const c = text[i], top = stack.at(-1)
    const grouped = top?.kind === 'group'
    if (c === '/' && text[i+1] === '*') {
      const end = text.indexOf('*/',i+2)
      if (end < 0) return issue(i,'注释未闭合')
      if (!grouped && part) part += ' '
      i = end+1
      continue
    }
    if (c === '*' && text[i+1] === '/') return issue(i,'注释结束符多余')
    if (start < 0 && !/\s/.test(c)) start = i
    if (c === '\\') {
      if (i+1 === text.length || /[\r\n\f]/.test(text[i+1])) return issue(i,'转义不完整')
      if (!grouped) part += 'x'
      i++
    } else if (c === '"' || c === "'") {
      const begin = i
      while (++i < text.length && text[i] !== c) {
        if (/[\r\n\f]/.test(text[i])) return issue(begin,'字符串未闭合')
        if (text[i] === '\\') {
          i++
          if (text[i] === '\r' && text[i+1] === '\n') i++
        }
      }
      if (i >= text.length) return issue(begin,'字符串未闭合')
      if (!grouped) part += '""'
    } else if (c === '(' || c === '[' || c === '{' && (grouped || /^\s*--[\w-]+\s*:/.test(part))) {
      if (!grouped) part += c === '(' ? '()' : c === '[' ? '[]' : '{}'
      stack.push({kind:'group', at:i, close:c === '(' ? ')' : c === '[' ? ']' : '}'})
    } else if (c === ')' || c === ']' || c === '}') {
      if (top?.close !== c) return issue(i,'括号或规则块结束符不匹配')
      stack.pop()
      if (!grouped) {
        const error = finish()
        if (error) return error
        rules = top.rules
        part = ''
        start = -1
      }
    } else if (!grouped) {
      if (c === '{' || c === ';') {
        if (c === '{') {
          const selector = part.trim()
          if (!selector || selector === '@' || selector === ':' || singleRules.test(selector) ||
            /^,|,$/.test(selector)) return issue(start,'选择器或规则头无效')
          stack.push({kind:'block', at:i, close:'}', rules})
          rules = rules && groupRules.test(selector)
          count++
        } else {
          const error = finish()
          if (error) return error
          if (part.trim()) count++
        }
        part = ''
        start = -1
      } else if (start >= 0) part += c
    }
    if (stack.length > 256) return issue(i,'嵌套超过限制')
  }
  if (stack.length) return issue(stack.at(-1).at,'括号或规则块未闭合')
  if (part.trim()) return issue(start,'缺少规则块或分号')
  if (!count) return issue(0,'未发现样式规则')
}
