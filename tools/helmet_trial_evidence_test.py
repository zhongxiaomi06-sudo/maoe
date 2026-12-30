"""Synthetic observations only. No historical code, browser or controller session."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_trial_evidence as trial  # noqa: E402

h = trial.h


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)


def frame(plan, pixel):
    # The observation protocol checks bounds and the hash of the entire blob.
    return (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
            + plan["width"].to_bytes(4, "big") + plan["height"].to_bytes(4, "big")
            + bytes([pixel]))


def snapshot(store):
    return {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.stat().st_ctime_ns,
                p.read_bytes() if p.is_file() else None) for p in store.rglob("*")}


class TrialEvidenceTest(unittest.TestCase):
    def make(self, scope="book"):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve() / ".maoe-independent"
        self.folder = self.store / "helmet" / (scope + "s")
        key, release, digest, binding = "card_test", "a" * 40, "b" * 64, "c" * 64
        files = {"index.html": b"<html></html>", "test.js": b"void 0;"}
        plans = [dict(width=w, height=hgt, steps=[dict(action="click", selector="#test"),
                                                  dict(action="assert", selector="#done")])
                 for w, hgt in [(1366, 768), (1920, 1080)]]
        request = dict(plans=plans, test="fixture")
        manifest = h.canonical(dict(schema=1, scope=scope, project=key, release=release,
                                    binding=binding, source=h.sha(h.canonical(request)),
                                    zip=digest, files=h.fingerprint(files), plans=plans))
        seal = h.sha(manifest)
        self.path = self.folder / seal
        for p in (self.store, self.folder.parent, self.folder, self.path):
            p.mkdir(mode=0o700)
        write(self.path / "manifest.json", manifest)
        self.claim = self.folder / (h.observation_key(key, release, digest, plans) + ".claim")
        write(self.claim, seal.encode())
        views = []
        for n, plan in enumerate(plans):
            frames = [frame(plan, p) for p in (0, 1, 1)]
            for i, blob in enumerate(frames):
                write(self.path / f"view-{n}-{i:02}.png", blob)
            views.append(dict(ok=True, accepted=False, origin="offline-https",
                              viewport=dict(width=plan["width"], height=plan["height"]),
                              actions=1, assertions=1, frames=3, transitions=1,
                              steps=[dict(action="click", changed=True),
                                     dict(action="assert", changed=False, transition=True)],
                              sha256=[h.sha(b) for b in frames]))
        self.args = dict(store=self.store, key=key, binding=binding, scope=scope,
                         source_release=release, seal=seal, request=request, files=files,
                         digest=digest, size=123)
        self.body = dict(seal=seal, scope=scope, release=release, zip=digest, bytes=123,
                         files=2, privateOnly=True, accepted=False, modelCalls=0,
                         submitted=False, status="observed", views=views, executed=True)
        self.save_body()

    def save_body(self):
        raw = h.canonical(self.body)
        write(self.path / "report.json", raw)
        write(self.path / "receipt.sha256", h.sha(raw).encode())

    def reject(self, code=r"TRIAL_[A-Z_]+", **overrides):
        with self.assertRaisesRegex(ValueError, "^" + code + "$"):
            trial.verify_observation(**dict(self.args, **overrides))

    def test_both_scopes_read_only_return_original_body_digest(self):
        for scope in ("book", "illustration"):
            with self.subTest(scope=scope):
                self.make(scope)
                old = snapshot(self.store)
                digest = h.sha((self.path / "report.json").read_bytes())
                for _ in range(2):
                    self.assertEqual(trial.verify_observation(**self.args), digest)
                self.assertEqual(snapshot(self.store), old)

    def test_binding_release_package_and_input(self):
        self.make()
        old = snapshot(self.store)
        for override in (dict(scope="collection"), dict(scope="illustration"),
                         dict(store=self.store.parent), dict(key="another_card"),
                         dict(source_release="A" * 40), dict(source_release="f" * 40),
                         dict(binding="e" * 64), dict(seal="e" * 64), dict(seal="../escape"),
                         dict(digest="e" * 64), dict(size=124),
                         dict(files=dict(self.args["files"], extra=b"x")),
                         dict(request=dict(self.args["request"], test="changed")),
                         dict(request=dict(plans=self.args["request"]["plans"][:1]))):
            with self.subTest(field=next(iter(override))):
                self.reject(**override)
        self.assertEqual(snapshot(self.store), old)

    def test_corruption_and_missing_evidence(self):
        self.make()
        for path in (self.claim, self.path / "manifest.json", self.path / "report.json",
                     self.path / "receipt.sha256", self.path / "view-0-00.png",
                     self.path / "view-1-02.png"):
            with self.subTest(file=path.name):
                data = path.read_bytes()
                write(path, bytes([data[0] ^ 1]) + data[1:])
                self.reject()
                path.unlink()
                self.reject()
                self.assertFalse(path.exists())
                write(path, data)
        write(self.path / "unexpected", b"x")
        self.reject()

    def test_rehashed_receipt_cannot_override_counters_or_flags(self):
        self.make()
        raw = h.canonical(self.body)
        for update in (dict(accepted=True), dict(modelCalls=1), dict(submitted=True),
                       dict(privateOnly=False), dict(executed=False), dict(verified=True),
                       dict(release="f" * 40), dict(status="blocked")):
            with self.subTest(field=next(iter(update))):
                self.body = dict(json.loads(raw), **update)
                self.save_body()
                self.reject()
        self.body = json.loads(raw)
        self.body["views"][1]["steps"][0]["changed"] = False
        self.save_body()
        self.reject()

    def test_rehashed_wrong_size_frame(self):
        self.make()
        wrong = (self.path / "view-0-00.png").read_bytes()
        write(self.path / "view-1-00.png", wrong)
        self.body["views"][1]["sha256"][0] = h.sha(wrong)
        self.save_body()
        self.reject()

    def test_auditable_blocked_report_is_insufficient(self):
        self.make()
        self.body["status"] = "blocked"
        self.body["views"][1] = dict(ok=False, code="SCREENSHOT")
        for p in self.path.glob("view-1-*.png"):
            p.unlink()
        self.save_body()
        self.reject("TRIAL_INCOMPLETE")

    def test_refuse_private_directory_or_file_replacement(self):
        for entry in ("claim", "frame", "directory", "parent"):
            with self.subTest(entry=entry):
                self.make()
                target = dict(claim=self.claim, frame=self.path / "view-1-01.png",
                              directory=self.path, parent=self.folder)[entry]
                moved = self.store.parent / "saved"
                target.rename(moved)
                target.symlink_to(moved)
                self.reject()
        self.make()
        self.folder.chmod(0o755)
        self.reject()

    def test_detect_replaced_file_even_when_the_bytes_are_identical(self):
        self.make()
        audit = trial.collection.audit

        def replace_after_read(*args):
            result = audit(*args)
            source = self.path / "view-0-00.png"
            other = self.store / "copy"
            write(other, source.read_bytes())
            other.replace(source)
            return result

        with patch.object(trial.collection, "audit", replace_after_read):
            self.reject("TRIAL_CHANGED")


if __name__ == "__main__":
    unittest.main()
