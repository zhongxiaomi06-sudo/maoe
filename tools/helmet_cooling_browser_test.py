"""Run sealed cooling with the real browser clock, without any game inputs."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_panel_test as panel  # noqa: E402


class Cool(unittest.TestCase):
    handoff = panel.Panel.handoff

    def test_desktop(self):
        panel.setup(self)
        file = self.modules / "scene.ts"
        source = file.read_bytes().replace(b"let score=0", b"let stamp=0,score=0").replace(
            b"score=advance(score,generation)", b"stamp=performance.now();score=1").replace(
            b"return score===1?69:28", b"return score?(performance.now()-stamp>10000?67:69):28"
        ).replace(b"return score?6:0", b"return score?(performance.now()-stamp)/1000:0")
        file.write_bytes(source)
        self.req["modules"]["plane"]["sceneSha256"] = h.sha(source)
        for p in self.req["plans"]:
            drag = p["steps"][2]
            actions = [
                dict(action="down", x=drag["x"], y=drag["y"]),
                dict(action="move", x=drag["toX"], y=drag["toY"]),
                dict(action="up", settleReadout=True, thermalTarget=69,
                     stateSha256=h.sha("舒适".encode())),
            ]
            p["steps"] = [panel.base.reading(28), *actions, dict(action="cool"),
                          *actions, panel.base.reading(69)]
        pre = self.handoff()
        result = self.handoff(confirm=pre["seal"])
        for v in result["views"]:
            self.assertTrue(v["ok"], (v.get("code"), v.get("failedStep")))
            self.assertEqual((v["actions"], v["assertions"], v["frames"]), (6, 2, 10))
            self.assertTrue(v["steps"][4]["coolingWait"]["cooled"])
            self.assertEqual(v["surfaceFrames"][-1]["hits"], 2)
        self.assertTrue(h.audit(self.store, "fixture", pre["seal"])["verified"])


if __name__ == "__main__":
    unittest.main()
