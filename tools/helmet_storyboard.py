"""A passive desktop frame for a portrait 390 × 515 playfield."""

_STYLE = """
*{box-sizing:border-box}
html{font-size:min(1.25vh,.72vw)}
body{
  --ink:#184a40;--red:#b93524;--sun:#e45437;--paper:#fcf6e4;--hair:#b9bca2;
  --book:"Songti SC","STSong","Noto Serif CJK SC","Source Han Serif SC",SimSun,serif;
  color:var(--ink);font:1.6rem/1.5 "PingFang SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif;
  margin:0;background-color:var(--paper);
  background-image:
    repeating-linear-gradient(17deg,#94653406 0 1px,transparent 1px 4px),
    repeating-linear-gradient(104deg,#65482606 0 1px,transparent 1px 3px),
    radial-gradient(ellipse at 50% 44%,#fffdf1 14%,#f9f1da 97%);
}
main{
  width:100%;height:100vh;position:relative;isolation:isolate;
  display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);
  grid-template-rows:100%;place-items:center;user-select:none;
}
main::before,main::after{
  content:"";position:absolute;inset:1.35rem;pointer-events:none;z-index:-1;
  border:1px solid #b9352480;border-radius:.3rem;
}
main::after{
  inset:0;border:0;border-radius:0;
  background:repeating-linear-gradient(45deg,#b9352466 0 .2rem,transparent .2rem .52rem)
             top/100% .62rem no-repeat,
             repeating-linear-gradient(45deg,#b9352466 0 .2rem,transparent .2rem .52rem)
             bottom/100% .62rem no-repeat;
}
svg{display:block;pointer-events:none}
.corner{width:10.5rem;position:absolute;z-index:-1;color:var(--red)}
.nw,.ne{top:1.4rem}
.sw,.se{bottom:1.4rem}
.nw,.sw{left:1.4rem}
.ne,.se{right:1.4rem}
.ne{transform:scaleX(-1)}
.sw{transform:scaleY(-1)}
.se{transform:scale(-1)}
/* Both layers have exactly the same content box. Only the outer moulding is rounded. */
.frame{
  position:relative;padding:1rem;border:2px solid var(--ink);border-radius:1.15rem;
  background:var(--paper);
  box-shadow:0 .4rem 0 var(--ink),0 1.2rem 2.4rem #57291826,inset 0 0 0 .3rem #f1dfba;
}
.field{
  position:relative;width:54.6rem;height:72.1rem;isolation:isolate;
  outline:1px solid var(--ink);background:#f4f0d9;
}
#play,#sky{display:block;position:absolute;inset:0;width:100%;height:100%}
#sky{object-fit:cover;pointer-events:none;z-index:0}
#play{z-index:1;touch-action:none;cursor:crosshair;outline-offset:.35rem}
#play:focus-visible,button:focus-visible{outline:.3rem solid #1b6495}
.intro,.ledger{width:29.6rem}
h1,h2,p,dl,dd{margin:0}
h1,h2,.status,.level-line{font-family:var(--book);font-weight:900}
h1{
  font-size:5.25rem;letter-spacing:.06em;line-height:1.32;text-align:center;
  transform:rotate(-3deg);white-space:nowrap;
}
h1 span{color:var(--red);display:inline-block;transform:translateY(-.41rem) rotate(-4deg)}
.print{width:100%;margin:0 auto 1.2rem}
.knots{width:100%;margin:1.45rem auto 2rem}
.instructions{padding:0 .5rem}
h2{font-size:2.1rem;line-height:1.4;letter-spacing:.1em}
.instructions h2,.legend{display:flex;align-items:center;gap:1rem}
.instructions h2::after,.legend::after{
  content:"";flex:1;border-top:1px solid var(--hair);border-bottom:1px solid var(--hair);
  height:.3rem;
}
.move{
  display:flex;align-items:center;gap:1rem;font-size:1.7rem;line-height:2.35rem;
  margin:1.4rem 0;font-weight:600;white-space:nowrap;
}
.move svg{width:3rem;flex:none;color:var(--red)}
#releaseNow{font-weight:800}
kbd{
  display:inline-block;border:1px solid currentColor;border-radius:.45rem;
  padding:.1rem .65rem;box-shadow:0 .18rem 0 #184a4066;
  font-family:inherit;font-size:1.5rem;line-height:2.15rem;
  background:#fffaf0;vertical-align:.08em;
}
.threshold{
  position:relative;
  display:flex;justify-content:center;align-items:baseline;gap:.45rem;color:var(--red);
  font-size:1.5rem;padding:.65rem 0 .75rem;margin-top:2.25rem;
  border-block:1px dashed #bb493c88;background:#dc493507;
}
.threshold b,.level-line b,dd,.levels button{
  font-family:Georgia,"Times New Roman",serif;font-weight:bold;
  font-variant-numeric:lining-nums tabular-nums;
}
.threshold b{font-size:2.2rem}
#pressure{
  position:absolute;inset:0;pointer-events:none;background:#f9eed6;
  color:var(--ink);text-align:left;padding:.65rem 1.2rem;
  font-weight:800;font-size:1.65rem;line-height:2.2rem;letter-spacing:.13em;
}
#pressure::before,#pressure::after{
  content:"";position:absolute;inset:36% 1.25rem 36% 6.4rem;
  background:#d8c6a6;border-radius:1rem;
}
#pressure::after{
  background:repeating-linear-gradient(110deg,var(--red) 0 1rem,#fcac66 1rem 1.24rem);
  transform:scaleX(var(--fill,0));transform-origin:left;
}
.ledger{display:grid;gap:2.7rem}
.level-line{
  display:flex;align-items:baseline;justify-content:space-between;
  border-top:.32rem solid currentColor;padding:.8rem 0 1.5rem;
  font-size:2.25rem;letter-spacing:.04em;line-height:1.15;
}
.level-line b{font-size:4.8rem;color:var(--red);margin:0 .25rem}
.level-line .round{font-size:1.7rem;letter-spacing:0}
.round b{font-size:2.3rem;color:var(--ink)}
.status{
  display:grid;grid-template-columns:3.4rem 1fr 3.4rem;place-items:center;
  height:5.1rem;background:var(--ink);color:var(--paper);letter-spacing:.13em;
  font-size:2.2rem;line-height:1.2;
  outline:1px solid var(--ink);outline-offset:.25rem;
}
.signal{display:grid;place-items:center}
#ready,#landed{
  width:1rem;height:1rem;border-radius:50%;background:#ffdf87;
  outline:1px solid #ffdf87;outline-offset:.32rem;
}
#landed{background:#ffa082;outline-color:#ffa082}
dl{display:grid;grid-template-columns:1fr 1fr;column-gap:2.5rem;margin-top:1.3rem}
dl div{
  display:flex;align-items:baseline;justify-content:space-between;gap:.3rem;
  border-bottom:1px solid var(--hair);line-height:4.6rem;
}
dt{font-size:1.6rem;font-weight:600;letter-spacing:.1em}
dd{font-size:2.45rem}
button{
  font:inherit;color:inherit;cursor:pointer;outline-offset:.45rem;
  border:0;background:none;appearance:none;touch-action:manipulation;
}
.levels{display:grid;grid-template-columns:repeat(4,1fr);gap:1.05rem;margin-top:1.4rem}
.levels button{
  position:relative;border:1.5px solid var(--ink);border-radius:.6rem;height:5.9rem;
  font-size:2.5rem;line-height:1;background:#fffbed;box-shadow:0 .24rem 0 #174b402f;
}
.levels button:hover{background:#e3ead6}
.legend small{font:600 1.5rem/1.3 "PingFang SC",sans-serif;letter-spacing:0;color:#426657}
#cleared{font:700 1.9rem Georgia,serif;color:var(--red)}
.levels button[data-passed="true"]::before{
  content:"";position:absolute;left:.55rem;bottom:.85rem;width:.95rem;height:.48rem;
  border:solid currentColor;border-width:0 0 .25rem .25rem;transform:rotate(-45deg);
}
.status:has(.reached){background:#17624b;outline-color:#17624b}
.status:has(.missed){background:#a23121;outline-color:#a23121}
.levels button[aria-pressed="true"]{
  color:#fffbea;background:var(--red);border-color:var(--red);
  box-shadow:inset 0 0 0 .25rem var(--red),inset 0 0 0 .34rem #fff7dca6,0 .24rem 0 #852b18;
}
.levels button[aria-pressed="true"]::after{
  content:"";position:absolute;right:.9rem;top:.7rem;transform:rotate(38deg);
  width:.43rem;height:.82rem;border-radius:50%;background:currentColor;
}
.actions{display:flex;gap:1rem}
.actions button{
  flex:1;min-width:0;height:5.1rem;border:2px solid var(--ink);border-radius:.5rem;
  font-size:1.85rem;font-weight:700;white-space:nowrap;
}
#next{
  background:var(--red);color:#fffbea;border-color:#912713;box-shadow:0 .2rem 0 #852b18;
}
#next:hover{background:#992718}
#restart{
  display:flex;align-items:center;justify-content:center;gap:1rem;
  letter-spacing:.13em;
}
.ledger:has(.reached) .actions button{font-size:1.6rem;letter-spacing:0}
#restart svg{width:2.2rem}
#restart:hover{color:var(--paper);background:var(--ink)}
button:active{transform:translateY(.15rem)}
.chopsticks{width:100%;margin-top:-.4rem}
"""


# The screen print uses flat inks, broken contour strokes and uneven hatching.
_PRINT = """
<svg class="print" viewBox="0 0 310 225" aria-hidden="true">
<circle cx="163" cy="104" r="87" fill="#e85636"/>
<g fill="none" stroke="#fcf6e4" stroke-width="2">
<path d="M62 83h40m-32 5h49m92-2h42m-57 5h72M70 139h185M74 145h180M77 152h175"/>
<path d="M95 165h157M112 170h130M115 176h102M112 182h116"/>
</g>
<g fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round">
<path d="M41 191q66 2 126-1l95 2m-207 6h148m7-1h29M102 204l74 1"/>
<path d="M24 107h51m-41 6h57m-32-13h30M248 97h31m-15 6h32"/>
</g>
<g fill="currentColor">
<path d="M167 187Q99 198 43 145Q117 141 167 187M157 189Q219 139 279 153Q220 192 157 189Z"/>
<path d="M189 184Q213 143 261 131Q241 166 189 184Z"/>
</g>
<g fill="none" stroke="#e4dfb0" stroke-width="1.6">
<path d="M55 149q67 22 92 36m33 0q59-28 84-30m-62 18 49-34"/>
<path d="m81 158 14-5m1 11 21-2m108 4-9-5m29-3-9 10m-12-13 1-9"/>
</g>
<g transform="rotate(-10 155 104)" stroke="currentColor" stroke-linejoin="round">
<path d="M89 138Q78 137 78 123Q77 116 82 111Q79 104 86 97Q82 90 92 86
 Q91 78 97 75Q97 66 107 63Q108 54 116 52Q118 44 127 43Q132 33 142 36
 Q150 29 158 34Q168 30 174 40Q186 40 188 50Q200 52 200 63Q208 64 210 74
 Q217 75 217 86Q225 89 221 97Q230 106 225 112Q232 123 222 129
 Q221 138 209 138Q201 145 190 142Q183 147 175 143L132 144Q121 149 114 144
 Q103 148 99 142Q94 144 89 138Z" fill="#fffdf2" stroke-width="4.3"/>
<path d="M85 115q4 21 33 17l91-4q13-2 15-11l-2 11-9 8-27 5-77 1-17-5q-11-4-7-22"
 fill="#edd7a8" stroke="none"/>
<path d="M124 107q29-4 55-2l2 39q-24 4-55 2Z" fill="currentColor" stroke-width="3"/>
<path d="M131 116v20m5-16 1 19m6-30 1 22m9-13v19m5-25 1 13m8-14v24m7-24v11"
 fill="none" stroke="#668772" stroke-width="1.8"/>
<g stroke-width="3.5" fill="none" stroke-linecap="round">
<path d="M119 82v5m62-6v5m-39 3q7 9 15-1"/>
<path d="M108 77l3-4m17-13 4 2m5-14-4 4m28-5-2 4m17 7 4 2m18 16-3-4M96 106l3-4
 m6 21 3 1m95-28 2 4m-14 20 4-2m-45-50-3 2" stroke="#cfae75" stroke-width="2.6"/>
</g>
<g fill="#f09878" stroke="none">
<ellipse cx="110" cy="94" rx="9" ry="4"/><ellipse cx="191" cy="92" rx="9" ry="4"/>
</g></g>
<g stroke="currentColor" fill="#fffdf2" stroke-width="2.2">
<ellipse cx="57" cy="50" rx="4.6" ry="10" transform="rotate(-39 57 50)"/>
<ellipse cx="35" cy="71" rx="4" ry="8.5" transform="rotate(-62 35 71)"/>
<ellipse cx="262" cy="65" rx="4" ry="9" transform="rotate(50 262 65)"/>
<path fill="none" stroke-linecap="round" stroke-width="3"
 d="M79 65l-8-19m-7 38L43 79M238 59l5-11M67 133q-5-8 0-14m14 22-2-6"/>
</g>
<path d="M118 31q-10-7-1-14t-1-14q14 6 4 16t-2 12M135 29q-5-5-1-10t0-10q9 4 3 11t-2 9"
 fill="currentColor"/>
</svg>
"""

_CHOPSTICKS = """
<svg class="chopsticks" viewBox="0 0 320 60" aria-hidden="true">
<g transform="rotate(-5 160 28)">
<rect x="93" y="4" width="31" height="53" rx="10" fill="#f4d899"\
 stroke="currentColor" stroke-width="2"/>
<path d="M99 10h17m-17 4h17m-17 32h17m-17 4h17" stroke="#b93524" stroke-width="2"/>
<path d="m19 18 278-5-1 9L19 23Zm0 12 278 2v9L19 35Z" fill="#b93524"/>
<path d="m19 18 185-3v8H19Zm0 12 185 1v8L19 35Z" fill="currentColor"/>
<path d="M210 15v7m4-7v7m4-7v7m-8 9v8m4-8v8m4-8v8M283 14v8m5-8v8m-5 10v9m5-9v9"
 stroke="#fff7db" stroke-width="2"/>
</g></svg>
"""

_RULE = """
<svg class="knots" viewBox="0 0 300 17" aria-hidden="true" fill="none" stroke="currentColor">
<path d="M2 7H112Q140 7 140 13T129 12Q129-5 150 9Q171 23 171 5Q171 0 165 5L135 12
 M2 10H119M298 10H188Q160 10 160 4T171 5M298 7H181" stroke-width="1.6"/>
<path d="M149 2l7 6-7 7-6-7Z" stroke="#b93524" fill="#b93524"/>
</svg>
"""


def _corner(side):
    return f"""<svg class="corner {side}" viewBox="0 0 115 82" aria-hidden="true">
<path d="M0 81V0H115M5 68V5H89" stroke="currentColor" stroke-width="1.6" fill="none"/>
<path d="M9 9H66Q37 12 13 38Q16 22 9 9" fill="currentColor"/>
<path d="M13 11Q20 16 49 12M14 13Q19 18 30 19M14 12Q22 22 17 30"
 fill="none" stroke="#fcf6e4" stroke-width="1.6"/>
<path d="M11 58Q16 28 54 20Q20 30 11 58M31 42Q50 21 66 25Q44 40 31 42" fill="#184a40"/>
<path d="M13 60Q34 37 70 24" stroke="#184a40" stroke-width="1.4" fill="none"/>
</svg>"""


def _icon(path):
    return f"""<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.1"
 stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{path}"/></svg>"""


def page(hold_ms: int) -> bytes:
    """Render the threshold as text. Input handling and canvas rendering belong to the host."""
    if type(hold_ms) is not int or not 1 <= hold_ms <= 999999:
        raise ValueError("STORYBOARD_HOLD")
    corners = "".join(_corner(side) for side in ("nw", "ne", "sw", "se"))
    levels = "".join(
        f'<button type="button" id="level{i}" aria-pressed="{str(i == 1).lower()}" '
        f'aria-label="第 {i} 关">{i:02}</button>' for i in range(1, 9)
    )
    counters = "".join(
        f'<div><dt>{label}</dt><dd id="{key}">0</dd></div>'
        for key, label in (
            ("jump", "起跳"), ("returned", "落地"), ("short", "短按"), ("long", "长按")
        )
    )
    mouse = _icon("M6 14v-1a10 10 0 0 1 20 0v6a10 10 0 0 1-20 0ZM6 14h20M16 3v11M11 8v3")
    leap = _icon("M4 24q10-37 24-6M21 16l7 3 1-8M4 29h8M2 17l1-2M8 7l2-1")
    cancel = _icon("M8 9h13a7 7 0 0 1 0 14H6M11 4 5 9l6 5")
    reset = _icon("M5 13a11 11 0 1 1 1 9M5 5v8h8")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>饭团弹走了</title><style>{_STYLE}</style></head>
<body><main>{corners}
<section class="intro">
{_PRINT}
<h1>饭团<span>弹</span>走了</h1>
{_RULE}
<div class="instructions">
<h2>起跳方法</h2>
<p class="move">{mouse}<span>按住鼠标左键或 <kbd>空格</kbd></span></p>
<p class="move">{leap}<span aria-live="polite" aria-atomic="true">\
<span id="jumpHint">松开起跳</span><span id="airHold" hidden>还在空中，继续按住</span>\
<span id="chargeWait" hidden>已落地，蓄满再松开</span>\
<span id="releaseNow" hidden>已落地，松开再跳</span>\
</span></p>
<p class="move">{cancel}<span>按 <kbd>Esc</kbd> 取消</span></p>
<p class="threshold">按住至少 <b>{hold_ms}</b> 毫秒算长按\
<span id="pressure" aria-live="polite" hidden></span></p>
</div>
</section>
<div class="frame"><div class="field">
<img id="sky" src="./art/21.png" alt="" draggable="false"/>
<canvas id="play" width="780" height="1030" tabindex="0"\
 aria-label="饭团弹走了，按住鼠标左键或空格，松开起跳，Esc 取消"></canvas>
</div></div>
<aside class="ledger">
<section aria-label="本局记录">
<div class="level-line"><span>第 <b id="level">1</b> 关</span>\
<span class="round">第 <b id="round">1</b> 回合</span></div>
<div class="status" role="status">
<span class="signal"><span id="ready" hidden></span></span>
<span id="phase">准备起跳</span>
<span class="signal"><span id="landed" hidden></span></span>
</div>
<dl>{counters}</dl>
</section>
<section aria-label="关卡选择">
<h2 class="legend">选择关卡 <small>已过 <b id="cleared">0</b> / 8</small></h2>
<div class="levels">{levels}</div>
</section>
<div class="actions">
<button type="button" id="restart">{reset}重新开始</button>
<button type="button" id="next" hidden>下一关</button>
</div>
{_CHOPSTICKS}
</aside>
</main></body></html>""".encode()
