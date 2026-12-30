"""Synthetic event checks with the existing guard and monitor, without a browser."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engineering_ui import GUARD  # noqa: E402
from helmet_browser import _MONITOR  # noqa: E402
from helmet_policy import CODES, MONITOR  # noqa: E402

HARNESS = r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
const unseen=()=>{throw Error('Unexpected access')};
function check(events,code,denied=true,prevented=0){
  assert.ok(code===null||codes.includes(code));
  for(const enabled of [false,true]){
    const listeners=new Map();
    let stops=0;
    function addEventListener(type,fn,options){
      if(!listeners.has(type))listeners.set(type,[]);
      listeners.get(type).push(fn)
    }
    const navigation={addEventListener};
    const main={navigator:{},navigation,addEventListener};
    main.window=main;
    const isolated={navigation,addEventListener,document:{querySelector:()=>null},
      MutationObserver:class{observe(){}}};
    vm.runInNewContext(guard,main);
    vm.runInNewContext(original+(enabled?monitor:''),isolated);
    if(enabled)assert.equal(isolated.desktopDenial(),null);
    else assert.equal(isolated.desktopDenial,undefined);
    for(const [type,detail] of events){
      const event={isTrusted:true,preventDefault(){stops++},...detail};
      for(const key of ['blockedURI','documentURI','sample','sourceFile','originalPolicy'])
        Object.defineProperty(event,key,{get:unseen});
      for(const fn of listeners.get(type))fn(event)
    }
    assert.equal(main.__maoeDenied,denied);
    assert.equal(stops,prevented);
    assert.equal(main.desktopDenial,undefined);
    if(enabled)assert.equal(isolated.desktopDenial(),code)
  }
}
const csp=effectiveDirective=>['securitypolicyviolation',{effectiveDirective}];
const navigate=(navigationType,sameDocument,hashChange=false)=>['navigate',{
  navigationType,hashChange,destination:{sameDocument,get url(){return unseen()}}
}];
"""


class Policy(unittest.TestCase):
    def exercise(self, cases):
        scripts = [GUARD, _MONITOR.replace("__OUTPUT_SELECTOR__", "null"), MONITOR, sorted(CODES)]
        source = "const [guard,original,monitor,codes]=" + json.dumps(scripts) + ";\n"
        subprocess.run(
            ["node", "--input-type=commonjs", "-"], input=(source + HARNESS + cases).encode(),
            cwd=HERE, env={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "HOME": ""},
            timeout=10, capture_output=True, check=True,
        )

    def test_csp_groups_and_first_cause_only(self):
        self.assertIsInstance(CODES, frozenset)
        self.exercise("""
check([],null,false);
for(const [directive,group] of [
  ['connect-src','CONNECT'],['img-src','IMAGE'],['font-src','FONT'],['worker-src','WORKER'],
  ['script-src','SCRIPT'],['script-src-elem','SCRIPT'],['script-src-attr','SCRIPT'],
  ['style-src','STYLE'],['style-src-elem','STYLE'],['style-src-attr','STYLE'],
  ['default-src','OTHER'],['__proto__','OTHER']
])check([csp(directive)],'POLICY_CSP_'+group);
check([csp('connect-src'),navigate('reload',false)],'POLICY_CSP_CONNECT',true,1);
check([['securitypolicyviolation',{isTrusted:false,effectiveDirective:'font-src'}]],null);
""")

    def test_traversal_history_and_hash_navigation(self):
        self.exercise("""
for(const kind of ['push','replace']){
  check([navigate(kind,true)],'POLICY_HISTORY',true,1);
  check([navigate(kind,false)],'POLICY_NAVIGATION',true,1);
  check([navigate(kind,true,true)],null,false)
}
check([navigate('traverse',true)],'POLICY_TRAVERSE',true,1);
check([navigate('reload',false)],'POLICY_NAVIGATION',true,1);
""")

    def test_links_include_programmatic_activation_but_leave_fragments_alone(self):
        self.exercise("""
const click=(hash,download=false,target=false)=>['click',{isTrusted:false,target:{
  closest:()=>({target,hasAttribute:key=>key==='href'||download,
    getAttribute:()=>({startsWith:marker=>hash&&marker==='#'})})
}}];
check([click(true)],null,false);
for(const event of [click(false),click(true,true),click(true,false,true)])
  check([event],'POLICY_LINK',true,1);
""")


if __name__ == "__main__":
    unittest.main()
