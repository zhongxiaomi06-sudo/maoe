"""Offline evidence for guarded native button navigation on a synthetic page."""

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402

FIRST = '[data-pos="1"]'
LAST = "#again"
BUTTONS = b"""<!doctype html><button data-pos="1">A</button>
<button disabled>Skip</button><button id="again">B</button>"""
PAGE = BUTTONS + b"""<b id="count">0</b><script>
document.addEventListener("click", event=>{
    if(event.isTrusted)document.querySelector("#count").textContent+=event.target.textContent;
});
</script>"""


def key(name, focus=FIRST):
    return dict(action="key", key=name, focus=focus)


def plan(steps, size=(1366, 768)):
    return dict(width=size[0], height=size[1], subdirectory=True, steps=steps)


class Focus(unittest.TestCase):
    def test_guarded_route_is_explicit_and_starts_with_tab(self):
        tab, enter = key("Tab"), key("Enter")
        old = dict(action="key", key="Tab")
        h.browser.validate_plan(plan([old, dict(action="click", selector=LAST)]))
        h.browser.validate_plan(plan([tab, enter, key("Tab", LAST), key("Space", LAST)]))
        for steps in (
            [enter], [enter, tab], [tab, key("Enter", LAST)], [tab, key("ArrowDown")],
            [dict(tab, ms=50)], [tab, old], [old, tab],
            [tab, dict(action="click", selector=LAST)],
            [dict(action="keydown", key="Space"), dict(action="keyup", key="Space"), tab],
            [tab, dict(action="wait", selector=LAST, focus=LAST)],
        ):
            with self.subTest(steps=steps), self.assertRaisesRegex(ValueError, "^INPUT$"):
                h.browser.validate_plan(plan(steps))
        for target in (None, 1, [], "button", ".item", "#x,#y", "#x:hover", "#x button",
                       "[data-pos=1]", "[data-pos=-1]", "[data-private=x]",
                       '[data-private="1"]', "[data-pos]", "[data-pos*=x]", '[data-pos="1"] div',
                       "#" + "a" * 96):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "^INPUT$"):
                h.browser.validate_plan(plan([key("Tab", target)]))

    def test_disabled_button_skipped_and_native_clicks_bound_to_receipt(self):
        steps = [
            dict(action="wait", selector=FIRST), key("Tab"), key("Space"),
            dict(action="assert", selector="#count", textTransition=True, textSha256=h.sha(b"0A")),
            key("Tab", LAST), key("Enter", LAST),
            dict(action="assert", selector="#count", textTransition=True, textSha256=h.sha(b"0AB")),
        ]
        for size in ((1366, 768), (1920, 1080)):
            route = plan(steps, size)
            view, frames = h.browser.observe_desktop({"index.html": PAGE}, route, evidence=True)
            self.assertTrue(view["ok"], view.get("code"))
            self.assertEqual((view["actions"], view["textTransitions"], len(frames)), (4, 2, 8))
            self.assertNotRegex(json.dumps(view), "data-pos|again|#count|Enter|Space|Tab")
            h.check_view(view, route)
            rows = view["steps"]
            for i in (1, 2, 4, 5):
                self.assertIs(rows[i]["focusMatched"], True)
                if i in (2, 5):
                    self.assertIs(rows[i]["activated"], True)
                else:
                    self.assertNotIn("activated", rows[i])
            for i, field in ((1, "focusMatched"), (2, "activated"), (5, "focusMatched")):
                for value in (None, False, 1):
                    fake = [row.copy() for row in rows]
                    if value is None:
                        del fake[i][field]
                    else:
                        fake[i][field] = value
                    with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                        h.check_view(dict(view, steps=fake), route)
            fake = [row.copy() for row in rows]
            fake[1]["activated"] = True
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.check_view(dict(view, steps=fake), route)
            amended = [dict(s, focus="#other") if s.get("focus") == LAST else s for s in steps]
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.check_view(view, plan(amended, size))

    def test_wrong_focus_or_synthetic_activation_stops_at_first_failed_step(self):
        # Any accidental activation here fails as SCRIPT, even if the observer later notices.
        trap = b"<script>document.onclick=()=>{throw Error('unexpected click')}</script>"
        fake = b"""<script>document.onkeydown=e=>{
            if(e.code==='Enter'){e.preventDefault();e.target.click()}
        }</script>"""
        redirect = b"""<script>document.onkeydown=e=>{
            if(e.code==='Space')document.querySelector('#again').focus()
        }</script>"""
        cases = (
            (BUTTONS + trap, LAST, "Enter", 1),
            (BUTTONS + b'<button data-pos="1">Other</button>' + trap, FIRST, "Enter", 1),
            (b'<span tabindex="0" role="button" id="again">B</span>' + trap, LAST, "Enter", 1),
            (BUTTONS + fake, FIRST, "Enter", 2),
            (BUTTONS + redirect + trap, FIRST, "Space", 2),
        )

        async def run():
            async with h.browser._browser() as browser:
                for html, target, name, failed in cases:
                    route = plan([key("Tab", target), key(name, target)])
                    view, images = await h.browser._observe(
                        browser, h.browser._resources({"index.html": html}),
                        *h.browser._validate(route), subdirectory=True, evidence=True,
                    )
                    self.assertIs(view["ok"], False)
                    self.assertEqual((view["code"], view["failedPhase"]), ("FOCUS", "CHECK"))
                    self.assertEqual((view["failedStep"], len(images)), (failed, failed))
                    self.assertEqual(view["actions"], failed - 1)
                    h.check_view(view, route)
                    with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                        h.check_view(dict(view, code="ASSERTION"), route)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
