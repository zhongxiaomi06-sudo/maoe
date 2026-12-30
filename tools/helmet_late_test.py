"""A second same-address replace at the final desktop check invalidates every frame."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_bootstrap_test as boot  # noqa: E402
import helmet_subdirectory_test as nested  # noqa: E402


class LateReplace(unittest.TestCase):
    observe = nested.Subdirectory.observe

    def check_boundary(self, plan, *, after_main, expected_frames, code):
        from playwright.async_api import Page

        evaluate = Page.evaluate
        screenshot = Page.screenshot
        captured = 0
        denial = []

        async def count(page, *args, **kwargs):
            nonlocal captured
            data = await screenshot(page, *args, **kwargs)
            captured += 1
            return data

        async def race(page, expression, *args, **kwargs):
            # Initial bootstrap verification happens before any screen capture.
            if not captured or denial or "__maoeBootObserved" not in expression:
                return await evaluate(page, expression, *args, **kwargs)
            if after_main:
                # Keep the actual clean main-world response. The isolated world
                # must independently catch a refusal that occurs after this read.
                response = await evaluate(page, expression, *args, **kwargs)
            denied = await evaluate(page, """()=>{
                const clean = window.__maoeBootObserved === true && window.__maoeDenied === false;
                try { history.replaceState(null,'') } catch {}
                return clean && window.__maoeDenied === true
            }""")
            denial.append((captured, denied))
            if after_main:
                return response
            return await evaluate(page, expression, *args, **kwargs)

        with patch.object(Page, "screenshot", count), patch.object(Page, "evaluate", race):
            result = self.observe([plan], boot.ENTRY)
        self.assertEqual(denial, [(expected_frames, True)])
        self.assertEqual(captured, expected_frames)
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["accepted"])
        self.assertEqual(result["views"], [dict(ok=False, code=code)])
        self.assertFalse(list(self.folder.glob("*.png")))

    def test_after_input_before_final_main_read(self):
        self.check_boundary(boot.plans()[0], after_main=False, expected_frames=3,
                            code="POLICY_REPLACE_INPUT_SAME")

    def test_after_input_between_final_world_reads_discards_even_a_partial_prefix(self):
        plan = boot.plans()[0]
        # A failing text assertion alone normally retains the first two frames.
        plan["steps"][1]["textSha256"] = "0" * 64
        self.check_boundary(plan, after_main=True, expected_frames=2,
                            code="POLICY_REPLACE_INPUT_SAME")

    def test_second_replace_without_input_is_distinct(self):
        self.check_boundary(dict(boot.plans()[0], steps=[]), after_main=True, expected_frames=1,
                            code="POLICY_REPLACE_NEXT_SAME")


if __name__ == "__main__":
    unittest.main()
