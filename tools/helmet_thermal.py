"""Optional local instrument surround for the original vertical thermal scene."""

import hashlib
import math


def _logical(plan, step):
    """CSS pixels on a centered full-height portrait canvas."""
    scale = 844 / plan["height"]
    return (step["x"] - plan["width"] / 2) * scale + 195, step["y"] * scale


def supplemental_route(plan):
    """Narrow the ordinary browser grammar to the three supplemental traces."""
    steps = plan["steps"]

    def reading(i, value):
        step = steps[i]
        return (step.keys() <= {"action", "selector", "textSha256", "textTransition"}
                and step["action"] == "assert" and step.get("selector") == "#reading"
                and step.get("textSha256") == hashlib.sha256(str(value).encode()).hexdigest())

    if len(steps) not in (8, 14) or not reading(0, 28):
        return False
    if steps[1] == {"action": "key", "key": "Tab"}:
        return (len(steps) == 8
                and all(steps[i]["action"] == "key" and steps[i].get("key") == key
                        and steps[i].get("thermalTarget") == target and reading(i+1, target)
                        for i, key, target in ((2, "ArrowRight", 29), (4, "ArrowLeft", 28)))
                and steps[6] == {"action": "click", "selector": "#restart"}
                and reading(7, 28))
    if ([s["action"] for s in steps[1:7]] != ["down", *["move"] * 4, "up"]
            or steps[6].get("thermalTarget") != 68
            or not any((s["x"], s["y"]) != (steps[1]["x"], steps[1]["y"]) for s in steps[2:6])):
        return False
    for step in steps[1:6]:
        x, y = _logical(plan, step)
        if not (0 <= x < 390 and 0 <= y < 844):
            return False
    # The browser has already checked the exact replay, state pins and 92 claim
    # through cooling_path when it saw the takeover.
    if len(steps) == 14:
        return steps[7].get("takeover") is True and steps[7].get("ceiling") is True
    # The settled release already binds the visible number and the state.
    return steps[7] == {"action": "assert", "selector": "#reading"} or reading(7, 68)


def same_route(left, right):
    """Compare two validated plans, allowing only CSS rounding in pointer samples."""
    if len(left["steps"]) != len(right["steps"]):
        return False
    for a, b in zip(left["steps"], right["steps"], strict=True):
        if a.keys() != b.keys() or any(a[k] != b[k] for k in a.keys() - {"x", "y"}):
            return False
        if "x" in a and math.dist(_logical(left, a), _logical(right, b)) > 2.5:
            return False
    return True


def instrument(adapter):
    # The legacy canvas, input, raw value, cancellation and disposal paths stay shared.
    for anchor, insertion in (
        ("    pointers(run);", _CONNECT),
        ("      const text=String(value);", _SAMPLE),
        ("    if(reading){reading.hidden=true;", _HIDE),
    ):
        if adapter.count(anchor) != 1:
            raise ValueError("SURFACE")
        adapter = adapter.replace(anchor, insertion + "\n" + anchor)
    return adapter.replace("const text=String(value);",
                           "const text=String(Number(value.toFixed(1)));")


_CONNECT = r"""
    const t=config.thermal;
    run.actual=bind(control,t.actual);
    run.idle=bind(control,t.idle);
    run.state=bind(control,t.state);
    const panel=document.getElementById("instrument");
    const actual=document.getElementById("actual");
    const idle=document.getElementById("idle");
    const state=document.getElementById("state");
    const meter=document.getElementById("meter");
    guard(panel&&actual&&idle&&state&&meter);
    const put=(node,label)=>{if(node.textContent!==label)node.textContent=label};
    run.paint=value=>{
      const now=run.actual(),elapsed=run.idle(),label=run.state();
      guard([value,now].every(x=>Number.isFinite(x)&&x>=28-1e-8&&x<=92+1e-8));
      guard(Number.isFinite(elapsed)&&elapsed>=0);
      guard(typeof label==="string"&&
        /^[\u3400-\u9fff\u3001\u3002\uff0c\uff01\u2026\u00b7 ]{1,32}$/u.test(label)
        &&/[\u3400-\u9fff]/u.test(label));
      const shown=now.toFixed(1);
      if(panel.hidden||actual.textContent!==shown){
        put(actual,shown);
        meter.style.setProperty("--level",((now-28)/64*100).toFixed(3)+"%");
        document.body.style.setProperty("--warm",Math.min(1,(now-28)/42).toFixed(3))
      }
      put(state,label);
      put(idle,String(Math.min(10,Math.floor(elapsed))));
      // Never write the rounded display value back into the original scene.
      run.canvas.dataset.setpoint=String(value);
      run.canvas.dataset.actual=String(now);
      run.canvas.dataset.rest=String(elapsed);
      if(panel.hidden)panel.hidden=false
    };"""
_SAMPLE = '      run.paint(value);'
_HIDE = r"""
    const panel=document.getElementById("instrument");
    if(panel)panel.hidden=true;
    document.body?.style.removeProperty("--warm");"""


def _scenery():
    # Deterministic etched alpine skyline. No random source, bitmap, font or external symbol.
    sky = []
    for i in range(88):
        x, y = (i * 277 + 63) % 1600, (i * i * 13 + 43 * i + 64) % 541
        if i % 8 == 0:
            sky.append(f'<path d="M{x} {y-5}l1 4 4 1-4 1-1 4-1-4-4-1 4-1Z"/>')
        else:
            sky.append(f'<circle cx="{x}" cy="{y}" r="{[.65, 1.2, 1.7][i%3]}"/>')
    wood = []
    for row, (color, step, height, base) in enumerate((
            ("#30536a", 12, 80, 766), ("#173746", 21, 127, 813), ("#0a232f", 34, 189, 895))):
        path = []
        shade = []
        for i, x in enumerate(range(-10, 1640, step)):
            y = round(base + math.sin(x / 118 + row) * 28 + math.cos(x / 67) * 14)
            h = round(height * (.25 + ((i * 83 + row * 7) % 31) / 46))
            for n in range(4):
                top = y - h + round(h * n * .17)
                half = max(2, round(h * (.071 + n * .032)))
                foot = top + round(h * (.28 + n * .04))
                path.append(f"M{x} {top}L{x+half} {foot}l-{half} -3 -{half} 3Z")
                if n < 3 and h > 45:
                    shade.append(f"M{x} {top}l-{half} {foot-top} 4 -4Z")
        wood.append(f'<path fill="{color}" d="{"".join(path)}"/>'
                    f'<path fill="#aad4db" opacity=".29" d="{"".join(shade)}"/>')
    return """<svg id="landscape" viewBox="0 0 1600 900"
preserveAspectRatio="none" aria-hidden="true">
<g fill="#afdeed" opacity=".64">""" + "".join(sky) + """</g>
<path fill="#49687d" d="M0 519 83 604 184 552 267 638 330 604 491 668 606 625 850 755
1100 634 1250 659 1361 582 1419 628 1513 522 1600 593V900H0Z"/>
<path fill="#afcace" d="M0 519 83 604 41 583 0 568M83 604 184 552 267 638 202 596 187 600
175 587 114 612 187 567M1250 659 1361 582 1419 628 1367 610 1350 630 1343 616
M1419 628 1513 522 1600 593 1548 567 1540 577 1514 550 1503 585 1498 567Z"/>
<path fill="#27485d" d="M0 631 102 668 231 620 320 681 478 616 743 713 881 664
1095 697 1200 684 1261 709 1439 620 1484 642 1600 580V900H0Z"/>
<path fill="#7e9fad" d="M94 670 230 621 299 665 233 642 210 657 206 647
M392 653 478 616 565 648 462 639M1416 653 1600 580 1600 624 1564 620Z"/>
<path fill="#183948" d="M0 695Q340 805 622 695T1200 720L1600 678V900H0Z"/>
<path fill="#0b2634" d="M0 792Q315 746 490 799T910 785L1600 762V900H0Z"/>
""" + "".join(wood) + """
<path fill="#071b25" d="M0 834Q107 786 295 845T627 846H997Q1176 788 1444 822L1600 806V900H0Z"/>
<path fill="#528397" d="M0 835Q100 780 294 844L141 814Q92 800 0 835
M1180 812Q1337 793 1444 822L1600 806 1600 815 1430 832Q1311 802 1180 812"/>
<g transform="translate(169 749)">
<path d="M0 68V31L31 6 119 17 132 53V83Z" fill="#152530"/>
<path d="M60 31V72L131 83V38Z" fill="#352e2c"/>
<path d="M82 6V-12H94V6" fill="#172734"/>
<path d="M-8 37 31 0 111 8 141 40 60 34 31 9 0 39Z" fill="#bddae1"/>
<path d="M-8 37 31 0 56 24 100 29 127 24 141 40 60 34 31 9 0 39Z" fill="#7e9ca7"/>
<g fill="#ffd78c"><path d="M9 38h14v16H9ZM73 45h16v16H73ZM103 48h16v16H103Z"/>
<path d="M32 44h18v25H32Z"/></g>
<path stroke="#2d3030" d="M16 38V55M9 46H23M81 45V61M73 53H89M111 48V64M103 56H119"/>
<path stroke="#e1f1ea" fill="none" stroke-width="4" opacity=".28" stroke-linecap="round"
 d="M88 -20C112 -31 69 -32 92 -43S128 -67 101 -75"/>
<path fill="#ffc36c" opacity=".24" d="M32 69H50L94 83 4 74Z"/>
</g></svg>"""


def _inlay():
    """Etched window and dial markings on the 390 by 844 instrument surround."""
    rim = []
    for index in range(65):
        delta = 12 if not index % 8 else 7 if not index % 4 else 3
        rim.append(f'<path transform="rotate({(index-32)*4.5})" d="M0 -162v-{delta}"/>')
    # Keep the strip containing the three moving faces and the glass dial clear.
    return """<svg class="inlay" viewBox="0 0 390 844" aria-hidden="true" focusable="false">
<g fill="#fff3c8">
<path d="M105 56a33 33 0 1 0 29 47 32 32 0 0 1-29-47Z"/>
<path d="m138 58 1.8 8 8 1.8-8 1.8-1.8 8-1.8-8-8-1.8 8-1.8Z"/>
<circle cx="157" cy="87" r="1.4"/><circle cx="127" cy="48" r="1.8"/></g>
<g fill="none" stroke="#a9f7e4" opacity=".36">
<path d="M-2 157Q104 211 219 129T410 77" opacity=".42"/>
<path d="M-2 163Q104 220 219 132T410 72" opacity=".78"/>
<path d="M176 205Q266 172 323 130T410 105" opacity=".31"/></g>
<g fill="#acdcd6">
<path opacity=".09" d="M0 114Q127 189 207 120T390 51V74Q327 46 207 143T0 162Z"/>
<path opacity=".07" d="M0 146Q136 212 228 126T390 68V74Q326 53 230 131T0 162Z"/>
<path opacity=".1" d="M0 241 45 212 91 243 122 233 187 265 271 202 305 220 340 196 390 223V271H0Z"/>
<path opacity=".36" d="M0 241 45 212 91 243 48 224 31 230 37 221Z
M221 241 271 202 305 220 340 196 390 223 341 206 345 216 332 210 306 227 275 213 259 226
267 213Z"/></g>
<g stroke="#b9e4e2" fill="none" stroke-linecap="round" opacity=".63">
<path d="M6 346H384M18 353H88M250 353H372M28 361H64M218 363H316" opacity=".6"/>
<path d="m15 365 14-4m289-4 53-4m-285 0 33-2"/></g>
<g stroke="#c4ad85" stroke-width="1.35" fill="none">
<path d="M0 426H390M0 430H390M0 836H390" opacity=".55"/>
<path d="M35 473H131m128 0h96" opacity=".45"/>
<g transform="translate(195 656)">
<circle r="158" opacity=".42"/><circle r="177" opacity=".2"/>
<g opacity=".88">""" + "".join(rim) + """</g></g></g>
<g fill="none" stroke="#f4cf8f" stroke-width="2" stroke-linecap="round">
<path d="M153 471H167M222 471H236M229 464V478"/>
<path d="M185 477A14 14 0 0 1 207 460M207 454V461H200" stroke-width="1.5"/>
<circle cx="195" cy="470" r="3" fill="#f4cf8f" stroke="none"/></g>
<g fill="none" stroke="#c4ad85" stroke-width="1.4" opacity=".6">
<circle cx="23" cy="454" r="5"/><circle cx="367" cy="454" r="5"/>
<circle cx="23" cy="816" r="5"/><circle cx="367" cy="816" r="5"/>
<path d="m20 451 6 6m338 0 6-6M20 819l6-6m338 0 6 6"/></g></svg>"""


def page(width, height):
    lines = "".join(f'<i style="left:{100*i/64:.4f}%"></i>' for i in range(65))
    return (_SHEET.replace("@W@", str(width)).replace("@H@", str(height))
            .replace("@ART@", _scenery()).replace("@INLAY@", _inlay())
            .replace("@TICKS@", lines)).encode()


_SHEET = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>温控雪巢</title><style>
*{box-sizing:border-box}body{margin:0;height:100vh;overflow:hidden;color:#edf7fa;
--rim:calc(50vw - 50vh * @W@ / @H@);--warm:0;--gold:#ffce85;
font:clamp(15px,1.13vw,22px)/1.65 system-ui,sans-serif;
background:linear-gradient(180deg,#06141e,#132f42 48%,#426579 76%,#091d2c)}
body:before,body:after{content:"";position:fixed;inset:0;pointer-events:none}
body:before{background:radial-gradient(ellipse at 29% 84%,#86dcd54d,transparent 45%),
radial-gradient(ellipse at 100% 71%,#bcbbfc38,transparent 35%)}
body:after{opacity:var(--warm);background:
radial-gradient(ellipse at 16% 89%,#ffa84a80,transparent 22%),
linear-gradient(0deg,transparent 13%,#ff965136 35%,transparent 73%);mix-blend-mode:screen}
#landscape{position:fixed;width:100%;height:100%;left:0;top:0;pointer-events:none}
main{position:absolute;left:50%;top:50%;width:min(100vw,calc(100vh * @W@ / @H@));
aspect-ratio:@W@/@H@;transform:translate(-50%,-50%);background:#05080b;
box-shadow:0 0 0 3px #081a24,0 0 0 4px #93bfbe,0 0 0 9px #102938,0 0 0 10px #5e7e85,
0 0 0 17px #06131c,0 0 0 18px #315568,0 0 70px 16px #010a13ac;z-index:1}
#surface{display:block;width:100%!important;height:100%!important;touch-action:none;cursor:grab}
#surface:active{cursor:grabbing}
main:before{content:"";position:absolute;inset:33% 20% 59%;pointer-events:none;
backdrop-filter:brightness(1.16);opacity:clamp(0,1 - 1.17 * var(--warm),1);
mask-image:radial-gradient(ellipse 50% 50%,#000 60%,transparent)}
main:after,.inlay{content:"";position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
main:after{background:
radial-gradient(circle at 26% 10.5%,#ffda842d,transparent 14%),
radial-gradient(ellipse 60% 14% at 68% 16%,#6ba7ce2e,transparent),
linear-gradient(transparent 16%,#66c6d71c 31%,transparent 34%),
linear-gradient(transparent 41%,#a6d9e034 42%,transparent 46%),
radial-gradient(circle at 50% 77.7%,transparent 25%,#0d213b38 32%,transparent 42%);
box-shadow:inset 0 0 32px #000b2347}
.inlay{z-index:1;user-select:none}
header,aside{position:absolute;width:min(calc(var(--rim) - 84px),23vw);top:34.5%;
transform:translateY(-50%);z-index:2}
header{left:calc(var(--rim) / 2);transform:translate(-50%,-50%)}
aside{right:calc(var(--rim) / 2);transform:translate(50%,-50%)}
header svg{color:var(--gold);width:3.85em;display:block;margin-bottom:1.35em}
small,label{font-size:.83em;letter-spacing:.18em;color:#cee3ee}
small{display:block;font:600 .75em ui-monospace,monospace;color:var(--gold);letter-spacing:.24em}
h1{font-family:"Songti SC","Noto Serif CJK SC",serif;letter-spacing:.045em;
font-size:min(4.4vw,8vh);font-weight:700;line-height:1.25;margin:.16em 0 .32em}
p{margin:0;color:#d3e6ea}strong{font-weight:600;color:var(--gold)}
.hint{display:grid;grid-template-columns:2.25em auto;gap:.8em;align-items:center;
margin-top:1.45em;padding-top:1.2em;border-top:1px solid #aacbd647;font-size:.91em}
.hint svg{width:2.3em;margin:0}
.hint p{max-width:18.4em}
@media(min-width:1200px) and (max-height:768px){
.hint{width:clamp(100%,338px,100% + 44px)}
.hint p{font-size:16px;font-weight:500;line-height:1.55;color:#edf7fa}}
h2{font-size:1em;letter-spacing:.16em;font-weight:500;margin:0;color:#c5e0e5}
#instrument{font-variant-numeric:tabular-nums}
#actual{font:400 min(6vw,10vh)/1.25 Georgia,serif;letter-spacing:-.03em;color:#fff6db}
#state{font-size:.94em;float:right;color:var(--gold);max-width:55%;text-align:right;
line-height:1.4;overflow-wrap:anywhere}
#meter{position:relative;margin:1.3em 0 2.2em;height:.38em;border-radius:.1em;
background:linear-gradient(90deg,#71bddb,#b4d6d5 53%,#ffc166 56.25% 71.875%,#d58063 78%,#db7063)}
#meter:after{content:"";position:absolute;left:var(--level);width:4px;height:1.65em;
bottom:-.28em;background:#fffaf0;box-shadow:0 0 4px #051126;transform:translateX(-50%)}
i{position:absolute;bottom:calc(100% + 3px);height:.22em;width:1px;background:#b6d5e68a}
i:nth-child(4n+1){height:.52em;background:#daeaf7}
#meter b{position:absolute;top:155%;font-size:.8em;font-weight:500;color:#d2e6ee}
#meter b:nth-of-type(2){left:64.06%;transform:translateX(-50%);color:var(--gold);white-space:nowrap}
#meter b:last-child{right:0}
.row{display:flex;justify-content:space-between;gap:.6em;align-items:center;
border-top:1px solid #aecbd34a;min-height:2.7em}
output:not([hidden]){display:block;font:500 1.15em/1.55 ui-monospace,monospace;white-space:nowrap}
button{display:flex;align-items:center;justify-content:center;gap:.7em;background:#f3ce95;
color:#132735;border:1px solid #ffffdd80;box-shadow:inset 0 -3px 0 #7748214d,0 3px 16px #0b213b40;
font:600 .9em system-ui,sans-serif;letter-spacing:.12em;width:100%;padding:.95em;
border-radius:8px;cursor:pointer;margin-top:1.1em}
button:hover{background:#ffe5af}button:active{transform:translateY(1px)}
button:focus-visible{outline:3px solid #e4fbff;outline-offset:4px}
@media(max-aspect-ratio:7/5){header,aside{font-size:13px;width:calc(var(--rim) - 48px)}
h1{font-size:3.5vw}.hint{display:block}.hint svg,header>svg{display:none}}
@media(max-aspect-ratio:1/1){body{overflow:auto;min-width:960px;min-height:560px}
main{position:absolute;left:480px;width:min(45vw,calc(100vh * @W@ / @H@))}
header,aside{width:200px;left:20px;transform:none;top:8vh}
aside{left:735px}#landscape{min-width:960px}}
</style></head><body>@ART@
<header>
<svg viewBox="0 0 80 54" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
<path d="M1 50L25 15 37 30M17 50L48 6 79 50H1M34 26L43 22 48 27 54 20 63 27
M11 35L24 28 28 32 32 27M25 50L32 41M35 50L44 36M59 50L55 43"/>
<circle cx="13" cy="9" r="6" fill="currentColor" stroke="none"/></svg>
<small>SNOW NEST</small><h1>温控雪巢</h1>
<p>把巢温调到 <strong>64 – 74</strong>，<br>让雪夜里的小家伙们暖和起来。</p>
<div class="hint"><svg viewBox="0 0 40 40" fill="none" stroke="currentColor" stroke-width="2"
aria-hidden="true"><path d="M7 32A18 18 0 1 1 33 32M26 31L33 33 34 26"/>
<circle cx="20" cy="20" r="11"/><path d="M20 20L25 13"/></svg>
<p>按住旋钮，顺时针升温，逆时针降温。<br>松手后观察巢温。</p></div>
</header>
<main id="viewport"><canvas id="surface" width="@W@" height="@H@"
aria-label="雪巢与温控旋钮"></canvas>@INLAY@</main>
<aside><section id="instrument" hidden>
<span id="state" role="status"></span><h2>当前巢温</h2><div id="actual"></div>
<div id="meter" aria-hidden="true">@TICKS@<b>28</b><b>64 – 74</b><b>92</b></div>
<div class="row"><label for="reading">设温</label><output id="reading" hidden></output></div>
<div class="row"><label>静置</label><span><span id="idle"></span> / 10 秒</span></div>
</section>
<button type="button" id="restart"><svg viewBox="0 0 20 20" width="18" height="18"
fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
<path d="M3 10a7 7 0 1 1 2 5M3 4v6h6"/></svg>重新开始</button>
</aside></body></html>"""
