"""Synthetic book deadlines and failure receipts. Never launch a browser."""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402
import helmet_collection as collection  # noqa: E402
import helmet_finale_plan as finale  # noqa: E402
import helmet_orbit_plan as orbit  # noqa: E402
from helmet_finale_plan_test import drags, names, previous_names  # noqa: E402


@asynccontextmanager
async def stub_browser(*, raster_2d):
    assert raster_2d is True
    yield None


def routes():
    for kind in ("entry", "full", "cancel"):
        yield kind, finale.plans(drags(), kind), names()
    yield "orbit", orbit.plans(drags()), previous_names()


class Budget(unittest.TestCase):
    def test_real_driver_deadline_and_screenshot_settings(self):
        for kind, pair, archive in routes():
            for big, page in enumerate(pair):
                with self.subTest(kind=kind, width=page["width"]):
                    with patch.object(browser, "_browser", stub_browser), \
                            patch.object(browser, "_observe", return_value=({}, [])) as observe, \
                            patch.object(asyncio, "wait_for", wraps=asyncio.wait_for) as wait:
                        browser.observe_desktop(dict.fromkeys(archive, b"x"), page,
                                                artwork=True, evidence=True)
                    cancel = kind == "cancel"
                    self.assertEqual(wait.await_args.kwargs["timeout"], 300 if cancel else 180)
                    self.assertEqual(browser._book_scope(page, archive), (bool(big), cancel))
                    loc = observe.await_args.kwargs["location"]
                    self.assertEqual(loc.get("_large_orbit", False), bool(big))
                    self.assertEqual(loc.get("_finale_cancel", False), cancel)
                    target = AsyncMock()
                    asyncio.run(browser._capture_png(target, [], None, loc, 56))
                    self.assertEqual(target.screenshot.await_args.kwargs["timeout"],
                                     30000 if big or cancel else 15000)

    def test_no_deadline_for_wrong_archive_step_or_mount(self):
        small, big = finale.plans(drags(), "cancel")
        bad = deepcopy(small)
        bad["steps"][41]["key"] = "Enter"
        with patch.object(browser, "_browser") as launch:
            for page, archive, evidence in [
                (bad, names(), True), (small, previous_names(), True),
                (big, names()-{"d2.png"} | {"extra.png"}, True),
                (dict(small, width=1365), names(), True),
                (dict(big, subdirectory=False), names(), True), (small, names(), False),
            ]:
                with self.assertRaises(ValueError):
                    browser.observe_desktop(dict.fromkeys(archive, b"x"), page,
                                            artwork=True, evidence=evidence)
            launch.assert_not_called()

    def test_bad_preflight_preserves_loop_handler(self):
        plan = finale.plans(drags(), "cancel")[0]
        size = {k: plan[k] for k in ("width", "height")}

        async def reject():
            loop = asyncio.get_running_loop()
            before = loop.get_exception_handler()
            for prefix in ("", browser._SUBDIRECTORY, "https://other.invalid/"):
                resources = browser._resources(dict.fromkeys(names(), b"x"))
                resources[prefix+"d3.png"] = resources.pop(browser._ORIGIN+"d3.png")
                with self.assertRaisesRegex(ValueError, "^INPUT$"):
                    await browser._run(resources, size, plan["steps"], evidence=True,
                                       subdirectory=True, artwork=True)
                self.assertIs(loop.get_exception_handler(), before)

        with patch.object(browser, "_browser") as launch:
            asyncio.run(reject())
            launch.assert_not_called()

    def test_capture_step_and_cause_identity(self):
        from playwright.async_api import TimeoutError as FrameTimeout

        for cause, source in [(FrameTimeout("synthetic"), "FRAME"),
                              (asyncio.CancelledError(), "VIEW")]:
            timeout = cause
            if source == "VIEW":
                timeout = TimeoutError()
                timeout.__cause__ = cause
            loc = {"_finale_cancel": True, "_art_step": 56}
            fake = AsyncMock()
            fake.screenshot.side_effect = cause
            with self.assertRaises(type(cause)):
                asyncio.run(browser._capture_png(fake, [], None, loc, 56))
            unrelated = TimeoutError()
            unrelated.__cause__ = asyncio.CancelledError()
            for other, phase, error in [(dict(loc, _art_step=57), "CAPTURE", timeout),
                                        (loc.copy(), "TEARDOWN", timeout),
                                        (loc.copy(), "CAPTURE", unrelated),
                                        (loc.copy(), "CAPTURE", FrameTimeout("synthetic"))]:
                self.assertNotIn("timeoutSource", browser._art_timeout(other, phase, error))
                self.assertNotIn("_capture", other)
            row = browser._art_timeout(loc, "CAPTURE", timeout)
            self.assertEqual(row["timeoutSource"], source)
            self.assertNotIn("_capture", loc)
            for page in finale.plans(drags(), "cancel"):
                self.assertEqual(collection.frames_count(row, page, names()), 0)

    def test_legacy_receipts_and_scoped_failures(self):
        old = dict(ok=False, code="ART_TIMEOUT", failedStep=0, failedPhase="CAPTURE")
        marked = dict(old, timeoutSource="FRAME")
        frame = dict(ok=False, code="ORBIT_FRAME_DISTINCT")
        for kind, pair, archive in routes():
            for big, page in enumerate(pair):
                self.assertEqual(collection.frames_count(old, page, archive), 0)
                if big or kind == "cancel":
                    self.assertEqual(collection.frames_count(marked, page, archive), 0)
                else:
                    with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                        collection.frames_count(marked, page, archive)
                if big:
                    self.assertEqual(collection.frames_count(frame, page, archive), 0)
                else:
                    with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                        collection.frames_count(frame, page, archive)
        small = finale.plans(drags(), "cancel")[0]
        for row in [dict(marked, failedStep=61), dict(marked, failedStep=False),
                    dict(marked, failedPhase="INPUT"), dict(marked, timeoutSource="INPUT"),
                    dict(marked, extra=False), dict(marked, ok=True)]:
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                collection.frames_count(row, small, names())
        for files in [None, names()-{"d3.png"}, names()-{"d3.png"} | {"bad.png"}]:
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                collection.frames_count(marked, small, files)
        small["steps"][-1]["textSha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            collection.frames_count(marked, small, names())


if __name__ == "__main__":
    unittest.main()
