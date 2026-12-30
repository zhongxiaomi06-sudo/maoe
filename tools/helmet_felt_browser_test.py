"""Free-play chapters under genuine desktop clicks with a synthetic scene."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_felt_test as sample  # noqa: E402
import helmet_workshop_proof_test as base  # noqa: E402

ROOM = base.ROOM.replace(b"const actions=[", b"""const actions=state.chapter==="wrap"?[
  "portal","shopdoor","fetchwool","wool","wool:tray","studiodoor","drawing",
  "wool","wool:pad",...Array(8).fill("needle"),"scarf","scarf:tray","exitgate",
  "scarf","scarf:model"
]:[""")


class Both(unittest.TestCase):
    handoff = base.Proof.handoff

    def setUp(self):
        base.Proof.setUp(self)
        (self.modules / "core.ts").write_bytes(sample.CORE)
        (self.modules / "scene.ts").write_bytes(ROOM)
        self.req["workshop"] = sample.fixture()
        plans = self.req["plans"] = [
            base.route.second_plan(), base.route.second_plan(1920, 1080),
        ]
        for p in plans:
            for step in (p["steps"][1], p["steps"][32], p["steps"][-1]):
                step["textSha256"] = h.sha(b"Visit atrium")

    def test_no_shortcut(self):
        a = self.handoff()
        self.assertEqual(a["files"], 6)
        del self.req["workshop"]["felt"]
        with self.assertRaises(ValueError):
            self.handoff()

    def test_second_complete(self):
        pre = self.handoff()
        result = self.handoff(confirm=pre["seal"])
        for view in result["views"]:
            self.assertTrue(view["ok"], (view.get("code"), view.get("failedStep"),
                                         len(view.get("workshopFrames", []))))
            rows = view["workshopFrames"]
            self.assertEqual((len(rows), rows[-1]["round"]), (61, 3))
            self.assertEqual(sum(row["confirming"] for row in rows), 1)
            self.assertEqual([row["stitches"] for row in rows[-4:]], [8, 0, 0, 0])
            self.assertEqual([rows[i]["craft"] for i in (36, 38, 43, 51, 53, 56, 58)],
                             [1, 2, 3, 4, 5, 6, 0])
            self.assertEqual((rows[-4]["drops"], rows[-4]["picks"]), (4, 18))
        audit = h.audit(self.store, "fixture", pre["seal"], current_release="d"*40)
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])


if __name__ == "__main__":
    unittest.main()
