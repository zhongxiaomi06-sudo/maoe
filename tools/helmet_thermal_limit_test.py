"""Offline dial stops. The scene sees only mapped gestures, never keyboard events."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_panel_test as panel  # noqa: E402
import helmet_stage as stage  # noqa: E402
from helmet_surface_test import reading  # noqa: E402
from helmet_thermal_turn_test import NUDGE, turn  # noqa: E402


class ThermalLimit(unittest.TestCase):
    handoff = panel.Panel.handoff

    def setUp(self):
        panel.setup(self)
        # Use one scene for both ends. Only real down/move/up at the original
        # anchor and the correct five-degree endpoints can change the dial.
        self.scene(
            (b"let score=0", b"let level=innerWidth===1366?28:92, delta=0, score=0"),
            (b"Math.abs(x-width/4)<3 && Math.abs(y-height/2)<3", b"x===305 && y===658"),
            (b"if(held && Math.abs(x-3*width/4)<3 && Math.abs(y-height/2)<3) crossed=true;",
             b"""if(held && Math.abs(x-304.58)<.01 && Math.abs(Math.abs(y-658)-9.59)<.01){
                 delta=y>658?1:-1;
                 crossed=true;
             }"""),
            (b"score=advance(score,generation)",
             b"level=Math.max(28,Math.min(92,level+delta));score=advance(score,generation)"),
            (b"return score ? (score===1? 69: 55.111111111111114):28", b"return level"),
            (b"return score===1?69:28", b"return level"),
            # The first outward gesture at 28 stops the scene clock after one frame.
            (b"return score?6:0", b"return level===28 && score===1 ? 0.017 : (score?6:0)"),
            (br"return score===1?'\u8212\u9002':'\u7a33\u5b9a'", br"return '\u7a33\u5b9a'"),
        )
        self.req["surface"]["nudge"] = NUDGE.copy()
        for plan in self.req["plans"]:
            bound, inside, outward, inward = (
                (28, 29, "ArrowLeft", "ArrowRight") if plan["width"] == 1366
                else (92, 91, "ArrowRight", "ArrowLeft")
            )
            plan["steps"] = [
                reading(bound), dict(action="key", key="Tab"), reading(bound),
                dict(turn(outward, bound), atLimit=True), reading(bound),
                turn(inward, inside), reading(inside, True),
                turn(outward, bound), reading(bound, True),
                dict(action="click", selector="#restart"), reading(bound),
            ]

    def scene(self, *changes):
        path = self.modules / "scene.ts"
        source = path.read_bytes()
        for original, replacement in changes:
            self.assertEqual(source.count(original), 1)
            source = source.replace(original, replacement)
        path.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)

    def observe(self, status):
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], status, [
            (v.get("code"), v.get("failedStep")) for v in result["views"]
        ])
        self.assertEqual(result["seal"], preview["seal"])
        self.assertEqual(len(result["views"]), 2)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])
        self.assertEqual(audit["views"], result["views"])
        return result["views"]

    def test_stops_reverse_return_and_restart(self):
        views = self.observe("observed")
        for view, plan in zip(views, self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (5, 6, 12))
            self.assertEqual(view["textTransitions"], 2)
            rows = view["surfaceFrames"]
            self.assertEqual([r["round"] for r in rows], [1]*10 + [2]*2)
            self.assertTrue(all(r["presses"] == r["hits"] == 0 for r in rows))
            self.assertEqual(view["surface"]["readingChanges"], 2)
            # The fixture swaps colors on the first delivered gesture. A new
            # screenshot and an unchanged temperature must coexist at the stop.
            self.assertIs(view["steps"][3]["changed"], True)
            self.assertNotEqual(rows[3]["pixels"]["sha256"], rows[4]["pixels"]["sha256"])
            for i in (3, 5, 7):
                step = view["steps"][i]
                self.assertIs(step["trusted"], True)
                self.assertIs(step["knobMatched"], True)
                wait = step["readoutWait"]
                if i == 3 and plan["width"] == 1366:
                    self.assertEqual(wait["restMs"], 17)
                    self.assertGreaterEqual(wait["quietMs"], 500)
                    self.assertGreaterEqual(wait["frames"], 3)
                    self.assertTrue(h.browser.valid_readout_wait(
                        wait, thermal=True, matched=True, cold=True,
                    ))
                    self.assertFalse(h.browser.valid_readout_wait(wait, thermal=True, matched=True))
                    for rest in (0, 9000):
                        edge = dict(wait, elapsedMs=500, quietMs=500, frames=3, restMs=rest)
                        self.assertTrue(h.browser.valid_readout_wait(
                            edge, thermal=True, matched=True, cold=True,
                        ))
                else:
                    self.assertNotIn("restMs", wait)
                    self.assertTrue(h.browser.valid_readout_wait(wait, thermal=True, matched=True))
                self.assertIs(rows[i+1]["changed"], i != 3)
                if i == 3:
                    self.assertIs(step["atLimit"], True)
                else:
                    self.assertNotIn("atLimit", step)
                    self.assertIs(view["steps"][i+1]["textTransition"], True)
            for i in (0, 2, 4, 6, 8, 10):
                self.assertIs(view["steps"][i]["textMatched"], True)
            self.check_forgeries(view, plan)

    def check_forgeries(self, view, plan):
        def reject(fake):
            with self.assertRaises(ValueError):
                h.check_view(fake, plan, surface=True, thermal=True)

        if plan["width"] == 1366:
            fake = deepcopy(view)
            del fake["steps"][3]["readoutWait"]["restMs"]
            reject(fake)
            for change in [dict(quietMs=499), dict(frames=2),
                           *(dict(restMs=v) for v in (-1, 9001, True, 17.0, "17", None))]:
                fake = deepcopy(view)
                fake["steps"][3]["readoutWait"].update(change)
                reject(fake)
        # Even ordinary returns to 28 and outward presses at 92 cannot use
        # the cold-stop receipt. Make all other timing fields admissible.
        for i in ((5, 7) if plan["width"] == 1366 else (3, 5, 7)):
            fake = deepcopy(view)
            fake["steps"][i]["readoutWait"].update(restMs=17, quietMs=500, elapsedMs=501)
            reject(fake)
        for field in ("atLimit", "trusted", "knobMatched", "readoutWait"):
            fake = deepcopy(view)
            del fake["steps"][3][field]
            reject(fake)
        for field in ("snapped", "thermalMatched"):
            fake = deepcopy(view)
            fake["steps"][3]["readoutWait"][field] = False
            reject(fake)
        for i, update in [(3, dict(atLimit=1)), (5, dict(atLimit=True)),
                          (2, dict(textMatched=False)), (4, dict(textMatched=False))]:
            fake = deepcopy(view)
            fake["steps"][i].update(update)
            reject(fake)
        # Keep totals consistent so a mismatch in the summary alone cannot
        # reject a fabricated pointer, round boundary or readout change.
        for i, update in [(4, dict(changed=True)), (6, dict(changed=False)),
                          (8, dict(changed=False)), (4, dict(round=2)),
                          (4, dict(presses=1, hits=1)), (4, dict(presses=1))]:
            fake = deepcopy(view)
            rows = fake["surfaceFrames"]
            rows[i].update(update)
            fake["surface"] = stage.summary(rows)
            reject(fake)
        for field in ("actions", "assertions", "textTransitions"):
            fake = deepcopy(view)
            fake[field] += 1
            reject(fake)

    def test_miss_and_transient_readout_are_not_stops(self):
        # Low: a genuine key but no hit. High: the hit briefly reports 91,
        # then returns to 92 before a normal quiet window could complete.
        self.scene(
            (b"held=ready &&", b"held=level===92 && ready &&"),
            (b"let level=", b"let drift=true, level="),
            (b"readValue(){check();return level}",
             b"readValue(){check();if(score && drift){drift=false;return 91}return level}"),
        )
        for view in self.observe("blocked"):
            self.assertFalse(view["ok"])
            self.assertEqual(view["code"], "SURFACE_UNSTABLE")

    def test_cold_actual_bounces_back_without_changing_displayed_tenth(self):
        # Raw 28.04 and 28 both display as 28.0. The setpoint never changes.
        self.scene(
            (b"let level=", b"let bump=true, level="),
            (b"actual(){check();return level}",
             b"actual(){check();if(level===28&&score&&bump){bump=false;return 28.04}return level}"),
        )
        for plan in self.req["plans"]:
            plan["steps"] = plan["steps"][:5]
        low, high = self.observe("blocked")
        self.assertFalse(low["ok"])
        self.assertEqual(low["code"], "SURFACE_UNSTABLE")
        self.assertTrue(high["ok"])

    def test_reject_unbound_claims_and_nonlimits(self):
        h.validate(self.req)
        for plan in self.req["plans"]:
            def reject(steps):
                with self.assertRaises(ValueError):
                    h.browser.validate_plan(dict(plan, steps=steps), numeric_surface=True,
                                            thermal=True)

            original = plan["steps"]
            reject(original[:1] + original[2:])  # No Tab.
            reject(original[:2] + original[3:])  # Missing before.
            reject(original[:4])  # Missing after.
            for i in (2, 4):
                for change in [reading(50), dict(selector="#actual"), dict(visible=True),
                               dict(textTransition=True), dict(action="wait")]:
                    steps = deepcopy(original)
                    steps[i].update(change)
                    reject(steps)
                steps = deepcopy(original)
                del steps[i]["textSha256"]
                reject(steps)
            for target in (27, 28, 29, 91, 92, 93):
                for key in ("ArrowLeft", "ArrowRight"):
                    if (key, target) in (("ArrowLeft", 28), ("ArrowRight", 92)):
                        continue
                    steps = deepcopy(original)
                    steps[2:5] = [reading(target), dict(turn(key, target), atLimit=True),
                                  reading(target)]
                    reject(steps)
            for value in (False, 1, None, "true"):
                steps = deepcopy(original)
                steps[3]["atLimit"] = value
                reject(steps)
            for field in ("settleReadout", "thermalTarget", "stateSha256"):
                steps = deepcopy(original)
                del steps[3][field]
                reject(steps)
            # Five settled arrow presses would exceed the unchanged 45 s cap.
            reject(original[:5] + original[3:5]*2 + original[5:])
        for field in ("thermal", "nudge"):
            req = deepcopy(self.req)
            del req["surface"][field]
            with self.assertRaises(ValueError):
                h.validate(req)


if __name__ == "__main__":
    unittest.main()
