import {join,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {registration} from '../web/lab-entry.mjs'
import {insist} from '../web/studio-delegate.mjs'

// Verify again from the controller before allowing an isolated compile.
// A caller inside a project checkout cannot attest its own tree.
const checkRelease=`import sys
sys.path.insert(0,'tools')
import lab
key,release,expected=sys.argv[1:]
folder,tool,home,record=lab.binding(key)
lab.check(str(home)==expected and lab.linked(key,record),'SCOPE')
lab.installed_release(release)
lab.verified_tool(tool,record,release)
`
export async function buildRelease(lab,release,signal){
  insist(lab&&!lab.staging,'SCOPE')
  const controller=fileURLToPath(new URL('../tools',import.meta.url))
  const loc=dirname(controller)
  const home=process.env.HOME,owner=dirname(dirname(dirname(home)))
  const binding=await registration(join(dirname(home),'binding.json'))
  insist(binding.controller===loc&&home===join(owner,'.maoe-labs',lab.id,'home')&&
    !loc.startsWith(join(owner,'.maoe-labs')+'/')&&/^[a-f0-9]{40}$/.test(release),'SCOPE')
  const verifyRelease=async()=>{
    try{
      await promisify(execFile)('/usr/bin/python3',['-IB','-c',checkRelease,lab.id,release,home],
        {cwd:loc,signal,timeout:30000,env:{HOME:owner,PATH:'/usr/bin:/bin',GIT_OPTIONAL_LOCKS:'0',
          GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_ALLOW_PROTOCOL:'',
          GIT_NO_LAZY_FETCH:'1',GIT_TERMINAL_PROMPT:'0',GIT_CONFIG_COUNT:'2',
          GIT_CONFIG_KEY_0:'core.fsmonitor',GIT_CONFIG_VALUE_0:'false',
          GIT_CONFIG_KEY_1:'core.hooksPath',GIT_CONFIG_VALUE_1:'/dev/null'}})
    }catch{insist(false,'CONTROLLER_CHANGED')}
  }
  return {home,owner,verifyRelease}
}
