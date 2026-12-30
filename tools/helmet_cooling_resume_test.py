"""Closed thermal replay plans, receipts and an independent offline browser fixture."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_cooling as cooling  # noqa: E402
import helmet_cooling_floor_test as floor  # noqa: E402
import helmet_cooling_plan_test as sample  # noqa: E402
import helmet_stage as stage  # noqa: E402

RESUME = dict(floor.FLOOR, resume=True)
PULL = sample.STEPS[:3]
CLAIM = floor.panel.base.reading(sample.HOT["thermalTarget"])


def pair(steps):
    req = floor.floor_request()
    for plan in req["plans"]:
        plan["steps"] = deepcopy(steps)
    return req


def receipt():
    view = sample.receipt()
    results = view["steps"]
    results[3]["coolingWait"].update(floor=True, resume=True)
    results.extend(deepcopy(results[:3]))
    results[-1]["resumed"] = True
    rows = view["surfaceFrames"]
    for i in range(5, 8):
        row = deepcopy(rows[-1])
        row.update(presses=2, hits=2)
        row["pixels"]["sha256"] = str(i)*64
        rows.append(row)
        view["sha256"].append(str(i)*64)
    view.update(frames=8, actions=6, surface=stage.summary(rows))
    return view


class ResumePlan(unittest.TestCase):
    def test_multiple_drags_before_resume_and_stationary_rejection(self):
        original = [*PULL, *PULL, *PULL, RESUME, *PULL, CLAIM]
        h.validate(pair(original))
        still = [sample.DOWN, dict(sample.DOWN, action="move"), sample.HOT]
        with self.assertRaises(ValueError):
            h.validate(pair([*PULL, *still, RESUME, *still, CLAIM]))
        view = receipt()
        view["steps"][:0] = deepcopy(view["steps"][:3])
        rows = view["surfaceFrames"]
        rows[1:1] = deepcopy(rows[1:4])
        for row in rows[4:]:
            row["hits"] += 1
            row["presses"] += 1
        for i, row in enumerate(rows):
            row["pixels"]["sha256"] = f"{i:064x}"
        view.update(frames=11, actions=9, sha256=[r["pixels"]["sha256"] for r in rows],
                    surface=stage.summary(rows))
        self.verify(view, [*PULL, *PULL, RESUME, *PULL])

    def verify(self, view, steps=None):
        plan = sample.plan([*PULL, RESUME, *PULL] if steps is None else steps)
        h.check_view(view, plan, surface=True, thermal=True)

    def test_closed_pair_and_numeric_claim(self):
        for goal in (64, 70, 74):
            pull = [sample.DOWN, sample.MOVE, dict(sample.MOVE, x=668),
                    dict(sample.HOT, thermalTarget=goal)]
            for tail in ([], [floor.panel.base.reading(goal)]):
                req = pair([*pull, RESUME, *pull, *tail])
                old = deepcopy(req)
                h.validate(req)
                self.assertEqual(req, old)
        for other in (sample.STEPS, [*PULL, floor.FLOOR], [*PULL, sample.COOL, *PULL]):
            req = pair([*PULL, RESUME, *PULL])
            req["plans"][1]["steps"] = deepcopy(other)
            with self.subTest(other=other), self.assertRaises(ValueError):
                h.validate(req)

    def test_reject_nonidentical_releases_and_unbound_tails(self):
        wait = dict(action="wait", selector="#reading")
        restart = dict(action="click", selector="#restart")
        for marker in (dict(RESUME, floor=1), dict(RESUME, resume=1), dict(RESUME, resume=False),
                       dict(RESUME, floor=False), dict(RESUME, ms=200), floor.FLOOR,
                       dict(action="cool", resume=True)):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                h.validate(pair([*PULL, marker, *PULL]))
        for pull in ([sample.DOWN, sample.HOT], [sample.DOWN, wait, *PULL[1:]],
                     [*PULL[:2], wait, sample.HOT],
                     [*PULL[:2], dict(sample.HOT, thermalTarget=75)],
                     [*PULL[:2], dict(action="up", settleReadout=True)]):
            with self.subTest(pull=pull), self.assertRaises(ValueError):
                h.validate(pair([*pull, RESUME, *pull]))
        for tail in ([], [*PULL[:2]], [*PULL, *PULL], [*PULL, restart], [restart, *PULL],
                     [*PULL, sample.COOL], [*PULL, RESUME, *PULL], [wait, *PULL], [*PULL, wait],
                     [dict(sample.DOWN, y=399), *PULL[1:]],
                     [sample.DOWN, dict(sample.MOVE, x=661), sample.HOT],
                     [sample.DOWN, sample.MOVE, sample.MOVE, sample.HOT],
                     [*PULL[:2], dict(sample.HOT, stateSha256="b"*64)],
                     [*PULL[:2], dict(sample.HOT, thermalTarget=71)],
                     [*PULL, CLAIM, CLAIM], [*PULL, dict(CLAIM, selector="#actual")],
                     [*PULL, dict(CLAIM, textTransition=True)],
                     [*PULL, dict(CLAIM, textSha256=h.sha(b"71"))]):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                h.validate(pair([*PULL, RESUME, *tail]))

    def test_mode_and_both_matches_are_bound(self):
        self.verify(receipt())
        for key in ("floor", "resume"):
            for value in (False, 1, None):
                view = receipt()
                view["steps"][3]["coolingWait"][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.verify(view)
        for i in (2, 6):
            for key in ("snapped", "thermalMatched"):
                view = receipt()
                del view["steps"][i]["readoutWait"][key]
                with self.subTest(i=i, key=key), self.assertRaises(ValueError):
                    self.verify(view)
        for key in ("resumed", "readoutWait"):
            view = receipt()
            del view["steps"][6][key]
            with self.assertRaises(ValueError):
                self.verify(view)
        view = receipt()
        with self.assertRaises(ValueError):
            self.verify(view, [*PULL, sample.COOL, *PULL])
        for row in (dict(sample.SAMPLE, resume=True), dict(sample.SAMPLE, floor=True)):
            self.assertFalse(cooling.valid(row, floor=True, resume=True))
        self.assertFalse(cooling.valid(dict(sample.SAMPLE, resume=True), resume=True))

    def test_new_real_hit_in_same_ready_round(self):
        for first, changes in ((1, dict(hits=0)), (5, dict(hits=1)),
                               (5, dict(presses=1, hits=1)), (6, dict(presses=3)),
                               (7, dict(round=2, presses=0, hits=0)),
                               (7, dict(ready=False, changed=False))):
            view = receipt()
            for row in view["surfaceFrames"][first:]:
                row.update(changes)
            view["surface"] = stage.summary(view["surfaceFrames"])
            with self.subTest(first=first, changes=changes), self.assertRaises(ValueError):
                self.verify(view)

    def test_timeout_retains_only_a_verified_prefix(self):
        view = receipt()
        view["steps"].pop()
        view["sha256"].pop()
        view["surfaceFrames"].pop()
        view.update(ok=False, partial=True, failedAction="up", failedStep=7,
                    failedPhase="SETTLE_READOUT", code="READOUT_TIMEOUT",
                    frames=7, actions=5, surface=stage.summary(view["surfaceFrames"]))
        self.verify(view)
        with self.assertRaises(ValueError):
            self.verify(view, [*PULL, RESUME, *PULL[:2]])
        view["steps"][3]["resumed"] = True
        with self.assertRaises(ValueError):
            self.verify(view)


class ResumeBrowser(unittest.TestCase):
    """Run separately with the trusted offline browser and synthetic canvas only."""

    handoff = floor.panel.Panel.handoff

    def test_resume(self):
        floor.setup(self)
        path = self.modules / "scene.ts"
        source = path.read_bytes()
        self.assertEqual(source.count(b"score=advance(score,generation)"), 1)
        source = source.replace(b"score=advance(score,generation)", b"score=advance(0,generation)")
        path.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        for plan in self.req["plans"]:
            steps = plan["steps"]
            steps[-1] = RESUME.copy()
            steps.extend(deepcopy(steps[1:4]))
            steps.append(floor.panel.base.reading(69))
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep")) for v in result["views"]
        ])
        self.assertEqual(len(result["views"]), 2)
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            h.check_view(view, plan, surface=True, thermal=True)
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (10, 6, 2))
            rows = view["surfaceFrames"]
            self.assertTrue(all(r["round"] == 1 and r["pixels"]["nonUniform"] for r in rows))
            for field in ("presses", "hits"):
                self.assertEqual([r[field] for r in rows], [0, 0, 1, 1, 1, 1, 2, 2, 2, 2])
            self.assertNotEqual(rows[5]["pixels"]["sha256"], rows[8]["pixels"]["sha256"])
            self.assertTrue(cooling.valid(view["steps"][4]["coolingWait"], floor=True, resume=True))
            for index in (3, 7):
                wait = view["steps"][index]["readoutWait"]
                self.assertIs(wait["snapped"], True)
                self.assertIs(wait["thermalMatched"], True)
            self.assertIs(view["steps"][7]["resumed"], True)
            self.assertIs(view["steps"][8]["textMatched"], True)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])


if __name__ == "__main__":
    unittest.main()
