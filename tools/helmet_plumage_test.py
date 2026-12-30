"""All ornament materials are local to one mount. No original scene is required."""

import copy
import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet as h  # noqa: E402
import helmet_plumage as plumage  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_surface as surface  # noqa: E402
from helmet_thermal_test import request  # noqa: E402

NODE = TOOLS.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"


class Plumage(unittest.TestCase):
    def test_binding_and_legacy_bytes(self):
        req = request()
        old = surface.script(req["surface"])
        self.assertEqual(stage.surface_script(req), old)
        pins = dict(fogSha256="a"*64, loopSha256="b"*64, retainSha256="c"*64)
        req["modules"]["plane"]["decor"] = pins
        self.assertEqual(h.validate(req)["decor"], pins)
        self.assertEqual(stage.surface_script(req), plumage.SCRIPT + old)
        for value in (None, {}, True, dict(pins, tag="x"), dict(pins, loopSha256="b"),
                      dict(pins, fogSha256="b"*64),
                      dict(pins, fogSha256=req["modules"]["plane"]["returnSha256"])):
            bad = copy.deepcopy(req)
            bad["modules"]["plane"]["decor"] = value
            with self.assertRaises(ValueError):
                h.validate(bad)
        del req["surface"]["thermal"]
        with self.assertRaises(ValueError):
            h.validate(req)

    def test_independent_resources_no_raycast_or_time_source(self):
        self.assertNotRegex(plumage.SCRIPT,
                            rb"(?i)random|requestAnimationFrame|Date|setTimeout|fetch")
        program = plumage.SCRIPT + rb"""
const assert=require("node:assert/strict");
const N={
  SphereGeometry:class {}, MeshStandardMaterial:class {},
  Mesh:class {
    constructor(geometry,material){
      this.geometry=geometry;this.material=material;
      this.position={set:(...v)=>this.xyz=v};
      this.scale={set:(...v)=>this.dim=v};
      this.rotation={z:0}
    }
  }
};
const resources=new Set();
for(let round=0;round<2;round++){
  const owned=new Set(), retain=v=>{
    assert(!resources.has(v));
    resources.add(v);owned.add(v);return v;
  };
  for(let body=0;body<3;body++){
    const parts=[];
    globalThis.MAOEPlumage(N,{add:m=>parts.push(m)},retain);
    assert.equal(parts.length,18);
    for(const p of parts){
      assert(owned.has(p.geometry)&&owned.has(p.material));
      assert(p.dim.length===3&&p.dim.every(x=>Number.isFinite(x)&&x>0&&x<.4));
      assert(p.xyz.length===3&&p.xyz.every(x=>Math.abs(x)<.65));
      assert.equal(p.raycast(),undefined);
    }
  }
  assert.equal(owned.size,8)
}
assert.equal(resources.size,16)
"""
        subprocess.run([NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
                       cwd=TOOLS.parent, input=program, timeout=8, check=True,
                       env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})


if __name__ == "__main__":
    unittest.main()
