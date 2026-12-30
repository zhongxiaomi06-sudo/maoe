import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
const deps=createRequire(new URL('../tools/spatial/package.json',import.meta.url))
const {build,transform}=deps('esbuild')
const check=(ok,code)=>{if(!ok)throw Object.assign(Error(code),{code})}
const base64=bytes=>bytes.toString('base64')
const literal=val=>JSON.stringify(val).replaceAll('<','\\u003c')
const scriptHash=val=>"'sha256-"+createHash('sha256').update(val).digest('base64')+"'"

// Only trusted, pinned libraries go through the module resolver. Author
// code is syntax checked in isolation. It never runs in the Node host.
export async function packageScene({text,bg,glb,take}){
  const code=text.trim().replace(/^```(?:javascript|js)?\s*/i,'').replace(/\s*```$/,'')
  // The SVG namespace is a DOM identifier, not a remote asset. JavaScript
  // declarations use lowercase function, unlike the Function constructor.
  const inspected=code.replace(/(createElementNS\(\s*)['"]http:\/\/www\.w3\.org\/2000\/svg['"]\s*,/g,'$1"svg",')
  check(code.length<96000&&!/\bFunction\b/.test(inspected)&&
    !/<\/script|\b(?:import|export|fetch|XMLHttpRequest|WebSocket|Worker|eval|location|open|require|document\.cookie|localStorage|sessionStorage|indexedDB|sendBeacon|postMessage)\b|https?:\/\//i.test(inspected),'DRAFT_DENIED')
  const libraries=await build({stdin:{contents:`
    import * as THREE from 'three'
    import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
    import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'
    globalThis.MAOE_LIB={THREE,GLTFLoader,RoomEnvironment}
  `,resolveDir:fileURLToPath(new URL('../tools/spatial/',import.meta.url))},bundle:true,format:'iife',write:false,minify:true,legalComments:'none'})
  const js=await transform('(async({THREE,GLTFLoader,RoomEnvironment},BACKDROP,MODEL,VOICE,LINE)=>{\n'+code+'\n})',
    {target:'es2022',loader:'js',legalComments:'none',treeShaking:false})
  const src=libraries.outputFiles[0].text+'\n;('+js.code.trim().replace(/;$/,'')+')(globalThis.MAOE_LIB,'+
    literal('data:image/png;base64,'+base64(bg))+',Uint8Array.from(atob("'+base64(glb)+'"),c=>c.charCodeAt(0)).buffer,'+
    literal('data:audio/'+(take.format==='mp3'?'mpeg':'wav')+';base64,'+base64(take.bytes))+','+literal(take.text)+');'
  check(!/<\/script/i.test(src),'DRAFT_DENIED')
  const csp="default-src 'none'; img-src data: blob:; media-src data: blob:; connect-src blob: data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; script-src "+scriptHash(src)
  return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta http-equiv="Content-Security-Policy" content="'+csp+'"><title>三维预览</title><body><script>'+src+'</script></body></html>'
}

export function applyEdits(source,changes){
  check(Array.isArray(changes)&&changes.length>0&&changes.length<=18,'INVALID_EDITS')
  let result=source
  for(const item of changes){
    check(Array.isArray(item)&&item.length===2&&item.every(s=>typeof s==='string'&&s.length>0&&s.length<=2200),'INVALID_EDITS')
    const [before,after]=item
    check(before!==after&&source.split(before).length===2&&result.split(before).length===2,'INVALID_CONTEXT')
    result=result.replace(before,()=>after)
  }
  return result
}
