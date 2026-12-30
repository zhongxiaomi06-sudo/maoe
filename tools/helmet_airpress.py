"""Single combined keyboard launch and airborne pointer press for the illustrated page."""

import hashlib
import json


def route(width, height):
    def seen(name, value):
        digest = hashlib.sha256(str(value).encode("ascii")).hexdigest()
        return dict(action="assert", selector="#" + name, textSha256=digest)

    return dict(width=width, height=height, subdirectory=True, steps=[
        dict(action="wait", selector="#ready"), seen("round", 1),
        dict(action="down", x=width // 2, y=height // 2, airStart=True),
        dict(action="wait", selector="#releaseNow", ms=5000), dict(action="up"),
        dict(action="wait", selector="#landed", ms=5000),
        seen("returned", 2), seen("jump", 2), seen("short", 1), seen("long", 1),
        seen("round", 1), seen("level", 1),
        dict(action="assert", selector="#releaseNow", visible=False),
    ])


def plans():
    return [route(*size) for size in ((1366, 768), (1920, 1080))]


def requested(plan):
    return (type(plan) is dict and type(plan.get("steps")) is list
            and any(type(s) is dict and "airStart" in s for s in plan["steps"]))


def ordinary(plan):
    """Check the full fixed route before giving its pointer path to the ordinary validator."""
    for candidate in plans():
        if (candidate == plan and json.dumps(candidate, sort_keys=True)
                == json.dumps(plan, sort_keys=True)):
            del candidate["steps"][2]["airStart"]
            return candidate
    raise ValueError("ATLAS_PLAN")


# Runs only in the existing isolated observer. Sample the first flight in
# the capture phase of the real down event, before the game gets the event.
# Confirm the newly visible prompt again on the bubbling side of that event.
ARM = r"""
(()=>{
  const by=id=>document.getElementById(id);
  const panel=by("play");
  if(!panel||panel.localName!=="canvas"||globalThis.airPressSample)return false;
  const value=id=>by(id)?.textContent;
  const first=()=>value("level")==="1"&&value("round")==="1"&&
    value("long")==="0"&&value("returned")==="0"&&by("landed")?.hidden===true;
  const flying=()=>first()&&value("jump")==="1"&&value("short")==="1"&&
    value("phase")==="已起跳";
  if(!first()||value("jump")!=="0"||value("short")!=="0"||
     by("airHold")?.hidden!==true||by("releaseNow")?.hidden!==true)return false;
  let start=null,short=false,down=null,confirmed=false;
  const space=e=>e.isTrusted&&e.code==="Space"&&!e.repeat&&!e.isComposing&&
    !e.altKey&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey&&
    [panel,document.body,document.documentElement].includes(e.target);
  addEventListener("keydown",e=>{
    if(space(e))start=e.timeStamp;
  },{capture:true,once:true});
  addEventListener("keyup",e=>{
    short=space(e)&&start!==null&&e.timeStamp>start&&e.timeStamp-start<220;
  },{capture:true,once:true});
  addEventListener("pointerdown",e=>{
    if(short&&e.isTrusted&&e.target===panel&&e.pointerType==="mouse"&&
       e.button===0&&e.buttons===1&&e.isPrimary&&flying()&&
       by("airHold")?.hidden===true&&by("pressure")?.hidden===true)down=e;
  },{capture:true,once:true});
  addEventListener("pointerdown",e=>{
    confirmed=down===e&&flying()&&desktopTarget("#airHold")==="VISIBLE"&&
      desktopTarget("#pressure")==="VISIBLE"&&by("releaseNow")?.hidden===true;
    down=null;
  },{once:true});
  globalThis.airPressSample=()=>confirmed;
  globalThis.waitAirLaunch=()=>new Promise(resolve=>{
    const limit=performance.now()+3000;
    function read(){
      if(!short||!first()||performance.now()>limit)return resolve(false);
      if(value("jump")==="1")return resolve(flying());
      requestAnimationFrame(read);
    }
    read();
  });
  return true;
})()
"""
