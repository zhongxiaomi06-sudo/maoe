"""Desktop instrument panel for an original scene. No game, external dependencies or user HTML."""

import hashlib
import json
import re

import helmet_pixels as pixels
import helmet_surface as surface


def script_issue(message, *, console):
    """Translate a local runtime symptom to a closed enum, never copy its text."""
    text = message[:8192].lower() if isinstance(message, str) else ""
    if console and text == "maoe_stage_wash_timeout":
        return "CANVAS_WASH_TIMEOUT"
    if console and text == "maoe_stage_cook_timeout":
        return "CANVAS_COOK_TIMEOUT"
    if console and text == "maoe_stage_pour_timeout":
        return "CANVAS_POUR_TIMEOUT"
    for name in ("init", "factory", "factory_dispose", "entry", "handle", "frame",
                 "reading", "input", "dispose", "timeout", "context_lost", "transition"):
        if console and text == "maoe_stage_" + name:
            return "SCENE_" + name.upper()
    if "shader" in text or "webglprogram" in text:
        if "cannot convert" in text or "type mismatch" in text or "no matching overloaded" in text:
            return "GL_SHADER_TYPE"
        if "fragment" in text and "vertex" not in text:
            return "GL_FRAGMENT"
        if "vertex" in text and "fragment" not in text:
            return "GL_VERTEX"
        if "link" in text or "validate_status" in text:
            return "GL_PROGRAM"
        return "GL_SHADER"
    if "linkprogram" in text or "link_status" in text:
        return "GL_PROGRAM"
    if "webgl" in text or "getcontext" in text:
        if "context" in text:
            return "GL_CONTEXT"
        if "extension" in text:
            return "GL_EXTENSION"
        return "GL_ERROR"
    if "content security policy" in text:
        return "SCENE_CSP"
    if "is not defined" in text or "referenceerror" in text:
        return "SCENE_REFERENCE"
    if "is not a function" in text:
        return "SCENE_METHOD"
    return "SCENE_CONSOLE" if console else "SCENE_EXCEPTION"


def require(value):
    if not value:
        raise ValueError("SURFACE")


def check_transition_path(steps, transition):
    import helmet_touch

    stop = parcel_stop(transition)
    if "drain" in transition:
        # Each additional release requires its own readout after the compact prefix.
        middle = 30 + 2 * (len(transition_stages(transition)) - len(_DRAIN_STAGES))
        require(len(steps) == 2 * middle + 1
                and steps[middle] == {"action": "click", "selector": "#restart"}
                and steps[:middle] == steps[middle+1:])
    helmet_touch.check_path(steps, "next" in transition,
                            collect="collect" in transition, pack="pack" in transition,
                            home="home" in transition, wash="wash" in transition,
                            prep="prep" in transition, cut="cut" in transition,
                            vessel="vessel" in transition, cook="cook" in transition,
                            drain="drain" in transition, parcel=stop)


# The eighth release starts the wash. Stage 6 is pending and cannot be a sample.
_WASH_STAGES = (0, 1, 2, 3, 3, 4, 5, 5, 7)
_PREP_STAGES = _WASH_STAGES + (7, 8)
_CUT_STAGES = _PREP_STAGES + (9,)
_VESSEL_STAGES = _CUT_STAGES + (9, 10)
# The fourteenth release selects. The fifteenth starts stage 11, sampled only after completion.
_COOK_STAGES = _VESSEL_STAGES + (10, 12)
# Selecting the cooked vessel preserves its stage. Only a real drop advances it.
_DRAIN_STAGES = _COOK_STAGES + (12, 13)
# The parcel and the cooked vessel each need a real selection before dragging.
# Release 27 begins the pour. Pending stage 20 cannot count as an observed result.
_FINISH_STAGES = _DRAIN_STAGES + (14, 15, 16, 16, 17, 18, 18, 19, 19, 21)
PARCEL_ROUTES = {
    stop: _FINISH_STAGES[:hits+1] for stop, hits in (
        ("gate", 18), ("room", 19), ("stock", 20), ("basket", 22),
        ("back", 23), ("counter", 25), ("finish", 27),
    )
}
_COOK_ROUTES = (_COOK_STAGES, _DRAIN_STAGES, *PARCEL_ROUTES.values())
_WASH_ROUTES = (_WASH_STAGES, _PREP_STAGES, _CUT_STAGES, _VESSEL_STAGES, *_COOK_ROUTES)
DROP_RELEASES = (5, 8, 10, 13, 15, 17, 22, 25, 27)


def parcel_stop(transition):
    if "parcel" not in transition:
        require("pour" not in transition)
        return None
    parcel = transition["parcel"]
    require("drain" in transition and type(parcel) is dict
            and type(parcel.get("stop")) is str and parcel["stop"] in PARCEL_ROUTES)
    require(("pour" in transition) == (parcel["stop"] == "finish"))
    if "pour" in transition:
        require(type(transition["pour"]) is dict)
    return parcel["stop"]


def transition_stages(transition):
    """Map trusted releases to committed changes, without exposing local bindings."""
    if not transition:
        return ()
    if type(transition) is not dict or "next" not in transition:
        require(type(transition) is not dict
                or not ({"collect", "pack", "home", "wash", "prep", "cut",
                         "vessel", "cook", "drain", "parcel", "pour"} & transition.keys()))
        return (0, 1)
    stop = parcel_stop(transition)
    require("drain" not in transition or "cook" in transition)
    require("cook" not in transition or "vessel" in transition)
    require("vessel" not in transition or "cut" in transition)
    require("cut" not in transition or "prep" in transition)
    require("prep" not in transition or "wash" in transition)
    if "wash" in transition:
        require({"collect", "pack", "home"} <= transition.keys())
        if stop:
            return PARCEL_ROUTES[stop]
        if "drain" in transition:
            return _DRAIN_STAGES
        if "prep" in transition:
            if "vessel" in transition:
                return _COOK_STAGES if "cook" in transition else _VESSEL_STAGES
            return _CUT_STAGES if "cut" in transition else _PREP_STAGES
        return _WASH_STAGES
    if "home" in transition:
        require("pack" in transition and "collect" in transition)
        return (0, 1, 2, 3, 3, 4, 5)
    if "pack" in transition:
        require("collect" in transition)
        # The fourth release selects the item. Only the drag commits the pair.
        return (0, 1, 2, 3, 3, 4)
    return (0, 1, 2, 3) if "collect" in transition else (0, 1, 2)


_PLANE_PINS = ("sceneSha256", "groupSha256", "positionSha256", "returnSha256")


def _plane(req):
    """Only fixed statement pins and numeric geometry can reach the plane adapter."""
    import helmet_projection

    modules = req["modules"]
    rule = modules["plane"]
    factory = req["factory"]
    require(type(factory) is dict and type(factory.get("notices")) is dict
            and 2 <= len(factory["notices"]) <= 32)
    require(type(modules["scene"]) is str and modules["scene"].endswith(".ts"))
    require(type(rule) is dict)
    move = "clearance" in rule
    fields = (*_PLANE_PINS, "depthSha256") if move else _PLANE_PINS
    require(set(rule) - {"decor"} == {*fields, "projection"} | ({"clearance"} if move else set()))
    pins = {name: rule[name] for name in fields}
    require(all(type(pin) is str and re.fullmatch("[a-f0-9]{64}", pin) for pin in pins.values())
            and len(set(pins.values())) == len(pins))
    geometry = rule["projection"]
    if "decor" in rule:
        decor = rule["decor"]
        require(move and "thermal" in req["surface"] and type(decor) is dict
                and set(decor) == {"fogSha256", "loopSha256", "retainSha256"}
                and all(type(v) is str and re.fullmatch("[a-f0-9]{64}", v)
                        for v in decor.values())
                and len(set(pins.values()) | set(decor.values())) == len(pins) + 3)
        pins["decor"] = decor.copy()
    if move:
        solution = helmet_projection.front(geometry, rule["clearance"])
        pins["forward"] = solution["forward"]
    else:
        solution = helmet_projection.fit(geometry)
    require([req["surface"]["width"], req["surface"]["height"]] in geometry["sizes"])
    return dict(pins, center=geometry["press"]["center"].copy(),
                scale=solution["scale"], down=solution["down"])


def thermal_release(step, *, ceiling=False):
    """A cooling sample may only follow a pinned, settled hot release."""
    return (type(step) is dict and set(step) == {
        "action", "settleReadout", "thermalTarget", "stateSha256"
    } and step["action"] == "up" and step["settleReadout"] is True
            and type(step["thermalTarget"]) is int
            and (step["thermalTarget"] == 92 if ceiling else 64 <= step["thermalTarget"] <= 74)
            and type(step["stateSha256"]) is str
            and re.fullmatch("[a-f0-9]{64}", step["stateSha256"]) is not None)


def cooling_path(steps, index, *, complete=True):
    """Check the last hot pull and the closed tail, with or without a floor frame."""
    if not 2 <= index < len(steps) or not thermal_release(steps[index-1]):
        return False
    step = steps[index]
    if step == {"action": "cool"}:
        return True
    if type(step) is not dict:
        return False
    tail = steps[index+1:]
    ceiling = step.get("ceiling") is True
    if step.get("action") == "down":
        keys = {"action", "x", "y", "takeover"} | ({"ceiling"} if ceiling else set())
        if set(step) != keys or step["takeover"] is not True:
            return False
        # Mid-descent observation runs immediately before this down. It does
        # not add a passive step or an unstable screenshot of a moving readout.
        tail = [dict(action="down", x=step["x"], y=step["y"]), *tail]
    else:
        if step.get("action") != "cool" or step.get("floor") is not True:
            return False
        if set(step) == {"action", "floor"}:
            return index == len(steps)-1
        if set(step) != {"action", "floor", "resume"} or step["resume"] is not True:
            return False
    start = index-2
    while start >= 0 and steps[start]["action"] == "move":
        start -= 1
    if start < 0 or start == index-2 or steps[start]["action"] != "down":
        return False
    pull = steps[start:index]
    if not any((s.get("x"), s.get("y")) != (pull[0].get("x"), pull[0].get("y"))
               for s in pull[1:-1]):
        return False
    # A failed capture retains a prefix only. The sealed plan itself is
    # always checked in full, including before a partial receipt is audited.
    if len(tail) < len(pull):
        return not complete and tail == pull[:len(tail)]
    target = pull[-1]["thermalTarget"]
    if ceiling:
        # A relative dial retains the current set point at the second press.
        # Only this separate, bounded 28 -> 68 -> 92 experiment may change
        # the release. The pointer geometry and all move samples stay pinned.
        initial = dict(action="assert", selector="#reading",
                       textSha256=hashlib.sha256(b"28").hexdigest())
        if start != 1 or steps[0] != initial or target != 68 or tail[:len(pull)-1] != pull[:-1]:
            return False
        last = tail[len(pull)-1]
        if (not thermal_release(last, ceiling=True)
                or last["stateSha256"] == pull[-1]["stateSha256"]):
            return False
        claim = dict(action="assert", selector="#reading",
                     textSha256=hashlib.sha256(b"92").hexdigest())
        return tail == [*pull[:-1], last, claim] or (not complete and tail == [*pull[:-1], last])
    digest = hashlib.sha256(str(target).encode()).hexdigest()
    claim = dict(action="assert", selector="#reading", textSha256=digest)
    return tail == pull or tail == [*pull, claim]


def resume_hit(before, row):
    """Every frame of the second pull must belong to exactly one new hit."""
    return (row["ready"] is True and row["round"] == before["round"]
            and row["presses"] == before["presses"] + 1 and row["hits"] == before["hits"] + 1)


def cooling_hit(steps, index, rows, *, after=False, complete=True):
    """The release before this wait belongs to a real hit, not an empty press."""
    end = index + int(after)
    if not cooling_path(steps, index, complete=complete) or len(rows) <= end:
        return False
    down = next((i for i in range(index-2, -1, -1) if steps[i]["action"] == "down"), None)
    if down is None:
        return False
    before, hit = rows[down], rows[down+1]
    return (hit["round"] == before["round"] and hit["presses"] == before["presses"] + 1
            and hit["hits"] == before["hits"] + 1
            and rows[index]["ready"] is True and rows[end]["ready"] is True
            and all(row[k] == hit[k] for row in rows[down+2:end+1]
                    for k in ("round", "presses", "hits")))


def validate(req):
    protocol = "workshop" if "workshop" in req else "touch" if "touch" in req else "surface"
    fields = {"source", "factory", "modules", "plans", protocol}
    if "workshopProof" in req:
        require(protocol == "workshop" and req["workshopProof"] is True)
        fields.add("workshopProof")
    require(fields <= req.keys() <= fields | {"licenses", "confirm"})
    modules = req["modules"]
    expected = {"entry", "source", "scene", "aliases"}
    if protocol == "workshop":
        import helmet_workshop

        require(set(modules) == expected | {"bindFactory"} and modules["bindFactory"] is True)
        require(type(req["factory"]) is dict and type(req["factory"].get("notices")) is dict
                and 2 <= len(req["factory"]["notices"]) <= 32)
        helmet_workshop.validate(req[protocol])
    elif protocol == "touch":
        import helmet_touch

        require(set(modules) == expected | {"bindFactory"} and modules["bindFactory"] is True)
        helmet_touch.validate(req[protocol])
    else:
        require(set(modules) - {"plane"} == expected)
        surface.validate(req[protocol])
        w, h = req[protocol]["width"], req[protocol]["height"]
        if "thermal" in req[protocol]:
            require(type(modules.get("plane")) is dict and "clearance" in modules["plane"])
        # Side instruments must not overlap the render area at either desktop size.
        require(w * 768 <= h * (1366 - 360))
    require(len(req["plans"]) == 2)
    if protocol == "surface" and "thermal" in req[protocol]:
        import helmet_browser
        import helmet_thermal

        views = {(p["width"], p["height"]) for p in req["plans"]}
        if views & helmet_browser.GRID_VIEWS:
            require(views == helmet_browser.GRID_VIEWS and set(req) - {"confirm"} == fields
                    and (w, h) == (390, 844) and "nudge" in req[protocol])
            for plan in req["plans"]:
                helmet_browser.validate_plan(plan, numeric_surface=True, thermal=True)
            require(helmet_thermal.same_route(*req["plans"]))
    nudges = [any(s.get("action") == "key" and "settleReadout" in s for s in p["steps"])
              for p in req["plans"]]
    if any(nudges):
        import helmet_browser

        require(protocol == "surface" and "nudge" in req[protocol] and all(nudges))
        for plan in req["plans"]:
            helmet_browser.validate_plan(plan, numeric_surface=True, thermal=True)
    modes = [[s if s.get("action") == "cool" else "takeover" for s in p["steps"]
              if s.get("action") == "cool" or "takeover" in s] for p in req["plans"]]
    if any(modes):
        import helmet_browser

        require(protocol == "surface" and "thermal" in req[protocol] and all(modes))
        require(len(modes[0]) == 1 and modes[0] == modes[1])
        require(views in ({(1366, 768), (1920, 1080)}, helmet_browser.GRID_VIEWS))
        for plan in req["plans"]:
            helmet_browser.validate_plan(plan, numeric_surface=True, thermal=True)
        if any(s.get("ceiling") is True for p in req["plans"] for s in p["steps"]):
            require(all(any(s.get("ceiling") is True for s in p["steps"]) for p in req["plans"]))
            require(len({tuple(s["stateSha256"] for s in p["steps"] if s["action"] == "up")
                         for p in req["plans"]}) == 1)
    if protocol == "touch" and "cook" in req["touch"].get("transition", {}):
        require(len({len(plan["steps"]) for plan in req["plans"]}) == 1)
    for plan in req["plans"]:
        if protocol == "touch" and "transition" in req["touch"]:
            check_transition_path(plan["steps"], req["touch"]["transition"])
        require(set(plan) - {"subdirectory"} == {"width", "height", "steps"})
        require("subdirectory" not in plan or plan["subdirectory"] is True)
        if protocol == "workshop":
            require(plan.get("subdirectory") is True)
            if "workshopProof" in req:
                import helmet_workshop_route

                context = helmet_workshop_route.context(plan)
                require(context is None or "felt" in req["workshop"])
            require(all(step.get("selector") in {
                None, "#surface", "#restart", "#guide", "#result", "#again", "#feedback",
                *({"#nextChapter", "#confirmDesign", "#stitches", "#design"}
                  if "felt" in req["workshop"] else set()),
            } and step["action"] in {"click", "wait", "assert", "drag", "down", "move", "up",
                                     "key", "keydown", "keyup"} for step in plan["steps"]))
        else:
            require(all(step.get("selector") in {None, "#surface", "#reading", "#restart"}
                        for step in plan["steps"]))
    if "plane" in modules:
        return _plane(req)


def surface_script(req):
    code = surface.script(req["surface"])
    if "decor" in req["modules"].get("plane", {}):
        import helmet_plumage

        return helmet_plumage.SCRIPT + code
    return code


def touch_markup():
    return """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>原场景观察</title><style>
*{box-sizing:border-box}body{margin:0;overflow:hidden;background:#101719;color:#dfebe9;
font:15px system-ui,sans-serif}
main{position:absolute;left:50%;top:50%;width:min(100vw,calc(100vh * 16 / 9));
aspect-ratio:16/9;transform:translate(-50%,-50%)}
#surface{display:block;width:100%!important;height:100%!important;touch-action:none}
aside{position:fixed;top:12px;left:12px;padding:6px 8px 6px 14px;border-radius:8px;
background:#101719ed;display:flex;align-items:center;gap:12px}
output{min-width:22px;font-variant-numeric:tabular-nums}
button{cursor:pointer;font:inherit;background:#283737;border:1px solid #63847f;
color:inherit;border-radius:5px;padding:6px 12px}button:focus-visible{outline:3px solid #f6bc67}
</style></head><body><main id="viewport"><canvas id="surface" width="1280" height="720">
</canvas></main><aside><label for="reading">场景回调</label><output id="reading" hidden></output>
<button type="button" id="restart">重新开始</button></aside></body></html>""".encode()


def markup(options):
    surface.validate(options)
    if "thermal" in options:
        import helmet_thermal
        page = helmet_thermal.page(options["width"], options["height"])
        if "nudge" in options:
            from helmet_thermal_keys import HINT, STYLE

            page = page.replace(b"</style>", STYLE.encode() + b"</style>")
            page = page.replace("松手后观察巢温。".encode(),
                                ("松手后观察巢温。也可按 Tab 选中旋钮，用"+HINT+"。").encode())
        return page
    w, h = options["width"], options["height"]
    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>场景试验</title><style>
*{{box-sizing:border-box}}body{{margin:0;overflow:hidden;color:#dfebe9;background:#101719;
font:15px system-ui,sans-serif}}main{{position:absolute;left:50%;top:50%;
width:min(100vw,calc(100vh * {w} / {h}));aspect-ratio:{w}/{h};
transform:translate(-50%,-50%);box-shadow:0 14px 90px #02070c77}}
#surface{{display:block;width:100%!important;height:100%!important;touch-action:none}}
aside{{position:fixed;top:50%;left:calc(50% + {w*50/h:.8f}vh + 32px);
transform:translateY(-50%);border-top:1px solid #65807e;padding-top:18px;
width:min(360px,calc(50vw - {w*50/h:.8f}vh - 48px))}}
label{{color:#aac2c1;letter-spacing:.13em;font-size:13px}}
output:not([hidden]){{display:block;line-height:1.4;font-variant-numeric:tabular-nums;
font-family:ui-monospace,monospace;font-size:clamp(8px,
  calc((50vw - {w*50/h:.8f}vh - 48px) / 16),23px);margin:8px 0 24px;white-space:nowrap}}
button{{cursor:pointer;font:inherit;border:1px solid #6d8683;background:#162324;
color:inherit;border-radius:6px;padding:10px 18px}}
button:hover{{background:#243736}}button:focus-visible{{outline:3px solid #f6bc67}}
@media(max-width:1199px) and (max-aspect-ratio:{w+360}/{h}){{aside{{left:auto;right:8px;top:8px;
transform:none;width:auto;padding:6px;background:#101719ed;border:0}}
label{{display:none}}output:not([hidden]){{font-size:16px;margin:0 0 4px}}
button{{padding:5px 9px}}}}
</style></head><body><main id="viewport"><canvas id="surface" width="{w}" height="{h}">
</canvas></main><aside><label for="reading">场景读数</label><output id="reading" hidden></output>
<button type="button" id="restart">重新开始</button></aside></body></html>""".encode()


# The bridge owns only the instrumentation. No readout values or app strings leave the page.
MONITOR = r"""
;(()=>{
 let last=null, capture=null, round=1, presses=0, edited=false, previousScene=null;
 let pressed=null, released=null, waiting=false, scenePick=null, pointerEvents=0;
 let sceneProof=null,thermalProof=null;
 const dropAt=__DROP_RELEASES__, cookLengths=__COOK_LENGTHS__;
 const washLengths=[9,11,12,14,...cookLengths], finishLength=__FINISH_LENGTH__;
 // Retain only a change flag in the isolated world, never the page's text in a receipt.
 const edits=new MutationObserver(()=>{edited=true});
 addEventListener('pointerdown',event=>{
   if(!event.isTrusted)return;
   pointerEvents++;
   pressed=released=null;
   if(event.isPrimary&&event.button===0&&event.buttons===1&&
      event.target===document.getElementById('surface')){
     presses++;
     if(event.pointerType==='mouse')pressed={node:event.target,out:document.getElementById('reading'),
       id:event.pointerId,round,presses,x:event.clientX,y:event.clientY,moved:false}
   }
 },true);
 addEventListener('pointermove',event=>{
   if(event.isTrusted&&pressed?.id===event.pointerId&&event.pointerType==='mouse'&&
      event.isPrimary&&event.buttons===1&&pressed.node===event.target&&
      (event.clientX!==pressed.x||event.clientY!==pressed.y))pressed.moved=true
 },true);
 addEventListener('pointerup',event=>{
   if(!event.isTrusted)return;
   pointerEvents++;
   released=pressed&&event.pointerType==='mouse'&&event.isPrimary&&event.button===0&&
     event.buttons===0&&pressed.id===event.pointerId&&pressed.node===event.target?pressed:null;
   if(released)released.dragged=released.moved&&
     (event.clientX-released.x)**2+(event.clientY-released.y)**2>144;
   if(released&&[8,15,27].includes(released.presses))released.at=performance.now();
   pressed=null
 },true);
 // The isolated clock starts before the scene sees the release. A late poll
 // may exceed the timer's maximum, but cannot explain a longer reported wait.
 function timerCompleted(raw,minimum){
   const ms=Number(raw),elapsed=performance.now()-released.at;
   if(!/^[1-9][0-9]{3}$/.test(raw)||ms<minimum||ms>minimum+4000||
      !(elapsed>=minimum&&ms<=elapsed+1)||
      (released.duration!==undefined&&released.duration!==ms))return 'invalid';
   released.duration=ms;
   return 'complete'
 }
 // Inspect without consuming the trusted pointer release needed by desktopSurface.
 globalThis.desktopWash=(expected,final=true)=>{
   if(typeof final!=='boolean'||![1,2].includes(expected))return 'invalid';
   if(!released?.dragged||presses!==8||released.presses!==8||round!==expected||
      released.round!==round||released.node!==document.getElementById('surface')||
      !released.out||released.out!==document.getElementById('reading')||
      released.out.textContent!=='8')return 'invalid';
   const d=released.node.dataset;
   if(d.round!==String(round)||d.presses!=='8'||d.hits!=='8'||d.ready!=='1')return 'invalid';
   if(d.stage==='6'&&d.transitioned==='0'&&d.washMs==='0')return 'waiting';
   return d.stage==='7'&&d.transitioned===(final?'1':'0')?
     timerCompleted(d.washMs,2500):'invalid'
 };
 // Keep the trusted release intact until the post-completion screenshot.
 globalThis.desktopCook=(expected,final=true)=>{
   const prev=previousScene;
   if(typeof final!=='boolean'||!cookLengths.includes(prev?.routeLength)||
      final!==(prev.routeLength===16)||
      ![1,2].includes(expected)||round!==expected||!released?.dragged||
      presses!==15||released.presses!==15||released.round!==round||
      released.node!==document.getElementById('surface')||
      !released.out||released.out!==document.getElementById('reading')||released.out!==prev.out||
      released.out.textContent!=='15'||prev?.presses!==14||prev.node!==released.node||
      prev.round!==round||prev.done||prev.cookMs!==0)return 'invalid';
   const d=released.node.dataset;
   if(d.round!==String(round)||d.presses!=='15'||d.hits!=='15'||d.ready!=='1'||
      d.washMs!==String(prev.washMs)||d.forwarded!=='15'||d.cancels!=='0'||
      d.picks!=='10'||d.endPicks!=='10'||d.drops!=='5'||d.endDrops!=='5')return 'invalid';
   if(d.stage==='11'&&d.transitioned==='0'&&d.cookMs==='0')return 'waiting';
   return d.stage==='12'&&d.transitioned===(final?'1':'0')?
     timerCompleted(d.cookMs,2000):'invalid'
 };
 globalThis.desktopPour=(expected,final=true)=>{
   const prev=previousScene;
   if(final!==true||prev?.routeLength!==finishLength||prev.presses!==26||
      prev.done||prev.pourMs!==0||prev.round!==round||![1,2].includes(expected)||
      round!==expected||!released?.dragged||presses!==27||released.presses!==27||
      released.round!==round||released.node!==prev.node||released.out!==prev.out||
      released.node!==document.getElementById('surface')||
      released.out!==document.getElementById('reading')||released.out.textContent!=='27')
     return 'invalid';
   const d=released.node.dataset;
   if(d.round!==String(round)||d.presses!=='27'||d.hits!=='27'||d.ready!=='1'||
      d.washMs!==String(prev.washMs)||d.cookMs!==String(prev.cookMs)||
      d.forwarded!=='27'||d.cancels!=='0'||d.picks!=='18'||d.endPicks!=='18'||
      d.drops!=='9'||d.endDrops!=='9')return 'invalid';
   if(d.stage==='20'&&d.transitioned==='0'&&d.pourMs==='0')return 'waiting';
   return d.stage==='21'&&d.transitioned==='1'?timerCompleted(d.pourMs,1100):'invalid'
 };
 for(const type of ['pointercancel','lostpointercapture'])addEventListener(type,event=>{
   if(event.isTrusted&&pressed?.id===event.pointerId)pressed=null
 },true);
 addEventListener('blur',event=>{
   if(event.isTrusted&&event.target===window)pressed=released=null
 },true);
 addEventListener('click',event=>{
   if(event.isTrusted&&event.target===document.getElementById('restart')){
      pressed=released=null;
      round++;presses=0
   }
 },true);
 function visible(el,box){
   if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true})||
      box.width<=0||box.height<=0||box.left<-.1||box.top<-.1||
      box.right>innerWidth+.1||box.bottom>innerHeight+.1)return false;
   for(const x of [.15,.5,.85])for(const y of [.15,.5,.85]){
     if(document.elementFromPoint(box.x+x*box.width,box.y+y*box.height)!==el)return false
   }
   return true
 }
 function inspect(touch,stages=[]){
   const node=document.getElementById('surface'),out=document.getElementById('reading');
   if(!(node instanceof HTMLCanvasElement)||!(out instanceof HTMLOutputElement)||
      node.closest('[data-private]')||out.closest('[data-private]')||out.children.length||
      document.querySelectorAll('#surface,#reading').length!==2)return null;
   const box=node.getBoundingClientRect();
   if(!visible(node,box)||node.dataset.presses!==String(presses)||
      node.dataset.round!==String(round)||! /^(0|[1-9][0-9]?)$/.test(node.dataset.hits))
     return null;
   const value=out.textContent;
   if(!touch&&value){
     const text=document.createRange();
     text.selectNodeContents(out);
     const rects=text.getClientRects(),b=out.getBoundingClientRect();
     // Hit tests alone miss clipped edge glyphs and alpha masks.
     for(let el=out;el;el=el.parentElement){
       const s=getComputedStyle(el);
       if(s.clipPath!=='none'||s.clip!=='auto'||s.maskImage!=='none'||
          (s.webkitMaskBoxImageSource&&s.webkitMaskBoxImageSource!=='none'))
         return "READOUT_LAYOUT"
       // The document's overflow is handled by the viewport check in visible().
       if(el!==out&&el!==document.body&&el!==document.documentElement&&rects.length===1){
         const r=el.getBoundingClientRect(),glyphs=rects[0];
         const left=r.left+el.clientLeft,top=r.top+el.clientTop;
         if((s.overflowX!=='visible'&&
             (glyphs.left<left-1||glyphs.right>left+el.clientWidth+1))||
            (s.overflowY!=='visible'&&
             (glyphs.top<top-1||glyphs.bottom>top+el.clientHeight+1)))return "READOUT_LAYOUT"
       }
     }
     if(rects.length!==1||rects[0].left<b.left-.5||rects[0].right>b.right+.5||
        rects[0].top<b.top-.5||rects[0].bottom>b.bottom+.5||
        out.scrollWidth>out.clientWidth+1||out.scrollHeight>out.clientHeight+1||
        b.left<box.right)return "READOUT_LAYOUT"
   }
   const current=visible(out,out.getBoundingClientRect())&&
     value.length>0&&value.length<48&&Number.isFinite(Number(value))&&
     String(Number(value))===value?value:null;
   const data={round,presses,
     hits:Number(node.dataset.hits),ready:current!==null,
     changed:current!==null&&last!==null&&last!==current,
     width:box.width,height:box.height,left:box.left,top:box.top};
   if(touch){
     for(const k of ['picks','drops','cancels','forwarded','endPicks','endDrops']){
       if(!/^(0|[1-9][0-9]?)$/.test(node.dataset[k]))return null;
       data[k]=Number(node.dataset[k])
     }
     if(node.dataset.ready!==(data.ready?'1':'0')||
        (data.ready&&current!==String(data.picks+data.drops)))return null
     const wash=washLengths.includes(stages.length), cook=cookLengths.includes(stages.length);
     const pour=stages.length===finishLength;
     if(Object.hasOwn(node.dataset,'transitioned')!==(stages.length>0)||
        Object.hasOwn(node.dataset,'stage')!==(stages.length>2)||
        Object.hasOwn(node.dataset,'washMs')!==wash||
        Object.hasOwn(node.dataset,'cookMs')!==cook||
        Object.hasOwn(node.dataset,'pourMs')!==pour)return null;
     if(stages.length){
       if(presses>=stages.length)return null;
       const drops=dropAt.filter(n=>presses>=n).length,picks=presses-drops;
       data.transitioned=presses===stages.length-1;
       if(wash){
         const raw=node.dataset.washMs;
         if(presses>=8){
           if(!/^[0-9]{4}$/.test(raw)||Number(raw)<2500||Number(raw)>6500)return null
         }else if(raw!=='0')return null;
         data.washMs=Number(raw)
       }
       if(cook){
         const raw=node.dataset.cookMs;
         if(presses>=15){
           if(!/^[0-9]{4}$/.test(raw)||Number(raw)<2000||Number(raw)>6000)return null
         }else if(raw!=='0')return null;
         data.cookMs=Number(raw)
       }
       if(pour){
         const raw=node.dataset.pourMs;
         if(presses>=27){
           if(!/^[0-9]{4}$/.test(raw)||Number(raw)<1100||Number(raw)>5100)return null
         }else if(raw!=='0')return null;
         data.pourMs=Number(raw)
       }
       if(node.dataset.transitioned!==(data.transitioned?'1':'0')||
          data.forwarded!==presses||data.hits!==presses||data.cancels!==0||
          data.picks!==picks||data.endPicks!==picks||
          data.drops!==drops||data.endDrops!==drops)return null;
       if(stages.length>2){
         if(node.dataset.stage!==String(stages[presses]))return null;
         data.stage=stages[presses]
       }
     }
   }
   return {node,out,data,current}
 }
 function snapshot(after,touch,stages,inline=false){
   // The post-PNG match belongs to one capture and cannot cross another sample.
   if(thermalProof){thermalProof=null;edits.disconnect()}
   if(inline&&(!touch||!cookLengths.includes(stages.length)||
      ![4,5,7,9,10,11,12,13,14].includes(presses)))
     return null;
   const sample=inspect(touch,stages);
   if(after&&inline&&capture?.inline&&(edited||edits.takeRecords().length)){
     edits.disconnect();
     scenePick=capture=null;
     return sample==='PRIVACY'?sample:'READOUT_CHANGED'
   }
   if(!sample||typeof sample==='string')return sample;
   const {node,out,data,current}=sample;
   if(after){
     const matching=capture&&capture.inline===inline&&capture.node===node&&capture.out===out&&
       Object.keys(data).length===Object.keys(capture.data).length&&
       Object.keys(data).every(k=>k==='changed'||capture.data[k]===data[k]);
     const stable=matching&&capture.current===current&&!edited&&!edits.takeRecords().length&&
       (!capture.thermal||snapped(node,current,capture.goal))&&
       (!capture.goal||thermalReady(capture.goal,sample));
     if(stable&&capture.goal)thermalProof=capture.goal;
     else edits.disconnect();
     scenePick=stable?capture.pick:null;
     capture=null;
     if(matching&&!stable&&!touch&&current!==null)return "READOUT_CHANGED";
     return stable
   }
   scenePick=null;
   let pick=null;
   if(inline&&(!data.ready||!data.changed||previousScene?.out!==out||
      previousScene.round!==round||previousScene.presses+1!==presses))return null;
   if(Object.hasOwn(data,'transitioned')){
     if(previousScene){
       const prev=previousScene;
       if(prev.routeLength!==stages.length||prev.paired!==Object.hasOwn(data,'stage'))return null;
       if(prev.round!==round){
         if(round!==prev.round+1||prev.node===node||prev.node.isConnected||
            !prev.done||presses!==0||data.transitioned)return null
       }else{
         if(prev.node!==node||(prev.presses>=8&&prev.washMs!==data.washMs))return null;
         if(prev.presses>=15&&prev.cookMs!==data.cookMs)return null;
         if(prev.presses>=27&&prev.pourMs!==data.pourMs)return null;
         const advance=prev.paired?presses!==prev.presses:data.transitioned!==prev.done;
         if(advance&&((!prev.paired&&!data.transitioned)||!released||
            released.node!==node||released.out!==out||released.round!==round||
            released.dragged!==dropAt.includes(presses)||
            released.presses!==presses||prev.presses+1!==presses))return null;
         if(advance&&released.duration!==(presses===8?data.washMs:
            presses===15?data.cookMs:presses===27?data.pourMs:undefined))return null;
         if(advance&&!released.dragged&&data.ready&&
            (stages.length===7||washLengths.includes(stages.length)))
           pick={node,out,round,presses,stages,pointerEvents}
       }
     }else if(data.transitioned||round!==1||presses!==0)return null;
     previousScene={node,out,round,presses,done:data.transitioned,washMs:data.washMs,
       cookMs:data.cookMs,pourMs:data.pourMs,paired:Object.hasOwn(data,'stage'),
       routeLength:stages.length}
   }
   released=null;
   edited=false;
   if(!touch)edits.observe(out,{subtree:true,characterData:true,childList:true});
   if(inline){
     // A transient replacement or a change restored before capture ends is still drift.
     edits.observe(out,{subtree:true,characterData:true,childList:true,attributes:true});
     for(let parent=out.parentElement;parent;parent=parent.parentElement)
       edits.observe(parent,{childList:true})
   }
   capture={node,out,data,current,pick,inline};
   last=current;
   return data
 }
 globalThis.desktopSurface=(after=false,touch=false,stages=[],inline=false)=>{
   const proof=sceneProof, unstable='SURFACE_UNSTABLE';
   if(!proof)return snapshot(after,touch,stages,inline);
   if(inline)return unstable;
   // A timed assertion must still observe the same pick on both sides of its PNG.
   let keep=false;
   try{
     const problem=proof.issue(after);
     if(problem)return problem;
     if(!touch||stages.length!==proof.stages.length||
        proof.stages.some((stage,i)=>stages[i]!==stage))return unstable;
     const result=snapshot(after,touch,stages);
     if(after)return result===true?true:unstable;
     if(!result||typeof result!=='object')return unstable;
     keep=true;
     return result
   }catch{return unstable}
   finally{
     if(!keep){
       proof.observer.disconnect();
       sceneProof=null;
       capture=null;
       scenePick=null
     }
   }
 };
 // Count distinct browser frame timestamps after a captured pick. This is
 // scheduling evidence only, not evidence that the renderer moved its camera.
 globalThis.desktopSceneWait=(roundNumber,hitCount,minimumMs,minimumFrames,limit=20000)=>
 new Promise(resolve=>{
   const pick=scenePick, unstable='SURFACE_UNSTABLE', timeout='CANVAS_SCENE_TIMEOUT';
   const short=hitCount===3||hitCount===20;
   if(waiting||capture||sceneProof||!pick||pick.round!==roundNumber||
      ![1,2].includes(roundNumber)||
      pick.presses!==hitCount||![1,2,3,6,18,19,20,23].includes(hitCount)||
      minimumMs!==(short?1000:3500)||minimumFrames!==(short?12:90)||
      !(limit===20000||limit===30000&&!short&&[26,28].includes(pick.stages.length)&&
        innerWidth===1920&&innerHeight===1080))
     return resolve(unstable);
   const {node,out,stages}=pick, start=performance.now();
   const expectedStage=stages[hitCount];
   scenePick=null;
   waiting=true;
   let observer,timer,raf,finished=false,changed=false,privateChange=false;
   let lastStamp=-1,frames=0,callbacks=0;
   function finish(result){
     if(finished)return;
     finished=true;
     clearTimeout(timer);
     cancelAnimationFrame(raf);
     if(typeof result==='string')observer?.disconnect();
     else sceneProof={issue,observer,stages};
     waiting=false;
     resolve(result)
   }
   function changes(records){
     for(const record of records){
       if(record.attributeName==='data-private')privateChange=true;
       else if(record.type!=='childList'||record.target===out)changed=true;
       else for(const removed of record.removedNodes){
         if(removed.contains(node)||removed.contains(out))changed=true
       }
     }
   }
   function issue(after=false){
     changes(observer.takeRecords());
     const status=statusForDesktop();
     if(privateChange||status.privateInput||node.closest('[data-private]')||
        out.closest('[data-private]'))return 'PRIVACY';
     if(changed||pressed||released||status.denied||!status.ready||
        (after?capture?.node!==node||capture.out!==out:!!capture)||
        pick.pointerEvents!==pointerEvents||
        round!==roundNumber||presses!==hitCount||!node.isConnected||!out.isConnected||
        node!==document.getElementById('surface')||out!==document.getElementById('reading'))
       return unstable;
     const sample=inspect(true,stages);
     if(!sample?.data?.ready||sample.data.stage!==expectedStage||sample.data.hits!==hitCount||
        sample.current!==String(hitCount))return unstable
   }
   function frame(stamp){
     if(finished)return;
     try{
       const problem=issue();
       if(problem)return finish(problem);
       const elapsed=performance.now()-start;
       if(elapsed>limit)return finish(timeout);
       if(!Number.isFinite(stamp)||stamp<0||stamp<lastStamp)return finish(unstable);
       if(stamp!==lastStamp){lastStamp=stamp;frames++}
       if(frames>=minimumFrames&&elapsed>=minimumMs)
         return finish({elapsedMs:Math.floor(elapsed),frames});
       if(++callbacks>=4096)return finish(timeout);
       raf=requestAnimationFrame(frame)
     }catch{return finish(unstable)}
   }
   try{
     timer=setTimeout(()=>finish(timeout),limit);
     observer=new MutationObserver(changes);
     const attrs=['id','hidden','data-private','data-round','data-presses','data-hits',
       'data-ready','data-stage','data-transitioned','data-wash-ms','data-picks','data-drops',
       'data-end-picks','data-end-drops','data-cancels','data-forwarded'];
     if(cookLengths.includes(stages.length))attrs.push('data-cook-ms');
     if(stages.length===finishLength)attrs.push('data-pour-ms');
     for(const target of [node,out]){
       for(let el=target;el;el=el.parentNode){
         observer.observe(el,{childList:true,attributes:true,attributeFilter:attrs,
           subtree:el===out,characterData:el===out})
       }
     }
     const problem=issue();
     if(problem)return finish(problem);
     raf=requestAnimationFrame(frame)
   }catch{return finish(unstable)}
 });
 // At the lower stop the original scene can suspend its own idle clock.
 // Require an independent, longer quiet window and an actual cold reading.
 function coldStop(goal){
   return !!goal?.arrow?.monitor&&goal.arrow.code==='ArrowLeft'&&goal.target===28
 }
 function snapped(node,current,goal){
   const {setpoint,rest}=node.dataset;
   const raw=Number(setpoint),idle=Number(rest);
   return Number.isFinite(raw)&&String(raw)===setpoint&&String(idle)===rest&&
     raw>=28-1e-8&&raw<=92+1e-8&&idle>=(coldStop(goal)?0:0.5)&&idle<=9&&
     Math.abs(raw-Math.round(raw))<=0.004&&current===String(Math.round(raw))
 }
 function thermalPrivate(el){
   return el&&(el.isContentEditable||
     el.closest('input,textarea,select,[role=textbox i],[role=searchbox i],[data-private]'))
 }
 function sameThermalNodes(goal){
   return goal.actual instanceof HTMLElement&&goal.state instanceof HTMLElement&&
     document.getElementById('actual')===goal.actual&&document.getElementById('state')===goal.state&&
     document.querySelectorAll('#actual,#state').length===2
 }
 // Observe both halves of a real key press in the isolated world. No pointer
 // release, page counter alone, or stale focus can stand in for this pair.
 let arrow=null;
 function atStop(node,out,target){
   const raw=Number(node.dataset.setpoint);
   return Number.isFinite(raw)&&String(raw)===node.dataset.setpoint&&
     raw>=28-1e-8&&raw<=92+1e-8&&Math.abs(raw-target)<=0.004&&
     out.isConnected&&out.textContent===String(target)&&!out.children.length
 }
 function atColdReading(value){
   const x=Number(value);
   return Number.isFinite(x)&&String(x)===value&&x>=28-1e-8&&Math.abs(x-28)<=0.004
 }
 function stableStop(records){
   // The bridge writes the live attributes every frame even if unchanged.
   // Check their intermediate values as well as the visible temperature.
   return records.every(m=>m.type==='attributes'&&atColdReading(m.oldValue))
 }
 function arrowValid(a,stage){
   const {node,out,count}=a;
   return a===arrow&&a.stage===stage&&document.hasFocus()&&!document.hidden&&
     (!a.monitor||(sameThermalNodes(a)&&stableStop(a.monitor.takeRecords())&&
       atStop(node,out,a.target)&&(a.target!==28||atColdReading(node.dataset.actual))))&&
     document.activeElement===node&&node===document.getElementById('surface')&&
     out===document.getElementById('reading')&&!thermalPrivate(node)&&
     !pressed&&!released&&a.events===pointerEvents&&a.round===round&&a.presses===presses&&
     node.dataset.keyPresses===String(count+(stage?1:0))&&
     node.dataset.keyHits===String(count+(stage?1:0))
 }
 function clearArrow(){
   arrow?.monitor?.disconnect();
   arrow?.controller.abort();
   arrow=null
 }
 globalThis.desktopArmArrow=(code,target,limit=false)=>{
   const sample=inspect(false);
   if(arrow||waiting||capture||!sample?.data?.ready||
      !['ArrowLeft','ArrowRight'].includes(code)||!Number.isInteger(target)||
      !Number.isInteger(Number(sample.current))||sample.current!==last)return false;
   if(limit===true){
     if(target!==(code==='ArrowLeft'?28:92)||sample.current!==String(target))return false
   }else if(limit!==false||target!==Number(sample.current)+(code==='ArrowRight'?1:-1))return false;
   const {node,out}=sample,count=Number(node.dataset.keyPresses);
   if(!Number.isInteger(count)||count<0||count>=60)return false;
   const a=arrow={node,out,count,code,target,stage:0,round,presses,events:pointerEvents,
     controller:new AbortController()};
   if(limit){
     // An outward press may settle without changing the number. Detect even
     // transient text replacements, including edits made by the key handler.
     a.actual=document.getElementById('actual');
     a.state=document.getElementById('state');
     if(!sameThermalNodes(a)){clearArrow();return false}
     a.monitor=new MutationObserver(records=>{if(!stableStop(records))a.stage=-1});
     const text={childList:true,characterData:true,subtree:true};
     a.monitor.observe(out,text);
     if(target===28){
       a.monitor.observe(a.actual,text);
       a.monitor.observe(node,{attributeOldValue:true,attributes:true,
         attributeFilter:['data-actual','data-setpoint']})
     }
   }
   if(!arrowValid(a,0)){clearArrow();return false}
   const opt={capture:true,signal:a.controller.signal};
   function onKey(e){
     const stage=e.type==='keydown'?0:1;
     if(!e.isTrusted||e.repeat||e.isComposing||e.altKey||e.metaKey||e.shiftKey||e.ctrlKey||
        e.target!==node||e.code!==code||e.key!==code||!arrowValid(a,stage))a.stage=-1;
     else a.stage++
   }
   for(const name of ['keydown','keyup'])addEventListener(name,onKey,opt);
   for(const name of ['blur','visibilitychange','pointercancel'])
     addEventListener(name,()=>{a.stage=-1},opt);
   return true
 };
 function thermalReady(goal,sample){
   if(goal.arrow&&!arrowValid(goal.arrow,2))return false;
   goal.depth=Math.max(goal.depth,1);
   if(!sample?.data?.ready||sample.node!==goal.node||sample.out!==goal.out||
      goal.round!==round||goal.presses!==presses||goal.events!==pointerEvents||
      pressed||released||!sameThermalNodes(goal)||thermalPrivate(goal.actual)||
      thermalPrivate(goal.state)||thermalPrivate(goal.out)||goal.actual.children.length||
      goal.state.children.length||Object.hasOwn(goal.node.dataset,'ready')||
      !snapped(goal.node,sample.current,goal))return false;
   goal.depth=Math.max(goal.depth,2);
   if(sample.current!==String(goal.target))return false;
   goal.depth=Math.max(goal.depth,3);
   const {setpoint,actual}=goal.node.dataset,temperature=Number(actual);
   if(!Number.isFinite(temperature)||String(temperature)!==actual||
      temperature<28-1e-8||temperature>92+1e-8||
      (coldStop(goal)&&Math.abs(temperature-28)>0.004)||
      Math.abs(temperature-Number(setpoint))>0.6||Math.abs(temperature-goal.target)>0.6||
      goal.actual.innerText!==temperature.toFixed(1))return false;
   goal.depth=Math.max(goal.depth,4);
   // Test the numeric glyphs, not the blank part of the wide instrument row.
   const range=document.createRange();
   range.selectNodeContents(goal.actual);
   const boxes=range.getClientRects();
   return boxes.length===1&&visible(goal.actual,boxes[0])&&
     visible(goal.state,goal.state.getBoundingClientRect())
 }
 function watchThermal(goal){
   // The displayed actual value may keep moving within the accepted band.
   // Hold the identity of all four elements and the phase text across the PNG.
   for(const target of [goal.node,goal.out,goal.actual,goal.state]){
     const text=target===goal.out||target===goal.state;
     edits.observe(target,{attributes:true,attributeFilter:['id','data-private','data-round'],
       childList:text,characterData:text,subtree:text});
     for(let p=target.parentElement;p;p=p.parentElement)
       edits.observe(p,{childList:true,attributes:true,attributeFilter:['id','data-private']})
   }
 }
 globalThis.desktopThermalMatched=async(...args)=>{
   const goal=thermalProof;
   if(!goal||goal.busy)return false;
   goal.busy=true;
   function valid(){
     const status=statusForDesktop();
     return goal===thermalProof&&!capture&&!waiting&&!edited&&!edits.takeRecords().length&&
       !status.privateInput&&!status.denied&&status.ready&&thermalReady(goal,inspect(false))
   }
   try{
     return args.length===2&&args[0]===goal.target&&args[1]===goal.hash&&valid()&&
       await globalThis.desktopText('#state',goal.hash)==='VISIBLE'&&valid()
   }catch{return false}
   finally{
     if(goal===thermalProof){thermalProof=null;edits.disconnect();if(goal.arrow)clearArrow()}
   }
 };
 globalThis.desktopSettleReadout=(thermal=false,...args)=>new Promise(resolve=>{
   const key=args.length===3?args.pop():null;
   if(key!==null&&(!arrow||arrow.code!==key||arrow.target!==args[0]||!arrowValid(arrow,2)))
     return resolve('SURFACE_UNSTABLE');
   const gesture=key?arrow:released;
   if(waiting||capture||!gesture)return resolve('SURFACE_UNSTABLE');
   const [target,hash]=args;
   if(args.length&&(args.length!==2||thermal!==true||!Number.isInteger(target)||
      target<28||target>92||typeof hash!=='string'||!/^[0-9a-f]{64}$/.test(hash)))
     return resolve('SURFACE_UNSTABLE');
   waiting=true;
   released=null;
   const {node,out}=gesture,start=performance.now();
   const goal=args.length?{target,hash,node,out,round,presses,events:pointerEvents,depth:0,
     arrow:key?arrow:null,
     actual:document.getElementById('actual'),state:document.getElementById('state')}:null;
   let timer,raf,observer,done=false,baseline,previous,quietStart,frames=0;
   let dirty=true,detached=false,privateChange=false;
   function finish(result){
     if(done)return;
     done=true;
     clearTimeout(timer);
     cancelAnimationFrame(raf);
     observer?.disconnect();
     waiting=false;
     if(key&&typeof result==='string')clearArrow();
     if(goal&&(!key||goal.arrow?.monitor)&&result==='READOUT_TIMEOUT'){
       // Diagnostic stage reached at least once. Never expose the sample itself.
       const names=['OBSERVE','SNAP','TARGET','TEMPERATURE','VISIBLE','STATE','QUIET'];
       return resolve('SETTLE_'+names[goal.depth])
     }
     resolve(result)
   }
   function changes(records){
     for(const change of records){
       if(change.attributeName==='data-private')privateChange=true;
       else if(change.type==='attributes')detached=true;
       else if(change.target===out||change.target===goal?.state||
               change.type==='characterData')dirty=true;
       else for(const removed of change.removedNodes){
         if(removed.contains(node)||removed.contains(out)||
            (goal&&(removed.contains(goal.actual)||removed.contains(goal.state))))detached=true
       }
     }
   }
   function check(){
     changes(observer.takeRecords());
     const status=statusForDesktop();
     if(privateChange||status.privateInput||node.closest('[data-private]')||
        out?.closest('[data-private]')||(goal&&(thermalPrivate(goal.actual)||
        thermalPrivate(goal.state)||thermalPrivate(out))))return 'PRIVACY';
     if(detached||capture||pressed||released||status.denied||!status.ready||
        (key&&!arrowValid(gesture,2))||
        (goal&&(!sameThermalNodes(goal)||pointerEvents!==goal.events))||
        round!==gesture.round||presses!==gesture.presses||Object.hasOwn(node.dataset,'ready')||
        node!==document.getElementById('surface')||out!==document.getElementById('reading'))
       return 'SURFACE_UNSTABLE';
     const sample=inspect(false);
     if(!sample)return 'SURFACE_UNSTABLE';
     if(typeof sample==='string')return sample;
     if(!sample.data.ready)return 'READOUT_LAYOUT';
     if(!baseline)baseline=sample.data;
     if(['width','height','left','top','hits'].some(k=>baseline[k]!==sample.data[k]))
       return 'SURFACE_UNSTABLE';
     return sample
   }
   async function frame(){
     if(done)return;
     try{
       let sample=check();
       if(typeof sample==='string')return finish(sample);
       let matched=!goal;
       if(goal&&thermalReady(goal,sample)){
         goal.depth=Math.max(goal.depth,5);
         const label=await globalThis.desktopText('#state',hash);
         if(done)return;
         if(label==='PRIVACY')return finish('PRIVACY');
         sample=check();
         if(typeof sample==='string')return finish(sample);
         matched=label==='VISIBLE'&&thermalReady(goal,sample)
         if(matched)goal.depth=6
       }
       const now=performance.now();
       if(now-start>(goal?20000:10000))return finish('READOUT_TIMEOUT');
       if(!matched||thermal&&!snapped(node,sample.current,goal)){
         dirty=true;
         raf=requestAnimationFrame(frame);
         return
       }
       if(dirty||sample.current!==previous){
         dirty=false;
         previous=sample.current;
         quietStart=now;
         frames=0
       }
       frames++;
       const quietMs=Math.floor(now-quietStart);
       if(frames>10000)return finish('READOUT_TIMEOUT');
       if(frames>=3&&quietMs>=(coldStop(goal)?500:150)){
         // Arm the normal screenshot observer before disconnecting the quiet-window observer.
         const state=globalThis.desktopSurface(false,false);
         if(!state?.ready)return finish('SURFACE_UNSTABLE');
         if(thermal)capture.thermal=true;
         if(goal){capture.goal=goal;watchThermal(goal)}
         return finish({state,wait:{elapsedMs:Math.floor(now-start),quietMs,frames,
           ...(coldStop(goal)?{restMs:Math.floor(Number(node.dataset.rest)*1000)}:{}),
           ...(thermal?{snapped:true}:{}),...(goal?{thermalMatched:true}:{})}})
       }
       raf=requestAnimationFrame(frame)
     }catch{return finish('SURFACE_UNSTABLE')}
   }
   try{
     timer=setTimeout(()=>finish('READOUT_TIMEOUT'),goal?20000:10000);
     observer=new MutationObserver(changes);
     const initial=check();
     if(typeof initial==='string')return finish(initial);
     for(const element of goal?[node,out,goal.actual,goal.state]:[node,out]){
       for(let el=element;el;el=el.parentNode){
         const text=el===out||el===goal?.state;
         observer.observe(el,{attributes:true,attributeFilter:['id','data-round','data-private'],
           childList:true,subtree:text,characterData:text})
       }
     }
     raf=requestAnimationFrame(frame)
   }catch{return finish('SURFACE_UNSTABLE')}
 });
})();
""".replace("__DROP_RELEASES__", json.dumps(DROP_RELEASES)).replace(
    "__COOK_LENGTHS__", json.dumps([len(route) for route in _COOK_ROUTES])
).replace("__FINISH_LENGTH__", str(len(_FINISH_STAGES)))


CALLBACKS = {"picks", "drops", "cancels", "forwarded", "endPicks", "endDrops"}


def _check_transition(row, count, stages):
    # A timer completion changes stage, not input, release or callback counts.
    require(type(count) is int and 0 <= count < len(stages))
    done = count == len(stages)-1
    drops = sum(count >= n for n in DROP_RELEASES)
    require(row["transitioned"] is done and row["cancels"] == 0)
    require(row["presses"] == row["forwarded"] == row["hits"] == count)
    require(row["picks"] == row["endPicks"] == count-drops)
    require(row["drops"] == row["endDrops"] == drops)
    if len(stages) > 2:
        require(type(row["stage"]) is int and row["stage"] == stages[count])
    if stages in _WASH_ROUTES:
        elapsed = row["washMs"]
        require(type(elapsed) is int and (2500 <= elapsed <= 6500 if count >= 8 else elapsed == 0))
    if stages in _COOK_ROUTES:
        elapsed = row["cookMs"]
        require(type(elapsed) is int and (2000 <= elapsed <= 6000 if count >= 15 else elapsed == 0))
    if stages == _FINISH_STAGES:
        elapsed = row["pourMs"]
        require(type(elapsed) is int and (1100 <= elapsed <= 5100 if count >= 27 else elapsed == 0))
    return done


def record(raw, options, viewport, image, touch=False):
    extra = CALLBACKS if touch else set()
    stages = transition_stages(options.get("transition")) if touch else ()
    if stages:
        extra = extra | {"transitioned"}
        if len(stages) > 2:
            extra = extra | {"stage"}
        if stages in _WASH_ROUTES:
            extra = extra | {"washMs"}
        if stages in _COOK_ROUTES:
            extra = extra | {"cookMs"}
        if stages == _FINISH_STAGES:
            extra = extra | {"pourMs"}
    require(type(raw) is dict and set(raw) == {
        "round", "presses", "hits", "ready", "changed", "width", "height", "left", "top"
    } | extra)
    if "washMs" in extra:
        require(all(type(raw[k]) is int for k in CALLBACKS | {"hits"}))
        _check_transition(raw, raw["presses"], stages)
    w, h = viewport["width"], viewport["height"]
    scale = min(w / options["width"], h / options["height"])
    width, height = scale * options["width"], scale * options["height"]
    for key, expected in (("width", width), ("height", height),
                          ("left", (w-width)/2), ("top", (h-height)/2)):
        require(type(raw[key]) in (int, float) and abs(raw[key]-expected) <= 1)
    row = {k:raw[k] for k in ("round", "presses", "hits", "ready", "changed")}
    row.update({k:raw[k] for k in extra})
    return dict(row, pixels=pixels.sample(image, w, h, options))


def check_rows(rows, steps, touch=False, *, transition=False, complete=True):
    require(type(rows) is list and len(rows) == len(steps) + 1)
    stages = transition_stages(transition)
    paired = len(stages) > 2
    wash = stages in _WASH_ROUTES
    first_round = []
    if transition:
        require(touch)
        if complete:
            check_transition_path(steps, transition if paired else {})
    extra = CALLBACKS if touch else set()
    if paired:
        extra = extra | {"stage"}
    # Elapsed milliseconds are not counters bounded by the number of presses.
    fields = extra | ({"transitioned"} if transition else set()) | ({"washMs"} if wash else set())
    if stages in _COOK_ROUTES:
        fields.add("cookMs")
    if stages == _FINISH_STAGES:
        fields.add("pourMs")
    prev = None
    cooled = False
    resume_base = None
    ceiling_press = None
    for i, row in enumerate(rows):
        require(type(row) is dict and set(row) == {
            "round", "presses", "hits", "ready", "changed", "pixels"
        } | fields)
        require(all(type(row[k]) is int for k in ("round", "presses", "hits")))
        require(0 <= row["hits"] <= row["presses"] <= 60 and 1 <= row["round"] <= 61)
        require(type(row["ready"]) is type(row["changed"]) is bool)
        if touch:
            require(all(type(row[k]) is int and 0 <= row[k] <= row["presses"] for k in extra))
            require(row["hits"] == row["picks"] + row["drops"])
            require(row["hits"] <= row["forwarded"])
            require(row["cancels"] + row["endPicks"] + row["endDrops"] <= row["forwarded"])
            require(row["ready"] or not row["forwarded"])
            same = prev and prev["round"] == row["round"]
            if same:
                require(all(row[k] >= prev[k] for k in extra))
                started = row["presses"] - prev["presses"]
                sent = row["forwarded"] - prev["forwarded"]
                require(0 <= sent <= started and (not prev["ready"] or sent == started))
                require(row["hits"] - prev["hits"] <= 1)
                ended = row["cancels"] - prev["cancels"]
                for total, key in (("picks", "endPicks"), ("drops", "endDrops")):
                    delta = row[key] - prev[key]
                    require(delta <= row[total] - prev[total])
                    require(not delta or steps[i-1]["action"] in {"up", "drag", "click"})
                    ended += delta
                require(ended <= 1)
                require(row["ready"] or not prev["ready"])
            require(row["changed"] == bool(prev and prev["ready"] and row["ready"]
                                           and prev["hits"] != row["hits"]))
        pix = row["pixels"]
        require(type(pix) is dict and set(pix) == {"sha256", "colors", "nonUniform"})
        require(type(pix["sha256"]) is str and re.fullmatch("[a-f0-9]{64}", pix["sha256"]))
        require(type(pix["colors"]) is int and 1 <= pix["colors"] <= 4096)
        require(type(pix["nonUniform"]) is bool)
        if transition:
            step = steps[i-1] if i else None
            reset = step == {"action": "click", "selector": "#restart"}
            hit = bool(step and step["action"] not in {"assert", "wait"} and not reset)
            count = (prev["presses"] if prev and not reset else 0) + int(hit)
            require(count < len(stages) and row["round"] <= 2)
            # A failed assertion retains a prefix only. Enforce the gesture order
            # on the retained part even when the final release was not observed.
            if hit:
                if count in DROP_RELEASES:
                    require(step["action"] == "drag" and
                            set(step) == {"action", "x", "y", "toX", "toY", "ms"})
                    source = first_round[count-2]
                    require(all(step[k] == source[k] for k in ("x", "y")))
                    require((step["x"]-step["toX"])**2 + (step["y"]-step["toY"])**2 > 144)
                else:
                    require(step["action"] == "click" and set(step) == {"action", "x", "y"})
                if row["round"] == 1:
                    first_round.append(step)
                else:
                    require(count <= len(first_round) and step == first_round[count-1])
            done = _check_transition(row, count, stages)
            if wash and prev and not reset and prev["presses"] >= 8:
                require(row["washMs"] == prev["washMs"])
            if stages in _COOK_ROUTES and prev and not reset and prev["presses"] >= 15:
                require(row["cookMs"] == prev["cookMs"])
            if stages == _FINISH_STAGES and prev and not reset and prev["presses"] >= 27:
                require(row["pourMs"] == prev["pourMs"])
            if prev:
                require(row["round"] == prev["round"] + int(reset))
                if hit or reset:
                    require(prev["ready"] and prev["pixels"]["nonUniform"])
                    require(prev["transitioned"] is reset)
            if count:
                require(row["ready"])
            if complete and i == len(steps):
                require(row["round"] == 2 and row["ready"] and (not paired or done))
        if not prev:
            require(row["round"] == 1 and not row["presses"] and not row["changed"])
        else:
            action = steps[i-1]
            if action["action"] == "key" and action.get("settleReadout"):
                limit = action.get("atLimit") is True
                if limit:
                    require((action["key"], action["thermalTarget"]) in
                            (("ArrowLeft", 28), ("ArrowRight", 92)))
                require(not touch and row["changed"] is (not limit) and row["round"] == prev["round"]
                        and row["presses"] == prev["presses"] and row["hits"] == prev["hits"])
            if action.get("takeover") is True:
                require(not touch and not cooled and
                        cooling_hit(steps, i-1, rows, complete=complete))
                if action.get("ceiling") is True:
                    # First pull from 28 to 68, then a distinct lower reading.
                    require(row["changed"] and any(r["changed"] for r in rows[2:i]))
                    ceiling_press = i
                cooled = True
                resume_base = prev
            if ceiling_press is not None and action["action"] == "up":
                require(any(r["changed"] for r in rows[ceiling_press+1:i+1]))
            if resume_base is not None:
                require(resume_hit(resume_base, row))
            if action["action"] == "cool":
                require(not touch and not cooled and
                        cooling_hit(steps, i-1, rows, after=True, complete=complete))
                cooled = True
                if action.get("resume") is True:
                    resume_base = row
            require(not row["changed"] or (row["ready"] and prev["ready"]))
            if row["round"] != prev["round"]:
                kind = action["action"]
                restart = (
                    (kind == "click" and action.get("selector") in {None, "#restart"})
                    or kind in {"up", "drag"}
                    or kind in {"key", "keydown", "keyup"} and action["key"] in {"Enter", "Space"}
                )
                require(restart and row["round"] == prev["round"] + 1 and row["presses"] == 0)
            else:
                require(action.get("selector") != "#restart" or action["action"] != "click")
                diff = row["presses"] - prev["presses"]
                require(0 <= diff <= 1)
                if not touch:
                    require(0 <= row["hits"] - prev["hits"] <= diff)
                require(not diff or action["action"] in {"down", "drag", "click"}
                        and action.get("selector") in {None, "#surface"})
                if action["action"] == "click" and action.get("selector") == "#surface":
                    require(diff == 1)
        prev = row


def round_ends(rows):
    return [row for row, nxt in zip(rows, rows[1:]+[None])
            if not nxt or nxt["round"] != row["round"]]


def summary(rows, touch=False):
    ends = round_ends(rows)
    return {
        "frames": len(rows),
        "rounds": rows[-1]["round"],
        "presses": sum(r["presses"] for r in ends),
        "hits": sum(r["hits"] for r in ends),
        **({"transitions": sum(r.get("stage", r["transitioned"]) for r in ends)}
           if touch and "transitioned" in rows[0] else {}),
        **({k: sum(r[k] for r in ends) for k in CALLBACKS} if touch else {}),
        **({"unattributed": sum(r["hits"]-r["endPicks"]-r["endDrops"] for r in ends)}
           if touch else {}),
        "readingChanges": sum(r["changed"] for prev, r in zip(rows, rows[1:])
                              if prev["round"] == r["round"]),
        "nonUniform": sum(r["pixels"]["nonUniform"] for r in rows),
        "distinct": len({r["pixels"]["sha256"] for r in rows}),
    }
