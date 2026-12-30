"""Versioned, single-canvas touch bridge for the desktop scene observer."""

import json
import re

_NAMES = ("entry", "init", "guide", "ready", "pick", "drop", "forward", "dispose")
_IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}")
_BINDINGS = {"act", "sync", "select", "result", "effect", "position", "guideSource"}
_VALUES = {"origin", "pickId", "command", "destination"}
_ITEM = {"item", "exists", "place", "phase", "guideTarget"}
_ITEM_VALUES = {"pickId", "itemId", "targetId", "originalPlace", "initialPhase"}
_WASH_VALUES = {"command", "finish", "place", "cleanPhase", "nextId"}
_RESERVED = {
    "__proto__", "prototype", "constructor", "__defineGetter__", "__defineSetter__",
    "__lookupGetter__", "__lookupSetter__", "hasOwnProperty", "isPrototypeOf",
    "propertyIsEnumerable", "toLocaleString", "toString", "valueOf", "then",
    "caller", "callee", "arguments", "call", "apply", "bind", "__esModule", "default",
}


def _binding(obj, fields, values):
    return (
        type(obj) is dict and set(obj) == fields | values
        and all(type(v) is str and v not in _RESERVED for v in obj.values())
        and all(_IDENT.fullmatch(obj[k]) for k in fields)
        and all(re.fullmatch("[A-Za-z0-9_:-]{1,64}", obj[k]) for k in values)
    )


def _workstation(t, options):
    prep = t["prep"]
    if (not _binding(prep, set(), {"command", "place", "toolId"})
            or prep["place"] != t["wash"]["nextId"]):
        raise ValueError("TRANSITION")
    # The workstation is exactly the destination named by the preceding guide.
    # No other new value can stand for a prior action, target or state.
    reserved = {t[k] for k in _VALUES}
    for part in ("next", "collect", "pack", "home", "wash"):
        reserved.update(v for k, v in t[part].items()
                        if not (part == "collect" and k in _ITEM)
                        and k != "pair" and (part, k) != ("wash", "nextId"))
    values = list(prep.values())
    if "cut" in t:
        cut = t["cut"]
        methods = {t["select"], t["sync"], options["forward"], options["dispose"]}
        if (not _binding(cut, {"animate"}, {"cutPhase", "nextId"})
                or cut["animate"] in methods):
            raise ValueError("TRANSITION")
        values.extend([cut["cutPhase"], cut["nextId"]])
        if "vessel" in t:
            v = t["vessel"]
            fields = {"status", "location", "started"}
            if (not _binding(v, fields, {"idle", "nextId", "command"})
                    or len({v[k] for k in fields} | {t["position"], t["collect"]["item"]}) != 5
                    or v["idle"] == cut["cutPhase"]
                    or v["command"] != t["collect"]["itemId"] + ":" + cut["nextId"]):
                raise ValueError("TRANSITION")
            values.extend([v["nextId"], v["command"]])
            if "cook" in t:
                c = t["cook"]
                # The effect value can share a spelling with a state field.
                names = {"command", "busy", "effect", "finish", "done", "nextId"}
                if (not _binding(c, set(), names)
                        or len(set(c.values())) != 6
                        or c["command"] != cut["nextId"] + ":" + v["nextId"]
                        or {c["busy"], c["done"]} & {v["idle"], cut["cutPhase"]}
                        or c["nextId"] in {t["origin"], prep["place"], cut["nextId"], v["nextId"]}):
                    raise ValueError("TRANSITION")
                if "drain" in t:
                    d = t["drain"]
                    phases = {t["collect"]["initialPhase"], t["wash"]["cleanPhase"],
                              cut["cutPhase"], v["idle"], c["busy"], c["done"]}
                    if (not _binding(d, set(), {"command", "done"})
                            or d["command"] != cut["nextId"] + ":" + c["nextId"]
                            or d["done"] in phases | {d["command"]}):
                        raise ValueError("TRANSITION")
    if len(set(values)) != len(values) or reserved.intersection(values):
        raise ValueError("TRANSITION")


def _parcel_protocol(t):
    if "parcel" not in t and "pour" not in t:
        return
    from helmet_stage import parcel_stop

    try:
        parcel_stop(t)
    except ValueError:
        raise ValueError("TRANSITION") from None
    p = t["parcel"]
    names = {t["position"], t["collect"]["item"], t["vessel"]["status"],
             t["vessel"]["location"], t["vessel"]["started"]}
    if (not _binding(p, {"item"}, {"stop", "doorId", "command", "room", "stockId",
                                  "load", "unload"})
            or p["item"] in names
            or p["room"] in {t["origin"], t["destination"], t["next"]["destination"],
                             t["pack"]["packedPlace"], t["cook"]["nextId"]}
            or t["pack"]["packedPlace"] == t["cook"]["nextId"]
            or p["load"] != p["item"] + ":" + t["collect"]["targetId"]
            or p["unload"] != p["item"] + ":" + t["cook"]["nextId"]):
        raise ValueError("TRANSITION")
    ids = [p["doorId"], p["stockId"], p["item"]]
    previous = {t["pickId"], t["next"]["pickId"], t["pack"]["returnId"],
                t["collect"]["targetId"], t["collect"]["itemId"],
                t["cook"]["nextId"], t["cut"]["nextId"], t["collect"]["pickId"]}
    commands = [t["command"], t["next"]["command"], t["home"]["command"],
                p["command"], p["stockId"], p["load"], p["unload"]]
    if (len(set(ids)) != 3 or previous.intersection(ids) or p["command"] == p["doorId"]
            or len(set(commands)) != len(commands)):
        raise ValueError("TRANSITION")
    if "pour" in t:
        f = t["pour"]
        if (not _binding(f, {"collection", "wearing"},
                         {"command", "finish", "effect", "award", "nextId"})
                or len(names | {p["item"], f["collection"], f["wearing"]}) != len(names)+3
                or f["command"] != t["cut"]["nextId"] + ":" + p["item"]
                or len({f["command"], f["finish"], f["effect"]}) != 3
                or f["nextId"] in previous | set(ids)
                or {f["command"], f["finish"]}.intersection(commands)):
            raise ValueError("TRANSITION")


def _item_protocol(t, options):
    if ("parcel" in t or "pour" in t) and "drain" not in t:
        raise ValueError("TRANSITION")
    if "drain" in t and "cook" not in t:
        raise ValueError("TRANSITION")
    if ("cook" in t and "vessel" not in t) or ("vessel" in t and "cut" not in t):
        raise ValueError("TRANSITION")
    if ("cut" in t and "prep" not in t) or ("prep" in t and "wash" not in t):
        raise ValueError("TRANSITION")
    if "wash" in t and "home" not in t:
        raise ValueError("TRANSITION")
    if "home" in t and "pack" not in t:
        raise ValueError("TRANSITION")
    if "collect" not in t and "pack" not in t:
        return
    c = t.get("collect")
    if ("next" not in t or not _binding(c, _ITEM, _ITEM_VALUES)
            or c["item"] == t["position"] or c["guideTarget"] == t["guideSource"]
            or len({c["exists"], c["place"], c["phase"]}) != 3
            or len({c["pickId"], c["itemId"], c["targetId"]}) != 3
            or c["pickId"] == t["next"]["pickId"]):
        raise ValueError("TRANSITION")
    if "pack" in t:
        p = t["pack"]
        if (not _binding(p, {"pair"}, {"command", "packedPlace", "returnId"})
                or p["pair"] in {t["act"], options["init"], options["guide"]}
                or p["packedPlace"] == c["originalPlace"]
                or p["command"] == c["pickId"] or p["returnId"] == c["itemId"]):
            raise ValueError("TRANSITION")
        if "home" in t:
            home = t["home"]
            if (not _binding(home, set(), {"command", "targetId"})
                    or home["command"] in {
                        t["command"], t["next"]["command"], c["pickId"], p["command"],
                    }
                    or home["targetId"] in {c["itemId"], c["targetId"]}):
                raise ValueError("TRANSITION")
            if "wash" in t:
                wash = t["wash"]
                if (not _binding(wash, set(), _WASH_VALUES)
                        or wash["command"] == wash["finish"]
                        or wash["place"] == p["packedPlace"]
                        or wash["cleanPhase"] == c["initialPhase"]
                        or wash["nextId"] in {c["itemId"], home["targetId"]}):
                    raise ValueError("TRANSITION")
                if "prep" in t:
                    _workstation(t, options)


def validate(options):
    """One exact logical size and eight distinct, direct bindings."""
    if (
        type(options) is not dict
        or set(options) - {"transition"} != {"width", "height", *_NAMES}
        or any(type(key) is not str for key in options)
        or type(options["width"]) is not int
        or type(options["height"]) is not int
        or (options["width"], options["height"]) != (1280, 720)
        or any(type(options[k]) is not str or not _IDENT.fullmatch(options[k])
               or options[k] in _RESERVED for k in _NAMES)
        or len({options[k] for k in _NAMES}) != len(_NAMES)
    ):
        raise ValueError("TOUCH")
    if "transition" in options:
        t = options["transition"]
        optional = {"next", "collect", "pack", "home", "wash", "prep", "cut", "vessel",
                    "cook", "drain", "parcel", "pour"}
        if (
            type(t) is not dict
            or set(t) - optional != _BINDINGS | _VALUES
            or any(type(t[k]) is not str or t[k] in _RESERVED for k in _BINDINGS | _VALUES)
            or not all(_IDENT.fullmatch(t[k]) for k in _BINDINGS)
            or not all(re.fullmatch("[A-Za-z0-9_:-]{1,64}", t[k]) for k in _VALUES)
            or t["act"] in (options["init"], options["guide"])
            or len({t["sync"], t["select"], options["forward"], options["dispose"]}) != 4
            or t["result"] == t["effect"] or t["origin"] == t["destination"]
        ):
            raise ValueError("TRANSITION")
        if "next" in t:
            second = t["next"]
            if (type(second) is not dict or set(second) != _VALUES - {"origin"}
                    or any(type(v) is not str or not re.fullmatch("[A-Za-z0-9_:-]{1,64}", v)
                           or v in _RESERVED or v == t[k] for k, v in second.items())
                    or second["destination"] == t["origin"]):
                raise ValueError("TRANSITION")
        _item_protocol(t, options)
        _parcel_protocol(t)


def check_path(steps, paired=False, *, collect=False, pack=False, home=False, wash=False,
               prep=False, cut=False, vessel=False, cook=False, drain=False, parcel=None):
    """Preserve the one-pick path. Multi-step routes must repeat after remount."""
    from helmet_stage import DROP_RELEASES, PARCEL_ROUTES

    if parcel is not None and (not drain or type(parcel) is not str or parcel not in PARCEL_ROUTES):
        raise ValueError("TRANSITION_PATH")
    actions = [step for step in steps if step["action"] not in {"wait", "assert"}]
    if ((drain and not cook) or (cook and not vessel) or (vessel and not cut) or (cut and not prep)
            or (prep and not wash)
            or (wash and not home) or (home and not pack) or (pack and not collect)
            or (collect and not paired)):
        raise ValueError("TRANSITION_PATH")
    if paired:
        n = 2 + int(collect) + 2*int(pack) + int(home) + 2*int(wash) + 2*int(prep) + int(cut)
        n += 2*int(vessel) + 2*int(cook) + 2*int(drain)
        if parcel:
            n = len(PARCEL_ROUTES[parcel]) - 1
        drags = tuple(release-1 for release in DROP_RELEASES if release <= n)
        if (len(actions) != 2*n+1 or actions[n] != {"action": "click", "selector": "#restart"}
                or actions[:n] != actions[n+1:]
                or any(set(s) != {"action", "x", "y"} or s["action"] != "click"
                       for i, s in enumerate(actions[:n]) if i not in drags)):
            raise ValueError("TRANSITION_PATH")
        for i in drags:
            pick, drag = actions[i-1:i+1]
            if (set(drag) != {"action", "x", "y", "toX", "toY", "ms"}
                    or any(type(drag[k]) is not int for k in ("x", "y", "toX", "toY", "ms"))
                    or drag["action"] != "drag" or drag["x"] != pick["x"]
                    or drag["y"] != pick["y"]
                    or (drag["x"]-drag["toX"])**2 + (drag["y"]-drag["toY"])**2 <= 144):
                raise ValueError("TRANSITION_PATH")
        return
    if (len(actions) not in (2, 3)
            or set(actions[0]) != {"action", "x", "y"} or actions[0]["action"] != "click"
            or actions[1] != {"action": "click", "selector": "#restart"}
            or len(actions) == 3 and actions[2] != actions[0]):
        raise ValueError("TRANSITION_PATH")


def script(options) -> bytes:
    validate(options)
    config = json.dumps(options, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    # Keep the exact pre-return script for every older contract. Expand only
    # fixed template fragments, before inserting any caller-supplied strings.
    home = "home" in options.get("transition", {})
    adapter = re.sub(r"/\*HOME\*/(.*?)/\*END\*/", r"\1" if home else "", _ADAPTER,
                     flags=re.DOTALL)
    if "wash" in options.get("transition", {}):
        adapter = _wash_adapter(adapter)
        if "prep" in options["transition"]:
            adapter = _workstation_adapter(adapter)
            if "vessel" in options["transition"]:
                adapter = _vessel_adapter(adapter)
                if "cook" in options["transition"]:
                    adapter = _cook_adapter(adapter)
                    if "drain" in options["transition"]:
                        adapter = _drain_adapter(adapter)
                        if "parcel" in options["transition"]:
                            adapter = _parcel_adapter(adapter, options["transition"])
    return adapter.replace("__CONFIG__", config).encode("ascii")


def _wash_adapter(adapter):
    """Extend only the expanded return template, before any private bindings enter it."""
    edits = (
        ("const finalStage=home?5:pack?4:collect?3:actions.length;",
         "const wash=route.wash, finalStage=7;"),
        ("stage:0,", "stage:0,washTimer:null,washMs:0,"),
        ("if(paired)data.stage=String(run.stage)",
         "data.stage=String(run.stage);data.washMs=String(run.washMs)"),
        ("if(run.stage===4)\n        return !run.chosen",
         """if(run.stage>=5){
        if(run.stage!==5)return false;
        if(!run.chosen)return !run.dragged&&kind==="picks"&&id===collect.itemId;
        return run.dragged&&kind==="drops"&&id===collect.itemId&&target===home.targetId
      }
      if(run.stage===4)
        return !run.chosen"""),
        ("""if(run.stage===5){
        guard(!run.chosen&&field(state,route.position)===route.origin);
        guard(source===collect.itemId&&field(hint,collect.guideTarget)===home.targetId);
        return itemState()
      }""", "if(run.stage>=5)return washState(state,hint,run.stage);"),
        ("run.verify=inspect;", _WASH_COMMIT + "\n    run.verify=inspect;"),
        ("if(run.stage===3&&!run.chosen){",
         """if(run.stage===5&&run.chosen)return startWash(id,target,before);
      if((run.stage===3||run.stage===5)&&!run.chosen){"""),
        ("run.closing=true;", """run.closing=true;
    if(run.washTimer!==null)clearTimeout(run.washTimer);
    run.washTimer=null;"""),
        ('listen(c,"pointerdown",e=>{', '''listen(c,"pointerdown",e=>{
      if(run.stage===6){phase="TRANSITION";guard(false)}'''),
    )
    return _expand(adapter, edits)


def _expand(adapter, edits):
    for anchor, replacement in edits:
        if adapter.count(anchor) != 1:
            raise ValueError("TRANSITION")
        adapter = adapter.replace(anchor, replacement)
    return adapter


def _workstation_adapter(adapter):
    """Only expand the fixed post-wash branch. Keep previous contracts byte-for-byte."""
    return _expand(adapter, (
        ("const wash=route.wash, finalStage=7;", """const wash=route.wash, prep=route.prep;
  const cut=Object.hasOwn(route,"cut")?route.cut:null, finalStage=cut?9:8;"""),
        ("if(run.stage!==5)return false;", """if(run.stage===8)
          return !!cut&&!run.chosen&&!run.dragged&&kind==="picks"&&id===prep.toolId;
        if(run.stage===7){
          if(!run.chosen)return !run.dragged&&kind==="picks"&&id===collect.itemId;
          return run.dragged&&kind==="drops"&&id===collect.itemId&&target===prep.place
        }
        if(run.stage!==5)return false;"""),
        ("guard(stage===5||stage===6||stage===7);", """if(stage>=8){
        guard((stage===8||stage===9&&cut)&&field(progress,route.position)===route.origin);
        const item=field(progress,collect.item);
        guard(!Array.isArray(item)&&field(item,collect.exists)===true);
        guard(field(item,collect.place)===prep.place);
        guard(field(item,collect.phase)===(stage===8?wash.cleanPhase:cut.cutPhase));
        guard(field(guideValue,route.guideSource)===(stage===8?prep.toolId:collect.itemId));
        if(stage===8)guard(!Object.hasOwn(guideValue,collect.guideTarget));
        else guard(field(guideValue,collect.guideTarget)===cut.nextId);
        return item
      }
      guard(stage===5||stage===6||stage===7);"""),
        ("if((run.stage===3||run.stage===5)&&!run.chosen){", """if(run.stage>=7){
        guard(run.washTimer===null&&run.washMs>=2500&&run.washMs<=6500);
        if(run.stage===7&&run.chosen){
          guard(run.dragged&&id===collect.itemId&&target===prep.place);
          const command=pair(id,target);
          guard(command===prep.command&&active(run)&&inspect()===before);
          washAction(command,null)
        }else if(run.stage===8){
          guard(cut&&!run.dragged&&!run.chosen&&id===prep.toolId&&target===undefined);
          washAction(id,null);
          const placed=inspect();
          guard(run.animate(id)===undefined&&active(run)&&inspect()===placed)
        }
        if(run.stage>=8){
          run.transitioned=run.stage===finalStage;
          publish(run);
          return
        }
      }
      if((run.stage===3||run.stage===5||run.stage===7)&&!run.chosen){"""),
        ("run.select=bind(handle,route.select)", """run.select=bind(handle,route.select);
      if(cut)run.animate=bind(handle,cut.animate)"""),
        ("run.sync=run.select=null;", "run.sync=run.select=run.animate=null;"),
    ))


def _vessel_adapter(adapter):
    """Extend the cut route only. Reuse the original pair, action and state guards."""
    return _expand(adapter, (
        ('const cut=Object.hasOwn(route,"cut")?route.cut:null, finalStage=cut?9:8;',
         'const cut=route.cut, vessel=route.vessel, finalStage=10;'),
        ("if(run.stage===8)\n          return !!cut", """if(run.stage===9){
          if(!run.chosen)return !run.dragged&&kind==="picks"&&id===collect.itemId;
          return run.dragged&&kind==="drops"&&id===collect.itemId&&target===cut.nextId
        }
        if(run.stage===8)
          return !!cut"""),
        ("if(stage>=8){", """if(stage>=9){
        const loaded=stage===10;
        guard((stage===9||loaded)&&field(progress,route.position)===route.origin);
        guard(field(progress,vessel.status)===(loaded?cut.cutPhase:vessel.idle));
        guard(field(progress,vessel.location)===route.origin&&field(progress,vessel.started)===0);
        const item=field(progress,collect.item);
        guard(!Array.isArray(item)&&field(item,collect.exists)===true);
        guard(field(item,collect.place)===(loaded?cut.nextId:prep.place));
        guard(field(item,collect.phase)===cut.cutPhase);
        guard(field(guideValue,route.guideSource)===(loaded?cut.nextId:collect.itemId));
        guard(field(guideValue,collect.guideTarget)===(loaded?vessel.nextId:cut.nextId));
        return item
      }
      if(stage>=8){"""),
        ("if(run.stage===7&&run.chosen){", """if(run.stage===9){
          guard(id===collect.itemId);
          if(!run.chosen){
            guard(!run.dragged&&target===undefined);
            run.select(id);
            guard(active(run)&&inspect()===before);
            run.chosen=true
          }else{
            guard(run.dragged&&target===cut.nextId);
            const command=pair(id,target);
            guard(command===vessel.command&&active(run)&&inspect()===before);
            washAction(command,null)
          }
        }else if(run.stage===7&&run.chosen){"""),
    ))


def _cook_adapter(adapter):
    """Specialize only the already expanded vessel observer, before binding names."""
    return _expand(adapter, (
        ("vessel=route.vessel, finalStage=10;",
         "vessel=route.vessel, cook=route.cook, finalStage=12;"),
        ("washTimer:null,washMs:0,",
         "washTimer:null,washMs:0,cookTimer:null,cookMs:0,cookEpoch:0,"),
        ("data.washMs=String(run.washMs)",
         "data.washMs=String(run.washMs);data.cookMs=String(run.cookMs)"),
        ("run.closing=true;", """run.closing=true;
    if(run.cookTimer!==null)clearTimeout(run.cookTimer);
    run.cookTimer=null;"""),
        ('if(run.stage===6){phase="TRANSITION";',
         'if(run.stage===6||run.stage===11){phase="TRANSITION";'),
        ("if(run.stage===9){\n          if(!run.chosen)return", """if(run.stage===10){
          if(!run.chosen)return !run.dragged&&kind==="picks"&&id===cut.nextId;
          return run.dragged&&kind==="drops"&&id===cut.nextId&&target===vessel.nextId
        }
        if(run.stage===9){
          if(!run.chosen)return"""),
        ("if(stage>=9){", """if(stage>=11){
        guard((stage===11||stage===12)&&field(progress,route.position)===route.origin);
        guard(field(progress,vessel.status)===(stage===11?cook.busy:cook.done));
        guard(field(progress,vessel.location)===vessel.nextId);
        guard(run.cookEpoch>0&&field(progress,vessel.started)===run.cookEpoch);
        const item=field(progress,collect.item);
        guard(!Array.isArray(item)&&field(item,collect.exists)===true);
        guard(field(item,collect.place)===cut.nextId&&field(item,collect.phase)===cut.cutPhase);
        guard(field(guideValue,route.guideSource)===(stage===11?vessel.nextId:cut.nextId));
        if(stage===11)guard(!Object.hasOwn(guideValue,collect.guideTarget));
        else guard(field(guideValue,collect.guideTarget)===cook.nextId);
        return item
      }
      if(stage>=9){"""),
        ("const previous=state, priorHint=hint, stage=run.stage, old=inspect();",
         """const previous=state, priorHint=hint, stage=run.stage, old=inspect();
      const beforeTime=stage===10?Date.now():0;"""),
        ("const next=field(response,route.result), item=field(next,collect.item);",
         """const next=field(response,route.result), item=field(next,collect.item);
      if(stage>=10)guard(Reflect.ownKeys(response).length===2);
      if(stage===10){
        const stamp=field(next,vessel.started);
        guard(run.cookEpoch===0&&Number.isSafeInteger(stamp)&&stamp>0);
        guard(stamp>=beforeTime&&stamp<=Date.now());
        run.cookEpoch=stamp
      }"""),
        ("run.verify=inspect;", _COOK_COMMIT + "\n    run.verify=inspect;"),
        ("if(run.stage===9){\n          guard(id===collect.itemId);",
         """if(run.stage===10)return startCook(id,target,before);
        if(run.stage===9){
          guard(id===collect.itemId);"""),
    ))


def _drain_adapter(adapter):
    """Extend only the cooked route. Reuse the synchronous select, pair and drop path."""
    return _expand(adapter, (
        ("cook=route.cook, finalStage=12;", "cook=route.cook, drain=route.drain, finalStage=13;"),
        ("if(run.stage<2){", """if(run.stage===0){
        guard(field(state,vessel.status)===vessel.idle&&field(state,vessel.location)===route.origin);
        guard(field(state,vessel.started)===0)
      }
      if(run.stage<2){"""),
        ("if(run.stage===10){\n          if(!run.chosen)return", """if(run.stage===12){
          if(!run.chosen)return !run.dragged&&kind==="picks"&&id===cut.nextId;
          return run.dragged&&kind==="drops"&&id===cut.nextId&&target===cook.nextId
        }
        if(run.stage===10){
          if(!run.chosen)return"""),
        ("if(stage>=11){", """if(stage===13){
        guard(field(progress,route.position)===route.origin);
        guard(field(progress,vessel.status)===drain.done);
        guard(field(progress,vessel.location)===cook.nextId);
        guard(run.cookEpoch>0&&field(progress,vessel.started)===run.cookEpoch);
        const item=field(progress,collect.item);
        guard(!Array.isArray(item)&&field(item,collect.exists)===true);
        guard(field(item,collect.place)===cut.nextId&&field(item,collect.phase)===cut.cutPhase);
        guard(field(guideValue,route.guideSource)===route.pickId);
        guard(!Object.hasOwn(guideValue,collect.guideTarget));
        return item
      }
      if(stage>=11){"""),
        ("if(run.stage===9){\n          guard(id===collect.itemId);",
         """if(run.stage===9||run.stage===12){
          const draining=run.stage===12;
          if(draining)guard(run.cookTimer===null&&run.cookMs>=2000&&run.cookMs<=6000);
          guard(id===(draining?cut.nextId:collect.itemId));"""),
        ("guard(run.dragged&&target===cut.nextId);",
         "guard(run.dragged&&target===(draining?cook.nextId:cut.nextId));"),
        ("guard(command===vessel.command&&active(run)&&inspect()===before);",
         "guard(command===(draining?drain.command:vessel.command)&&active(run)&&inspect()===before);"),
    ))


def _parcel_adapter(adapter, transition):
    """Bind the second trip to real scene callbacks, without touching older scripts."""
    from helmet_stage import transition_stages

    terminal = transition_stages(transition)[-1]
    edits = (
        ("drain=route.drain, finalStage=13;",
         "drain=route.drain, parcel=route.parcel, pour=route.pour, finalStage=" +
         str(terminal) + ";\n  " + _PARCEL_TRIP),
        ("if(run.stage<actions.length)return kind", """if(run.stage>=13){
        const step=trip[run.stage-13];
        if(!step||run.stage>=finalStage||step[0]!==id)return false;
        if(!run.chosen)return !run.dragged&&kind==="picks";
        return run.dragged&&kind==="drops"&&step[1]!==null&&target===step[1]
      }
      if(run.stage<actions.length)return kind"""),
        ("const inspect=()=>{", """const parcelPins=new WeakMap();
    const inspect=()=>{
      parcelFields(state,run.stage);"""),
        ("if(stage===13){", """if(stage>13)return parcelState(progress,guideValue,stage);
      if(stage===13){"""),
        ("run.verify=inspect;", _PARCEL_COMMIT + "\n    run.verify=inspect;"),
        ("const before=inspect();", """const before=inspect();
      if(run.stage>=13)return commitParcel(id,target,before);"""),
        ("const response=act(state,command);\n      const next=field(response,route.result),",
         """const prior=parcelFields(state,stage);
      const response=act(state,command);
      const next=field(response,route.result),"""),
        ("guard(next!==previous&&item!==old&&field(response,route.effect)===effect);",
         """guard(next!==previous&&item!==old&&field(response,route.effect)===effect);
      if(stage>=12){
        const fresh=parcelFields(next,stage+1);
        guard(prior.box!==fresh.box&&(!pour||prior.history!==fresh.history))
      }"""),
        ("guard(active(run)&&inspect()===item&&washState(previous,priorHint,stage)===old)",
         """guard(active(run)&&inspect()===item&&washState(previous,priorHint,stage)===old);
      const unchanged=parcelFields(previous,stage);
      guard(prior.box===unchanged.box&&prior.history===unchanged.history)"""),
    )
    adapter = _expand(adapter, edits)
    if "pour" not in transition:
        return adapter
    return _expand(adapter, (
        ("cookTimer:null,cookMs:0,", "cookTimer:null,cookMs:0,pourTimer:null,pourMs:0,"),
        ("data.cookMs=String(run.cookMs)",
         "data.cookMs=String(run.cookMs);data.pourMs=String(run.pourMs)"),
        ("run.closing=true;", """run.closing=true;
    if(run.pourTimer!==null)clearTimeout(run.pourTimer);
    run.pourTimer=null;"""),
        ("run.stage===6||run.stage===11", "run.stage===6||run.stage===11||run.stage===20"),
        ("run.verify=inspect;", _POUR_COMMIT + "\n    run.verify=inspect;"),
        ("washAction(command,null);\n      run.transitioned=run.stage===finalStage;",
         """if(run.stage===19)return startPour(command);
      washAction(command,null);
      run.transitioned=run.stage===finalStage;"""),
    ))


# Pick, optional drop target, command. Never call act with the guide value.
_PARCEL_TRIP = r"""const trip=[
    [route.pickId,null,route.command],
    [parcel.doorId,null,parcel.command],
    [parcel.stockId,null,parcel.stockId],
    [parcel.item,collect.targetId,parcel.load],
    [pack.returnId,null,home.command],
    [parcel.item,cook.nextId,parcel.unload],
    [cut.nextId,parcel.item,pour?.command],
    [cut.nextId,parcel.item,null],
    [pour?.nextId,null,null]
  ];"""


_PARCEL_COMMIT = r"""function parcelFields(progress,stage){
      const box=field(progress,parcel.item), item=field(progress,collect.item);
      guard(box&&!Array.isArray(box)&&box!==item);
      guard(field(box,collect.exists)===(stage>=16));
      const place=stage<17?parcel.room:stage<19?pack.packedPlace:cook.nextId;
      guard(field(box,collect.place)===place);
      const history=pour?field(progress,pour.collection):null;
      if(pour){
        const awarded=stage===21;
        guard(Array.isArray(history)&&history.length===(awarded?1:0));
        if(awarded)guard(field(history,"0")===pour.award);
        guard(field(progress,pour.wearing)===(awarded?pour.award:null))
      }
      // Pin each returned state before guide, sync, select and animation.
      // Equal values cannot excuse a scene restoring the previous references.
      if(stage>=12){
        const pinned=parcelPins.get(progress);
        if(pinned)guard(pinned.item===item&&pinned.box===box&&pinned.history===history);
        else parcelPins.set(progress,{item,box,history})
      }
      return {box,history}
    }
    function parcelState(progress,guideValue,stage){
      guard(stage>=14&&stage<=finalStage);
      const room=stage===14?route.destination:stage<=17?parcel.room:route.origin;
      guard(field(progress,route.position)===room);
      guard(field(progress,vessel.status)===(stage===21?vessel.idle:drain.done));
      guard(field(progress,vessel.location)===cook.nextId);
      guard(run.cookEpoch>0&&field(progress,vessel.started)===run.cookEpoch);
      const item=field(progress,collect.item);
      guard(!Array.isArray(item)&&field(item,collect.exists)===true);
      guard(field(item,collect.place)===cut.nextId&&field(item,collect.phase)===cut.cutPhase);
      const [source,target]=trip[stage-13];
      guard(field(guideValue,route.guideSource)===source);
      if(target===null)guard(!Object.hasOwn(guideValue,collect.guideTarget));
      else guard(field(guideValue,collect.guideTarget)===target);
      return item
    }
    function commitParcel(id,target,before){
      guard(run.stage<finalStage&&run.stage<=19);
      guard(run.washTimer===null&&run.washMs>=2500&&run.washMs<=6500);
      guard(run.cookTimer===null&&run.cookMs>=2000&&run.cookMs<=6000);
      const [source,goal,expected]=trip[run.stage-13];
      guard(id===source);
      const previous=parcelFields(state,run.stage);
      function stable(){
        guard(active(run)&&inspect()===before);
        const current=parcelFields(state,run.stage);
        guard(previous.box===current.box&&previous.history===current.history)
      }
      let command=expected;
      if(goal===null){
        guard(!run.chosen&&!run.dragged&&target===undefined)
      }else if(!run.chosen){
        guard(!run.dragged&&target===undefined);
        run.select(id);
        stable();
        run.chosen=true;
        publish(run);
        return
      }else{
        guard(run.dragged&&target===goal);
        command=pair(id,target);
        guard(command===expected);
        stable()
      }
      washAction(command,null);
      run.transitioned=run.stage===finalStage;
      publish(run)
    }"""


_POUR_COMMIT = r"""function startPour(command){
      guard(pour&&run.stage===19&&run.pourTimer===null&&run.pourMs===0);
      washAction(command,pour.finish);
      const pending=state,item=inspect(),old=parcelFields(state,20);
      guard(run.animate(command)===undefined&&active(run)&&inspect()===item);
      const start=performance.now();
      const timer=setTimeout(()=>{
        if(!active(run)||run.pourTimer!==timer)return;
        run.pourTimer=null;
        safe(()=>{
          phase="TRANSITION";
          guard(run.mounted&&run.ready&&!run.invalid&&!run.transitioned&&run.stage===20);
          guard(!run.chosen&&!run.drag&&!run.open&&!run.pending&&state===pending&&inspect()===item);
          const current=parcelFields(state,20);
          guard(old.box===current.box&&old.history===current.history);
          guard(run.washTimer===null&&run.cookTimer===null);
          const elapsed=performance.now()-start;
          phase="POUR_TIMEOUT";
          guard(elapsed>=1100&&elapsed<=5100);
          phase="TRANSITION";
          washAction(pour.finish,pour.effect);
          run.pourMs=Math.floor(elapsed);
          run.transitioned=run.stage===finalStage;
          publish(run)
        })
      },1100);
      run.pourTimer=timer;
      publish(run)
    }"""


_COOK_COMMIT = r"""function startCook(id,target,before){
      guard(id===cut.nextId&&run.cookTimer===null&&run.cookMs===0&&run.cookEpoch===0);
      if(!run.chosen){
        guard(!run.dragged&&target===undefined);
        run.select(id);
        guard(active(run)&&inspect()===before);
        run.chosen=true;
        publish(run);
        return
      }
      guard(run.dragged&&target===vessel.nextId);
      const command=pair(id,target);
      guard(command===cook.command&&active(run)&&inspect()===before);
      washAction(command,cook.effect);
      const pending=state, item=inspect(), start=performance.now();
      const timer=setTimeout(()=>{
        if(!active(run)||run.cookTimer!==timer)return;
        run.cookTimer=null;
        safe(()=>{
          phase="TRANSITION";
          guard(run.mounted&&run.ready&&!run.invalid&&!run.transitioned&&run.stage===11);
          guard(!run.chosen&&!run.drag&&!run.open&&!run.pending&&state===pending&&inspect()===item);
          guard(run.washTimer===null&&run.washMs>=2500&&run.washMs<=6500);
          const elapsed=performance.now()-start;
          phase="COOK_TIMEOUT";
          guard(elapsed>=2000&&elapsed<=6000);
          phase="TRANSITION";
          washAction(cook.finish,null);
          run.cookMs=Math.floor(elapsed);
          run.transitioned=run.stage===finalStage;
          publish(run)
        })
      },2000);
      run.cookTimer=timer;
      publish(run)
    }"""


_WASH_COMMIT = r"""function washState(progress,guideValue,stage){
      guard(stage===5||stage===6||stage===7);
      guard(field(progress,route.position)===route.origin);
      const item=field(progress,collect.item);
      guard(!Array.isArray(item)&&field(item,collect.exists)===true);
      guard(field(item,collect.place)===(stage===5?pack.packedPlace:wash.place));
      guard(field(item,collect.phase)===(stage===7?wash.cleanPhase:collect.initialPhase));
      guard(field(guideValue,route.guideSource)===(stage===6?home.targetId:collect.itemId));
      if(stage===6)guard(!Object.hasOwn(guideValue,collect.guideTarget));
      else guard(field(guideValue,collect.guideTarget)===(stage===5?home.targetId:wash.nextId));
      return item
    }
    function washAction(command,effect){
      const previous=state, priorHint=hint, stage=run.stage, old=inspect();
      const response=act(state,command);
      const next=field(response,route.result), item=field(next,collect.item);
      guard(next!==previous&&item!==old&&field(response,route.effect)===effect);
      guard(active(run)&&inspect()===old);
      const nextHint=guide(next);
      guard(active(run)&&inspect()===old);
      state=next;
      hint=nextHint;
      run.stage++;
      run.chosen=false;
      guard(inspect()===item);
      run.sync(state,hint);
      guard(active(run)&&inspect()===item);
      run.select(null);
      guard(active(run)&&inspect()===item&&washState(previous,priorHint,stage)===old)
    }
    function startWash(id,target,before){
      guard(run.dragged&&id===collect.itemId&&target===home.targetId);
      guard(run.washTimer===null&&run.washMs===0);
      const command=pair(id,target);
      guard(command===wash.command&&active(run)&&inspect()===before);
      washAction(command,wash.finish);
      // A single deadline belongs to this mount and this exact pending item.
      const pending=state, item=inspect(), start=performance.now();
      const timer=setTimeout(()=>{
        if(!active(run)||run.washTimer!==timer)return;
        run.washTimer=null;
        safe(()=>{
          phase="TRANSITION";
          guard(run.mounted&&run.ready&&!run.invalid&&!run.transitioned&&run.stage===6);
          guard(!run.chosen&&!run.drag&&!run.open&&!run.pending&&state===pending&&inspect()===item);
          const elapsed=performance.now()-start;
          phase="WASH_TIMEOUT";
          guard(elapsed>=2500&&elapsed<=6500);
          phase="TRANSITION";
          washAction(wash.finish,null);
          run.washMs=Math.floor(elapsed);
          run.transitioned=run.stage===finalStage;
          publish(run)
        })
      },2500);
      run.washTimer=timer;
      publish(run)
    }"""


_ADAPTER = r""";(()=>{
  "use strict";
  const config=__CONFIG__;
  const route=config.transition;
  const paired=!!route&&Object.hasOwn(route,"next");
  const actions=paired?[route,route.next]:[route];
  const collect=paired&&Object.hasOwn(route,"collect")?route.collect:null;
  const pack=collect&&Object.hasOwn(route,"pack")?route.pack:null;
  /*HOME*/const home=route.home;
  /*END*/const finalStage=/*HOME*/home?5:/*END*/pack?4:collect?3:actions.length;
  const life=new AbortController();
  const raf=window.requestAnimationFrame.bind(window), caf=window.cancelAnimationFrame.bind(window);
  const guard=ok=>{if(!ok)throw Error("TOUCH")};
  let current=null, round=0, failed=false, viewport, restart, reading, phase="INIT";
  const active=run=>current===run&&!run.closing&&!life.signal.aborted;

  function hide(){
    if(reading){reading.hidden=true;reading.textContent=""}
  }
  function fail(){
    if(failed)return;
    const at=phase;
    failed=true;
    life.abort();
    try{release()}catch{}
    hide();
    console.error("MAOE_STAGE_"+at)
  }
  function safe(fn){
    if(failed||life.signal.aborted)return;
    try{fn()}catch{fail()}
  }
  function listen(target,type,fn,run){
    target.addEventListener(type,event=>{
      if(event.isTrusted&&(!run||active(run)))safe(()=>{
        phase="INPUT";
        fn(event)
      })
    },{signal:run?run.events.signal:life.signal})
  }
  // Only the static module linker exposes live export getters. The scene
  // handle itself must supply its own synchronous data methods.
  function bind(owner,key,linked=false){
    const desc=Object.getOwnPropertyDescriptor(owner,key);
    guard(desc);
    const fn=linked?owner[key]:desc.value;
    guard(typeof fn==="function"&&Object.getPrototypeOf(fn)===Function.prototype);
    return (...args)=>{
      const result=Reflect.apply(fn,owner,args);
      guard(result==null||typeof result!=="object"||!("then" in result));
      return result
    }
  }
  function frame(run,fn){
    if(!active(run))return 0;
    guard(typeof fn==="function");
    const id=raf(time=>{
      run.frames.delete(id);
      if(active(run))safe(()=>{
        phase="FRAME";
        Reflect.apply(fn,window,[time])
      })
    });
    run.frames.add(id);
    return id
  }
  function rect(run){
    guard(current===run&&run.canvas.parentElement===viewport&&viewport.isConnected);
    const {width,height,left,top}=run.canvas.getBoundingClientRect();
    guard([width,height,left,top].every(Number.isFinite)&&width>0&&height>0);
    return {width,height,left,top}
  }
  function environment(run){
    return {
      getWindowInfo(){
        if(!active(run))return;
        guard(Number.isFinite(devicePixelRatio)&&devicePixelRatio>0);
        return {pixelRatio:devicePixelRatio,windowWidth:innerWidth,windowHeight:innerHeight,
          screenWidth:innerWidth,screenHeight:innerHeight}
      },
      createSelectorQuery(){
        // Selectors are opaque. There is only one possible result and no DOM lookup.
        const query={
          select(){return query},
          fields(){return query},
          exec(cb){
            if(!active(run))return;
            guard(typeof cb==="function");
            cb([rect(run)])
          }
        };
        return query
      }
    }
  }
  function publish(run){
    if(!active(run))return;
    const data=run.canvas.dataset;
    if(route){
      if(run.mounted)run.verify();
      data.transitioned=run.transitioned?"1":"0";
      if(paired)data.stage=String(run.stage)
    }
    for(const field of ["round","presses","picks","drops","forwarded","cancels",
                        "endPicks","endDrops"])
      data[field]=String(run[field]);
    data.hits=String(run.picks+run.drops);
    data.ready=run.mounted&&run.ready?"1":"0";
    if(run.mounted&&run.ready){
      if(reading.textContent!==data.hits)reading.textContent=data.hits;
      if(reading.hidden)reading.hidden=false
    }
  }
  const validId=v=>Number.isFinite(v)||(typeof v==="string"&&v.length<=128&&v.trim().length>0);
  function callbacks(run){
    function expected(kind,id,target){
      if(!run.ending||run.pending||run.transitioned)return false;
      if(run.stage<actions.length)return kind==="picks"&&id===actions[run.stage].pickId;
      if(run.stage===2)return kind==="picks"&&id===collect.pickId;
      /*HOME*/if(run.stage===4)
        return !run.chosen&&!run.dragged&&kind==="picks"&&id===pack.returnId;
      /*END*/if(!run.chosen)return kind==="picks"&&id===collect.itemId;
      return kind==="drops"&&id===collect.itemId&&target===collect.targetId&&run.dragged
    }
    function receive(kind,valid,id,target){
      if(!active(run))return;
      // The entry can emit ready synchronously. Wait for the handle before
      // publishing it or disposing the instance after a protocol failure.
      if(!valid||(kind==="ready"?run.ready:!run.open)||
          (route&&kind!=="ready"&&!expected(kind,id,target))){
        run.invalid=true;
        if(route)phase="TRANSITION";
        if(run.mounted)fail();
        return
      }
      if(kind==="ready"){
        run.ready=true;
        clearTimeout(run.deadline)
      }else{
        if(route)run.pending={id,target};
        run.open=false;
        run[kind]++
        if(run.ending)run[kind==="picks"?"endPicks":"endDrops"]++
      }
      publish(run)
    }
    return {
      [config.ready](){receive("ready",arguments.length===0)},
      [config.pick](id){receive("picks",arguments.length===1&&validId(id),id)},
      [config.drop](source,target){
        receive("drops",arguments.length===2&&validId(source)&&validId(target),source,target)
      }
    }
  }
  // Bind only direct, data-valued fields. Never execute a path or a getter
  // supplied as part of the private transition description.
  function field(object,key){
    guard(object!==null&&typeof object==="object");
    const desc=Object.getOwnPropertyDescriptor(object,key);
    guard(desc&&Object.hasOwn(desc,"value"));
    return desc.value
  }
  function prepare(run,state,hint,guide,core){
    const itemState=()=>{
      const item=field(state,collect.item);
      guard(!Array.isArray(item));
      guard(field(item,collect.exists)===(run.stage>=3));
      guard(field(item,collect.phase)===collect.initialPhase);
      guard(field(item,collect.place)===(run.stage===4/*HOME*/||
        run.stage===5/*END*/?pack.packedPlace:collect.originalPlace));
      return item
    };
    const inspect=()=>{
      const source=field(hint,route.guideSource);
      guard(typeof source==="string"&&source.length>0&&source.length<=128);
      /*HOME*/if(run.stage<2){
        guard(!run.chosen);
        itemState()
      }
      if(run.stage===5){
        guard(!run.chosen&&field(state,route.position)===route.origin);
        guard(source===collect.itemId&&field(hint,collect.guideTarget)===home.targetId);
        return itemState()
      }
      /*END*/if(collect&&run.stage>=2){
        guard(field(state,route.position)===route.next.destination);
        guard(source===(run.stage===2?collect.pickId:run.stage===3?collect.itemId:pack.returnId));
        if(run.stage===3)guard(field(hint,collect.guideTarget)===collect.targetId);
        else guard(!Object.hasOwn(hint,collect.guideTarget));
        return itemState()
      }
      guard(run.transitioned?source!==actions[run.stage-1].pickId:
            source===actions[run.stage].pickId);
      guard(field(state,route.position)===(run.stage?actions[run.stage-1].destination:route.origin))
    };
    inspect();
    const act=bind(core,route.act,true);
    const pair=pack?bind(core,pack.pair,true):null;
    run.verify=inspect;
    run.commit=()=>{
      phase="TRANSITION";
      guard(active(run)&&run.pending&&!run.transitioned&&run.ready&&!run.invalid);
      const {id,target}=run.pending;
      run.pending=null;
      const before=inspect();
      if(run.stage===3&&!run.chosen){
        // A pick only changes the scene selection. It cannot replace a drop.
        guard(pack&&id===collect.itemId&&target===undefined);
        run.select(id);
        guard(active(run)&&inspect()===before);
        run.chosen=true;
        publish(run);
        return
      }
      let command;
      if(run.stage<actions.length)command=actions[run.stage].command;
      else if(run.stage===2)command=id;
      /*HOME*/else if(run.stage===4){
        guard(!run.chosen&&!run.dragged&&id===pack.returnId&&target===undefined);
        command=home.command
      }
      /*END*/else{
        guard(run.chosen&&run.dragged);
        command=pair(id,target);
        guard(command===pack.command&&active(run)&&inspect()===before)
      }
      const response=act(state,command);
      const next=field(response,route.result);
      guard(next!==state&&field(response,route.effect)===null);
      guard(active(run)&&inspect()===before);
      if(before/*HOME*/&&run.stage!==4/*END*/)guard(field(next,collect.item)!==before);
      state=next;
      const step=actions[Math.min(run.stage,actions.length-1)];
      /*HOME*/if(run.stage===4)guard(field(state,route.position)===route.origin);
      else /*END*/guard(field(state,route.position)===step.destination);
      hint=guide(state);
      run.stage++;
      run.transitioned=run.stage===finalStage;
      inspect();
      run.sync(state,hint);
      guard(active(run));
      run.select(null);
      /*HOME*/run.chosen=false;
      /*END*/inspect();
      publish(run)
    }
  }
  function touch(event){
    const {pointerId:identifier,clientX,clientY}=event;
    guard(Number.isSafeInteger(identifier)&&Number.isFinite(clientX)&&Number.isFinite(clientY));
    return {identifier,clientX,clientY}
  }
  function send(run,type,point,terminal=false){
    run.forward(type,{touches:terminal?[]:[{...point}],changedTouches:[{...point}]})
  }
  function finish(run,event){
    const drag=run.drag;
    if(!drag)return;
    run.drag=null;
    const id=drag.point.identifier;
    try{
      if(event){
        run.dragged=drag.moved&&
          Math.hypot(event.clientX-drag.start.clientX,event.clientY-drag.start.clientY)>12;
        run.ending=true;
        try{send(run,"touchend",touch(event),true)}
        finally{run.ending=false;if(route)run.open=false}
        if(route&&active(run)){
          phase="TRANSITION";
          guard(run.pending);
          run.commit()
        }
      }
      else{
        run.open=false;
        run.cancels++;
        publish(run);
        send(run,"touchcancel",drag.point,true)
      }
    }finally{
      if(run.canvas?.hasPointerCapture(id))run.canvas.releasePointerCapture(id)
    }
  }
  function release(){
    phase="DISPOSE";
    const run=current;
    if(!run||run.closing)return;
    run.closing=true;
    run.events.abort();
    clearTimeout(run.deadline);
    for(const id of run.frames)caf(id);
    run.frames.clear();
    try{
      try{finish(run,null)}
      finally{run.dispose?.()}
    }finally{
      current=null;
      run.open=run.mounted=run.ready=false;
      run.canvas=run.forward=run.dispose=run.drag=null;
      run.verify=run.commit=run.sync=run.select=null;
      run.presses=run.forwarded=run.cancels=run.picks=run.drops=0
      run.endPicks=run.endDrops=0
    }
  }
  function moved(run){
    const box=rect(run);
    return ["left","top","width","height"].some(k=>box[k]!==run.drag.box[k])
  }
  function pointers(run){
    const c=run.canvas;
    const matches=e=>run.drag?.point.identifier===e.pointerId;
    listen(c,"pointerdown",e=>{
      if(!e.isPrimary||e.button!==0||e.buttons!==1||run.drag)return;
      if(route)guard(e.pointerType==="mouse"&&!run.transitioned);
      run.presses++;
      if(!run.ready)return publish(run);
      const point=touch(e), box=rect(run);
      c.setPointerCapture(e.pointerId);
      guard(c.hasPointerCapture(e.pointerId));
      run.drag={point,start:point,box,moved:false};
      run.forwarded++;
      run.open=true;
      publish(run);
      send(run,"touchstart",point)
    },run);
    listen(c,"pointermove",e=>{
      if(!matches(e))return;
      if(!e.isPrimary||e.buttons!==1||moved(run))return finish(run,null);
      run.drag.point=touch(e);
      if(Math.hypot(e.clientX-run.drag.start.clientX,e.clientY-run.drag.start.clientY)>=6)
        run.drag.moved=true;
      send(run,"touchmove",run.drag.point)
    },run);
    listen(c,"pointerup",e=>{
      if(matches(e))finish(run,e.isPrimary&&e.button===0&&e.buttons===0&&!moved(run)?e:null)
    },run);
    for(const name of ["pointercancel","lostpointercapture"])
      listen(c,name,e=>{if(matches(e))finish(run,null)},run);
    listen(c,"webglcontextlost",()=>{phase="CONTEXT_LOST";fail()},run);
    const watch=()=>{
      if(route)run.verify();
      if(run.drag&&moved(run))finish(run,null);
      frame(run,watch)
    };
    frame(run,watch)
  }
  function mount(canvas){
    phase="INIT";
    const run={canvas,round:++round,events:new AbortController(),frames:new Set(),stage:0,
      ready:false,mounted:false,closing:false,invalid:false,open:false,drag:null,
      presses:0,forwarded:0,cancels:0,picks:0,drops:0,endPicks:0,endDrops:0,ending:false};
    current=run;
    publish(run);
    canvas.width=config.width;
    canvas.height=config.height;
    Object.defineProperties(canvas,{
      requestAnimationFrame:{value:fn=>frame(run,fn)},
      cancelAnimationFrame:{value:id=>{if(run.frames.delete(id))caf(id)}},
      createImage:{value:()=>new Image()}
    });
    guard(Object.hasOwn(globalThis,"MAOECore")&&Object.hasOwn(globalThis,"MAOEScene"));
    const core=globalThis.MAOECore;
    const init=bind(core,config.init,true), guide=bind(core,config.guide,true);
    const enter=bind(globalThis.MAOEScene,config.entry,true);
    const state=init(), hint=guide(state);
    if(route){
      phase="TRANSITION";
      prepare(run,state,hint,guide,core)
    }
    phase="ENTRY";
    const handle=enter(environment(run),{node:canvas,...rect(run)},state,hint,callbacks(run));
    phase="HANDLE";
    run.dispose=bind(handle,config.dispose);
    run.forward=bind(handle,config.forward);
    if(route){
      run.sync=bind(handle,route.sync);
      run.select=bind(handle,route.select)
    }
    guard(!run.invalid);
    run.mounted=true;
    publish(run);
    pointers(run);
    if(!run.ready)run.deadline=setTimeout(()=>{
      if(active(run)&&!run.ready){phase="TIMEOUT";fail()}
    },5000)
  }
  function start(){
    const key=Symbol.for("maoe.desktop.surface");
    if(Object.hasOwn(document,key))return;
    Object.defineProperty(document,key,{value:true});
    viewport=document.getElementById("viewport");
    restart=document.getElementById("restart");
    reading=document.getElementById("reading");
    const canvas=document.getElementById("surface");
    guard(viewport instanceof HTMLElement&&restart instanceof HTMLButtonElement&&
      reading instanceof HTMLOutputElement&&canvas instanceof HTMLCanvasElement&&
      canvas.parentElement===viewport);
    hide();
    listen(restart,"click",()=>{
      if(route){
        phase="TRANSITION";
        guard(current.transitioned);
        current.verify()
      }
      const old=current.canvas;
      hide();
      release();
      guard(old.parentElement===viewport);
      const next=document.createElement("canvas");
      next.id="surface";
      old.replaceWith(next);
      mount(next)
    });
    const cancel=()=>{if(current)finish(current,null)};
    listen(window,"blur",cancel);
    listen(window,"resize",cancel);
    listen(document,"visibilitychange",()=>{if(document.hidden)cancel()});
    listen(window,"pagehide",()=>{life.abort();hide();release()});
    listen(window,"error",fail);
    listen(window,"unhandledrejection",fail);
    mount(canvas)
  }
  if(document.readyState==="loading")
    document.addEventListener("DOMContentLoaded",()=>safe(start),{once:true});
  else safe(start)
})();
"""
