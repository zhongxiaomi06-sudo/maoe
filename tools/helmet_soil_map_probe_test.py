"""One browser, isolated synthetic texture factories, no imports or renderer in the page."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_soil_map_probe as probe  # noqa: E402


_SCRIPT = r"""
(()=>{
  'use strict';
  class DataTexture extends EventTarget {
    constructor(){
      super();
      const data=new Uint8Array(128*128*4);
      data[4]=17; data[data.length-1]=39;
      this.image={width:128,height:128,data};
      this.version=1;
      this.isDataTexture=true;
      this.format=api.RGBAFormat;
      this.type=api.UnsignedByteType;
      this.colorSpace=api.NoColorSpace;
      this.wrapS=this.wrapT=api.ClampToEdgeWrapping;
      this.minFilter=this.magFilter=api.LinearFilter;
      this.generateMipmaps=false;
    }
    dispose(){this.dispatchEvent(new Event('dispose'))}
  }
  const api=Object.freeze({DataTexture,RGBAFormat:1,UnsignedByteType:2,
                          NoColorSpace:'',LinearFilter:3,ClampToEdgeWrapping:4});
  let cached;
  function make(){
    if(cached)return cached;
    cached=new DataTexture();
    return cached;
  }
  window.__maoeSurfaceBind(make,api);
})();
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sample():
    rgba = bytearray(128 * 128 * 4)
    rgba[4], rgba[-1] = 17, 39
    return dict(side=128, bytes=len(rgba), channels=9, sha256=digest(rgba),
                requests=2, workers=0, graphics=0, calls=2, cached=True, releases=1)


class Contract(unittest.TestCase):
    def test_preflight(self):
        data = _SCRIPT.encode()
        with patch.object(probe.host.desktop, "_browser") as launch:
            for raw, sha in ((data, "0"*64), (data, None), (bytearray(data), digest(data)),
                             (b"", digest(b""))):
                with self.assertRaisesRegex(ValueError, "^SURFACE_HASH$"):
                    asyncio.run(probe.run(raw, sha))
            launch.assert_not_called()

    def test_exact_receipt(self):
        good = sample()
        probe.validate(good)
        probe.validate(dict(good, side=512, bytes=4*512**2, channels=15))
        for key, val in good.items():
            wrong = [val.upper(), val+"\n", None] if key == "sha256" else (
                [1, False] if key == "cached" else [float(val), bool(val), -1])
            for other in wrong:
                with self.subTest(key=key, value=other), self.assertRaisesRegex(
                        ValueError, "^SURFACE_SAMPLE$"):
                    probe.validate(dict(good, **{key: other}))
        for bad in (None, {}, dict(good, image=[]), dict(good, channels=0), dict(good, channels=16),
                    dict(good, side=127, bytes=4*127**2), dict(good, side=513, bytes=4*513**2),
                    dict(good, bytes=good["bytes"]-1), dict(good, releases=2), dict(good, workers=1)):
            with self.assertRaisesRegex(ValueError, "^SURFACE_SAMPLE$"):
                probe.validate(bad)


class Browser(unittest.IsolatedAsyncioTestCase):
    async def test_serial_probes(self):
        loop = asyncio.get_running_loop()
        prior = loop.get_exception_handler()
        async with probe.host.desktop._browser(raster_2d=True) as browser:
            # Only share the browser process. run() retains all page guards
            # and creates and closes a new offline context for every variant.
            @asynccontextmanager
            async def reuse(*, raster_2d):
                self.assertIs(raster_2d, True)
                yield browser

            async def observe(script):
                data = script.encode()
                try:
                    return await probe.run(data, digest(data))
                finally:
                    self.assertIs(loop.get_exception_handler(), prior)
                    self.assertFalse(browser.contexts)

            with patch.object(probe.host.desktop, "_browser", reuse):
                self.assertEqual(await observe(_SCRIPT), sample())
                for marker, replacement, reason in (
                    ("function make()", "function make(arg)", "BIND"),
                    ("this.version=1", "this.version=0", "TEXTURE"),
                    ("this.format=api.RGBAFormat", "this.format=0", "FORMAT"),
                    ("this.type=api.UnsignedByteType", "this.type='2'", "FORMAT"),
                    ("this.colorSpace=api.NoColorSpace", "this.colorSpace='srgb'", "FORMAT"),
                    ("this.generateMipmaps=false", "this.generateMipmaps=0", "SAMPLING"),
                    ("this.wrapS=this.wrapT", "this.wrapT", "SAMPLING"),
                    ("this.minFilter=this.magFilter", "this.minFilter", "SAMPLING"),
                    ("width:128", "width:129", "DIMENSIONS"),
                    ("128*128*4", "128*128*4-1", "DIMENSIONS"),
                    ("new Uint8Array", "new Uint8ClampedArray", "DIMENSIONS"),
                    ("new Uint8Array", "new (class extends Uint8Array {})", "DIMENSIONS"),
                    ("data[4]=17; data[data.length-1]=39;", "data.fill(72);", "FLAT"),
                    ("if(cached)return cached;", "", "CACHE"),
                    ("if(cached)return cached;", "if(cached){cached.wrapT=0;return cached}", "CACHE"),
                    ("if(cached)return cached;", "if(cached){cached.format=0;return cached}", "CACHE"),
                    ("if(cached)return cached;", "if(cached){cached.version++;return cached}", "CACHE"),
                    ("if(cached)return cached;", "if(cached){cached.dispose();return cached}", "CACHE"),
                    ("if(cached)return cached;", "if(cached){cached.image.data[4]++;return cached}", "CACHE"),
                    ("if(cached)return cached;",
                     "if(cached){cached.image.data=cached.image.data.slice();return cached}", "CACHE"),
                    ("new Event('dispose')", "new Event('other')", "RELEASE"),
                    ("dispose(){", "dispose(){this.dispatchEvent(new Event('dispose'));", "RELEASE"),
                    ("dispose(){", "dispose(){throw Error('hidden');", "RELEASE"),
                    ("cached=new DataTexture();", "throw Error('hidden');", "CALL"),
                    ("cached=new DataTexture();",
                     "cached=new DataTexture();try{document.createElement('canvas').getContext('2d')}catch{}",
                     "POLICY"),
                    ("dispose(){", "dispose(){try{history.pushState(null,'','#test')}catch{}", "POLICY"),
                ):
                    with self.subTest(reason=reason, change=replacement):
                        self.assertEqual(_SCRIPT.count(marker), 1)
                        with self.assertRaisesRegex(ValueError, "^SURFACE_"+reason+"$"):
                            await observe(_SCRIPT.replace(marker, replacement))
                self.assertEqual(await observe(_SCRIPT), sample())


if __name__ == "__main__":
    unittest.main()
