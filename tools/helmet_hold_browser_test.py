"""Local synthetic press and four in-memory pixels. No original program or image."""

import asyncio
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_atlas_png_test as png  # noqa: E402
from helmet_browser import _browser  # noqa: E402
from helmet_hold_clock import HOLD_CLOCK  # noqa: E402
from helmet_hold_images import HOLD_IMAGES  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402

BASE = "https://hold.invalid/controlled/"
TEST = """
const rounds=makeRounds(),root=document.querySelector("main");
let total=0;
function mount(){
  const lease=rounds.begin(),timer=makeHoldClock(lease);
  const list=["a.png","b.png","c.png","d.png"];
  const maps=makeHoldImages(lease,root,list,list.slice());
  const img=new Image(),button=document.createElement("button");
  img.src=list[0];
  maps.bind(img);
  button.appendChild(img);
  root.replaceChildren(button);
  let beats=0,done=0,armed=0,start=0,delta=0,elapsed=0;
  const colors=[];
  function paint(){
    const i=beats/3;
    maps.frame(img,list,i);
    img.decode().then(()=>{
      if(!lease.active())return;
      const ctx=document.createElement("canvas").getContext("2d");
      ctx.drawImage(img,0,0);
      colors.push(ctx.getImageData(0,0,1,1).data[0]);
    });
  }
  paint();
  button.addEventListener("pointerdown",e=>{
    if(!e.isTrusted||e.button!==0||armed)return;
    if(!start)start=performance.now();
    timer.setInterval(()=>{
      beats++;
      if(beats%3===0)paint();
      if(beats===9){
        armed=performance.now();elapsed=armed-start;
        timer.setTimeout(()=>{
          delta=performance.now()-armed;
          total++;
          done++;
        },700);
      }
    },260);
  });
  for(const name of ["pointerup","pointerleave","pointercancel"])
    button.addEventListener(name,timer.pause);
  window.addEventListener("blur",timer.pause);
  lease.own(()=>window.removeEventListener("blur",timer.pause));
  window.check=()=>({colors,beats,total,done,elapsed,delta});
}
document.querySelector("#again").addEventListener("click",mount);
mount();
"""


class HoldBrowser(unittest.TestCase):
    def test_local_decode_pause_and_restart(self):
        asyncio.run(self.observe())

    async def observe(self):
        errors = []
        html = """<!doctype html><meta charset=utf-8>
        <meta http-equiv="Content-Security-Policy"
          content="default-src 'none'; img-src 'self'; script-src 'unsafe-inline';
          style-src 'unsafe-inline'">
        <style>button{height:80px;width:120px}img{width:44px;height:44px;pointer-events:none}</style>
        <main></main><button id=again>Reset</button><script type=module>"""
        html += "\n".join((ROUNDS, HOLD_CLOCK, HOLD_IMAGES, TEST, "</script>"))
        names = ["a.png", "b.png", "c.png", "d.png"]

        async def route(request):
            url = request.request.url
            if url == BASE+"index.html":
                return await request.fulfill(body=html, content_type="text/html")
            if url.startswith(BASE) and url[len(BASE):] in names:
                c = 40*(names.index(url[len(BASE):])+1)
                row = zlib.compress(bytes([0, c, 30, 80, 255]))
                data = png.PNG+png.HEAD+png.chunk(b"IDAT", row)+png.END
                return await request.fulfill(body=data, content_type="image/png")
            errors.append("UNBOUND")
            await request.abort()

        async with _browser() as browser:
            ctx = await browser.new_context(
                offline=True, service_workers="block", accept_downloads=False, permissions=[],
                viewport=dict(width=1366, height=768))
            try:
                await ctx.route("**/*", route)
                page = await ctx.new_page()
                page.set_default_timeout(12000)
                page.on("pageerror", lambda exc: errors.append(str(exc)[:80]))
                await page.goto(BASE+"index.html")
                await page.wait_for_function("()=>check().colors.length===1")
                await page.mouse.move(30, 30)
                await page.mouse.down()
                await page.wait_for_function("()=>check().beats>=1")
                await page.mouse.move(220, 40)
                await page.mouse.up()
                partial = await page.evaluate("check().beats")
                self.assertTrue(0 < partial < 9)
                await page.wait_for_timeout(380)
                self.assertEqual(await page.evaluate("check().beats"), partial)
                await page.mouse.move(30, 30)
                await page.mouse.down()
                await page.wait_for_function("()=>check().colors.length===4 && check().done===1")
                await page.mouse.up()
                s = await page.evaluate("check()")
                self.assertEqual(s["colors"], [40, 80, 120, 160])
                self.assertEqual((s["beats"], s["total"], s["done"]), (9, 1, 1))
                self.assertGreaterEqual(s["elapsed"], 2340)
                self.assertGreaterEqual(s["delta"], 700)
                await page.locator("#again").click()
                await page.wait_for_function("()=>check().colors.length===1")
                await page.mouse.move(30, 30)
                await page.mouse.down()
                await page.wait_for_function("()=>check().beats>=1")
                await page.mouse.up()
                await page.locator("#again").click()
                await page.wait_for_timeout(820)
                self.assertEqual(await page.evaluate("check()"),
                                 dict(colors=[40], beats=0, total=1, done=0, elapsed=0, delta=0))
                self.assertEqual(errors, [])
            finally:
                await ctx.close()


if __name__ == "__main__":
    unittest.main()
