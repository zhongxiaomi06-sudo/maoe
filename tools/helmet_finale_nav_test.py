"""Offline four-leaf navigation. The third and fourth activities are test mounts."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book_nav_test as prior  # noqa: E402
import helmet_book_reload_test as reload_test  # noqa: E402
from helmet_book_fixture import fixture  # noqa: E402

bridge, h = prior.bridge, prior.h
_THREE = prior._stored(3)
_FOUR = '{"done":[true,true,true,true],"current":4,"reward":true}'
_FOURTH = (prior._MOUNT.replace(b"thirdTest", b"fourthTest")
           .replace(b"Test three", b"Test four").replace(b"Third fixture", b"Fourth fixture"))

# Simulate a stale post-write read, with the write itself left intact. The
# inherited probe has an independent, previously bound getItem for inspection.
_STALE = """([key,old,full])=>{
  const get=Storage.prototype.getItem;
  let pending=true;
  Storage.prototype.getItem=function(name){
    const raw=get.call(this,name);
    if(this===localStorage && name===key && raw===full && pending){
      pending=false;
      return old;
    }
    return raw;
  };
}"""


class FinaleNavigation(reload_test.Reload):
    @classmethod
    def setUpClass(cls):
        req = fixture()
        base, reader, heating, spec = prior.book._pair(req)
        cls.key = json.loads(spec)["storage"]
        cls.drags = [s for s in req["plans"][0]["steps"] if s["action"] == "drag"][:3]
        files = {**base, "index.html": bridge.page("Synthetic", third=True, fourth=True),
                 "maoe-book.js": bridge.script(reader, heating, spec,
                                                third=prior._MOUNT, fourth=_FOURTH)}
        cls.resources = h.browser._resources(files)

    async def progress(self, page, level, writes, *, raw=None):
        if raw is None and level:
            raw = _FOUR if level == 4 else prior._stored(level)
        await self.stored(page, writes, malformed=raw)
        self.assertEqual(await page.locator("#bookCount").text_content(), f"已完成 {level} / 4")
        self.assertEqual(await page.locator("#spine i.done").count(), level)
        award = page.locator("#bookAward")
        self.assertEqual(await award.count(), 1)
        self.assertEqual(await award.is_visible(), level == 4)
        if level == 4:
            self.assertEqual(await award.inner_text(), "全篇完成")

    async def mounted(self, page, chapter, level, writes):
        await page.locator("#ready").wait_for()
        self.assertEqual(await page.locator("#ready").count(), 1)
        self.assertEqual(await page.locator("#chapterMark").text_content(),
                         ("第一章", "第二章", "第三章", "第四章")[chapter-1])
        self.assertEqual(await page.locator("body").get_attribute("data-chapter"), str(chapter))
        self.assertEqual(await page.locator("#count").text_content(),
                         ("0 / 3", "1 / 4", "0 / 1", "0 / 1")[chapter-1])
        self.assertFalse(await page.locator("#finished").is_visible())
        self.assertFalse(await page.locator("#retryBook").is_visible())
        self.assertTrue(await page.locator("#restart").is_enabled())
        self.assertEqual(await page.locator("#turnPage").is_visible(), chapter <= level and chapter < 4)
        self.assertEqual(await page.locator("#prevPage").is_visible(), chapter > 1)
        for target, n in (("#press", 2), ("#thirdTest", 3), ("#fourthTest", 4)):
            self.assertEqual(await page.locator(target).count(), int(chapter == n))
        await self.progress(page, level, writes)

    async def finish(self, page, selector, level, writes):
        await page.locator(selector).click()
        await page.locator("#finished").wait_for()
        await self.progress(page, level, writes)

    async def all_chapters(self, page):
        await self.mounted(page, 1, 0, 0)
        await self.collect(page)
        await page.locator("#finished").wait_for()
        await self.progress(page, 1, 1)
        await page.locator("#turnPage").click()
        await self.mounted(page, 2, 1, 1)
        await self.heat(page)
        await page.locator("#finished").wait_for()
        await self.progress(page, 2, 2)
        await page.locator("#turnPage").click()
        await self.mounted(page, 3, 2, 2)
        await self.finish(page, "#thirdTest", 3, 3)
        await page.locator("#turnPage").click()
        await self.mounted(page, 4, 3, 3)
        await self.finish(page, "#fourthTest", 4, 4)
        self.assertFalse(await page.locator("#turnPage").is_visible())
        # Replay and navigation must leave the committed bits and reward alone.
        await page.locator("#restart").click()
        await self.mounted(page, 4, 4, 4)
        await self.finish(page, "#fourthTest", 4, 4)
        await page.locator("#prevPage").click()
        await self.mounted(page, 3, 4, 4)
        await self.finish(page, "#thirdTest", 4, 4)
        await page.locator("#turnPage").click()
        await self.mounted(page, 4, 4, 4)
        await page.reload()
        await self.mounted(page, 4, 4, 0)

    async def legacy(self, page):
        await page.set_viewport_size(dict(width=1920, height=1080))
        await self.mounted(page, 4, 3, 0)
        for button, chapter in (("#restart", 4), ("#prevPage", 3)):
            await page.locator("#fourthTest").click()
            await page.locator(button).click()
            # Cross the synthetic mount's 620 ms completion deadline.
            await page.wait_for_timeout(740)
            await self.mounted(page, chapter, 3, 0)
        await page.locator("#turnPage").click()
        await self.mounted(page, 4, 3, 0)
        await self.finish(page, "#fourthTest", 4, 1)

    async def failed_save(self, page, stale):
        await self.mounted(page, 4, 3, 0)
        if stale:
            await page.evaluate(_STALE, [self.key, _THREE, _FOUR])
        await page.locator("#fourthTest").click()
        await page.locator("#retryBook").wait_for()
        # Visible chapter completion alone cannot establish a saved award.
        self.assertTrue(await page.locator("#finished").is_visible())
        await self.progress(page, 3, 1, raw=_FOUR if stale else _THREE)
        self.assertTrue(await page.locator("#restart").is_disabled())
        for link in ("#turnPage", "#prevPage"):
            self.assertFalse(await page.locator(link).is_visible())
        await page.locator("#retryBook").click()
        await page.locator("#bookAward").wait_for()
        await self.progress(page, 4, 1 if stale else 2)
        self.assertFalse(await page.locator("#retryBook").is_visible())
        self.assertTrue(await page.locator("#restart").is_enabled())
        self.assertTrue(await page.locator("#prevPage").is_visible())
        self.assertFalse(await page.locator("#turnPage").is_visible())

    async def observe(self):
        async with h.browser._browser(raster_2d=True) as browser:
            with self.subTest(case="complete, reread and reload"):
                async with self.open_page(browser) as page:
                    await self.all_chapters(page)
            with self.subTest(case="prior three-chapter save and canceled callbacks"):
                async with self.open_page(browser, malformed=_THREE) as page:
                    await self.legacy(page)
            for stale in (False, True):
                with self.subTest(case="stale read" if stale else "quota"):
                    async with self.open_page(browser, malformed=_THREE, fail=not stale) as page:
                        await self.failed_save(page, stale)
            for raw in ('{"done":', prior._stored(4), _THREE.replace("false}", "true}"),
                        _FOUR.replace("true}", "1}"), _FOUR.replace("[true,", "[false,")):
                with self.subTest(case="preserve malformed record", raw=raw):
                    async with self.open_page(browser, malformed=raw) as page:
                        retry = page.locator("#retryBook")
                        await retry.wait_for()
                        await retry.click()
                        self.assertTrue(await retry.is_visible())
                        self.assertEqual(await page.locator("#ready").count(), 0)
                        self.assertFalse(await page.locator("#bookAward").is_visible())
                        self.assertFalse(await page.locator("#turnPage").is_visible())
                        self.assertFalse(await page.locator("#prevPage").is_visible())
                        await self.stored(page, 0, malformed=raw)


if __name__ == "__main__":
    unittest.main()
