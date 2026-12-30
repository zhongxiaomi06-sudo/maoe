"""Only synthetic room declarations. No application or external module executes."""

import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bind_test as fixture  # noqa: E402
import helmet_room_scope as scope  # noqa: E402

bind, h = scope.bind, scope.h


class StaticScope(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(bind.room.library, "read_library",
                                       return_value=({}, fixture._LIBRARY)))
        self.enterContext(patch.object(bind.glb, "verify", return_value=fixture._REPORT))
        self.enterContext(patch.object(bind.room.render, "_run", side_effect=AssertionError))

    def prepared(self, *, scoped=True):
        req = fixture._request()
        if scoped:
            program = """
import {readFileSync} from 'node:fs';
import {scopeFixture} from './tools/helmet-room-scope.test.mjs';
process.stdout.write(scopeFixture(JSON.parse(readFileSync(0,'utf8'))));
"""
            body = subprocess.check_output(
                [h.lab.node(h.lab.ROOT), "--input-type=module", "-e", program],
                cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
                input=h.canonical(dict(names=fixture._NAMES, keys=fixture._KEYS)), timeout=30)
            req["scene"] = fixture._source(body.decode(), 32126)
            req["sha256"][0] = fixture.sha(req["scene"])
        return dict(req, roomProof=bind.verify(req)["roomProof"])

    def test_bind_both_real_checkers(self):
        req = self.prepared()
        before = h.canonical(req)
        report = scope.verify(req)
        platform = h.sha(scope._PLATFORM.read_bytes())
        counts = dict(accesses=71, constructors=23, constants=1, host=2, returned=1)
        proof = ["room-scope", 1, req["roomProof"], fixture._LIBRARY, platform, counts]
        self.assertEqual(report, dict(
            status="static", roomProof=req["roomProof"], libraryProof=fixture._LIBRARY,
            platform=platform, counts=counts, scopeProof=h.sha(h.canonical(proof)),
            executed=False, accepted=False, submitted=False, modelCalls=0))
        self.assertEqual(before, h.canonical(req))

    def test_previous_room_proof_cannot_authorize_an_unknown_scope(self):
        req = self.prepared(scoped=False)
        with self.assertRaisesRegex(ValueError, "^ROOM_SCOPE_"):
            scope.verify(req)
        with patch.object(scope, "inspect", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "ROOM_SCOPE_HISTORY"):
                scope.verify(dict(req, roomProof="0"*64))
            with self.assertRaisesRegex(ValueError, "ROOM_SCOPE_INPUT"):
                scope.verify(dict(req, extra=True))

    def test_fake_results_rejected(self):
        for status, row, code in (
            (0, dict(scope._SCOPE, host=True), "COUNTS"),
            (0, dict(scope._SCOPE, extra=1), "COUNTS"),
            (2, dict(code="ROOM_SCOPE_PRIVATE:detail"), "PIPE"),
            (2, dict(code="ROOM_SCOPE_TARGET"), "TARGET"),
        ):
            fake = SimpleNamespace(stdout=h.canonical(row), returncode=status)
            with patch.object(scope.subprocess, "run", return_value=fake):
                with self.assertRaisesRegex(ValueError, "^ROOM_SCOPE_"+code+"$"):
                    scope.inspect("never parsed")

    def test_cli_privacy(self):
        for body in (b'{"roomProof":"PRIVATE_INPUT"}', b'{"x":1,"x":2}'):
            result = subprocess.run([sys.executable, "-IB", scope.__file__],
                                    input=body, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(b"PRIVATE", result.stdout+result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
