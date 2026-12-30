"""T76 cooling plans and sealed sample checks. Synthetic records only, no browser."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_browser as browser  # noqa: E402
import helmet_cooling as cooling  # noqa: E402
import helmet_stage as stage  # noqa: E402
from helmet_thermal_test import request  # noqa: E402

DOWN = dict(action="down", x=650, y=400)
MOVE = dict(action="move", x=660, y=390)
HOT = dict(action="up", settleReadout=True, thermalTarget=70, stateSha256="a"*64)
COOL = dict(action="cool")
STEPS = [DOWN, MOVE, HOT, COOL]
RELEASE = dict(action="up", changed=True, readoutWait=dict(
    snapped=True, thermalMatched=True, elapsedMs=2600, quietMs=160, frames=8,
))
SAMPLE = dict(elapsedMs=11000, frames=200, sameRound=True, crossed=True, cooled=True)
COUNTS = dict(down=1, up=1, clicks=0, presses=0, releases=0, wheels=0)


def plan(steps=STEPS):
    return dict(width=1366, height=768, steps=copy.deepcopy(steps))


def receipt():
    rows = [dict(round=1, presses=int(i>0), hits=int(i>0), ready=True, changed=i>0,
                 pixels=dict(sha256=str(i)*64, colors=55, nonUniform=True)) for i in range(5)]
    return dict(ok=True, accepted=False, origin="offline-https",
                viewport=dict(width=1366, height=768), actions=3, assertions=0, transitions=0,
                steps=[dict(action="down", changed=True), dict(action="move", changed=True),
                       copy.deepcopy(RELEASE), dict(action="cool", changed=True,
                                                    coolingWait=SAMPLE.copy())],
                frames=5, sha256=[str(i)*64 for i in range(5)],
                surfaceFrames=rows, surface=stage.summary(rows))


class CoolingPlan(unittest.TestCase):
    def valid(self, steps, **flags):
        browser.validate_plan(plan(steps), **dict({"numeric_surface": True, "thermal": True},
                                                  **flags))

    def test_closed_pair_and_old_plan(self):
        req = request()
        h.validate(req)
        for p, goal in zip(req["plans"], (64, 74), strict=True):
            p["steps"] = [DOWN, MOVE, dict(HOT, thermalTarget=goal), COOL, DOWN, MOVE, HOT]
        original = copy.deepcopy(req)
        h.validate(req)
        self.assertEqual(req, original)
        for change in ("legacy", "size", "only", "surface", "twice"):
            invalid = copy.deepcopy(req)
            plans = invalid["plans"]
            if change == "legacy":
                plans[0]["steps"].remove(COOL)
            elif change == "size":
                plans[1] = plans[0]
            elif change == "only":
                plans.pop()
            elif change == "surface":
                del invalid["surface"]["thermal"]
            else:
                plans[0]["steps"].append(COOL)
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(invalid)

    def test_only_one_fixed_wait_after_matching_up(self):
        for goal in (28, 63, 64, 74, 75, 92):
            self.valid([DOWN, dict(HOT, thermalTarget=goal)])
        self.valid([DOWN, dict(action="up", settleReadout=True)], thermal=False)
        self.valid([*STEPS, dict(action="assert", selector="#reading"), DOWN, HOT])
        wait = dict(action="wait", selector="#reading")
        for steps in (
            [COOL], [DOWN, COOL, HOT], [DOWN, HOT, wait, COOL], [DOWN, HOT, DOWN, COOL, HOT],
            [*STEPS, COOL], [*STEPS, DOWN, HOT, COOL], [DOWN, HOT, dict(COOL, ms=8000)],
            [DOWN, HOT, dict(COOL, selector="#reading")], [DOWN, dict(action="up"), COOL],
            [DOWN, dict(action="up", settleReadout=True), COOL],
            [*STEPS, dict(action="assert", selector="#reading", transition=True)],
            [*STEPS, dict(action="assert", selector="#reading",
                          textSha256="a"*64, textTransition=True)],
        ):
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                self.valid(steps)
        for invalid in [dict(thermalTarget=goal) for goal in (63, 75, True, 64.0, "70")] + [
            dict(stateSha256="A"*64), dict(stateSha256="h"*64), dict(settleReadout=1),
            dict(settleReadout=False), dict(extra=True),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.valid([DOWN, dict(HOT, **invalid), COOL])
        for flags in [dict(thermal=False), dict(numeric_surface=False), dict(survey=True),
                      dict(touch={}), dict(dial=True)]:
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                self.valid(STEPS, **flags)
        # Only the fixed monitor owns the extra timeout. No new ordinary wait allowance.
        self.valid([*STEPS] + [DOWN, HOT]*3)
        with self.assertRaisesRegex(ValueError, "LIMIT"):
            self.valid([*STEPS] + [DOWN, HOT]*4)

    def test_cooling_is_a_sample_only_and_cannot_migrate_to_other_steps(self):
        def verify(view):
            h.check_view(view, plan(), surface=True, thermal=True)

        verify(receipt())
        for change in ("actions", "assertions", "missing", "moved", "partial", "old", "extra"):
            view = receipt()
            steps = view["steps"]
            if change in ("actions", "assertions"):
                view[change] += 1
            elif change == "missing":
                del steps[3]["coolingWait"]
            elif change == "moved":
                steps[2]["coolingWait"] = steps[3].pop("coolingWait")
            elif change == "partial":
                steps[3]["coolingWait"]["cooled"] = False
            elif change == "old":
                del steps[2]["readoutWait"]["thermalMatched"]
            else:
                steps[3]["coolingWait"]["raw"] = 70
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(view)
        for code in cooling.CODES:
            verify(dict(ok=False, code=code))
            with self.assertRaises(ValueError):
                h.check_view(dict(ok=False, code=code), plan(STEPS[:-1]),
                             surface=True, thermal=True)
        with self.assertRaises(ValueError):
            verify(dict(ok=False, code="COOLING_UNKNOWN"))

    def test_original_hot_receipt_needs_no_cooling_sample(self):
        view = receipt()
        view["steps"].pop()
        view["surfaceFrames"].pop()
        view["surface"] = stage.summary(view["surfaceFrames"])
        view["sha256"].pop()
        view["frames"] -= 1
        h.check_view(view, plan(STEPS[:-1]), surface=True, thermal=True)
        view["steps"][2]["coolingWait"] = SAMPLE
        with self.assertRaises(ValueError):
            h.check_view(view, plan(STEPS[:-1]), surface=True, thermal=True)

    def test_second_empty_press_cannot_borrow_an_earlier_hit(self):
        rows = receipt()["surfaceFrames"]
        steps = [DOWN, MOVE, HOT, *STEPS]
        extended = rows[:-1] + [dict(r, presses=2, hits=2) for r in rows[1:]]
        self.assertTrue(stage.cooling_hit(steps, 6, extended[:-1]))
        self.assertFalse(stage.cooling_hit(steps, 6, extended[:-1], after=True))
        self.assertTrue(stage.cooling_hit(steps, 6, extended, after=True))
        stage.check_rows(extended, steps)
        for r in extended[4:]:
            r["hits"] = 1
        self.assertFalse(stage.cooling_hit(steps, 6, extended))
        with self.assertRaises(ValueError):
            stage.check_rows(extended, steps)
        # Numeric samples with no cooling step keep their historical contract.
        stage.check_rows(extended[:-1], steps[:-1])
        for change in [dict(ready=False, changed=False), dict(round=2), dict(presses=2)]:
            modified = copy.deepcopy(rows)
            modified[-1].update(change)
            with self.assertRaises(ValueError):
                stage.check_rows(modified, STEPS)


class PassiveWait(unittest.IsolatedAsyncioTestCase):
    async def test_uses_fixed_promise_and_forwards_only_the_accepted_row(self):
        evaluate = AsyncMock(return_value=SAMPLE)
        status = AsyncMock(return_value=COUNTS)
        deadlines = []

        async def observed(awaitable, timeout):
            deadlines.append(timeout)
            return await awaitable

        with patch.object(browser.asyncio, "wait_for", observed):
            self.assertIs(await browser._wait_cooling(evaluate, status, RELEASE), SAMPLE)
        evaluate.assert_awaited_once_with(cooling.expression(), await_promise=True)
        self.assertEqual(deadlines, [40])
        self.assertEqual(status.await_count, 2)

    async def test_monitor_rejections_are_closed_and_no_retry(self):
        for result, reason in [*((code, code) for code in cooling.CODES),
                               ("sensitive", "MONITOR"), (dict(SAMPLE, frames=True), "MONITOR"),
                               (TimeoutError(), "COOLING_TIMEOUT")]:
            evaluate = AsyncMock(return_value=result)
            if isinstance(result, Exception):
                evaluate.side_effect = result
            status = AsyncMock(return_value=COUNTS)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "^"+reason+"$"):
                await browser._wait_cooling(evaluate, status, RELEASE)
            self.assertEqual(evaluate.await_count, 1)
            self.assertEqual(status.await_count, 2)

    async def test_bad_previous_frame_or_input_during_wait(self):
        evaluate = AsyncMock(return_value=SAMPLE)
        with self.assertRaisesRegex(ValueError, "COOLING_START"):
            await browser._wait_cooling(evaluate, AsyncMock(), HOT)
        evaluate.assert_not_awaited()
        for key in COUNTS:
            status = AsyncMock(side_effect=[COUNTS, dict(COUNTS, **{key: COUNTS[key]+1})])
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "COOLING_UNSTABLE"):
                await browser._wait_cooling(evaluate, status, RELEASE)


if __name__ == "__main__":
    unittest.main()
