"""Private repackaging must never change the observation or run its browser again."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_airpress as air  # noqa: E402
import helmet_airpress_test as flight  # noqa: E402
import helmet_finale_plan as route  # noqa: E402
import helmet_finale_test as book  # noqa: E402
import helmet_illustrated_test as art  # noqa: E402
import helmet_trial as trial  # noqa: E402
from helmet_finale_plan_test import drags  # noqa: E402


class Illustration(art.Setup):
    def test_rebuild_only_exact_plans(self):
        with patch.object(h.browser, "observe_desktop", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "TRIAL_ROUTE"):
                trial._build("illustration", self.store, self.req)
            self.req["plans"] = air.plans()
            files, digest, size = trial._build("illustration", self.store, self.req)
        blob = h.archive.package(files)
        self.assertEqual((len(files), h.sha(blob), len(blob)), (25, digest, size))


class IllustrationEndToEnd(art.Setup):
    def setUp(self):
        with patch.object(art.sim, "CORE", flight.CORE):
            super().setUp()
        store = self.store / ".maoe-independent"
        store.mkdir(mode=0o700)
        (self.store/"helmet").rename(store/"helmet")
        self.store = store
        self.req["plans"] = air.plans()

    def test_observe_then_keep_and_verify_without_new_game(self):
        pre = self.send()
        result = self.send(confirm=pre["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]])
        original = self.send(audit=pre["seal"])
        payload = dict(sourceRelease="a"*40, seal=pre["seal"], zip=pre["zip"], request=self.req)
        calls = []

        def pipe(orders, online):
            self.assertEqual([], orders)
            calls.append(online)
            return dict(binding="b"*64, patches=[])

        def local(**flags):
            return trial.handoff(self.store, "test", "d"*40, "illustration",
                                 dict(payload, **flags), lambda: None, pipe)

        with patch.object(h.lab, "git", return_value="a"*40), \
                patch.object(h.browser, "observe_desktop", side_effect=AssertionError):
            fresh = local()
            pin = fresh["trial"]
            self.assertEqual(local(keep=pin)["status"], "retained")
            self.assertEqual(local(inspect=pin)["status"], "verified")
            self.assertEqual(sum(calls), 1)
            self.assertEqual(self.send(audit=pre["seal"]), original)
        packed = self.store/"helmet"/"trials"/pin/"game.zip"
        self.assertEqual((h.sha(packed.read_bytes()), packed.stat().st_size),
                         (pre["zip"], pre["bytes"]))


class FourChapters(unittest.TestCase):
    def test_rebuild_full_only(self):
        req = book.fixture()
        full = req["plans"]
        for excluded in ("entry", "cancel"):
            req["plans"] = route.plans(drags(440), excluded)
            with self.assertRaisesRegex(ValueError, "TRIAL_ROUTE"):
                trial._build("book", None, req)
        req["plans"] = full
        with patch.object(h.browser, "observe_desktop", side_effect=AssertionError):
            files, digest, size = trial._build("book", None, req)
        blob = h.archive.package(files)
        self.assertEqual((len(files), h.sha(blob), len(blob)), (34, digest, size))


class Handoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve()/".maoe-independent"
        self.store.mkdir(mode=0o700)
        (self.store/"helmet").mkdir(mode=0o700)
        self.assertFalse((self.store/"helmet"/"trials").exists())
        self.parts = {"index.html": b"<!doctype html><p>test</p>"}
        self.blob = h.archive.package(self.parts)
        self.req = dict(sourceRelease="1"*40, seal="a"*64, zip=h.sha(self.blob), request={})
        self.enterContext(patch.object(h.browser, "observe_desktop", side_effect=AssertionError))
        self.git = self.enterContext(patch.object(h.lab, "git", return_value="1"*40))
        self.builder = self.enterContext(patch.object(trial, "_build", return_value=(
            self.parts, h.sha(self.blob), len(self.blob))))
        self.audit = self.enterContext(patch.object(trial.evidence, "verify_observation",
                                                    return_value="c"*64))
        self.online = 0
        self.drift = False

    def send(self, **fields):
        def pipe(orders, online):
            self.assertEqual(orders, [])
            self.online += int(online)
            return dict(binding=("d" if online and self.drift else "b")*64, patches=[])
        return trial.handoff(self.store, "game", "2"*40, "book", dict(self.req, **fields),
                             lambda: None, pipe)

    def test_identity_preview_retention_and_read_only_recovery(self):
        preview = self.send()
        key = preview["trial"]
        path = self.store/"helmet"/"trials"/key
        self.assertFalse(path.parent.exists())
        self.assertEqual(self.online, 0)
        self.assertEqual(preview["sourceRelease"], "1"*40)
        self.assertEqual(preview["release"], "2"*40)
        self.assertTrue(preview["readOnly"])
        self.assertFalse(preview["executed"] or preview["accepted"] or preview["submitted"]
                         or preview["rightsVerified"])
        with self.assertRaises((ValueError, OSError)):
            self.send(inspect=key)
        self.assertFalse(path.parent.exists())
        self.assertEqual(self.send(keep=key), dict(preview, readOnly=False, status="retained"))
        self.assertEqual(self.online, 1)
        self.assertEqual((path/"game.zip").read_bytes(), self.blob)
        self.assertEqual(h.sha((path/"receipt.json").read_bytes()), key)
        before = {f: f.stat().st_mtime_ns for f in path.iterdir()}
        self.assertEqual(self.send(inspect=key), dict(preview, status="verified"))
        self.assertEqual(self.online, 1)
        with self.assertRaises((ValueError, OSError)):
            self.send(keep=key)
        self.assertEqual({f: f.stat().st_mtime_ns for f in path.iterdir()}, before)

    def test_malformed_requests_do_not_persist(self):
        for changes in (dict(keep="a"*64, inspect="a"*64), dict(path="a"),
                        dict(keep=False), dict(keep="1"*64), dict(zip="a"*64),
                        dict(seal="x"), dict(sourceRelease="not-a-sha")):
            with self.assertRaises(ValueError):
                self.send(**changes)
        self.assertEqual(self.online, 0)
        self.assertFalse((self.store/"helmet"/"trials").exists())

    def test_require_registered_ancestor(self):
        for stage in (["3"*40], ["1"*40, "5"*40]):
            self.git.side_effect = stage
            with self.assertRaisesRegex(ValueError, "TRIAL_(VERSION|ANCESTOR)"):
                self.send()
        self.builder.assert_not_called()
        self.audit.assert_not_called()

    def test_source_evidence_or_binding_drift(self):
        key = self.send()["trial"]
        self.drift = True
        with self.assertRaisesRegex(ValueError, "TRIAL_BINDING"):
            self.send(keep=key)
        self.drift = False
        self.audit.return_value = "f"*64
        with self.assertRaisesRegex(ValueError, "TRIAL_TOKEN"):
            self.send(keep=key)
        self.audit.side_effect = ValueError("CHANGED")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(keep=key)
        self.assertEqual(self.online, 1)
        self.assertFalse((self.store/"helmet"/"trials").exists())

    def test_unbound_file_bytes_never_reach_storage(self):
        self.parts["index.html"] += b" "
        with self.assertRaisesRegex(ValueError, "TRIAL_ARCHIVE"):
            self.send()
        self.audit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
