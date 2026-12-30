"""Live desktop resize on a synthetic dial, using the shipping pointer and key adapter."""

import asyncio
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_dial_resume_driver as driver  # noqa: E402
import helmet_markup as markup  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_surface as surface  # noqa: E402

SIZES = (((1366, 768), (1280, 720)), ((1920, 1080), (1440, 900)))
OPTIONS = dict(width=390, height=844, entry="mount", down="down", move="move", up="up",
               cancel="cancel", read="read", dispose="dispose", access="method",
               thermal=dict(actual="actual", state="state", idle="idle"),
               nudge=dict(x=305, y=658, degrees=5))

_FACTORY = b"""
(() => {
  let live = false;
  globalThis.MAOEFactory = canvas => {
    if (live) throw Error('DUPLICATE_FACTORY');
    live = true;
    return {ctx:canvas.getContext('2d'), dispose(){live = false}};
  };
})();
"""

# The fixture receives only scene callbacks. No resize handler, synthetic events,
# instrument writes or calls into the observer can advance this state machine.
_CORE = """
(() => {
  const fault = '@FAULT@';
  let mounted = false, completed = false, generation = 0;
  globalThis.MAOEScene = {mount({ctx}, {node, width, height}){
    if (mounted || (++generation > 1 && !completed) || ctx.canvas !== node)
      throw Error('RESTART_ORDER');
    mounted = true;
    let level = 28, phase = 0, held = false, count = 0, angle = 0, swept = 0;
    const first = [37, 46, 57, 68], second = [77, 86, 91, 92];
    function paint(next){
      level = next;
      ctx.fillStyle = '#163555';
      ctx.fillRect(0, 0, width, height);
      ctx.fillStyle = '#eeac56';
      ctx.fillRect(0, height - 8 * level, width, 8 * level);
      ctx.fillStyle = '#447da2';
      ctx.fillRect(36, 44, width - 72, 80);
    }
    paint(28);
    const polar = (x,y) => Math.atan2(y - 658, x - 195) * 180 / Math.PI;
    const rim = (x,y) => Math.abs(Math.hypot(x - 195, y - 658) - 110) < 3;
    const key = () => phase === 1 || phase === 2;
    return {
      down(x,y){
        if (held || phase >= 4 || !rim(x,y)) return false;
        if (key() && (x !== 305 || y !== 658 || fault === 'key-miss')) return false;
        count = 0;
        swept = 0;
        angle = polar(x,y);
        held = true;
        return true;
      },
      move(x,y){
        if (!held || !rim(x,y)) throw Error('DRAG');
        const next = polar(x,y);
        const delta = (next - angle + 540) % 360 - 180;
        angle = next;
        if (key()) {
          const sign = phase === 1 ? 1 : -1;
          if (count++ || Math.abs(delta - 5 * sign) > 1e-6) throw Error('KEY_TURN');
          paint(level + sign);
        } else {
          if (count >= 4 || delta <= 0) throw Error('DRAG_ORDER');
          swept += delta;
          paint((phase === 0 ? first : second)[count++]);
        }
      },
      cancel(){
        if (!held || phase !== 0 || count !== 4 || Math.abs(swept - 200) > 3)
          throw Error('CANCEL_ORDER');
        held = false;
        phase = 1;
        if (fault === 'rollback') paint(28);
      },
      up(){
        // An ordinary release in the first pull would discard the entire turn.
        if (!held || phase === 0) { held = false; paint(28); return; }
        if (key() ? count !== 1 : count !== 4 || Math.abs(swept - 200) > 3)
          throw Error('RELEASE_ORDER');
        held = false;
        phase++;
        if (phase === 4) completed = level === 92;
      },
      read(){return level},
      actual(){return level},
      idle(){return 1},
      state(){return level === 68 || level === 69 ? '舒适' : level === 92 ? '过热' : '稳定'},
      dispose(){mounted = false}
    };
  }};
})();
"""


def package(fault="none"):
    scripts = ["maoe-factory.js", "maoe-core.js", "maoe-surface.js"]
    files = {
        "maoe-factory.js": _FACTORY,
        "maoe-core.js": _CORE.replace("@FAULT@", fault).encode(),
        "maoe-surface.js": surface.script(OPTIONS),
        "index.html": stage.markup(OPTIONS),
        "LICENSE.txt": b"Synthetic canvas fixture. Local test only.",
        "NOTICE.txt": b"Synthetic control and renderer for a desktop resize test.",
    }
    page, _ = markup.adapt(files["index.html"].decode(), set(files), scripts, False, {})
    files["index.html"] = page.encode()
    return files


class Browser(unittest.TestCase):
    def test_cancel_then_keys_second_pull_and_restart(self):
        states = asyncio.run(driver.run(package(), driver.plans()))
        self.assertEqual(len(states), 2)
        for state, (start, end) in zip(states, SIZES, strict=True):
            with self.subTest(start=start):
                self.assertFalse(state.get("code"), (state["stage"], state.get("code")))
                self.assertEqual(state["stage"], "CLOSE")
                self.assertEqual(len(state["samples"]), 10)
                self.assertEqual(len(state["pictures"]), 10)
                driver.check_state(start, state)
                sizes = [struct.unpack_from(">II", data, 16) for data in state["pictures"]]
                self.assertEqual(sizes, [start] * 3 + [end] * 7)
                rows = state["samples"]
                levels = [28, 28, 68, 68, 68, 68, 69, 68, 92, 28]
                for field in ("target", "actual"):
                    self.assertEqual([row[field] for row in rows], levels)
                self.assertTrue(rows[2]["capture"])
                self.assertFalse(rows[3]["capture"])
                events = [r["events"] for r in rows]
                self.assertEqual(events[2], "KDgmmmm")
                self.assertRegex(events[3], r"^KDgmmmm<>(?:lr{0,2})?$")
                self.assertRegex(events[4], r"^KDgmmmm<>lr{0,2}xK$")
                self.assertTrue(events[4].startswith(events[3]))
                self.assertEqual(events[5:], [events[4] + tail for tail in
                                 ("U", "UK", "UKK", "UKKDgmmmmUl", "UKKDgmmmmUlB")])
                self.assertEqual([r["keyHit"] for r in rows[4:]], [0, 0, 1, 2, 2, 0])
                self.assertEqual([r["hit"] for r in rows[4:]], [1, 1, 1, 1, 2, 0])
                self.assertEqual(rows[-1]["round"], 2)

    def test_wrong_probe_position_cannot_stand_in_for_held_move(self):
        from playwright.async_api import Mouse

        probes = [next(driver.points(end)) for _, end in SIZES]
        attempted = []
        move = Mouse.move

        async def off_by_one(mouse, x, y, **kwargs):
            # Use actual mouse events on this fixture, never a forged DOM event.
            if (x, y) in probes:
                attempted.append((x, y))
                x += 1
            return await move(mouse, x, y, **kwargs)

        with patch.object(Mouse, "move", off_by_one):
            states = asyncio.run(driver.run(package(), driver.plans()))
        self.assertEqual(attempted, probes)
        for state, (start, _) in zip(states, SIZES, strict=True):
            driver.check_state(start, state)
            self.assertEqual((state["stage"], state.get("code")), ("HELD", "RESUME_MOVE"))
            self.assertEqual(len(state["samples"]), 4)

    def test_bad_cancel_or_ignored_arrow(self):
        for fault in ("rollback", "key-miss"):
            with self.subTest(fault=fault):
                states = asyncio.run(driver.run(package(fault), driver.plans()))
                self.assertEqual(len(states), 2)
                for state, (start, _) in zip(states, SIZES, strict=True):
                    driver.check_state(start, state)
                    self.assertTrue(state.get("code"), state.get("stage"))
                    if fault == "rollback":
                        self.assertIn(state["stage"], ("RESIZE", "HELD"))
                    else:
                        self.assertEqual(state["stage"], "RIGHT")


if __name__ == "__main__":
    unittest.main()
