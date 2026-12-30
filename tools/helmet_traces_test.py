"""Offline evidence for normalized, transient SVG lines on a synthetic button grid."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet_accents_test import ACCENTS, FIT, page, plans  # noqa: E402

ROLES = dict(ACCENTS, trace="#strokes")
OPTIONS = dict(FIT, accents=ROLES)
DRAW = b"""
target.addEventListener('click', event=>{
    if(!event.isTrusted)return;
    const grid=document.querySelector('.grid');
    const make=tag=>document.createElementNS('http://www.w3.org/2000/svg',tag);
    const svg=make('svg');
    svg.id='strokes';
    svg.setAttribute('viewBox','0 0 100 100');
    svg.setAttribute('preserveAspectRatio','none');
    Object.assign(svg.style,{position:'absolute',pointerEvents:'none',
        top:grid.offsetTop+'px',left:grid.offsetLeft+'px',
        width:grid.offsetWidth+'px',height:grid.offsetHeight+'px'});
    for(const [x1,y1,x2,y2] of [[16.667,50,83.333,50],[50,16.667,50,83.333]]){
        const line=make('line');
        for(const [k,v] of Object.entries({x1,y1,x2,y2,stroke:'#894833','stroke-width':2}))
            line.setAttribute(k,String(v));
        svg.append(line);
    }
    grid.after(svg);
    const style=getComputedStyle(svg);
    const painted=style.mixBlendMode==='multiply' && style.maskImage!=='none';
    document.body.classList.add('exporting');
    const original=style.mixBlendMode==='normal' && style.maskImage==='none';
    document.body.classList.remove('exporting');
    if(!painted || !original)throw Error('TRACE_STYLE');
    document.querySelector('#undo').addEventListener('click',()=>svg.remove(),{once:true});
});
"""


def adapted(draw=DRAW):
    files = page()
    html = files["index.html"].decode().replace("</style>", "#panel{position:relative}</style>")
    files["index.html"] = h.fit.attach(html, OPTIONS).encode()
    files[h.fit.FILE] = h.fit.sheet(OPTIONS)
    files["a.js"] += draw
    return files


class Traces(unittest.TestCase):
    def test_only_a_distinct_id_is_allowed(self):
        req = dict(source="v", plans=plans(), previous="a" * 64, issues=["LAYOUT"])
        h.validate(dict(req, fit=OPTIONS))
        for trace in (None, [], ".strokes", "svg", "#toast", "#panel", "#undo",
                      "#x line", "#x:hover", "#y,body", "#x{display:none}"):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                h.validate(dict(req, fit=dict(FIT, accents=dict(ROLES, trace=trace))))
        html = page()["index.html"].decode().replace(
            "</article>", '<svg id="strokes"></svg></article>'
        )
        with self.assertRaisesRegex(ValueError, "^FIT$"):
            h.fit.attach(html, OPTIONS)

    def test_dual_viewport_delayed_double_trace_and_receipt_binding(self):
        views = []
        for plan in plans():
            view, _ = h.browser.observe_desktop(adapted(), plan, evidence=True, accents=ROLES)
            self.assertTrue(view["ok"])
            self.assertEqual(view["textTransitions"], 1)
            rows, totals = view["accentFrames"], view["accents"]
            self.assertEqual([row["traces"] for row in rows], [0, 2, 2])
            self.assertEqual(totals["traces"], 4)
            h.check_view(view, plan, accents=ROLES)
            views.append(view)
            for bad in (
                dict(view, accentFrames=rows[:-1]), dict(view, accents=dict(totals, traces=2)),
            ):
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(bad, plan, accents=ROLES)
            for counts in ([1, 2, 2], [0, 17, 2], [0, True, 2], [0, None, 2]):
                samples = [dict(row, traces=n) for row, n in zip(rows, counts, strict=True)]
                if counts[1] is None:
                    del samples[1]["traces"]
                summary = dict(totals, traces=sum(n or 0 for n in counts))
                with self.subTest(counts=counts), self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(dict(view, accentFrames=samples, accents=summary), plan, ROLES)
        self.assertEqual(h.observation_report({}, views, None)["status"], "observed")
        missing = dict(views[0], accents=dict(views[0]["accents"], traces=0))
        self.assertEqual(h.observation_report({}, [missing, views[1]], None)["code"], "ACCENTS")

    def test_transparent_strokes_do_not_count_as_visible(self):
        draw = DRAW.replace(b"#894833", b"transparent")
        view, _ = h.browser.observe_desktop(adapted(draw), plans()[0], evidence=True, accents=ROLES)
        self.assertEqual(view["accents"]["traces"], 0)
        self.assertEqual(h.observation_report({}, [view, view], None)["code"], "ACCENTS")

    def test_wrong_container_or_non_line_child_is_out_of_scope(self):
        marker = b"if(!painted || !original)throw Error('TRACE_STYLE');"
        for statement in (b"grid.append(svg);", b"svg.append(make('path'));",
                          b"svg.style.top='-1000px';"):
            draw = DRAW.replace(marker, statement)
            with self.subTest(case=statement), self.assertRaisesRegex(ValueError, "^ACCENT_SCOPE$"):
                h.browser.observe_desktop(adapted(draw), plans()[0], evidence=True, accents=ROLES)

    def test_focus_trace_requires_explicit_true_and_a_bound_trace(self):
        req = dict(source="v", plans=plans(), previous="a" * 64, issues=["LAYOUT"])
        h.validate(dict(req, fit=dict(OPTIONS, focusTrace=True)))
        for value in (False, None, 1, "true", {}, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                h.validate(dict(req, fit=dict(OPTIONS, focusTrace=value)))
        for base in (FIT, dict(FIT, accents=ACCENTS)):
            with self.assertRaises(ValueError):
                h.validate(dict(req, fit=dict(base, focusTrace=True)))

    def test_keyboard_focus_lifts_only_the_screen_trace_over_the_opaque_tile(self):
        from io import BytesIO

        from PIL import Image

        # Balance the 76px bottom reserve so the middle tile lands at viewport center.
        css = (
            b"h1{height:76px}.cell{background:white}.cell:focus{z-index:5}"
            b".caption{transform:translateY(22px);pointer-events:none}#strokes{z-index:4}"
        )
        files = adapted()
        files["index.html"] = files["index.html"].replace(b"</style>", css + b"</style>")
        files["a.js"] += b"""
        document.addEventListener('keydown',event=>{
            if(!event.isTrusted || event.key!=='ArrowDown')return;
            const tile=document.querySelectorAll('.cell')[4];
            const layer=getComputedStyle(document.querySelector('#strokes'));
            if(layer.zIndex!=='4')throw Error('NO_FOCUS');
            tile.focus();
            const box=tile.getBoundingClientRect(), x=innerWidth/2, y=innerHeight/2;
            const focused=()=>document.activeElement===tile && tile.matches(':focus-visible') &&
                getComputedStyle(tile).zIndex==='5' && document.elementFromPoint(x,y)===tile;
            if(Math.abs(box.left+box.width/2-x)>1 || Math.abs(box.top+box.height/2-y)>1 ||
               !focused())throw Error('FOCUS');
            const level=layer.zIndex;
            document.body.classList.add('exporting');
            if(layer.zIndex!=='4' || !focused())throw Error('EXPORT');
            document.body.classList.remove('exporting');
            if(layer.zIndex!==level || !focused())throw Error('RESTORE');
            target.textContent=level;
        });
        """
        pixels = []
        for options, level in ((OPTIONS, b"4"), (dict(OPTIONS, focusTrace=True), b"6")):
            plan = plans()[0]
            plan["steps"].extend([
                dict(action="key", key="ArrowDown"),
                dict(action="assert", selector="#clear", textTransition=True,
                     textSha256=h.sha(level)),
            ])
            files[h.fit.FILE] = h.fit.sheet(options)
            view, frames = h.browser.observe_desktop(files, plan, evidence=True, accents=ROLES)
            self.assertTrue(view["ok"], view.get("code"))
            self.assertEqual(view["accentFrames"][-1]["traces"], 2)
            with Image.open(BytesIO(frames[-1])) as image:
                pixels.append(image.getpixel((plan["width"] // 2, plan["height"] // 2))[:3])
        self.assertEqual(pixels[0], (255, 255, 255))
        self.assertLess(max(pixels[1]), 235)


if __name__ == "__main__":
    unittest.main()
