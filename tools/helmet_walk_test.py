"""Synthetic density history, wire checks and a real parser run on a TSX fixture."""

from contextlib import nullcontext
from copy import deepcopy
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_test as prior  # noqa: E402
import helmet_walk as app  # noqa: E402

h, t = app.h, app.terrain
VERSION = "e"*40
RANGES = [h.sha(b"first span"), h.sha(b"extended span")]
GOOD = dict(statements=80, parameters=2, arguments=2, ground=21, collision=27, update=29, camera=43,
            spans=[dict(count=29, outer=11, globals=0, writes=4, sha256=RANGES[0]),
                   dict(count=43, outer=18, globals=2, writes=6, sha256=RANGES[1])],
            proof=h.sha(b"static inspection"))


def reply(out, code=0):
    return subprocess.CompletedProcess([], code, stdout=out if type(out) is bytes else h.canonical(out))


class History(unittest.TestCase):
    enter = prior.History.enter
    invoke = prior.History.invoke

    def setUp(self):
        prior.History.setUp(self)
        seal = prior.History.send(self)["seal"]
        self.previous = prior.History.send(self, confirm=seal)
        self.req = dict(self.req, densityRelease="d"*40, densitySeal=seal, ranges=RANGES.copy())
        self.resolve = self.enterContext(patch.object(app, "resolve", return_value=GOOD))
        for mock in (self.load, self.run, self.bind, self.guard, t.trial._history):
            mock.reset_mock()

    def send(self, **changes):
        return self.invoke(app, VERSION, dict(self.req, **changes))

    def history(self):
        return {f: (f.stat().st_mtime_ns, f.read_bytes() if f.is_file() else None)
                for f in self.root.rglob("*")}

    def test_static_receipt_is_bound_and_read_only(self):
        before = self.history()
        with patch.object(app.density, "_handoff", wraps=app.density._handoff) as audit:
            out = self.send()
        audit.assert_called_once_with(self.root, "demo", "d"*40,
                                      {**{k: self.req[k] for k in app.density.FIELDS},
                                       "audit": self.req["densitySeal"]},
                                      self.guard, self.bind, rebuild=True)
        self.assertEqual(t.trial._history.call_args_list[0].args, ("d"*40, VERSION))
        self.resolve.assert_called_once_with(self.req["height"], self.req["bindings"], RANGES)
        seal = h.sha(h.canonical(dict(schema=1, project="demo", release=VERSION, scope="terrain-walk",
                                     identity="1"*64, request=h.sha(h.canonical(self.req)),
                                     files=self.previous["files"], result=GOOD)))
        self.assertEqual(out, dict(GOOD, status="static", readOnly=True, scope="terrain-walk",
                                   rightsVerified=False, accepted=False, submitted=False,
                                   executed=False, modelCalls=0, seal=seal))
        for word in (b"demo", b"PRIVATE", b"query", str(self.root).encode()):
            self.assertNotIn(word, h.canonical(out))
        self.assertNotEqual(self.invoke(app, "f"*40, self.req)["seal"], seal)
        self.assertEqual(self.history(), before)
        self.assertTrue(all(c.args == ([], False) for c in self.bind.call_args_list))
        self.run.assert_not_called()
        self.load.assert_not_called()

    def test_strict_read_only_request(self):
        with patch.object(app.density, "_handoff") as audit:
            for fields in (dict(confirm="f"*64), dict(audit="f"*64), dict(extra=False),
                           dict(ranges=[]), dict(ranges=None), dict(ranges=RANGES[:1]),
                           dict(ranges=RANGES+["b"*64]), dict(ranges=RANGES[:1]*2),
                           dict(ranges=["A"*64, RANGES[1]]), dict(ranges=["a"*63, RANGES[1]]),
                           dict(ranges=[True, RANGES[1]]), dict(densitySeal="bad")):
                with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                    self.send(**fields)
            audit.assert_not_called()
        self.resolve.assert_not_called()

    def test_prior_receipt_and_rebuilt_files_are_required(self):
        for fields in (dict(densityRelease="f"*40), dict(densitySeal="3"*64),
                       dict(bindings=self.req["bindings"][::-1]),
                       dict(height=dict(self.req["height"], caller="drift"))):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                self.send(**fields)
        receipt = self.hub / "densities" / self.req["densitySeal"] / "receipt.sha256"
        receipt.write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.resolve.assert_not_called()
        self.run.assert_not_called()

    def test_wrong_ancestor_cannot_become_static_evidence(self):
        old = {k: self.req[k] for k in app.density.FIELDS}
        old["audit"] = self.req["densitySeal"]
        prior_result, scripts, *_ = app.density._handoff(
            self.root, "demo", self.req["densityRelease"], old, self.guard, self.bind, rebuild=True)
        self.assertEqual(h.fingerprint(scripts), self.previous["files"])
        for change in (dict(status="blocked"), dict(readOnly=False), dict(current=False),
                       dict(verified=1), dict(scope="terrain-edit"), dict(release=VERSION),
                       dict(seal="a"*64), dict(files={})):
            with self.subTest(change=change), patch.object(
                    app.density, "_handoff", return_value=(dict(prior_result, **change),
                    scripts, None, None, None)), self.assertRaisesRegex(ValueError, "WALK_HISTORY"):
                self.send()
        self.resolve.assert_not_called()

    def test_source_and_identity_are_rechecked_after_parsing(self):
        def drift(height, bindings, ranges):
            self.bind.return_value = dict(binding="5"*64, patches=[])
            return GOOD

        self.resolve.side_effect = drift
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.resolve.assert_called_once()
        self.run.assert_not_called()

    def test_request_mutation_fails_closed(self):
        def drift(height, bindings, ranges):
            height["caller"] = "drift"
            return GOOD

        self.resolve.side_effect = drift
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send()
        self.resolve.assert_called_once()
        self.run.assert_not_called()

    def test_cli_rejects_duplicate_and_extra_keys(self):
        for raw, code in ((h.canonical(self.req), 0),
                          (h.canonical({**self.req, "confirm": "5"*64}), 2),
                          (b'{"ranges":[],"ranges":[]}', 2)):
            with patch.object(sys, "argv", ["walk", "demo", "--release", VERSION]), \
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw))), \
                    patch.object(sys, "stdout", io.StringIO()) as out, \
                    patch.object(t.world, "_session", side_effect=lambda key, version, req, handler:
                                 handler(self.root, key, version, req, self.guard, self.bind)):
                self.assertEqual(t.main(app.handoff, limit=app.LIMIT), code)
                self.assertEqual(json.loads(out.getvalue())["status"], "static" if not code else "blocked")
        self.resolve.assert_called_once()

    def test_session_rejects_frozen_order_drift(self):
        held = ["a"*64]
        bind = Mock(return_value=dict(binding="5"*64, patches=[]))
        with patch.object(h, "controller_session", return_value=nullcontext(
                (self.root, self.guard, bind))), patch.object(
                h.registry, "idle", side_effect=[held, held, held, []]), \
                self.assertRaisesRegex(ValueError, "CHANGED"):
            t.world._session("demo", VERSION, self.req, app.handoff)
        self.resolve.assert_not_called()


class Source(unittest.TestCase):
    def setUp(self):
        self.node = self.enterContext(patch.object(h.lab, "node", return_value="/fixture"))
        self.run = self.enterContext(patch.object(app.subprocess, "run", return_value=reply(GOOD)))
        self.args = dict(height=dict(caller="PRIVATE"), bindings=[h.sha(bytes([i])) for i in range(7)],
                         ranges=RANGES)

    def test_fixed_command_and_stdin(self):
        self.assertEqual(app.resolve(**self.args), GOOD)
        self.node.assert_called_once_with(h.lab.ROOT)
        self.run.assert_called_once_with(
            ["/fixture", "--max-old-space-size=512", "--input-type=module", "-e", app._PIPE],
            cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=80,
            input=h.canonical(self.args))
        self.assertIn("walkSource(height,bindings,ranges)", app._PIPE)
        self.assertNotIn("PRIVATE", app._PIPE)
        self.node.return_value = "relative"
        with self.assertRaisesRegex(ValueError, "WALK_RUNTIME"):
            app.resolve(**self.args)
        self.run.assert_called_once()

    def test_bad_range_digests_never_start_parser(self):
        for ranges in ([RANGES[0]]*2, ["", RANGES[0]], [False, RANGES[1]]):
            with self.assertRaisesRegex(ValueError, "^WALK_RANGES$"):
                app.resolve(**dict(self.args, ranges=ranges))
        self.node.assert_not_called()
        self.run.assert_not_called()

    def test_strict_pipe_and_error_redaction(self):
        for raw in (b"", b"x"*4097, b"\xff", b'{"x":1,"x":2}', b"[]"):
            self.run.return_value = reply(raw)
            with self.assertRaisesRegex(ValueError, "^WALK_"):
                app.resolve(**self.args)
        for response in (dict(code="OTHER_PARSE"), dict(code="WALK_1"), dict(code=False),
                         dict(code="WALK_ERROR", secret="PRIVATE"), dict(code="WALK_ secret")):
            self.run.return_value = reply(response, 2)
            with self.assertRaisesRegex(ValueError, "^WALK_PIPE$"):
                app.resolve(**self.args)
        self.run.return_value = reply(dict(code="WALK_RANGE"), 2)
        with self.assertRaisesRegex(ValueError, "^WALK_RANGE$"):
            app.resolve(**self.args)
        self.run.side_effect = subprocess.TimeoutExpired("PRIVATE", 80)
        with self.assertRaisesRegex(ValueError, "^WALK_PIPE$"):
            app.resolve(**self.args)

    def test_shape_counts_and_range_order(self):
        for field in app._COUNTS:
            for value in (True, float(GOOD[field]), GOOD[field]+1):
                self.run.return_value = reply(dict(GOOD, **{field: value}))
                with self.assertRaisesRegex(ValueError, "^WALK_RESULT$"):
                    app.resolve(**self.args)
        for bad in (dict(proof="a"*63), dict(proof=None), dict(script="PRIVATE"),
                    dict(spans=GOOD["spans"][:1]), dict(spans=GOOD["spans"][::-1])):
            self.run.return_value = reply(dict(GOOD, **bad))
            with self.assertRaisesRegex(ValueError, "^WALK_"):
                app.resolve(**self.args)
        for field, value in (("sha256", RANGES[0]), ("count", 43.0), ("outer", False),
                             ("globals", -1), ("writes", 2**53), ("unknown", True)):
            out = deepcopy(GOOD)
            out["spans"][1][field] = value
            self.run.return_value = reply(out)
            with self.assertRaisesRegex(ValueError, "^WALK_SPANS$"):
                app.resolve(**self.args)
        self.run.return_value = reply(GOOD)
        with self.assertRaisesRegex(ValueError, "^WALK_SPANS$"):
            app.resolve(**dict(self.args, ranges=RANGES[::-1]))


class Integration(unittest.TestCase):
    def test_bound_typescript_frame_and_tampered_interval(self):
        fixture = """import {walkFixture} from './tools/helmet-walk-source.test.mjs'
        process.stdout.write(JSON.stringify(walkFixture()))"""
        raw = subprocess.check_output(
            [h.lab.node(h.lab.ROOT), "--input-type=module", "-e", fixture],
            cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, timeout=45)
        request = json.loads(raw, object_pairs_hook=h.unique)
        out = app.resolve(**request)
        self.assertEqual([item["sha256"] for item in out["spans"]], request["ranges"])
        self.assertEqual([(s["outer"], s["globals"], s["writes"]) for s in out["spans"]],
                         [(3, 1, 4), (4, 2, 5)])
        request["ranges"].reverse()
        with self.assertRaisesRegex(ValueError, "^WALK_RANGE$"):
            app.resolve(**request)


if __name__ == "__main__":
    unittest.main()
