"""Offline host handoff. Only synthetic modules and an explicitly pinned library."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_world_ready as world  # noqa: E402

h = world.h
LIBRARY = os.environ.get("MAOE_PINNED_LIBRARY")
ROLES = ["size", "World", "init"]
SUCCESS = dict(requests=2, workers=0, graphics=0, exports=3, fields=3, factoryArity=1,
               frozen=True, accessors=True, closed=True, called=False)
KEY = "synthetic"
RELEASE = "1"*40
IDENTITY = "2"*64
# This marker can only be returned by the simulated compile pipe below.
MARKER = b"/* ephemeral test marker */"


def example():
    """Recreate the two worker proofs and the independent host pin in memory."""
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute() and Path(LIBRARY).is_absolute(), "RUNTIME")
    js = b"""import {example} from './tools/helmet-host-load.test.mjs';
process.stdout.write(JSON.stringify(example()));"""
    result = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-"],
        input=js, cwd=h.lab.ROOT, capture_output=True, timeout=320,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin", "MAOE_PINNED_LIBRARY": LIBRARY})
    h.check(result.returncode == 0 and not result.stderr and
            0 < len(result.stdout) <= world.LIMIT, "FIXTURE")
    return json.loads(result.stdout, object_pairs_hook=h.unique)


class WorldReady(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.guard = Mock()
        self.bind = Mock(return_value=dict(binding=IDENTITY, patches=[]))
        self.spec = dict(original={}, binding="3"*64, hostSha256=h.sha(MARKER), bytes=len(MARKER))

    def send(self, **options):
        return world.handoff(self.store, KEY, RELEASE, {"host": self.spec, **options},
                             self.guard, self.bind)

    def assert_seal(self, preview):
        manifest = dict(schema=1, project=KEY, release=RELEASE, scope="module-load",
                        identity=IDENTITY, source=h.sha(h.canonical(self.spec)),
                        binding=self.spec["binding"], bytes=self.spec["bytes"],
                        sha256=self.spec["hostSha256"], names=h.sha(h.canonical(ROLES)))
        seal = h.sha(h.canonical(manifest))
        self.assertEqual(preview, dict(
            seal=seal, release=RELEASE, bytes=self.spec["bytes"], scope="module-load",
            privateOnly=True, modelCalls=0, accepted=False, submitted=False,
            status="preview", executed=False))
        self.assertEqual(list(self.store.iterdir()), [])
        self.assertFalse(any(call.args[1] for call in self.bind.call_args_list))
        return seal

    def test_envelope_and_identity_before_compile(self):
        with patch.object(world.subprocess, "run") as compiler, patch.object(world.probe, "run") as launch:
            for req in ({}, {"original": {}}, dict(host=self.spec, launch=True),
                        dict(host=self.spec, confirm="1"*64, audit="1"*64)):
                with self.assertRaisesRegex(ValueError, "^SCOPE$"):
                    world.handoff(self.store, KEY, RELEASE, req, self.guard, self.bind)
            self.bind.assert_not_called()
            for spec in (None, {}, dict(self.spec, script="unsafe"), dict(self.spec, binding=False),
                         dict(self.spec, hostSha256="A"*64), dict(self.spec, bytes=True),
                         dict(self.spec, bytes=0), dict(self.spec, bytes=16_000_001)):
                with self.assertRaises(ValueError):
                    self.send(host=spec)
            self.bind.return_value = dict(binding=IDENTITY, patches=[{}])
            with self.assertRaisesRegex(ValueError, "^BINDING$"):
                self.send()
            compiler.assert_not_called()
            launch.assert_not_called()
        self.assertEqual(list(self.store.iterdir()), [])

    def test_compiler_reply_is_pinned(self):
        def compile_reply(**replacement):
            data = dict(script=MARKER.decode(), roles=ROLES)
            data.update(replacement)
            return subprocess.CompletedProcess([], 0, stdout=h.canonical(data))

        with patch.object(world.subprocess, "run") as compiler, patch.object(world.probe, "run") as launch:
            compiler.return_value = compile_reply()
            self.assert_seal(self.send())
            for row in (dict(script=MARKER.decode()+" "), dict(script=MARKER.decode().upper()),
                        dict(extra=True), dict(roles=["size", "size", "init"]), dict(roles=ROLES[:2])):
                compiler.return_value = compile_reply(**row)
                with self.assertRaises(ValueError):
                    self.send()
            launch.assert_not_called()
        self.assertEqual(list(self.store.iterdir()), [])

    def test_stale_seal_and_changed_identity_do_not_start(self):
        with (patch.object(world, "compile_host", return_value=(MARKER, ROLES)),
              patch.object(world.probe, "run") as launch):
            seal = self.assert_seal(self.send())
            self.bind.return_value = dict(binding="4"*64, patches=[])
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.send(confirm=seal)
            self.bind.return_value = dict(binding=IDENTITY, patches=[])
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.send(host=dict(self.spec, original=dict(changed=True)), confirm=seal)
            launch.assert_not_called()
        self.assertEqual(list(self.store.iterdir()), [])

    def test_blocked_receipt_is_auditable_but_not_replayable(self):
        # No browser in this branch. An exception must not reveal its message.
        failure = AsyncMock(side_effect=RuntimeError("synthetic diagnostic"))
        with (patch.object(world, "compile_host", return_value=(MARKER, ROLES)),
              patch.object(world.probe, "run", failure)):
            seal = self.assert_seal(self.send())
            denied = self.send(confirm=seal)
            self.assertEqual((denied["status"], denied["code"]), ("blocked", "HOST_BROWSER"))
            self.assertTrue(denied["current"] and denied["verified"])
            self.assertFalse(denied["readOnly"] or denied["accepted"])
            self.assertNotIn("synthetic diagnostic", json.dumps(denied))
            self.assertEqual(self.send(audit=seal), dict(denied, readOnly=True))
            with self.assertRaisesRegex(ValueError, "^ALREADY_STARTED$"):
                self.send(confirm=seal)
            folder = self.store / "helmet" / "worlds" / seal
            # A recomputed digest cannot make unknown fields part of the report.
            record = h.canonical(dict(json.loads((folder / "report.json").read_bytes()), extra=1))
            (folder / "report.json").write_bytes(record)
            (folder / "receipt.sha256").write_bytes(h.sha(record).encode())
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.send(audit=seal)
            failure.assert_awaited_once_with(MARKER, h.sha(MARKER), ROLES)
        self.assertEqual(sum(call.args[1] for call in self.bind.call_args_list), 1)
        self.assertTrue(all(call.args[0] == [] for call in self.bind.call_args_list))
        self.guard.assert_called()

    def test_audit_rejects_rewritten_files_and_counts(self):
        with (patch.object(world, "compile_host", return_value=(MARKER, ROLES)),
              patch.object(world.probe, "run", AsyncMock(return_value=SUCCESS)) as launch):
            seal = self.assert_seal(self.send())
            observed = self.send(confirm=seal)
            self.assertEqual(observed["sample"], SUCCESS)
            folder = self.store / "helmet" / "worlds" / seal
            manifest, report, receipt = (folder / name for name in
                                         ("manifest.json", "report.json", "receipt.sha256"))
            claim, = folder.parent.glob("*.claim")
            for path in (claim, manifest, report, receipt):
                prior = path.read_bytes()
                with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, "^CHANGED$"):
                    path.write_bytes(b"0"*len(prior))
                    self.send(audit=seal)
                path.write_bytes(prior)
            self.assertEqual(self.send(audit=seal), dict(observed, readOnly=True))
            # Even an updated receipt cannot validate a launched worker or factory.
            saved = json.loads(report.read_bytes())
            for changed in (dict(workers=1), dict(called=True), dict(closed=False), dict(fields=True)):
                with self.subTest(changed=changed), self.assertRaises(ValueError):
                    forged = h.canonical(dict(saved, sample=dict(SUCCESS, **changed)))
                    report.write_bytes(forged)
                    receipt.write_bytes(h.sha(forged).encode())
                    self.send(audit=seal)
            launch.assert_awaited_once()

    @unittest.skipUnless(LIBRARY, "requires the five pinned public files")
    def test_real_synthetic_module_load(self):
        self.spec = example()
        self.assertEqual(set(self.spec), {"original", "binding", "hostSha256", "bytes"})
        self.assertEqual(set(self.spec["original"]),
                         {"entry", "mesh", "detail", "files", "sha256", "library", "history", "binding"})
        before = h.sha(h.canonical(self.spec))
        with patch.object(world.probe, "run", wraps=world.probe.run) as launch:
            preview = self.send()
            seal = self.assert_seal(preview)
            launch.assert_not_called()
            observed = self.send(confirm=seal)
            self.assertEqual(observed["status"], "observed", observed.get("code"))
            self.assertEqual(observed["sample"], SUCCESS)
            self.assertTrue(observed["current"] and observed["verified"] and observed["privateOnly"])
            self.assertFalse(observed["accepted"] or observed["submitted"] or observed["readOnly"]
                             or observed["modelCalls"])
            self.assertEqual(observed["seal"], seal)
            self.assertEqual(observed["bytes"], self.spec["bytes"])
            folder = self.store / "helmet" / "worlds" / seal
            self.assertEqual({p.name for p in folder.iterdir()},
                             {"manifest.json", "report.json", "receipt.sha256"})

            def snapshot():
                return {p.name: (p.stat().st_mtime_ns, h.sha(p.read_bytes())) for p in folder.iterdir()}

            files = snapshot()
            self.assertEqual(self.send(audit=seal), dict(observed, readOnly=True))
            self.assertEqual(snapshot(), files)
            (folder / "receipt.sha256").write_bytes(b"0"*64)
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.send(audit=seal)
            launch.assert_awaited_once()
        self.assertEqual(h.sha(h.canonical(self.spec)), before)
        self.assertEqual(sum(call.args[1] for call in self.bind.call_args_list), 1)
        self.assertTrue(all(call.args[0] == [] for call in self.bind.call_args_list))
        self.guard.assert_called()


if __name__ == "__main__":
    unittest.main()
