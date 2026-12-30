"""Observe exactly one local print request. No export permission in ordinary browsers."""

import asyncio
import hashlib
import json
from urllib.parse import unquote

import engineering_ui
import helmet_browser as desktop
import helmet_print_pixels as pixels

_DIGEST = "e87e550794322e574a1fda0c1549a3c70dae5a93d9113417a429016838eab8cb"
_ENTRY = desktop._SUBDIRECTORY + "index.html"
_SELECT_FAILURES = frozenset({
    "STATE", "INPUT_COUNT", "INPUT_TARGET", "TREE", "BUTTON", "TRACE",
    "MARK_COUNT", "MARK_OWNER", "MARK_MISSING", "MARK_DUPLICATE", "MARK_HIDDEN",
    "MARK_MULTIPLE", "MARK_ACTIVE", "COUNT", "LINES", "TILE_HIT", "SAVE_HIT",
})

# Observe a detached anchor, which a document click listener never sees. Never
# delegate a programmatic anchor click to Chrome, even when the image is valid.
_CAPTURE = r"""
;(()=>{
  const topPage=self===top, props=Object.defineProperty;
  let clicked=0, uri=null, invalid=false;
  const bad=()=>{invalid=true;throw new DOMException("Denied","SecurityError")};
  const protect=(o,k,v)=>props(o,k,{value:v,writable:false,configurable:false});
  for(const k of ['share','canShare'])protect(navigator,k,undefined);
  protect(navigator,'clipboard',undefined);
  const anchor=HTMLAnchorElement.prototype, read=Element.prototype.getAttribute;
  const get=(a,k)=>Reflect.apply(read,a,[k]);
  protect(anchor,'click',function(){
    const value=get(this,'href');
    if(!topPage||++clicked!==1||!armed||!document.body.matches(__EXPORT__)||
       this.ownerDocument!==document||!get(this,'download')||get(this,'target')||
       typeof value!=='string'||value.length>12583000||
       !value.startsWith('data:image/png;base64,'))return bad();
    uri=value;
  });
  let armed=false;
  addEventListener('click',e=>{
    if(e.isTrusted&&e.target?.closest?.(__BUTTON__))armed=true
  },true);
  if(topPage)protect(window,'__maoePrintCapture',()=>({invalid,clicked,uri}));
})()
"""

# This monitor lives in an isolated main-frame world. A page cannot replace
# its DOM methods or hand the controller any JS objects from the game.
_MONITOR = r"""
(cfg=>{
 const {fit:f,spec:s}=cfg;
 const one=(selector,root=document)=>{
   const list=root.querySelectorAll(selector);
   if(list.length!==1)throw Error();
   return list[0]
 };
 const seen=e=>e.checkVisibility({opacityProperty:true,visibilityProperty:true})&&
   e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0;
 const panel=one(f.panel),bar=one(f.toolbar),button=one(s.save),grid=one(f.grid);
 const exporting=()=>document.body.matches(f.accents.exporting);
 const cells=()=>Array.from(grid.querySelectorAll(f.cell));
 const tile=cells()[s.cell-1];
 const rect=e=>{
   const {x,y,width,height}=e.getBoundingClientRect();
   return [x,y,width,height]
 };
 const center=e=>{
   const [x,y,w,h]=rect(e),cx=x+w/2,cy=y+h/2;
   if(!(e instanceof HTMLButtonElement)||e.matches(':disabled')||!seen(e)||
     w<4||h<4||!e.contains(document.elementFromPoint(cx,cy)))throw Error();
   return [cx,cy]
 };
 const sha=async el=>{
   if(!seen(el))throw Error();
   const bytes=new TextEncoder().encode(el.innerText);
   if(bytes.length>512)throw Error();
   const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
   return Array.from(hash,v=>v.toString(16).padStart(2,'0')).join('')
 };
 let presses=0,invalid=false,box=null,attached=0,removed=0,frame=null,cloned=false;
 let missedTile=false;
 const privateNodes='input,textarea,select,[contenteditable],[data-private],'+
   'object,embed,[role="textbox"],[role="searchbox"]';
 const beforeButton=button.innerHTML;
 const checkClone=()=>{
   if(!frame||!frame.isConnected)return;
   try{
     const doc=frame.contentDocument;
     // document.write into the blank clone inherits its creator's URL in Chrome.
     // No src, srcdoc, document request, or frame navigation is permitted.
     if(!doc||!['about:blank',location.href].includes(doc.URL)||
        frame.hasAttribute('src')||frame.hasAttribute('srcdoc')||
        doc.querySelector('script,iframe,'+privateNodes))
       invalid=true;
     if(doc?.body?.matches(f.accents.exporting)&&doc.querySelector(f.panel)){
       const [,,w,h]=rect(one(f.panel,doc));
       cloned=doc.fonts.status==='loaded'&&box?.[0]===2*Math.ceil(w)&&box?.[1]===2*Math.ceil(h);
       if(cloned&&f.roundPrint){
         const grid=one(f.grid,doc),cell=grid.querySelectorAll(f.cell)[s.cell-1];
         const stamp=one(f.accents.mark,cell);
         cloned=seen(stamp)&&stamp.parentElement===cell&&stamp.offsetHeight>0&&
           Math.abs(stamp.offsetWidth-stamp.offsetHeight)<=1&&
           Math.abs(stamp.offsetHeight-cell.clientHeight*.64)<=2
       }
     }
   }catch{invalid=true}
 };
 const observer=new MutationObserver(mutations=>{
   for(const m of mutations){
     for(const node of m.addedNodes){
       if(node.nodeType!==1)continue;
       if(node.matches('iframe')){
         frame=node;
         if(++attached!==1||presses!==2||!exporting()||!box||
           !node.matches('iframe.html2canvas-container')||
           node.hasAttribute('src')||node.hasAttribute('srcdoc'))invalid=true;
         checkClone()
       }else if(node.querySelector('iframe'))invalid=true;
     }
     for(const node of m.removedNodes)if(node===frame)removed++;
   }
   if(!box&&exporting()){
     if(presses!==2||!button.disabled||seen(bar))invalid=true;
     const [,,w,h]=rect(panel);
     box=[2*Math.ceil(w),2*Math.ceil(h)]
   }
 });
 observer.observe(document,{subtree:true,childList:true,attributes:true,
                           attributeFilter:['class','disabled','src','srcdoc']});
 addEventListener('click',e=>{
   if(e.target.closest?.('a,area'))invalid=true;
   if(!e.isTrusted)return;
   const wanted=presses++===0?tile:button;
   if(presses>2||!wanted.contains(e.target)){
     invalid=true;
     if(presses===1)missedTile=true
   }
 },true);
 const watch=()=>{
   if(frame?.isConnected)checkClone();
   if(!removed)requestAnimationFrame(watch)
 };
 requestAnimationFrame(watch);
 // A timer may expire before Chrome has composited even one frame. Start
 // sampling after layout, preserve the existing minimum delay, and wait for
 // two consecutive idle frames. Never repair or repeat the click here.
 globalThis.printPaint=()=>new Promise(resolve=>{
   let first=null,previous=null,quiet=0,finished=false;
   const end=ok=>{
     if(!finished){finished=true;clearTimeout(timer);resolve(ok)}
   };
   const timer=setTimeout(()=>end(false),6000);
   const tick=stamp=>{
     if(finished)return;
     if(!Number.isFinite(stamp)||(previous!==null&&stamp<previous))return end(false);
     if(stamp===previous){requestAnimationFrame(tick);return}
     if(first===null)first=stamp;
     previous=stamp;
     try{
       const nodes=grid.querySelectorAll(f.accents.mark);
       const running=Array.from(nodes).some(el=>el.getAnimations().some(a=>
         a.pending||a.playState==='running'||a.playState==='paused'));
       quiet=running?0:quiet+1;
       if(stamp-first>=900&&quiet>=2)return end(true);
     }catch{return end(false)}
     requestAnimationFrame(tick)
   };
   requestAnimationFrame(tick)
 });
 // Only fixed labels leave this world on a failed selection. No reread,
 // exception text, markup, coordinates or failed text digest is returned.
 globalThis.inspectPrint=async n=>{
   let label='STATE';
   try{
     const all=cells();
     if(exporting()||document.querySelector('iframe,'+privateNodes))throw Error();
     label='INPUT_COUNT';
     if(presses!==n)throw Error();
     label=missedTile?'INPUT_TARGET':'STATE';
     if(invalid)throw Error();
     label='TREE';
     if(!panel.contains(grid)||panel.contains(bar)||!bar.contains(button)||
        all.length!==f.rows*f.columns||all[s.cell-1]!==tile||!seen(panel))throw Error();
     label='BUTTON';
     if(button.innerHTML!==beforeButton||button.disabled)throw Error();
     label='TRACE';
     if(f.accents.trace&&document.querySelector(f.accents.trace))throw Error();
     label='STATE';
     if(n===2&&(!box||attached!==1||removed!==1||!cloned))throw Error();
     if(n<2&&(box||attached||removed))throw Error();
     label='MARK_COUNT';
     const marks=[];
     for(const cell of all){
       const nodes=cell.querySelectorAll(f.accents.mark);
       if(nodes.length!==1){
         label=nodes.length?'MARK_DUPLICATE':'MARK_MISSING';
         throw Error()
       }
       if(seen(nodes[0]))marks.push(nodes[0]);
     }
     if(n===1&&marks.length!==1){
       label=marks.length?'MARK_MULTIPLE':'MARK_HIDDEN';
       throw Error()
     }
     if(marks.length!==(n===0?0:1))throw Error();
     label='MARK_OWNER';
     if(n!==0&&!tile.contains(marks[0]))throw Error();
     const expected=n===0?s.before:s.after;
     label='COUNT';
     const count=one(s.count);
     label='LINES';
     const lines=one(s.lines);
     label='COUNT';
     if(count===lines||await sha(count)!==expected[0])throw Error();
     label='LINES';
     if(await sha(lines)!==expected[1])throw Error();
     label='TILE_HIT';
     const point=center(tile);
     label='SAVE_HIT';
     const save=center(button);
     label='TREE';
     return {tile:point,save,layout:[rect(panel),rect(grid),rect(bar)],box}
   }catch{return n===1?label:false}
 };
 globalThis.printReady=()=>!!box&&!exporting()&&removed===1&&!button.disabled;
})
"""

def _need(condition, label):
    if not condition:
        raise ValueError("PRINT_"+label)


def _snapshot_result(index, result):
    if index == 1 and type(result) is str and result in _SELECT_FAILURES:
        raise ValueError("PRINT_SELECT_" + result)
    _need(type(result) is dict, ("INITIAL", "SELECT", "RESTORE")[index])
    return result


async def _observe(browser, files, fit, spec, viewport):
    resources = desktop._resources(files)
    scripts = [body for kind, body in resources.values() if kind == "text/javascript"]
    _need(len(scripts) == 1 and hashlib.sha256(scripts[0]).hexdigest() == _DIGEST, "LIBRARY")
    headers = engineering_ui.headers(files["index.html"].decode("utf-8-sig"))
    headers["Content-Security-Policy"] += (
        "; img-src 'self' data:; font-src 'self' data:; object-src 'none'; manifest-src 'none'"
    )
    ctx = await browser.new_context(
        viewport=viewport, screen=viewport, device_scale_factor=1, is_mobile=False, has_touch=False,
        offline=True, service_workers="block", accept_downloads=False, permissions=[],
        bypass_csp=False, locale="zh-CN", timezone_id="UTC",
    )
    page = None
    errors = []
    loaded = armed = False
    count = traffic = 0
    pending = set()
    frames = []

    def reject(*args):
        if not errors:
            errors.append("POLICY")

    def attach(frame):
        if frames or not armed or frame.parent_frame != page.main_frame:
            reject()
        frames.append(frame)

    def navigate(frame):
        if frame == page.main_frame:
            if armed or frame.url != _ENTRY:
                reject()
        elif frame.url != "about:blank" or frame not in frames:
            reject()

    async def socket(ws):
        reject()
        await ws.close()

    async def intercept(route):
        nonlocal count, traffic, loaded
        req = route.request
        count += 1
        if (count <= 256 and req.method == "GET" and req.url.startswith(desktop._SUBDIRECTORY)
                and not any(t in req.url for t in ("?", "#", "%2f", "%2F", "%5c", "%5C"))):
            path = desktop._ORIGIN + unquote(req.url[len(desktop._SUBDIRECTORY):])
            if path in resources:
                mime, data = resources[path]
                traffic += len(data)
                if not loaded and req.url == _ENTRY and req.resource_type == "document":
                    loaded = True
                    await route.fulfill(content_type=mime, headers=headers, body=data)
                    return
                if loaded and traffic <= 32_000_000 and (
                    req.resource_type in {"font", "image", "stylesheet"}
                    and mime.startswith(("font/", "image/", "text/css"))
                    or req.resource_type == "script" and mime == "text/javascript"
                    and not armed and req.frame == page.main_frame
                ):
                    await route.fulfill(content_type=mime, body=data,
                                        headers={"X-Content-Type-Options": "nosniff"})
                    return
        reject()
        await route.abort()

    try:
        await ctx.route("**/*", intercept)
        await ctx.route_web_socket("**/*", socket)
        capture = _CAPTURE.replace("__BUTTON__", json.dumps(spec["save"])).replace(
            "__EXPORT__", json.dumps(fit["accents"]["exporting"]))
        await ctx.add_init_script(script=engineering_ui.GUARD+"\n"+capture)
        page = await ctx.new_page()
        ctx.on("page", reject)
        for event in ("popup", "download", "filechooser", "worker", "dialog",
                      "pageerror", "requestfailed"):
            page.on(event, reject)
        page.on("console", lambda m: reject() if m.type == "error" else None)
        page.on("frameattached", attach)
        page.on("framenavigated", navigate)
        page.on("request", lambda r: pending.add(r))
        page.on("requestfinished", lambda request: pending.discard(request))
        await page.goto(_ENTRY, wait_until="load", timeout=12000)
        _need(loaded and not errors and not frames, "LOAD")
        session = await ctx.new_cdp_session(page)
        await session.send("Page.enable")
        root = (await session.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        world = (await session.send("Page.createIsolatedWorld", {
            "frameId": root, "worldName": "maoe-print",
        }))["executionContextId"]

        async def read(expression):
            _need(not errors, "POLICY")
            response = await session.send("Runtime.evaluate", {
                "contextId": world, "expression": expression,
                "returnByValue": True, "awaitPromise": True,
            })
            _need("exceptionDetails" not in response, "MONITOR")
            return response["result"].get("value")

        async def snapshot(index):
            await read("document.fonts.ready.then(()=>true)")
            if index == 1:
                _need(await read("printPaint()") is True, "SELECT_MARK_ACTIVE")
            else:
                await asyncio.sleep(0.9)
            _need(not errors and not pending, "RESOURCE")
            _need(await page.evaluate("window.__maoeDenied===false"), "POLICY")
            result = await read("inspectPrint("+str(index)+")")
            return _snapshot_result(index, result)

        cfg = json.dumps(dict(fit=fit, spec=spec), ensure_ascii=True)
        await read(_MONITOR+"("+cfg+")")
        first = await snapshot(0)
        await page.mouse.click(*first["tile"])
        selected = await snapshot(1)
        armed = True
        await page.mouse.click(*selected["save"])
        for _ in range(100):
            await asyncio.sleep(.1)
            if await read("printReady()"):
                break
        else:
            raise ValueError("PRINT_TIMEOUT")
        restored = await snapshot(2)
        _need(dict(restored, box=None) == selected, "LAYOUT")
        _need(len(frames) == 1 and frames[0].is_detached() and len(page.frames) == 1, "FRAME")
        result = await page.evaluate("window.__maoePrintCapture()")
        _need(not errors and not result["invalid"] and result["clicked"] == 1, "CAPTURE")
        width, height = restored["box"]
        return pixels.decode_url(result["uri"], width, height), width, height
    finally:
        await ctx.close()


async def _run(files, fit, spec, width, height):
    async with desktop._browser() as browser:
        return await asyncio.wait_for(_observe(
            browser, files, fit, spec, dict(width=width, height=height)
        ), timeout=40)


def observe(files, fit, spec, width, height):
    _need((width, height) in {(1366, 768), (1920, 1080)}, "VIEWPORT")
    try:
        return asyncio.run(_run(files, fit, spec, width, height))
    except ValueError as exc:
        if str(exc).startswith("PRINT_"):
            raise
        raise ValueError("PRINT_INPUT") from None
    except TimeoutError:
        raise ValueError("PRINT_TIMEOUT") from None
    except Exception:
        raise ValueError("PRINT_BROWSER") from None
