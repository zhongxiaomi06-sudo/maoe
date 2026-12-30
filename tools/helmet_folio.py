"""An offline desktop folio. Only the empty centre belongs to the mounted scene."""

_STYLE = """
html,body{margin:0;width:100%;height:100%;overflow:hidden}
body{
  --leaf-height:calc(100vh - clamp(64px,8vh,88px));
  --foil:#e5c482;
  color:#f6ebce;
  font-family:"Songti SC","STSong","Noto Serif CJK SC","Source Han Serif SC","SimSun",serif;
  background-color:#102c28;
  background-image:
    radial-gradient(ellipse at 50% 50%,transparent 48%,#03161094 104%),
    radial-gradient(ellipse at 16% 29%,#7d784131,transparent 35%),
    radial-gradient(ellipse at 86% 67%,#4c755d47,transparent 36%),
    repeating-linear-gradient(103deg,#f0d08b04 0 1px,transparent 1px 4px),
    repeating-linear-gradient(-7deg,#03282033 0 1px,transparent 1px 5px),
    linear-gradient(100deg,#1d4036,#112a24 35%,#102921 67%,#214236);
}
main{
  position:relative;width:100%;height:100%;isolation:isolate;
  display:grid;grid-template-columns:minmax(0,1fr) max-content minmax(0,1fr);
  grid-template-rows:100%;place-items:center;
}
main::before{
  content:"";position:absolute;inset:15px;z-index:-1;pointer-events:none;
  border:1px solid #ebce8b72;outline:1px solid #d8ad5b39;outline-offset:5px;
  box-shadow:0 0 34px #06171270 inset;
}
main>svg,#story>svg,main>aside>svg{
  display:block;pointer-events:none;user-select:none;color:var(--foil);
}
main>svg{position:absolute;z-index:-1;height:auto;width:min(32vw,45vh);opacity:.92}
main>.bough{top:0}
main>.bank{bottom:0;width:min(32vw,39vh)}
main>.west{left:0}main>.east{right:0}
main>.binding{
  position:relative;isolation:isolate;
  box-shadow:0 0 0 1px #644625,0 0 0 4px #c3a468,0 0 0 6px #725531,
             0 0 0 7px #e7cc93,0 0 0 10px #13241c,0 0 0 11px #b99959,
             0 13px 32px 10px #04140fb8,0 0 75px 20px #c8a8631b;
}
main>.binding::before,main>.binding::after{
  content:"";position:absolute;inset:0 -6px;z-index:-1;pointer-events:none;
  background:linear-gradient(116deg,#fff1c595,transparent 20%,#58371363 44%,
                              #fff3c17d 71%,transparent 93%);
}
main>.binding::after{
  inset:-6px 0;
  background:repeating-linear-gradient(0deg,#49371b88 0 1px,#ffedc242 1px 2px);
}
#stage{
  position:relative;isolation:isolate;height:var(--leaf-height);
  width:calc(var(--leaf-height) * 768 / 1376);aspect-ratio:768 / 1376;
  overflow:hidden;touch-action:none;user-select:none;
  background:radial-gradient(ellipse,#f6eccb,#dac094);
}
#story,main>aside{width:min(74%,420px);text-align:center;text-shadow:0 2px 5px #05191391}
#title,#copy,#instruction,#finished{
  margin:0;font-weight:400;overflow-wrap:anywhere;line-break:strict;
}
#title{
  font-size:clamp(26px,3.5vh,36px);line-height:1.5;letter-spacing:.1em;
  color:#fae6b6;text-wrap:balance;
}
#story>.rule{width:65%;height:34px;margin:clamp(11px,2.2vh,24px) auto}
#copy{
  font-size:clamp(17px,1.95vh,21px);line-height:1.95;letter-spacing:.055em;
  text-align:justify;text-indent:2em;color:#f1e6ca;text-wrap:balance;
}
main>aside{position:relative;display:grid;justify-items:center}
main>aside>.crest{height:clamp(70px,10.5vh,110px);width:auto}
#count{
  font:normal clamp(33px,4.7vh,48px)/1.4 Georgia,"Songti SC",serif;
  letter-spacing:.085em;font-variant-numeric:tabular-nums;color:#ffdf9e;
}
#instruction{
  max-width:17em;margin:clamp(14px,2.4vh,26px) 0 clamp(24px,4.2vh,46px);
  font-size:clamp(18px,2.05vh,22px);line-height:1.85;letter-spacing:.06em;
  text-wrap:balance;
}
#restart{
  position:relative;appearance:none;border:1px solid #ccae6f;border-radius:0;
  padding:0 2.3em;min-height:3em;color:#f5dcab;background:#122f28;
  font:inherit;font-size:clamp(16px,1.9vh,20px);letter-spacing:.18em;
  text-indent:.18em;box-shadow:0 0 0 3px #122f28,0 0 0 4px #c6a25b70;cursor:pointer;
}
#restart::before,#restart::after{
  content:"";position:absolute;top:calc(50% - 3px);width:6px;height:6px;
  background:currentColor;clip-path:polygon(0 50%,50% 0,100% 50%,50% 100%);
}
#restart::before{left:14px}#restart::after{right:14px}
#restart:hover{background:#294c3d;color:#fff2cf}
#restart:active{background:#e5c482;color:#152a20}
#restart:focus-visible{outline:2px solid #fff4d7;outline-offset:7px}
#finished{
  position:absolute;top:calc(100% + 3.4vh);width:100%;
  font-size:clamp(18px,2.2vh,23px);line-height:1.6;letter-spacing:.12em;color:#ffde91;
}
"""

# Local pen strokes use no external sprites, generated IDs or font downloads.
_LEAF = """
<path fill="#254938" d="M0 0Q-1-12 13-16Q23-17 37-8Q26-7 18-1Q9 5 0 0Z"/>
<path d="M-5 4Q11-10 32-9M7-4L11-13M14-7L20-14M10-5L17-3M19-8L25-7"/>
"""
_ACORN = """
<path d="M-2 4Q4-4-3-13L-1-14Q6-8 1 4"/>
<path fill="#473a22" d="M-12 10Q-13 26-1 34L0 37L2 34Q15 24 12 10Z"/>
<path fill="#78532e" d="M-14 13C-16-4 14-4 14 13Q0 8-14 13Z"/>
<path d="M-11 7L-7 11M-7 3L0 10M-1 2L6 10M6 3L12 10M-11 10L-4 3M-4 10L4 2
         M3 10L10 5M-9 16Q-8 26-2 30M-6 15L-5 20M10 15Q11 23 5 28"/>
"""


def _place(shape, x, y, angle, size):
    return f'<g transform="translate({x} {y}) rotate({angle}) scale({size})">{shape}</g>'


def _lights(points):
    return "".join(
        f'<g transform="translate({x} {y})" fill="#ffdf91" stroke="none">'
        f'<circle r="{r*5}" opacity=".035"/><circle r="{r*2}" opacity=".12"/>'
        f'<circle r="{r}"/></g>' for x, y, r in points
    )


def _drawing(box, kind, strokes):
    return (f'<svg class="{kind}" viewBox="{box}" aria-hidden="true" focusable="false" '
            'fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">'
            + strokes + "</svg>")


def _corner(east, top):
    side = "east" if east else "west"
    mirror = ' transform="translate(360 0) scale(-1 1)"' if east else ""
    if top:
        art = """
        <path d="M-6 222Q20 51 166 34C231 25 267 39 355 5M-9 181Q31 49 126 23
                 M17 132Q45 35 145 29M42 93Q22 83 37 40Q43 20 67 12
                 M77 65Q110 41 153 58Q193 74 229 51M92 58Q84 75 97 92
                 M159 36Q184 42 198 31M261 28Q302 36 315 51"/>
        <path d="M44 39Q45 54 55 60T67 52Q67 44 60 47T61 53M119 53Q152 83 144 101
                 M32 106Q22 125 49 152M22 136Q26 178 8 193"/>
        """
        leaves = [(35, 61, -42, .9), (40, 94, -85, 1.2), (28, 116, 78, .84),
                  (49, 151, 51, .8), (88, 60, 32, .9), (109, 47, -34, 1.1),
                  (158, 58, 42, .82), (194, 64, 17, .84), (238, 31, -15, 1.04),
                  (274, 31, 50, .74), (315, 51, 25, .68)]
        art += _place(_ACORN, 98, 101, -19 if east else 9, 1.04)
        art += _place(_ACORN, 143, 107, 17, .78) if east else _place(_LEAF, 146, 98, 77, .76)
        lights = [(170, 128, 1.7), (267, 69, 1.1), (318, 99, 2), (65, 195, 1.3),
                  (197, 98, .8), (86, 163, 2), (221, 36, 1.5)]
    else:
        art = """
        <path fill="#0b241d" stroke="none" d="M0 23Q18 102 37 112L52 68Q48 171 136 176
                 Q93 155 96 110Q131 173 191 183Q168 165 162 143Q208 206 360 201V240H0Z"/>
        <path d="M0 54Q42 194 217 199Q295 201 360 235M0 72Q49 223 230 227
                 M37 140Q65 71 40 33Q48 71 35 103Q27 126 51 159
                 M74 156Q108 143 95 106M105 172Q134 147 170 160Q205 169 229 141
                 M132 184Q176 194 181 222M226 201Q250 203 277 174"/>
        <path d="M130 160Q127 134 115 124Q103 117 108 129Q112 133 113 127
                 M184 196Q197 173 233 179M260 205Q291 209 303 194"/>
        """
        leaves = [(36, 114, -62, .8), (52, 119, -54, 1.2), (46, 147, -17, .9),
                  (54, 164, 69, 1.1), (96, 117, -92, .92), (115, 179, 89, .9),
                  (139, 156, -26, .85), (186, 162, -10, .92), (218, 153, -43, .7),
                  (254, 197, -25, .92), (302, 194, 21, .82)]
        lights = [(68, 48, 1.5), (129, 91, 2.2), (193, 130, 1.2), (237, 104, 1.9),
                  (322, 162, 1.1), (101, 76, .9), (180, 117, .9)]
    art += "".join(_place(_LEAF, *args) for args in leaves)
    art += _lights(lights)
    return _drawing("0 0 360 240", ("bough " if top else "bank ") + side,
                    f"<g{mirror}>{art}</g>")


_RULE = _drawing("0 0 240 32", "rule", """
<path d="M2 16H92M148 16H238M66 20L87 20L112 16L87 12L66 12M174 20L153 20L128 16
         L153 12L174 12M120 1Q121 15 130 16Q121 17 120 31Q119 17 110 16Q119 15 120 1Z"/>
<circle cx="120" cy="16" r="2" fill="currentColor"/>
""")
_CREST = _drawing("0 0 172 96", "crest", """
<path d="M44 51A42 42 0 0 1 128 51M51 51A35 35 0 0 1 121 51" stroke-dasharray="1 4"/>
<path d="M13 51Q42 88 99 85M159 51Q130 88 73 85M86 2V15M79 8H93"/>
""" + _place(_ACORN, 86, 36, -12, 1.12) + "".join(
    f'<g transform="{transform}">' + _place(_LEAF, 42, 74, -116, .82)
    + _place(_LEAF, 58, 78, -137, .76) + _place(_LEAF, 64, 82, 176, .7)
    + "</g>" for transform in ("translate(0 0)", "translate(172 0) scale(-1 1)")
) + _lights([(25, 34, 1.5), (147, 34, 1.5), (86, 8, 2)]))


def page():
    """Return a deterministic passive shell. The integrator supplies text and the scene."""
    margins = "".join(_corner(east, top) for top in (True, False) for east in (False, True))
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title></title><style>{_STYLE}</style></head>
<body><main>{margins}
<section id="story" aria-labelledby="title">
<h1 id="title"></h1>{_RULE}<p id="copy"></p>
</section>
<div class="binding"><div id="stage"></div></div>
<aside aria-labelledby="instruction">
{_CREST}<output id="count"></output><p id="instruction"></p>
<button type="button" id="restart">重新开始</button>
<p id="finished" role="status" hidden></p>
</aside>
</main></body></html>""".encode()
