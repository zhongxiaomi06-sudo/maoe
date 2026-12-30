"""Passive labels for an existing refusal in the isolated desktop monitor."""

BOOT_CODES = frozenset(
    f"POLICY_{verb}_{phase}_{scope}"
    for verb in ("REPLACE", "PUSH")
    for phase in ("EARLY", "LATE", "NEXT", "INPUT", "PRIOR")
    for scope in ("SAME", "HASH", "OTHER")
)

CODES = BOOT_CODES | frozenset({
    "POLICY_CSP_CONNECT", "POLICY_CSP_SCRIPT", "POLICY_CSP_FONT", "POLICY_CSP_STYLE",
    "POLICY_CSP_IMAGE", "POLICY_CSP_WORKER", "POLICY_CSP_OTHER",
    "POLICY_HISTORY", "POLICY_TRAVERSE", "POLICY_NAVIGATION", "POLICY_LINK",
})

# Only append in the isolated world. The controller decides whether a refusal occurred.
MONITOR = r"""
;(()=>{
  let first=null;
  const record=code=>{if(first===null)first=code};
  const passive={capture:true,passive:true};
  addEventListener('securitypolicyviolation',event=>{
    if(!event.isTrusted)return;
    switch(event.effectiveDirective){
      case 'connect-src':return record('POLICY_CSP_CONNECT');
      case 'script-src':case 'script-src-elem':case 'script-src-attr':
        return record('POLICY_CSP_SCRIPT');
      case 'font-src':return record('POLICY_CSP_FONT');
      case 'style-src':case 'style-src-elem':case 'style-src-attr':
        return record('POLICY_CSP_STYLE');
      case 'img-src':return record('POLICY_CSP_IMAGE');
      case 'worker-src':return record('POLICY_CSP_WORKER');
      default:return record('POLICY_CSP_OTHER');
    }
  },passive);
  globalThis.navigation?.addEventListener('navigate',event=>{
    if(!event.isTrusted)return;
    if(globalThis.desktopBootEvent?.(event)===true)return;
    const reason=globalThis.desktopBootReason?.(event);
    if(reason)return record(reason);
    if(event.hashChange)return;
    // A push or replace alone can also be a cross-document navigation.
    const type=event.navigationType;
    if(type==='traverse')return record('POLICY_TRAVERSE');
    if((type==='push'||type==='replace')&&event.destination?.sameDocument===true)
      return record('POLICY_HISTORY');
    record('POLICY_NAVIGATION')
  },passive);
  addEventListener('click',event=>{
    // The original guard covers programmatic link activation too.
    const link=event.target?.closest?.('a,area');
    if(link&&(link.target||link.hasAttribute('download')||
        (link.hasAttribute('href')&&!link.getAttribute('href').startsWith('#'))))
      record('POLICY_LINK')
  },passive);
  Object.defineProperty(globalThis,'desktopDenial',{value:()=>first});
})();
"""
