"""Synthetic density query, history gates and offline worker integration."""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density as app  # noqa: E402
import helmet_ground_test as prior  # noqa: E402

t, h = app.terrain, app.h
SPEC = dict(field="grid", method="query", eye=1.5, limit=3.5, threshold=1.75)
GOOD = dict(hit=True, inside=False, within=True)


class History(unittest.TestCase):
    invoke = prior.History.invoke
    enter = prior.History.send

    def setUp(self):
        prior.History.setUp(self)
        seal = self.enter()["seal"]
        self.enter(confirm=seal)
        self.run.reset_mock()
        self.run.return_value = dict(prior.OK, density=GOOD)
        self.req = dict(self.req, groundRelease=prior.NEW, groundSeal=seal,
                        bindings=[h.sha(bytes([i])) for i in range(7)])
        self.extract = self.enterContext(patch.object(app, "resolve", return_value=app.density.Phase(SPEC)))

    def send(self, **extra):
        return self.invoke(app, "d"*40, dict(self.req, **extra))

    def test_history_and_single_execution(self):
        preview = self.send()
        self.run.assert_not_called()
        result = self.send(confirm=preview["seal"])
        self.assertEqual(result["scope"], "density-contact")
        self.assertEqual(result["sample"]["density"], GOOD)
        self.assertEqual(result["sample"]["contact"], prior.CONTACT)
        self.assertEqual(result, dict(self.send(audit=preview["seal"]), readOnly=False))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=preview["seal"])
        self.assertIsInstance(self.run.call_args.kwargs["ground"], app.density.Phase)
        self.run.assert_awaited_once()
        for f in (self.hub/"densities").rglob("*"):
            if f.is_file():
                self.assertNotIn(b"PRIVATE", f.read_bytes())
                self.assertNotIn(b"query", f.read_bytes())

    def test_drift_and_failed_receipt(self):
        for bad in [dict(bindings=["f"*64]*7), dict(groundSeal="a"*64),
                    dict(key="extra"), dict(bindings=[])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        self.extract.assert_not_called()
        seal = self.send()["seal"]
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(confirm=seal, bindings=list(reversed(self.req["bindings"])))
        self.run.assert_not_called()
        self.run.side_effect = ValueError("DENSITY_RESULT")
        self.assertEqual(self.send(confirm=seal)["code"], "DENSITY_RESULT")
        self.assertEqual(self.send(audit=seal)["status"], "blocked")
        self.run.assert_awaited_once()

    def test_private_rebuild_is_only_for_prior_audit(self):
        with self.assertRaisesRegex(ValueError, "DENSITY_HISTORY"):
            app.ground._handoff(self.root, "test", prior.NEW, {}, self.guard, self.bind, rebuild=True)


class Source(unittest.TestCase):
    def test_private_pipe(self):
        fixture = """import {densityFixture} from './tools/helmet-density-source.test.mjs';
        process.stdout.write(JSON.stringify(densityFixture()))"""
        raw = subprocess.check_output(
            [h.lab.node(h.lab.ROOT), "--input-type=module", "-e", fixture],
            cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, timeout=45)
        request = json.loads(raw, object_pairs_hook=h.unique)
        phase = app.resolve(**request)
        self.assertEqual(phase.observer_digest(), app.density.Phase(SPEC).observer_digest())
        request["bindings"].reverse()
        with self.assertRaisesRegex(ValueError, "DENSITY_"):
            app.resolve(**request)


@unittest.skipUnless(prior.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def test_density_and_contact_share_one_world(self):
        original = prior.fixture.Offline
        original.setUpClass()
        scripts = app.ground.ground.link(original.scripts)
        anchor = b"class Space {"
        self.assertEqual(scripts["host"].count(anchor), 1)
        # This is the synthetic fixture only. The real handoff never changes
        # the host, which must match the three prior script digests.
        sample = b"""class Field {
            query(x,y,z,i,j,k,d) {
                if (this.used || x!==2.5 || y!==145.25 || z!==4.5 ||
                    i!==0 || j!==-1 || k!==0 || d!==3.5) throw 1;
                this.used=true;
                return 1.625;
            }
        }
        class Space { grid=new Field();"""
        scripts["host"] = scripts["host"].replace(anchor, sample)
        phase = app.density.Phase(SPEC)
        data = asyncio.run(t.probe.run(scripts, h.fingerprint(scripts), original.roles,
                                       original.point, phase.observer_digest(), ground=phase))
        self.assertEqual(data["density"], GOOD)
        self.assertEqual(data["contact"], dict(prior.CONTACT, above=False))
        self.assertTrue(data["closed"] and data["ready"])


if __name__ == "__main__":
    unittest.main()
