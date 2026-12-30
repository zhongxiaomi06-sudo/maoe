"""Regression checks for one-shot, browser-only evidence. Disposable data only."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_clock as clock  # noqa: E402
import helmet_glb_image_test as fixture  # noqa: E402

h = clock.h
SIZES = ((32, 24), (48, 36))


def images(size):
    w, height = size
    return [fixture.png(w, height, middle=fixture.chunk(
        b"IDAT", zlib.compress((b"\x00" + bytes([i]) * (3*w)) * height))) for i in range(17)]


class Independent(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Path(tmp).resolve()
        self.base = self.store / "helmet"
        self.base.mkdir(mode=0o700)
        self.root = self.base / clock._SCOPE
        self.guard = Mock()
        self.pipe = Mock(return_value=dict(binding="c"*64, patches=[]))
        self.input = dict(mode="controlled", trial="d"*64, request=dict(original={}))
        self.enterContext(patch.object(clock.driver, "SIZES", SIZES))
        self.verify = self.enterContext(patch.object(clock.origin, "verify", return_value=(
            {"index.html": b"test"}, dict(seal="e"*64, observation="f"*64, files={},
                                          zip="a"*64, bytes=1))))
        self.courses = [dict(level=i, frames=45, releases=[-29]) for i in range(1, 9)]
        self.read = self.enterContext(patch.object(clock.parent, "routes", return_value=self.courses))
        self.ok = [dict(stage="CLOSE", level=1, index=0, verified=8,
                        latest=[14, 234, 220], logs=[[[14, 234, 220]] for _ in range(8)],
                        pictures=images(size)) for size in SIZES]
        self.run = self.enterContext(patch.object(clock.driver, "run", AsyncMock(return_value=self.ok)))

    def send(self, **kw):
        return clock.handoff(self.store, "test", "b"*40, dict(self.input, **kw), self.guard, self.pipe)

    def test_round_trip_and_replay_protection(self):
        p = self.send()
        self.assertFalse(self.root.exists())
        self.assertFalse(p["executed"])
        self.assertEqual(p["keys"], 8)
        seal = p["seal"]
        actual = self.send(confirm=seal)
        self.assertEqual(actual["status"], "observed")
        self.assertTrue(actual["verified"] and actual["current"] and actual["executed"])
        self.assertEqual([x["trustedKeys"] for x in actual["views"]], [16, 16])
        self.assertEqual([x["frames"] for x in actual["views"]], [17, 17])
        self.assertFalse(actual["accepted"] or actual["rightsVerified"])
        folder = self.root / seal
        before = {p: p.stat() for p in folder.iterdir()}
        checked = self.send(audit=seal)
        self.assertTrue(checked["readOnly"] and not checked["executed"])
        self.assertEqual(checked["receipt"], actual["receipt"])
        self.assertEqual({p: p.stat() for p in folder.iterdir()}, before)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()
        self.assertEqual([c.args[1] for c in self.pipe.call_args_list].count(True), 1)

    def test_realtime_not_clocked_and_input_is_not_an_operation_plan(self):
        seal = self.send()["seal"]
        with self.assertRaisesRegex(ValueError, "CLOCK_REQUEST"):
            self.send(steps=[])
        with self.assertRaisesRegex(ValueError, "CLOCK_REQUEST"):
            self.send(confirm=seal, audit=seal)
        with self.assertRaisesRegex(ValueError, "CLOCK_CHANGED"):
            self.send(mode="realtime", confirm=seal)
        self.input["mode"] = "realtime"
        for row in self.ok:
            row.update(level=2, index=1, verified=1, latest=[18, 242, 224],
                       logs=[[[18, 242, 224]]], pictures=row["pictures"][:1])
        fresh = self.send()
        self.assertEqual(fresh["keys"], 1)
        actual = self.send(confirm=fresh["seal"])
        self.assertEqual(actual["status"], "observed")
        self.assertFalse(actual["views"][1]["replay"])
        self.assertEqual(self.send(audit=fresh["seal"])["receipt"], actual["receipt"])

    def test_partial_and_terminal_failure_never_grant_replay(self):
        seal = self.send()["seal"]
        self.ok[1].update(stage="JUMP", level=4, index=1, verified=3,
                          logs=self.ok[1]["logs"][:3], pictures=self.ok[1]["pictures"][:8],
                          code="CLOCK_LAUNCH")
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["views"][1]["frames"], 8)
        self.assertNotIn("completed", result["views"][1])
        self.assertEqual(self.send(audit=seal)["views"], result["views"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()

    def test_verified_prefix_survives_failure_and_cannot_prove_completion(self):
        self.courses[0].update(frames=200, releases=[-29, 179])
        state = dict(self.ok[0], level=1, index=2, verified=1, stage="JUMP",
                     logs=[[[14, 234, 220]]], pictures=[], code="CLOCK_LAUNCH")
        row = clock._row(SIZES[0], state, self.courses, "controlled")
        self.assertEqual(row["logs"], state["logs"])
        with self.assertRaisesRegex(ValueError, "CLOCK_RECORD"):
            clock._row(SIZES[0], dict(state, verified=2), self.courses, "controlled")
        del state["code"]
        with self.assertRaisesRegex(ValueError, "CLOCK_KEYS"):
            clock._row(SIZES[0], state, self.courses, "controlled")

    def test_only_later_levels_allow_airborne_spawn(self):
        row = dict(ok=True, ready=True, button="next", clicks=2, visible=True, level="2",
                   round="3", selected=[False, True]+[False]*6, log=[], long="0", short="0",
                   jump="0", cleared="1", stamps=[True]+[False]*7, phase="空中", status="", next="")
        clock.driver._check(row, self.courses[1], 0, "next", 2, True)
        row.update(level="1", round="2", selected=[True]+[False]*7, cleared="0", stamps=[False]*8)
        with self.assertRaisesRegex(ValueError, "CLOCK_START"):
            clock.driver._check(row, self.courses[0], 0, "next", 2, True)

    def test_manifest_binding_and_space(self):
        seal = self.send()["seal"]
        self.courses[0]["releases"] = [-31]
        with self.assertRaisesRegex(ValueError, "CLOCK_CHANGED"):
            self.send(confirm=seal)
        self.courses[0]["releases"] = [-29]
        with patch.object(clock.os, "statvfs", return_value=Mock(f_bavail=1, f_frsize=4096)):
            with self.assertRaisesRegex(ValueError, "CLOCK_SPACE"):
                self.send(confirm=seal)
        self.run.assert_not_awaited()
        self.assertFalse(list(self.root.iterdir()))

    def test_modified_archive_during_test_keeps_claim_and_denies_marker(self):
        seal = self.send()["seal"]
        f, m = self.verify.return_value
        self.verify.side_effect = [(f, m), (dict(f, extra=b"x"), m)]
        with self.assertRaisesRegex(ValueError, "CLOCK_CHANGED"):
            self.send(confirm=seal)
        self.assertEqual(len(list(self.root.glob("*.claim"))), 1)
        self.assertFalse(list(self.root.glob("*.done")))

    def test_hashing_new_times_or_images_again_cannot_grant_success(self):
        seal = self.send()["seal"]
        self.send(confirm=seal)
        folder = self.root / seal
        report = folder / "report.json"
        data = json.loads(report.read_bytes())

        def update(changed):
            raw = h.canonical(changed)
            report.write_bytes(raw)
            (folder / "receipt.sha256").write_bytes(h.sha(raw).encode())
        altered = deepcopy(data)
        altered["views"][0]["logs"][6][0][1] += 1
        update(altered)
        with self.assertRaisesRegex(ValueError, "CLOCK_OFFSET"):
            self.send(audit=seal)
        altered = deepcopy(data)
        altered["views"][0]["verified"] = True
        update(altered)
        with self.assertRaisesRegex(ValueError, "CLOCK_RECORD"):
            self.send(audit=seal)
        update(data)
        (folder / "32-5.png").write_bytes(self.ok[0]["pictures"][3])
        with self.assertRaisesRegex(ValueError, "CLOCK_FRAMES"):
            self.send(audit=seal)
        (folder / "32-5.png").write_bytes(self.ok[0]["pictures"][5])
        next(self.root.glob("*.done")).write_bytes(b"f"*64)
        with self.assertRaisesRegex(ValueError, "CLOCK_DONE"):
            self.send(audit=seal)


class MultiJump(unittest.TestCase):
    def test_signed_sequence_hits_exact_ticks_even_after_a_long_wait(self):
        import asyncio
        import helmet_illustrated_finish_test as finish

        # Failure on even a one-tick drift. Exercise a short and a long hold
        # after a prior landing, a noninteger millisecond boundary and resets.
        core = finish.base.sim.CORE.replace(b's.ground=-1;', b'''
          const tick=Math.round(120*s.time);
          if(!((tick===29&&action==="L"&&s.x===0)||
               (tick===179&&action==="S"&&s.x===1)||
               (tick===382&&action==="L"&&s.x===2)))throw Error("tick");
          s.x+=1;
          s.ground=-1;
        ''').replace(b's.ground=0;',b'''
          if(s.x===3){s.status="won";return ["goal"]}
          s.ground=0;
        ''')
        fixture_case = finish.base.Setup()
        self.addCleanup(fixture_case.doCleanups)
        with patch.object(finish.base.sim, "CORE", core), patch.object(finish.base, "RENDER", finish.RENDER):
            fixture_case.setUp()
        files, _, _ = finish.base.page.assemble(fixture_case.store, fixture_case.req)
        courses = [dict(level=i, frames=383, releases=[-29, 179, -382]) for i in range(1, 9)]
        states = asyncio.run(clock.driver.run(files, courses, "controlled"))
        for size, state in zip(clock.driver.SIZES, states, strict=True):
            row = clock._row(size, state, courses, "controlled")
            self.assertNotIn("code", row, (row.get("code"), row["level"], row["index"]))
            self.assertEqual(row["verified"], 24)
            self.assertEqual(row["completed"], 8)
            self.assertEqual(row["trustedKeys"], 48)


if __name__ == "__main__":
    unittest.main()
