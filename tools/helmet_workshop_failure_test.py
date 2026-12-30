"""Workshop capture failures with an in-memory transport and synthetic rows only."""

import hashlib
import itertools
import stat
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402
import helmet_workshop_route as route  # noqa: E402
from helmet_workshop_route_test import second_plan, second_rows  # noqa: E402

ERRORS = {"WORKSHOP_LAYOUT", "WORKSHOP_TIMEOUT", "WORKSHOP_STATE", "WORKSHOP_UNSTABLE"}
PLAN = second_plan(stop=2)
ROWS = second_rows(PLAN)
SIZE = dict(width=PLAN["width"], height=PLAN["height"])


def png(i):
    return (b"\x89PNG\r\n\x1a\n" + bytes(8) + SIZE["width"].to_bytes(4, "big")
            + SIZE["height"].to_bytes(4, "big") + bytes([i]))


class Prefix(unittest.TestCase):
    def test_alignment_for_second_chapter(self):
        self.assertEqual(len(PLAN["steps"]), 36)
        self.assertEqual(browser.WORKSHOP_CAPTURE_FAILURES, ERRORS | {"WORKSHOP_ROUTE"})
        results = PLAN["steps"][:35]
        frames = [png(i) for i in range(36)]
        rows = ROWS[:36]
        self.assertFalse(route.verify(PLAN, rows, complete=False))
        allow = browser._workshop_prefix
        for code in browser.WORKSHOP_CAPTURE_FAILURES:
            self.assertTrue(allow(code, "CAPTURE", 36, results, frames, rows))
            self.assertFalse(allow(code, "CAPTURE", 0, [], [], []))
            self.assertFalse(allow(code, "CAPTURE", 1, [], [], []))
            for bad in ("CHECK", "AFTER_CAPTURE", "POST_CAPTURE"):
                self.assertFalse(allow(code, bad, 36, results, frames, rows))
            for count in (35, 37):
                self.assertFalse(allow(code, "CAPTURE", count, results, frames, rows))
            for args in ((results[:-1], frames, rows), (PLAN["steps"], frames, rows),
                         (results, frames[:-1], rows), (results, frames+[png(36)], rows),
                         (results, frames, rows[:-1]), (results, frames, ROWS)):
                self.assertFalse(allow(code, "CAPTURE", 36, *args))
        for code in ("PRIVACY", "MONITOR", "SCRIPT", "WORKSHOP_OTHER", "TIMEOUT"):
            self.assertFalse(allow(code, "CAPTURE", 36, results, frames, rows))


class Capture(unittest.IsolatedAsyncioTestCase):
    async def observe(self, failure, failed_step=3, *, after=False, evidence=True):
        # Exercise the actual prefix and result builder without loading a page,
        # running JavaScript, calling Playwright or waiting on a real timer.
        watches = itertools.count()
        self.shots = []
        url = browser._SUBDIRECTORY + "index.html"
        ctx = Mock(route=AsyncMock(), route_web_socket=AsyncMock(), add_init_script=AsyncMock(),
                   close=AsyncMock())
        mouse = Mock(click=AsyncMock())

        async def load(*args, **kwargs):
            handler = ctx.route.await_args.args[1]
            req = SimpleNamespace(method="GET", resource_type="document", url=url)
            await handler(SimpleNamespace(request=req, fulfill=AsyncMock()))

        async def send(method, args=None):
            if method != "Runtime.evaluate":
                return {}
            expr = args["expression"]
            if expr == "statusForDesktop()":
                n = mouse.click.await_count
                value = dict(ready=True, denied=False, privateInput=False, down=n, up=n, clicks=n)
            elif expr.startswith(("desktopTarget(", "desktopText(")):
                value = "VISIBLE"
            elif expr.startswith(("desktopTransition(", "armDesktop(")):
                value = False
            else:
                self.assertTrue(args["awaitPromise"])
                index, post = divmod(next(watches), 2)
                self.assertLessEqual(index, failed_step)
                value = ROWS[index].copy()
                if post:
                    value.update(elapsedMs=0, frames=0)
                if (index, post) == (failed_step, int(after)):
                    if isinstance(failure, Exception):
                        raise failure
                    value = failure
            return {"result": {"value": value}}

        def register(_, callback):
            callback(dict(context=dict(name="maoe-desktop", id=1)))

        async def shot(*args):
            self.shots.append(png(args[-1]))
            return self.shots[-1]

        page = Mock(url=url, goto=load, mouse=mouse, evaluate=AsyncMock(return_value=True))
        ctx.new_page = AsyncMock(return_value=page)
        ctx.new_cdp_session = AsyncMock(return_value=SimpleNamespace(on=register, send=send))
        driver = Mock(new_context=AsyncMock(return_value=ctx))
        utility = Mock()
        utility.resolve().with_name().lstat.return_value = SimpleNamespace(
            st_nlink=1, st_mode=stat.S_IFREG)
        engine = dict(headers=lambda _: {"Content-Security-Policy": ""}, GUARD="")
        clock = SimpleNamespace(time=itertools.count().__next__)

        async def wait_for(awaitable, timeout):
            return await awaitable

        runtime = SimpleNamespace(get_running_loop=lambda: clock, wait_for=wait_for)
        with (patch.object(browser, "Path", return_value=utility),
              patch.object(browser.runpy, "run_path", return_value=engine),
              patch.object(browser, "asyncio", runtime),
              patch.object(browser, "_capture_png", shot)):
            return await browser._observe(
                driver, {browser._ENTRY: ("text/html", b"")}, SIZE, PLAN["steps"],
                evidence=evidence, workshop=True, subdirectory=True,
            )

    async def test_before_and_after_capture_retain_only_preceding_pairs(self):
        for code in ERRORS:
            for post in (False, True):
                with self.subTest(code=code, post=post):
                    report, frames = await self.observe(code, after=post)
                    self.assertFalse(report["ok"])
                    self.assertFalse(report["accepted"])
                    self.assertTrue(report["partial"])
                    self.assertEqual(report["code"], code)
                    self.assertEqual((report["failedStep"], report["failedAction"],
                                      report["failedPhase"]), (3, "click", "CAPTURE"))
                    self.assertEqual([s["action"] for s in report["steps"]], ["wait", "assert"])
                    self.assertEqual((report["actions"], report["assertions"]), (0, 1))
                    self.assertEqual(report["workshopFrames"], ROWS[:3])
                    self.assertEqual(report["frames"], 3)
                    self.assertEqual(len(self.shots), 3+int(post))
                    self.assertEqual(frames, [png(i) for i in range(3)])
                    self.assertEqual(report["sha256"], [hashlib.sha256(p).hexdigest()
                                                       for p in frames])

    async def test_timeout_and_stable_reread_rejection(self):
        report, frames = await self.observe(TimeoutError(), failed_step=1)
        self.assertEqual(report["code"], "WORKSHOP_TIMEOUT")
        self.assertEqual((report["failedStep"], report["steps"], frames), (1, [], [png(0)]))
        report, frames = await self.observe(ROWS[2], after=True)
        self.assertEqual(report["code"], "WORKSHOP_UNSTABLE")
        self.assertEqual(report["workshopFrames"], ROWS[:3])
        self.assertNotIn(png(3), frames)
        report, frames = await self.observe(dict(ROWS[3], accepted=0))
        self.assertEqual(report["code"], "WORKSHOP_ROUTE")
        self.assertEqual(frames, self.shots)

    async def test_initial_monitor_and_unapproved_errors_never_return_a_prefix(self):
        for post in (False, True):
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_TIMEOUT$"):
                await self.observe("WORKSHOP_TIMEOUT", failed_step=0, after=post)
            with self.assertRaisesRegex(ValueError, "^MONITOR$"):
                await self.observe(dict(ROWS[3], raw=33), after=post)
        with self.assertRaisesRegex(ValueError, "^WORKSHOP_LAYOUT$"):
            await self.observe("WORKSHOP_LAYOUT", evidence=False)


if __name__ == "__main__":
    unittest.main()
