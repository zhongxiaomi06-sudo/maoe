"""Local original rendering and human-input observations. No distributable copy."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_airpress as air  # noqa: E402
import helmet_collection as collection  # noqa: E402
import helmet_illustrations as art  # noqa: E402
import helmet_runner as runner  # noqa: E402
import helmet_storyboard as board  # noqa: E402
import helmet_track as track  # noqa: E402

check = h.check
LIMIT = 32 * 1024**2
COUNTERS = {"#short", "#long", "#jump", "#returned", "#round", "#level", "#phase", "#pressure",
            "#cleared", "#next", "#airHold", "#chargeWait", "#releaseNow"}
BUTTONS = {"#restart", "#next", *(f"#level{i}" for i in range(1, 9))}
PAGE = r"""
;(()=>{
"use strict";
const at=id=>document.getElementById(id), surface=at("play"), layer=globalThis.MAOEDrawing;
const set=(id,value)=>{if(at(id).textContent!==String(value))at(id).textContent=String(value)};
const sizes=__SIZES__;
const passed=new Set();
let round=0,counts,air=false,control=null,closed=false,next=null;
function badges(){
  set("cleared",passed.size);
  for(let i=1;i<=8;i++){
    const button=at("level"+i);
    button.setAttribute("data-passed",String(passed.has(i)));
    button.setAttribute("aria-label","第 "+i+" 关"+(passed.has(i)?"，已通过":""));
  }
}
function finish(v){
  at("landed").hidden=true;
  if(v.phase==="FAILED"){
    at("phase").className="missed";
    set("phase",v.events.includes("HURT")?"碰到障碍":"掉下平台");
    return;
  }
  // Only the terminal report, validated against the original step events,
  // can grant a stamp. Selecting or revisiting a level never grants one.
  passed.add(v.level);
  badges();
  const full=passed.size===8;
  set("phase",full?"八关通关":"到达终点");
  at("phase").className="reached";
  next=full?1:v.level%8+1;
  while(!full&&passed.has(next))next=next%8+1;
  set("next",full?"再玩一轮":next===v.level+1?"下一关":
    (next<v.level?"回到":"前往")+"第 "+next+" 关");
  at("next").hidden=false;
}
function publish(v){
  const reset=round!==v.round;
  if(reset){
    round=v.round;
    air=false;
    next=null;
    at("phase").className="";
    at("next").hidden=true;
    badges();
    at("landed").hidden=true;
    counts={jump:0,short:0,long:0,returned:0};
    for(const k of Object.keys(counts))set(k,0);
    set("round",round);set("level",v.level);
    for(let i=1;i<=8;i++)at("level"+i).setAttribute("aria-pressed",String(i===v.level));
    set("phase","准备起跳");
  }
  if(v.input!==null){
    const k=v.input==="LONG"?"long":"short";
    set(k,++counts[k]);
  }
  for(const kind of new Set(v.events)){
    if(kind==="JUMP"){
      air=true;at("landed").hidden=true;set("jump",++counts.jump);set("phase","已起跳");
    }else if(kind==="SPRING"){
      air=true;at("landed").hidden=true;set("phase","弹簧起跳");
    }else if(kind==="LAND"){
      if(air){
        set("returned",++counts.returned);at("landed").hidden=false;set("phase","稳稳落地");
      }else set("phase","准备起跳");
      air=false;
    }
  }
  if(!v.grounded){
    at("landed").hidden=true;
    if(!air)set("phase","空中");
  }
  if(v.phase==="WON"||v.phase==="FAILED")finish(v);
}
function stop(){
  closed=true;
  at("ready").hidden=true;
  if(control)control.close();
}
window.addEventListener("pagehide",stop,{once:true});
async function image(i){
  const img=i===21?at("sky"):new Image();
  if(i!==21)img.src="./art/"+String(i).padStart(2,"0")+".png";
  await img.decode();
  const [w,h]=sizes[i];
  if(!img.complete||w!==img.naturalWidth||h!==img.naturalHeight)throw Error("ATLAS_SIZE");
  return img;
}
async function start(){
  if(layer.keys.length!==21||new Set(layer.keys).size!==21)throw Error("ATLAS_KEYS");
  const images=await Promise.all(sizes.map((_,i)=>image(i)));
  if(closed)return;
  const dict=Object.create(null);
  layer.keys.forEach((key,i)=>{dict[key]=images[i]});
  layer.bind(Object.freeze(dict));
  control=globalThis.MAOERunner.mount(surface,publish);
  for(const id of ["restart","next",...Array.from({length:8},(_,i)=>"level"+(i+1))]){
    at(id).addEventListener("click",e=>{
      if(!e.isTrusted||closed)return;
      try{
        if(id==="next"){
          if(next===null)return;
          if(passed.size===8)passed.clear();
          control.load(next);
        }else if(id==="restart")control.restart();else control.load(Number(id.slice(5)));
      }catch(error){
        stop();set("phase","画面未就绪");throw error;
      }
      surface.focus({preventScroll:true});
    });
  }
  at("ready").hidden=false;
}
start().catch(()=>{stop();set("phase","画面未就绪");throw Error("ATLAS_START")});
})();
"""


def validate(req):
    check(type(req) is dict and set(req) == {"original", "sealed", "plans"}, "ATLAS_INPUT")
    original = req["original"]
    check(type(original) is dict, "ATLAS_INPUT")
    plans = req["plans"]
    if type(plans) is list and any(air.requested(p) for p in plans):
        check(type(original.get("runner")) is dict and original["runner"].get("holdMs") == 220,
              "ATLAS_PLAN")
        plans = [air.ordinary(p) for p in plans]
    track.validate({**{k: v for k, v in original.items() if k != "drawing"}, "plans": plans})
    for plan in req["plans"]:
        steps = plan["steps"]
        check(set(plan) == {"width", "height", "steps", "subdirectory"}
              and 2 <= len(steps) <= 32
              and steps[0] == dict(action="wait", selector="#ready")
              and steps[1] == dict(action="assert", selector="#round", textSha256=h.sha(b"1")),
              "ATLAS_PLAN")
        w, height = plan["width"], plan["height"]
        for s in steps:
            kind = s["action"]
            sel = s.get("selector")
            if kind == "wait":
                check(sel in {"#ready", "#landed", "#pressure", ".pressureLong",
                              ".missed", ".reached", "#airHold", "#chargeWait", "#releaseNow"},
                      "ATLAS_PLAN")
            elif kind == "assert":
                check(sel in COUNTERS and "textSha256" in s
                      or sel in {"#landed", "#pressure", "#next",
                                 "#airHold", "#chargeWait", "#releaseNow"}
                      and set(s) <= {"action", "selector", "visible"}, "ATLAS_PLAN")
            elif kind == "click":
                check(sel in BUTTONS, "ATLAS_PLAN")
            elif kind in {"key", "keydown", "keyup"}:
                check(s["key"] in ("Space", "Escape"), "ATLAS_PLAN")
            elif kind in {"drag", "down", "move"}:
                xy = [(s["x"], s["y"])]
                if kind == "drag":
                    xy.append((s["toX"], s["toY"]))
                check(all(abs(x-w/2) < w*.12 and abs(y-height/2) < height*.3
                          for x, y in xy), "ATLAS_PLAN")
            else:
                check(s == dict(action="up"), "ATLAS_PLAN")


def assemble(store, req):
    validate(req)
    original = req["original"]
    dims, files, script = art.inspect(store, original, sealed=req["sealed"])
    cfg = original["runner"]
    files["maoe-core.js"] = script
    files["maoe-paint.js"] = runner.script(cfg["plan"], cfg["holdMs"], illustrated=True) + (
        PAGE.replace("__SIZES__", json.dumps(dims, separators=(",", ":"))).encode())
    page = board.page(cfg["holdMs"])
    check(page.count(b"</body>") == 1 and b"<script" not in page.lower(), "ATLAS_PAGE")
    files["index.html"] = page.replace(
        b"</body>", b'<script src="./maoe-core.js"></script>'
        b'<script src="./maoe-paint.js"></script></body>')
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)


def handoff(store, key, release, incoming, guard, pipe):
    check(type(incoming) is dict, "ATLAS_INPUT")
    req = dict(incoming)
    check(not ("confirm" in req and "audit" in req), "SCOPE")
    op = "confirm" if "confirm" in req else "audit" if "audit" in req else "preview"
    token = None
    if op != "preview":
        token = req.pop(op)
        h.require_hash(token)
    if op != "audit":
        collection.check_driver()
    snapshot = pipe([], False)
    check(not snapshot["patches"], "SCOPE")
    files, digest, size = assemble(store, req)
    return collection.observe(store, key, release, guard, pipe, op, token, snapshot,
                              "illustration", req, files, digest, size)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(LIMIT+1)
        check(len(raw) <= LIMIT, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        with h.controller_session(args.project, args.release) as (store, guard, pipe):
            result = handoff(store, args.project, args.release, request, guard, pipe)
        print(h.canonical(result).decode())
        return 2 if result["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), accepted=False,
                              submitted=False, modelCalls=0)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
