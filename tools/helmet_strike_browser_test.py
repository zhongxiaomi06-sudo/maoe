"""Visible terrain input with the pinned renderer and synthetic worker replies."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_excavate_test as edit  # noqa: E402
import helmet_landscape_probe as view  # noqa: E402
import helmet_strike_probe as strike  # noqa: E402

probe = edit.t.probe
SIZE = (1366, 768)
CENTER = (683, 384)


@unittest.skipUnless(edit.support.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def test_visible_edit_and_input_rejections(self):
        from playwright.async_api import Mouse

        original = edit.support.fixture.Offline
        original.setUpClass()
        native_click = Mouse.click

        async def drive(browser, case="ok", gesture="native"):
            previous = edit.app.excavate.Phase(edit.app.excavate.density.Phase(edit.prior.SPEC),
                                               edit.SPEC)
            phase = strike.Phase(previous)
            source = edit._scripts(original, case)
            scripts = view.link(source)
            self.assertEqual({k for k in scripts if scripts[k] != source[k]}, {"host"})
            self.assertNotEqual(phase.observer_digest(), previous.observer_digest())
            clicked, active, closed = [], [], []

            async def click(mouse, x, y, **kwargs):
                clicked.append((x, y))
                self.assertEqual(clicked, [CENTER])
                context, = browser.contexts
                page, = context.pages
                self.assertTrue(await page.evaluate("""() => {
                    const canvas = document.elementFromPoint(683, 384)
                    return document.visibilityState === 'visible' &&
                        canvas instanceof HTMLCanvasElement && canvas.isConnected &&
                        canvas.width === 1366 && canvas.height === 768
                }"""))
                active.extend(page.workers)
                self.assertGreaterEqual(len(active), 3)
                for worker in active:
                    worker.on("close", lambda *_, w=worker: closed.append(w))
                if gesture == "synthetic":
                    # Same target, buttons, order and coordinates. DOM events lack trust.
                    await page.evaluate("""() => {
                        const canvas = document.elementFromPoint(683, 384)
                        for (const type of ['pointerdown', 'pointerup', 'click']) {
                            canvas.dispatchEvent(new PointerEvent(type, {
                                bubbles: true, cancelable: true, clientX: 683, clientY: 384,
                                pointerId: 1, pointerType: 'mouse', isPrimary: true,
                                button: 0, buttons: type === 'pointerdown' ? 1 : 0
                            }))
                        }
                    }""")
                    return
                if gesture == "offset":
                    x += 8
                await native_click(mouse, x, y, **kwargs)

            try:
                with patch.object(Mouse, "click", click):
                    sample = await asyncio.wait_for(
                        probe._drive(browser, scripts, edit.h.fingerprint(scripts), original.roles,
                                     original.point, phase.observer_digest(), ground=phase), 165)
            finally:
                self.assertFalse(browser.contexts)
                self.assertEqual(clicked, [CENTER])
            self.assertEqual(len(active), sample["pool"] + 1)
            self.assertCountEqual(closed, active)
            self.assertTrue(sample["closed"] and sample["ready"])
            self.assertEqual(sample["sent"], 2 * sample["pool"] + 1)
            self.assertEqual(sample["received"], sample["pool"] + 1)
            self.assertEqual((sample["detailSent"], sample["detailReceived"]), (2, 1))
            self.assertEqual(sample["edit"], dict(edit.EDIT, meshSent=sample["pool"] + 1))
            self.assertEqual(sample["density"], edit.prior.GOOD)
            self.assertEqual(sample["contact"], edit.support.CONTACT)
            result = sample["strike"]
            self.assertEqual(result["clicks"], 1)
            self.assertIs(result["trusted"], True)
            self.assertIs(result["center"], True)
            before, after = result["frames"]
            self.assertGreater(min(before["triangles"], after["triangles"]), 0)
            self.assertEqual(before["changed"], 0)
            self.assertTrue(16 <= after["changed"] <= 1024)
            first, second = phase.pictures
            self.assertNotEqual(first, second)
            self.assertEqual(sample["frames"], [view.frame(data, SIZE) for data in (first, second)])
            strike.verify_pictures(sample, phase.pictures)

        async def exercise():
            async with probe.desktop._browser(raster_2d=False) as browser:
                await drive(browser)
                for gesture in ("synthetic", "offset"):
                    with self.subTest(gesture=gesture), self.assertRaisesRegex(ValueError, "^STRIKE_EVENT$"):
                        await drive(browser, gesture=gesture)
                for case, code in (("fixed density", "EDIT_DENSITY"), ("fixed mesh", "EDIT_GEOMETRY")):
                    with self.subTest(case=case), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                        await drive(browser, case=case)

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
