"""Folio-only idle checks in a temporary synthetic registration, with no live PID or Git."""

import os
import shutil
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry_migrate_test as fixtures  # noqa: E402


class FolioIdle(unittest.TestCase):
    # Share the stopped-stream control files, isolated HOME and mocked PID lookup.
    setUp = fixtures.StoppedImplementation.setUp

    def snapshot(self):
        # Include identity and owner-only mode as well as the entire synthetic tree.
        return fixtures.tree(self.base), {
            p.relative_to(self.base): (s.st_ino, s.st_mode, s.st_ctime_ns, s.st_mtime_ns)
            for p in self.base.rglob("*") for s in [p.lstat()]
        }

    def checked(self, moving=False, **flags):
        before = self.snapshot()
        try:
            return self.m.idle(self.base, moving, **flags)
        finally:
            self.assertEqual(self.snapshot(), before)
            self.m.cloud.assert_not_called()

    def folio(self):
        return self.checked(preserve=True, folio_only=True)

    def test_exact_implementation_only_and_ordinary_fences(self):
        expected = {self.job.name: self.m.stopped_implementation_digest(self.job, self.row)}
        with mock.patch.object(self.m, "stopped_implementation_digest",
                               wraps=self.m.stopped_implementation_digest) as verify, \
                mock.patch.object(self.m, "frozen_digest", side_effect=AssertionError), \
                mock.patch.object(self.m, "stopped_test_digest", side_effect=AssertionError), \
                mock.patch.object(self.m, "read", wraps=self.m.read) as read, \
                mock.patch.object(self.m.tx, "digest", wraps=self.m.tx.digest) as digest:
            self.assertEqual(self.folio(), expected)
            verify.assert_called_once_with(self.job, self.row)
            for call in read.call_args_list + digest.call_args_list:
                self.assertIn(call.args[0].name, self.controls)
        self.assertEqual(self.folio(), expected)
        for flags in ({}, dict(preserve=True), dict(preserve=True, survey_only=True)):
            with self.subTest(flags=flags), self.assertRaisesRegex(ValueError, "^OPEN_ORDER$"):
                self.checked(**flags)
        # A later metadata change cannot reproduce the previously observed seal.
        fixtures.put(self.job / "preview.json", {"other": True})
        self.assertNotEqual(self.folio(), expected)

    def test_scope_is_read_only_and_exclusive(self):
        for changes in (dict(moving=True), dict(moving=0), dict(preserve=False), dict(preserve=1),
                        dict(survey_only=True), dict(release_only=True), dict(folio_only=1)):
            flags = dict(preserve=True, folio_only=True)
            flags.update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "^SCOPE$"):
                self.checked(**flags)

    def test_no_test_failure_or_generic_frozen_fallback(self):
        self.job.rename(self.home / "outside")
        job, row, _, _ = fixtures.Migration.stopped_test(SimpleNamespace(data=self.base))
        self.assertEqual(self.checked(preserve=True, survey_only=True),
                         {job.name: self.m.stopped_test_digest(job, row)})
        with self.assertRaisesRegex(ValueError, "^OPEN_ORDER$"):
            self.folio()
        job.rename(self.home / "survey")
        (self.home / "outside").rename(self.job)
        last = dict(self.last, failureStage="RECEIPT")
        row = dict(self.row, deadline=self.row["updated"]+1000,
                   steps=[self.first, last], pending=last)
        fixtures.put(self.job / "state.json", row)
        name = "implement-2.failure.json"
        fixtures.put(self.job / name, dict(self.controls[name], stage="RECEIPT"))
        self.assertTrue(self.m.frozen_digest(self.job, row))
        with self.assertRaisesRegex(ValueError, "^OPEN_ORDER$"):
            self.folio()

    def test_extra_pending_running_or_unconfirmed_orders_block(self):
        other = self.job.parent / ("d"*64)
        shutil.copytree(self.job, other)
        with self.assertRaisesRegex(ValueError, "^OPEN_ORDER$"):
            self.folio()
        other.rename(self.home / "second")
        expected = self.folio()
        for kind, row in [
            ("orders", dict(status="check_usage")),
            ("orders", dict(status="running")),
            ("orders", dict(status="failed", pending=self.last)),
            ("orders", dict(status="failed", usageIncomplete=True, steps=[])),
            ("orders", dict(status="failed", steps=[dict(unconfirmed=True)])),
            ("engineering", dict(status="running")),
            ("engineering", dict(status="failed", pending=self.last)),
            ("engineering", dict(status="failed", usageIncomplete=True)),
            ("engineering", dict(status="failed", steps=[dict(unconfirmed=True)])),
        ]:
            name = "state.json" if kind == "engineering" else "result.json"
            path = self.base / kind / ("d"*64) / name
            fixtures.put(path, row)
            with self.subTest(kind=kind, row=row), self.assertRaisesRegex(
                ValueError, "^OPEN_ORDER$"
            ):
                self.folio()
            path.unlink()
            path.parent.rmdir()
            self.assertEqual(self.folio(), expected)

    def test_disputed_usage_or_live_execution_cannot_be_ignored(self):
        for error in (None, PermissionError):
            with mock.patch.object(os, "kill", side_effect=error) as probe:
                with self.assertRaisesRegex(ValueError, "^BUSY$"):
                    self.folio()
                probe.assert_called_once_with(self.row["pid"], 0)
        for kind in ("engineering", "orders"):
            path = self.base / kind / "active.json"
            fixtures.put(path, {})
            with self.assertRaisesRegex(ValueError, "^BUSY$"):
                self.folio()
            path.unlink()
        for name, change in [
            ("state.json", dict(code="UNAVAILABLE")),
            ("state.json", dict(pending=dict(self.last, output=99))),
            ("test-1.receipt.json", dict(input=15)),
            ("implement-2.failure.json", dict(journalHint="FAILED")),
            ("implement-2.failure.json", dict(output=99)),
            ("implement-2.request.json", dict(effort="high")),
        ]:
            path = self.job / name
            fixtures.put(path, dict(self.controls[name], **change))
            with self.subTest(name=name, change=change), self.assertRaisesRegex(
                ValueError, "^OPEN_ORDER$"
            ):
                self.folio()
            fixtures.put(path, self.controls[name])
        fixtures.put(self.job / "implement-2.receipt.json", {})
        with self.assertRaisesRegex(ValueError, "^OPEN_ORDER$"):
            self.folio()


if __name__ == "__main__":
    unittest.main()
