"""Synthetic-only tests for the local trace. No browser or project inputs."""

import copy
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet as h  # noqa: E402
import helmet_jump_test as jump  # noqa: E402
import helmet_physics_inputs as physics  # noqa: E402
import helmet_physics_inputs_test as pins  # noqa: E402
import helmet_runner_test as runner  # noqa: E402
import helmet_track as track  # noqa: E402


def request(spec, plan):
    cfg = {k: spec[k] for k in ("sha256", "expected")}
    cfg.update(plan=plan, holdMs=200)
    return dict(source=spec["source"], modules=spec["modules"], runner=cfg, plans=[
        dict(width=w, height=h, subdirectory=True, steps=[
            dict(action="assert", selector="#land"),
            dict(action="key", key="Space", ms=140),
            dict(action="click", selector="#restart"),
        ]) for w, h in ((1366, 768), (1920, 1080))
    ])


# A tiny event/document adapter around the existing runner's synthetic clock.
DOM = r"""
const originalListen=Target.prototype.addEventListener;
Target.prototype.addEventListener=function(name,fn,opts){
  originalListen.call(this,name,fn,opts||{signal:{aborted:false}});
};
const ids=__IDS__,els={surface};
for(const id of ids){
  if(id!=="surface")els[id]=new Target();
  els[id].setAttribute=(name,value)=>{els[id][name]=value};
}
const text=id=>els[id].textContent;
document.getElementById=id=>els[id];
let focuses=0,lines=[],arcs=[];
surface.focus=opts=>{assert(opts.preventScroll);focuses++};
surface.clientWidth=800;surface.clientHeight=500;
surface.getContext=name=>{
  assert.equal(name,"2d");
  return {
    setTransform(){},clearRect(){lines=[];arcs=[]},
    beginPath(){},stroke(){},fill(){},
    lineTo(x,y){lines.push([x,y])},arc(x,y){arcs.push([x,y])}
  };
};
"""


class Track(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Path(folder.name).resolve()

    def sample(self):
        spec = pins._inputs(self.store, b"export function unused(){}", [])
        return request(spec, runner.PLAN)

    def test_projection_validation_and_deterministic_assets(self):
        req = self.sample()
        before = copy.deepcopy(req)
        track.validate(req)
        self.assertEqual(set(track.spec(req)), {"source", "modules", "sha256", "expected", "plan"})
        page, script = track.assets(req)
        self.assertEqual(req, before)
        self.assertEqual((page, script), track.assets(dict(req, confirm="a" * 64)))
        self.assertIn(b"200 ms", page)
        self.assertNotRegex(page, rb"<(?:script|img|iframe)|https?://")
        self.assertNotRegex(script, rb"https?://|\b(?:fetch|import|eval|Image|localStorage)\b")
        self.assertIn("非游戏成品", page.decode())
        ids = re.findall(r' id="([^"]+)"', page.decode())
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({"jump", "land", "phase", "restart", "short", "long", "surface"}
                        <= set(ids))
        for bad in (
            dict(req, orders=[]), dict(req, confirm=True), dict(req, plans=[]),
            dict(req, plans=[req["plans"][0]] * 2),
            dict(req, plans=[dict(p, subdirectory=False) for p in req["plans"]]),
            dict(req, plans=[dict(p, steps=[]) for p in req["plans"]]),
            dict(req, plans=[dict(p, steps=[dict(action="key", key="ArrowUp")])
                             for p in req["plans"]]),
            dict(req, plans=[dict(p, steps=[dict(action="key", key="Tab", focus="#surface")])
                             for p in req["plans"]]),
            dict(req, modules=req["modules"] | {"aliases": {"one": "other"}}),
            dict(req, runner={}),
            *(dict(req, runner=req["runner"] | change) for change in (
                dict(holdMs=True), dict(holdMs=0), dict(sha256={}), dict(expected="x"),
                dict(extra=True), dict(plan=runner.PLAN | {"rejump": True}),
            )),
        ):
            with self.assertRaises(ValueError):
                track.assets(bad)

    def test_pinned_graph_and_local_three_file_archive(self):
        spec = pins.fixture(self.store, jump.CORE)
        req = request(spec, jump.plan())
        page, script = track.assets(req)
        core = physics.compile_pinned(self.store, track.spec(req))
        files = {"maoe-core.js": core, "maoe-track.js": script}
        html, hook = h.markup.adapt(page.decode(), track.ARCHIVE, list(files), False, {})
        self.assertIsNone(hook)
        self.assertLess(html.index("maoe-core.js"), html.index("maoe-track.js"))
        files["index.html"] = html.encode()
        with zipfile.ZipFile(io.BytesIO(h.archive.package(files))) as archive:
            self.assertEqual(set(archive.namelist()), track.ARCHIVE)
            self.assertNotIn(pins.PNG, b"".join(archive.read(k) for k in archive.namelist()))
        media = self.store / "helmet/incoming/images/bound/image-15.png"
        media.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "DATA_HASH"):
            physics.compile_pinned(self.store, track.spec(req))

    def test_input_frames_are_not_event_frames_and_restarts_reset(self):
        page, script = track.assets(self.sample())
        dom = DOM.replace("__IDS__", json.dumps(re.findall(r' id="([^"]+)"', page.decode())))
        checks = r"""
          assert.equal(text("phase"),"PLAYING");
          assert.equal(text("round"),"1");assert.equal(text("level"),"1");
          assert.equal(text("land"),"0");assert.equal(text("jump"),"0");
          // The engine can ignore a valid command or return repeated contact tags.
          fault=()=>["wall","wall","land","land"];
          mouse("down");mouse("up");at(10);
          assert.equal(text("short"),"1");assert.equal(text("input"),"SHORT");
          assert.equal(text("wall"),"1");assert.equal(text("jump"),"0");
          assert.equal(text("land"),"1");assert.deepEqual(lines,[[400,250]]);
          assert.equal(text("initialLand"),"1");assert.equal(text("returned"),"0");
          assert.equal(els.landed.hidden,true);
          fault=null;
          key("down");key("up");at(19);
          assert.equal(text("short"),"2");assert.equal(text("jump"),"1");
          assert.equal(text("land"),"1");assert.equal(text("event"),"JUMP");
          assert.equal(els.landed.hidden,true);
          at(27);at(28);
          assert.equal(text("land"),"2");assert.equal(text("event"),"LAND");
          assert.equal(text("initialLand"),"1");assert.equal(text("returned"),"1");
          assert.equal(els.landed.hidden,false);
          assert.deepEqual(lines,[[400,425],[400,75],[400,425]]);
          assert.deepEqual(arcs.at(-1),[400,425]);
          fault=()=>["land"];at(38);
          assert.equal(text("land"),"3");assert.equal(text("returned"),"1");
          assert.equal(text("initialLand"),"1");
          for(const [tag,phase,counter] of [
            ["ouch","failed","hurt"],["fall","failed","fall"],["goal","won","goal"]
          ]){
            fault=s=>{s.status=phase;return [tag]};
            at(clock+12);
            assert.equal(text("phase"),phase.toUpperCase());
            assert.equal(text(counter),"1");
            const round=text("round");
            els.restart.fire("click",{isTrusted:false});assert.equal(text("round"),round);
            els.restart.fire("click");
            assert.equal(text("round"),String(Number(round)+1));
            assert.equal(text("phase"),"PLAYING");
            assert.equal(text("returned"),"0");assert.equal(text("initialLand"),"0");
            assert.equal(els.landed.hidden,true);
            for(const name of [counter,"short","jump","land","wall"])assert.equal(text(name),"0");
            assert.equal(text("event"),"—");assert.equal(text("input"),"—");
          }
          assert.equal(focuses,3);fault=null;
          for(let i=8;i>0;i--){
            els["level"+i].fire("click");
            assert.equal(text("level"),String(i));
            assert.equal(els["level"+i]["aria-pressed"],"true");
          }
          assert.equal(focuses,11);
          key("down");clock+=199;key("up",{code:"Space",target:{}});
          at(clock+20);
          assert.equal(text("short"),"0");assert.equal(text("jump"),"0");
          key("down");clock+=200;key("up");at(clock+20);
          assert.equal(text("long"),"1");assert.equal(text("input"),"LONG");
          assert.equal(text("jump"),"1");assert.equal(text("land"),"1");
        """
        program = (runner.NODES + dom).encode() + script + checks.encode()
        subprocess.run([runner.NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
                       cwd=TOOLS.parent, input=program, timeout=8, check=True,
                       env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})


if __name__ == "__main__":
    unittest.main()
