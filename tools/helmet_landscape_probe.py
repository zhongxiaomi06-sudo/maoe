"""View geometry only after the original world's workers have shut down."""

import base64
from pathlib import Path

import helmet as h
import helmet_atlas_png as png
import helmet_density_probe as density
import helmet_ground_probe as base

VIEWS = ((1366, 768), (1920, 1080))
CODES = density.CODES | {"LANDSCAPE_" + n for n in (
    "API MESH BOUNDS GL RENDER SAMPLE IMAGE RELEASE INPUT STATE ORDER").split()}
EXTRA = density.EXTRA | {"frames"}
_STATS = {"width", "height", "meshes", "triangles", "pixels", "colors"}
_API = ("REVISION", "WebGPURenderer", "OrthographicCamera", "Scene")
_MAX = 9_000_000
_PREFIX = "data:image/png;base64,"


def link(scripts):
    body = scripts["host"]
    pin = b"return Object.freeze({Group:__maoeLinkTable[2].Group,"
    h.check(body.count(pin) == 1 and b"__maoeViewApi" not in body, "LANDSCAPE_API")
    keys = ",".join(k+":__maoeLinkTable[2]."+k for k in _API)
    bridge = ("globalThis.__maoeViewApi(Object.freeze({"+keys+"}));\n").encode()
    changed = body.replace(pin, bridge+pin)
    h.check(changed.count(bridge) == 1 and changed.replace(bridge, b"") == body, "LANDSCAPE_API")
    return dict(scripts, host=changed)


def frame(data, size):
    h.check(type(data) is bytes and 50 < len(data) <= _MAX and data[25] in (2, 6),
            "LANDSCAPE_IMAGE")
    h.check(png._dimensions(data, data[25] == 2, size[0]*size[1]) == list(size),
            "LANDSCAPE_IMAGE")
    return h.sha(data)


class Phase:
    CODES = CODES
    EXTRA = EXTRA

    def __init__(self, prior):
        h.check(type(prior) is density.Phase, "LANDSCAPE_INPUT")
        self.prior = prior
        self.pictures = ()
        self._started = False

    def _observer(self):
        # The native context factory is captured before the policy is installed.
        # It is available only to this private, one-shot renderer. No original
        # program, other canvas, worker or ordinary observation receives it.
        body = self.prior._observer().decode()
        renderer = Path(__file__).with_name("helmet-landscape.js").read_text(encoding="utf-8")
        init = """
  let visual,retained,consumed=false
  pin(window,'__maoeViewApi',v=>{
    ensure(!visual&&!started&&Object.isFrozen(v)&&v.REVISION==='187'&&
      Object.keys(v).length===4&&[v.Scene,v.OrthographicCamera,v.WebGPURenderer]
        .every(x=>typeof x==='function'),'LANDSCAPE_API')
    visual=v
  })
  const draw=(\n""" + renderer + """\n)
  pin(window,'__maoeTerrainView',async ()=>{
    try{
      ensure(closed&&started&&visual&&!consumed&&retained&&!fault,'LANDSCAPE_ORDER')
      consumed=true
      const group=retained
      retained=null
      const frames=await draw(Object.freeze({...lib,...visual}),group,originalContext)
      ensure(!fault&&closed,'LANDSCAPE_STATE')
      return frames
    }catch(e){return {code:e.message}}
  })
"""
        marker = "  function report(c)"
        body = base._inject(body, marker, init + marker)
        marker = "    return {visible,hidden,vertices,triangles}"
        body = base._inject(body, marker, "    retained=group\n"+marker)
        return body.encode()

    def observer_digest(self):
        return h.sha(self._observer())

    async def capture(self, page):
        h.check(not self._started, "LANDSCAPE_ORDER")
        self._started = True
        data = await page.evaluate("()=>window.__maoeTerrainView()")
        if type(data) is dict:
            code = data.get("code")
            raise ValueError(code if type(code) is str and code in CODES else "LANDSCAPE_RENDER")
        h.check(type(data) is list and len(data) == len(VIEWS), "LANDSCAPE_SAMPLE")
        frames, pictures = [], []
        for row, size in zip(data, VIEWS, strict=True):
            h.check(type(row) is dict and set(row) == _STATS | {"png"}, "LANDSCAPE_SAMPLE")
            url = row.pop("png")
            h.check(type(url) is str and len(url) <= _MAX*4//3+len(_PREFIX) and
                    url.startswith(_PREFIX), "LANDSCAPE_IMAGE")
            try:
                raw = base64.b64decode(url[len(_PREFIX):], validate=True)
                h.check(_PREFIX + base64.b64encode(raw).decode() == url, "LANDSCAPE_IMAGE")
                frames.append(dict(row, sha256=frame(raw, size)))
            except ValueError:
                raise ValueError("LANDSCAPE_IMAGE") from None
            pictures.append(raw)
        self.pictures = tuple(pictures)
        return frames

    @staticmethod
    def validate(sample):
        h.check(type(sample) is dict and type(sample.get("frames")) is list and
                len(sample["frames"]) == len(VIEWS), "LANDSCAPE_SAMPLE")
        density.Phase.validate({k: v for k, v in sample.items() if k != "frames"})
        for row, size in zip(sample["frames"], VIEWS, strict=True):
            h.check(type(row) is dict and set(row) == _STATS | {"sha256"} and
                    all(type(row[k]) is int for k in _STATS) and
                    (row["width"], row["height"]) == size and
                    1 <= row["meshes"] <= sample["visible"] and
                    row["meshes"] <= row["triangles"] <= sample["triangles"] and
                    1 <= row["pixels"] < size[0]*size[1] and
                    2 <= row["colors"] <= 4096, "LANDSCAPE_SAMPLE")
            h.require_hash(row["sha256"])
        h.check(len({row["sha256"] for row in sample["frames"]}) == 2, "LANDSCAPE_IMAGE")
