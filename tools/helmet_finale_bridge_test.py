"""Exercise the fourth-scene lifecycle with local swatches and a synthetic constructor."""

import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_finale as finale  # noqa: E402
import helmet_finale_material_test as swatches  # noqa: E402
import helmet_book_nav_test as prior  # noqa: E402
from helmet_book_fixture import fixture  # noqa: E402

h = finale.h

# This synthetic constructor is a callback probe, not part of a packaged book.
_PROBE = """
function __maoeFinale(node,image,particles,audio,complete,later,bind,own,notice,phrase,frame,move){
  return ctx=>{
    const root=ctx.root,imgs=cfg.images,bg=node("div"),layer=node("div");
    const dish=node("div"),photo=image(imgs[2]),strip=node("div");
    const first=node("i"),second=node("i"),pulse=particles(root);
    strip.append(first,second);
    dish.style.cssText="top:73%;left:50%;width:39%";
    bg.append(image(imgs[0]));
    dish.append(photo,node("div"));
    layer.append(dish);
    root.append(bg,layer,strip);
    const table=imgs.slice(2,6);
    frame(photo,table,0);
    function piece(n,x,y,drop){
      const el=node("div");
      el.style.cssText="left:"+x+"%;top:"+y+"%;width:15%";
      el.append(image(imgs[n]));
      layer.append(el);
      own(bind(el,(on,give)=>{
        let ox,oy;
        on("pointerdown",e=>{
          el.setPointerCapture(e.pointerId);
          ox=e.clientX;oy=e.clientY;
        });
        on("pointermove",e=>{
          el.style.translate=(e.clientX-ox)+"px "+(e.clientY-oy)+"px";
        });
        function up(){
          const box=el.getBoundingClientRect();
          el.style.translate="";
          give(box,0);
        }
        on("pointerup",up);
        on("pointercancel",up);
      },box=>{
        const r=dish.getBoundingClientRect();
        if(box.left<r.right&&box.right>r.left&&box.top<r.bottom&&box.bottom>r.top)drop();
      },true));
      return el;
    }
    let seen=0,drops=0;
    const pour=piece(6,86,57,()=>{});
    move(pour,e=>{
      if(seen>=2)return;
      const r=dish.getBoundingClientRect();
      if(e.clientX>r.left&&e.clientX<r.right&&e.clientY>r.top&&e.clientY<r.bottom){
        frame(photo,table,++seen);
        if(seen===2)first.classList.add("lit");
      }
    });
    piece(1,13,65,()=>{
      if(seen<2)return notice(root,phrase(ctx.alias,ctx.page,"early1"));
      for(let i=0;i<6;i++)pulse.emit("dot",80+i,64,{});
      audio.beep();
      if(++drops===2){
        second.classList.add("lit");
        frame(photo,table,3);
        for(let i=0;i<16;i++)later(()=>pulse.emit("tail",80,64,{}),i*90);
        later(()=>complete(ctx),320);
      }
    });
  };
}
"""


class Gestures(prior.prior.Reload):
    @classmethod
    def setUpClass(cls):
        req = fixture()
        files, reader, heat, spec = prior.book._pair(req)
        cls.key = json.loads(spec)["storage"]
        sample = swatches._fixture()[0]["fourth"]
        for key, raw in zip(finale.KEYS, sample["images"]):
            files[key] = base64.b64decode(raw)
        config = dict(ctx=["chapter", "root", "alias", "page"], images=list(finale.KEYS),
                      fx=["emit"], sound=["beep"], hint="early1", style=["--angle", "--size"],
                      size=[[16, 16]]*8, words=sample["words"], chapter={})
        files["index.html"] = finale.page("Test")
        files["maoe-book.js"] = finale.rail.script(reader, heat, spec, third=prior._MOUNT,
                                                  fourth=finale.mount(config, _PROBE))
        cls.resources = h.browser._resources(files)

    async def exercise(self, page, width, height):
        await page.set_viewport_size(dict(width=width, height=height))
        await page.locator("#ready").wait_for()
        self.assertEqual(await page.locator("#chapterMark").inner_text(), "第四章")
        mouse = page.mouse

        async def drag(n, cancel=False, miss=False):
            el = page.locator("[data-finale-tool]").nth(n)
            box = await el.bounding_box()
            dish = await page.locator("[data-dish]").bounding_box()
            await mouse.move(box["x"]+box["width"]/2, box["y"]+box["height"]/2)
            await mouse.down()
            y = dish["y"]+dish["height"]/2 if not miss else 55
            await mouse.move(dish["x"]+dish["width"]/2, y, steps=12)
            if cancel:
                await page.keyboard.press("Escape")
            await mouse.up()

        async def progress(n):
            self.assertEqual(await page.locator("#count").inner_text(), f"{n} / 2")
            self.assertEqual(await page.locator("[data-folio-lit]").count(), n)

        async def start():
            await drag(0)
            await page.locator("#poured").wait_for()
            await progress(1)
            await drag(1)
            await page.locator("#sprinkled").wait_for()
            self.assertFalse(await page.locator("#finished").is_visible())

        await drag(1, cancel=True)
        self.assertEqual(await page.locator("#earlyTip").count(), 0)
        await drag(1, miss=True)
        self.assertEqual(await page.locator("#earlyTip").count(), 0)
        await drag(1)
        await page.locator("#earlyTip").wait_for()
        await progress(0)
        await start()
        await drag(1, cancel=True)
        await progress(1)
        self.assertTrue(await page.locator("#sprinkled").is_visible())
        # Check the first paintable DOM after the second accepted drop,
        # independently of how long a screenshot or locator round trip takes.
        await page.evaluate("""()=>{
          const el=id=>document.getElementById(id);
          const changes=new MutationObserver(()=>{
            if(el('count').textContent!=='2 / 2')return;
            window.finalDropCheck=[el('instruction').textContent,el('keyboardHint').hidden,
              el('keyboardHint').textContent,!!el('sprinkled'),el('finished').hidden,
              el('bookAward').hidden];
            changes.disconnect();
          });
          changes.observe(el('count'),{childList:true,subtree:true,characterData:true});
        }""")
        await drag(1)
        await progress(2)
        self.assertEqual(await page.evaluate("finalDropCheck"),
                         ["配料撒好了", True, "", False, True, True])
        await page.locator("#restart").click()
        await page.locator("#ready").wait_for()
        await page.wait_for_timeout(1450)
        await progress(0)
        await self.stored(page, 0, 3)
        self.assertFalse(await page.locator("#bookAward").is_visible())
        self.assertEqual(await page.locator("[data-flake]").count(), 0)
        await start()
        await drag(1)
        await page.locator("#finished").wait_for()
        await progress(2)
        self.assertEqual(await page.locator("#instruction").inner_text(), "本章已完成")
        self.assertEqual(await page.locator("#sprinkled").count(), 0)
        self.assertEqual(await page.locator("#bookAward").inner_text(), "全篇完成")
        self.assertTrue(await page.locator("#bookAward").is_visible())
        state = await page.evaluate("bookProbe()")
        self.assertEqual((state["writes"], state["unexpected"]), (1, []))
        self.assertEqual(json.loads(state["raw"]), dict(done=[True]*4, current=4, reward=True))
        await page.locator("#restart").click()
        await page.locator("#ready").wait_for()
        await progress(0)
        self.assertTrue(await page.locator("#bookAward").is_visible())

    async def observe(self):
        async with h.browser._browser(raster_2d=True) as browser:
            for width, height in ((1366, 768), (1920, 1080)):
                with self.subTest(width=width):
                    async with self.open_page(browser, malformed=prior._stored(3)) as page:
                        await self.exercise(page, width, height)


if __name__ == "__main__":
    unittest.main()
