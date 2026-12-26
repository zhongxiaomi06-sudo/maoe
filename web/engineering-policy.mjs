import {allowed} from './project-files.mjs'
import {adapterFor} from './adapter-registry.mjs'
import {documentRoot,indexedDocument,validDocumentIndex} from './doc-index.mjs'

// A version digest grants no access to a model. A frozen, explicitly listed
// context is sent verbatim only after the host has inspected the entire text.
const metadata = /(?:^|\/)(?:app\.json|package(?:-lock)?\.json|tsconfig(?:\.[\w-]+)?\.json|(?:pnpm-lock|yarn\.lock|bun\.lock|npm-shrinkwrap)(?:\.[\w-]+)?|[^/]+\.config\.[\w-]+)$/i
const source = /\.(?:mjs|js|jsx|cjs|ts|mts|tsx|html|css|scss|less|md|json|py)$/
const tests = /(^|[./_-])(?:tests?|specs?|__tests__)(?:[./_-]|$)/i
export function policy(id,path,profile) {
  const adapter=adapterFor(id)
  const text=allowed(path)&&path.normalize()===path&&source.test(path)
  const protectedFile=!!adapter?.protectedPath(path)||metadata.test(path)||/\.d\.m?ts$/i.test(path)
  // Explicitly migrated document roots cannot double as a place to submit
  // scripts or tests. Only a scoped, approved context can select these names.
  const scoped=profile?.documentIndex!==undefined
  const permitted=!scoped||profile.id===id&&validDocumentIndex(profile)&&
    (!(documentRoot(profile,path)||/\.md$/.test(path))||indexedDocument(profile,path))
  const readable=permitted&&text&&!protectedFile
  return {
    external:readable, writable:readable&&!tests.test(path)&&!(scoped&&path.endsWith('.md')),
    validation:!readable?'local':/\.(?:jsx|tsx|less|scss|css|py|md)$/.test(path)?'static':'target'
  }
}
export const caps=Object.freeze({paths:64,base:60000,assembled:72000,file:48000,prompt:96000})
