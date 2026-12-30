"""Exercise the stride boundary with synthetic receipts and an in-memory TSX graph."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_stride as app  # noqa: E402
import helmet_walk_test as prev  # noqa: E402

h = app.h
ROWS = [
    dict(
        dict.fromkeys(app._COUNTS, 1),
        count=count,
        bridge=0,
        proof=h.sha(bytes([count])),
        sha256=h.sha(bytes([count, count])),
    )
    for count in (29, 43)
]


class History(unittest.TestCase):
    enter = prev.History.enter
    invoke = prev.History.invoke
    history = prev.History.history

    def setUp(self):
        prev.History.setUp(self)
        old = prev.History.send(self)
        self.req = dict(
            self.req,
            walkRelease=prev.VERSION,
            walkSeal=old["seal"],
            graph=dict(entry="PRIVATE", host="B", files={}, sha256={}, aliases={}),
            graphProof="2" * 64,
            portsProof="3" * 64,
            ports=[],
        )
        self.link = self.enterContext(patch.object(app, "resolve", return_value=ROWS))
        self.resolve.reset_mock()

    def send(self, **changes):
        return self.invoke(app, "f" * 40, dict(self.req, **changes))

    def test_rebuild_previous_and_record_only_hashes(self):
        before = self.history()
        out = self.send()
        self.resolve.assert_called_once()
        self.link.assert_called_once_with(self.req, prev.GOOD["proof"])
        seal = h.sha(
            h.canonical(
                dict(
                    schema=1,
                    project="demo",
                    release="f" * 40,
                    scope="terrain-stride",
                    identity="1" * 64,
                    request=h.sha(h.canonical(self.req)),
                    walk=self.req["walkSeal"],
                    units=ROWS,
                )
            )
        )
        self.assertEqual(
            out,
            dict(
                status="static",
                scope="terrain-stride",
                seal=seal,
                readOnly=True,
                executed=False,
                accepted=False,
                submitted=False,
                rightsVerified=False,
                modelCalls=0,
                units=ROWS,
            ),
        )
        self.assertNotIn(b"PRIVATE", h.canonical(out))
        self.assertNotEqual(self.send(ports=[2])["seal"], seal)
        self.assertNotEqual(self.send(graphProof="f" * 64)["seal"], seal)
        self.assertEqual(self.history(), before)
        self.load.assert_not_called()
        self.run.assert_not_called()

    def test_no_execution_or_ambiguous_index(self):
        for change in [
            dict(confirm="e" * 64),
            dict(audit="e" * 64),
            dict(action=None),
            dict(graph={}),
            dict(graph=dict(self.req["graph"], code="PRIVATE")),
            dict(portsProof="bad"),
            dict(graphProof="4" * 65),
            dict(walkSeal=None),
            *(
                dict(ports=x)
                for x in (None, [True], [1.0], [129], [0], [2, 2], [4, 1], list(range(1, 66)))
            ),
        ]:
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                self.send(**change)
        self.resolve.assert_not_called()
        self.link.assert_not_called()

    def test_stale_source_or_different_history(self):
        for change in (
            dict(walkSeal="2" * 64),
            dict(walkRelease="c" * 40),
            dict(ranges=prev.RANGES[::-1]),
            dict(height=dict(self.req["height"], caller="drift")),
        ):
            with self.assertRaises(ValueError):
                self.send(**change)
        self.link.assert_not_called()

    def test_check_mutation_even_on_exception(self):
        def drift(req, proof):
            req["graph"]["files"]["other"] = "changed"
            raise ValueError("STRIDE_GRAPH")

        self.link.side_effect = drift
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            self.send()
        self.run.assert_not_called()


class Boundary(unittest.TestCase):
    def setUp(self):
        self.req = dict(
            height="PRIVATE",
            bindings=[],
            ranges=[],
            graph={},
            ports=[],
            graphProof="1" * 64,
            portsProof="2" * 64,
        )
        self.enterContext(patch.object(h.lab, "node", return_value="/fixture"))
        self.run = self.enterContext(
            patch.object(app.subprocess, "run", return_value=prev.reply(ROWS))
        )

    def test_private_input_only_via_pipe(self):
        self.assertEqual(app.resolve(self.req, "a" * 64), ROWS)
        args, kw = self.run.call_args
        self.assertNotIn("PRIVATE", str(args))
        self.assertEqual(kw["env"], {"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertEqual(json.loads(kw["input"])["proofs"], ["a" * 64, "1" * 64, "2" * 64])
        self.assertIn(".map(item=>item.summary)", app._PIPE)

    def test_bad_result_or_error_is_not_echoed(self):
        for invalid in (
            b'{"code":"STRIDE_A","code":"STRIDE_B"}',
            b"!" * 4097,
            {},
            {"code": "STRIDE_A", "js": "PRIVATE"},
            {"code": "STRIDE_x/PRIVATE"},
        ):
            self.run.return_value = prev.reply(invalid, 2)
            with self.assertRaisesRegex(ValueError, "^STRIDE_PIPE$"):
                app.resolve(self.req, "a" * 64)
        self.run.return_value = prev.reply({"code": "STRIDE_GRAPH"}, 2)
        with self.assertRaisesRegex(ValueError, "^STRIDE_GRAPH$"):
            app.resolve(self.req, "a" * 64)
        self.run.side_effect = subprocess.TimeoutExpired("PRIVATE", 1)
        with self.assertRaisesRegex(ValueError, "^STRIDE_PIPE$"):
            app.resolve(self.req, "a" * 64)

    def test_shape_and_monotonic_counts(self):
        for k, v in [
            ("js", "PRIVATE"),
            ("world", 2),
            ("count", 29),
            ("redirects", 2),
            ("host", 0),
            ("bridge", 1),
            ("proof", ROWS[0]["proof"]),
            *((k, True) for k in app._COUNTS),
        ]:
            rows = deepcopy(ROWS)
            rows[1][k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                app._validate(rows, [])


class Integration(unittest.TestCase):
    def test_real_compiler_on_synthetic_project(self):
        fixture = """import {strideFixture} from './tools/helmet-walk-link.test.mjs'
        process.stdout.write(JSON.stringify(strideFixture()))"""
        raw = subprocess.check_output(
            [h.lab.node(h.lab.ROOT), "--input-type=module", "-e", fixture],
            cwd=h.lab.ROOT,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            timeout=60,
        )
        data = json.loads(raw, object_pairs_hook=h.unique)
        walk, graph, ports = data.pop("proofs")
        req = dict(data, graphProof=graph, portsProof=ports)
        rows = app.resolve(req, walk)
        self.assertEqual([(x["count"], x["modules"]) for x in rows], [(29, 1), (43, 2)])
        self.assertEqual(rows[1]["packages"], 1)
        with self.assertRaisesRegex(ValueError, "^STRIDE_GRAPH$"):
            app.resolve(dict(req, portsProof="0" * 64), walk)


if __name__ == "__main__":
    unittest.main()
