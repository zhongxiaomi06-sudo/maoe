"""Synthetic source anchors, prior module-load receipts and private surface ledger."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_soil_map as app  # noqa: E402

h = app.h
KEY, OLD, NEW = "synthetic", "1"*40, "2"*40
BODY = b"/* private synthetic compiler output */"
PROOF, LIBRARY = "3"*64, "4"*64
SAMPLE = dict(side=128, bytes=65536, channels=7, sha256="5"*64, requests=2,
              workers=0, graphics=0, calls=2, cached=True, releases=1)


def surface(files, entry="demo/paint.ts"):
    return dict(files=files, entry=entry, sha256=h.fingerprint({k: v.encode() for k, v in files.items()}))


def rewrite(folder, report):
    raw = h.canonical(report)
    (folder / "report.json").write_bytes(raw)
    (folder / "receipt.sha256").write_bytes(h.sha(raw).encode())


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Path(tmp).resolve()
        self.base = self.store / "helmet"
        self.base.mkdir(mode=0o700)
        self.root = self.base / "surface-data"
        self.pin = self.base / "surface-source.sha256"
        self.guard = Mock()
        self.bind = Mock(return_value=dict(binding="6"*64, patches=[]))
        self.host = dict(original=dict(files={f"base/{i}.ts": str(i) for i in range(8)}),
                         binding="7"*64, hostSha256="8"*64, bytes=17)
        self.files = {"demo/paint.ts": "private paint marker", "demo/tile.ts": "private tile marker"}
        self.spec = surface(self.files)
        self.anchor = h.sha(h.canonical([self.host["binding"], self.spec["entry"], self.spec["sha256"]]))
        h.save(self.pin, self.anchor.encode())
        self.request = dict(host=self.host, loadRelease=OLD, loadSeal="9"*64, surface=self.spec)
        self.history = self.enterContext(patch.object(app.terrain.trial, "_history"))
        self.old = dict(status="observed", scope="module-load", verified=True, readOnly=True,
                        seal=self.request["loadSeal"])
        self.world = self.enterContext(patch.object(app.world, "handoff", return_value=self.old))
        self.compile = self.enterContext(patch.object(app, "_compile", return_value=(BODY, PROOF, LIBRARY)))
        self.run = self.enterContext(patch.object(app.probe, "run", AsyncMock(return_value=SAMPLE.copy())))

    def send(self, **options):
        return app.handoff(self.store, KEY, NEW, dict(self.request, **options), self.guard, self.bind)

    def confirm(self):
        return self.send(confirm=self.send()["seal"])

    def test_preview_confirm_read_only_audit(self):
        raw = h.canonical(dict(schema=1, scope="surface-data", project=KEY, release=NEW,
                               identity=self.bind.return_value["binding"], host=self.host["hostSha256"],
                               loadRelease=OLD, loadSeal=self.old["seal"], source=self.anchor,
                               library=LIBRARY, proof=PROOF, script=h.sha(BODY), bytes=len(BODY),
                               observer=app.probe.observer_digest()))
        seal = h.sha(raw)
        summary = dict(scope="surface-data", release=NEW, seal=seal, script=h.sha(BODY),
                       bytes=len(BODY), privateOnly=True, modelCalls=0, accepted=False,
                       submitted=False, rightsVerified=False)
        self.assertEqual(self.send(), dict(summary, status="preview", executed=False))
        self.assertEqual(list(self.base.iterdir()), [self.pin])
        self.run.assert_not_called()
        result = self.send(confirm=seal)
        report = dict(summary, status="observed", sample=SAMPLE)
        self.assertEqual(result, dict(report, current=True, verified=True, readOnly=False))
        claim = self.root / (h.sha(h.canonical([KEY, NEW, self.host["hostSha256"]])) + ".claim")
        folder = self.root / seal
        files = {self.pin: self.anchor.encode(), claim: seal.encode(), folder / "manifest.json": raw,
                 folder / "report.json": h.canonical(report),
                 folder / "receipt.sha256": h.sha(h.canonical(report)).encode()}
        self.assertEqual(set(self.base.rglob("*")), files.keys() | {self.root, folder})
        for path in (self.base, self.root, folder):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        for path, expected in files.items():
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual((path.stat().st_mode & 0o777, path.stat().st_nlink), (0o600, 1))
            for marker in (BODY, *[v.encode() for v in self.files.values()]):
                self.assertNotIn(marker, expected)
        stamps = {p: p.stat().st_ctime_ns for p in files}
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.assertEqual(stamps, {p: p.stat().st_ctime_ns for p in files})
        self.assertEqual(self.history.call_args_list, [call(OLD, NEW)]*3)
        audit = dict(host=self.host, audit=self.old["seal"])
        self.assertEqual(self.world.call_args_list,
                         [call(self.store, KEY, OLD, audit, self.guard, self.bind)]*3)
        self.assertEqual(self.compile.call_args_list, [call(self.host["original"], self.spec)]*3)
        self.assertEqual([c for c in self.bind.call_args_list if c.args[1]], [call([], True)])
        self.run.assert_awaited_once_with(BODY, h.sha(BODY))

    def test_envelope_and_version_before_old_audit(self):
        for options in (dict(confirm="a"*64, audit="a"*64), dict(extra=True), dict(loadSeal="z"*64),
                        dict(confirm=""), dict(audit=True)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.send(**options)
        self.history.side_effect = ValueError("TRIAL_ANCESTOR")
        with self.assertRaisesRegex(ValueError, "TRIAL_ANCESTOR"):
            self.send()
        self.history.side_effect = None
        self.bind.return_value = dict(binding="6"*64, patches=["stale"])
        with self.assertRaisesRegex(ValueError, "BINDING"):
            self.send()
        self.world.assert_not_called()
        self.compile.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_old_observation_required_even_on_audit(self):
        seal = self.send()["seal"]
        for change in (dict(status="blocked"), dict(verified=1), dict(readOnly=False),
                       dict(scope="density-contact"), dict(seal="0"*64)):
            self.world.return_value = dict(self.old, **change)
            for mode in ({}, dict(confirm=seal)):
                with self.subTest(change=change, mode=mode), self.assertRaisesRegex(ValueError, "SURFACE_HISTORY"):
                    self.send(**mode)
        self.assertFalse(self.root.exists())
        self.compile.assert_called_once()
        self.world.return_value = self.old
        out = self.send(confirm=seal)
        self.world.side_effect = ValueError("CHANGED")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(audit=seal)
        self.world.side_effect = None
        self.assertEqual(self.send(audit=seal), dict(out, readOnly=True))
        self.run.assert_awaited_once()

    def test_reject_source_substitution_even_with_recomputed_hashes(self):
        changed = dict(self.files, **{"demo/tile.ts": "replacement"})
        for spec, code in (
            (dict(self.spec, extra="a"), "SURFACE_INPUT"),
            (dict(self.spec, entry="missing.ts"), "SURFACE_SOURCE"),
            (surface(dict(self.files, other="text")), "SURFACE_SOURCE"),
            (surface({"demo/paint.ts": "only"}), "SURFACE_SOURCE"),
            (surface({"demo/paint.ts": "same", "base/1.ts": "1"}), "SURFACE_FILES"),
            (surface(dict(self.files, **{"demo/tile.ts": "a"*149000})), "SURFACE_FILES"),
            (dict(self.spec, files=changed), "SURFACE_FILES"),
            (surface(changed), "SURFACE_CHANGED"),
            (surface({"demo/paint.ts": self.files["demo/paint.ts"],
                      "moved/tile.ts": self.files["demo/tile.ts"]}), "SURFACE_CHANGED"),
            (surface(self.files, entry="demo/tile.ts"), "SURFACE_CHANGED"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                self.send(surface=spec)
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(host=dict(self.host, binding="b"*64))
        self.compile.assert_not_called()
        self.run.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_anchor_is_mandatory_private_and_checked_after_compilation(self):
        self.pin.unlink()
        with self.assertRaises(FileNotFoundError):
            self.send()
        target = self.base / "other"
        h.save(target, self.anchor.encode())
        self.pin.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
            self.send()
        self.pin.unlink()
        target.rename(self.pin)
        self.compile.assert_not_called()

        def drift(*_):
            self.pin.write_bytes(b"0"*64)
            return BODY, PROOF, LIBRARY

        self.compile.side_effect = drift
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send()
        self.assertFalse(self.root.exists())

    def test_compiler_rejection_or_modified_link_cannot_consume_claim(self):
        seal = self.send()["seal"]
        self.compile.side_effect = ValueError("SURFACE_LINK")
        with self.assertRaisesRegex(ValueError, "SURFACE_LINK"):
            self.send(confirm=seal)
        self.compile.side_effect = None
        for data in ((b"changed", PROOF, LIBRARY), (BODY, "a"*64, LIBRARY), (BODY, PROOF, "b"*64)):
            self.compile.return_value = data
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
                self.send(confirm=seal)
        self.compile.return_value = BODY, PROOF, LIBRARY
        with patch.object(app.probe, "observer_digest", return_value="c"*64):
            with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
                self.send(confirm=seal)
        self.assertFalse(self.root.exists())
        self.run.assert_not_called()
        self.assertFalse(any(c.args[1] for c in self.bind.call_args_list))

    def test_one_claim_per_original_even_if_new_script_has_a_different_seal(self):
        seal = self.confirm()["seal"]
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.compile.return_value = (BODY+b" ", PROOF, LIBRARY)
        other = self.send()["seal"]
        self.assertNotEqual(seal, other)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=other)
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(audit=seal)
        self.assertFalse((self.root / other).exists())
        self.run.assert_awaited_once()

    def test_identity_change_before_claim_or_after_launch(self):
        seal = self.send()["seal"]
        snapshot = self.bind.return_value
        self.bind.side_effect = lambda orders, online: dict(snapshot, binding="a"*64) if online else snapshot
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(confirm=seal)
        self.assertFalse(list(self.root.iterdir()))
        self.run.assert_not_called()
        self.bind.side_effect = None

        def drift(*_):
            self.bind.return_value = dict(snapshot, binding="a"*64)
            return SAMPLE.copy()

        self.run.side_effect = drift
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(confirm=seal)
        self.assertEqual({p.name for p in (self.root / seal).iterdir()}, {"manifest.json"})
        self.bind.return_value = snapshot
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(audit=seal)
        self.run.assert_awaited_once()

    def test_failure_receipts_are_sanitized_and_final(self):
        for i, (error, code) in enumerate((
            (ValueError("SURFACE_CACHE"), "SURFACE_CACHE"),
            (RuntimeError("sensitive message"), "SURFACE_BROWSER"),
            (ValueError("UNRECOGNIZED"), "SURFACE_BROWSER"),
            (None, "SURFACE_SAMPLE"),
        )):
            release = f"{i+10:040x}"

            def submit(**extra):
                return app.handoff(self.store, KEY, release, dict(self.request, **extra), self.guard, self.bind)

            self.run.side_effect = error
            self.run.return_value = dict(SAMPLE, cached=1)
            seal = submit()["seal"]
            result = submit(confirm=seal)
            self.assertEqual((result["status"], result["code"]), ("blocked", code))
            self.assertNotIn("sample", result)
            self.assertNotIn(b"sensitive", (self.root / seal / "report.json").read_bytes())
            self.assertEqual(submit(audit=seal), dict(result, readOnly=True))
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                submit(confirm=seal)
        self.assertEqual(self.run.await_count, 4)

    def test_tamper_claim_manifest_receipt_and_directory(self):
        result = self.confirm()
        seal = result["seal"]
        folder = self.root / seal
        claim, = self.root.glob("*.claim")
        for path in (claim, *folder.iterdir()):
            data = path.read_bytes()
            path.write_bytes(b"x"*len(data))
            with self.subTest(file=path.name), self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
                self.send(audit=seal)
            path.write_bytes(data)
        h.save(folder / "extra", b"extra")
        with self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
            self.send(audit=seal)
        (folder / "extra").unlink()
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        self.run.assert_awaited_once()

    def test_rehashed_report_cannot_relax_sample_or_summary(self):
        seal = self.confirm()["seal"]
        folder = self.root / seal
        report = json.loads((folder / "report.json").read_bytes())
        for change in (dict(side=127), dict(side=513), dict(bytes=65535), dict(channels=0),
                       dict(channels=16), dict(sha256="A"*64), dict(calls=1), dict(workers=False),
                       dict(requests=3), dict(graphics=1), dict(releases=True), dict(cached=1), dict(extra=1)):
            rewrite(folder, dict(report, sample=dict(SAMPLE, **change)))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "SURFACE_SAMPLE"):
                self.send(audit=seal)
        for change in (dict(accepted=True), dict(scope="other"), dict(rightsVerified=True),
                       dict(submitted=True), dict(script="a"*64), dict(modelCalls=False)):
            rewrite(folder, dict(report, **change))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "SURFACE_CHANGED"):
                self.send(audit=seal)
        del report["sample"]
        rewrite(folder, dict(report, status="blocked", code="UNRECOGNIZED"))
        with self.assertRaisesRegex(ValueError, "SURFACE_RECEIPT"):
            self.send(audit=seal)
        self.run.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
