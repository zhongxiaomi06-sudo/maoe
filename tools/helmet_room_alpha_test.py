"""Synthetic alpha and depth checks on the isolated room page only."""

import asyncio
import base64
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_view as view  # noqa: E402
import helmet_room_view_test as fixture  # noqa: E402

# Lossless 32x32 WebP. Transparent black on the left, red or green on the right.
_SWATCHES = {
    1: "UklGRiQAAABXRUJQVlA4TBgAAAAvH8AHEA8Q8x/zHwyxYDJ/6Qj6I/of1Bs=",
    4: "UklGRiQAAABXRUJQVlA4TBgAAAAvH8AHEA8w/xHzHwyxYDJ/6Qj6I/of1Bs=",
}
_PANEL = """
    const loader=new scope.TextureLoader()
    const target=new scope.MeshStandardMaterial()
    const control=new scope.MeshStandardMaterial()
    function box(x,material){
      const mesh=new scope.Mesh(new scope.BoxGeometry(1.6,1.6,0.04),material)
      mesh.position.set(x,1.4,1)
      scene.add(mesh)
    }
    box(-1.4,target)
    box(1.4,control)
    if(__SHARED__)box(0,target)
    function loadMap(index,material){
      return new Promise((resolve,reject)=>{
        loader.load(paths[index],texture=>{
          material.map=texture
          material.needsUpdate=true
          resolve()
        },undefined,reject)
      })
    }

    // Read inside the render turn. The canvas is not preserved across presentation.
    let ready=false,checked=false
    function draw(){
      renderer.render(scene,camera)
      if(!ready||checked)return
      const gl=renderer.getContext()
      const pixel=new Uint8Array(4)
      function match(x,channel){
        gl.readPixels(x,144,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel)
        return pixel[3]===255&&[0,1,2].every(i=>i===channel?pixel[i]>128:pixel[i]<12)
      }
      // Behind the target we see blue through the hole and red on the fabric.
      // The opaque control still writes black at alpha zero and green at alpha one.
      checked=match(90,2)&&match(121,0)&&match(199,-1)&&match(230,1)
    }
"""
_VERIFY = """
      if(!checked||!target.transparent||target.depthWrite||!target.depthTest||
         control.transparent||!control.depthWrite||!control.depthTest||
         target.alphaTest!==0||control.alphaTest!==0)throw Error('PANEL')
"""


def inputs(shared):
    module = fixture._MODULE
    for before, after in (
            ("async function load()", _PANEL + "    async function load()"),
            ("__SHARED__", "true" if shared else "false"),
            ("const [atlas,one,two]", "const [,one,two]"),
            ("new scope.TextureLoader().loadAsync(paths[11])",
             "Promise.all([loadMap(4,control),loadMap(1,target)])"),
            ("PlaneGeometry(5,4)", "PlaneGeometry(16,10)"),
            ("MeshBasicMaterial({map:atlas})", "MeshBasicMaterial({color:0x0000ff})"),
            ("scene.add(plane,", "ready=true;scene.add(plane,"),
            ("setAnimationLoop(()=>renderer.render(scene,camera))", "setAnimationLoop(draw)"),
            ("if(!rendered)", _VERIFY+"      if(!rendered)")):
        assert module.count(before) == 1
        module = module.replace(before, after)
    entries, paths, program = fixture.inputs(module)
    key = view._BASE+"scene.js"
    kind, mime, linked = entries[key]
    for slot, data in _SWATCHES.items():
        blob = base64.b64decode(data, validate=True)
        url = "./r/"+fixture.digest(blob)+".webp"
        old = paths[slot]
        assert linked.count(old.encode()) == 1
        linked = linked.replace(old.encode(), url.encode())
        entries.pop(view._BASE+old[2:])
        entries[view._BASE+url[2:]] = ("image", "image/webp", blob)
        paths[slot] = url
    entries[key] = kind, mime, linked
    return entries, paths, program


class AlphaTest(unittest.TestCase):
    def observe(self, *, shared=False):
        with patch.object(view, "VIEWS", ((320, 180),)):
            result, = asyncio.run(view.run(*inputs(shared)))
        return result

    def test_callback_map_alpha_and_opaque_control(self):
        stats, frame = self.observe()
        self.assertIsInstance(stats, dict)
        self.assertEqual(view.frame(frame, (320, 180)), fixture.digest(frame))
        self.assertEqual(stats["textureLoaded"], 2)
        self.assertEqual(stats["textureUnique"], 2)
        self.assertEqual(stats["alphaLoads"], 1)
        self.assertEqual(stats["alphaMaterials"], 1)
        self.assertGreaterEqual(stats["alphaDraws"], 1)
        self.assertEqual(stats["drawnMask"], 3)

    def test_multiple_meshes_sharing_target_refused(self):
        self.assertEqual(self.observe(shared=True), ("ROOM_OBSERVER_ALPHA", None))


if __name__ == "__main__":
    unittest.main()
