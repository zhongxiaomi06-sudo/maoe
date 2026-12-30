"""In-memory synthetic host bundles. No project, library, worker or media fixture."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_world_probe as probe  # noqa: E402

ROLES = ["record", "World", "start"]
SAMPLE = dict(requests=2, workers=0, graphics=0, exports=3, fields=3, factoryArity=1,
              frozen=True, accessors=True, closed=True, called=False)
SCRIPT = r"""
(()=>{
  "use strict";
  class World {
    constructor(){throw Error("PRIVATE_CONSTRUCTOR")}
    static [Symbol.hasInstance](){throw Error("PRIVATE_INSTANCE")}
  }
  function start(config){throw Error("PRIVATE_FACTORY")}
  const record={a:1,b:2,c:Number.MAX_SAFE_INTEGER};
  const __maoeLinkRaw={record,World,start}, view=Object.create(null);
  for(const key of Object.keys(__maoeLinkRaw))
    Object.defineProperty(view,key,{enumerable:true,get:()=>__maoeLinkRaw[key]});
  Object.defineProperties(globalThis,{MAOECore:{value:Object.freeze(view)}});
})();
"""


def digest(body):
    return hashlib.sha256(body).hexdigest()


class Envelope(unittest.TestCase):
    def test_preflight(self):
        raw = SCRIPT.encode()
        probe.validate_roles(["a"*80, "_b1", "$c"])
        with patch.object(probe.desktop, "_browser") as launch:
            for names in (None, tuple(ROLES), ROLES[:2], ROLES+["x"], ["a", "a", "b"],
                          *([bad, "B", "C"] for bad in ("", "x"*81, 1, None, [], "中",
                                                         "a.b", "a b", "a\n", "1a", "__proto__",
                                                         "__esModule", "default"))):
                with self.subTest(names=names), self.assertRaisesRegex(ValueError, "^HOST_ROLES$"):
                    asyncio.run(probe.run(raw, digest(raw), names))
            for data, sha in ((raw, digest(raw).upper()), (raw, "0"*64), (raw, None),
                              (raw, digest(raw)+"\n"), (bytearray(raw), digest(raw)),
                              (b"", digest(b"")), (bytes(16_000_001), digest(raw))):
                with self.assertRaisesRegex(ValueError, "^HOST_(SIZE|HASH)$"):
                    asyncio.run(probe.run(data, sha, ROLES))
            launch.assert_not_called()

    def test_receipt_is_exact_and_typed(self):
        self.assertIn("HOST_BROWSER", probe.CODES)
        probe.validate(SAMPLE)
        for k, v in SAMPLE.items():
            bad = (int(v), not v) if type(v) is bool else (float(v), bool(v), v+1)
            for item in bad:
                with self.subTest(field=k), self.assertRaisesRegex(ValueError, "^HOST_SAMPLE$"):
                    probe.validate(dict(SAMPLE, **{k: item}))
        for bad in (None, {}, [], dict(SAMPLE, extra=False), {**SAMPLE, "script": "private"}):
            with self.assertRaisesRegex(ValueError, "^HOST_SAMPLE$"):
                probe.validate(bad)

    def test_csp_hash_matches_single_script(self):
        html, headers = probe._resources(digest(SCRIPT.encode()))
        self.assertEqual(html.count("<script "), 1)
        csp = headers["Content-Security-Policy"]
        integrity = html.split('integrity="')[1].split('"')[0]
        self.assertIn(f"script-src '{integrity}';", csp)
        for label in ("default-src", "worker-src", "connect-src", "script-src-attr", "frame-src"):
            self.assertIn(label+" 'none'", csp)
        for forbidden in ("unsafe", "wasm", "'self'", "blob:", "data:"):
            self.assertNotIn(forbidden, csp)


class Browser(unittest.IsolatedAsyncioTestCase):
    async def test_clean_load_and_close(self):
        body = SCRIPT.encode()
        loop = asyncio.get_running_loop()
        old = loop.get_exception_handler()
        sample = await probe.run(body, digest(body), ROLES)
        self.assertIs(loop.get_exception_handler(), old)
        self.assertEqual(sample, SAMPLE)
        probe.validate(sample)

    async def test_descriptors_and_arity(self):
        async with probe.desktop._browser(raster_2d=True) as browser:
            for old, new, why in (
                ("value:Object.freeze(view)", "value:Object.freeze(view),writable:true", "NAMESPACE"),
                ("Object.create(null)", "{}", "NAMESPACE"),
                ("Object.freeze(view)", "view", "ACCESSORS|NAMESPACE"),
                ("record,World,start", "record,World,start,four:1", "NAMESPACE"),
                ("enumerable:true", "enumerable:false", "ACCESSORS"),
                ("get:()=>__maoeLinkRaw[key]", "value:__maoeLinkRaw[key]", "ACCESSORS"),
                ("get:()=>__maoeLinkRaw[key]", "get(){throw Error('PRIVATE')}", "ACCESSORS"),
                ("get:()=>__maoeLinkRaw[key]", "get:()=>__maoeLinkRaw[key],set(v){}", "ACCESSORS"),
                ("a:1", "get a(){throw Error('PRIVATE')}", "CONSTANT"),
                ("a:1", "a:0", "CONSTANT"),
                ("a:1", "a:1.5", "CONSTANT"),
                ("a:1", "a:2**53", "CONSTANT"),
                ("a:1", "a:1,[Symbol()]:3", "CONSTANT"),
                ("record,World,start", "record,World:start,start", "CLASS"),
                ("record,World,start", "record,World,start:World", "FACTORY"),
                ("start(config)", "start(config,other)", "FACTORY"),
            ):
                body = SCRIPT.replace(old, new).encode()
                with self.subTest(reason=why, change=new), self.assertRaisesRegex(
                    ValueError, "^HOST_("+why+")$"
                ):
                    await probe._drive(browser, body, digest(body), ROLES)
                self.assertFalse(browser.contexts)

    async def test_caught_denials_remain_fatal(self):
        async with probe.desktop._browser(raster_2d=True) as browser:
            for code in (
                "new Worker('/blocked.js')", "new SharedWorker('/blocked.js')",
                "fetch('/blocked')", "new XMLHttpRequest()", "new WebSocket('wss://world.invalid/')",
                "document.createElement('canvas').getContext('2d')",
                "new OffscreenCanvas(1,1).getContext('webgl')",
                "new WebAssembly.Module(new Uint8Array([0,97,115,109,1,0,0,0]))",
                "eval('1+1')", "history.replaceState(null,'','#blocked')",
                "document.body.append(document.createElement('iframe'))",
                "new Image().src='/blocked.png'",
            ):
                body = (SCRIPT+"\naddEventListener('load',()=>{try{"+code+"}catch{}})").encode()
                with self.subTest(action=code), self.assertRaisesRegex(ValueError, "^HOST_POLICY$"):
                    await probe._drive(browser, body, digest(body), ROLES)
                self.assertFalse(browser.contexts)

    async def test_no_success_after_cleanup_or_driver_failure(self):
        body = SCRIPT.encode()
        loop = asyncio.get_running_loop()
        prior = loop.get_exception_handler()

        @asynccontextmanager
        async def broken_close(**_):
            yield None
            raise RuntimeError("PRIVATE_BROWSER")

        with patch.object(probe.desktop, "_browser", broken_close), patch.object(probe, "_drive"):
            with self.assertRaisesRegex(ValueError, "^HOST_BROWSER$"):
                await probe.run(body, digest(body), ROLES)
        self.assertIs(loop.get_exception_handler(), prior)


if __name__ == "__main__":
    unittest.main()
