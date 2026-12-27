// Only serialized into the pinned, isolated TypeScript parser. The caller
// supplies UTF-16 offsets of complete decimal tokens, never a pattern.
// This recognizes a restricted GLSL context, not full shader compilation.
export function shaderDecimals(ts,file,offsets){
  const pending=new Set(offsets)
  function inspect(node,parent){
    if(!ts.isNoSubstitutionTemplateLiteral(node)&&!ts.isStringLiteral(node))return
    const left=node.getStart(file)+1
    const raw=file.text.slice(left,node.end-1)
    // No substitutions, escapes or line splicing. Keep offsets stable
    // across CRLF and non-BMP characters without interpreting literal text.
    if(raw.includes('\\'))return
    const lines=raw.replace(/\/\/[^\r\n]*|\/\*[\s\S]*?(?:\*\/|$)/g,
      match=>' '.repeat(match.length))
    const code=lines.replace(/#[^\r\n]*/g,match=>' '.repeat(match.length))
    if(/["'\x60]/.test(code))return
    const name=parent?.name?.text??parent?.tag?.text??''
    const named=/(?:shader|glsl|vert|frag|^vs|^fs)$/i.test(name)
    const builtin=/\b(?:gl_Position|gl_FragColor|gl_FragDepth|gl_FragCoord|gl_PointSize)\b/.test(code)
    const main=/\bvoid\s+main\s*\(\s*(?:void\s*)?\)\s*\{/.test(code)
    const typed=/\b(?:float|vec[234]|mat[234])\s+[a-zA-Z_]\w*\s*[=(;]/.test(code)
    if(!(main&&(builtin||named&&typed)))return
    // Only standalone numerical operands, never a phone-like integer,
    // prose after a terminator or a sequence inside an identifier.
    const operand=/(?:[=(,+*/?:<>!-]|\breturn\b)\s*((?:\d{1,8})?\.1[3-9]\d{9}(?:[eE][+-]?\d{1,3})?[fF]?)(?=\s*[,;)+*/?:<>-])/g
    for(const match of code.matchAll(operand))
      pending.delete(left+match.index+match[0].length-match[1].length)
    // The only permitted macro form is a single scalar literal.
    const scalar=/^[ \t]*#[ \t]*define[ \t]+[A-Za-z_]\w*[ \t]+[+-]?((?:\d{1,8})?\.1[3-9]\d{9}(?:[eE][+-]?\d{1,3})?[fF]?)(?=[ \t]*$)/gm
    for(const match of lines.matchAll(scalar))
      pending.delete(left+match.index+match[0].length-match[1].length)
  }
  function visit(node,parent){
    if(!pending.size)return
    inspect(node,parent)
    ts.forEachChild(node,child=>visit(child,node))
  }
  visit(file)
  return pending.size===0
}
