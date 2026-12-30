"""Synthetic two-stage ledger and real isolated worker geometry tests."""

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_ground as module  # noqa: E402
import helmet_terrain_test as fixture  # noqa: E402

phase, t, h = module.ground, module.terrain, module.h
ROOT, OLD, NEW = "a"*40, "b"*40, "c"*40
CONTACT = dict(hit=True, above=True, upward=True, consistent=True)
OK = dict(fixture.SAMPLE, contact=CONTACT)
ANCHOR = b"return Object.freeze({Group:__maoeLinkTable[2].Group,"
SCRIPTS = dict(fixture.SCRIPTS, host=b"first:" + ANCHOR + b"last")


class Geometry(unittest.TestCase):
    def test_extension_only(self):
        wrapped = phase.link(SCRIPTS)
        self.assertEqual(SCRIPTS["mesh"], wrapped["mesh"])
        self.assertEqual(SCRIPTS["detail"], wrapped["detail"])
        self.assertEqual(wrapped["host"].count(b"__maoeGroundApi"), 1)
        self.assertEqual(wrapped["host"].split(b";\n")[-1], ANCHOR+b"last")
        for bad in (b"", ANCHOR*2, ANCHOR+b"__maoeGroundApi"):
            with self.assertRaisesRegex(ValueError, "GROUND_API"):
                phase.link(dict(SCRIPTS, host=bad))
        args = (wrapped, h.fingerprint(wrapped), fixture.ROLES, "0"*48)
        for ground, digest in ((False, phase.observer_digest()), (True, t.probe.observer_digest())):
            with self.assertRaisesRegex(ValueError, "TERRAIN_OBSERVER"):
                t.probe._prepare(*args, digest, ground=ground)
        init, _, _, headers = t.probe._prepare(*args, phase.observer_digest(), ground=True)
        self.assertIn('pin(HTMLCanvasElement.prototype,"getContext")', init)
        self.assertIn("connect-src 'none'", headers["Content-Security-Policy"])

    def test_shape(self):
        phase.validate(OK)
        phase.validate(dict(OK, contact=dict.fromkeys(CONTACT, False)))
        for obj in (fixture.SAMPLE, dict(OK, contact=[]), dict(OK, contact=dict(CONTACT, extra=1)),
                    dict(OK, contact=dict(CONTACT, hit=1)), dict(OK, contact=dict(CONTACT, hit=False)),
                    dict(OK, contact=dict(CONTACT, consistent=False)), dict(OK, closed=False)):
            with self.assertRaises(ValueError):
                phase.validate(obj)
        with self.assertRaisesRegex(ValueError, "TERRAIN_RECEIPT"):
            t.probe.validate(OK)


class History(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(home).resolve()
        self.hub = self.root / "helmet"
        self.hub.mkdir(mode=0o700)
        self.guard = Mock()
        self.bind = Mock(return_value=dict(binding="1"*64, patches=[]))
        host = dict(binding="4"*64, original={}, hostSha256=h.sha(b"original"), bytes=8)
        self.enterContext(patch.object(t.trial, "_history"))
        self.enterContext(patch.object(t.world, "compile_host", return_value=(b"original", fixture.ROLES)))
        self.load = self.enterContext(patch.object(t.world.probe, "run",
                                      AsyncMock(return_value=t.world.probe._SUCCESS)))
        self.enterContext(patch.object(t, "assemble", return_value=(SCRIPTS, fixture.ROLES, "0"*48)))
        self.run = self.enterContext(patch.object(t.probe, "run", AsyncMock(return_value=fixture.SAMPLE)))
        first = self.invoke(t.world, ROOT, dict(host=host))["seal"]
        self.invoke(t.world, ROOT, dict(host=host, confirm=first))
        self.base = dict(height=dict(host=host, name="N", caller="PRIVATE", sha256="9"*64, pins=[]),
                         proof="8"*64, loadRelease=ROOT, loadSeal=first)
        second = self.invoke(t, OLD, self.base)["seal"]
        self.invoke(t, OLD, dict(self.base, confirm=second))
        self.req = dict(self.base, terrainRelease=OLD, terrainSeal=second)
        self.run.reset_mock()
        self.run.return_value = OK
        self.bind.reset_mock()

    def invoke(self, target, release, req):
        return target.handoff(self.root, "demo", release, req, self.guard, self.bind)

    def send(self, **fields):
        return self.invoke(module, NEW, dict(self.req, **fields))

    def test_original_receipts_then_geometry(self):
        seal = self.send()["seal"]
        self.assertFalse((self.hub / "contacts").exists())
        result = self.send(confirm=seal)
        self.assertEqual(result["sample"], OK)
        self.assertTrue(result["current"] and result["verified"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["readOnly"])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()
        self.assertEqual(self.run.call_args.kwargs, {"ground": True})
        self.load.assert_awaited_once()
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        folder = self.hub / "contacts" / seal
        self.assertFalse(any(b"PRIVATE" in p.read_bytes() for p in folder.iterdir()))
        path = folder / "report.json"
        damaged = path.read_bytes().replace(b'"hit":true', b'"hit":false')
        path.write_bytes(damaged)
        (folder / "receipt.sha256").write_text(h.sha(damaged))
        with self.assertRaisesRegex(ValueError, "GROUND_SNAPSHOT"):
            self.send(audit=seal)

    def test_history_drift_fails_before_start(self):
        for bad in (dict(stage="custom"), dict(point=[0, 0, 0]), dict(terrainSeal="f"*64),
                    dict(loadSeal="4"*64), dict(terrainRelease="d"*40), dict(proof="3"*64),
                    dict(height=dict(self.base["height"], caller="DRIFT"))):
            with self.assertRaises(ValueError):
                self.send(**bad)
        with self.assertRaisesRegex(ValueError, "SCOPE"):
            self.invoke(t, NEW, self.req)
        with self.assertRaisesRegex(ValueError, "TERRAIN_HISTORY"):
            t._handoff(self.root, "demo", OLD, self.base, self.guard, self.bind, rebuild=True)
        legacy = self.hub / "terrains" / self.req["terrainSeal"]
        (legacy / "receipt.sha256").write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.run.assert_not_called()

    def test_failure_preserves_the_correct_phase(self):
        self.run.side_effect = ValueError("GROUND_NORMAL")
        seal = self.send()["seal"]
        self.assertEqual(self.send(confirm=seal)["code"], "GROUND_NORMAL")
        self.assertEqual(self.send(audit=seal)["status"], "blocked")
        self.run.assert_awaited_once()


@unittest.skipUnless(fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.Offline.setUpClass()
        cls.bound = phase.link(fixture.Offline.scripts)

    def test_exact_origin(self):
        r = asyncio.run(t.probe.run(self.bound, h.fingerprint(self.bound), fixture.Offline.roles,
                                    fixture.Offline.point, phase.observer_digest(), ground=True))
        self.assertEqual(r["contact"], dict(CONTACT, above=False))
        self.assertTrue(r["closed"])
        self.assertEqual(r["triangles"], r["pool"])


if __name__ == "__main__":
    unittest.main()
