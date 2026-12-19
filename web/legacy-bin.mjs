// Only for replaying the 003–005 host contracts. Never used by the Web plugin.
import {homedir} from 'node:os'
import {join} from 'node:path'
import {realpathSync} from 'node:fs'
import {createRequire} from 'node:module'

const archived = join(homedir(),'.local/share/maoe/dsh-0.1.1-rc.2/lib/bin.js')
function legacyExecutable(){
  if(process.env.DSH_LEGACY_BIN)return process.env.DSH_LEGACY_BIN
  for(const path of [archived,process.env.DSH_BIN,'/opt/homebrew/bin/dsh']){
    if(!path)continue
    try{
      const pkg=createRequire(realpathSync(path))('@deepseek-ai/dsh/package.json')
      if(pkg.version==='0.1.1-rc.2')return path
    }catch{}
  }
  return archived
}
export const legacyBin=legacyExecutable()
