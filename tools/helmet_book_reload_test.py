"""Offline lifecycle checks against a synthetic, unmodified two-chapter archive."""
import asyncio
import json
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book as book  # noqa: E402
from helmet_book_fixture import fixture  # noqa: E402

h = book.h
ORIGIN = h.browser._ORIGIN
BASE = ORIGIN + "test-book/"
LEGACY = "maoe.folio.1.old"

# Keep the browser's real storage and monotonic clock. Record API accesses before
# boot, with a single optional quota failure on the first write to the new key.
PROBE = """
({key,legacy,failOnce})=>{
  const store=localStorage,read=store.getItem.bind(store);
  const unexpected=[],exits=[];
  let writes=0,started=null;
  for(const op of ["getItem","setItem","removeItem","clear","key"]){
    const original=Storage.prototype[op];
    Storage.prototype[op]=function(...args){
      if(this===store){
        if(!["getItem","setItem"].includes(op)||args[0]!==key)unexpected.push(op);
        if(op==="setItem"&&args[0]===key&&++writes===1&&failOnce)
          throw new DOMException("Fixture quota", "QuotaExceededError");
      }
      return original.apply(this,args);
    };
  }
  for(const name of ["pointerup","keydown"]){
    addEventListener(name,e=>{
      if(e.isTrusted&&e.target.closest?.("#stage"))started=performance.now();
    },true);
  }
  addEventListener("click",e=>{
    if(!e.isTrusted||!["restart","turnPage"].includes(e.target.id))return;
    exits.push({id:e.target.id,count:document.querySelector("#count").textContent,
      elapsed:started===null?null:performance.now()-started,
      hidden:document.querySelector("#finished").hidden});
  },true);
  window.bookProbe=()=>({unexpected,writes,exits,old:read(legacy),raw:read(key)});
}
"""


class Reload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        req = fixture()
        files, _, _ = book.assemble(req)
        cls.resources = h.browser._resources(files)
        cls.drags = [s for s in req["plans"][0]["steps"] if s["action"] == "drag"][:3]
        cls.key = "maoe.folio.1." + h.sha(h.canonical([
            req["first"]["assets"][0]["origin"], req["second"]["assets"][0]["origin"],
            req["progress"]["sha256"],
        ]))

    @asynccontextmanager
    async def open_page(self, browser, *, fail=False, malformed=None):
        errors = []
        seed = [dict(name=LEGACY, value="keep")]
        if malformed is not None:
            seed.append(dict(name=self.key, value=malformed))
        context = await browser.new_context(
            offline=True, service_workers="block", accept_downloads=False, permissions=[],
            viewport=dict(width=1366, height=768),
            storage_state=dict(cookies=[], origins=[dict(origin=ORIGIN.rstrip("/"),
                                                        localStorage=seed)]))

        async def serve(route):
            url = route.request.url
            item = self.resources.get(ORIGIN+url[len(BASE):]) if url.startswith(BASE) else None
            if not item:
                errors.append("unexpected request")
                return await route.abort()
            mime, data = item
            await route.fulfill(content_type=mime, body=data)

        try:
            await context.route("**/*", serve)
            page = await context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(10000)
            args = json.dumps(dict(key=self.key, legacy=LEGACY, failOnce=fail))
            await page.add_init_script("("+PROBE+")("+args+");")
            await page.goto(BASE+"index.html")
            yield page
        finally:
            await context.close()
        self.assertEqual(errors, [])

    async def stored(self, page, writes, level=None, malformed=None):
        state = await page.evaluate("bookProbe()")
        self.assertEqual((state["old"], state["unexpected"], state["writes"]),
                         ("keep", [], writes))
        if level:
            self.assertEqual(json.loads(state["raw"]),
                             dict(done=[i < level for i in range(4)], current=level, reward=False))
        else:
            self.assertEqual(state["raw"], malformed)
        return state

    async def ready(self, page, chapter, level):
        await page.locator("#ready").wait_for()
        self.assertEqual(await page.locator("#chapterMark").text_content(),
                         "第一章" if chapter == 1 else "第二章")
        self.assertEqual(await page.locator("#count").text_content(),
                         "0 / 3" if chapter == 1 else "1 / 4")
        self.assertEqual(await page.locator("#bookCount").text_content(), f"已完成 {level} / 4")
        self.assertEqual(await page.locator("#spine i.done").count(), level)
        self.assertEqual(await page.locator("#turnPage").is_visible(), level > 0)
        self.assertFalse(await page.locator("#finished").is_visible())
        self.assertEqual(await page.locator("#keyboardHint").count(), int(chapter == 2))
        self.assertEqual(await page.locator("#press").count(), int(chapter == 2))

    async def collect(self, page):
        for item in self.drags:
            await page.mouse.move(item["x"], item["y"])
            await page.mouse.down()
            await page.mouse.move(item["toX"], item["toY"], steps=4)
            await page.mouse.up()

    async def heat(self, page, *, reloaded=False):
        await page.keyboard.press("Tab")
        # A fresh document starts before the navigation. Turning a page focuses
        # its heading, which follows the navigation and precedes the hold target.
        if reloaded and await page.evaluate("document.activeElement.id") == "turnPage":
            await page.keyboard.press("Tab")
        self.assertEqual(await page.evaluate("document.activeElement.id"), "press")
        for i, key in enumerate(("Space", "Enter", "Space"), 2):
            await page.keyboard.press(key)
            await page.locator("#frame"+str(i)).wait_for()

    async def interrupt(self, page, button, count, delay, level):
        await page.locator("#"+button).click()
        trace = await page.evaluate("bookProbe().exits.at(-1)")
        self.assertEqual((trace["id"], trace["count"], trace["hidden"]), (button, count, True))
        self.assertLess(trace["elapsed"], delay)
        # Cross the old callback's entire delay without advancing a synthetic clock.
        await page.wait_for_timeout(delay+120)
        await self.ready(page, 1, level)
        await self.stored(page, 0, level)

    async def lifecycle(self, page):
        await self.ready(page, 1, 0)
        await self.collect(page)
        await self.interrupt(page, "restart", "3 / 3", 620, 0)
        await self.collect(page)
        await page.locator("#finished").wait_for()
        await self.stored(page, 1, 1)
        await page.locator("#turnPage").click()
        await self.ready(page, 2, 1)
        await self.stored(page, 1, 1)
        await page.reload()
        await self.ready(page, 2, 1)
        await self.stored(page, 0, 1)
        await self.heat(page, reloaded=True)
        await self.interrupt(page, "turnPage", "4 / 4", 700, 1)
        await page.locator("#turnPage").click()
        await self.ready(page, 2, 1)
        await self.heat(page)
        await page.locator("#finished").wait_for()
        await self.stored(page, 1, 2)
        await page.reload()
        await self.ready(page, 2, 2)
        await self.stored(page, 0, 2)

    async def retry(self, page):
        await self.ready(page, 1, 0)
        await self.collect(page)
        await page.locator("#retryBook").wait_for()
        await self.stored(page, 1)
        self.assertFalse(await page.locator("#turnPage").is_visible())
        self.assertTrue(await page.locator("#restart").is_disabled())
        self.assertEqual(await page.locator("#bookCount").text_content(), "已完成 0 / 4")
        await page.locator("#retryBook").click()
        await page.locator("#turnPage").wait_for()
        await self.stored(page, 2, 1)
        self.assertFalse(await page.locator("#retryBook").is_visible())
        await page.locator("#turnPage").click()
        await self.ready(page, 2, 1)

    async def observe(self):
        async with h.browser._browser(raster_2d=True) as browser:
            with self.subTest(case="restart, switch and reload"):
                async with self.open_page(browser) as page:
                    await self.lifecycle(page)
            with self.subTest(case="retry a quota failure"):
                async with self.open_page(browser, fail=True) as page:
                    await self.retry(page)
            for raw in ('{"done":', '{"done":[false,true,false,false],"current":1,"reward":false}'):
                with self.subTest(case="preserve invalid storage", raw=raw):
                    async with self.open_page(browser, malformed=raw) as page:
                        retry = page.locator("#retryBook")
                        await retry.wait_for()
                        await retry.click()
                        self.assertTrue(await retry.is_visible())
                        self.assertFalse(await page.locator("#turnPage").is_visible())
                        self.assertEqual(await page.locator("#ready").count(), 0)
                        await self.stored(page, 0, malformed=raw)

    def test_synthetic_book_lifetime(self):
        asyncio.run(self.observe())


if __name__ == "__main__":
    unittest.main()
