"""Compact timed observation with real, same-output claims on fixed cook inputs."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_cook_test as cook  # noqa: E402
import helmet_stage as stage  # noqa: E402

OMIT = {9, 11, 17, 22, 24, 26, 28, 30, 32}
INLINE = {8: 4, 9: 5, 14: 7, 18: 9, 19: 10, 20: 11, 21: 12, 22: 13, 23: 14}
WAITS = {3: 1, 5: 2, 7: 3, 11: 6, 15: 8, 24: 15}


def compact(plan):
    return dict(plan, steps=[s for i, s in enumerate(plan["steps"]) if i % 36 not in OMIT])


class Compact(unittest.TestCase):
    prepare = cook.Cook.prepare
    prepare_home = cook.Cook.prepare_home
    handoff = cook.Cook.handoff
    run_fixture = cook.Cook.run_fixture

    def setUp(self):
        cook.Cook.fixture(self)
        self.full = copy.deepcopy(self.req)
        self.req["plans"] = [compact(p) for p in self.req["plans"]]
        self.plan = self.req["plans"][0]

    def test_schedule_and_unchanged_inputs(self):
        h.validate(self.full)
        h.validate(self.req)
        self.assertEqual(h.sha(cook.touch.script(self.req["touch"])),
                         "c0c9bda5a099a6fbfb9df45b6b3d3d2ca6d651c768d4084ef48129196009412e")
        for full, short in zip(self.full["plans"], self.req["plans"], strict=True):
            self.assertEqual(len(short["steps"]), 53)
            for step in (full, short):
                self.assertEqual(
                    [s for s in step["steps"] if s["action"] != "assert" or "sceneMs" in s],
                    [s for s in full["steps"] if s["action"] != "assert" or "sceneMs" in s],
                )
            old, schedule = h.browser.scene_route(full, self.t)
            self.assertEqual(old, {})
            self.assertEqual(schedule[18], (1, 8))
            self.assertEqual(schedule[69], (2, 15))
            inline, schedule = h.browser.scene_route(short, self.t)
            self.assertEqual(inline, {n+i: k for n in (0, 27) for i, k in INLINE.items()})
            self.assertEqual(schedule, {
                n+i: (1+n//27, k) for n in (0, 27) for i, k in WAITS.items()
            })

    def test_only_two_exact_cook_laps(self):
        h.validate(self.req)
        for case in ("unbound", "mixed", "read", "omit", "delay", "drag", "order", "replay"):
            req = copy.deepcopy(self.req)
            if case == "unbound":
                del req["touch"]["transition"]["cook"]
            if case == "mixed":
                req["plans"][1] = self.full["plans"][1]
            for plan in req["plans"]:
                steps = plan["steps"]
                for n in (27, 0):
                    if case == "read":
                        steps[n+8]["textSha256"] = h.sha(b"4")
                    elif case == "omit":
                        del steps[n+17]
                    elif case == "delay":
                        steps[n+11]["sceneFrames"] -= 1
                    elif case == "drag":
                        steps[n+22] = steps[n+21].copy()
                    elif case == "order":
                        steps[n+18], steps[n+17] = steps[n+17], steps[n+18]
                    elif case == "replay" and n:
                        steps[n+22]["toY"] += 1
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(req)

    def view(self, *, stop=None, phase="INLINE_BEFORE", code="TEXT_MISMATCH"):
        """Build a local audit fixture without a browser or an observation slot."""
        steps = self.plan["steps"]
        rows, results = [], []
        hit = lap = 0
        for n in range((len(steps) if stop is None else stop) + 1):
            old = hit
            if n:
                step = steps[n-1]
                action = step["action"]
                result = dict(action=action, changed=False)
                if action == "assert":
                    result.update(textMatched=True, transition=False)
                    if "sceneFrames" in step:
                        result.update(observedMs=step["sceneMs"],
                                      observedFrames=step["sceneFrames"])
                elif step.get("selector") == "#restart":
                    hit, lap = 0, 1
                elif action != "wait":
                    hit += 1
                    if (n-1) % 27 in INLINE:
                        result.update(inlineReading=True, textMatched=True, textTransition=True)
                results.append(result)
            drops = sum(hit >= k for k in (5, 8, 10, 13, 15))
            rows.append(dict(
                round=lap+1, presses=hit, hits=hit, ready=True, changed=old != hit,
                picks=hit-drops, endPicks=hit-drops, drops=drops, endDrops=drops, cancels=0,
                forwarded=hit, stage=cook.STAGES[hit], transitioned=hit == 15,
                washMs=2600+lap if hit >= 8 else 0, cookMs=2100+lap if hit == 15 else 0,
                pixels=dict(sha256="a"*64, colors=2, nonUniform=True),
            ))
        count = sum("inlineReading" in row for row in results)
        view = dict(
            ok=stop is None, accepted=False, origin="offline-https",
            viewport={k: self.plan[k] for k in ("width", "height")},
            frames=len(rows), steps=results, sha256=["b"*64]*len(rows),
            actions=sum(row["action"] in {"click", "drag"} for row in results),
            assertions=sum(row["action"] == "assert" for row in results),
            transitions=0, inlineAssertions=count, textTransitions=count,
            touchFrames=rows, touch=stage.summary(rows, True),
        )
        if self.plan.get("subdirectory"):
            view.update(subdirectory=True, mountSha256=h.browser.mount_digest(
                view["viewport"], steps, view["sha256"],
            ))
        if stop is not None:
            view.update(partial=True, code=code, failedStep=stop+1,
                        failedAction=steps[stop]["action"], failedPhase=phase)
        return view

    def audit(self, view):
        h.check_view(view, self.plan, touch=True, transition=self.t)

    def test_audit_and_failed_input_scope(self):
        self.audit(self.view())
        for n, phase, code in (
            (8, "INLINE_BEFORE", "TEXT_MISMATCH"), (9, "INLINE_AFTER", "TEXT_UNCHANGED"),
            (49, "CAPTURE", "READOUT_CHANGED"),
        ):
            view = self.view(stop=n, phase=phase, code=code)
            self.audit(view)
            self.assertEqual(len(view["touchFrames"]), n+1)
            with self.assertRaises(ValueError):
                h.evidence_length(view, self.plan)
        for n, phase, code in (
            (10, "INLINE_AFTER", "TEXT_MISMATCH"), (9, "CHECK", "TEXT_MISMATCH"),
            (8, "INLINE_BEFORE", "READOUT_CHANGED"), (17, "CAPTURE", "READOUT_CHANGED"),
            (27, "INLINE_BEFORE", "ASSERTION"), (51, "INLINE_AFTER", "TEXT_UNCHANGED"),
        ):
            with self.subTest(n=n, phase=phase, code=code), self.assertRaises(ValueError):
                self.audit(self.view(stop=n, phase=phase, code=code))
        for field in ("inlineReading", "textMatched", "textTransition"):
            bad = self.view()
            del bad["steps"][8][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.audit(bad)
        for field in ("inlineAssertions", "textTransitions", "frames", "assertions"):
            bad = self.view()
            bad[field] -= 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.audit(bad)
        for n, change in ((10, dict(endDrops=0)), (16, dict(washMs=0)),
                          (27, dict(cookMs=2300)), (52, dict(stage=11))):
            bad = self.view()
            bad["touchFrames"][n].update(change)
            with self.subTest(n=n), self.assertRaises(ValueError):
                self.audit(bad)

    def test_real_compact_inputs_and_audit(self):
        report = self.run_fixture("observed")
        for view in report["views"]:
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (54, 31, 20))
            self.assertEqual((view["inlineAssertions"], view["textTransitions"]), (18, 18))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 24))
            self.assertEqual((stats["endPicks"], stats["endDrops"], stats["unattributed"]),
                             (20, 10, 0))
            for offset in (0, 27):
                self.assertEqual((rows[offset]["hits"], rows[offset]["stage"]), (0, 0))
                for i, k in INLINE.items():
                    result = view["steps"][offset+i]
                    for name in ("inlineReading", "textMatched", "textTransition"):
                        self.assertIs(result[name], True)
                    row = rows[offset+i+1]
                    self.assertEqual((row["hits"], row["stage"]), (k, cook.STAGES[k]))
                    self.assertIs(row["changed"], True)
                self.assertTrue(2500 <= rows[offset+16]["washMs"] <= 6500)
                self.assertTrue(2000 <= rows[offset+25]["cookMs"] <= 6000)
                self.assertIs(rows[offset+26]["transitioned"], True)

    def test_transient_readout_drift_during_capture(self):
        original = h.browser._capture_png

        async def drift(page, mask, surface, location, index):
            if index == 9:
                await page.evaluate("""()=>{
                    const el=document.getElementById('reading'), old=el.textContent;
                    el.textContent='0'; el.textContent=old
                }""")
            return await original(page, mask, surface, location, index)

        with patch.object(h.browser, "_capture_png", drift):
            report = self.run_fixture("blocked")
        for view in report["views"]:
            self.assertEqual((view["code"], view["failedStep"], view["failedPhase"]),
                             ("READOUT_CHANGED", 9, "CAPTURE"))
            self.assertEqual((view["frames"], view["inlineAssertions"]), (9, 0))


if __name__ == "__main__":
    unittest.main()
