"""Synthetic first-frame and post-click evidence for optional grid accents."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet_fit_test import FIT, HTML, JS, LINK, plans  # noqa: E402

ACCENTS = {"mark": ".stamp", "notice": "#toast", "exporting": ".exporting"}
OPTIONS = {**FIT, "accents": ACCENTS}


def page():
    # The original tiles are 160 x 120. Only the first stamp is visible.
    # The notice appears after the click, covering parts of both controls.
    css = (
        b".cell{position:relative;aspect-ratio:auto;height:120px}"
        b".stamp{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);"
        b"width:64%;height:64%;border-radius:50%;background:#28458855;pointer-events:none}"
        b".cell:not(:first-child) .stamp{opacity:0}"
        b"#bar{width:340px;height:52px;align-items:center;justify-content:center}"
        b"#bar button{width:92px;height:32px}"
        b"#toast{position:absolute;top:8px;left:50%;transform:translateX(-50%);"
        b"width:150px;height:21px;line-height:21px;text-align:center;"
        b"opacity:0;background:white;pointer-events:none}"
    )
    html = HTML.replace(b"</style>", css + b"</style>").replace(
        b"</span></button>", b'</span><span class="stamp"></span></button>'
    ).replace(b"</nav>", b'<span id="toast">Done</span></nav>')
    script = JS + (
        b"target.addEventListener('click', e=>{"
        b"if(e.isTrusted)document.querySelector('#toast').style.opacity='1'});"
    )
    return {"index.html": html, "a.js": script}


class Accents(unittest.TestCase):
    def test_totals_must_match_each_frame_and_have_visible_samples(self):
        absent = dict(marks=0, oval=0, notices=0, overlap=0, clipped=0)
        visible = dict(absent, marks=2, notices=1)
        for invalid in (
            dict(visible, notices=True), dict(visible, oval=3), dict(visible, marks=10),
            dict(absent, clipped=1), dict(absent, overlap=1), dict(visible, other=0),
        ):
            with self.subTest(row=invalid):
                self.assertIsNone(h.browser.accent_summary([invalid], 9))
        for sample in (
            absent, dict(absent, marks=1), dict(absent, notices=1), dict(visible, overlap=1),
            dict(visible, clipped=1), dict(visible, oval=1),
        ):
            with self.subTest(row=sample):
                view = dict(ok=True, actions=1, transitions=1,
                            accents=h.browser.accent_summary([sample], 9))
                record = h.observation_report({}, [view, view], None)
                self.assertEqual((record["status"], record["code"]), ("blocked", "ACCENTS"))

    def test_invalid_selector_shape_conflicts_and_extra_options(self):
        req = dict(source="v", plans=plans(), previous="a" * 64, issues=["LAYOUT"])
        h.validate(dict(req, fit=OPTIONS))
        for value in (
            None, {}, [], dict(ACCENTS, mark=".stamp:hover"),
            dict(ACCENTS, mark=".stamp,body"), dict(ACCENTS, notice="#toast > *"),
            dict(ACCENTS, mark=".exporting"), dict(ACCENTS, mark=".cell"),
            dict(ACCENTS, notice="#clear"), dict(ACCENTS, exporting="#mode"),
            dict(ACCENTS, exporting=".exporting:has(*)"), dict(ACCENTS, color="red"),
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                h.validate(dict(req, fit=dict(FIT, accents=value)))

    def check_samples(self, view):
        self.assertTrue(view["ok"])
        self.assertEqual((view["actions"], view["textTransitions"], view["frames"]), (1, 1, 3))
        counts = view["accents"]
        self.assertEqual(set(counts), {"samples", "marks", "oval", "notices", "overlap", "clipped"})
        for value in counts.values():
            self.assertIs(type(value), int)
            self.assertGreaterEqual(value, 0)
        self.assertEqual(counts["samples"], view["frames"])
        self.assertGreater(counts["marks"], 0)
        self.assertGreater(counts["notices"], 0)
        samples = view["accentFrames"]
        self.assertEqual([row["notices"] for row in samples], [0, 1, 1])
        for field in counts.keys() - {"samples"}:
            self.assertEqual(counts[field], sum(row[field] for row in samples))
        return counts

    def test_unadapted_page_exposes_ellipse_and_delayed_overlap(self):
        view, _ = h.browser.observe_desktop(page(), plans()[0], evidence=True, accents=ACCENTS)
        counts = self.check_samples(view)
        self.assertGreater(counts["oval"], 0)
        self.assertGreater(counts["overlap"], 0)

    def test_same_interactions_and_originals_after_dual_viewport_adaptation(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Path(temp).resolve()
            folder = store / "helmet" / "incoming" / "v"
            for directory in (folder.parent.parent, folder.parent, folder):
                directory.mkdir(mode=0o700)
            files = page()
            self.assertEqual(files["index.html"].count(b'class="stamp"'), 9)
            for name, data in files.items():
                h.save(folder / name, data)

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
                audit = h.audit(store, "example", seal)
                self.assertTrue(audit["verified"])
                self.assertEqual(audit["views"], result["views"])
                return result

            base = dict(source="v", plans=plans())
            control = pair(base)
            self.assertEqual((control["status"], control["code"]), ("blocked", "READABILITY"))
            for view in control["views"]:
                self.assertTrue(view["ok"])
                self.assertNotIn("accents", view)
                self.assertEqual((view["actions"], view["textTransitions"]), (1, 1))

            fitted = pair(dict(base, fit=OPTIONS, previous=control["seal"], issues=["LAYOUT"]))
            self.assertEqual((fitted["scope"], fitted["status"]), ("adaptation", "observed"))
            for view in fitted["views"]:
                counts = self.check_samples(view)
                for issue in ("oval", "overlap", "clipped"):
                    self.assertEqual(counts[issue], 0)
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(dict(view, accents=dict(counts, samples=7)), plans()[0], True)
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    partial = dict(view, accentFrames=view["accentFrames"][:-1])
                    h.check_view(partial, plans()[0], True)

            path = store / "helmet" / "runs" / fitted["seal"] / "game.zip"
            out = h.archive.verify_package(path.read_bytes())
            self.assertTrue(out.pop("maoe-fit.css"))
            self.assertEqual(out["index.html"].count(LINK), 1)
            out["index.html"] = out["index.html"].replace(LINK, b"")
            self.assertEqual(out, files)
            self.assertEqual(h.inputs(store, "v"), files)
            self.assertEqual(base["plans"], plans())


if __name__ == "__main__":
    unittest.main()
