"""Use the pinned Node bridge end to end, with synthetic TSX and no game import."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_walk_keys as keys  # noqa: E402

lab = keys.h.lab
_FIXTURE = """
import {keysFixture} from './tools/helmet-walk-keys.test.mjs'
import {traceKeys} from './tools/helmet-walk-keys.mjs'
const input=keysFixture()
process.stdout.write(JSON.stringify([input,traceKeys(input)]))
"""


class Bridge(unittest.TestCase):
    def test_proofs_round_trip(self):
        node = lab.node(lab.ROOT)
        self.assertTrue(Path(node).is_absolute())
        fixture, expected = json.loads(subprocess.check_output(
            [node, "--input-type=module", "-e", _FIXTURE],
            cwd=lab.ROOT, timeout=45, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        ))
        proofs = fixture.pop("proofs")
        self.assertEqual(keys.resolve(fixture, proofs), expected)
        self.assertNotEqual(keys.resolve(fixture, proofs[::-1])["proof"], expected["proof"])
        with self.assertRaisesRegex(ValueError, "^KEYS_PROOFS$"):
            keys.resolve(fixture, proofs[:1] * 2)
        with self.assertRaisesRegex(ValueError, "^KEYS_INPUT$"):
            keys.resolve({**fixture, "height": {}}, proofs)


if __name__ == "__main__":
    unittest.main()
