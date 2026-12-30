"""Measure the generated page with a flat local canvas and the real input bridge."""

import io
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402
import helmet_package as archive  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_surface as surface  # noqa: E402
from helmet_thermal_test import OPTIONS  # noqa: E402
from helmet_thermal_turn_test import NUDGE  # noqa: E402

SIZES = ((1280, 720), (1366, 768), (1440, 900), (1920, 1080))
FIRST = "按住旋钮，顺时针升温，逆时针降温。"
LAST = "松手后观察巢温。"
KEYS = "也可按 Tab 选中旋钮，用左右方向键微调。"
FIXTURE = """
window.temperature=28;
window.presses=[];
window.MAOEFactory=()=>({dispose(){}});
window.MAOEScene={mount(_, {node,width,height}){
  const ctx=node.getContext('2d');
  ctx.fillStyle='rgb(80 80 80)';
  ctx.fillRect(0,0,width,height);
  return {
    down(x,y){presses.push([x,y]);return true},move(){},up(){},cancel(){},dispose(){},
    readValue(){return temperature},actual(){return temperature},
    state(){return '测试状态'},idle(){return 0}
  }
}};
"""

MEASURE = """async () => {
  await document.fonts.ready;
  const rect=node=>node.getBoundingClientRect();
  const p=document.querySelector('.hint p'), style=getComputedStyle(p);
  const canvas=document.querySelector('#surface'), box=rect(canvas);
  const layer=getComputedStyle(canvas.parentElement,'::before');
  const lines=new Map(), range=document.createRange(), lh=parseFloat(style.lineHeight);
  let fits=true;
  for(const t of p.childNodes){
    if(t.nodeType!==Node.TEXT_NODE)continue;
    for(let i=0;i<t.length;i++){
      range.setStart(t,i);range.setEnd(t,i+1);
      const r=rect(range), y=Math.round((r.top-rect(p).top)/lh);
      fits &&= r.left>=rect(p).left-.1 && r.right<=rect(p).right+.1
        && r.top>=rect(p).top && r.bottom<=rect(p).bottom;
      lines.set(y,(lines.get(y)||'')+t.data[i])
    }
  }
  const clear=[...document.querySelectorAll('header,.hint,aside')].every(n=>{
    const r=rect(n);
    return r.top>=0&&r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&
      (r.right<=box.left-18||r.left>=box.right+18)
  });
  return {text:p.textContent,lines:[...lines.values()],fits,clear,weight:style.fontWeight,
    size:parseFloat(style.fontSize),height:rect(p).height,lineHeight:lh,
    box:[box.left,box.top,box.width,box.height], logical:[canvas.width,canvas.height],
    light:[layer.left,layer.top,layer.width,layer.height].map(x=>parseFloat(x)),
    pass:layer.pointerEvents==='none'&&[.15,.5,.85].every(x=>
      [.15,.37,.5,.85].every(y=>document.elementFromPoint(
        box.left+box.width*x,box.top+box.height*y)===canvas))};
}"""


class ThermalContrast(unittest.IsolatedAsyncioTestCase):
    async def test_hint_layout_pointer_and_cold_band(self):
        # Use the offline software rasterizer for exact masking on this 2D fixture.
        # GPU compositing can change antialiasing on unrelated background edges.
        async with browser._browser(raster_2d=True) as chrome:
            ctx = await chrome.new_context(offline=True, service_workers="block")
            requests = []
            ctx.on("request", lambda _: requests.append(True))
            try:
                for keyboard in (False, True):
                    page = await ctx.new_page()
                    opts = dict(OPTIONS, nudge=NUDGE) if keyboard else OPTIONS
                    html = stage.markup(opts)
                    files = {"index.html": html}
                    self.assertEqual(archive.verify_package(archive.package(files)), files)
                    await page.set_content(html.decode())
                    await page.add_script_tag(content=FIXTURE + surface.script(opts).decode())
                    await page.wait_for_selector("#reading")
                    if keyboard:
                        await page.keyboard.press("Tab")
                        self.assertTrue(await page.locator("#surface:focus-visible").count())
                    for w, h in SIZES:
                        with self.subTest(width=w, keyboard=keyboard):
                            await page.set_viewport_size({"width": w, "height": h})
                            measurement = await page.evaluate(MEASURE)
                            self.check_layout(measurement, w, h, keyboard)
                            if keyboard:
                                await self.check_light(page, measurement["box"])
                                await self.check_pointer(page, w, h)
                    await page.close()
                self.assertEqual(requests, [])
            finally:
                await ctx.close()

    def check_layout(self, m, w, h, keyboard):
        self.assertEqual(m["text"], FIRST + LAST + (KEYS if keyboard else ""))
        self.assertEqual(m["lines"], [FIRST, LAST + "也可按 Tab 选中旋钮，",
                                      "用左右方向键微调。"] if keyboard else [FIRST, LAST])
        self.assertTrue(m["fits"] and m["clear"] and m["pass"], m)
        self.assertAlmostEqual(m["height"], len(m["lines"]) * m["lineHeight"], delta=.1)
        if h <= 768:
            self.assertEqual((m["size"], m["weight"]), (16, "500"))
        else:
            self.assertAlmostEqual(m["size"], w * .0113 * .91, delta=.01)
        cw = h * 390 / 844
        self.assertEqual(m["logical"], [390, 844])
        for actual, expected in zip(m["box"], [(w-cw)/2, 0, cw, h], strict=True):
            self.assertAlmostEqual(actual, expected, delta=.1)
        for actual, expected in zip(m["light"], [.2*cw, .33*h, .6*cw, .08*h], strict=True):
            self.assertAlmostEqual(actual, expected, delta=.1)

    async def check_light(self, page, box):
        from PIL import Image, ImageChops

        # Compare only the interior, excluding the window frame and the animated sky.
        clip = dict(x=math.ceil(box[0])+2, y=0, width=math.floor(box[2])-5, height=box[3])

        async def sample(value):
            await page.evaluate("v=>{window.temperature=v}", value)
            await page.wait_for_function("v=>document.querySelector('#actual').textContent"
                                         "===v.toFixed(1)", arg=value)
            raw = await page.screenshot(clip=clip)
            with Image.open(io.BytesIO(raw)) as image:
                return image.convert("RGB")

        cold, halfway, warm, hot = [await sample(v) for v in (28, 46, 64, 92)]
        w, h = cold.size
        self.assertIsNone(ImageChops.difference(warm, hot).getbbox())
        left, top, right, bottom = ImageChops.difference(cold, warm).getbbox()
        self.assertTrue(left >= .2*w-3 and right <= .8*w+3)
        self.assertTrue(top >= .33*h-1 and bottom <= .41*h+1)
        center = (w//2, round(.37*h))
        self.assertEqual(warm.getpixel(center), (80, 80, 80))
        self.assertTrue(84 <= halfway.getpixel(center)[0] <= 89)
        self.assertTrue(90 <= cold.getpixel(center)[0] <= 95)
        self.assertTrue(80 < cold.getpixel((round(.24*w), center[1]))[0] < 90)
        self.assertEqual(await page.locator("#surface").evaluate(
            "c=>c.getContext('2d').getImageData(195,312,1,1).data[0]"), 80)

    async def check_pointer(self, page, w, h):
        await page.evaluate("window.temperature=28")
        await page.wait_for_function("document.querySelector('#actual').textContent==='28.0'")
        for x, y in [(195, 312), (NUDGE["x"], NUDGE["y"])]:
            await page.mouse.click(w/2+(x-195)*h/844, y*h/844)
            point = await page.evaluate("presses.pop()")
            self.assertAlmostEqual(point[0], x, delta=1.3)
            self.assertAlmostEqual(point[1], y, delta=1.3)
        await page.keyboard.press("ArrowRight")
        self.assertEqual(await page.evaluate("presses.splice(0)"), [[305, 658]])


if __name__ == "__main__":
    unittest.main()
