"""Local synthetic checks for the density layer. No browser or project required."""

import hashlib
from itertools import product
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_probe as density  # noqa: E402

NODE = Path(__file__).resolve().parents[1] / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
SPEC = dict(field="target", method="probe", eye=1.5, threshold=1.8, limit=3)
GROUND = dict(ready=True, closed=True, pool=2, sent=6, received=3,
              detailSent=0, detailReceived=0, requests=5, visible=1, hidden=1,
              vertices=3, triangles=1, bytes=120,
              contact=dict(hit=True, above=True, upward=True, consistent=True))
HIT = dict(hit=True, inside=False, within=True)


class Density(unittest.TestCase):
    def test_binding(self):
        for bad in [None, [], {}, dict(SPEC, extra=True), dict(SPEC, eye=True),
                    dict(SPEC, limit=10**500), dict(SPEC, eye=0), dict(SPEC, threshold=1.5),
                    dict(SPEC, threshold=3), dict(SPEC, limit=float("inf")),
                    dict(SPEC, eye=float("nan")), dict(SPEC, threshold="2")]:
            with self.assertRaisesRegex(ValueError, "DENSITY_SPEC"):
                density.Phase(bad)
        for k in ["field", "method"]:
            for name in ["constructor", "__proto__", "prototype", "then", "toString",
                         "__maoeProbe", "x[0]", "x.y", "1x", "a"*65, "a\n", "é", None, {}, ""]:
                with self.assertRaisesRegex(ValueError, "DENSITY_SPEC"):
                    density.Phase({**SPEC, k: name})

    def test_extension_only(self):
        before = density.ground._observer()
        bound = SPEC.copy()
        phase = density.Phase(bound)
        bound["limit"] = 9
        body = phase._observer()
        self.assertEqual(phase.observer_digest(), hashlib.sha256(body).hexdigest())
        self.assertEqual(phase.observer_digest(), density.Phase(dict(reversed(SPEC.items()))).observer_digest())
        for k, v in [("threshold", 2), ("limit", 4), ("eye", 1.4), ("field", "f"), ("method", "m")]:
            self.assertNotEqual(phase.observer_digest(), density.Phase({**SPEC, k: v}).observer_digest())
        self.assertEqual(density.ground._observer(), before)
        self.assertNotIn(b"queryDensity", before)
        self.assertEqual(phase.EXTRA, {"contact", "density"})
        self.assertTrue(phase.CODES > density.ground.CODES)
        self.assertIn(b"const densitySpec=Object.freeze(", body)
        self.assertIn(b"ensure(!densityBusy,'DENSITY_MESSAGES')", body)
        self.assertEqual(body.count(b"queryDensity(world,Class,arg,p,densitySpec,active)"), 1)
        self.assertLess(body.index(b"const sample=inspect(world,Class,arg)"), body.index(b"densitySample=queryDensity("))
        self.assertLess(body.index(b"densitySample=queryDensity("), body.index(b"apply(stop,w,[])"))
        subprocess.run([NODE, "--check", "-"], input=body, capture_output=True, check=True)

    def test_separate_receipts(self):
        phase = density.Phase(SPEC)
        for hit, inside, within in product((True, False), repeat=3):
            sample = dict(GROUND, density=dict(hit=hit, inside=inside, within=within))
            if inside <= within <= hit:
                phase.validate(sample)
            else:
                with self.assertRaisesRegex(ValueError, "DENSITY_SNAPSHOT"):
                    phase.validate(sample)
        phase.validate(dict(GROUND, contact=dict.fromkeys(GROUND["contact"], False), density=HIT))
        for bad in [None, [], {}, dict(HIT, hit=1), dict(HIT, inside=0), dict(HIT, raw=2)]:
            with self.assertRaisesRegex(ValueError, "DENSITY_SNAPSHOT"):
                phase.validate(dict(GROUND, density=bad))
        with self.assertRaisesRegex(ValueError, "GROUND_SNAPSHOT"):
            phase.validate(dict(GROUND, contact={}, density=HIT))
        with self.assertRaisesRegex(ValueError, "TERRAIN_RECEIPT"):
            phase.validate(dict(GROUND, ready=False, density=HIT))
        with self.assertRaisesRegex(ValueError, "TERRAIN_RECEIPT"):
            density.ground.validate(dict(GROUND, density=HIT))


if __name__ == "__main__":
    unittest.main()
