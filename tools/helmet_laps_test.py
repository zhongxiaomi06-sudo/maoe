"""Clock and receipt boundaries for the two measured, compact scene laps."""

import asyncio
import copy
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_browser as b  # noqa: E402
import helmet_compact_test as compact  # noqa: E402


def refusal(index=10, action="drag", phase="DISPATCH", source="VIEW"):
    return dict(ok=False, code="CANVAS_INPUT_TIMEOUT", failedStep=index, failedAction=action,
                failedPhase=phase, timeoutSource=source)


class Laps(unittest.TestCase):
    setUp = compact.Compact.setUp
    view = compact.Compact.view
    prepare = compact.Compact.prepare
    prepare_home = compact.Compact.prepare_home
    handoff = compact.Compact.handoff
    run_fixture = compact.Compact.run_fixture

    def check(self, view, timed=True):
        h.check_view(view, self.plan, touch=True, transition=self.t, timed_laps=timed)

    def test_clock_only_on_valid_compact_route(self):
        self.assertTrue(b.compact_laps(self.plan, self.req["touch"]))
        self.assertFalse(b.compact_laps(self.full["plans"][0], self.req["touch"]))
        self.assertFalse(b.compact_laps(self.plan, None))
        for key in ("cook", "vessel"):
            touch = copy.deepcopy(self.req["touch"])
            del touch["transition"][key]
            with self.assertRaises(ValueError):
                h.validate({**self.req, "touch": touch})
        for i in (0, 23, 26, 52):
            plan = copy.deepcopy(self.plan)
            plan["steps"][i] = {"action": "wait", "selector": "#other"}
            with self.assertRaises(ValueError):
                b.compact_laps(plan, self.req["touch"])

    def test_first_lap_must_be_complete(self):
        def gate(view, n=27):
            b._check_first_lap(self.plan["steps"], self.t, view["steps"][:26],
                               [b"x"]*n, view["touchFrames"][:27])

        gate(self.view())
        for n in (26, 28):
            with self.assertRaises(ValueError):
                gate(self.view(), n)
        for i, change in ((8, dict(inlineReading=False)), (3, dict(observedFrames=89)),
                          (25, dict(textMatched=False)), (0, dict(changed=True))):
            view = self.view()
            view["steps"][i].update(change)
            with self.assertRaises(ValueError):
                gate(view)
        for i, change in ((16, dict(washMs=0)), (25, dict(cookMs=0)), (26, dict(stage=11)),
                          (26, dict(pixels=dict(nonUniform=False, colors=1, sha256="0"*64)))):
            view = self.view()
            view["touchFrames"][i].update(change)
            with self.assertRaises(ValueError):
                gate(view)

    def test_deadline_is_absolute_and_not_transferable(self):
        async def measured():
            loop = asyncio.get_running_loop()
            now = loop.time()
            with patch.object(loop, "time", return_value=now) as clock:
                laps = b._LapClock()
                async with laps.limit:
                    self.assertEqual(laps.limit.when(), now+180)
                    clock.return_value = now + 10
                    with self.assertRaises(ValueError):
                        laps.split(16200)
                    clock.return_value = now + 51
                    laps.split(16200)
                    self.assertEqual(laps.limit.when(), now+231)
                    with self.assertRaises(ValueError):
                        laps.split(16200)
                    clock.return_value = now + 230
                    self.assertEqual(laps.elapsed(), [51000, 179000])
                    clock.return_value = now + 232
                    with self.assertRaises(ValueError):
                        laps.elapsed()
                clock.return_value = now
                late = b._LapClock()
                async with late.limit:
                    clock.return_value = now + 181
                    with self.assertRaises(ValueError):
                        late.split(16200)
                    self.assertEqual(late.limit.when(), now + 180)

        asyncio.run(measured())

    def test_lap_audit_and_legacy(self):
        legacy = self.view()
        self.check(legacy, False)
        self.check(dict(ok=False, code="CANVAS_INPUT_TIMEOUT"), False)
        self.check(self.view(stop=8))
        timed = dict(legacy, lapMs=[110000, 180000])
        self.check(timed)
        for row, mode in ((legacy, True), (timed, False),
                          (dict(self.view(stop=8), lapMs=[70000, 80000]), True),
                          (dict(ok=False, code="CANVAS_INPUT_TIMEOUT"), True)):
            with self.assertRaises(ValueError):
                self.check(row, mode)
        for ms in ([True, 90000], [15000, 90000], [90000, 0], [180001, 90000],
                   [90000, 180001], [90000], [90000, 90000, 90000], [90000, 90000.0], None):
            with self.subTest(ms=ms), self.assertRaises(ValueError):
                self.check(dict(legacy, lapMs=ms))

    def test_input_location_and_invalid_metadata(self):
        for phase in ("ARM", "CHECK", "DISPATCH", "SETTLE", "INLINE_BEFORE"):
            self.check(refusal(phase=phase))
        self.check(refusal(27, "click", "DISPATCH", "INPUT"))
        for bad in (refusal(2, "assert"), refusal(1, "wait"), refusal(0, "click"),
                    refusal(27, "click", "INLINE_BEFORE"), refusal(10, "click"),
                    refusal(source="FRAME"), refusal(phase="CAPTURE"),
                    dict(refusal(), frames=0), dict(refusal(), selector="private")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check(bad)

    def test_mock_deadline_cancellation_and_no_stale_marker(self):
        from playwright.async_api import TimeoutError as InputTimeout

        async def simulate(native=False, final=None, stage="INPUT"):
            @asynccontextmanager
            async def session():
                try:
                    yield object()
                finally:
                    if final:
                        raise final

            async def observe(*args, **kw):
                kw["timing"][0] = stage
                try:
                    if native:
                        raise InputTimeout("private")
                    kw["laps"].limit.reschedule(asyncio.get_running_loop().time())
                    await asyncio.sleep(1)
                except (Exception, asyncio.CancelledError) as exc:
                    kw["location"]["_input"] = (10, "DISPATCH", exc)
                    raise

            with patch.object(b, "_browser", session), patch.object(b, "_observe", observe):
                return await b._run({}, self.view()["viewport"], self.plan["steps"],
                                    evidence=True, surface=self.req["touch"])

        for native in (True, False):
            self.assertEqual(asyncio.run(simulate(native)),
                             (refusal(source="INPUT" if native else "VIEW"), []))
            with self.assertRaisesRegex(ValueError, "^CANVAS_AFTER_CAPTURE_TIMEOUT$"):
                asyncio.run(simulate(native, stage="AFTER_CAPTURE"))
            with self.assertRaisesRegex(ValueError, "^POLICY_EXTERNAL$"):
                asyncio.run(simulate(native, b._RefusalError("POLICY_EXTERNAL")))
            with self.assertRaisesRegex(ValueError, "^BROWSER$"):
                asyncio.run(simulate(native, TimeoutError("unrelated")))

    def test_sealed_failure_locations_no_payload(self):
        expected = [refusal(), refusal(27, "click", "CHECK", "INPUT")]
        with patch.object(b, "observe_desktop", side_effect=[(r, []) for r in expected]):
            report = self.run_fixture("blocked")
        self.assertEqual(report["views"], expected)
        folder = self.store / "helmet" / "runs" / report["seal"]
        self.assertFalse(list(folder.glob("*.png")))
        info = h.json.loads((folder / "manifest.json").read_bytes())
        self.assertEqual(info["lapLimitMs"], 180000)
        path = folder / "report.json"
        raw = h.json.loads(path.read_bytes())
        raw["views"][0] = dict(ok=False, code="CANVAS_INPUT_TIMEOUT")
        path.write_bytes(h.canonical(raw))
        (folder / "receipt.sha256").write_bytes(h.sha(h.canonical(raw)).encode())
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            h.audit(self.store, "fixture", report["seal"])

    def test_legacy_compact_seal_still_audits(self):
        old = dict(ok=False, code="CANVAS_INPUT_TIMEOUT")
        with patch.object(b, "compact_laps", return_value=False), patch.object(
            b, "observe_desktop", return_value=(old, [])
        ):
            report = self.run_fixture("blocked")
        audit = h.audit(self.store, "fixture", report["seal"])
        self.assertTrue(audit["verified"])
        self.assertEqual(audit["views"], [old, old])
        preview = self.handoff()
        self.assertEqual(preview["sha256"], report["sha256"])
        self.assertNotEqual(preview["seal"], report["seal"])

    def test_real_timed_laps_and_replay_audit(self):
        report = self.run_fixture("observed")
        for row in report["views"]:
            self.assertEqual((row["frames"], row["actions"], row["assertions"]), (54, 31, 20))
            self.assertEqual(len(row["lapMs"]), 2)
            self.assertTrue(all(16000 <= ms <= 180000 for ms in row["lapMs"]))
        folder = self.store / "helmet" / "runs" / report["seal"]
        path = folder / "report.json"
        raw = h.json.loads(path.read_bytes())
        del raw["views"][0]["lapMs"]
        path.write_bytes(h.canonical(raw))
        (folder / "receipt.sha256").write_bytes(h.sha(h.canonical(raw)).encode())
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            h.audit(self.store, "fixture", report["seal"])


if __name__ == "__main__":
    unittest.main()
