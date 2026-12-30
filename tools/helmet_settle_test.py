"""Offline numeric surface readout settling, capture boundaries and receipt checks."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_surface_test as surface  # noqa: E402
import helmet_touch_test as touch  # noqa: E402

UP = dict(action="up", settleReadout=True)
ANIMATED = surface.SCENE.replace(b"score=advance(score,generation);draw()", b"""
    const end=performance.now()+650;
    function tick(){
        check();
        if(performance.now()<end){
            score=advance(score,generation);
            ctx.fillStyle=score%2?'#17426b':'#377467';
            ctx.fillRect(0,0,node.width/2,node.height);
            node.requestAnimationFrame(tick);
        }else{
            score=advance(0,generation)+0.375;
            draw();
        }
    }
    tick();
""")


def sequence(plan):
    drag = plan["steps"][2]
    down = dict(action="down", x=drag["x"], y=drag["y"])
    move = dict(action="move", x=drag["toX"], y=drag["toY"])
    return [down, move, UP.copy(), surface.reading("1.375", True), down.copy(), dict(action="up")]


class Settle(unittest.TestCase):
    handoff = surface.Surface.handoff

    def fixture(self, scene=ANIMATED):
        self.assertNotEqual(scene, surface.SCENE)
        surface.Surface.fixture(self, scene)
        for plan in self.req["plans"]:
            plan["steps"] = sequence(plan)

    def test_numeric_surface_only_and_full_deadline_reserved_before_execution(self):
        self.fixture()
        first, second = self.req["plans"]
        down, move, up = first["steps"][:3]

        def request(steps):
            return dict(self.req, plans=[dict(first, steps=steps), second])

        budget = [down, up] * 4 + [dict(action="wait", selector="#surface", ms=5000)]
        h.validate(request(budget))
        for invalid in (
            [up], [down, dict(up, ms=100)], [dict(down, settleReadout=True), up],
            [down, dict(move, settleReadout=True), up],
            [down, dict(action="keydown", key="Space"), up, dict(action="keyup", key="Space")],
            [dict(action="click", selector="#surface", settleReadout=True)],
            budget[:-1] + [dict(budget[-1], ms=5001)],
            *([down, dict(up, settleReadout=v)] for v in (False, None, 1, "true", {})),
        ):
            with self.subTest(steps=invalid), self.assertRaises(ValueError):
                h.validate(request(invalid))
        with self.assertRaises(ValueError):
            h.validate(dict(source="demo", plans=[first, second]))
        other = dict(self.req, touch=touch.TOUCH,
                     modules=dict(self.req["modules"], bindFactory=True))
        del other["surface"]
        with self.assertRaises(ValueError):
            h.validate(other)

    def test_two_viewports_settle_only_the_requested_release_and_audit_strictly(self):
        self.fixture()
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        proof = h.audit(self.store, "fixture", result["seal"])
        self.assertTrue(proof["verified"])
        self.assertFalse(proof["accepted"])
        for view, plan in zip(proof["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertEqual(view["textTransitions"], 1)
            steps = view["steps"]
            self.assertTrue(steps[3]["textMatched"])
            self.assertEqual([i for i, s in enumerate(steps) if "readoutWait" in s], [2])
            wait = steps[2]["readoutWait"]
            self.assertEqual(set(wait), {"elapsedMs", "quietMs", "frames"})
            self.assertTrue(all(type(n) is int for n in wait.values()))
            self.assertTrue(150 <= wait["quietMs"] <= wait["elapsedMs"] <= 10000)
            self.assertTrue(3 <= wait["frames"] <= 10000)
            for bad in (
                None, {}, dict(wait, quietMs=149), dict(wait, quietMs=wait["elapsedMs"] + 1),
                dict(wait, elapsedMs=10001), dict(wait, elapsedMs=float(wait["elapsedMs"])),
                dict(wait, frames=True), dict(wait, frames=2), dict(wait, frames=10001),
                dict(wait, extra=0),
            ):
                changed = deepcopy(view)
                changed["steps"][2]["readoutWait"] = bad
                with self.subTest(value=bad), self.assertRaises(ValueError):
                    h.check_view(changed, plan, surface=True)
            for index in (1, 2, 5):
                changed = deepcopy(view)
                if index == 2:
                    del changed["steps"][index]["readoutWait"]
                else:
                    changed["steps"][index]["readoutWait"] = wait
                with self.assertRaises(ValueError):
                    h.check_view(changed, plan, surface=True)

        folder = self.store / "helmet" / "runs" / result["seal"]
        report = json.loads((folder / "report.json").read_bytes())
        report["views"][0]["steps"][2]["readoutWait"]["quietMs"] = 149
        payload = h.canonical(report)
        (folder / "report.json").write_bytes(payload)
        (folder / "receipt.sha256").write_bytes(h.sha(payload).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, "fixture", result["seal"])

    def partial(self, code, phase):
        _, core = h.compile_modules(self.store, self.req, self.originals)
        files = h.combine(self.originals, [], self.req, core)
        plan = self.req["plans"][0]
        view, frames = h.browser.observe_desktop(
            files, plan, evidence=True, surface=surface.SURFACE
        )
        self.assertFalse(view["ok"])
        self.assertIs(view["partial"], True)
        self.assertEqual((view["code"], view["failedPhase"]), (code, phase))
        self.assertEqual((view["failedStep"], view["failedAction"]), (3, "up"))
        self.assertEqual([s["action"] for s in view["steps"]], ["down", "move"])
        self.assertEqual((view["frames"], len(frames), len(view["surfaceFrames"])), (3, 3, 3))
        self.assertEqual(view["sha256"], [h.sha(frame) for frame in frames])
        h.check_view(view, plan, surface=True)
        return view, plan

    def test_continuous_readout_timeout_keeps_prefix_and_binds_phase_and_plan(self):
        self.fixture(ANIMATED.replace(b"performance.now()+650", b"Infinity"))
        view, plan = self.partial("READOUT_TIMEOUT", "SETTLE_READOUT")
        for change in (dict(failedPhase="CAPTURE"), dict(failedAction="move"),
                       dict(failedStep=2), dict(partial=False), dict(code="READOUT_CHANGED")):
            with self.assertRaises(ValueError):
                h.check_view(dict(view, **change), plan, surface=True)
        ordinary = deepcopy(plan)
        del ordinary["steps"][2]["settleReadout"]
        with self.assertRaises(ValueError):
            h.check_view(view, ordinary, surface=True)
        with self.assertRaises(ValueError):
            h.check_view(dict(ok=False, code="READOUT_TIMEOUT"), plan, surface=True)
        with self.assertRaises(ValueError):
            h.check_view(view, plan, touch=True)

    def test_change_during_capture_after_settling_is_not_a_timeout(self):
        from playwright.async_api import Page

        self.fixture()
        original = Page.screenshot
        count = 0

        async def race(page, **kwargs):
            nonlocal count
            count += 1
            if count == 4:
                await page.evaluate("""()=>{
                  const out=document.getElementById('reading'), previous=out.textContent;
                  out.textContent='987654321';out.textContent=previous
                }""")
            return await original(page, **kwargs)

        with patch.object(Page, "screenshot", race):
            view, _ = self.partial("READOUT_CHANGED", "CAPTURE")
        self.assertEqual(count, 4)
        self.assertNotIn("987654321", str(view))


if __name__ == "__main__":
    unittest.main()
