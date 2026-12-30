"""Synthetic paint declarations, immutable matched control and offline rendering."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_paint as paint  # noqa: E402

ZONES = {"outer": "body", "inner": "#panel"}
STOPS = [[0, "#00000000"], [100, "#56432132"]]
DATA = {
    "outer": {"layers": [["linear", 140, STOPS]]},
    "inner": {"layers": [["radial", 5, 50, STOPS]], "inset": [24, "#87654323"]},
}
HTML = (
    '<html><head></head><body><main id="panel"><button id="go">1</button></main>'
    '<script src="a.js"></script></body></html>'
)
JS = b"const b=document.querySelector('#go');b.onclick=()=>b.textContent='2'"


def declaration(data=DATA):
    return "function paint(){return " + json.dumps(data) + ";}module.exports={paint};"


class Paint(unittest.TestCase):
    def test_projected_bytes_are_just_style_and_html_link(self):
        orig = {"index.html": HTML.encode(), "a.js": JS}
        patch = {"files": {"game.js": declaration()}}
        out = h.combine(orig, [patch], {"paint": ZONES})
        self.assertEqual(out["a.js"], JS)
        self.assertEqual(set(out) - set(orig), {"maoe-paint.css"})
        self.assertEqual(
            out["index.html"].replace(b'<link rel="stylesheet" href="./maoe-paint.css">', b""),
            orig["index.html"],
        )
        self.assertIn(b"linear-gradient(140deg", out[paint.FILE])
        self.assertIn(b"radial-gradient(ellipse at 5% 50%", out[paint.FILE])
        self.assertNotIn(b"module", out[paint.FILE])
        self.assertEqual(h.archive.verify_package(h.archive.package(out)), out)

    def test_rejects_arbitrary_programs_selectors_and_ambiguous_targets(self):
        raw = declaration()
        for invalid in [
            raw + " alert(0)",
            "void 0;" + raw,
            raw.replace("return ", "return\n"),
            raw.replace('"inner":', '"inner":{}, "inner":'),
            raw.replace("140", "100+40"),
            raw.replace("paint()", "paint(x)"),
            raw.replace('"outer"', '"__proto__"'),
            raw.replace("linear", r"\u006cinear"),
        ]:
            with self.assertRaisesRegex(ValueError, "^PAINT$"):
                paint.sheet(invalid, ZONES)
        for target in ["canvas", "*", "#panel button", "#panel,*", "body", "#missing", "#go"]:
            with self.assertRaisesRegex(ValueError, "^PAINT$"):
                paint.link(HTML, {"outer": "body", "inner": target})
        for page in [
            HTML.replace("<main", '<div id="panel"></div><main'),
            HTML.replace("</head>", ""),
            HTML.replace("</head>", "</head></head>"),
        ]:
            with self.assertRaisesRegex(ValueError, "^PAINT$"):
                paint.link(page, ZONES)

    def test_restricts_layers_alpha_and_css(self):
        for desc in [
            {"layers": []},
            {"layers": [["linear", 0, STOPS]] * 5},
            {"layers": [["linear", 1000, STOPS]]},
            {"layers": [["radial", 0, True, STOPS]]},
            {"layers": [["linear", 0, STOPS[::-1]]]},
            {"layers": [["linear", 0, [[0, "#000000ff"], STOPS[1]]]]},
            {"layers": [["linear", 0, [[0, "url(x)"], STOPS[1]]]]},
            {**DATA["inner"], "inset": [-2, "#00000033"]},
            {**DATA["inner"], "pointer-events": "none"},
        ]:
            with self.assertRaisesRegex(ValueError, "^PAINT$"):
                paint.sheet(declaration({**DATA, "inner": desc}), ZONES)

    def test_same_inputs_bound_to_two_real_desktop_sizes(self):
        self._pair(False)

    def test_layout_drift_blocks_a_pair_even_when_both_clicks_succeed(self):
        self._pair(True)

    def _pair(self, drift):
        with tempfile.TemporaryDirectory() as temp:
            store = Path(temp).resolve()
            folder = store / "helmet" / "incoming" / "v"
            for d in (folder.parent.parent, folder.parent, folder):
                d.mkdir(mode=0o700)
            h.save(folder / "index.html", HTML.encode())
            script = JS
            if drift:
                script += b";if(document.styleSheets.length)document.body.style.margin='53px'"
            h.save(folder / "a.js", script)
            plans = [
                dict(
                    width=w,
                    height=y,
                    geometry={"body": 1, "#panel": 1, "#go": 1},
                    steps=[
                        dict(action="click", selector="#go"),
                        dict(
                            action="assert",
                            selector="#go",
                            textTransition=True,
                            textSha256=h.sha(b"2"),
                        ),
                    ],
                )
                for w, y in [(1366, 768), (1920, 1080)]
            ]
            base = dict(source="v", plans=plans)
            version = "d" * 40
            binding = "a" * 64
            order = "b" * 64

            def run(req, observe=None):
                def bind(_):
                    patch = dict(frame="c" * 64, files={"game.js": declaration()})
                    return dict(binding=binding, patches=[patch] if req.get("orders") else [])

                return h.handoff(store, "example", version, req, bind, lambda: None, observe)

            seal = run(base)["seal"]
            old = run(dict(base, confirm=seal))
            self.assertEqual(old["status"], "observed", old["views"])
            req = dict(base, previous=seal, issues=["ART"], orders=[order], paint=ZONES)
            for bad in [
                dict(issues=["INPUT"]),
                dict(orders=[]),
                dict(orders=[order, "f" * 64]),
                dict(hooks={"hook": "#panel"}),
                dict(plans=plans[:1]),
                dict(plans=plans[::-1]),
                dict(relative=True),
            ]:
                with self.assertRaises(ValueError):
                    run({**req, **bad})
            result = run(dict(req, confirm=run(req)["seal"]))
            if drift:
                self.assertTrue(all(v["ok"] for v in result["views"]))
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["code"], "LAYOUT_CHANGED")
                self.assertFalse(result["geometryMatch"])
                self.assertFalse(h.audit(store, "example", result["seal"])["accepted"])
                return
            self.assertEqual(result["status"], "observed", result["views"])
            self.assertTrue(result["geometryMatch"])
            self.assertNotEqual(result["sha256"], old["sha256"])
            for left, right in zip(old["views"], result["views"]):
                self.assertNotEqual(left["sha256"][0], right["sha256"][0])
                self.assertEqual(left["geometrySha256"], right["geometrySha256"])
            self.assertFalse(result["accepted"])
            self.assertTrue(h.audit(store, "example", result["seal"])["verified"])
            self.assertEqual((folder / "index.html").read_bytes(), HTML.encode())
            self.assertEqual((folder / "a.js").read_bytes(), JS)
            # Even a rehashed result claiming equal geometry must match its original control.
            p = store / "helmet" / "runs" / result["seal"]
            row = json.loads((p / "report.json").read_bytes())
            row["views"][0]["geometrySha256"] = "0" * 64
            (p / "report.json").write_bytes(h.canonical(row))
            (p / "receipt.sha256").write_bytes(h.sha(h.canonical(row)).encode())
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.audit(store, "example", result["seal"])


if __name__ == "__main__":
    unittest.main()
