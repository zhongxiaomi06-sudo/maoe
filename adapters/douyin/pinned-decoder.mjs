// npm meshoptimizer 0.20.0, meshopt_decoder.js. Reference obtained after
// verifying the npm release's SHA-512. Only byte offsets are omitted in the
// AST digest. Source comments, raw literals, directives and the Wasm payload
// remain pinned. No project bytes are modified, executed here or exported.
import {createHash} from 'node:crypto'
import {parse} from '../../web/node_modules/acorn/dist/acorn.mjs'
const expected='6fb69a9d9c5c3c855b49687d530cde43a67e2d71249e6133b44b66c19b547fc7'
const visit=(node,fn)=>{
  if(!node||typeof node!=='object')return
  if(node.type==='Identifier')fn(node)
  for(const child of Object.values(node))visit(child,fn)
}
export function publicDecoder(text){
  try{
    if(!text.startsWith('// This file is part of meshoptimizer')||text.length>32768||
       /[^\x09\x0a\x0d\x20-\x7e]|\\[xu]|\\\r?\n/.test(text))return false
    const comments=[]
    const tree=parse(text,{ecmaVersion:2022,sourceType:'script',onComment:comments})
    const body=tree.body[0].declarations[0].init.callee.body.body
    for(const [fn,at] of [[9,3],[16,4]]){
      // The second independent loop in each of two functions may have
      // a fresh local counter, never an argument, binding or global in use.
      const scope=body[fn],loop=scope.body.body[at],counter=loop.init.declarations[0].id.name
      if(counter==='i')continue
      if(!/^[a-z][a-z0-9]{0,7}$/.test(counter))return false
      const changed=new Set()
      let count=0,invalid=false
      visit(scope,n=>{if(n.name===counter)count++})
      visit(loop,n=>{
        if(n.name==='i')invalid=true
        if(n.name===counter)changed.add(n)
      })
      if(invalid||changed.size!==count||!count)return false
      for(const n of changed)n.name='i'
    }
    const shape=JSON.stringify([tree,comments],(k,v)=>k==='start'||k==='end'?undefined:v)
    return createHash('sha256').update(shape).digest('hex')===expected
  }catch{return false}
}
