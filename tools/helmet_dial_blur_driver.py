"""A held thermal drag loses window focus to an empty tab in the same Chrome context."""

import asyncio
import json
import re

import helmet_dial_resume_driver as base

SIZES = base.SIZES
plans = base.plans
points = base.points
check = base.check
NAMES = ("START", "FOCUS", "DRAG", "BLUR", "AWAY_UP", "RETURN",
         "RIGHT", "LEFT", "CEILING", "RESTART")
STAGES = ("SETUP", "LOAD", *NAMES, "POLICY", "CLOSE")
# A trusted window blur releases capture synchronously. Chrome may defer
# lostpointercapture (l) until the next pointer input. It cannot be skipped.
_STEM = "KDgmmmmB"
_GAME = ("", "K", "KDgmmmm", _STEM, _STEM, _STEM+"F", _STEM+"FK", _STEM+"FKK",
         _STEM+"FKKDgmmmmUl", _STEM+"FKKDgmmmmUlR")
_PEER = ("", "", "", "F", "FPM", "FPMb", "FPMb", "FPMb", "FPMb", "FPMb")


def frame_size(size, index):
    return size


def _order(i, events, previous):
    canonical = _GAME[i]
    allowed = [canonical] if i < 8 else []
    for n in range(len(_STEM), min(len(_STEM)+3, len(canonical))+1):
        allowed.append(canonical[:n]+"l"+canonical[n:])
    check(type(events) is str and events in allowed and events.startswith(previous), "BLUR_ORDER")


def _row(size, i, row, previous=""):
    active = i not in (3, 4)
    check(type(row) is dict and row.get("window") is active and
          row.get("otherWindow") is (not active) and row.get("peer") == _PEER[i], "BLUR_PEER")
    pointer = row.get("pointer")
    check(type(pointer) is int and (pointer == 0 if i < 2 else pointer > 0), "BLUR_POINTER")
    point = row.get("point", False)
    check(point is None if i < 4 else type(point) is list and len(point) == 3 and
          all(type(n) is int for n in point) and point[0] == pointer, "BLUR_RELEASE")
    extra = {"window", "otherWindow", "pointer", "peer", "point"}
    sample = {k: v for k, v in row.items() if k not in extra}
    base._check(size, i, sample, previous, frame=frame_size, order=_order)


def check_state(size, state, *, plan=None):
    base.check_state(size, state, stages=STAGES, validate_row=_row, prefix="BLUR", plan=plan)
    rows = state["samples"]
    # Recheck the actual peer pointer id and CSS coordinates at audit time.
    # The parent route allows one pixel of rounding, but this comparison does not.
    last = (plan or plans()[SIZES.index(size)])["steps"][5]
    for row in rows[4:]:
        check(row["point"] == [row["pointer"], last["x"], last["y"]], "BLUR_RELEASE")
    check(all(s["pointer"] == rows[2]["pointer"] for s in rows[3:]), "BLUR_POINTER")
    for i in range(3, min(len(rows), 6)):
        check(abs(rows[i]["target"]-68) <= abs(rows[i-1]["target"]-68)+.01, "BLUR_DRIFT")


_EARLY = r"""
;(()=>{
 let before;
 addEventListener("blur",e=>{if(e.target===window&&before)before(e)},true);
 globalThis.armBlur=fn=>{if(before)throw Error();before=fn};
})()
"""

# Passive, fixed observers in two Chrome isolated worlds. No DOM event creation,
# focus changes, capture manipulation or calls into the game. The only variable
# in the script is the validated list of five integer CSS-coordinate pairs.
_WATCH = r"""
;(()=>{
 const path=__ROUTE__, by=id=>document.getElementById(id);
 const c=by("surface"),out=by("reading"),actual=by("actual"),state=by("state"),
       restart=by("restart"),keys=["Tab","ArrowRight","ArrowLeft"];
 let events="",id=0,held=false,ok=true,got=false,key="",ki=0,button=0;
 let drag=-1,step=0,before=null,armed=false,returned=false,problem="";
 const reject=code=>{ok=false;problem||=code};
 const at=(e,p)=>p&&e.clientX===p[0]&&e.clientY===p[1];
 const cap=()=>!!id&&c.hasPointerCapture(id);
 // Keep watching even while the return sample waits for thermal stability.
 // A one-frame rollback must not be hidden by a later reading of 68.
 const near=value=>Number.isFinite(+value)&&Math.abs(+value-68)<=.5;
 const checkTarget=changes=>{
   if(!near(c.dataset.setpoint)||changes.some(change=>!near(change.oldValue)))
     reject("BLUR_DRIFT");
 };
 const targetLog=new MutationObserver(checkTarget);
 const mouse=e=>e.isPrimary&&e.pointerType==="mouse"&&e.pointerId>0;
 const add=(name,fn,capture=true)=>addEventListener(name,e=>{
   if(!e.isTrusted||document.hidden)reject("BLUR_EVENTS");else fn(e);
 },{capture,passive:true});
 for(const name of ["pointercancel","resize","visibilitychange","pagehide","wheel"])
   add(name,()=>reject("BLUR_EVENTS"));
 add("pointerdown",e=>{
   if(!mouse(e)||!document.hasFocus()||held||e.buttons!==1||e.button!==0||got||cap())
     return reject("BLUR_DOWN");
   if(restart.contains(e.target)){
     if(!events.endsWith("Ul")||button!==0)reject("BLUR_RESTART");
     button=1;return;
   }
   drag++;step=0;
   if(e.target!==c||!at(e,path[0])||document.activeElement!==c||
      (drag===0?events!=="K":drag!==1||!returned||ki!==3||e.pointerId!==id))
     return reject("BLUR_DOWN");
   id=e.pointerId;held=true;events+="D";
 });
 add("gotpointercapture",e=>{
   if(!mouse(e)||!held||e.target!==c||e.pointerId!==id||!cap()||got)
     return reject("BLUR_CAPTURE");
   got=true;events+="g";
 });
 add("lostpointercapture",e=>{
   if(!mouse(e)||e.target!==c||e.pointerId!==id||cap()||!got||held||
      (drag===0?!before:drag!==1||!events.endsWith("U")))return reject("BLUR_LOSS");
   got=false;events+="l";
 });
 add("pointermove",e=>{
   if(!held){
     if(e.buttons||armed&&ki!==3)return reject("BLUR_MOVE");
     return;
   }
   if(e.pointerId!==id||e.buttons!==1||!mouse(e)||!got||!cap()||e.target!==c||
      !at(e,path[++step])||!document.hasFocus())return reject("BLUR_PATH");
   events+="m";
 });
 armBlur(e=>{
   if(!armed||!e.isTrusted||before||document.hasFocus()||document.hidden||!cap()||!got||
      !held||events!=="KDgmmmm"||document.activeElement!==c)return reject("BLUR_BEFORE");
   before=e;
 });
 add("blur",e=>{
   if(e.target!==window)return;
   if(before!==e||!held||cap()||!got||document.hasFocus())return reject("BLUR_AFTER");
   held=false;events+="B";
 },false);
 add("focus",e=>{
   if(e.target!==window)return;
   if(!before||held||cap()||returned||!document.hasFocus()||document.activeElement!==c)
     return reject("BLUR_RETURN");
   returned=true;events+="F";
 });
 add("pointerup",e=>{
   if(!mouse(e)||e.button!==0||e.buttons!==0||!document.hasFocus())return reject("BLUR_UP");
   if(button===1&&restart.contains(e.target)){button++;return}
   if(!held||e.pointerId!==id||drag!==1||!returned||!got||!cap()||e.target!==c||
      step!==4||!at(e,path[4]))return reject("BLUR_UP");
   held=false;events+="U";
 });
 add("mouseup",()=>{if(drag!==1||!returned)reject("BLUR_UP")});
 add("click",e=>{
   if(restart.contains(e.target)){
     if(button!==2||e.button!==0)return reject("BLUR_RESTART");
     button++;events+="R";
   }else if(e.target!==c||drag!==1||!returned)reject("BLUR_CLICK");
 });
 for(const name of ["keydown","keyup"])add(name,e=>{
   if(!document.hasFocus()||held||cap()||e.code!==keys[ki]||e.key!==e.code||e.repeat||
      e.isComposing||e.altKey||e.ctrlKey||e.shiftKey||e.metaKey||ki>0&&!returned||
      (ki>0||name==="keyup")&&e.target!==c)return reject("BLUR_KEY");
   if(name==="keydown"){
     if(key)reject("BLUR_KEY");
     if(ki===1){
       checkTarget(targetLog.takeRecords());
       targetLog.disconnect();
     }
     key=e.code;
   }else{
     if(key!==e.code)reject("BLUR_KEY");
     key="";ki++;events+="K";
   }
 });
 globalThis.armSwitch=()=>{
   if(!ok||!document.hasFocus()||!held||armed||!cap()||!got||events!=="KDgmmmm")
     return false;
   checkTarget([]);
   targetLog.observe(c,{attributes:true,attributeOldValue:true,attributeFilter:["data-setpoint"]});
   armed=true;return ok;
 };
 const inWindow=i=>i!==3&&i!==4, holding=i=>i===2;
""" + base._READOUT + r"""
 const sampleGame=dialSample;
 globalThis.dialSample=async(...args)=>{
   const s=await sampleGame(...args);
   if(!ok||desktopDenial())return problem||"BLUR_EVENTS";
   return typeof s==="object"&&s?{...s,window:document.hasFocus(),pointer:id}:s;
 };
})()
"""

_OTHER = r"""
;(()=>{
 let events="",point=null,ok=true;
 const listen=(name,fn)=>addEventListener(name,e=>{
   if(!e.isTrusted||document.hidden)ok=false;else fn(e)
 },{capture:true,passive:true});
 for(const name of ["pagehide","visibilitychange","pointercancel","pointerdown","pointermove",
                    "keydown","keyup","mousedown","click","resize","wheel"])
   listen(name,()=>{ok=false});
 for(const name of ["focus","blur"])listen(name,e=>{
   if(e.target!==window||document.hasFocus()!==(name==="focus"))ok=false;
   events+=name==="focus"?"F":"b";
 });
 listen("pointerup",e=>{
   if(!document.hasFocus()||!e.isPrimary||e.pointerType!=="mouse"||e.button||e.buttons)ok=false;
   point=[e.pointerId,e.clientX,e.clientY];events+="P";
 });
 listen("mouseup",e=>{
   if(!document.hasFocus()||!point||e.button||e.buttons||e.clientX!==point[1]||
      e.clientY!==point[2])ok=false;
   events+="M";
 });
 globalThis.blankState=()=>ok&&!document.hidden&&location.href==="about:blank"&&
   !document.body.childNodes.length&&{peer:events,otherWindow:document.hasFocus(),point};
})()
"""


async def _blank(peer):
    tree = await peer.send("Page.getFrameTree")
    made = await peer.send("Page.createIsolatedWorld", {
        "frameId": tree["frameTree"]["frame"]["id"], "worldName": "maoe-dial-blank",
    })

    async def read(expr="blankState()"):
        reply = await peer.send("Runtime.evaluate", {
            "contextId": made["executionContextId"], "expression": expr, "returnByValue": True,
        })
        check("exceptionDetails" not in reply, "BLUR_PEER")
        return reply["result"].get("value")

    await read(_OTHER)
    return read


async def _pointer(session, kind, point):
    # Playwright Mouse tracks button state per page. Drive this one cross-tab
    # gesture at the Chromium input layer so no stale button remains on page A.
    await session.send("Input.dispatchMouseEvent", dict(
        type=kind, x=point[0], y=point[1], button="left",
        buttons=int(kind != "mouseReleased"), clickCount=int(kind != "mouseMoved"),
    ))


async def _play(browser, files, size, plan, progress):
    path = [(s["x"], s["y"]) for s in plan["steps"][1:6]]
    rows = progress["samples"]

    async def sample(i, wait):
        game = await base.sample(evaluate, i, wait)
        blank = await other_state()
        check(type(blank) is dict and away.url == "about:blank", "BLUR_PEER")
        expected = [game["pointer"], *path[4]] if i >= 4 else None
        check(blank["point"] == expected, "BLUR_RELEASE")
        return dict(game, **blank)

    async def capture(i):
        before = await sample(i, True)
        _row(size, i, before, rows[-1]["events"] if i else "")
        image = await page.screenshot(type="png", scale="css", full_page=False, timeout=20000)
        after = await sample(i, False)
        for name in ("quiet", "ticks"):
            after[name] = before[name]
        _row(size, i, after, before["events"])
        check(after["pointer"] == before["pointer"] and
              (i < 3 or after["pointer"] == rows[2]["pointer"]), "BLUR_POINTER")
        if 3 <= i <= 5:
            check(max(abs(s["target"]-68) for s in (before, after))
                  <= abs(rows[-1]["target"]-68)+.01, "BLUR_DRIFT")
        check(i in (2, 3, 4) or before["label"] == after["label"], "BLUR_LABEL")
        check(i != 9 or after["label"] == rows[0]["label"], "BLUR_RESET")
        rows.append(after)
        progress["pictures"].append(image)

    async with base.isolated(browser, files, size, progress, early=_EARLY, switch=True) as tabs:
        page, session, evaluate, away, peer = tabs
        other_state = await _blank(peer)
        await evaluate(_WATCH.replace("__ROUTE__", json.dumps(path)))
        for i, name in enumerate(NAMES):
            progress["stage"] = name
            if i == 1:
                await page.keyboard.press("Tab")
            elif i in (2, 8):
                await page.mouse.move(*path[0])
                if i == 2:
                    await _pointer(session, "mousePressed", path[0])
                else:
                    await page.mouse.down()
                for point in path[1:]:
                    if i == 2:
                        await _pointer(session, "mouseMoved", point)
                    else:
                        await page.mouse.move(*point)
                    await evaluate("new Promise(r=>requestAnimationFrame(()=>r(true)))")
                if i == 8:
                    await page.mouse.up()
            elif i == 3:
                check(await evaluate("armSwitch()") is True, "BLUR_BEFORE")
                await away.bring_to_front()
            elif i == 4:
                await _pointer(peer, "mouseReleased", path[4])
            elif i == 5:
                await page.bring_to_front()
            elif i in (6, 7):
                # No intervening pointer movement may clear the keyboard latch.
                await page.keyboard.press("ArrowRight" if i == 6 else "ArrowLeft")
            elif i == 9:
                await page.locator("#restart").click(timeout=5000)
            await capture(i)


async def run(files, source):
    from playwright.async_api import TimeoutError as PlaywrightTimeout

    base.validate(source)
    result = []
    async with base.desktop._browser() as browser:
        for size, plan in zip(SIZES, source, strict=True):
            state = dict(stage="SETUP", samples=[], pictures=[])
            try:
                await asyncio.wait_for(_play(browser, files, size, plan, state), 180)
                check_state(size, state, plan=plan)
            except Exception as exc:
                code = base.h.reason(exc)
                if re.fullmatch("(?:RESUME|BLUR)_[A-Z_]{1,36}", code):
                    state["code"] = code.replace("RESUME_", "BLUR_", 1)
                elif isinstance(exc, (TimeoutError, PlaywrightTimeout)):
                    state["code"] = "BLUR_TIMEOUT"
                else:
                    state["code"] = "BLUR_BROWSER"
            result.append(state)
    return result
