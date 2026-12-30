"""One in-memory, offline load of a controller-verified host bundle. No scene calls."""

import asyncio
import base64
import hashlib
import re

import engineering_ui as ui
import helmet_browser as desktop

_PAGE = "https://world.invalid/check.html"
_SCRIPT = "https://world.invalid/host.js"
_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,79}", re.ASCII)
CODES = frozenset({
    "HOST_ROLES", "HOST_HASH", "HOST_SIZE", "HOST_POLICY", "HOST_NAMESPACE",
    "HOST_ACCESSORS", "HOST_CONSTANT", "HOST_CLASS", "HOST_FACTORY", "HOST_SAMPLE",
    "HOST_TIMEOUT", "HOST_BROWSER",
})
_SUCCESS = dict(requests=2, workers=0, graphics=0, exports=3, fields=3, factoryArity=1,
                frozen=True, accessors=True, closed=True, called=False)


def validate_roles(roles):
    if not (type(roles) is list and len(roles) == 3 and
            all(type(k) is str and _NAME.fullmatch(k) and
                k not in {"__proto__", "prototype", "constructor", "__esModule", "default"} for k in roles) and
            len(set(roles)) == 3):
        raise ValueError("HOST_ROLES")


def validate(sample):
    if not (type(sample) is dict and sample.keys() == _SUCCESS.keys() and
            all(type(sample[k]) is type(v) and sample[k] == v for k, v in _SUCCESS.items())):
        raise ValueError("HOST_SAMPLE")


def _check(body, sha, roles):
    validate_roles(roles)
    if type(body) is not bytes or not 0 < len(body) <= 16_000_000:
        raise ValueError("HOST_SIZE")
    if type(sha) is not str or hashlib.sha256(body).hexdigest() != sha:
        raise ValueError("HOST_HASH")


def _resources(sha):
    integrity = "sha256-" + base64.b64encode(bytes.fromhex(sha)).decode("ascii")
    html = ('<!doctype html><meta charset="utf-8"><title>Host</title>'
            f'<script integrity="{integrity}" src="/host.js"></script>')
    headers = ui.headers(html)
    headers["Content-Security-Policy"] = (
        "default-src 'none'; sandbox allow-scripts allow-same-origin; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; frame-src 'none'; "
        "object-src 'none'; worker-src 'none'; connect-src 'none'; "
        f"script-src '{integrity}'; script-src-attr 'none'"
    )
    return html, headers


# Install before the script, capturing the reflection primitives in a private closure.
# Reading a capability flag is harmless. Requesting a device or context is not.
_POLICY = r"""(() => {
  const desc=Object.getOwnPropertyDescriptor, own=Object.hasOwn, proto=Object.getPrototypeOf;
  const frozen=Object.isFrozen, keys=Reflect.ownKeys, safe=Number.isSafeInteger;
  const apply=Reflect.apply, source=Function.prototype.toString;
  let bad=false;
  const mark=()=>{bad=true};
  function deny(){mark();throw new Error("DENIED")}
  function pin(obj,key,value=deny){
    if(obj)Object.defineProperty(obj,key,{value,configurable:false,writable:false});
  }
  for(const event of ["securitypolicyviolation","error","unhandledrejection","hashchange",
                      "popstate","pagehide"])addEventListener(event,mark,true);
  window.navigation?.addEventListener("navigate",mark,true);
  for(const key of ["pushState","replaceState","go","back","forward"])pin(History.prototype,key);
  for(const key of ["fetch","XMLHttpRequest"])pin(window,key);
  pin(URL,"createObjectURL");
  pin(window.ServiceWorkerContainer?.prototype,"register");
  pin(HTMLCanvasElement.prototype,"getContext");
  pin(window.OffscreenCanvas?.prototype,"getContext");
  pin(window.GPU?.prototype,"requestAdapter");
  pin(window.GPUAdapter?.prototype,"requestDevice");
  for(const k of ["Module","Instance","compile","compileStreaming","instantiate",
                  "instantiateStreaming"])pin(window.WebAssembly,k);

  const data=d=>d!==undefined&&own(d,"value");
  const clean=()=>!bad&&window.__maoeDenied===false;
"""
_PROBE = _POLICY + r"""  function inspect(names){
    if(!clean())return "HOST_POLICY";
    const slot=desc(window,"MAOECore");
    if(!data(slot)||slot.writable||slot.configurable||slot.enumerable)return "HOST_NAMESPACE";
    const ns=slot.value;
    if(!ns||typeof ns!=="object"||proto(ns)!==null||!frozen(ns)||keys(ns).length!==3)
      return "HOST_NAMESPACE";
    // Read only the enumerable, non-configurable getters emitted by the linker.
    // No method of the values returned by those getters is invoked.
    for(let i=0;i<3;i++){
      const d=desc(ns,names[i]);
      if(!d||!d.enumerable||d.configurable||d.set!==undefined||typeof d.get!=="function"||
         apply(source,d.get,[])!=="()=>__maoeLinkRaw[key]")return "HOST_ACCESSORS";
    }
    const record=ns[names[0]],cls=ns[names[1]],factory=ns[names[2]];
    if(!record||typeof record!=="object")return "HOST_CONSTANT";
    const fields=keys(record);
    if(fields.length!==3)return "HOST_CONSTANT";
    for(let i=0;i<3;i++){
      const key=fields[i];
      if(typeof key!=="string")return "HOST_CONSTANT";
      const d=desc(record,key);
      if(!data(d)||!safe(d.value)||d.value<=0)return "HOST_CONSTANT";
    }
    if(typeof cls!=="function")return "HOST_CLASS";
    const cp=desc(cls,"prototype");
    if(!data(cp)||cp.writable||!cp.value||typeof cp.value!=="object")return "HOST_CLASS";
    if(typeof factory!=="function")return "HOST_FACTORY";
    const fp=desc(factory,"prototype"),arity=desc(factory,"length");
    if(!data(fp)||!fp.writable||!fp.value||typeof fp.value!=="object"||fp.value===cp.value||
       !data(arity)||arity.value!==1)return "HOST_FACTORY";
    return clean()?"OK":"HOST_POLICY";
  }
  pin(window,"__maoeHostProbe",inspect);
})()"""


async def _drive(browser, body, sha, roles):
    _check(body, sha, roles)
    result = await _page(browser, body, sha, roles, _PROBE)
    if result != "OK":
        raise ValueError(result if type(result) is str and result in CODES else "HOST_SAMPLE")


async def _page(browser, body, sha, roles, observation):
    html, headers = _resources(sha)
    expected = ((_PAGE, "document", "text/html; charset=utf-8", html),
                (_SCRIPT, "script", "text/javascript; charset=utf-8", body))
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False)
    seen, finished, visits = [], [], []
    denied = False

    def deny(*_):
        nonlocal denied
        denied = True

    async def socket(ws):
        deny()
        await ws.close()

    async def dialog(box):
        deny()
        await box.dismiss()

    async def route(r):
        req = r.request
        if not denied and len(seen) < len(expected):
            address, kind, mime, data = expected[len(seen)]
            if (req.method == "GET" and req.url == address and req.resource_type == kind and
                    req.frame == page.main_frame and req.redirected_from is None and
                    req.is_navigation_request() == (kind == "document")):
                seen.append(address)
                await r.fulfill(content_type=mime, headers=headers, body=data)
                return
        deny()
        await r.abort()

    try:
        await ctx.add_init_script(script=ui.GUARD + ";\n" + observation)
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        ctx.on("requestfailed", deny)
        ctx.on("requestfinished", lambda req: finished.append(req.url))
        ctx.on("serviceworker", deny)
        page = await ctx.new_page()
        ctx.on("page", deny)
        page.on("framenavigated", lambda frame: visits.append(frame.url))
        page.on("dialog", dialog)
        for event in ("worker", "frameattached", "pageerror", "popup", "download",
                      "filechooser", "websocket", "crash"):
            page.on(event, deny)
        page.on("console", lambda m: deny() if m.type == "error" else None)
        await page.goto(_PAGE, wait_until="load", timeout=15000)
        await asyncio.sleep(0.1)
        result = await page.evaluate("names => window.__maoeHostProbe(names)", roles)
        if (page.url != _PAGE or len(page.frames) != 1 or page.workers or len(ctx.pages) != 1
                or ctx.service_workers):
            deny()
    finally:
        await asyncio.wait_for(ctx.close(), timeout=10)
    if (denied or visits != [_PAGE] or seen != [_PAGE, _SCRIPT] or
            sorted(finished) != sorted(seen)):
        raise ValueError("HOST_POLICY")
    return result


async def run(body, sha, roles):
    """Require a closed, clean browser before producing any positive receipt."""
    _check(body, sha, roles)
    names = roles.copy()
    loop = asyncio.get_running_loop()
    prior, failed = loop.get_exception_handler(), False

    def failure(*_):
        nonlocal failed
        failed = True

    loop.set_exception_handler(failure)
    try:
        async with desktop._browser(raster_2d=True) as browser:
            await asyncio.wait_for(_drive(browser, body, sha, names), timeout=35)
        if failed:
            raise ValueError("HOST_BROWSER")
    except TimeoutError:
        raise ValueError("HOST_TIMEOUT") from None
    except Exception as exc:
        code = exc.args[0] if type(exc) is ValueError and len(exc.args) == 1 else None
        raise ValueError(code if type(code) is str and code in CODES else "HOST_BROWSER") from None
    finally:
        loop.set_exception_handler(prior)
    return _SUCCESS.copy()
