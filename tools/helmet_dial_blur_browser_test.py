"""Real Chrome page switches on a synthetic scene and the unchanged input adapter."""

import asyncio
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_dial_blur_driver as driver  # noqa: E402
from helmet_dial_resume_browser_test import package  # noqa: E402


class Browser(unittest.TestCase):
    def test_release_on_blank_page_then_keys_second_pull_and_restart(self):
        states = asyncio.run(driver.run(package(), driver.plans()))
        for size, state in zip(driver.SIZES, states, strict=True):
            with self.subTest(size=size):
                self.assertFalse(state.get("code"), (state["stage"], state.get("code")))
                driver.check_state(size, state)
                self.assertEqual(state["stage"], "CLOSE")
                sizes = [struct.unpack_from(">II", frame, 16) for frame in state["pictures"]]
                self.assertEqual(sizes, [size] * 10)
                rows = state["samples"]
                levels = [28, 28, 68, 68, 68, 68, 69, 68, 92, 28]
                for field in ("target", "actual"):
                    self.assertEqual([row[field] for row in rows], levels)
                self.assertEqual([r["capture"] for r in rows], [False, False, True] + [False]*7)
                self.assertEqual([r["window"] for r in rows], [True]*3 + [False]*2 + [True]*5)
                self.assertEqual([r["peer"] for r in rows], [""]*3 + ["F", "FPM"] + ["FPMb"]*5)
                self.assertEqual([r["keyHit"] for r in rows], [0]*6 + [1, 2, 2, 0])
                self.assertEqual([r["hit"] for r in rows], [0, 0] + [1]*6 + [2, 0])
                endpoint = tuple(driver.points(size))[-1]
                self.assertEqual(rows[4]["point"], [rows[2]["pointer"], *endpoint])
                self.assertEqual(rows[-1]["round"], 2)
                self.assertRegex(rows[-1]["events"], r"^KDgmmmmB(?:lFKK|FlKK|FKlK|FKKl)DgmmmmUlR$")

    def test_mismatched_release_is_not_recovery(self):
        from playwright.async_api import CDPSession

        send = CDPSession.send
        attempted = []

        async def offset(session, method, params=None):
            if method == "Input.dispatchMouseEvent" and params["type"] == "mouseReleased":
                attempted.append((params["x"], params["y"]))
                params = dict(params, x=params["x"] + 1)
            return await send(session, method, params)

        with patch.object(CDPSession, "send", offset):
            states = asyncio.run(driver.run(package(), driver.plans()))
        self.assertEqual(attempted, [tuple(driver.points(size))[-1] for size in driver.SIZES])
        for state in states:
            self.assertEqual((state["stage"], state["code"]), ("AWAY_UP", "BLUR_RELEASE"))
            self.assertEqual(len(state["samples"]), 4)

    def test_one_frame_rollback_after_return_is_not_stable(self):
        # Only the synthetic read callback changes. The adapter, real input and
        # passive monitors cannot distinguish this fixture except by its output.
        files = package()
        files["maoe-core.js"] = files["maoe-core.js"].replace(
            b"let level = 28", b"let tripped = false, level = 28"
        ).replace(b"read(){return level}", b"""
          read(){
            if(phase === 1 && document.hasFocus() && !tripped){tripped=true;return 28}
            return level;
          }""")
        for state in asyncio.run(driver.run(files, driver.plans())):
            self.assertEqual((state["stage"], state.get("code")), ("RETURN", "BLUR_DRIFT"))

    def test_blur_rollback_or_swallowed_key(self):
        for fault, stage in (("rollback", "BLUR"), ("key-miss", "RIGHT")):
            with self.subTest(fault=fault):
                states = asyncio.run(driver.run(package(fault), driver.plans()))
                for size, state in zip(driver.SIZES, states, strict=True):
                    driver.check_state(size, state)
                    self.assertTrue(state.get("code"))
                    self.assertEqual(state["stage"], stage)


if __name__ == "__main__":
    unittest.main()
