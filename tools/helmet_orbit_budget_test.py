"""No large allocations. Exercise admission and both sides of each byte cap."""
import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402
import helmet_collection as collection  # noqa: E402
import helmet_orbit_plan as orbit  # noqa: E402
import helmet_book_plan as book  # noqa: E402
from helmet_book_plan_test import shot  # noqa: E402
from helmet_orbit_plan_test import drags, names  # noqa: E402

MiB = 1024**2
SIZE = dict(width=1920, height=1080)


class Budget(unittest.TestCase):
    def test_scoped_capture_and_cleanup(self):
        from playwright.async_api import TimeoutError as FrameTimeout
        small, big = orbit.plans(drags())
        error = FrameTimeout("synthetic")
        page = AsyncMock()
        page.screenshot.side_effect = error
        loc = {"_large_orbit": True, "_art_step": 34}
        with self.assertRaises(FrameTimeout):
            asyncio.run(browser._capture_png(page, [], None, loc, 34))
        self.assertEqual(page.screenshot.call_args.kwargs["timeout"], 30000)
        old = loc.copy()
        row = browser._art_timeout(loc, "CAPTURE", error)
        self.assertEqual(row["timeoutSource"], "FRAME")
        self.assertNotIn("_capture", loc)
        self.assertEqual(collection.frames_count(row, big, names()), 0)
        self.assertNotIn("timeoutSource", browser._art_timeout(old.copy(), "TEARDOWN", error))
        self.assertNotIn("timeoutSource", browser._art_timeout(old.copy(), "CAPTURE", TimeoutError()))
        self.assertNotIn("timeoutSource", browser._art_timeout(dict(old, _art_step=35), "CAPTURE", error))
        other = TimeoutError()
        other.__cause__ = asyncio.CancelledError()
        deadline = dict(old, _capture=(34, other.__cause__))
        self.assertEqual(browser._art_timeout(deadline, "CAPTURE", other)["timeoutSource"], "VIEW")
        for r, p in [(row, small), (dict(row, timeoutSource="INPUT"), big),
                     (dict(row, failedPhase="INPUT"), big), (dict(row, failedStep=61), big)]:
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                collection.frames_count(r, p, names())

    def test_only_named_failures_for_this_route(self):
        small, big = orbit.plans(drags())
        row = {"code": "ORBIT_FRAME_TOTAL", "ok": False}
        self.assertEqual(collection.frames_count(row, big, names()), 0)
        for r, p, f in [(row, small, names()), (dict(row, ok=True), big, names()),
                        (row, big, names()-{"c1.png"}), (row, big, None),
                        (dict(row, code="ORBIT_FRAME_OTHER"), big, names())]:
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                collection.frames_count(r, p, f)

    def test_exact_plan_and_size(self):
        small, big = orbit.plans(drags())
        self.assertTrue(browser._check_book_view(big, names()))
        self.assertFalse(browser._check_book_view(small, names()))
        self.assertFalse(browser._check_book_view(book.plans(drags())[1],
                                                  {k for k in names() if not k.startswith("c")}))
        with self.assertRaises(ValueError):
            browser._check_book_view(big, (names()-{"c7.png"}) | {"wrong.png"})
        with self.assertRaises(ValueError):
            browser._check_book_view(dict(big, steps=big["steps"][:-1]), names())
        with self.assertRaises(ValueError):
            browser._FrameBudget(SIZE, book=False, large_orbit=True)
        with self.assertRaises(ValueError):
            browser._FrameBudget(dict(width=1366, height=768), book=True, large_orbit=True)

    def test_distinct_cap_and_equal_bytes(self):
        pool = browser._FrameBudget(SIZE, book=True, large_orbit=True)
        pool.distinct = pool.total = 160*MiB-64
        frame = pool.retain(shot())
        self.assertIs(pool.retain(shot()), frame)
        self.assertEqual(pool.distinct, 160*MiB)
        with self.assertRaisesRegex(ValueError, "^ORBIT_FRAME_DISTINCT$"):
            pool.retain(shot(last=1))

    def test_total_and_single_frame_limits_unchanged(self):
        pool = browser._FrameBudget(SIZE, book=True, large_orbit=True)
        for code, data in [("FORMAT", bytes(64)), ("VIEW", shot()[:16]+bytes(9)),
                           ("SIZE", shot(9*MiB+1))]:
            with self.assertRaisesRegex(ValueError, "^ORBIT_FRAME_"+code+"$"):
                pool.retain(data)
        pool.total = 192*MiB-64
        pool.retain(shot())
        with self.assertRaisesRegex(ValueError, "^ORBIT_FRAME_TOTAL$"):
            pool.retain(shot())


if __name__ == "__main__":
    unittest.main()
