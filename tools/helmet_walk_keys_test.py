"""Synthetic stride history, an isolated parser stub and a read-only keyboard receipt."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_stride_test as prior  # noqa: E402
import helmet_walk_keys as app  # noqa: E402

h = app.h
VERSION = "1" * 40
PROOFS = [row["proof"] for row in prior.ROWS]
GOOD = dict(listeners=3, removals=3, handlers=2, bindings=1, globals=0, shared=0, calls=3,
            proof=h.sha(b"fixture"))
reply = prior.prev.reply


class History(unittest.TestCase):
    enter = prior.History.enter
    invoke = prior.History.invoke
    history = prior.History.history

    def setUp(self):
        prior.History.setUp(self)
        self.old = prior.History.send(self)
        self.req.update(strideRelease="f" * 40, strideSeal=self.old["seal"])
        for mock in (self.resolve, self.link, self.bind, app.terrain.trial._history):
            mock.reset_mock()
        self.trace = self.enterContext(patch.object(app, "resolve", return_value=GOOD))

    def send(self, **changes):
        return self.invoke(app, VERSION, dict(self.req, **changes))

    def test_rebuild_both_units_and_seal_without_writes(self):
        before = self.history()
        out = self.send()
        self.resolve.assert_called_once()
        self.link.assert_called_once()
        self.trace.assert_called_once_with(self.req, PROOFS)
        self.assertEqual(app.terrain.trial._history.call_args_list[0].args, ("f" * 40, VERSION))
        seal = h.sha(h.canonical(dict(
            schema=1, project="demo", release=VERSION, scope="terrain-walk-keys",
            identity="1" * 64, request=h.sha(h.canonical(self.req)), stride=self.old["seal"],
            result=GOOD,
        )))
        self.assertEqual(out, dict(
            GOOD, status="static", scope="terrain-walk-keys", seal=seal, readOnly=True,
            executed=False, accepted=False, submitted=False, rightsVerified=False, modelCalls=0,
        ))
        self.trace.return_value = dict(GOOD, calls=0)
        self.assertNotEqual(self.send()["seal"], seal)
        self.assertNotIn(b"PRIVATE", h.canonical(out))
        self.assertTrue(all(c.args == ([], False) for c in self.bind.call_args_list))
        self.assertEqual(before, self.history())
        self.load.assert_not_called()
        self.run.assert_not_called()

    def test_no_caller_overrides(self):
        for field in ("confirm", "audit", "proofs", "code", "path"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^SCOPE$"):
                self.send(**{field: "b" * 64})
        self.link.assert_not_called()
        self.trace.assert_not_called()

    def test_stale_history_or_changed_compilation(self):
        for change in (
            dict(strideRelease="c"*40), dict(strideSeal="a"*64), dict(walkSeal="b"*64),
            dict(graphProof="c"*64), dict(ranges=self.req["ranges"][::-1]),
        ):
            with self.subTest(field=list(change)), self.assertRaises(ValueError):
                self.send(**change)
        self.link.return_value = [prior.ROWS[0], dict(prior.ROWS[1], proof="a" * 64)]
        with self.assertRaisesRegex(ValueError, "^KEYS_HISTORY$"):
            self.send()
        receipt = self.hub / "densities" / self.req["densitySeal"] / "receipt.sha256"
        receipt.write_bytes(b"9" * 64)
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            self.send()
        self.trace.assert_not_called()

    def test_malformed_ancestor_is_not_evidence(self):
        for change in (
            dict(accepted=0), dict(scope="terrain-walk"), dict(readOnly=1),
            dict(status="observed"), dict(executed=True), dict(extra="PRIVATE"),
            dict(units=prior.ROWS[::-1]),
        ):
            with patch.object(app.stride, "handoff", return_value=dict(self.old, **change)), \
                    self.assertRaises(ValueError):
                self.send()
        self.trace.assert_not_called()

    def test_identity_or_request_drift_even_on_failure(self):
        def drift(request, proofs):
            request["ports"].append(5)
            raise ValueError("KEYS_TARGET")

        self.trace.side_effect = drift
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            self.send()
        self.req["ports"].clear()

        def rebound(request, proofs):
            self.bind.return_value["binding"] = "a" * 64
            return GOOD

        self.trace.side_effect = rebound
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            self.send()


class Boundary(unittest.TestCase):
    def setUp(self):
        self.node = self.enterContext(patch.object(h.lab, "node", return_value="/fixture"))
        self.run = self.enterContext(patch.object(app.subprocess, "run", return_value=reply(GOOD)))
        self.payload = dict(height="PRIVATE", ranges=[], bindings=[], ports=[1], proofs=PROOFS)
        self.request = dict(self.payload, graph=dict(private="ignored"), proofs=["ignored"])

    def test_exact_pipe_and_pinned_runtime(self):
        self.assertEqual(app.resolve(self.request, PROOFS), GOOD)
        args, kw = self.run.call_args
        self.assertEqual(args[0][0], "/fixture")
        self.assertNotIn("PRIVATE", str(args))
        self.assertEqual(json.loads(kw["input"]), self.payload)
        self.assertEqual(kw["cwd"], h.lab.ROOT)
        self.assertEqual(kw["env"], {"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.node.return_value = "relative"
        with self.assertRaisesRegex(ValueError, "^KEYS_RUNTIME$"):
            app.resolve(self.request, PROOFS)
        self.run.assert_called_once()

    def test_no_extra_fields_booleans_or_invalid_counts(self):
        for key, value in (
            ("source", "PRIVATE"), ("proof", "A" * 64), ("listeners", 2),
            ("removals", 4), ("handlers", 1), ("bindings", -1),
            ("calls", 1 << 30), ("shared", 1.0), *((k, False) for k in GOOD),
        ):
            self.run.return_value = reply(dict(GOOD, **{key: value}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "^KEYS_RESULT$"):
                app.resolve(self.request, PROOFS)

    def test_only_fixed_error_codes_pass(self):
        for bad in (b"", b"!"*4097, b"\xff", b'{"code":"KEYS_A","code":"KEYS_B"}',
                    dict(code="KEYS_A", extra="PRIVATE"), dict(code="PRIVATE"),
                    dict(code="KEYS_a/PRIVATE")):
            self.run.return_value = reply(bad, 2)
            with self.assertRaisesRegex(ValueError, "^KEYS_PIPE$"):
                app.resolve(self.request, PROOFS)
        self.run.return_value = reply(dict(code="KEYS_PAIR"), 2)
        with self.assertRaisesRegex(ValueError, "^KEYS_PAIR$"):
            app.resolve(self.request, PROOFS)
        self.run.side_effect = subprocess.TimeoutExpired("PRIVATE", 1)
        with self.assertRaisesRegex(ValueError, "^KEYS_PIPE$"):
            app.resolve(self.request, PROOFS)


if __name__ == "__main__":
    unittest.main()
