"""Relocated synthetic workshop including real mouse events and three real timers."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_workshop_page_test as base  # noqa: E402
import helmet_workshop_route_test as route  # noqa: E402

# A coordinate map for the synthetic scene fixture, never a game input generator.
ROOM = base.SCENE.replace(
    b'  return {refresh,',
    b"""  const actions=[
      'portal','archway','pluck','pear','pear:tray','exitgate','pear','pear:sink',
      'pear','pear:cuttingboard','paringknife','pear','pear:cookpot','cookpot',
      'cookpot:fryer','cookpot','cookpot:coolrack','portal','passage','fetchcarton',
      'carton','carton:tray','exitgate','carton','carton:coolrack','cookpot',
      'cookpot:carton'
    ];
    let start;
    return {refresh,""",
).replace(
    b'if(type==="touchend")hooks.pick(state.place==="atrium"?"portal":"archway");',
    b"""if(type==="touchstart")start=ev.changedTouches[0].clientX;
      if(type==="touchend"){
        const moved=ev.changedTouches[0].clientX-start;
        const id=(start-Math.floor(innerWidth/3))/5+(moved>12?1:0);
        const parts=actions[id-1]?.split(":");
        if(parts?.length===2)hooks.drop(parts[0],parts[1]);
        if(parts?.length===1)hooks.pick(parts[0]);
      }""",
)


class Proof(unittest.TestCase):
    handoff = base.WorkshopPage.handoff

    def setUp(self):
        base.WorkshopPage.setUp(self)
        (self.modules / "scene.ts").write_bytes(ROOM)
        self.req.update(workshopProof=True, plans=[route.plan(), route.plan(1920, 1080)])
        for p in self.req["plans"]:
            for step in (p["steps"][1], p["steps"][-1]):
                step["textSha256"] = h.sha(b"Visit atrium")

    def test_manifest_and_strict_plan(self):
        a = self.handoff()
        del self.req["workshopProof"]
        b = self.handoff()
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertNotEqual(a["seal"], b["seal"])
        for bad in (1, "true", None, False):
            with self.assertRaises(ValueError):
                h.validate(dict(self.req, workshopProof=bad))
        self.req["workshopProof"] = True
        self.req["plans"][0]["steps"].pop(4)
        with self.assertRaises(ValueError):
            h.validate(self.req)

    def test_both_displays_and_award_replay(self):
        preview = self.handoff()
        data = self.handoff(confirm=preview["seal"])
        self.assertEqual(data["status"], "observed",
                         [(v.get("code"), v.get("failedStep")) for v in data["views"]])
        for p, v in zip(self.req["plans"], data["views"], strict=True):
            self.assertEqual((v["frames"], v["actions"], v["assertions"]), (34, 28, 4))
            observed = v["workshopFrames"]
            self.assertEqual(len(observed), 34)
            self.assertEqual(observed[-4]["drops"], 9)
            self.assertTrue(observed[-4]["done"])
            self.assertEqual(observed[-1]["round"], 2)
            self.assertEqual(observed[-1]["accepted"], 0)
            for i, key in ((3, "frames"), (-4, "done"), (-1, "round"), (12, "accepted")):
                changed = copy.deepcopy(v)
                changed["workshopFrames"][i][key] = 0
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(changed, p, workshop=True)
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(v, p)
        audit = h.audit(self.store, "fixture", preview["seal"], current_release="d"*40)
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])

    def test_a_missed_click_stops_the_proof(self):
        for p in self.req["plans"]:
            p["steps"][2]["x"] = 10
        preview = self.handoff()
        data = self.handoff(confirm=preview["seal"])
        self.assertEqual(data["status"], "blocked")
        for v in data["views"]:
            self.assertEqual((v.get("code"), v.get("failedStep")), ("WORKSHOP_ROUTE", 3))
            self.assertEqual(len(v["workshopFrames"]), 3)
            self.assertEqual(v["frames"], 3)


if __name__ == "__main__":
    unittest.main()
