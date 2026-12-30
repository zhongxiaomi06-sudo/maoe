"""Bundled workshop. Use only a local synthetic two-colour canvas and synthetic actions."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_touch_test as touch  # noqa: E402
import helmet_workshop_page as page  # noqa: E402
import helmet_workshop_test as example  # noqa: E402

SCENE = b"""
import {createViewer} from "@sample/renderer";
export function mount(env, {node}, state, guide, hooks){
  const viewer=createViewer(node,{api:env});
  const ctx=node.getContext("2d");
  function refresh(s){
    state=s;
    ctx.fillStyle=s.place==="atrium"?"#eae8d6":"#D6E2BA";
    ctx.fillRect(0,0,node.width,node.height);
    ctx.fillStyle="#a48a65";
    ctx.fillRect(440,140,400,400);
  }
  refresh(state);
  hooks.ready();
  return {refresh,choose(id){},playCut(id){},dispose(){viewer.dispose()},
    forward(type,ev){
      if(type==="touchend")hooks.pick(state.place==="atrium"?"portal":"archway");
    }};
}
"""


def guide(room, changed=False):
    step = dict(action="assert", selector="#guide", textSha256=h.sha(("Visit " + room).encode()))
    if changed:
        step["textTransition"] = True
    return step


class WorkshopPage(unittest.TestCase):
    handoff = touch.Touch.handoff

    def setUp(self):
        touch.Touch.fixture(self, SCENE)
        (self.modules / "core.ts").write_bytes(example.CORE)
        notice = b"Second synthetic license for testing paired declaration loading only."
        h.save(self.entry / "NOTICE.txt", notice)
        self.req["factory"]["notices"]["NOTICE.txt"] = h.sha(notice)
        del self.req["touch"]
        self.req["workshop"] = example.fixture()
        for p in self.req["plans"]:
            p["subdirectory"] = True
            click = dict(action="click", x=p["width"] // 2, y=p["height"] // 2)
            p["steps"] = [
                dict(action="wait", selector="#guide"), guide("atrium"),
                click, guide("loft", True), click.copy(), guide("garden", True),
                dict(action="click", selector="#restart"), guide("atrium", True),
                click.copy(), guide("loft", True),
            ]

    def test_only_complete_fixed_local_protocol(self):
        self.assertNotIn(b"<script", page.HTML)
        self.assertIn(b"footer{top:1.28rem", page.HTML)
        self.assertNotRegex(page.HTML, rb"(?i)\b(?:src|href)=|@import|https?:")
        for key in ("restart", "result", "again", "guide", "feedback", "surface", "viewport"):
            self.assertEqual(page.HTML.count(f'id="{key}"'.encode()), 1)
        h.validate(self.req)
        for extra in (dict(touch=touch.TOUCH), dict(orders=[]), dict(surface={}),
                      dict(workshop=touch.TOUCH), dict(hooks={}),
                      dict(plans=self.req["plans"][:1])):
            with self.assertRaises(ValueError):
                h.validate(dict(self.req, **extra))
        for keys in [("workshop", "transition", "pour"), ("modules", "bindFactory"),
                     ("factory", "notices", "NOTICE.txt")]:
            bad = copy.deepcopy(self.req)
            node = bad
            for k in keys[:-1]:
                node = node[k]
            del node[keys[-1]]
            with self.assertRaises(ValueError):
                h.validate(bad)

    def test_open_play_from_relocated_package_and_regenerate_template(self):
        pre = self.handoff()
        self.assertEqual(pre["scope"], "workshop")
        self.assertFalse(pre["executed"])
        self.assertEqual(pre["files"], 6)
        result = self.handoff(confirm=pre["seal"])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertFalse(result["accepted"])
        self.assertEqual([v["textTransitions"] for v in result["views"]], [4, 4])
        self.assertEqual([v["actions"] for v in result["views"]], [4, 4])
        audit = h.audit(self.store, "fixture", pre["seal"], current_release="d"*40)
        self.assertTrue(audit["verified"])
        self.assertEqual(result["views"], audit["views"])
        with patch.object(page, "HTML", page.HTML.replace(b"Cookie", b"Shift")):
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.audit(self.store, "fixture", pre["seal"], current_release="d"*40)
            old = h.audit(self.store, "fixture", pre["seal"], current_release="e"*40)
            self.assertTrue(old["verified"])


if __name__ == "__main__":
    unittest.main()
