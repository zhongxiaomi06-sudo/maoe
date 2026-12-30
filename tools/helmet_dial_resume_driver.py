"""Inspect real capture loss on resize, using an unchanged thermal package."""
import asyncio
import json
import math
import re
from collections import Counter
from contextlib import asynccontextmanager

import engineering_ui as ui
import helmet as h
import helmet_browser as desktop
import helmet_policy as policy

check = h.check
SIZES = ((1366, 768), (1920, 1080))
SMALL = ((1280, 720), (1440, 900))
BASE = desktop._SUBDIRECTORY
NAMES = ("START", "FOCUS", "DRAG", "RESIZE", "HELD", "RELEASE",
         "RIGHT", "LEFT", "CEILING", "RESTART")
STAGES = ("SETUP", "LOAD", *NAMES, "POLICY", "CLOSE")
TARGETS = (28, 28, 68, 68, 68, 68, 69, 68, 92, 28)
COMFORT = h.sha("舒适".encode())
# D, got capture, move, resize (before/after), lost, [stationary r], probe x, up.
# Only the first loss can shift across the screenshot. Keep cumulative traces.
# K is a complete native key pair, B a complete restart button click.
_EVENTS = ("", "K", "KDgmmmm", "KDgmmmm<>", "KDgmmmm<>lxK",
           "KDgmmmm<>lxKU", "KDgmmmm<>lxKUK", "KDgmmmm<>lxKUKK",
           "KDgmmmm<>lxKUKKDgmmmmUl", "KDgmmmm<>lxKUKKDgmmmmUlB")


def points(size):
    w, height = size
    for a in (0, 45, 90, 145, 200):
        rad = math.radians(a)
        yield (round(w/2 + math.cos(rad)*110*height/844),
               round((658+math.sin(rad)*110)*height/844))


def plans():
    def route(w, ht):
        steps = [dict(action="assert", selector="#reading", textSha256=h.sha(b"28"))]
        steps += [dict(action="move" if i else "down", x=x, y=y)
                  for i, (x, y) in enumerate(points((w, ht)))]
        steps += [dict(action="up", settleReadout=True, thermalTarget=68, stateSha256=COMFORT),
                  dict(action="assert", selector="#reading")]
        return dict(width=w, height=ht, subdirectory=True, steps=steps)
    return [route(*size) for size in SIZES]


def validate(source):
    check(type(source) is list and len(source) == 2, "RESUME_ROUTE")
    for want, row in zip(plans(), source, strict=True):
        check(type(row) is dict and type(row.get("steps")) is list and len(row["steps"]) == 8,
              "RESUME_ROUTE")
        for i in range(1, 6):
            step = row["steps"][i]
            for axis in ("x", "y"):
                check(type(step) is dict and type(step.get(axis)) is int and
                      abs(want["steps"][i][axis]-step[axis]) <= 1, "RESUME_POINTS")
                want["steps"][i][axis] = step[axis]
        check(h.canonical(want) == h.canonical(row), "RESUME_ROUTE")


def frame_size(size, index):
    return size if index < 3 else SMALL[SIZES.index(size)]


def _order(i, events, previous):
    # The resize sample may predate the notification. The held probe cannot.
    canonical = _EVENTS[i]
    loss = ("l", "lr", "lrr")
    if i == 3:
        allowed = (canonical, *(canonical + suffix for suffix in loss))
    elif i > 3:
        allowed = tuple(canonical.replace("<>l", "<>" + suffix, 1) for suffix in loss)
    else:
        allowed = (canonical,)
    check(type(events) is str and events in allowed and events.startswith(previous),
          "RESUME_ORDER")


def _check(size, i, row, previous="", *, frame=frame_size, order=_order):
    check(type(row) is dict and set(row) == {
        "viewport", "events", "round", "press", "hit", "keys", "keyHit", "capture",
        "focus", "target", "actual", "rest", "label", "quiet", "ticks",
    }, "RESUME_FIELDS")
    check(row["viewport"] == list(frame(size, i)) and
          all(type(n) is int for n in row["viewport"]), "RESUME_SIZE")
    order(i, row["events"], previous)
    check(all(type(row[k]) is int for k in
              ("round", "press", "hit", "keys", "keyHit", "quiet", "ticks")), "RESUME_COUNT")
    hits = 0 if i < 2 or i == 9 else 2 if i == 8 else 1
    keys = 0 if i < 6 or i == 9 else 1 if i == 6 else 2
    check(row["round"] == (2 if i == 9 else 1) and row["hit"] == row["press"] == hits,
          "RESUME_HIT")
    check(row["keys"] == row["keyHit"] == keys, "RESUME_KEYS")
    check(row["capture"] is (i == 2) and row["focus"] is (1 <= i <= 8), "RESUME_FOCUS")
    check(all(type(row[k]) in (float, int) and math.isfinite(row[k])
              for k in ("target", "actual", "rest")), "RESUME_NUMBER")
    check(type(row["label"]) is str and re.fullmatch("[0-9a-f]{64}", row["label"]),
          "RESUME_LABEL")
    target = TARGETS[i]
    check(28-1e-8 <= row["actual"] <= 92+1e-8 and 0 <= row["rest"] <= 9,
          "RESUME_RANGE")
    if i in (2, 3, 4):
        check(abs(row["target"]-target) <= .5 and row["quiet"] == row["ticks"] == 0,
              "RESUME_HOLD")
    else:
        check(abs(row["target"]-target) <= .004 and
              abs(row["actual"]-row["target"]) <= .6 and abs(row["actual"]-target) <= .6,
              "RESUME_TEMP")
        check(150 <= row["quiet"] <= 45000 and 3 <= row["ticks"] <= 10000,
              "RESUME_STABLE")
        if 5 <= i <= 8:
            check(row["rest"] >= .5 and (row["label"] == COMFORT) == (i != 8),
                  "RESUME_PHASE")


def check_state(size, state, *, stages=STAGES, validate_row=_check, prefix="RESUME", plan=None):
    if plan is not None:
        check((plan["width"], plan["height"]) == size, "RESUME_SIZE")
    fields = {"stage", "samples", "pictures"}
    check(size in SIZES and type(state) is dict and set(state) in (fields, fields | {"code"})
          and state["stage"] in stages, "RESUME_RECORD")
    rows = state["samples"]
    check(type(rows) is list and type(state["pictures"]) is list and
          len(rows) == len(state["pictures"]) <= len(NAMES), "RESUME_RECORD")
    for i, row in enumerate(rows):
        validate_row(size, i, row, rows[i-1]["events"] if i else "")
    if len(rows) > 4:
        check(abs(rows[4]["target"]-68) <= abs(rows[3]["target"]-68)+.01,
              "RESUME_DRIFT")
    if len(rows) == len(NAMES):
        check(rows[0]["label"] == rows[9]["label"] != COMFORT, "RESUME_RESET")
    if "code" in state:
        check(type(state["code"]) is str and re.fullmatch(prefix + "_[A-Z_]{1,36}", state["code"]),
              "RESUME_CODE")
    else:
        check(state["stage"] == "CLOSE" and len(rows) == len(NAMES), "RESUME_SHORT")

# Both resize listeners must straddle the adapter. For a Window resize, Chrome
# may run a listener from another world before a late capture-phase listener.
_EARLY = r"""
;(()=>{
 let before;
 addEventListener("resize",e=>{if(before)before(e)},true);
 globalThis.armResize=fn=>{if(before)throw Error();before=fn};
})()
"""

# Both routes use the same checks for node identity, layout, live readings,
# keyboard acceptance and stability before/after every screenshot.
_READOUT = r"""
 const visible=n=>{
   if(!n?.isConnected||
      !n.checkVisibility({visibilityProperty:true,opacityProperty:true}))return false;
   const r=n.getBoundingClientRect();
   return r.width>0&&r.height>0&&r.left>=-1&&r.top>=-1&&r.right<=innerWidth+1&&
     r.bottom<=innerHeight+1&&n.scrollWidth<=n.clientWidth+2&&n.scrollHeight<=n.clientHeight+2&&
     n.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
 };
 function sample(i){
   if(problem)return problem;
   const q=statusForDesktop(),dial=by("surface"),d=dial.dataset;
   if(!ok||key||q.denied||q.privateInput||!q.ready||document.hidden||document.hasFocus()!==inWindow(i)||
      document.querySelectorAll("#surface,#reading,#actual,#state,#restart").length!==5||
      [out,actual,state,restart].some(n=>by(n.id)!==n)||
      (i===9?(dial===c||c.isConnected):dial!==c)||
      held!==holding(i)||!dial.isConnected)return "RESUME_EVENTS";
   if(![dial,out,actual,state,restart].every(visible))return null;
   const r=dial.getBoundingClientRect();
   if(Math.abs(r.height-innerHeight)>1||Math.abs(r.width-innerHeight*390/844)>1||
      Math.abs(r.left+r.width/2-innerWidth/2)>1)return "RESUME_LAYOUT";
   const target=Number(d.setpoint),temp=Number(d.actual),rest=Number(d.rest);
   if(![target,temp,rest].every(Number.isFinite)||d.setpoint!==String(target)||
      d.actual!==String(temp)||d.rest!==String(rest)||
      out.innerText!==String(Number(target.toFixed(1)))||
      actual.innerText!==temp.toFixed(1)||![out,actual,state].every(n=>!n.children.length)||
      !/^[\u3400-\u9fff\u3001\u3002\uff0c\uff01\u2026\u00b7 ]{1,32}$/u.test(state.innerText))
      return null;
   return {events,capture:cap(),focus:document.activeElement===dial,
     round:+d.round,press:+d.presses,hit:+d.hits,keys:+d.keyPresses,keyHit:+d.keyHits,
     viewport:[innerWidth,innerHeight],rest,target,actual:temp,label:state.innerText};
 }
 globalThis.dialSample=async(i,target,wait)=>{
   const moving=i>=2&&i<=4, start=performance.now();
   let stamp=null,previous="",ticks=0;
   do{
     const s=sample(i);
     if(typeof s==="string")return s;
     if(s&&i>=6&&i<=7&&(s.keys!==i-5||s.keyHit!==i-5))return "RESUME_KEYS";
     if(s&&moving&&i>2&&Math.abs(s.target-target)>.5)return "RESUME_HOLD";
     const matched=s&&(moving?Math.abs(s.target-target)<=.5:
       Math.abs(s.target-target)<=.004&&Math.abs(s.actual-target)<=.6&&
       Math.abs(s.actual-s.target)<=.6&&(i<5||i===9||s.rest>=.5&&s.rest<=9));
     if(matched){
       const now=performance.now(),token=[s.round,s.label,s.events].join("/");
       if(previous!==token){previous=token;stamp=now;ticks=0}
       ticks++;
       if(!wait||moving||ticks>=3&&now-stamp>=150){
         s.quiet=moving||!wait?0:Math.floor(now-stamp);s.ticks=moving||!wait?0:ticks;
         return s;
       }
     }else{previous="";ticks=0}
     if(!wait)return "RESUME_SHIFT";
     await new Promise(requestAnimationFrame);
   }while(performance.now()-start<45000);
   return "RESUME_SETTLE";
 };
"""

# This observer lives in a Chrome isolated world. It never changes a scene,
# captures/releases a pointer, injects input events, or calls an adapter.
_WATCH = r"""
;(()=>{
 const [pulls,small]=__ROUTE__;
 const by=id=>document.getElementById(id);
 const c=by("surface"),out=by("reading"),actual=by("actual"),state=by("state"),
       restart=by("restart"),keys=["Tab","ArrowRight","ArrowRight","ArrowLeft"];
 let events="",id=null,held=false,ok=true,got=false,resized=null,key="",ki=0,button=0;
 let drag=-1,step=0,asked=false,released=false,probe=false,moved=false,stationary=0,problem="";
 const reject=code=>{ok=false;problem||=code};
 const at=(e,p)=>p&&e.clientX===p[0]&&e.clientY===p[1];
 const scaled=()=>innerWidth===small[0]&&innerHeight===small[1];
 const add=(name,fn,capture=true)=>addEventListener(name,e=>{
   if(!e.isTrusted)ok=false;else fn(e)
 },{capture,passive:true});
 const cap=()=>id!==null&&c.hasPointerCapture(id);
 for(const name of ["pointercancel","blur","visibilitychange","pagehide"])
   add(name,e=>{if(name!=="blur"||e.target===window)ok=false});
 add("pointerdown",e=>{
   if(held||e.button!==0||e.buttons!==1||!e.isPrimary||e.pointerType!=="mouse")ok=false;
   if(restart.contains(e.target)){button=1;return}
   drag++;step=0;
   if(e.target!==c||cap()||got||!at(e,pulls[drag]?.[0])||
      (drag===0?events!=="K":drag!==1||!events.endsWith("xKUKK")))ok=false;
   held=true;id=e.pointerId;events+="D";
 });
 add("gotpointercapture",e=>{
   if(!held||e.target!==c||e.pointerId!==id||!cap()||got)ok=false;
   got=true;events+="g";
 });
 add("lostpointercapture",e=>{
   if(e.target!==c||e.pointerId!==id||cap()||!got||!e.isPrimary||e.pointerType!=="mouse"||
      (drag===0?(!held||!released||!events.endsWith(">")):
                (drag!==1||held||!events.endsWith("U"))))reject("RESUME_LOSS");
   got=false;events+="l";
 });
 add("pointermove",e=>{
   if(!held)return;
   if(e.pointerId!==id||e.buttons!==1||!e.isPrimary||e.pointerType!=="mouse")ok=false;
   if(cap()&&got&&e.target===c){
     if((drag===0&&asked)||!at(e,pulls[drag]?.[++step]))reject("RESUME_PATH");
     events+="m";
     return;
   }
   // A layout update can re-hit the old point after release. It cannot stand
   // in for our deliberate motion, even if it arrives after arming the probe.
   if(drag!==0||!released||got||cap()||moved||!scaled()||e.target!==c)
     return reject("RESUME_MOVE");
   if(at(e,pulls[0][4])&&stationary<2){stationary++;events+="r";return}
   if(!probe||!at(e,pulls[1][0]))return reject("RESUME_MOVE");
   moved=true;events+="x";
 });
 armResize(e=>{
   if(!asked||!e.isTrusted||e.target!==window||!scaled()||resized||!held||!got||
      !cap()||events!=="KDgmmmm")reject("RESUME_RESIZE_BEFORE");
   resized=e;events+="<";
 });
 // Installed after DOMContentLoaded, hence after the unchanged bridge.
 add("resize",e=>{
   if(resized!==e||released||!scaled()||!held||!got||cap()||!events.endsWith("<"))
     return reject("RESUME_RESIZE_AFTER");
   released=true;events+=">";
 },false);
 add("pointerup",e=>{
   if(e.button!==0||e.buttons!==0||!e.isPrimary||e.pointerType!=="mouse")ok=false;
   if(button===1&&restart.contains(e.target)){button++;return}
   if(e.pointerId!==id||!held||got!==cap()||e.target!==c||
      (drag===0?(!moved||got||!events.endsWith("xK")||!at(e,pulls[1][0])):
                (drag!==1||!got||step!==4||!at(e,pulls[1][4]))))reject("RESUME_UP");
   held=false;events+="U";
 });
 add("click",e=>{
   if(!restart.contains(e.target))return;
   if(button!==2||e.button!==0)ok=false;
   button++;events+="B";
 });
 for(const name of ["keydown","keyup"])add(name,e=>{
   if(e.code!==keys[ki]||e.key!==e.code||e.repeat||e.altKey||e.ctrlKey||e.shiftKey||
      e.metaKey||e.isComposing||held!==(ki===1)||(ki>0||name==="keyup")&&e.target!==c)ok=false;
   if(name==="keydown"){
     if(key||ki===1&&(!moved||got||cap()||!events.endsWith("x")))ok=false;
     key=e.code;
   }else{
     if(key!==e.code)ok=false;
     key="";ki++;events+="K";
   }
 });
 const inWindow=()=>true,holding=i=>i>=2&&i<=4;
""" + _READOUT + r"""
 // Remember both edges of the same trusted resize, independently of when
 // Chrome dispatches lostpointercapture. None of these checks alters input.
 globalThis.dialPrepare=()=>{
   if(!ok||asked||!held||!got||!cap()||events!=="KDgmmmm"||scaled())return false;
   asked=true;return true;
 };
 globalThis.dialResize=()=>{
   if(!ok)return problem||"RESUME_EVENTS";
   if(!released)return false;
   return scaled()&&held&&!cap()||"RESUME_RESIZE_AFTER";
 };
 globalThis.dialProbe=()=>{
   if(probe||dialResize()!==true)return false;
   probe=true;return true;
 };
 globalThis.dialMoved=()=>ok&&probe&&moved&&held&&!got&&!cap()&&events.endsWith("x");
})()
"""


@asynccontextmanager
async def isolated(browser, files, size, progress, *, early, switch=False):
    """An offline app plus, for blur only, one empty, never-navigated target."""
    viewport = dict(width=size[0], height=size[1])
    ctx = await browser.new_context(viewport=viewport, screen=viewport, device_scale_factor=1,
                                    offline=True, accept_downloads=False, service_workers="block",
                                    permissions=[], locale="zh-CN", timezone_id="UTC")
    seen, finished, bad = [], [], []
    world = None
    entry = BASE + "index.html"
    scripts = ("maoe-core.js", "maoe-factory.js", "maoe-surface.js")
    allowed = {BASE + key: ("script", "text/javascript", files[key]) for key in scripts}
    allowed[entry] = ("document", "text/html; charset=utf-8", files["index.html"])
    headers = ui.headers(files["index.html"].decode())
    headers["Content-Security-Policy"] += (
        "; img-src 'self' data: blob:; font-src 'none'; object-src 'none'; manifest-src 'none'")

    async def intercept(route):
        q = route.request
        if (q.url not in allowed or q.url in seen or q.method != "GET" or
                q.resource_type != allowed[q.url][0] or q.redirected_from is not None or
                q.frame != page.main_frame or q.is_navigation_request() != (q.url == entry)):
            bad.append("RESUME_ROUTE")
            await route.abort()
            return
        seen.append(q.url)
        _, mime, blob = allowed[q.url]
        await route.fulfill(body=blob, content_type=mime, headers=headers)

    async def socket(ws):
        bad.append("RESUME_SOCKET")
        await ws.close()

    def created(event):
        nonlocal world
        context = event["context"]
        if context.get("name") == "maoe-dial":
            world = context["id"]

    def clean():
        check(not bad, bad[0] if bad else "RESUME_POLICY")

    async def evaluate(expr):
        clean()
        check(world is not None and page.url == entry, "RESUME_CONTEXT")
        reply = await session.send("Runtime.evaluate", {
            "contextId": world, "expression": expr, "returnByValue": True, "awaitPromise": True,
        })
        clean()
        check("exceptionDetails" not in reply, "RESUME_MONITOR")
        return reply["result"].get("value")

    try:
        await ctx.route("**/*", intercept)
        await ctx.route_web_socket("**/*", socket)
        await ctx.add_init_script(script=ui.GUARD)
        page = await ctx.new_page()
        other = await ctx.new_page() if switch else None
        for name in ("page", "serviceworker", "requestfailed"):
            ctx.on(name, lambda *_: bad.append("RESUME_POLICY"))
        rejects = ("frameattached", "pageerror", "popup", "crash", "dialog", "download", "worker")
        for tab in ctx.pages:
            for name in rejects:
                tab.on(name, lambda *_: bad.append("RESUME_PAGE"))
            tab.on("console", lambda m: bad.append("RESUME_SCRIPT") if m.type == "error" else None)
        ctx.on("requestfinished", lambda q: finished.append(q.url))
        session = await ctx.new_cdp_session(page)
        peer = None
        if switch:
            # Chrome's automatic focus emulation gives both pages focus. Disable
            # it exactly once on each blank target, never during interaction.
            peer = await ctx.new_cdp_session(other)
            for tab_session in (session, peer):
                await tab_session.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
            await page.bring_to_front()
        session.on("Runtime.executionContextCreated", created)
        await session.send("Page.enable")
        await session.send("Runtime.enable")
        monitor = desktop._MONITOR.replace("__OUTPUT_SELECTOR__", "null")
        await session.send("Page.addScriptToEvaluateOnNewDocument", {
            "source": monitor + "\n" + policy.MONITOR + early,
            "worldName": "maoe-dial",
        })
        progress["stage"] = "LOAD"
        await page.goto(entry, wait_until="load", timeout=30000)
        await page.evaluate("document.fonts.ready.then(()=>true)")
        check(set(seen) == set(allowed), "RESUME_ASSETS")
        yield page, session, evaluate, other, peer
        progress["stage"] = "POLICY"
        check(Counter(seen) == Counter(finished) and set(seen) == set(allowed) and
              page.url == entry and await page.evaluate("window.__maoeDenied===false"),
              "RESUME_REQUESTS")
        if switch:
            check(len(ctx.pages) == 2 and other.url == "about:blank" and
                  await other.evaluate("window.__maoeDenied===false"), "BLUR_PEER")
        clean()
    finally:
        await ctx.close()
    clean()
    progress["stage"] = "CLOSE"


async def sample(evaluate, i, wait):
    s = await evaluate(f"dialSample({i},{TARGETS[i]},{str(wait).lower()})")
    if type(s) is str:
        raise ValueError(s)
    check(type(s) is dict, "RESUME_MONITOR")
    s["label"] = h.sha(s["label"].encode())
    return s


async def _play(browser, files, size, plan, progress):
    async def capture(i):
        progress["stage"] = NAMES[i]
        before = await sample(evaluate, i, True)
        previous = progress["samples"][-1]["events"] if i else ""
        _check(size, i, before, previous)
        png = await page.screenshot(type="png", scale="css", full_page=False, timeout=20000)
        after = await sample(evaluate, i, False)
        for name in ("quiet", "ticks"):
            after[name] = before[name]
        _check(size, i, after, before["events"])
        check(i in (2, 3, 4) or before["label"] == after["label"], "RESUME_LABEL")
        check(i != 4 or abs(after["target"]-68) <=
              abs(progress["samples"][3]["target"]-68)+.01, "RESUME_DRIFT")
        check(i != 9 or after["label"] == progress["samples"][0]["label"], "RESUME_RESET")
        progress["samples"].append(after)
        progress["pictures"].append(png)

    async def drag(path):
        (x, y), *moves = path
        await page.mouse.move(x, y)
        await page.mouse.down()
        for x, y in moves:
            await page.mouse.move(x, y)
            await evaluate("new Promise(r=>requestAnimationFrame(()=>r(true)))")

    async with isolated(browser, files, size, progress, early=_EARLY) as (page, _, evaluate, _, _):
        new = frame_size(size, 3)
        first = [(s["x"], s["y"]) for s in plan["steps"][1:6]]
        second = list(points(new))
        route = json.dumps([[first, second], new])
        await evaluate(_WATCH.replace("__ROUTE__", route))
        await capture(0)
        progress["stage"] = "FOCUS"
        await page.keyboard.press("Tab")
        await capture(1)
        progress["stage"] = "DRAG"
        await drag(first)
        await capture(2)
        progress["stage"] = "RESIZE"
        check(await evaluate("dialPrepare()") is True, "RESUME_RESIZE_BEFORE")
        await page.set_viewport_size(dict(width=new[0], height=new[1]))
        try:
            async with asyncio.timeout(10):
                while True:
                    ready = await evaluate("dialResize()")
                    if ready is True:
                        break
                    if type(ready) is str:
                        raise ValueError(ready)
                    check(ready is False, "RESUME_MONITOR")
                    await asyncio.sleep(.05)
        except TimeoutError:
            raise ValueError("RESUME_RESIZE") from None
        await capture(3)
        progress["stage"] = "HELD"
        # A substantial move while still held flushes deferred lostpointercapture.
        check(await evaluate("dialProbe()") is True, "RESUME_PROBE")
        await page.mouse.move(*second[0])
        await evaluate("new Promise(r=>requestAnimationFrame(()=>r(true)))")
        check(await evaluate("dialMoved()") is True, "RESUME_MOVE")
        # Prove the uncaptured held movement before sending a separate key pair.
        moved = await sample(evaluate, 4, False)
        prior = progress["samples"][3]
        check(moved["capture"] is False and moved["focus"] is True and
              moved["keys"] == moved["keyHit"] == 0 and moved["events"].endswith("x") and
              moved["events"].startswith(prior["events"]), "RESUME_PROBE")
        check(abs(moved["target"]-68) <= abs(prior["target"]-68)+.01, "RESUME_DRIFT")
        await page.keyboard.press("ArrowRight")
        await capture(4)
        progress["stage"] = "RELEASE"
        await page.mouse.up()
        await capture(5)
        for i, name in ((6, "ArrowRight"), (7, "ArrowLeft")):
            progress["stage"] = NAMES[i]
            await page.keyboard.press(name)
            await capture(i)
        progress["stage"] = "CEILING"
        await drag(second)
        await page.mouse.up()
        await capture(8)
        progress["stage"] = "RESTART"
        await page.locator("#restart").click(timeout=5000)
        await capture(9)

async def run(files, source):
    validate(source)
    result = []
    async with desktop._browser() as browser:
        for size, plan in zip(SIZES, source, strict=True):
            state = dict(stage="SETUP", samples=[], pictures=[])
            try:
                await asyncio.wait_for(_play(browser, files, size, plan, state), 180)
                check_state(size, state)
            except Exception as exc:
                code = h.reason(exc)
                state["code"] = (code if code.startswith("RESUME_") else
                                 "RESUME_TIMEOUT" if isinstance(exc, TimeoutError) else
                                 "RESUME_BROWSER")
            result.append(state)
    return result
