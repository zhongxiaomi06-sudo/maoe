import ts from 'typescript'

const fail=()=>{throw new Error('STORY_AST')}
const bad=new Set(['__proto__','prototype','constructor','$line','$asset'])

export function constant(source,name){
  try{
    const sf=ts.createSourceFile('story.ts',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TS)
    if(sf.parseDiagnostics.length)fail()
    const ds=sf.statements.filter(s=>ts.isVariableStatement(s)&&(ts.getCombinedModifierFlags(s)&ts.ModifierFlags.Export)&&(s.declarationList.flags&ts.NodeFlags.Const))
    if(ds.length!==1||ds[0].declarationList.declarations.length!==1)fail()
    const d=ds[0].declarationList.declarations[0]
    if(!ts.isIdentifier(d.name)||d.name.text!==name||!d.initializer)fail()
    const read=(n,depth)=>{
      if(depth>40)fail()
      if(ts.isStringLiteral(n))return n.text
      if(ts.isNumericLiteral(n)){const v=Number(n.text);if(!Number.isFinite(v))fail();return v}
      if(ts.isPrefixUnaryExpression(n)&&n.operator===ts.SyntaxKind.MinusToken&&ts.isNumericLiteral(n.operand)){const v=-Number(n.operand.text);if(!Number.isFinite(v))fail();return v}
      if(n.kind===ts.SyntaxKind.TrueKeyword)return true
      if(n.kind===ts.SyntaxKind.FalseKeyword)return false
      if(n.kind===ts.SyntaxKind.NullKeyword)return null
      if(ts.isArrayLiteralExpression(n))return n.elements.map(e=>read(e,depth+1))
      if(ts.isObjectLiteralExpression(n)){
        const o=Object.create(null),keys=new Set()
        for(const p of n.properties){
          if(!ts.isPropertyAssignment(p)||(!ts.isIdentifier(p.name)&&!ts.isStringLiteral(p.name)))fail()
          const k=p.name.text
          if(bad.has(k)||keys.has(k))fail()
          keys.add(k);o[k]=read(p.initializer,depth+1)
        }
        Object.defineProperty(o,'$line',{value:sf.getLineAndCharacterOfPosition(n.getStart(sf)).line+1})
        return o
      }
      if(ts.isCallExpression(n)&&ts.isIdentifier(n.expression)&&n.expression.text==='asset'&&n.arguments.length===1&&ts.isStringLiteral(n.arguments[0])){
        const s=n.arguments[0].text
        if(!/^[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)*\.(?:png|webp|jpg)$/.test(s)||s.split('/').includes('..'))fail()
        return Object.freeze({$asset:s})
      }
      fail()
    }
    return read(d.initializer,1)
  }catch{fail()}
}

export function refNames(obj){
  const out=[]
  const walk=v=>{
    if(!v||typeof v!=='object')return
    if(typeof v.$asset==='string')out.push(v.$asset)
    for(const x of Object.values(v))walk(x)
  }
  walk(obj)
  return out
}
