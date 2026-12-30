"""Single visible edit during the same world session as the contact tests."""

import asyncio
import io
from pathlib import Path

import helmet_excavate_probe as excavate
import helmet_landscape_probe as visual

h = excavate.h
check = h.check
SIZE = (1366, 768)
_ERRORS = "API VIEW GL VERTEX EVENT AIM DRAW PIXELS INPUT ORDER IMAGE RECEIPT RELEASE RENDER"
CODES = excavate.Phase.CODES | {"STRIKE_"+key for key in _ERRORS.split()}
EXTRA = excavate.Phase.EXTRA | {"strike", "frames"}


def verify_pictures(sample, pictures):
    """Validate actual compositor output, not just the pre-present GL read."""
    Phase.validate(sample)
    check(type(pictures) is tuple and len(pictures) == 2, "STRIKE_IMAGE")
    try:
        from PIL import Image
        crops = []
        x, y = (n//2 for n in SIZE)
        for image, digest in zip(pictures, sample["frames"], strict=True):
            check(visual.frame(image, SIZE) == digest, "STRIKE_IMAGE")
            with Image.open(io.BytesIO(image), formats=("PNG",)) as frame:
                check(frame.size == SIZE and frame.n_frames == 1 and frame.mode in ("RGB", "RGBA")
                      and "transparency" not in frame.info, "STRIKE_IMAGE")
                if frame.mode == "RGBA":
                    check(frame.getextrema()[3] == (255, 255), "STRIKE_IMAGE")
                crops.append(frame.crop((x-16, y-16, x+16, y+16)).convert("RGB").tobytes())
    except Exception as exc:
        raise ValueError("STRIKE_IMAGE") from exc
    before, after = crops
    changed = sum(any(abs(before[i+j]-after[i+j]) >= 3 for j in range(3))
                  for i in range(0, len(before), 3))
    check(changed == sample["strike"]["frames"][1]["changed"], "STRIKE_PIXELS")


class Phase:
    CODES = CODES
    EXTRA = EXTRA

    def __init__(self, prior):
        check(type(prior) is excavate.Phase, "STRIKE_INPUT")
        self.prior = prior
        self._started = False
        self.pictures = ()

    def _observer(self):
        body = self.prior._observer().decode()
        helper = Path(__file__).with_name("helmet-strike.js").read_text(encoding="utf-8")

        def at(marker, replacement):
            nonlocal body
            body = excavate.ground._inject(body, marker, replacement)

        marker = "  function report(c)"
        at(marker, """
  const openStrike=(\n""" + helper + """\n)
  let visual,viewport,terrainGroup,finishView
  pin(window,'__maoeViewApi',v=>{
    ensure(!visual&&!started&&Object.isFrozen(v)&&v.REVISION==='187'&&
      Object.keys(v).length===4&&[v.Scene,v.OrthographicCamera,v.WebGPURenderer]
        .every(x=>typeof x==='function'),'STRIKE_API')
    visual=v
  })
  pin(window,'__maoeStrikeStep',()=>!closed&&viewport?viewport.step():0)
  pin(window,'__maoeStrikeClose',()=>{
    ensure(!closed&&viewport?.step()===3&&finishView,'STRIKE_ORDER')
    finishView()
    finishView=null
  })
""" + marker)
        marker = "    return {visible,hidden,vertices,triangles}"
        at(marker, """
    ensure(!terrainGroup||terrainGroup===group,'STRIKE_VIEW')
    terrainGroup=group
""" + marker)
        at("      let edit\n", "      let edit,strike\n")
        marker = "        edit=await editWorld("
        at(marker, """
        ensure(visual&&terrainGroup&&!viewport,'STRIKE_API')
        const open=openStrike(Object.freeze({...lib,...extra,...visual}),terrainGroup,
          arg,densitySpec.eye,originalContext)
        viewport=await Promise.race([open,error,timeout])
        await Promise.race([viewport.start(),error,timeout])
        ensure(!fault&&viewport.step()===2,'STRIKE_EVENT')
""" + marker)
        marker = "      }catch{fail(fault||'EDIT_RUNTIME')}"
        at(marker, """
        strike=await Promise.race([viewport.end(),error,timeout])
        const captured=new Promise(resolve=>{finishView=resolve})
        await Promise.race([captured,error,timeout])
        ensure(!fault&&viewport.step()===3&&!finishView,'STRIKE_ORDER')
      }catch{fail(fault||'STRIKE_RENDER')}
      finally{
        try{viewport?.close()}catch{fail('STRIKE_RELEASE')}
      }""")
        marker = "contact:contactSample,density:densitySample,edit"
        at(marker, marker+",strike")
        return body.encode()

    def observer_digest(self):
        return h.sha(self._observer())

    async def capture(self, page, runner, clean):
        # A rejected world must be allowed to return its original error code.
        # The observer waits for us at both frames, never at an intermediate step.
        check(not self._started, "STRIKE_ORDER")
        self._started = True
        for goal in (1, 3):
            while not runner.done():
                check(clean(), "TERRAIN_POLICY")
                step = await page.evaluate("window.__maoeStrikeStep()")
                if step == goal:
                    break
                check(type(step) is int and 0 <= step < goal, "STRIKE_ORDER")
                await asyncio.sleep(.04)
            if runner.done():
                return
            frame = await page.screenshot(type="png", scale="css", full_page=False, timeout=18000)
            check(clean(), "TERRAIN_POLICY")
            if runner.done():
                return
            self.pictures += (frame,)
            if goal == 1:
                await page.mouse.click(SIZE[0]//2, SIZE[1]//2)
            else:
                await page.evaluate("window.__maoeStrikeClose()")

    @staticmethod
    def validate(sample):
        check(type(sample) is dict and {"strike", "frames"} <= set(sample), "STRIKE_RECEIPT")
        excavate.Phase.validate({k: v for k, v in sample.items() if k not in ("strike", "frames")})
        block = sample["strike"]
        check(type(block) is dict and set(block) == {"clicks", "trusted", "center", "frames"} and
              type(block["clicks"]) is int and block["clicks"] == 1 and block["trusted"] is True
              and block["center"] is True, "STRIKE_RECEIPT")
        hashes, records = sample["frames"], block["frames"]
        check(type(hashes) is type(records) is list and len(hashes) == len(records) == 2 and
              all(type(x) is str and h.HEX.fullmatch(x) for x in hashes) and hashes[0] != hashes[1],
              "STRIKE_RECEIPT")
        for i, row in enumerate(records):
            check(type(row) is dict and set(row) == {"triangles", "changed"} and
                  type(row["triangles"]) is type(row["changed"]) is int and
                  0 < row["triangles"] <= (4_096_000_000 if i else sample["triangles"]) and
                  (16 <= row["changed"] <= 1024 if i else row["changed"] == 0), "STRIKE_RECEIPT")
