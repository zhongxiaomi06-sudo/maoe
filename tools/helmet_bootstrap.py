"""One same-address startup replace, optionally followed by one pinned fragment replace."""

import json
import re
from hashlib import sha256

_ENTRY = "https://maoe.invalid/desktop/package/index.html"
_GUARD_SHA256 = "e834418bae61daac383e001fedfee73be3a34293985056f2b3d344661b9f520b"
_NAVIGATION = """  if(window.navigation)navigation.addEventListener('navigate',event=>{
    if(!event.hashChange){denied=true;event.preventDefault()}
  });"""

# Install independently in each world before any page script. Only the guard
# can cancel an event. Neither world inspects history state or parses a URL.
_WATCH = r"""
;(()=>{
  const entry='__ENTRY__',suffix=__SUFFIX__;
  let started=false,observed=false,open=false;
  __EXPOSE__
  const close=()=>{open=false};
  try{
    // Capture the browser's own accessors before a script can replace prototype
    // getters or Function.prototype.call. Event.isTrusted is unforgeable.
    const getter=(obj,key)=>Function.prototype.call.bind(
      Object.getOwnPropertyDescriptor(obj,key).get);
    const hash=getter(NavigateEvent.prototype,'hashChange');
    const type=getter(NavigateEvent.prototype,'navigationType');
    const user=getter(NavigateEvent.prototype,'userInitiated');
    const destination=getter(NavigateEvent.prototype,'destination');
    const same=getter(NavigationDestination.prototype,'sameDocument');
    const url=getter(NavigationDestination.prototype,'url');
    const doc=document,loc=window.location;
    const href=getter(loc,'href');
    const ready=getter(Document.prototype,'readyState');
    const loading=()=>{
      const state=ready(doc);
      return state==='loading'||state==='interactive'
    };
    const timing=performance.getEntriesByType('navigation');
    open=window.top===window&&window.opener===null&&timing.length===1&&
      timing[0].type==='navigate'&&loading()&&href(loc)===entry;
    for(const name of ['load','pagehide','pageshow'])addEventListener(name,close);
    for(const name of ['pointerdown','pointermove','pointerup','mousedown','mousemove',
      'mouseup','click','auxclick','dblclick','contextmenu','touchstart','touchmove',
      'touchend','wheel','keydown','keypress','keyup','beforeinput','input',
      'compositionstart','dragstart','drop','paste','cut','copy']){
      addEventListener(name,event=>{if(event.isTrusted){__INPUT__ close()}},
                       {capture:true,passive:true})
    }
    window.navigation.addEventListener('navigate',event=>{
      const eligible=open;
      close();
      try{
        if(event.isTrusted===true){
          const fragment=hash(event);
          if(fragment===true&&suffix===null){__FRAGMENT__ return}
          if(fragment===false&&eligible&&type(event)==='replace'&&user(event)===false&&
             document===doc&&loading()&&href(loc)===entry){
            const dest=destination(event);
            if(same(dest)===true&&url(dest)===(started?entry+suffix:entry)){
              __REMEMBER__
              // Only a successful first event can arm the optional second step.
              open=!started&&suffix!==null;
              started=true;
              observed=!open;
              return
            }
          }
        }
      }catch{}
      __REFUSE__
    },{capture:true,passive:__PASSIVE__})
  }catch{close();__UNSUPPORTED__}
})();
""".replace("__ENTRY__", _ENTRY)

_MONITOR = (
    _WATCH.replace("__EXPOSE__", """
      let input=false,prior=false,rejected=false;
      const seen=new WeakSet(),labels=new WeakMap();
      Object.defineProperties(globalThis,{
        desktopBootObserved:{value:()=>observed},
        desktopBootRejected:{value:()=>rejected},
        desktopBootReason:{value:event=>labels.get(event)},
        desktopBootEvent:{value:event=>seen.has(event)}
      });""")
    .replace("__INPUT__", "input=true;")
    .replace("__FRAGMENT__", "prior=true;")
    .replace("__REMEMBER__", "seen.add(event);")
    .replace("__REFUSE__", """
      rejected=true;
      try{
        if(event.isTrusted!==true)return;
        const kind=type(event),dest=destination(event);
        if(!same(dest)||(kind!=='replace'&&kind!=='push'))return;
        const phase=input?'INPUT':started?'NEXT':prior?'PRIOR':loading()?'EARLY':'LATE';
        const target=url(dest);
        const scope=target===entry?'SAME':target.startsWith(entry+'#')?'HASH':'OTHER';
        const verb=kind==='replace'?'REPLACE':'PUSH';
        labels.set(event,'POLICY_'+verb+'_'+phase+'_'+scope);
      }catch{}
    """)
    .replace("__PASSIVE__", "true")
    .replace("__UNSUPPORTED__", "rejected=true;")
)


def valid_fragment(fragment):
    return type(fragment) is str and re.fullmatch(r"#(?:/[a-z]{1,32}){3}", fragment) is not None


def _bind(script, fragment):
    if fragment is not None and not valid_fragment(fragment):
        raise ValueError("RUNNER")
    return script.replace("__SUFFIX__", json.dumps(fragment))


def monitor(fragment=None):
    return _bind(_MONITOR, fragment)


MONITOR = monitor()


def guard(original, entry, fragment=None):
    """Reject drift in the approved guard instead of adapting a similar listener."""
    if (type(entry) is not str or entry != _ENTRY or type(original) is not str
            or original.count(_NAVIGATION) != 1
            or sha256(original.encode("utf-8")).hexdigest() != _GUARD_SHA256):
        raise ValueError("RUNNER")
    replacement = (
        _WATCH.replace("__EXPOSE__", """
          Object.defineProperty(window,'__maoeBootObserved',{get:()=>observed});
          const prevent=Function.prototype.call.bind(Event.prototype.preventDefault);""")
        .replace("__INPUT__", "")
        .replace("__FRAGMENT__", "")
        .replace("__REMEMBER__", "")
        .replace("__REFUSE__", "denied=true;prevent(event)")
        .replace("__PASSIVE__", "false")
        .replace("__UNSUPPORTED__", "denied=true;\n" + _NAVIGATION)
    )
    return original.replace(_NAVIGATION, _bind(replacement, fragment), 1)
