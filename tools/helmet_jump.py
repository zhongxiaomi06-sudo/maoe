"""Bounded deterministic probe of a linked state engine. No state leaves the runner."""

import json
import re

CODES = frozenset({
    "JUMP_PLAN", "JUMP_BINDING", "JUMP_LEVEL", "JUMP_INIT", "JUMP_STATE",
    "JUMP_STEP", "JUMP_EVENT", "JUMP_LAUNCH", "JUMP_REPLAY",
})
_GROUPS = (
    ("init", "step"), ("levels",), ("id",),
    ("ground", "x", "y", "vx", "vy", "time", "status"), ("action",),
    ("short", "long"), ("playing", "failed", "won"),
    ("jump", "land", "spring", "wall", "hurt", "fall", "goal"),
)
_KEY = r"[A-Za-z_$][A-Za-z0-9_$]{0,63}"
_TAG = r"[A-Za-z0-9_-]{1,64}"
_PATTERNS = (_KEY, _KEY, _KEY, _KEY, _KEY, r"[A-Za-z0-9_-]", _TAG, _TAG)
_RESERVED = """
    __proto__ constructor prototype __definegetter__ __definesetter__ __lookupgetter__
    __lookupsetter__ hasownproperty isprototypeof propertyisenumerable tolocalestring
    tostring valueof tojson then caller callee arguments call apply bind __esmodule default
""".split()
_FIELDS = frozenset(key for group in _GROUPS for key in group)
_COUNTS = ("springs", "walls", "hurt", "falls", "goals")
_FIXED = {"levels": 8, "hz": 120, "limit": 240, "replays": 2}


def _exact(obj, fields):
    return type(obj) is dict and obj.keys() == fields and all(type(k) is str for k in obj)


def validate(plan):
    """Identifiers are unique within their own object or enum, not across scopes."""
    if (_exact(plan, _FIELDS | {"rejump", "landingLevel"}) or
            _exact(plan, _FIELDS | {"rejump", "restLevel"})):
        level = plan.get("landingLevel", plan.get("restLevel"))
        if plan["rejump"] is not True or type(level) is not int or level != 1:
            raise ValueError("JUMP_PLAN")
    elif _exact(plan, _FIELDS | {"rejump", "courseLevel", "diversify"}):
        level = plan["courseLevel"]
        if (plan["rejump"] is not True or plan["diversify"] is not True
                or type(level) is not int or not 1 <= level <= 8):
            raise ValueError("JUMP_PLAN")
    elif (_exact(plan, _FIELDS | {"rejump", "springLevel"}) or
          _exact(plan, _FIELDS | {"rejump", "courseLevel"})):
        level = plan.get("springLevel", plan.get("courseLevel"))
        if plan["rejump"] is not True or type(level) is not int or not 1 <= level <= 8:
            raise ValueError("JUMP_PLAN")
    elif not (_exact(plan, _FIELDS) or
              (_exact(plan, _FIELDS | {"rejump"}) and plan["rejump"] is True)):
        raise ValueError("JUMP_PLAN")
    for group, pattern in zip(_GROUPS, _PATTERNS, strict=True):
        values = [plan[k] for k in group]
        if not all(type(v) is str and re.fullmatch(pattern, v) and v.lower() not in _RESERVED
                   for v in values) or len(set(values)) != len(values):
            raise ValueError("JUMP_PLAN")


def _require(value):
    if not value:
        raise ValueError("JUMP_RESULT")


def validate_result(plan, outcome):
    """Each event counter counts frames containing that event, not individual contacts."""
    validate(plan)
    if "courseLevel" in plan:
        import helmet_course
        helmet_course.validate_result(plan["courseLevel"], outcome, diversify="diversify" in plan)
        return
    if "restLevel" in plan:
        _validate_rest(outcome)
        return
    if "landingLevel" in plan:
        _validate_landing(outcome)
        return
    if "springLevel" in plan:
        _validate_spring(plan["springLevel"], outcome)
        return
    if "rejump" in plan:
        _validate_rejump(outcome)
        return
    _require(_exact(outcome, _FIXED.keys() | {"consistent", "series", "grounded"}))
    _require(all(type(outcome[k]) is int and outcome[k] == n for k, n in _FIXED.items()))
    _require(outcome["consistent"] is True)
    _require(type(outcome["grounded"]) is int and 1 <= outcome["grounded"] <= 8)
    series = outcome["series"]
    _require(type(series) is list and len(series) == 3)
    for mode, row in zip(("IDLE", "SHORT", "LONG"), series, strict=True):
        _require(_exact(row, {"mode", "frames", "end", "launched", *_COUNTS}))
        _require(type(row["mode"]) is str and row["mode"] == mode)
        _require(row["launched"] is (mode != "IDLE"))
        frames, end = row["frames"], row["end"]
        _require(type(frames) is int and 1 <= frames <= 240)
        _require(type(end) is str and end in ("LIMIT", "LAND", "FAILED", "WON"))
        _require(end != "LIMIT" or frames == 240)
        _require(end != "LAND" or frames >= 2)
        _require(all(type(row[k]) is int and 0 <= row[k] <= frames for k in _COUNTS))
        _require(end != "LAND" or row["springs"] < frames)
    _require(len(json.dumps(outcome, separators=(",", ":")).encode()) <= 2500)


def _validate_rejump(outcome):
    """A well-formed interruption remains evidence, never a completed pair."""
    _require(_exact(outcome, _FIXED.keys() | {"consistent", "series", "completed"}))
    _require(all(type(outcome[k]) is int and outcome[k] == n for k, n in _FIXED.items()))
    _require(outcome["consistent"] is True)
    series = outcome["series"]
    _require(type(series) is list and len(series) == 8)
    completed = 0
    for level, row in enumerate(series, 1):
        _require(_exact(row, {"level", "settle", "short", "long", "phase", "end"}))
        _require(type(row["level"]) is int and row["level"] == level)
        _require(all(type(row[k]) is int and 0 <= row[k] <= 240
                     for k in ("settle", "short", "long")))
        settle, short, long = row["settle"], row["short"], row["long"]
        phase, end = row["phase"], row["end"]
        _require(type(phase) is str and phase == ("LONG" if long else "SHORT" if short
                                                  else "SETTLE"))
        _require(not long or short >= 2)
        _require(level != 1 or settle == 0)
        frames = long or short or settle
        _require(frames > 0)
        _require(type(end) is str and end in (
            "LAND", "SPRING", "FAILED", "WON", "LIMIT", "NO_LAUNCH"
        ))
        _require(end != "LIMIT" or frames == 240)
        _require(end != "NO_LAUNCH" or (phase != "SETTLE" and frames == 1))
        if end == "LAND":
            _require(long >= 2)
            completed += 1
    _require(type(outcome["completed"]) is int and outcome["completed"] == completed)
    _require(len(json.dumps(outcome, separators=(",", ":")).encode()) <= 2500)


def _validate_landing(outcome):
    """Only classify the first pair of flights, never report a raw contact or state."""
    fixed = dict(_FIXED, levels=1, completed=1)
    _require(_exact(outcome, fixed.keys() | {"consistent", "series"}))
    _require(all(type(outcome[k]) is int and outcome[k] == n for k, n in fixed.items()))
    _require(outcome["consistent"] is True)
    _require(type(outcome["series"]) is list and len(outcome["series"]) == 1)
    row = outcome["series"][0]
    _require(_exact(row, {"level", "settle", "short", "long", "phase", "end",
                          "shortTrace", "longTrace", "originGround", "originHeight"}))
    _require(all(type(row[k]) is int for k in ("level", "settle", "short", "long")))
    _require(row["level"] == 1 and row["settle"] == 0 and 2 <= row["short"] <= 240
             and row["long"] == 24)
    _require(type(row["phase"]) is str and row["phase"] == "LONG")
    _require(type(row["end"]) is str and row["end"] == "LAND")
    fields = dict(ground=("SAME", "OTHER"), height=("HIGHER", "SAME", "LOWER"),
                  preVy=("UP", "ZERO", "DOWN"), lastMove=("UP", "SAME", "DOWN"),
                  clock=("MATCH", "DIFFERENT"))
    for field in ("short", "long"):
        trace, frames = row[field + "Trace"], row[field]
        _require(_exact(trace, {*fields, "peakStep", "walls", "wallOnLand"}))
        _require(all(type(trace[k]) is str and trace[k] in values for k, values in fields.items()))
        _require(type(trace["peakStep"]) is int and 1 <= trace["peakStep"] < frames)
        _require(trace["peakStep"] != frames - 1 or trace["lastMove"] == "DOWN")
        _require(frames != 2 or trace["preVy"] == "UP")
        _require(type(trace["walls"]) is int and type(trace["wallOnLand"]) is bool)
        _require(0 <= trace["walls"] - int(trace["wallOnLand"]) < frames)
    for key in ("ground", "height"):
        first, second = row["shortTrace"][key], row["longTrace"][key]
        origin = row["origin" + key.title()]
        _require(type(origin) is str and origin in fields[key])
        if "SAME" in (first, second):
            _require(origin == (second if first == "SAME" else first))
        elif key == "height" and first == second:
            _require(origin == first)
    _require(len(json.dumps(outcome, separators=(",", ":")).encode()) <= 2500)


def _validate_rest(outcome):
    """Completion refers to the diagnostic, including an observed natural failure."""
    fixed = dict(_FIXED, levels=1, completed=1, restLimit=120)
    _require(_exact(outcome, fixed.keys() | {"consistent", "series"}))
    _require(all(type(outcome[k]) is int and outcome[k] == n for k, n in fixed.items()))
    _require(outcome["consistent"] is True)
    _require(type(outcome["series"]) is list and len(outcome["series"]) == 1)
    row = outcome["series"][0]
    counts = {"level", "settle", "short", "long", "rest", "supported", "still", "walls"}
    _require(_exact(row, counts | {"phase", "end", "cause"}))
    _require(all(type(row[k]) is int for k in counts))
    _require(row["level"] == 1 and row["settle"] == 0 and 2 <= row["short"] <= 240
             and row["long"] == 24 and 1 <= row["rest"] <= 120)
    _require(all(type(row[k]) is str for k in ("phase", "end", "cause")))
    end, cause, rest = row["end"], row["cause"], row["rest"]
    _require(row["phase"] == "REST" and 0 <= row["walls"] <= rest)
    active = rest - int(end in ("WON", "FAILED"))
    _require(0 <= row["still"] <= row["supported"] <= active)
    if end == "WON":
        _require(cause == "GOAL")
    elif end == "FAILED":
        _require(cause in ("HURT", "FALL", "BOTH"))
    else:
        expected = ("STABLE" if row["still"] == 120 else
                    "SUPPORTED" if row["supported"] == 120 else "UNSTABLE")
        _require(rest == 120 and end == expected and cause == "NONE")
    _require(len(json.dumps(outcome, separators=(",", ":")).encode()) <= 2500)


def _validate_spring(level, outcome):
    """Only a replay that reached the bound first spring can have a row."""
    _require(_exact(outcome, _FIXED.keys() | {"consistent", "series", "completed"}))
    fixed = dict(_FIXED, levels=1)
    _require(all(type(outcome[k]) is int and outcome[k] == n for k, n in fixed.items()))
    _require(outcome["consistent"] is True)
    _require(type(outcome["series"]) is list and len(outcome["series"]) == 1)
    row = outcome["series"][0]
    _require(_exact(row, {"level", "settle", "short", "bounce", "long", "springs",
                          "phase", "end", "shortHeight", "longHeight"}))
    _require(type(row["level"]) is int and row["level"] == level)
    _require(all(type(row[k]) is int and 0 <= row[k] <= 240
                 for k in ("settle", "short", "bounce", "long")))
    _require(level != 1 or row["settle"] == 0)
    bounce, long, count = row["bounce"], row["long"], row["springs"]
    _require(row["short"] >= 2 and bounce >= 1 and (not long or bounce >= 2))
    _require(type(row["phase"]) is str and row["phase"] == ("LONG" if long else "BOUNCE"))
    end = row["end"]
    _require(type(end) is str and end in (
        "LAND", "SPRING_LIMIT", "FAILED", "WON", "LIMIT", "NO_LAUNCH"
    ))
    _require(end != "LIMIT" or (long or bounce) == 240)
    _require(end != "NO_LAUNCH" or long == 1)
    _require(end != "SPRING_LIMIT" or (long or bounce) >= 2)
    _require(end != "LAND" or long >= 2)
    _require(type(count) is int and 1 <= count <= 4 and (count == 4) == (end == "SPRING_LIMIT"))
    # Each additional contact needs an ascent and a later descent. A completed
    # flight reserves its final two steps for the ordinary landing. A terminal
    # frame is never counted as a spring contact.
    reserve = 2 if end == "LAND" else int(end in {"FAILED", "WON", "NO_LAUNCH"})
    _require(count - 1 <= ((bounce - 2) // 2 if long else 0) + ((long or bounce) - reserve) // 2)
    for field, present in (("shortHeight", long > 0), ("longHeight", end == "LAND")):
        value = row[field]
        if present:
            _require(type(value) is str and value in ("HIGHER", "LOWER", "SAME"))
        else:
            _require(value is None)
    _require(type(outcome["completed"]) is int and outcome["completed"] == int(end == "LAND"))
    _require(len(json.dumps(outcome, separators=(",", ":")).encode()) <= 2500)


# Only the compiler's top-level named export slots may be getters. Inspect all
# simulation data through own descriptors, without serializing application objects.
_SHARED = r"""(plan)=>{
  "use strict";
  let code="JUMP_PLAN";
  const must=ok=>{if(!ok)throw Error(code)};
  const plain=o=>o!==null&&typeof o==="object"&&
    [null,Object.prototype].includes(Object.getPrototypeOf(o));
  function own(o,key){
    const d=Object.getOwnPropertyDescriptor(o,key);
    must(d&&Object.hasOwn(d,"value"));
    return d.value
  }
  function linked(o,key){
    const d=Object.getOwnPropertyDescriptor(o,key);
    must(d&&(Object.hasOwn(d,"value")||typeof d.get==="function"&&!d.set));
    return o[key]
  }
  function array(a,n){
    must(Array.isArray(a)&&a.length===n&&Reflect.ownKeys(a).length===n+1);
    for(let i=0;i<n;i++)own(a,i)
  }
  // Distinguish absent fields, undefined, null, -0 and repeated references.
  // This local trace is discarded after comparison, never included in the receipt.
  function snapshot(root){
    const seen=new Map(), parts=[];
    let remaining=262144, entries=0;
    function append(token){
      remaining-=token.length;
      must(remaining>=0);
      parts.push(token)
    }
    function walk(v,depth){
      must(depth<=48&&++entries<=32768);
      if(v===undefined)return append("u");
      if(v===null||typeof v==="boolean")return append(String(v));
      if(typeof v==="string"){
        must(v.length<=remaining);
        return append(JSON.stringify(v))
      }
      if(typeof v==="number"){
        must(Number.isFinite(v));
        return append(Object.is(v,-0)?"-0":String(v))
      }
      must(Array.isArray(v)||plain(v));
      if(seen.has(v))return append("@"+seen.get(v));
      seen.set(v,seen.size);
      const keys=Reflect.ownKeys(v);
      must(keys.length<=32768&&keys.every(k=>typeof k==="string"&&k.length<=4096));
      append(Array.isArray(v)?"[":"{");
      for(const key of keys.sort()){
        append(JSON.stringify(key)+":");
        walk(own(v,key),depth+1);
        append(",")
      }
      append(Array.isArray(v)?"]":"}")
    }
    walk(root,0);
    return parts.join("")
  }
  try{
    const groups=__GROUPS__,patterns=__PATTERNS__,reserved=new Set(__RESERVED__);
    must(plain(plan)&&Reflect.ownKeys(plan).length===__PLAN_SHAPE__);
    const p=Object.create(null);
    groups.forEach((names,i)=>{
      const pattern=new RegExp("^"+patterns[i]+"$"), unique=new Set();
      for(const k of names){
        const v=own(plan,k);
        must(typeof v==="string"&&pattern.test(v)&&!reserved.has(v.toLowerCase())&&!unique.has(v));
        unique.add(v);p[k]=v
      }
    });
    code="JUMP_BINDING";
    const core=own(globalThis,"MAOECore"),scene=own(globalThis,"MAOEScene");
    const init=linked(core,p.init),step=linked(core,p.step),levels=linked(scene,p.levels);
    must([init,step].every(f=>typeof f==="function"&&
      Object.getPrototypeOf(f)===Function.prototype)&&init!==step);
    code="JUMP_LEVEL";
    array(levels,8);
    for(let i=0;i<8;i++)must(plain(levels[i])&&own(levels[i],p.id)===i+1);
    const original=snapshot(levels), created=new WeakSet();
    const statuses=[p.playing,p.failed,p.won],events=groups[7].map(k=>p[k]);
    function read(state){
      must(plain(state));
      const [ground,x,y,vx,vy,time,status]=groups[3].map(k=>own(state,p[k]));
      must(Number.isSafeInteger(ground)&&ground>=-1&&[x,y,vx,vy,time].every(Number.isFinite)&&
        time>=0&&statuses.includes(status));
      return {ground,vx,vy,time,status}
    }
    function fresh(level){
      code="JUMP_INIT";
      const s=init(level), a=read(s);
      must(!created.has(s)&&!Object.isFrozen(s)&&a.vx===0&&a.vy===0&&
        a.time===0&&a.status===p.playing);
      created.add(s);
      return s
    }
"""
_ORIGINAL = r"""    let first, grounded=0;
    for(let i=0;i<8;i++){
      const a=fresh(levels[i]), before=snapshot(a), b=fresh(levels[i]);
      must(snapshot(a)===before&&snapshot(b)===before&&snapshot(levels)===original);
      if(read(a).ground>=0)grounded++;
      if(i===0){must(grounded===1);first=before}
    }
    function run(mode,key,trace,replay){
      const state=fresh(levels[0]);
      must(snapshot(state)===first);
      const row={mode,frames:0,end:"LIMIT",launched:mode!=="IDLE",
        springs:0,walls:0,hurt:0,falls:0,goals:0};
      let prior=read(state);
      for(let i=0;i<240;i++){
        code="JUMP_STEP";
        const raw=step(state,{[p.action]:i===0?key:null},1/120);
        code="JUMP_EVENT";
        must(Array.isArray(raw)&&raw.length<=128);
        array(raw,raw.length);
        const tags=[];
        for(let j=0;j<raw.length;j++){
          const tag=own(raw,j);
          must(events.includes(tag));tags.push(tag)
        }
        code="JUMP_STATE";
        const now=read(state);
        if(now.status===p.playing)must(now.time>prior.time);
        if(i===0&&row.launched){
          code="JUMP_LAUNCH";
          must(prior.ground>=0&&now.ground===-1&&now.vy<0&&tags.includes(p.jump))
        }
        code="JUMP_EVENT";
        if(mode==="IDLE")must(!tags.includes(p.jump));
        const spring=tags.includes(p.spring);
        must(!spring||!tags.includes(p.land));
        row.frames++;
        row.springs+=Number(spring);
        row.walls+=Number(tags.includes(p.wall));
        row.hurt+=Number(tags.includes(p.hurt));
        row.falls+=Number(tags.includes(p.fall));
        row.goals+=Number(tags.includes(p.goal));
        if(now.status===p.failed)row.end="FAILED";
        else if(now.status===p.won)row.end="WON";
        else if(prior.ground===-1&&now.ground>=0&&!spring){
          must(tags.includes(p.land));
          code="JUMP_STATE";
          must(now.vy===0);
          row.end="LAND"
        }
        code="JUMP_STATE";
        const stamp=snapshot(state)+"|"+JSON.stringify(tags);
        code="JUMP_REPLAY";
        if(replay)must(stamp===trace[i]);else trace.push(stamp);
        if(row.end!=="LIMIT")break;
        prior=now
      }
      must(row.frames===trace.length&&snapshot(levels)===original);
      return row
    }
    const series=[];
    for(const [mode,key] of [["IDLE",null],["SHORT",p.short],["LONG",p.long]]){
      const trace=[], row=run(mode,key,trace,false), again=run(mode,key,trace,true);
      must(JSON.stringify(row)===JSON.stringify(again));
      series.push(row)
    }
    return {levels:8,grounded,consistent:true,hz:120,replays:2,limit:240,series}
"""
_END = r"""  }catch{throw Error(code)}
}"""

_RECORD = r"""      let remaining=240*262144, frame=0, prior=read(state);
      function record(tags){
        code="JUMP_STATE";
        const stamp=snapshot(state)+"|"+JSON.stringify(tags);
        remaining-=stamp.length;
        must(remaining>=0);
        code="JUMP_REPLAY";
        if(replay)must(trace[frame]===stamp);else trace.push(stamp);
        frame++
      }
      must(index!==0||prior.ground>=0);
      must(snapshot(levels)===original);
      record([]);
"""
_ADVANCE = r"""          code="JUMP_STEP";
          const raw=step(state,{[p.action]:launch?key:null},1/120);
          code="JUMP_EVENT";
          must(Array.isArray(raw)&&raw.length<=128);
          array(raw,raw.length);
          const tags=[];
          for(let j=0;j<raw.length;j++){
            const tag=own(raw,j);
            must(events.includes(tag));tags.push(tag)
          }
          const jump=tags.includes(p.jump),land=tags.includes(p.land);
          const spring=tags.includes(p.spring);
          must(!(spring&&land));
          code="JUMP_STATE";
          const now=read(state);
          if(now.status===p.playing)must(now.time>prior.time);
"""
_STEP = _ADVANCE + r"""          const y=own(state,p.y);
          apex=Math.min(apex,y);
          row[field]++;
          record(tags);
          const was=prior;
          prior=now;
          if(now.status===p.failed)return "FAILED";
          if(now.status===p.won)return "WON";
"""

# One immutable sequence per level. Only the two launches send non-null input.
# The second starts on the very next step of the same state. The original
# trace limit bounds retained memory even when all three phases run for 240 steps.
_REJUMP = r"""    function observe(index,trace,replay){
      const state=fresh(levels[index]);
      const row={level:index+1,settle:0,short:0,long:0,phase:"SETTLE",end:"LIMIT"};
""" + _RECORD + r"""      function segment(field,key){
        row.phase=field.toUpperCase();
        code="JUMP_STATE";
        must(prior.status===p.playing);
        must(key===null?prior.ground===-1:prior.ground>=0&&prior.vy===0);
        const startY=own(state,p.y);
        let apex=startY;
        for(let i=0;i<240;i++){
          const launch=key!==null&&i===0;
""" + _STEP + r"""          if(spring)return "SPRING";
          code="JUMP_EVENT";
          must(!tags.includes(p.hurt)&&!tags.includes(p.fall)&&!tags.includes(p.goal));
          if(launch){
            if(!jump||now.ground!==-1||now.vy>=0)return "NO_LAUNCH";
            must(!land);
            continue
          }
          must(!jump&&was.ground===-1&&land===(now.ground>=0));
          if(land){
            code="JUMP_STATE";
            must(now.vy===0);
            // A velocity toggle on a stationary body is not an observed flight.
            // A falling start has no launch and may settle on its first step.
            if(key!==null)must(apex<startY&&y>apex);
            return "LAND"
          }
        }
        return "LIMIT"
      }
      let end=prior.ground===-1?segment("settle",null):"LAND";
      if(end==="LAND")end=segment("short",p.short);
      if(end==="LAND")end=segment("long",p.long);
      row.end=end;
      code="JUMP_REPLAY";
      must(frame===trace.length&&snapshot(levels)===original);
      return row
    }
    const series=[];
    let completed=0;
    for(let i=0;i<8;i++){
      const trace=[],row=observe(i,trace,false),again=observe(i,trace,true);
      must(JSON.stringify(row)===JSON.stringify(again));
      if(row.end==="LAND")completed++;
      series.push(row)
    }
    return {levels:8,consistent:true,hz:120,replays:2,limit:240,completed,series}
"""


# This route replays one pinned first contact and follows only that same state.
# Coordinates remain local. A spring starts a new airborne arc, never a landing.
_SPRING = r"""    const index=own(plan,"springLevel")-1, expected=__EXPECTED__;
    function observe(trace,replay){
      const state=fresh(levels[index]);
      const row={level:index+1,settle:0,short:0,bounce:0,long:0,springs:0,phase:"SETTLE",
        end:"LIMIT",shortHeight:null,longHeight:null};
""" + _RECORD + r"""      function segment(field,key,limit){
        row.phase=field.toUpperCase();
        code="JUMP_STATE";
        must(prior.status===p.playing);
        must(key===null?prior.ground===-1:prior.ground>=0&&prior.vy===0);
        let startY=own(state,p.y),apex=startY;
        for(let i=0;i<limit;i++){
          const launch=key!==null&&i===0;
""" + _STEP + r"""          code="JUMP_EVENT";
          must(!tags.includes(p.hurt)&&!tags.includes(p.fall)&&!tags.includes(p.goal));
          if(launch){
            must(!land&&!spring);
            if(!jump||now.ground!==-1||now.vy>=0)return "NO_LAUNCH";
            continue
          }
          must(!jump&&was.ground===-1&&land===(now.ground>=0));
          if(!spring&&!land)continue;
          code="JUMP_STATE";
          if(field!=="settle")must(apex<startY&&y>apex);
          if(land){
            must(now.vy===0);
            return "LAND"
          }
          must(now.ground===-1&&now.vy<0);
          row.springs++;
          if(field==="short"||field==="settle")return "SPRING";
          if(row.springs>3)return "SPRING_LIMIT";
          startY=apex=y
        }
        return "LIMIT"
      }
      function height(start){
        const y=own(state,p.y);
        return y===start?"SAME":y<start?"HIGHER":"LOWER"
      }
      // Stop on early contact, or at the exact evidence boundary if the
      // expected contact never occurs. Never search for a later replacement.
      code="JUMP_REPLAY";
      must((prior.ground===-1)===(expected[0]>0));
      if(expected[0]){
        const settled=segment("settle",null,expected[0]);
        code="JUMP_REPLAY";
        must(settled==="LAND"&&row.settle===expected[0])
      }
      const beforeShort=own(state,p.y);
      const first=segment("short",p.short,expected[1]);
      code="JUMP_REPLAY";
      must(first==="SPRING"&&row.short===expected[1]&&row.springs===1);
      let end=segment("bounce",null,240);
      if(end==="LAND"){
        row.shortHeight=height(beforeShort);
        const beforeLong=own(state,p.y);
        end=segment("long",p.long,240);
        if(end==="LAND")row.longHeight=height(beforeLong)
      }
      row.end=end;
      code="JUMP_REPLAY";
      must(frame===trace.length&&snapshot(levels)===original);
      return row
    }
    const trace=[],row=observe(trace,false),again=observe(trace,true);
    must(JSON.stringify(row)===JSON.stringify(again));
    return {levels:1,consistent:true,hz:120,replays:2,limit:240,
      completed:Number(row.end==="LAND"),series:[row]}
"""


# No settling, search or extra step is permitted. Re-execute the first row
# through each pinned landing, comparing the entire local state and event trace.
_PINNED_PAIR = r"""    const index=0, expected=__EXPECTED__;
    const ground=(a,b)=>a===b?"SAME":"OTHER";
    const height=(a,b)=>a===b?"SAME":a<b?"HIGHER":"LOWER";
    function observe(trace,replay){
      const state=fresh(levels[index]);
      const row={level:1,settle:0,short:0,long:0,phase:"LONG",end:"LAND"};
""" + _RECORD + r"""      const origin=prior.ground,originY=own(state,p.y);
      function segment(field,key,limit){
        code="JUMP_STATE";
        must(prior.status===p.playing&&prior.ground>=0&&prior.vy===0);
        const startY=own(state,p.y),platform=prior.ground;
        let apex=startY,peakStep=0,walls=0,clock="MATCH";
        for(let i=0;i<limit;i++){
          const launch=i===0,previousY=own(state,p.y),oldApex=apex;
""" + _STEP + r"""          code="JUMP_EVENT";
          must(!spring&&!tags.includes(p.hurt)&&!tags.includes(p.fall)&&!tags.includes(p.goal));
          const wall=tags.includes(p.wall);
          if(wall)walls++;
          if(apex<oldApex)peakStep=i+1;
          // Clock units belong to the bound engine. Compare increments only.
          if(Math.abs((now.time-was.time)-1/120)>1e-9)clock="DIFFERENT";
          if(launch){
            must(!land);
            code="JUMP_LAUNCH";
            must(jump&&now.ground===-1&&now.vy<0);
            continue
          }
          must(!jump&&was.ground===-1&&land===(now.ground>=0));
          if(!land)continue;
          code="JUMP_STATE";
          must(now.vy===0&&apex<startY&&y>apex);
          row[field+"Trace"]={ground:ground(now.ground,platform),height:height(y,startY),
            peakStep,preVy:was.vy===0?"ZERO":was.vy<0?"UP":"DOWN",
            lastMove:y===previousY?"SAME":y<previousY?"UP":"DOWN",
            walls,wallOnLand:wall,clock};
          return "LAND"
        }
        return "LIMIT"
      }
      for(const [field,frames] of [["short",expected[0]],["long",expected[1]]]){
        const end=segment(field,p[field],frames);
        code="JUMP_REPLAY";
        must(end==="LAND"&&row[field]===frames&&snapshot(levels)===original)
      }
"""
_LANDING = _PINNED_PAIR + r"""      must(frame===trace.length);
      row.originGround=ground(prior.ground,origin);
      row.originHeight=height(own(state,p.y),originY);
      return row
    }
    const trace=[],row=observe(trace,false),again=observe(trace,true);
    must(JSON.stringify(row)===JSON.stringify(again));
    return {levels:1,consistent:true,hz:120,replays:2,limit:240,completed:1,series:[row]}
"""


# Keep the existing landing runner byte-identical. Only this separate branch
# proceeds beyond the second contact, without a third launch or any state edits.
_REST = _PINNED_PAIR + r"""      const platform=prior.ground;
      let rest=0,supported=0,still=0,walls=0,cause="NONE",end=null;
      const launch=false,key=null;
      while(rest<120){
          const previousX=own(state,p.x),previousY=own(state,p.y);
""" + _ADVANCE + r"""          rest++;
          record(tags);
          code="JUMP_EVENT";
          const hurt=tags.includes(p.hurt),fall=tags.includes(p.fall),goal=tags.includes(p.goal);
          must(!jump&&goal===(now.status===p.won)&&(hurt||fall)===(now.status===p.failed));
          if(tags.includes(p.wall))walls++;
          if(goal||hurt||fall){
            end=goal?"WON":"FAILED";
            cause=goal?"GOAL":hurt&&fall?"BOTH":hurt?"HURT":"FALL";
            break
          }
          must(!spring||(now.ground===-1&&now.vy<0));
          must(!land||(now.ground>=0&&now.vy===0));
          must(prior.ground!==-1||now.ground===-1||land);
          if(now.ground===platform&&now.vy===0){
            supported++;
            if(now.vx===0&&own(state,p.x)===previousX&&own(state,p.y)===previousY)still++
          }
          prior=now
      }
      if(!end)end=still===120?"STABLE":supported===120?"SUPPORTED":"UNSTABLE";
      code="JUMP_REPLAY";
      must(frame===trace.length&&snapshot(levels)===original);
      return {level:1,settle:0,short:row.short,long:row.long,phase:"REST",rest,
        supported,still,walls,end,cause}
    }
    // Fresh init and the entire second trace must match, including the initial
    // snapshot, event order and the exact terminal boundary on the first run.
    const trace=[],row=observe(trace,false),again=observe(trace,true);
    must(JSON.stringify(row)===JSON.stringify(again));
    return {levels:1,consistent:true,hz:120,replays:2,limit:240,restLimit:120,
      completed:1,series:[row]}
"""


def _compose(shape, body):
    return (_SHARED.replace("__GROUPS__", json.dumps(_GROUPS))
            .replace("__PATTERNS__", json.dumps(_PATTERNS))
            .replace("__RESERVED__", json.dumps(_RESERVED))
            .replace("__PLAN_SHAPE__", shape) + body + _END)


RUNNER = _compose("24", _ORIGINAL)
_REJUMP_RUNNER = _compose('25&&own(plan,"rejump")===true', _REJUMP)


def runner(plan, *, expected=None):
    """Only the host supplies previously audited frame counts."""
    validate(plan)
    if "landingLevel" in plan or "restLevel" in plan:
        if not (type(expected) is tuple and len(expected) == 2
                and all(type(n) is int for n in expected)
                and 2 <= expected[0] <= 240 and expected[1] == 24):
            raise ValueError("JUMP_PLAN")
        field, body = ("restLevel", _REST) if "restLevel" in plan else ("landingLevel", _LANDING)
        shape = f'26&&own(plan,"rejump")===true&&own(plan,"{field}")===1'
        return _compose(shape, body.replace("__EXPECTED__", json.dumps(expected)))
    if "springLevel" in plan or "courseLevel" in plan:
        level = plan.get("springLevel", plan.get("courseLevel"))
        if not (type(expected) is tuple and len(expected) == 2
                and all(type(n) is int for n in expected)
                and 0 <= expected[0] <= 240 and (level != 1 or expected[0] == 0)
                and 2 <= expected[1] <= 240):
            raise ValueError("JUMP_PLAN")
        if "courseLevel" in plan:
            import helmet_course
            if "diversify" in plan:
                shape = (f'27&&own(plan,"rejump")===true&&own(plan,"courseLevel")==={level}'
                         '&&own(plan,"diversify")===true')
                return _compose(shape, helmet_course.body(_ADVANCE, expected, diversify=True))
            shape = f'26&&own(plan,"rejump")===true&&own(plan,"courseLevel")==={level}'
            return _compose(shape, helmet_course.body(_ADVANCE, expected))
        shape = f'26&&own(plan,"rejump")===true&&own(plan,"springLevel")==={level}'
        return _compose(shape, _SPRING.replace("__EXPECTED__", json.dumps(expected)))
    if expected is not None:
        raise ValueError("JUMP_PLAN")
    return _REJUMP_RUNNER if "rejump" in plan else RUNNER
