"""Offline navigation tests. Only the third activity is a test mount."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book_reload_test as prior  # noqa: E402
from helmet_book_fixture import fixture  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402

book, h = prior.book, prior.h
bridge = book.book

# Exercise the real lifecycle API. The mount can report completion but never
# sees, creates or writes a progress record. Only the compiled core handles it.
_MOUNT = ("function(__folioOwner92){\n" + ROUNDS + r"""
  const by=id=>document.getElementById(id);
  const root=by("stage"), restart=by("restart"), finished=by("finished");
  const owner=makeRounds(), life=new AbortController();
  __folioOwner92.own(()=>{life.abort();owner.close()});
  function round(){
    const lease=owner.begin();
    __folioOwner92.begin(lease);
    const ready=document.createElement("i"),button=document.createElement("button");
    ready.id="ready";
    button.id="thirdTest";
    button.textContent="Finish";
    by("title").textContent="Test three";
    by("copy").textContent="Third fixture";
    by("count").textContent="0 / 1";
    by("instruction").textContent="Test prompt";
    finished.hidden=true;
    finished.textContent="Test complete";
    lease.own(()=>{ready.remove();button.remove()});
    button.addEventListener("click",event=>{
      if(!event.isTrusted)return;
      button.disabled=true;
      lease.after(620,()=>{
        by("count").textContent="1 / 1";
        finished.hidden=false;
        __folioOwner92.done(lease);
      });
    });
    root.append(button);
    root.inert=false;
    restart.disabled=false;
    document.body.append(ready);
    __folioOwner92.ready(lease);
  }
  restart.addEventListener("click",event=>{
    if(event.isTrusted&&!restart.disabled)round();
  },{signal:life.signal});
  round();
}""").encode()


def _stored(level):
    return json.dumps(dict(done=[i < level for i in range(4)], current=level, reward=False),
                      separators=(",", ":"))


class Navigation(prior.Reload):
    """Use the original lifetime suite, including bad records and retry on quota."""

    @classmethod
    def setUpClass(cls):
        req = fixture()
        base, reader, heating, spec = book._pair(req)
        cls.key = json.loads(spec)["storage"]
        cls.drags = [s for s in req["plans"][0]["steps"] if s["action"] == "drag"][:3]
        files = {**base, "index.html": bridge.page("Synthetic", third=True),
                 "maoe-book.js": bridge.script(reader, heating, spec, third=_MOUNT)}
        cls.resources = h.browser._resources(files)

    def test_legacy_bytes(self):
        # Test only the original template bytes, independent of the compressor.
        reader = bridge.first.script() + b"\n})();"
        heating = bridge.second.SCRIPT.encode() + b"\n})();"
        self.assertEqual(h.sha(bridge.page("Synthetic")),
                         "add5bf873295e6f86efd072cd3c7038d0a8dd67c9c8b22bcbabde2796fec7a8b")
        self.assertEqual(h.sha(bridge.script(reader, heating, b"{}")),
                         "c100f25c5804be0055c08514bcf43973a1b69f97c802bb09a554034625c51103")

    async def ready(self, page, chapter, level, *, focus=True):
        await page.locator("#ready").wait_for()
        self.assertEqual(await page.locator("#ready").count(), 1)
        self.assertEqual(await page.locator("#chapterMark").text_content(),
                         ("第一章", "第二章", "第三章")[chapter - 1])
        self.assertEqual(await page.locator("body").get_attribute("data-chapter"), str(chapter))
        self.assertEqual(await page.locator("#count").text_content(),
                         ("0 / 3", "1 / 4", "0 / 1")[chapter - 1])
        self.assertEqual(await page.locator("#bookCount").text_content(), f"已完成 {level} / 4")
        self.assertEqual(await page.locator("#spine i.done").count(), level)
        self.assertEqual(await page.locator("#turnPage").is_visible(), chapter <= level and chapter < 3)
        self.assertEqual(await page.locator("#prevPage").is_visible(), chapter > 1)
        self.assertFalse(await page.locator("#finished").is_visible())
        self.assertEqual(await page.locator("#heatStyle").get_attribute("media"),
                         "all" if chapter == 2 else "not all")
        for selector, expected in (("#press", 2), ("#keyboardHint", 2), ("#thirdTest", 3)):
            self.assertEqual(await page.locator(selector).count(), int(chapter == expected))
        if focus:
            self.assertEqual(await page.evaluate("document.activeElement.id"), "title")
        if chapter == 1:
            self.assertEqual(await page.locator("#copy").evaluate(
                "el=>getComputedStyle(el).textAlign"), "center")
        if chapter == 2 and level >= 2:
            left = await page.locator("#prevPage").bounding_box()
            right = await page.locator("#turnPage").bounding_box()
            self.assertEqual(left["y"], right["y"])
            self.assertLess(left["x"] + left["width"], right["x"])

    async def lifecycle(self, page):
        await self.ready(page, 1, 0)
        await self.collect(page)
        await page.locator("#finished").wait_for()
        await self.stored(page, 1, 1)
        await page.locator("#turnPage").click()
        await self.ready(page, 2, 1)
        await page.reload()
        await self.ready(page, 2, 1)
        await self.heat(page)
        await page.locator("#prevPage").click()
        await page.wait_for_timeout(800)
        await self.ready(page, 1, 1)
        await self.stored(page, 0, 1)
        await page.locator("#turnPage").click()
        await self.ready(page, 2, 1)
        await self.heat(page)
        await page.locator("#finished").wait_for()
        await self.stored(page, 1, 2)
        await page.locator("#turnPage").click()
        await self.ready(page, 3, 2)
        await page.reload()
        await self.ready(page, 3, 2)
        for selector, chapter in (("#restart", 3), ("#prevPage", 2)):
            await page.locator("#thirdTest").click()
            await page.locator(selector).click()
            await page.wait_for_timeout(720)
            await self.ready(page, chapter, 2, focus=chapter != 3)
            await self.stored(page, 0, 2)
        await page.locator("#turnPage").click()
        await self.ready(page, 3, 2)
        await page.keyboard.press("Tab")
        self.assertEqual(await page.evaluate("document.activeElement.id"), "thirdTest")
        await page.keyboard.press("Enter")
        await page.locator("#finished").wait_for()
        await self.stored(page, 1, 3)
        self.assertFalse(await page.locator("#turnPage").is_visible())
        await page.reload()
        await self.ready(page, 3, 3)
        # Re-reading any completed chapter must not advance to chapter four.
        for chapter, play in ((2, self.heat), (1, self.collect)):
            await page.locator("#prevPage").click()
            await self.ready(page, chapter, 3)
            await play(page)
            await page.locator("#finished").wait_for()
            await self.stored(page, 0, 3)
        for chapter in (2, 3):
            await page.locator("#turnPage").click()
            await self.ready(page, chapter, 3)
        await page.locator("#thirdTest").click()
        await page.locator("#finished").wait_for()
        await self.stored(page, 0, 3)

    async def observe(self):
        await super().observe()
        async with h.browser._browser(raster_2d=True) as browser:
            async with self.open_page(browser, malformed=_stored(0)) as page:
                await page.set_viewport_size(dict(width=1920, height=1080))
                await self.ready(page, 1, 0)
                await self.stored(page, 0, malformed=_stored(0))
            async with self.open_page(browser, malformed=_stored(4)) as page:
                await page.locator("#retryBook").wait_for()
                self.assertEqual(await page.locator("#ready").count(), 0)
                await self.stored(page, 0, malformed=_stored(4))
            async with self.open_page(browser, malformed=_stored(2)) as page:
                await self.ready(page, 3, 2)
                # A competing writer regressed the cursor after this page loaded.
                write = "([key,raw])=>localStorage.setItem(key,raw)"
                await page.evaluate(write, [self.key, _stored(1)])
                await page.locator("#thirdTest").click()
                await page.locator("#retryBook").wait_for()
                await self.stored(page, 1, 1)
                for selector in ("#prevPage", "#turnPage"):
                    self.assertFalse(await page.locator(selector).is_visible())
                self.assertTrue(await page.locator("#restart").is_disabled())
                await page.evaluate(write, [self.key, _stored(2)])
                await page.locator("#retryBook").click()
                await self.stored(page, 3, 3)
                self.assertTrue(await page.locator("#prevPage").is_visible())
                self.assertFalse(await page.locator("#turnPage").is_visible())


if __name__ == "__main__":
    unittest.main()
