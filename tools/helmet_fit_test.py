"""Offline control and fitted desktop packages, using only synthetic inputs."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402

FIT = {
    "shell": "#root", "stage": ".stage", "panel": "#panel", "grid": ".grid",
    "cell": ".cell", "caption": ".caption", "toolbar": "#bar",
    "buttons": ["#clear", "#undo"], "columns": 3, "rows": 3, "labels": 9, "reserve": 180,
}
LINK = b'<link rel="stylesheet" href="./maoe-fit.css">'
HTML = (
    b'<!doctype html><html><head><meta charset="utf-8"><style>'
    b'body{margin:0}.stage{padding:280px 0}#panel{width:480px;margin:auto}'
    b'h1{height:180px;margin:0;font:20px/36px sans-serif}'
    b'.grid{display:grid;grid-template-columns:repeat(3,1fr)}'
    b'.cell{aspect-ratio:1;border:0;padding:0}'
    b'.caption{display:block;font-size:10px;white-space:nowrap}'
    b'#bar{position:fixed;top:12px;right:12px;display:flex;gap:8px}'
    b'</style></head><body><main id="root"><section class="stage">'
    b'<article id="panel"><h1>Sample</h1><div class="grid">'
    + b''.join(
        f'<button class="cell"><span class="caption">Item {i}</span></button>'.encode()
        for i in range(1, 10)
    )
    + b'</div></article></section></main><nav id="bar">'
    b'<button id="clear">1</button><button id="undo">0</button></nav>'
    b'<script src="a.js"></script></body></html>'
)
JS = (
    b"const target=document.querySelector('#clear');"
    b"target.onclick=e=>{if(e.isTrusted)target.textContent='2'};"
)


def plans():
    return [
        dict(
            width=width, height=height, gridLayout=True,
            readability=[
                ["#root", 1, "frame"], [".stage", 1, "frame"], ["#panel", 1, "frame"],
                [".grid", 1, "frame"], ["#bar", 1, "frame"], [".cell", 9, "hit"],
                [".caption", 9, "copy"], ["#clear", 1, "hit"], ["#undo", 1, "hit"],
            ],
            steps=[
                dict(action="click", selector="#clear"),
                dict(
                    action="assert", selector="#clear", textTransition=True, textSha256=h.sha(b"2")
                ),
            ],
        )
        for width, height in ((1366, 768), (1920, 1080))
    ]


class Fit(unittest.TestCase):
    def test_overlay_cross_cell_copy_and_label_ownership(self):
        plan = {**plans()[0], "steps": []}
        css = (
            b"<style>.stage{padding:0}.cell{height:92px}.caption{font-size:15px}"
            b".cell:first-child .caption{position:relative;left:168px}"
            b"#bar{top:378px;left:0;width:100%;height:76px;background:white}</style>"
        )
        files = {"index.html": HTML.replace(b"</head>", css + b"</head>"), "a.js": JS}
        view, _ = h.browser.observe_desktop(files, plan, evidence=True)
        self.assertGreater(view["readability"][5]["blocked"], 0)
        self.assertGreater(view["readability"][6]["truncated"], 0)
        duplicate = HTML.replace(b"Item 1</span></button><button class=\"cell\">",
                                 b"Item 1</span>")
        duplicate = duplicate.replace(
            b"Item 2</span>", b"Item 2</span></button><button class=cell>"
        )
        self.assertNotEqual(HTML, duplicate)
        with self.assertRaisesRegex(ValueError, "^READABILITY_COUNT$"):
            h.browser.observe_desktop({"index.html": duplicate, "a.js": JS}, plan, evidence=True)

    def test_fewer_implicit_transitions_cannot_pass_on_aggregate_success(self):
        old = dict(ok=True, actions=2, transitions=2, steps=[{"transition": True}]*2)
        new = dict(old, transitions=1, steps=[{"transition": False}, {"transition": True}])
        summary = h.observation_report({}, [old, new], None, [old, old])
        self.assertEqual((summary["status"], summary["code"]), ("blocked", "INPUT_CHANGED"))

    def test_invalid_fit_declarations_are_rejected_before_observation(self):
        req = dict(source="v", plans=plans(), previous="a" * 64, issues=["LAYOUT"])
        h.validate(dict(req, fit=FIT))
        for invalid in [
            {}, {**FIT, "stage": ".box *"}, {**FIT, "columns": True},
            {**FIT, "rows": 0}, {**FIT, "reserve": -1},
            {**FIT, "buttons": ["#clear", "#clear"]}, {**FIT, "css": "display:none"},
        ]:
            with self.subTest(fit=invalid), self.assertRaises(ValueError):
                h.validate(dict(req, fit=invalid))
        coordinates, incomplete = plans(), plans()
        coordinates[1]["steps"][0] = dict(action="click", x=20, y=20)
        incomplete[0]["readability"].pop()
        for changed in (coordinates, incomplete, plans()[:1]):
            with self.assertRaises(ValueError):
                h.validate(dict(req, fit=FIT, plans=changed))

    def test_fit_allows_only_guarded_keyboard_activation_as_click_alternative(self):
        req = dict(source="v", plans=plans(), previous="a" * 64, issues=["LAYOUT"], fit=FIT)
        for p in req["plans"]:
            p["subdirectory"] = True
            p["steps"][:1] = [dict(action="key", key=k, focus="#clear") for k in ("Tab", "Enter")]
        h.validate(req)
        for changed in (
            [dict(action="key", key="Tab", focus="#clear")],
            [dict(action="key", key=k) for k in ("Tab", "Enter")],
        ):
            first, second = req["plans"]
            bad = dict(first, steps=changed + first["steps"][2:])
            with self.assertRaisesRegex(ValueError, "^FIT$"):
                h.validate(dict(req, plans=[bad, second]))

    def test_matched_control_and_adaptation_use_only_four_real_viewports(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Path(temp).resolve()
            folder = store / "helmet" / "incoming" / "v"
            for directory in (folder.parent.parent, folder.parent, folder):
                directory.mkdir(mode=0o700)
            h.save(folder / "index.html", HTML)
            h.save(folder / "a.js", JS)

            def bind(_online):
                return dict(binding="a" * 64, patches=[])

            def run(request):
                return h.handoff(store, "example", "d" * 40, request, bind, lambda: None)

            def pair(request):
                preview = run(request)
                self.assertEqual(preview["status"], "preview")
                self.assertFalse(preview["executed"])
                seal = preview["seal"]
                result = run(dict(request, confirm=seal))
                self.assertEqual(result["seal"], seal)
                self.assertFalse(result["accepted"])
                self.assertEqual((result["orders"], result["modelCalls"]), (0, 0))
                self.assertEqual(len(result["views"]), 2)
                for view in result["views"]:
                    self.assertTrue(view["ok"])
                    self.assertEqual((view["actions"], view["textTransitions"]), (1, 1))
                    self.assertEqual(len(view["readability"]), 9)
                audit = h.audit(store, "example", seal)
                self.assertTrue(audit["verified"])
                self.assertFalse(audit["accepted"])
                self.assertEqual(audit["views"], result["views"])
                path = store / "helmet" / "runs" / seal / "game.zip"
                return result, h.archive.verify_package(path.read_bytes())

            base = dict(source="v", plans=plans())
            control, original = pair(base)
            self.assertEqual(control["scope"], "baseline")
            self.assertEqual((control["status"], control["code"]), ("blocked", "READABILITY"))
            self.assertEqual(original, {"index.html": HTML, "a.js": JS})
            for view in control["views"]:
                self.assertTrue(any(row["clipped"] for row in view["readability"]))
                self.assertEqual(view["readability"][6]["small"], 9)

            request = dict(base, fit=FIT, previous=control["seal"], issues=["LAYOUT"])
            changed = plans()
            changed[0]["steps"][1]["textSha256"] = h.sha(b"3")
            with self.assertRaises(ValueError):
                run(dict(request, plans=changed))
            fitted, files = pair(request)
            self.assertEqual((fitted["scope"], fitted["status"]), ("adaptation", "observed"))
            self.assertNotEqual(fitted["seal"], control["seal"])
            for view in fitted["views"]:
                for row in view["readability"]:
                    self.assertTrue(all(n == 0 for key, n in row.items() if key != "count"))
            self.assertEqual(set(files), set(original) | {"maoe-fit.css"})
            self.assertTrue(files["maoe-fit.css"])
            self.assertEqual(files["a.js"], JS)
            self.assertEqual(files["index.html"].count(LINK), 1)
            self.assertEqual(files["index.html"].replace(LINK, b""), HTML)
            self.assertEqual(base["plans"], plans())
            self.assertEqual(h.inputs(store, "v"), original)

            # Drift in the source inventory must invalidate even a new preview.
            h.save(folder / "extra.js", b"void 0;")
            with self.assertRaises(ValueError):
                run(request)


if __name__ == "__main__":
    unittest.main()
