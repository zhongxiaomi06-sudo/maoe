"""First-frame readability counters on synthetic, offline desktop pages."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402


def plan(**extra):
    return {"width": 1366, "height": 768, "steps": [], **extra}


def groups():
    # Deliberately not in selector order. The same node may have different
    # problems depending on which measurement was requested.
    return [
        [".tap", 2, "hit"],
        ["#bottom", 1, "frame"],
        ["#inside", 1, "frame"],
        [".caption", 2, "copy"],
        ["#fine", 1, "copy"],
        ["#dimmed", 1, "frame"],
        [".tap", 2, "frame"],
        [".caption", 2, "frame"],
        ["#inside", 1, "copy"],
        ["#inside", 1, "hit"],
        ["#dimmed", 1, "copy"],
        ["#dimmed", 1, "hit"],
    ]


def page():
    # All boxes fit on the taller display. The bottom row starts inside both
    # viewports, but its last 20 pixels fall below the 768 px fold.
    return {"index.html": b"""<!doctype html><meta charset="utf-8">
    <style>
      body {margin:0; font:16px/24px sans-serif}
      #bottom {position:absolute; left:20px; top:748px; width:160px; height:40px}
      #window {width:160px; height:32px; overflow:hidden}
      #inside {width:120px; height:24px}
      .caption {width:400px; height:30px; white-space:nowrap;
                overflow:hidden; text-overflow:ellipsis}
      #fine {font-size:12px; width:100px; height:24px}
      .tap {position:absolute; left:20px; top:220px; width:120px; height:40px;
            padding:0; border:0}
      #second {left:200px}
      #shade {display:none; position:absolute; top:230px; left:250px;
              width:20px; height:20px; background:black; z-index:2}
      @media (max-height:768px) {
        #window {width:64px}
        #narrow {width:48px}
        #fine {font-size:11px}
        #dimmed {visibility:hidden}
        #shade {display:block}
      }
    </style>
    <main>
      <div id="bottom">Row</div>
      <div id="window"><div id="inside">Inset</div></div>
      <div class="caption">Fits</div>
      <div class="caption" id="narrow">SYNTHETIC_COPY_MARKER</div>
      <div id="fine">Small</div><div id="dimmed">Dim</div>
      <button class="tap" id="first"><span>Open</span></button>
      <button class="tap" id="second">Next</button><div id="shade"></div>
    </main>
    <script>
      document.querySelector('#first').onclick=e=>{
        if(e.isTrusted)document.querySelector('main').remove()
      }
    </script>"""}


class Readability(unittest.TestCase):
    def test_intersection_delivery_requires_one_complete_sample(self):
        import helmet_readability as monitor

        # Delay or split only delivery of native rows in this synthetic fixture.
        # The measured page never gets access to the isolated observer.
        for delivery, error in (
            ("send(rows.slice(0,1));setTimeout(()=>send(rows.slice(1)),20)", None),
            ("setTimeout(()=>send(rows),1650)", None),
            ("send(rows.slice(0,1))", "READABILITY_INCOMPLETE"),
            ("void rows", "READABILITY_TIMEOUT"),
            ("send([rows[0],rows[0]])", "READABILITY_INTERSECTION"),
            ("send([rows[0],{target:rows[1].target,time:rows[0].time+1}])",
             "READABILITY_INTERSECTION"),
        ):
            shim = """;const Native=globalThis.IntersectionObserver;
            class IntersectionObserver extends Native{
              constructor(send){super(rows=>{DELIVER})}
            }""".replace("DELIVER", delivery)
            with self.subTest(error=error), patch.object(monitor, "MONITOR", shim+monitor.MONITOR):
                if error is not None:
                    with self.assertRaisesRegex(ValueError, f"^{error}$"):
                        browser.observe_desktop(page(), plan(readability=groups()), evidence=True)
                    continue
                report, frames = browser.observe_desktop(
                    page(), plan(readability=groups()), evidence=True
                )
                self.assertTrue(report["ok"], report.get("code"))
                self.assertEqual(report["readability"][0]["blocked"], 1)
                self.assertEqual(len(frames), 1)

    def test_entrance_settles_but_continuing_layout_motion_still_fails(self):
        html = b"""<!doctype html><meta charset=utf-8><style>
        @keyframes enter{from{margin-left:0}to{margin-left:300px}}
        .row{height:28px;width:100px;animation:enter 700ms linear both}
        </style><div class=row>Ready</div>"""
        req = plan(readability=[[".row", 1, "copy"]])
        view, _ = browser.observe_desktop({"index.html":html}, req, evidence=True)
        self.assertTrue(view["ok"])
        self.assertEqual(view["readability"][0]["truncated"], 0)
        with self.assertRaisesRegex(ValueError, "READABILITY_(MOVING|CAPTURE)"):
            browser.observe_desktop(
                {"index.html":html.replace(b"linear both", b"linear infinite")}, req,
                evidence=True,
            )

    def test_plan_shape_modes_duplicate_pairs_and_bounds_without_launching(self):
        browser.validate_plan(plan(readability=groups()))
        browser.validate_plan(plan(readability=[["#many", 128, "frame"]]))
        browser.validate_plan(plan(readability=[[f".row{i}", 8, "hit"] for i in range(16)]))
        invalid = [
            None, False, [], {}, "copy", ["#x", 1, "copy"], [None], [{}],
            [["#x", 1]], [["#x", 1, "copy", 1]],
            [[".x", 1, "copy"], [".x", 2, "copy"]],
            [[".x", 128, "copy"], [".x", 1, "frame"]],
            [[f".row{i}", 1, "hit"] for i in range(17)],
        ]
        for name in (None, 1, "div", "body", "#", "#9", ".a b", "#x,.y", ".a:hover", "[id=x]",
                     "#x\n", "." + "a" * 96):
            invalid.append([[name, 1, "frame"]])
        for count in (None, True, 0, -1, 129, 1.0, "1"):
            invalid.append([["#x", count, "copy"]])
        for mode in (None, True, [], "text", "HIT", "copy "):
            invalid.append([["#x", 1, mode]])
        for index, value in enumerate(invalid):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "^INPUT$"):
                browser.validate_plan(plan(readability=value))

    def check_counts(self, report):
        self.assertTrue(report["ok"])
        self.assertFalse(report["accepted"])
        encoded = json.dumps(report)
        self.assertFalse(any(s in encoded for s in (
            "SYNTHETIC_COPY_MARKER", "maoe.invalid", "index.html", "narrow", "shade",
            *(selector for selector, _, _ in groups()),
        )))
        rows = report["readability"]
        self.assertIs(type(rows), list)
        self.assertEqual(len(rows), len(groups()))
        keys = {"count", "hidden", "clipped", "truncated", "blocked", "small"}
        for row, (_, count, _) in zip(rows, groups()):
            self.assertEqual(set(row), keys)
            self.assertEqual(row["count"], count)
            for number in row.values():
                self.assertIs(type(number), int)
                self.assertTrue(0 <= number <= count)
        return rows

    def test_short_screen_reports_distinct_problems_without_failing_the_session(self):
        report, frames = browser.observe_desktop(page(), plan(readability=groups()), evidence=True)
        rows = self.check_counts(report)
        self.assertEqual(len(frames), 1)
        self.assertEqual(rows[0]["blocked"], 1)  # Only the second button's center is covered.
        self.assertEqual(rows[1]["clipped"], 1)  # Viewport edge.
        self.assertEqual(rows[2]["clipped"], 1)  # Ancestor overflow.
        self.assertEqual(rows[3]["truncated"], 1)
        self.assertEqual(rows[4]["small"], 1)
        self.assertEqual(rows[5]["hidden"], 1)
        self.assertEqual(rows[6]["blocked"], 0)
        self.assertEqual(rows[7]["truncated"], 0)
        self.assertEqual([r["clipped"] for r in rows[8:10]], [1, 1])
        self.assertEqual([r["hidden"] for r in rows[10:12]], [1, 1])

    def test_clear_first_frame_survives_the_removal_of_every_target(self):
        request = plan(
            width=1920, height=1080, readability=groups(),
            steps=[
                {"action": "click", "selector": "#first"},
                {"action": "assert", "selector": "#first", "visible": False, "transition": True},
            ],
        )
        report, frames = browser.observe_desktop(page(), request, evidence=True)
        for row in self.check_counts(report):
            self.assertTrue(all(value == 0 for key, value in row.items() if key != "count"))
        self.assertEqual((report["actions"], report["transitions"], len(frames)), (1, 1, 3))

    def test_count_and_privacy_refusals_return_no_partial_evidence(self):
        for html, code in (
            (b"<div class=x></div><div class=x hidden></div>", "READABILITY_COUNT"),
            (b"<div data-private><div class=x>HIDDEN_MARKER</div></div>", "PRIVACY"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                browser.observe_desktop(
                    {"index.html": html}, plan(readability=[[".x", 1, "copy"]]), evidence=True
                )

    def test_legacy_plan_does_not_collect_readability(self):
        report, frames = browser.observe_desktop(page(), plan(), evidence=True)
        self.assertNotIn("readability", report)
        self.assertTrue(report["ok"])
        self.assertEqual(len(frames), 1)


if __name__ == "__main__":
    unittest.main()
