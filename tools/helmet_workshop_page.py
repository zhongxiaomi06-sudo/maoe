"""Offline desktop workshop surround. The game keeps the whole 16:9 picking area."""

HTML = """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cookie 的冰箱贴小屋 · 薯条冰箱贴</title>
<style>
*{box-sizing:border-box}
:root{font:clamp(14px,min(1.24vw,2.2vh),25px)/1.45 system-ui,"PingFang SC",sans-serif;
color:#48362a;background:#ecead8;--sea:#24574d;--paper:#fffaf0;--orange:#b54428;--ink:#4f3526}
body{margin:0;overflow:hidden;user-select:none}
main{position:absolute;left:50%;top:50%;width:min(100vw,calc(100vh * 16 / 9));
aspect-ratio:16/9;transform:translate(-50%,-50%)}
#surface{display:block;width:100%!important;height:100%!important;touch-action:none;
cursor:pointer;border:0}
#surface:active{cursor:grabbing}
[hidden],#feedback:empty{display:none!important}
header,footer,#result,#feedback{position:fixed;pointer-events:none}
header{inset:1.55rem 1.8rem auto;display:flex;justify-content:space-between;align-items:flex-start}
.brand{position:relative;display:flex;align-items:center;gap:.68rem;
padding:.42rem 1.35rem .5rem .52rem;border-radius:1.2rem;background:var(--paper);
box-shadow:0 .13rem 0 #d5bd96,0 .48rem 1rem #61442421}
.brand b{display:block;font-size:1.08rem;font-weight:880;letter-spacing:.035em}
.brand small{font:800 .66rem/1.65 system-ui;letter-spacing:.2em;color:#af462d}
.badge{width:3.38rem;height:3.38rem;transform:rotate(-7deg)}
button{color:white;background:var(--sea);border:0;border-radius:2rem;cursor:pointer;
font:inherit;font-size:.92rem;font-weight:720;min-height:2.7rem;padding:.62rem 1.22rem;
pointer-events:auto;box-shadow:0 .2rem #143d35,0 .34rem .9rem #49322124;
display:inline-flex;align-items:center;justify-content:center;gap:.5rem}
button svg{width:1.05rem;height:1.05rem}
button:hover{background:#306e62}
button:active{transform:translateY(.14rem);box-shadow:0 .06rem #143d35}
button:focus-visible{outline:.22rem solid #a94427;outline-offset:.31rem}
footer{top:1.28rem;left:50%;transform:translateX(-50%);display:flex;flex-direction:column;
align-items:center;gap:.45rem;width:min(50vw,42rem)}
.prompt{display:flex;align-items:center;gap:.9rem;max-width:100%;
padding:.65rem 1.55rem .65rem .85rem;
border-radius:1.55rem;background:var(--paper);border:.13rem solid #74472d;
box-shadow:0 .18rem #cab085,0 .4rem 1.2rem #73503b1c}
.prompt svg{width:2rem;height:2rem;flex:none}
#guide{font-size:1.06rem;line-height:1.4;font-weight:710;letter-spacing:.03em;overflow-wrap:anywhere}
.help{display:flex;align-items:center;gap:.62rem;color:#59452f;font-weight:620;
padding:.22rem .92rem;border-radius:2rem;background:#fffaedeb;font-size:.78rem}
.help i{width:.23rem;height:.23rem;border-radius:50%;background:#b38552}
.help svg{width:.92rem;height:1.1rem}
#feedback{left:50%;transform:translateX(-50%);bottom:1.5rem;padding:.5rem 1.1rem;
background:#813c26;color:#fff7e4;font-size:.88rem;border-radius:1rem}
#result{top:48%;right:4.7%;transform:translateY(-50%) rotate(1.5deg);text-align:center;
width:17rem;padding:2rem 1rem 1.75rem;background:var(--paper);border-radius:1.1rem;
box-shadow:0 .23rem 0 #bda777,0 1.4rem 3rem #4a332533;outline:.11rem dashed #e0b88b;
outline-offset:-.45rem}
#result:before{content:"";position:absolute;top:-.59rem;left:30%;width:40%;height:1.42rem;
transform:rotate(-6deg);
background:repeating-linear-gradient(45deg,#e79962cf 0 .38rem,#ebb886d4 .39rem .77rem)}
#result .badge{width:6rem;height:6rem}
h1{font-size:1.4rem;color:var(--orange);margin:.55rem 0 .3rem}
#result p{margin:.42rem auto 1.25rem;font-size:.94rem}
body:has(#result:not([hidden])) footer{display:none}
body:has(#result:not([hidden])) #surface{cursor:default}
body:has(#surface[data-selected="1"]) .prompt{background:#fff2c2}
body:has(#surface[data-pending="1"]) .prompt svg{animation:rock 1.5s ease-in-out infinite}
@keyframes rock{0%,100%{transform:rotate(-14deg)}50%{transform:rotate(14deg)}}
@media(prefers-reduced-motion:reduce){.prompt svg{animation:none!important}}
@media(max-height:570px),(max-width:950px){:root{font-size:clamp(10px,2vh,14px)}
header{inset:.75rem 1rem auto}footer{top:.75rem}.help{display:none}}
@media(max-aspect-ratio:5/4){footer{top:5.6rem;width:90vw}}
</style></head><body>
<main id="viewport"><canvas id="surface" width="1280" height="720"
aria-label="小屋场景，点击门和工具，拖动物品"></canvas></main>
<header><div class="brand">@@BADGE@@<div><small>第一关　薯条冰箱贴</small>
<b>Cookie 的冰箱贴小屋</b></div></div>
<button type="button" id="restart"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none"
stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
<path d="M3 4v7h7M3 11a9 9 0 1 1 2 7"/></svg>重新开始</button></header>
<footer><div class="prompt">
<svg aria-hidden="true" viewBox="0 0 40 40"><path fill="#ffda77" stroke="#784326" stroke-width="2.2"
stroke-linejoin="round"
d="m20 3 5.8 10.6 11.8 2.3-8.5 8.6 1.8 11.7L20 30.7 9.1 36.2 11 24.5 2.4 16l11.8-2.3Z"/>
<path d="m15 21 3 3 7-8" stroke="#734329" stroke-width="3" fill="none" stroke-linecap="round"/>
</svg>
<div id="guide" aria-live="polite">正在打开小屋…</div></div>
<div class="help"><svg viewBox="0 0 18 22" aria-hidden="true" fill="none"
stroke="currentColor" stroke-width="1.9">
<rect x="2" y="1" width="14" height="20" rx="7"/><path d="M9 1v8M2 9h14"/></svg>
点击门或工具<i></i>拖动物品，或依次点选物品和目标<i></i>Esc 取消选择</div></footer>
<aside id="feedback" role="status"></aside>
<section id="result" hidden aria-labelledby="won">@@BADGE@@
<h1 id="won">薯条冰箱贴做好啦！</h1><p>Cookie 已经戴上了新作品。</p>
<button id="again" type="button">再做一次</button></section></body></html>""".replace(
    "@@BADGE@@", """<svg class="badge" aria-hidden="true" viewBox="0 0 80 80" fill="none">
<g stroke="#683b22" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.9">
<path fill="#f69d35" d="M22 48 10 17l9-4 12 32M39 42l3-35 10 1-4 38M53 43l8-29 9 4-6 29"/>
<path fill="#ffd466" d="M29 45 21 9l11-2 6 38M38 45l-3-28 10-2 4 30M47 45l6-34 9 2-6 32"/>
<path fill="#e9603d" d="M11 31q27 13 58 0l-7 40q-21 6-44 0Z"/>
<path stroke="#fff5d4" stroke-width="4.4" d="m19 39 4 27m38-27-4 27"/>
<path fill="#fff5db" d="M29 53q0-10 11-10t11 10q0 11-11 11T29 53Z"/>
<path d="M36 52v1m8-1v1m-7 4q3 3 6 0" stroke-width="2.1"/></g></svg>"""
).encode()


_PIG = """<svg class="badge feltIcon" viewBox="0 0 88 82" aria-hidden="true" fill="none">
<g stroke="#713f36" stroke-width="2.35" stroke-linejoin="round" stroke-linecap="round">
<path d="M17 34Q4 17 11 8Q31 9 36 25M54 23Q70 7 78 12Q81 27 71 35" fill="#ffb495"/>
<path d="M19 27Q11 9 28 22M67 26Q78 14 70 29" fill="#e87973" stroke="none"/>
<path d="M12 40Q16 15 44 16Q70 15 77 42Q83 69 47 71Q9 71 12 40Z" fill="#ffb4a4"/>
<path d="M18 39Q21 20 44 21Q64 19 70 39" stroke="#ffdfc2" stroke-dasharray="3 5"/>
<path d="M31 39v4m26-4v4" stroke-width="4"/>
<path d="M20 48l-1 2m6-2-1 2m41-2-1 2m6-2-1 2" stroke="#cf655f"/>
<ellipse cx="44" cy="51" rx="13" ry="9" fill="#ff998f"/>
<path d="M40 50v2m8-2v2M34 16Q30 6 44 12q12-11 14 2"/>
<path d="M34 16Q30 6 44 12q12-11 14 2" stroke="#ffccb2" stroke-width="4"/>
</g></svg>"""

def _finished_badges():
    """Show the worn pieces. Keep the drawing on the pattern and title cards separate."""
    stripes = "".join(
        f'<path d="M{x} {top}h5v{48-top}h-5Z" fill="{shade}"/>'
        f'<path d="M{x+1.3} {top+1}v{42-top}" stroke="#fff3ab" stroke-width="1"/>'
        for x, top, shade in zip(
            range(18, 71, 6), (13, 10, 15, 7, 11, 6, 14, 9, 12),
            ("#efaa35", "#ffca50", "#f0aa2c")*3, strict=True,
        )
    )
    potato = """<svg class="badge" aria-hidden="true" viewBox="0 0 88 82" fill="none">
<g stroke="#78402a" stroke-linecap="round" stroke-linejoin="round">
<path d="M14 34l48-4 12 4-4 27-51 6Z" fill="#923b28" stroke-width="2.5"/>
<g stroke-width="1.1">""" + stripes + """</g>
<path d="M14 34l49 5L62 75 18 70Z" fill="#ee6543" stroke-width="2.5"/>
<path d="M63 39l11-5-3 34-9 7Z" fill="#b83e27" stroke-width="2.5"/>
<path d="M28 37l1.2 33M50 39l-1 33M29 50l21 2" stroke="#fff4d5" stroke-width="6"
stroke-linecap="butt"/>
<path d="M18 38l42 4" stroke="#ffad76" stroke-width="1.8"/>
</g></svg>"""
    felt = """<svg class="badge feltIcon" viewBox="0 0 88 82" aria-hidden="true" fill="none">
<g stroke-linejoin="round" stroke-linecap="round">
<ellipse cx="44" cy="41" rx="32" ry="30" stroke="#864b42" stroke-width="18"/>
<ellipse cx="44" cy="41" rx="32" ry="30" stroke="#eb9d94" stroke-width="14"/>
<ellipse cx="44" cy="39" rx="32" ry="29" stroke="#ffc4b6" stroke-width="12"/>
<path d="M12 38Q15 9 44 10T76 38" stroke="#fff0d9" stroke-width="2.4" stroke-dasharray="2 5"/>
<path d="M17 51q4 9 13 12M58 63q9-3 13-12" stroke="#ed9f94"
 stroke-width="2" stroke-dasharray="1 4"/>
<ellipse cx="44" cy="45" rx="17" ry="10" stroke="#864b42" stroke-width="2.5" fill="#f39789"/>
<path d="M30 44Q33 36 45 37T59 44" stroke="#ffc9bc" stroke-width="2.3"/>
<path d="M38 44v3m12-3v3" stroke="#713d37" stroke-width="4.5"/>
</g></svg>"""
    return felt + potato


_DETAILS = """
<style>
body[data-chapter="1"] .feltIcon,body[data-chapter="2"] .badge:not(.feltIcon),
body[data-chapter="1"] .feltOnly,body[data-chapter="2"] .firstOnly{display:none}
#nextChapter{margin:0 auto .85rem;background:#9f4233;box-shadow:0 .2rem #773127}
#nextChapter:hover{background:#b85240}
body[data-chapter="1"] #again{font-size:.8rem;min-height:2.3rem;background:#fff4df;
color:#643c29;box-shadow:inset 0 0 0 .1rem #b88757}
#design,#needle{position:fixed;background:#fff8e8;border-radius:1rem}
#design{right:2.6%;width:17.7rem;top:49%;transform:translateY(-50%);padding:1.55rem;
text-align:center;box-shadow:0 .24rem #c89e6d,0 1.4rem 3rem #4a332530;
outline:.11rem dashed #cb916a;outline-offset:-.4rem}
#design svg{width:8rem;height:7.45rem}
#design p{margin:.42rem 0 1.2rem;font-size:.94rem}
#design h2{margin:.18rem 0 .48rem;font-size:1.22rem}
#design .swatch{color:#964033;font-weight:740;letter-spacing:.08em;font-size:.81rem}
.swatch:before{content:"";display:inline-block;vertical-align:middle;width:1em;height:1em;
margin-right:.5em;border-radius:50%;background:#faab9e;box-shadow:0 0 0 2px #aa6553}
#needle{left:2%;bottom:3%;padding:.7rem 1.2rem;pointer-events:none;box-shadow:0 .14rem #d5bd96;
display:flex;align-items:center;gap:.8rem;font-weight:700}
#needle span{display:inline-flex;gap:.24rem}
#needle i{display:block;width:.47rem;height:1.15rem;border-radius:1rem;transform:rotate(26deg);
background:#e5d5b9;box-shadow:inset 0 .12rem #50352827}
#needle i.on{background:#cf665d;box-shadow:inset .12rem .15rem #f18c7c}
body:has(#design:not([hidden])) #surface{cursor:default}
</style>"""


def page(options):
    if "felt" not in options:
        return HTML
    source = HTML.decode()
    source = source.replace("</head><body>", _DETAILS + '</head><body data-chapter="1">')
    source = source.replace(" · 薯条冰箱贴</title>", "</title>")
    source = source.replace('<svg class="badge"', _PIG + '<svg class="badge"')
    start = source.index(_PIG, source.index('<section id="result"'))
    end = source.index('<h1 id="won">', start)
    source = source[:start] + _finished_badges() + "\n" + source[end:]
    source = source.replace("<small>第一关　薯条冰箱贴</small>",
                            '<small class="firstOnly">第一关　薯条冰箱贴</small>'
                            '<small class="feltOnly">第二关　羊毛毡小猪</small>')
    source = source.replace('<h1 id="won">薯条冰箱贴做好啦！</h1>', """
<h1 id="won"><span class="firstOnly">薯条冰箱贴做好啦！</span>
<span class="feltOnly">小猪头饰做好啦！</span></h1>""")
    source = source.replace('<button id="again"',
                            '<button type="button" id="nextChapter" hidden>'
                            '下一关　羊毛毡小猪</button><button id="again"')
    source = source.replace("</body>", """
<div id="needle" hidden>塑形 <b id="stitches">0 / 8</b><span aria-hidden="true">"""
                            + "<i></i>"*8 + """</span></div>
<section id="design" role="dialog" aria-labelledby="pattern" hidden>""" + _PIG + """
<h2 id="pattern">小猪头饰图纸</h2>
<div class="swatch">粉色羊毛毡</div>
<p>把羊毛铺在垫上，用戳针轻戳八次，让小猪慢慢成形。</p>
<button type="button" id="confirmDesign" hidden>按这张图纸制作</button></section></body>""")
    return source.encode()
