"""Synthetic eight-byte WASM module. No downloads, project input or decoder source."""
import asyncio
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_decoder_ready as d  # noqa: E402
import helmet_decoder_archive_test as fixtures  # noqa: E402


BASE = """const b=new Uint8Array([0,97,115,109,1,0,0,0]);
const supported=WebAssembly.validate(b);
const ready=WebAssembly.instantiate(b).then(()=>undefined);
var MeshoptDecoder={supported, ready, decodeGltfBuffer(){throw Error('not used')}};"""
SAMPLE = dict(validations=1, feature=True, starts=1, instances=1, wasmBytes=8)


class ReceiptTest(unittest.TestCase):
    def test_synthetic_archive_to_ready_receipt(self):
        raw = BASE.encode("ascii")
        rows = fixtures.members()
        rows[0] = (fixtures.SCRIPT, raw)
        blob = fixtures.archive(rows)
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.multiple(d, ARCHIVE_SHA512=hashlib.sha512(blob).hexdigest(),
                           SCRIPT_SHA256=hashlib.sha256(raw).hexdigest(), SCRIPT_SIZE=len(raw),
                           LICENSE_SHA256=hashlib.sha256(fixtures.NOTICE).hexdigest()),
            patch.object(sys, "argv", ["helmet_decoder_ready.py"]),
            patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(blob))),
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err),
        ):
            self.assertEqual(d.main(), 0)
            self.assertEqual(json.loads(out.getvalue()), d.receipt(SAMPLE))
            self.assertEqual(err.getvalue(), "")

    def test_counts_are_exact(self):
        for k in ("starts", "validations", "instances"):
            for value in (True, 2, 0, 1.0, None):
                with self.subTest(k=k, value=value), self.assertRaises(d.Refusal):
                    d.receipt(dict(SAMPLE, **{k: value}))
        for changed in (dict(feature=1), dict(wasmBytes=True), dict(wasmBytes=-1),
                        dict(wasmBytes=d.MAX_ARCHIVE + 1), dict(source="unexpected")):
            with self.assertRaises(d.Refusal):
                d.receipt(dict(SAMPLE, **changed))
        for bad in (None, {}, [], "not a code", "EXPORT", "POLICY"):
            with self.assertRaises(d.Refusal):
                d.receipt(bad)

    def test_preflight_refuses_foreign_script_before_browser(self):
        with patch.object(d.desktop, "_browser") as launch, self.assertRaises(d.Refusal):
            asyncio.run(d._run(BASE.encode()))
        launch.assert_not_called()

    def test_script_integrity_and_policy(self):
        page, headers = d.resources()
        csp = headers["Content-Security-Policy"]
        self.assertEqual(page.count("<script "), 1)
        self.assertIn("'"+page.split('integrity="')[1].split('"')[0]+"'", csp)
        for term in ("'wasm-unsafe-eval'", "worker-src 'none'", "connect-src 'none'",
                     "default-src 'none'", "script-src-attr 'none'"):
            self.assertIn(term, csp)
        for term in ("'unsafe-eval'", "'unsafe-inline'", "'self'", "blob:", "data:"):
            self.assertNotIn(term, csp)
        self.assertNotIn("wasm-unsafe-eval", d.ui.headers("")["Content-Security-Policy"])

    def test_feature_fallback_and_proof(self):
        oracle = ["upstream-ready-v1", d.ARCHIVE_SHA512, d.SCRIPT_SHA256, d.LICENSE_SHA256,
                  25487, 1079, False, 8]
        actual = d.receipt(dict(SAMPLE, feature=False))
        self.assertEqual(actual["binding"], hashlib.sha256(
            json.dumps(oracle, separators=(",", ":")).encode()).hexdigest())
        self.assertNotEqual(actual["binding"], d.receipt(SAMPLE)["binding"])


class BrowserTest(unittest.IsolatedAsyncioTestCase):
    async def sample(self, browser, fixture):
        data = fixture.encode("ascii")
        with patch.multiple(d, SCRIPT_SIZE=len(data), SCRIPT_SHA256=hashlib.sha256(data).hexdigest()):
            return d.receipt(await asyncio.wait_for(d._drive(browser, data), 15))

    async def test_browser(self):
        async with d.desktop._browser(raster_2d=True) as b:
            r = await self.sample(b, BASE)
            self.assertTrue(r["supported"] and r["ready"] and r["closed"] and r["upstreamOnly"])
            self.assertFalse(r["candidateExecuted"] or r["decoded"] or r["accepted"])
            self.assertEqual((r["requests"], r["instances"], r["workers"]), (2, 1, 0))
            self.assertFalse(b.contexts)
            for source, reason in (
                ("void 0", "EXPORT"),
                (BASE.replace("{supported,", "{supported:1,"), "EXPORT"),
                (BASE.replace("supported, ready,", "supported, ready:{then(){}},"), "EXPORT"),
                (BASE.replace("()=>undefined", "()=>{throw Error('x')}"), "READY|POLICY"),
                (BASE.replace("WebAssembly.instantiate(b)", "Promise.resolve()"), "WASM"),
                (BASE + " WebAssembly.validate(b);", "WASM"),
                (BASE + " try{new Worker('/x.js')}catch{}", "POLICY"),
                (BASE + " try{fetch('/forbidden')}catch{}", "POLICY"),
                (BASE + " try{URL.createObjectURL(new Blob())}catch{}", "POLICY"),
                (BASE + " try{eval('1+1')}catch{}", "POLICY"),
                (BASE + " try{new WebSocket('wss://example.invalid/')}catch{}", "POLICY"),
            ):
                with self.subTest(reason=reason), self.assertRaisesRegex(d.Refusal, reason):
                    await self.sample(b, source)
                self.assertFalse(b.contexts)

    async def test_close_even_when_ready_never_resolves(self):
        async with d.desktop._browser(raster_2d=True) as b:
            with patch.object(d, "_READY_MS", 80), self.assertRaisesRegex(d.Refusal, "TIMEOUT"):
                await self.sample(b, BASE.replace(
                    "supported, ready,", "supported, ready:new Promise(()=>{}),"))
            self.assertFalse(b.contexts)


if __name__ == "__main__":
    unittest.main()
