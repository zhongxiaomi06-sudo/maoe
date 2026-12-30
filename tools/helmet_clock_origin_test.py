"""Synthetic illustrated archive, historical observation and read-only clock handoff."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_airpress_test as flight  # noqa: E402
import helmet_clock_origin as origin  # noqa: E402
import helmet_trial_evidence_test as fixtures  # noqa: E402

h, trial = origin.h, origin.trial
SOURCE, KEPT, CURRENT = "a"*40, "c"*40, "d"*40
BINDING = "b"*64


def history(*args):
    command, rev, other = args[-3:]
    if command == "rev-parse" and rev == "--verify":
        return other.split("/")[-1].split("^")[0]
    if command == "merge-base" and (rev, other) in ((SOURCE, KEPT), (KEPT, CURRENT)):
        return rev
    raise AssertionError("unexpected history request")


class Rebuild(flight.base.Setup):
    def test_real_synthetic_observation_and_retained_trial(self):
        folder = self.store / ".maoe-independent"
        folder.mkdir(mode=0o700)
        (self.store / "helmet").rename(folder / "helmet")
        self.store = folder
        self.req["plans"] = flight.air.plans()
        preview = self.send()
        observed = self.send(confirm=preview["seal"])
        self.assertEqual(observed["status"], "observed", [v.get("code") for v in observed["views"]])
        payload = dict(sourceRelease=SOURCE, seal=preview["seal"], zip=preview["zip"],
                       request=self.req)

        def pipe(orders, online):
            self.assertEqual(orders, [])
            return dict(binding=BINDING, patches=[])

        def keep(**kw):
            return trial.handoff(folder, "test", KEPT, "illustration",
                                 dict(payload, **kw), lambda: None, pipe)

        with patch.object(h.lab, "git", side_effect=history), \
                patch.object(h.browser, "observe_desktop", side_effect=AssertionError):
            token = keep()["trial"]
            self.assertEqual(keep(keep=token)["status"], "retained")
            packed = folder / "helmet" / "trials" / token
            before = fixtures.snapshot(folder)
            args = (folder, "test", CURRENT, BINDING, token)
            files, meta = origin.verify(*args, self.req)
            self.assertEqual(len(files), 25)
            self.assertEqual(h.archive.package(files), (packed / "game.zip").read_bytes())
            self.assertEqual(h.canonical(meta), (packed / "receipt.json").read_bytes())
            with self.assertRaisesRegex(ValueError, "TRIAL_ROUTE"):
                origin.verify(*args, dict(self.req, plans=flight.legacy(self.req["plans"])))
            self.assertEqual(fixtures.snapshot(folder), before)
            old = folder / "helmet" / "illustrations" / preview["seal"] / "view-0-00.png"
            old.write_bytes(old.read_bytes()+b"x")
            with self.assertRaisesRegex(ValueError, "TRIAL_EVIDENCE"):
                origin.verify(*args, self.req)

    def setUp(self):
        with patch.object(flight.base.sim, "CORE", flight.CORE):
            super().setUp()


class Origin(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve() / ".maoe-independent"
        self.store.mkdir(mode=0o700)
        self.req = dict(original={}, sealed={}, plans=[])
        self.files = {"index.html": b"<html></html>"}
        self.blob = h.archive.package(self.files)
        self.meta = dict(schema=1, scope="illustration", release=KEPT, sourceRelease=SOURCE,
                         seal="a"*64, observation="f"*64, zip=h.sha(self.blob),
                         bytes=len(self.blob), files=h.fingerprint(self.files), privateOnly=True,
                         accepted=False, executed=False, submitted=False, rightsVerified=False,
                         modelCalls=0)
        self.pin = self.retain()
        self.folder = self.store / "helmet" / "trials" / self.pin
        self.git = self.enterContext(patch.object(h.lab, "git", side_effect=history))
        self.build = self.enterContext(patch.object(trial, "_build", return_value=(
            self.files, self.meta["zip"], len(self.blob))))
        self.audit = self.enterContext(patch.object(trial.evidence, "verify_observation",
                                                    return_value=self.meta["observation"]))

    def retain(self, **changes):
        meta = dict(self.meta, **changes)
        token = h.sha(h.canonical(meta))
        trial.storage.persist(self.store, token, meta, self.blob, create=True)
        return token

    def call(self, **kwargs):
        return origin.verify(**dict(dict(store=self.store, key="test", release=CURRENT,
                                         binding=BINDING, token=self.pin, req=self.req), **kwargs))

    def test_strict_ancestry_and_read_only_source_binding(self):
        before = fixtures.snapshot(self.store)
        self.assertEqual(self.call(), (self.files, self.meta))
        self.audit.assert_called_once_with(self.store, "test", BINDING, "illustration", SOURCE,
                                           self.meta["seal"], self.req, self.files,
                                           self.meta["zip"], self.meta["bytes"])
        self.assertEqual(self.git.call_count, 4)
        self.assertEqual(fixtures.snapshot(self.store), before)
        with self.assertRaisesRegex(ValueError, "TRIAL_VERSION"):
            self.call(release=KEPT)
        with self.assertRaisesRegex(ValueError, "TRIAL_VERSION"):
            self.call(token=self.retain(sourceRelease=KEPT))
        for stage in (["e"*40], [KEPT, "e"*40], [KEPT, KEPT, SOURCE, "e"*40]):
            self.git.side_effect = stage
            with self.assertRaisesRegex(ValueError, "TRIAL_(VERSION|ANCESTOR)"):
                self.call()
        self.build.assert_called_once()

    def test_no_relabelled_receipts_or_forged_input(self):
        for change in (dict(scope="book"), dict(accepted=True), dict(executed=0), dict(schema=True),
                       dict(observation="9"*64), dict(rightsVerified=True), dict(extra=False)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "TRIAL_METADATA"):
                self.call(token=self.retain(**change))
        for change in (dict(token="../escape"), dict(req=dict(self.req, confirm=self.pin)),
                       dict(req=dict(self.req, sealed=None)), dict(store=self.store.parent)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.call(**change)
        receipt = self.folder / "receipt.json"
        receipt.write_text(json.dumps(self.meta))
        with self.assertRaisesRegex(ValueError, "TRIAL_TOKEN"):
            self.call()

    def test_private_archive_cannot_be_substituted(self):
        path = self.folder / "game.zip"
        path.write_bytes(self.blob[:-1]+bytes([self.blob[-1]^1]))
        with self.assertRaisesRegex(ValueError, "TRIAL_CONTENTS"):
            self.call()
        moved = path.rename(self.store.parent / "zip")
        moved.write_bytes(self.blob)
        path.symlink_to(moved)
        with self.assertRaisesRegex(ValueError, "TRIAL_FILE"):
            self.call()

    def test_identical_file_replaced_during_audit(self):
        def replace(*args):
            moved = self.store.parent / "replacement"
            fixtures.write(moved, self.blob)
            moved.replace(self.folder / "game.zip")
            return self.meta["observation"]
        self.audit.side_effect = replace
        with self.assertRaisesRegex(ValueError, "TRIAL_CHANGED"):
            self.call()


if __name__ == "__main__":
    unittest.main()
