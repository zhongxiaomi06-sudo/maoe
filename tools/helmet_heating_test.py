"""Exercise the exact isolated render path with a synthetic, in-memory chapter."""
import asyncio
import base64
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_heating as pressure  # noqa: E402
from helmet_collection_fixture import _NODE, _ROOT, _WEBP, _png  # noqa: E402

h = pressure.h


def fixture():
    js = ('import {example} from "./tools/helmet-heating-fixture.mjs";'
          'process.stdout.write(JSON.stringify(example()));')
    data = json.loads(subprocess.check_output(
        [_NODE, "--input-type=module", "-e", js], cwd=_ROOT,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, timeout=20))
    images, rows = [], []
    for i in range(9):
        key = f"b{i}." + ("webp" if i in (0, 8) else "png")
        if i in (0, 8):
            blob = base64.b64decode(_WEBP[9 if i else 5])
        else:
            blob = _png(f"{i*25:02x}{220-i*20:02x}42")
        rows.append(dict(key=key, sha256=h.sha(blob), bytes=len(blob), origin=h.sha(key.encode()),
                         width=16, height=16))
        images.append(base64.b64encode(blob).decode())
    return dict(data, assets=rows, images=images, frames=data["chapter"]["art"].copy(),
                words=["林间练习", "在光下等一会儿。", "按住中央，松开暂停。", "收集好颜色了。"],
                plans=pressure.plans("start"))


class Press(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixture()

    def setUp(self):
        self.req = copy.deepcopy(self.fixture)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.online = 0

    def send(self, **values):
        def pipe(orders, online):
            self.assertEqual(orders, [])
            self.online += int(online)
            return dict(binding="0"*64, patches=[])
        return pressure.handoff(self.store, "fixture", "a"*40, dict(self.req, **values),
                                lambda: None, pipe)

    def test_require_all_evidence_and_pixels(self):
        with patch.object(h.browser, "observe_desktop") as observe:
            result = self.send()
            self.assertEqual(result["files"], 11)
            self.assertFalse(result["executed"])
            for k, v in [
                ("isolation", "a"*64), ("frames", self.req["frames"][::-1]),
                ("foreground", "f"*64), ("images", self.req["images"][::-1]),
                ("fallback", self.req["foreground"]), ("fallback", h.sha(b"hand.png")),
                ("fallback", self.req["assets"][6]["sha256"]),
                ("chapter", dict(self.req["chapter"], badge="b6.png", detail=dict(src="b1.png"))),
                ("chapter", dict(self.req["chapter"], art=self.req["frames"][::-1])),
                ("chapter", dict(self.req["chapter"], wrapper=dict(src="b1.png"), badge="b2.png")),
                ("orders", []), ("words", ["https://example.invalid"]*4),
                ("plans", self.req["plans"][::-1]),
                ("plans", [self.req["plans"][0], pressure.plans("keys")[1]]),
            ]:
                with self.subTest(field=k), self.assertRaises(ValueError):
                    self.send(**{k: v})
            rows = copy.deepcopy(self.req["assets"])
            rows[3]["width"] += 1
            with self.assertRaisesRegex(ValueError, "PRESS_PNG"):
                self.send(assets=rows)
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.send(confirm=result["seal"], plans=pressure.plans("mouse"))
            observe.assert_not_called()
            self.assertEqual(self.online, 0)

    def test_fallback_is_a_second_reference_to_the_original_hand(self):
        files, _, _ = pressure.assemble(self.req)
        code = files["heating.js"]
        self.assertNotIn(b"old/hand.png", code)
        self.assertNotIn(b"fixed.png", code)
        self.assertIn(b'chapter.detail?chapter.detail.src:"b6.png"', code)
        self.assertIn(b'position("b7.png"', code)
        self.assertEqual(len(files), 11)
        with self.assertRaisesRegex(ValueError, "MISSING_ASSET"):
            h.archive.package(dict(files, **{"heating.js":
                              code.replace(b'src:"b6.png"', b'src:"old/hand.png"')}))

    def test_chapter_values(self):
        chapter = self.req["chapter"]
        chapter.update(name="春 · 竹影摇风", title="风吹山谷", help="山谷里的风",
                       tip="轻轻摇动窗边的风铃。远处响起了。",
                       goal="山谷里所有的风铃都响了。", light="rgba(240,130,22,.5)")
        self.assertEqual(len(pressure.material(self.req)), 9)
        for value in ("url(b6.png)", "rgba(2,2,2,0.9);", "b8.webp", "ignored.png", [], "x\ny"):
            with self.assertRaises(ValueError):
                pressure.material(dict(self.req, chapter=dict(chapter, light=value)))

    def test_press_focus_and_decoration_bounds(self):
        files, _, _ = pressure.assemble(self.req)
        resources = h.browser._resources(files)

        async def respond(route):
            entry = resources.get(route.request.url)
            if entry is None:
                return await route.abort()
            mime, body = entry
            await route.fulfill(content_type=mime, body=body)

        async def inspect():
            async with h.browser._browser(raster_2d=True) as browser:
                for spec in self.req["plans"]:
                    ctx = await browser.new_context(
                        offline=True, service_workers="block", accept_downloads=False,
                        permissions=[], viewport=dict(width=spec["width"], height=spec["height"]))
                    try:
                        await ctx.route("**/*", respond)
                        page = await ctx.new_page()
                        await page.goto(h.browser._ORIGIN+"index.html")
                        await page.wait_for_selector("#ready", state="attached", timeout=5000)
                        probe = """()=>{
                          const box=s=>document.querySelector(s).getBoundingClientRect();
                          const b=box('#stage'),d=box('[data-hand]'),p=box('#press');
                          const t=document.querySelector('#press');
                          const outline=getComputedStyle(t,'::after');
                          return [p.x,p.y,p.width,p.height,
                            d.top>p.bottom&&d.bottom<=b.bottom-3&&d.bottom>=b.bottom-6,
                            t===document.elementFromPoint(b.left+b.width/2,b.top+b.height*.55),
                            getComputedStyle(document.querySelector('#copy')).textAlign,
                            document.activeElement===t&&outline.pointerEvents==='none'&&
                              outline.outlineWidth==='2px'&&parseFloat(outline.top)<-4];
                        }"""
                        first = await page.evaluate(probe)
                        self.assertEqual(first[4:], [True, True, "center", False])
                        await page.keyboard.press("Tab")
                        self.assertEqual(await page.evaluate(probe), first[:7]+[True])
                        await page.locator("#restart").click()
                        await page.wait_for_selector("#ready", state="attached", timeout=5000)
                        self.assertEqual(await page.evaluate(probe), first)
                    finally:
                        await ctx.close()

        asyncio.run(inspect())

    def test_pause_requires_both_fixed_views_and_bound_failures(self):
        plans = pressure.plans("pause")
        for i, old in enumerate(pressure.plans("resume")):
            new = plans[i]
            self.assertEqual(new["steps"][3:], old["steps"][4:])
            self.assertEqual(new["steps"][:2], old["steps"][:2])
            self.assertEqual(new["steps"][2], dict(old["steps"][2],
                                                action="click", holdSecond=True))
            with self.assertRaises(ValueError):
                h.browser.validate_plan(new)
            with self.assertRaises(ValueError):
                h.browser.observe_desktop({}, new, evidence=True)
            h.browser.validate_plan(pressure.pause_pointer(new))
            for patch_step in ({"holdSecond": 1}, {"x": 0}, {"action": "down"}):
                changed = copy.deepcopy(plans)
                changed[i]["steps"][2].update(patch_step)
                with self.assertRaisesRegex(ValueError, "PRESS_PLAN"):
                    self.send(plans=changed)
            for p, index in ((old, 4), (new, 3)):
                for code in ("WAIT_TIMEOUT", "TEXT_MISMATCH", "AMBIGUOUS", "ASSERTION"):
                    v = dict(ok=False, partial=True, failedPhase="CHECK", failedStep=index,
                             failedAction=p["steps"][index-1]["action"], code=code)
                    self.assertEqual(h.evidence_length(v, p), index-1)
                    altered = copy.deepcopy(p)
                    altered["steps"][-1]["selector"] = "#ready"
                    with self.assertRaises(ValueError):
                        h.evidence_length(v, altered)
                with self.assertRaises(ValueError):
                    h.evidence_length(dict(v, code="PRIVACY"), p)
        with self.assertRaisesRegex(ValueError, "PRESS_PLAN"):
            self.send(plans=[plans[0], old])
        self.assertEqual(self.online, 0)

    def test_pause_releases_before_slow_capture(self):
        self.req["plans"] = pressure.plans("pause")
        self.req["words"][2:] = ["按住中间的圆盘。松手后可以暂停。", "山谷里所有的风铃都响了。"]
        seal = self.send()["seal"]
        capture = h.browser._capture_png
        recorded = []
        layouts = {}

        async def slow(page, mask, surface, location, index):
            if index == 3:
                await asyncio.sleep(1.1)
                recorded.append(index)
            if index in (2, 6, 7, 12, 16):
                geometry = await page.evaluate("""()=>{
                  const box=id=>document.getElementById(id).getBoundingClientRect();
                  const b=box("restart"), help=box("keyboardHint"), end=box("finished");
                  const visible=end.height>0?end:help;
                  const label=document.getElementById(end.height>0?"finished":"keyboardHint");
                  return [[b.left,b.top,b.right,b.bottom],help.height>0,end.height>0,
                    !!document.getElementById("paused"),
                    label.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
                    label.scrollWidth<=label.clientWidth && label.scrollHeight<=label.clientHeight &&
                    visible.top>b.bottom && visible.bottom<innerHeight &&
                    visible.width>0 && visible.left>=0 && visible.right<=innerWidth];
                }""")
                layouts.setdefault(page.viewport_size["width"], {})[index] = geometry
            return await capture(page, mask, surface, location, index)

        with patch.object(h.browser, "_capture_png", slow):
            report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [(v.get("code"), v.get("failedStep"))
                                                       for v in report["views"]])
        self.assertEqual(recorded, [3, 3])
        self.assertEqual(set(layouts), {1366, 1920})
        for width, samples in layouts.items():
            self.assertEqual(set(samples), {2, 6, 7, 12, 16})
            for index, (bounds, *labels) in samples.items():
                with self.subTest(width=width, frame=index):
                    self.assertEqual(labels, [index != 12, index == 12, index == 6, True])
                    for edge, original in zip(bounds, samples[2][0], strict=True):
                        self.assertAlmostEqual(edge, original, delta=.5)
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual(self.online, 1)
        for plan, row in zip(self.req["plans"], report["views"], strict=True):
            self.assertEqual(row["frames"], 17)
            self.assertEqual((row["actions"], row["inputActions"]), (4, 5))
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(dict(row, inputActions=4), plan)
            self.assertIs(row["steps"][2]["holdSecond"], True)
            for value in (False, 1, None):
                fake = copy.deepcopy(row)
                fake["steps"][2]["holdSecond"] = value
                with self.assertRaises(ValueError):
                    h.check_view(fake, plan)

    def test_ordered_four_images_held_and_keyed(self):
        archive = None
        for kind in ("mouse", "keys", "resume"):
            self.req["plans"] = pressure.plans(kind)
            result = self.send()
            archive = archive or result["zip"]
            self.assertEqual(result["zip"], archive)
            seal = result["seal"]
            capture = h.browser._capture_png
            delayed = []

            async def slow_capture(page, mask, surface, location, index):
                if kind == "resume" and index == 4:
                    delayed.append(index)
                    await asyncio.sleep(.85)
                return await capture(page, mask, surface, location, index)

            with patch.object(h.browser, "_capture_png", slow_capture):
                end = self.send(confirm=seal)
            self.assertEqual(end["status"], "observed", [(row.get("code"), row.get("failedStep"),
                             row.get("failedPhase")) for row in end["views"]])
            self.assertEqual(delayed, [4, 4] if kind == "resume" else [])
            check = self.send(audit=seal)
            self.assertTrue(check["verified"] and check["current"] and check["readOnly"])
            self.assertEqual(check["views"], end["views"])
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=seal)
        self.assertEqual(self.online, 3)
