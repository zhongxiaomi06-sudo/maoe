"""Real desktop inputs, terminal events and transitions with a disposable two-jump fixture."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_illustrated_test as base  # noqa: E402

# A long jump reaches the goal. Short jumps land once, then hit the obstacle.
# x belongs to this fresh state, so neither a timer nor another round can win.
CORE = base.sim.CORE.replace(
    b"s.ground=0;",
    b"""if(s.vy===-2){s.status="won";return ["goal"]}
    if(s.x>0){s.status="failed";return ["hurt"]}
    s.x=40;
    s.ground=0;""",
)
RENDER = base.RENDER.replace(
    'state.status!=="playing"', '!["playing","failed","won"].includes(state.status)'
)


def plan(width, height):
    def seen(name, value):
        return dict(action="assert", selector="#"+name, textSha256=base.h.sha(str(value).encode()))

    def hidden_next():
        return dict(action="assert", selector="#next", visible=False)

    steps = [
        dict(action="wait", selector="#ready"), seen("round", 1),
        dict(action="key", key="Space", ms=60), dict(action="wait", selector="#landed"),
        seen("jump", 1), seen("returned", 1), seen("cleared", 0),
        dict(action="key", key="Space", ms=60), dict(action="wait", selector=".missed"),
        seen("short", 2), seen("jump", 2), seen("returned", 1),
        seen("phase", "碰到障碍"), seen("cleared", 0), hidden_next(),
        dict(action="click", selector="#restart"), seen("level", 1), seen("round", 2),
        seen("short", 0), seen("long", 0), seen("jump", 0), seen("returned", 0),
        dict(action="drag", x=width//2, y=height//2, toX=width//2+1, toY=height//2, ms=400),
        dict(action="wait", selector=".reached"),
        seen("long", 1), seen("phase", "到达终点"), seen("cleared", 1),
        dict(action="click", selector="#next"), seen("level", 2), seen("round", 3),
        hidden_next(), seen("cleared", 1),
    ]
    return dict(width=width, height=height, steps=steps, subdirectory=True)


class Finish(base.Setup):
    def setUp(self):
        with patch.object(base.sim, "CORE", CORE), patch.object(base, "RENDER", RENDER):
            super().setUp()
        self.req["plans"] = [plan(p["width"], p["height"]) for p in self.req["plans"]]

    def test_hit_restart_win_next(self):
        preview = self.send()
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        self.assertEqual(self.calls, 0)
        seal = preview["seal"]
        report = self.send(confirm=seal)
        self.assertEqual(report["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in report["views"]
        ])
        self.assertEqual([v["frames"] for v in report["views"]], [33, 33])
        self.assertFalse(report["accepted"])
        self.assertEqual(self.send(audit=seal), dict(report, readOnly=True))
        self.assertEqual(self.calls, 1)
        self.assertFalse((self.store/"helmet/illustrations"/seal/"game.zip").exists())


if __name__ == "__main__":
    unittest.main()
