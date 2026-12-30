"""Synthetic, offline tests for the private trial handoff. No browser or project inputs."""

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_trial_store as trial  # noqa: E402


class TrialStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = self.root / ".maoe-independent"
        self.store.mkdir(mode=0o700)
        self.helmet = self.store / "helmet"
        self.trials = self.helmet / "trials"
        files = {"index.html": b"<!doctype html><title>Test</title><p>Private test</p>"}
        self.blob = h.archive.package(files)
        self.meta = {"source": "synthetic", "zip": h.sha(self.blob),
                     "bytes": len(self.blob), "files": h.fingerprint(files)}
        self.receipt = h.canonical(self.meta)
        self.token = h.sha(self.receipt)
        self.target = self.trials / self.token
        self.game = self.target / "game.zip"
        self.note = self.target / "receipt.json"

    def persist(self, create, **overrides):
        args = dict(store=self.store, token=self.token, metadata=self.meta,
                    blob=self.blob, create=create)
        args.update(overrides)
        self.assertIsNone(trial.persist(**args))

    def refuse(self, create, **overrides):
        with self.assertRaisesRegex(ValueError, r"^TRIAL_[A-Z_]+$"):
            self.persist(create, **overrides)

    def test_exclusive_private_round_trip(self):
        self.helmet.mkdir(mode=0o700)
        evidence = self.helmet / "observations"
        evidence.mkdir(mode=0o700)
        old = evidence / "old"
        old.write_bytes(b"untouched")
        original = old.stat()
        self.persist(True)
        self.assertEqual(set(self.target.iterdir()), {self.game, self.note})
        for directory in (self.helmet, self.trials, self.target):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        for path, data in ((self.game, self.blob), (self.note, self.receipt)):
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.stat().st_nlink, 1)
        paths = self.target, self.note, self.game
        before = [(p.stat().st_ino, p.stat().st_ctime_ns) for p in paths]
        with patch.object(trial.os, "mkdir", side_effect=AssertionError):
            self.persist(False)
        self.refuse(True)
        self.assertEqual(before, [(p.stat().st_ino, p.stat().st_ctime_ns) for p in paths])
        self.assertEqual(old.stat().st_ctime_ns, original.st_ctime_ns)
        self.assertEqual(old.read_bytes(), b"untouched")
        self.assertEqual(list(evidence.iterdir()), [old])

    def test_reject_bad_inputs_before_writing(self):
        for token in (None, self.token.upper(), self.token[:-1], "0" * 64,
                      self.token + "\n", "../observations", "/tmp"):
            self.refuse(True, token=token)
        for changed in ({"bytes": True}, {"bytes": float(len(self.blob))}, {"bytes": 1},
                        {"zip": "0" * 64}, {"files": {}}, {"files": {"index.html": "0" * 64}}):
            meta = self.meta | changed
            self.refuse(True, metadata=meta, token=h.sha(h.canonical(meta)))
        self.refuse(True, metadata=self.meta | {"source": "other"})
        self.refuse(True, metadata=self.meta | {"bad": float("nan")})
        bad = self.blob + b"x"
        meta = self.meta | {"zip": h.sha(bad), "bytes": len(bad)}
        self.refuse(True, metadata=meta, token=h.sha(h.canonical(meta)), blob=bad)
        self.refuse(1)
        self.refuse(True, blob=bytearray(self.blob))
        self.refuse(True, store=Path(".maoe-independent"))
        self.refuse(True, store=self.store / ".." / self.store.name)
        self.refuse(True, store=self.root)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_inspect_never_creates_or_repairs(self):
        self.refuse(False)
        for folder in (self.helmet, self.trials, self.target):
            self.assertFalse(folder.exists())
            folder.mkdir(mode=0o700)
            self.refuse(False)
        self.refuse(True)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_damage_and_unexpected_entries(self):
        self.persist(True)
        for path in (self.game, self.note):
            data = path.read_bytes()
            for damaged in (data[:-1], data + b"\n", bytes([data[0] ^ 1]) + data[1:]):
                path.write_bytes(damaged)
                self.refuse(False)
                self.refuse(True)
                self.assertEqual(path.read_bytes(), damaged)
            path.write_bytes(data)
        extra = self.target / ".other"
        extra.touch(mode=0o600)
        self.refuse(False)
        extra.unlink()
        self.persist(False)
        self.note.unlink()
        self.refuse(False)
        self.refuse(True)
        self.assertFalse(self.note.exists())

    def test_permissions(self):
        self.persist(True)
        for path in (self.store, self.helmet, self.trials, self.target, self.game, self.note):
            original = stat.S_IMODE(path.stat().st_mode)
            path.chmod(original | 0o040)
            self.refuse(False)
            path.chmod(original)
        self.persist(False)

    def test_no_links_or_special_files(self):
        self.persist(True)
        for path in (self.note, self.game):
            other = self.root / path.name
            os.link(path, other)
            self.refuse(False)
            path.unlink()
            path.symlink_to(other)
            self.refuse(False)
            path.unlink()
            os.mkfifo(path, mode=0o600)
            self.refuse(False)
            path.unlink()
            other.rename(path)
        self.persist(False)
        for path in (self.target, self.trials, self.helmet, self.store):
            moved = self.root / "moved"
            path.rename(moved)
            path.symlink_to(moved, target_is_directory=True)
            self.refuse(False)
            path.unlink()
            moved.rename(path)
        self.persist(False)

    def test_no_create_through_redirected_directory(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        self.helmet.mkdir(mode=0o700)
        self.trials.symlink_to(outside, target_is_directory=True)
        self.refuse(True)
        self.assertEqual(list(outside.iterdir()), [])

    def test_interrupted_write_is_not_a_receipt(self):
        with patch.object(trial.os, "fsync", side_effect=OSError("simulated")):
            self.refuse(True)
        self.assertTrue(self.game.exists())
        self.assertFalse(self.note.exists())
        self.refuse(False)
        self.refuse(True)
        self.assertFalse(self.note.exists())

    def test_interrupted_receipt_sync_never_passes_inspection(self):
        with patch.object(trial.os, "fsync", side_effect=[None, OSError("simulated")]):
            self.refuse(True)
        self.assertEqual(self.note.read_bytes(), self.receipt)
        self.refuse(False)
        self.refuse(True)

    def test_same_bytes_replaced_during_inspect(self):
        self.persist(True)
        read = trial._read

        def swap(*args):
            read(*args)
            if args[1] == self.note.name:
                other = self.root / "copy"
                other.touch(mode=0o600)
                other.write_bytes(self.blob)
                other.replace(self.game)

        with patch.object(trial, "_read", side_effect=swap):
            self.refuse(False)

    def test_parent_replaced_during_create(self):
        read = trial._read
        moved = self.root / "original"

        def swap(*args):
            read(*args)
            if args[1] == self.game.name:
                self.trials.rename(moved)
                self.trials.mkdir(mode=0o700)
                self.target.mkdir(mode=0o700)

        with patch.object(trial, "_read", side_effect=swap):
            self.refuse(True)
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertFalse((moved / self.token / self.note.name).exists())


if __name__ == "__main__":
    unittest.main()
