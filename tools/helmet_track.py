"""Private position trace for the pinned physics inputs. No level art or gameplay logic."""

import helmet_browser as browser
import helmet_physics_inputs as physics
import helmet_runner as runner

ARCHIVE = {"index.html", "maoe-core.js", "maoe-track.js"}


def _require(ok):
    if not ok:
        raise ValueError("TRACK")


def spec(req):
    """The caller passes this projection to physics.compile_pinned before packaging."""
    _require(type(req) is dict and set(req) - {"confirm"} == {
        "source", "modules", "runner", "plans",
    })
    cfg = req["runner"]
    _require(type(cfg) is dict and set(cfg) == {"sha256", "expected", "plan", "holdMs"})
    return dict(source=req["source"], modules=req["modules"], sha256=cfg["sha256"],
                expected=cfg["expected"], plan=cfg["plan"])


def validate(req):
    physics.validate(spec(req))
    cfg = req["runner"]
    runner.validate(cfg["plan"], cfg["holdMs"])
    if "confirm" in req:
        import helmet

        helmet.require_hash(req["confirm"])
    plans = req["plans"]
    _require(type(plans) is list and len(plans) == 2)
    for plan in plans:
        _require(type(plan) is dict and set(plan) - {"geometry", "readability"} == {
            "width", "height", "subdirectory", "steps",
        } and plan["subdirectory"] is True)
        browser.validate_plan(plan)
        _require(1 <= len(plan["steps"]) <= 60)
        for step in plan["steps"]:
            _require("focus" not in step)
            _require(step["action"] in {
                "wait", "assert", "click", "down", "move", "up", "drag", "key", "keydown", "keyup",
            })
            if "key" in step:
                _require(step["key"] in ("Space", "Escape", "Tab", "Enter"))
    _require({(p["width"], p["height"]) for p in plans} == {(1366, 768), (1920, 1080)})


def assets(req) -> tuple[bytes, bytes]:
    """Append these classic bindings after maoe-core.js via the standard HTML adapter."""
    validate(req)
    cfg = req["runner"]
    hold = cfg["holdMs"]
    return (_PAGE.replace("__HOLD__", str(hold)).encode(),
            runner.script(cfg["plan"], hold) + _DISPLAY.encode())


_PAGE = """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>跳跃轨迹 · 本机物理观测</title>
<style>
:root{--ink:#14333a;--soft:#45636a;--line:#b9cbc7;--green:#006452;--paper:#f4f5ec}
*{box-sizing:border-box}
body,h1,h2,p,dl,dd{margin:0}
body{background:var(--paper);color:var(--ink);font:clamp(16px,1.12vw,20px)/1.5
  "PingFang SC","Microsoft YaHei",system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(92%,1640px);margin:auto;padding:5vh 0;min-height:100vh;display:grid;
  grid-template-columns:minmax(0,1fr) minmax(19em,26%);gap:3vh 3vw;
  grid-template-rows:auto 1fr auto}
header,footer,.heading,.legend{display:flex;align-items:center;
  justify-content:space-between;gap:.6em}
header,footer{grid-column:1/-1}
h1{font:600 2.2em/1.25 "Songti SC",serif;letter-spacing:.08em}
h2{font-size:1em;letter-spacing:.1em}
header p,footer,.legend{color:var(--soft);font-size:.95em}
header b{color:var(--green);font-size:1.1em}
.chart{position:relative;min-height:400px;background-color:#112f38;background-image:
  linear-gradient(#97bcc414 1px,transparent 1px),
  linear-gradient(90deg,#97bcc414 1px,transparent 1px);
  background-size:32px 32px;border-radius:14px;color:white;isolation:isolate}
.legend{position:absolute;pointer-events:none;left:1.6em;right:1.6em;top:1.35em;color:#cee3e2}
.legend b{color:#a8ebda;font:600 1.02em ui-monospace,monospace}
canvas{position:absolute;inset:0;display:block;width:100%;height:100%;border-radius:inherit;
  cursor:crosshair;touch-action:none;user-select:none}
canvas:active{cursor:grabbing;box-shadow:inset 0 0 0 3px #a8ebda}
aside{display:flex;flex-direction:column;justify-content:space-between;gap:1.2em}
section{border-top:1px solid var(--line);padding-top:.85em}
.heading{margin-bottom:.65em}
.heading span{color:var(--soft);font-size:.92em}
b,dd{font-weight:600}
dl{display:grid;grid-template-columns:repeat(2,1fr);gap:.25em 1.2em}
dl div{display:flex;justify-content:space-between;align-items:baseline}
dt{color:var(--soft)}
dd{font:600 1.22em/1.35 ui-monospace,monospace}
#jump,#land{color:var(--green);font-size:1.65em}
nav{display:grid;grid-template-columns:repeat(4,1fr);gap:.45em}
button{font:inherit;cursor:pointer;color:var(--ink);border:1px solid var(--line);
  background:transparent;min-height:42px;border-radius:.55em}
button:hover{border-color:var(--green)}
button[aria-pressed=true]{color:#fff;background:var(--green);border-color:var(--green)}
#restart{background:var(--ink);color:#fff;border:none;min-height:48px;width:100%}
#restart:hover{background:var(--green)}
:focus-visible{outline:3px solid #bc571d;outline-offset:4px}
footer{border-top:1px solid var(--line);padding-top:1.1em}
footer b{color:var(--ink)}
@media(max-width:940px){main{display:flex;flex-direction:column}
header,footer{align-items:flex-start;flex-direction:column}}
</style></head><body><main>
<header><h1>跳跃轨迹</h1>
<p><b>本机物理观测</b>　仅显示位移，不含平台或机关图。非游戏成品。</p></header>
<div class="chart">
<canvas id="surface" tabindex="0"
  aria-label="跳跃轨迹，按住鼠标左键或空格键，松开发出输入"></canvas>
<div class="legend"><span>120 Hz　等比自适应</span><b id="phase">—</b></div>
</div>
<aside>
<section><div class="heading"><h2>关卡 <b id="level">—</b></h2>
<span>第 <b id="round">—</b> 轮</span></div>
<nav aria-label="切换观测关卡">
<button id="level1">01</button><button id="level2">02</button>
<button id="level3">03</button><button id="level4">04</button>
<button id="level5">05</button><button id="level6">06</button>
<button id="level7">07</button><button id="level8">08</button>
</nav></section>
<section><div class="heading"><h2>释放输入</h2><span>最近 <b id="input">—</b></span></div>
<dl><div><dt>短按</dt><dd id="short">—</dd></div>
<div><dt>长按</dt><dd id="long">—</dd></div></dl></section>
<section><div class="heading"><h2>事件帧数</h2><span>最近 <b id="event">—</b></span></div>
<dl>
<div><dt>起跳</dt><dd id="jump">—</dd></div>
<div><dt>总落地</dt><dd id="land">—</dd></div>
<div><dt>起跳前</dt><dd id="initialLand">—</dd></div>
<div><dt>跳后着陆 <span id="landed" hidden>✓</span></dt><dd id="returned">—</dd></div>
<div><dt>弹起</dt><dd id="spring">—</dd></div><div><dt>碰壁</dt><dd id="wall">—</dd></div>
<div><dt>受伤</dt><dd id="hurt">—</dd></div><div><dt>坠落</dt><dd id="fall">—</dd></div>
<div><dt>到达</dt><dd id="goal">—</dd></div>
</dl></section>
<button id="restart">重新开始本关</button>
</aside>
<footer><p>在图内按住<b>鼠标左键</b>或按住<b>空格键</b>，松开发出输入。<b>Esc</b> 取消。</p>
<p>按住满 <b>__HOLD__ ms</b> 为长按　·　显示最近 1,200 个位移点</p></footer>
</main></body></html>"""


_DISPLAY = r"""
;(()=>{
"use strict";
const byId=id=>document.getElementById(id);
const surface=byId("surface"),pen=surface.getContext("2d");
const buttons=Array.from({length:8},(_,i)=>byId("level"+(i+1)));
const counts={short:0,long:0,jump:0,land:0,spring:0,wall:0,hurt:0,fall:0,goal:0};
const points=[];
let scheduled=false,awaitingLand=false,initialLand=0,returned=0;
function set(id,value){byId(id).textContent=String(value)}
function draw(){
  scheduled=false;
  const w=surface.clientWidth,h=surface.clientHeight,d=Math.min(2,window.devicePixelRatio||1);
  if(!w||!h||!points.length)return;
  if(surface.width!==Math.round(w*d))surface.width=Math.round(w*d);
  if(surface.height!==Math.round(h*d))surface.height=Math.round(h*d);
  pen.setTransform(d,0,0,d,0,0);
  pen.clearRect(0,0,w,h);
  let left=Infinity,right=-Infinity,top=Infinity,bottom=-Infinity;
  for(const {x,y} of points){
    left=Math.min(left,x);right=Math.max(right,x);
    top=Math.min(top,y);bottom=Math.max(bottom,y);
  }
  const ratio=Math.min((w-96)/Math.max(1,right-left),(h-150)/Math.max(1,bottom-top));
  if(!(ratio>0&&Number.isFinite(ratio)))return;
  let px,py;
  pen.lineWidth=3;pen.strokeStyle="#a8ebda";pen.beginPath();
  for(const {x,y} of points){
    px=w/2+((x-left)-(right-left)/2)*ratio;
    py=h/2+((y-top)-(bottom-top)/2)*ratio;
    pen.lineTo(px,py);
  }
  pen.stroke();
  pen.beginPath();pen.arc(px,py,9,0,2*Math.PI);pen.fillStyle="#ffbd76";pen.fill();
  pen.beginPath();pen.arc(px,py,15,0,2*Math.PI);pen.strokeStyle="#ffbd767a";pen.stroke();
}
function repaint(){
  if(!scheduled){scheduled=true;window.requestAnimationFrame(draw)}
}
function publish(view){
  if(view.frame===0){
    awaitingLand=false;initialLand=returned=0;
    set("initialLand",0);set("returned",0);
    byId("landed").hidden=true;
    points.length=0;
    for(const name of Object.keys(counts))set(name,counts[name]=0);
    set("round",view.round);set("level",view.level);set("event","—");set("input","—");
    buttons.forEach((b,i)=>b.setAttribute("aria-pressed",String(view.level===i+1)));
  }
  if(!view.frame||view.phase!=="PLAYING")set("phase",view.phase);
  if(view.input!==null){
    const key=view.input.toLowerCase();
    set(key,++counts[key]);set("input",view.input);
  }
  for(const tag of new Set(view.events)){
    const key=tag.toLowerCase();
    set(key,++counts[key]);set("event",tag);
    if(key==="jump"){
      awaitingLand=true;
      byId("landed").hidden=true;
    }
    if(key==="land"){
      if(!counts.jump)set("initialLand",++initialLand);
      if(awaitingLand){
        awaitingLand=false;
        set("returned",++returned);
        byId("landed").hidden=false;
      }
    }
  }
  const prev=points.at(-1);
  if(!prev||prev.x!==view.x||prev.y!==view.y){
    points.push({x:view.x,y:view.y});
    if(points.length>1200)points.shift();
    repaint();
  }
}
const control=globalThis.MAOERunner.mount(surface,publish);
function button(node,start){
  node.addEventListener("click",e=>{
    if(e.isTrusted&&start())surface.focus({preventScroll:true});
  });
}
buttons.forEach((b,i)=>button(b,()=>control.load(i+1)));
button(byId("restart"),control.restart);
window.addEventListener("resize",repaint);
})();
"""
