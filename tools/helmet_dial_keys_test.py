"""Guarded, keyboard-only traversal of the synthetic eight-part day."""

import asyncio
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_dial_test as t  # noqa: E402


def key(name, control):
    return dict(action="key", key=name, focus="#" + control)


def keyboard_day():
    # The mouse fixture supplies independent expected texts, not the schedule
    # returned by the JS under test. Stop at the end of the first traversal.
    day = t.full_day()
    slots = [s for s in day[:day.index(t.text("next", "结束预演"))]
             if s.get("selector") in {"#step", "#span", "#duration"}]
    steps = [key("Tab", "start"), key("Space", "start"), t.appeared("run")]
    for i in range(8):
        progress, span, duration = slots[3*i:3*i+3]
        if i:
            steps.append(key("Enter", "next"))
            progress = dict(progress, textTransition=True)
            span = dict(span, textTransition=True)
        # The last two durations are equal. Only the time and progress must change.
        steps.extend((progress, span, duration))
    return steps + [
        t.text("next", "结束预演"), key("Space", "next"),
        t.appeared("plan"), t.appeared("feedback"),
        key("Space", "start"), t.appeared("run"), *copy.deepcopy(slots[:3]),
    ]


class DialKeys(unittest.TestCase):
    def setUp(self):
        # Compose the disposable fixture without discovering its mouse tests again.
        self.fixture = t.Dial()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.plans = [dict(plan, dialKeys=True) for plan in t.pair(keyboard_day())]
        self.fixture.req["plans"] = self.plans

    def test_whole_day_and_reentry_require_three_verified_focus_transfers(self):
        preview = self.fixture.handoff()
        self.assertEqual((preview["status"], preview["scope"]), ("preview", "dial"))
        self.assertFalse(preview["executed"])
        seal = preview["seal"]
        observed = self.fixture.handoff(confirm=seal)
        self.assertEqual(observed["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in observed["views"]
        ])
        self.assertEqual(observed["sha256"], preview["sha256"])
        self.assertEqual((observed["modelCalls"], observed["orders"]), (0, 0))
        self.assertFalse(observed["accepted"] or observed["submitted"])
        with patch.object(h.browser, "observe_desktop") as browser:
            audit = h.audit(self.fixture.store, t.KEY, seal)
            browser.assert_not_called()
        self.assertTrue(observed["current"] and audit["verified"] and audit["readOnly"])
        self.assertEqual(self.fixture.handoff()["seal"], seal)
        self.assertEqual(audit["views"], observed["views"])
        for view, plan in zip(audit["views"], self.plans, strict=True):
            h.check_view(view, plan, dial=True)
            self.assertTrue(view["ok"] and view["subdirectory"] and view["mountSha256"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["assertions"], view["textTransitions"],
                              view["frames"]), (11, 32, 14, 44))
            rows = view["steps"]
            self.assertEqual(len(rows), 43)
            for i, (spec, result) in enumerate(zip(plan["steps"], rows, strict=True)):
                if spec["action"] == "key":
                    self.assertIs(result["focusMatched"], True)
                    self.assertIs(result.get("activated", False), i != 0)
                    if i in (1, 35, 38):
                        self.assertIs(result["focusTransferred"], True)
                    else:
                        self.assertNotIn("focusTransferred", result)
                elif "textSha256" in spec:
                    self.assertIs(result["textMatched"], True)
                    self.assertIs(result.get("textTransition", False),
                                  spec.get("textTransition", False))
                else:
                    self.assertIs(result["transition"], True)
            with self.assertRaises(ValueError):
                h.check_view(view, plan)
            for i, value in ((1, False), (35, None), (38, 1), (6, True), (0, True)):
                forged = copy.deepcopy(view)
                row = forged["steps"][i]
                if value is None:
                    del row["focusTransferred"]
                else:
                    row["focusTransferred"] = value
                with self.subTest(step=i, marker=value), self.assertRaises(ValueError):
                    h.check_view(forged, plan, dial=True)

        # A freshly checksummed report cannot turn a missing transfer into evidence.
        folder = self.fixture.store / "helmet" / "runs" / seal
        report = folder / "report.json"
        forged = json.loads(report.read_bytes())
        del forged["views"][1]["steps"][38]["focusTransferred"]
        report.write_bytes(h.canonical(forged))
        (folder / "receipt.sha256").write_bytes(h.sha(report.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.fixture.store, t.KEY, seal)

    def test_scope_and_matching_viewports_are_mandatory(self):
        h.validate(self.fixture.req)
        self.assertEqual(self.plans[0]["steps"], self.plans[1]["steps"])
        for plan in self.plans:
            h.browser.validate_plan(plan, dial=True)
            for scope in ({}, {"survey": True}, {"dial": True, "survey": True}):
                with self.subTest(scope=scope), self.assertRaises(ValueError):
                    h.browser.validate_plan(plan, **scope)
            for flag in (False, 1):
                with self.subTest(flag=flag), self.assertRaises(ValueError):
                    h.browser.validate_plan(dict(plan, dialKeys=flag), dial=True)
            with self.assertRaises(ValueError):
                h.browser.validate_plan(dict(plan, subdirectory=False), dial=True)
        mismatched = copy.deepcopy(self.plans)
        # Change only an intermediate digest. Each route is independently well formed.
        mismatched[1]["steps"][9] = t.text("duration", 239)
        h.browser.validate_plan(mismatched[1], dial=True)
        with self.assertRaises(ValueError):
            h.validate(dict(self.fixture.req, plans=mismatched))
        with self.assertRaises(ValueError):
            h.validate(dict(self.fixture.req, plans=[self.plans[0], t.pair(t.full_day())[1]]))

    def test_unrelated_late_and_replaced_buttons_do_not_prove_a_transfer(self):
        from helmet_dial_keys import route

        plan = self.plans[0]
        template = b"""<!doctype html><meta charset="utf-8">
            <section id="plan"><button id="start">Start</button></section>
            <section id="edit" hidden></section><section id="review" hidden></section>
            <section id="run" hidden><span id="step">1 / 8</span>
            <button id="next">Next</button><button id="wrong">Elsewhere</button></section>
            <script>
            document.querySelector('#start').onclick=()=>{
              document.querySelector('#plan').hidden=true;
              document.querySelector('#run').hidden=false;
              const target=document.querySelector('#next');
              /*ACTION*/
            };
            </script>"""
        cases = (b"document.querySelector('#wrong').focus()",
                 b"setTimeout(()=>target.focus(),1)",
                 b"const stub=target.cloneNode(true);target.replaceWith(stub);stub.focus()")

        async def check():
            async with h.browser._browser() as browser:
                for action in cases:
                    html = template.replace(b"/*ACTION*/", action)
                    view, frames = await h.browser._observe(
                        browser, h.browser._resources({"index.html": html}),
                        *h.browser._validate(plan, dial=True), subdirectory=True, evidence=True,
                        transfers=route(plan["steps"]),
                    )
                    self.assertEqual((view["code"], view["failedStep"], len(frames)),
                                     ("FOCUS", 2, 2))

        asyncio.run(check())

    def test_mutated_routes_are_rejected_before_execution(self):
        plan = self.plans[0]
        changes = [
            (0, key("Tab", "plus")), (1, key("Enter", "start")), (2, t.appeared("plan")),
            (3, t.text("step", "1 / 8", change=True)), (6, key("Space", "next")),
            (7, t.text("step", "2 / 8")), (8, t.text("span", "08:00 – 12:00")),
            (9, t.text("duration", 240, change=True)), (10, key("Enter", "previous")),
            (12, t.text("span", "08:00 – 12:00", change=True)),
            (14, t.click("next")), (18, dict(key("Enter", "next"), ms=50)),
            (34, t.text("next", "下一段")), (35, key("Enter", "next")),
            (36, dict(action="assert", selector="#plan")), (37, t.appeared("review")),
            (38, key("Space", "feedback")), (39, t.appeared("feedback")),
            (40, t.text("step", "2 / 8")), (41, t.text("span", "08:00 – 12:00")),
            (42, t.text("duration", 240)),
        ]
        for index, replacement in changes:
            steps = copy.deepcopy(plan["steps"])
            self.assertNotEqual(steps[index], replacement)
            steps[index] = replacement
            with self.subTest(index=index), self.assertRaises(ValueError):
                h.browser.validate_plan(dict(plan, steps=steps), dial=True)
        for steps in (plan["steps"][:-1], plan["steps"]+[key("Enter", "next")]):
            with self.subTest(length=len(steps)), self.assertRaises(ValueError):
                h.browser.validate_plan(dict(plan, steps=steps), dial=True)


if __name__ == "__main__":
    unittest.main()
