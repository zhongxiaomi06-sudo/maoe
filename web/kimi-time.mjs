// The host grants code authoring. A caller cannot request more time via JSON.
export const STUDIO_CODE_ORDER = Symbol('Studio code generation over a private channel')
export const KIMI_CODE_MS = 25 * 60_000
// Leave time for CLI version checks, usage verification and private workspace cleanup.
export const KIMI_HOST_MS = KIMI_CODE_MS + 30_000

export function kimiEdit({tools}) {
  return Array.isArray(tools) && tools.some(tool => tool?.name === 'write_file')
}
