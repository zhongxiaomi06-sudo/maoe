"""Only generated fixtures. The optional vendor tree is verified by the original linker."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_terrain as terrain  # noqa: E402

h, probe, world = terrain.h, terrain.probe, terrain.world
ROLES = ["size", "World", "start"]
SCRIPTS = {"host": b"/* inert */", "mesh": b"/* a */", "detail": b"/* b */"}
RELEASE, EARLIER = "1"*40, "2"*40
SAMPLE = dict(ready=True, closed=True, pool=2, sent=6, received=3,
              detailSent=0, detailReceived=0, requests=5, visible=1, hidden=1,
              vertices=3, triangles=1, bytes=120)
LIB = os.getenv("MAOE_PINNED_LIBRARY")


class Limits(unittest.TestCase):
    def test_result(self):
        probe.validate(SAMPLE)
        probe.validate(dict(SAMPLE, pool=4, requests=7, detailSent=12, detailReceived=10))
        for invalid in [dict(pool=1, requests=4), dict(pool=5, requests=8),
                        dict(sent=4097), dict(received=7), dict(visible=False), dict(hidden=-1),
                        dict(visible=0), dict(ready=1), dict(closed=False), dict(vertices=4),
                        dict(bytes=119), dict(bytes=192*1024**2+1), dict(triangles=0),
                        dict(vertices=2), dict(detailReceived=1), dict(requests=3), dict(extra=True)]:
            with self.assertRaisesRegex(ValueError, 'TERRAIN_RECEIPT'):
                probe.validate({**SAMPLE, **invalid})

    def test_prepare_and_policy(self):
        digests = h.fingerprint(SCRIPTS)
        args = [SCRIPTS, digests, ROLES, "0"*48, probe.observer_digest()]
        script, urls, html, headers = probe._prepare(*args)
        self.assertIn("'SharedWorker'", script)
        self.assertNotIn("'Worker','SharedWorker'", script)
        self.assertIn("integrity=", html)
        csp = headers["Content-Security-Policy"]
        self.assertIn("worker-src " + " ".join(urls) + ";", csp)
        self.assertIn("connect-src 'none'", csp)
        for v in ("unsafe", "'self'", "blob:", "data:"):
            self.assertNotIn(v, csp)
        for i, value in enumerate([dict(SCRIPTS, other=b'bad'), dict(digests, host="a"*64),
                                   ["a", "a", "a"], "nan", "0"*64]):
            invalid = args.copy()
            invalid[i] = value
            with self.assertRaises(ValueError):
                probe._prepare(*invalid)

    def test_worker_align(self):
        def source(entry):
            return dict(entry=entry, digest=h.sha(b'q'), bytes=1,
                        sha256={k: h.sha(k.encode()) for k in (entry, "y", "z")})
        files = {"src/"+k: k for k in ("x", "y", "z")}
        o = dict(mesh="src/x", files=files, history=dict(mesh=source("x")))
        with patch.object(terrain.thread, "compile_worker", return_value=b'q') as compile_pipe:
            self.assertEqual(terrain._worker(o, "mesh"), b'q')
            self.assertEqual(compile_pipe.call_args.args[1], {k: k for k in "xyz"})
            with self.assertRaisesRegex(ValueError, "TERRAIN_PATH"):
                terrain._worker(dict(o, mesh="src/lib/x"), "mesh")
            with self.assertRaisesRegex(ValueError, "TERRAIN_FILES"):
                terrain._worker(dict(o, files=dict(files, **{"src/x": "bad"})), "mesh")
            compile_pipe.return_value = b'x'
            with self.assertRaisesRegex(ValueError, "TERRAIN_WORKER"):
                terrain._worker(o, "mesh")


class JoinedLedger(unittest.TestCase):
    def test_start_and_audit_from_real_module_receipt(self):
        # Do not stub the historical report. A manifest field available only
        # in the module loader must never be needed in its public receipt.
        body = b"/* synthetic */\n})();\n"
        digest = h.sha(body)
        host = dict(hostSha256=digest, bytes=len(body), binding="1"*64, original={})
        payload = h.canonical(dict(script=body.decode(), roles=ROLES))
        pipe = subprocess.CompletedProcess([], 0, stdout=payload)
        identity = Mock(return_value=dict(binding="4"*64, patches=[]))
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td).resolve()
            self.enterContext(patch.object(h.lab, "node", return_value="/fixture"))
            self.enterContext(patch.object(world.subprocess, "run", return_value=pipe))
            load = self.enterContext(patch.object(world.probe, "run",
                                                  AsyncMock(return_value=world.probe._SUCCESS)))
            self.enterContext(patch.object(terrain.trial, "_history"))
            self.enterContext(patch.object(terrain, "assemble",
                                           return_value=(SCRIPTS, ROLES, "0"*48)))
            run = self.enterContext(patch.object(probe, "run", AsyncMock(return_value=SAMPLE)))

            def previous(**kw):
                return world.handoff(folder, "example", EARLIER, dict(host=host, **kw),
                                     Mock(), identity)

            old = previous(confirm=previous()["seal"])
            self.assertNotIn("sha256", old)
            height = dict(host=host, name="u", caller="PRIVATE", sha256="3"*64, pins=[])
            req = dict(height=height, proof="b"*64, loadRelease=EARLIER, loadSeal=old["seal"])
            identity.reset_mock()

            def start(**kw):
                return terrain.handoff(folder, "example", RELEASE, dict(req, **kw),
                                       Mock(), identity)

            with self.assertRaisesRegex(ValueError, "HOST_CHANGED"):
                start(height=dict(height, host=dict(host, hostSha256="e"*64)))
            seal = start()["seal"]
            run.assert_not_called()
            result = start(confirm=seal)
            root = folder / "helmet" / "terrains"
            expected = h.sha(h.canonical(["example", RELEASE, digest])) + ".claim"
            self.assertEqual((root / expected).read_text(), seal)
            self.assertEqual(result["status"], "observed")
            self.assertEqual(start(audit=seal), dict(result, readOnly=True))
            alternate = start(proof="8"*64)["seal"]
            self.assertNotEqual(alternate, seal)
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                start(confirm=alternate, proof="8"*64)
            self.assertEqual(sum(c.args[1] for c in identity.call_args_list), 1)
            load.assert_awaited_once()
            run.assert_awaited_once()


class Ledger(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        (self.folder / "helmet").mkdir(mode=0o700)
        self.req = dict(loadRelease=EARLIER, loadSeal="a"*64, proof="b"*64,
                        height=dict(host={"hostSha256": "f"*64}, name="u", caller="PRIVATE",
                                    sha256="3"*64, pins=[]))
        self.bind = Mock(return_value=dict(binding="4"*64, patches=[]))
        self.prior = dict(status="observed", verified=True, readOnly=True, seal="a"*64)
        self.history = self.enterContext(patch.object(terrain.trial, "_history"))
        self.audit = self.enterContext(patch.object(world, "handoff", return_value=self.prior))
        self.pack = self.enterContext(patch.object(terrain, "assemble",
                                                  return_value=(SCRIPTS, ROLES, "0"*48)))
        self.run_probe = self.enterContext(patch.object(probe, "run", AsyncMock(return_value=SAMPLE)))

    def send(self, **changes):
        return terrain.handoff(self.folder, "example", RELEASE, {**self.req, **changes},
                               Mock(), self.bind)

    def test_history(self):
        for bad in [dict(confirm="1"*64, audit="1"*64), dict(options={}),
                    dict(height={"script": "bad"}), dict(proof="f")]:
            with self.assertRaises(ValueError):
                self.send(**bad)
        self.pack.assert_not_called()
        for bad in [dict(status="blocked"), dict(seal="3"*64), dict(readOnly=False)]:
            self.audit.return_value = dict(self.prior, **bad)
            with self.assertRaisesRegex(ValueError, "TERRAIN_HISTORY"):
                self.send()
        self.pack.assert_not_called()
        self.run_probe.assert_not_called()

    def test_success_and_read_only(self):
        summary = self.send()
        self.assertEqual(summary["status"], "preview")
        self.assertFalse(any((self.folder / "helmet").iterdir()))
        self.history.assert_called_once_with(EARLIER, RELEASE)
        self.assertEqual(self.audit.call_args.args[3], {"host": self.req["height"]["host"], "audit": "a"*64})
        self.run_probe.assert_not_called()
        seal = summary["seal"]
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(confirm=seal, proof="c"*64)
        result = self.send(confirm=seal)
        self.assertFalse(result["readOnly"])
        self.assertEqual(result["sample"], SAMPLE)
        self.assertFalse(result["accepted"])
        self.assertEqual(dict(result, readOnly=True), self.send(audit=seal))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run_probe.assert_awaited_once()
        self.assertEqual(sum(c.args[1] for c in self.bind.call_args_list), 1)
        for item in (self.folder / "helmet").rglob("*"):
            if item.is_file():
                self.assertNotIn(b"PRIVATE", item.read_bytes())
                self.assertNotIn(b"inert", item.read_bytes())
        report = self.folder / "helmet" / "terrains" / seal / "report.json"
        raw = report.read_bytes().replace(b'"closed":true', b'"closed":false')
        report.write_bytes(raw)
        report.with_name("receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "TERRAIN_RECEIPT"):
            self.send(audit=seal)

    def test_failure(self):
        self.run_probe.side_effect = RuntimeError("PRIVATE")
        seal = self.send()["seal"]
        failure = self.send(confirm=seal)
        self.assertEqual(failure["status"], "blocked")
        self.assertEqual(failure["code"], "TERRAIN_BROWSER")
        self.assertEqual(dict(failure, readOnly=True), self.send(audit=seal))
        self.run_probe.assert_awaited_once()

    def test_drift(self):
        seal = self.send()["seal"]
        self.bind.side_effect = lambda _, on: dict(binding=("5" if on else "4")*64, patches=[])
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(confirm=seal)
        self.run_probe.assert_not_called()


@unittest.skipUnless(LIB, "requires pinned library")
class Offline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        js = """import {example} from './tools/helmet-terrain-fixture.mjs';
        process.stdout.write(JSON.stringify(example()));"""
        p = subprocess.run([h.lab.node(h.lab.ROOT), "--input-type=module", "-e", js],
                           capture_output=True, timeout=480, cwd=h.lab.ROOT,
                           env=dict(HOME="/dev/null", PATH="/usr/bin:/bin", MAOE_PINNED_LIBRARY=LIB))
        h.check(not p.returncode and not p.stderr, "FIXTURE")
        request = json.loads(p.stdout, object_pairs_hook=h.unique)
        cls.scripts, cls.roles, cls.point = terrain.assemble(**request)
        original = cls.scripts["host"].replace(terrain._BRIDGE, b"")
        h.check(h.sha(original) == request["height"]["host"]["hostSha256"], "RESTORE")

    def test_world(self):
        out = asyncio.run(probe.run(self.scripts, h.fingerprint(self.scripts), self.roles,
                                    self.point, probe.observer_digest()))
        self.assertEqual(out["visible"], out["pool"])
        self.assertEqual(out["triangles"], out["pool"])
        self.assertEqual(out["detailReceived"], 1)
        self.assertEqual(out["vertices"], 3*out["pool"])
        self.assertEqual(out["received"], out["pool"])

    def test_idle_detail(self):
        body = self.scripts["host"]
        self.assertEqual(body.count(b"extra.postMessage(arg.x);"), 1)
        scripts = dict(self.scripts, host=body.replace(b"extra.postMessage(arg.x);", b"resolve(1);"))
        out = asyncio.run(probe.run(scripts, h.fingerprint(scripts), self.roles, self.point,
                                    probe.observer_digest()))
        self.assertEqual(out["detailSent"], 0)
        self.assertTrue(out["closed"])

    def test_reject(self):
        async def exercise():
            async with probe.desktop._browser(raster_2d=True) as browser:
                for old, new, code in (
                    (b"extra.postMessage(arg.x);", b"new Worker('wrong.js');", "ORDER"),
                    (b"world.group.add(", b"world.group.visible=false;world.group.add(", "GROUP"),
                    (b"data.normal,", b"data.normal.slice(),", "ORIGIN"),
                    (b"g.computeBoundingSphere();", b"g.boundingSphere=null;", "BOUNDS"),
                    (b"g.computeBoundingSphere();", b"g.computeBoundingSphere();data.index[1]=99;", "INDEX"),
                    (b"g.computeBoundingSphere();", b"g.computeBoundingSphere();data.normal[1]=NaN;", "NUMBER"),
                ):
                    with self.subTest(code=code):
                        body = self.scripts["host"]
                        self.assertIn(old, body)
                        scripts = dict(self.scripts, host=body.replace(old, new))
                        with self.assertRaisesRegex(ValueError, "^TERRAIN_"+code+"$"):
                            await asyncio.wait_for(probe._drive(
                                browser, scripts, h.fingerprint(scripts), self.roles, self.point,
                                probe.observer_digest()), timeout=110)
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
