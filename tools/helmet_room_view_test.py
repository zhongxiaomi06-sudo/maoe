"""Synthetic room module, isolated WebGL page and pinned TypeScript linker."""

import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_decoder_ready_test as decoder_sample  # noqa: E402
import helmet_glb_sample as glb  # noqa: E402
import helmet_room_view as view  # noqa: E402


def digest(data):
    return hashlib.sha256(data).hexdigest()


# Keep the same camera position. The second object remains in the scene
# graph in both cases, but moves outside the frustum in the wider viewport.
_SIZES = ((320, 180), (400, 200))
_MODULE = r"""
export function make(open,wait,get){
  function create(api,{node,left,top,width,height}){
    const scope=open(node,{api,rect:{left,top,width,height}})
    const scene=new scope.Scene()
    const camera=new scope.PerspectiveCamera(50,width/height,0.1,60)
    camera.position.z=6
    const renderer=new scope.WebGLRenderer({canvas:node,alpha:true,antialias:false})
    renderer.setSize(width,height)
    let rendered=0
    const paths=__PATHS__
    async function load(){
      await wait()
      const decoder=get()
      const [atlas,one,two]=await Promise.all([
        new scope.TextureLoader().loadAsync(paths[11]),
        ...paths.slice(12).map(url=>new scope.GLTFLoader()
          .setMeshoptDecoder(decoder).loadAsync(url))
      ])
      const plane=new scope.Mesh(new scope.PlaneGeometry(5,4),
                                 new scope.MeshBasicMaterial({map:atlas}))
      plane.position.z=-2
      one.scene.position.x=-1.4
      two.scene.position.x=width===320?1.4:1000
      one.scene.traverse(mesh=>{
        if(mesh.isMesh)mesh.onAfterRender=function(r,s,c){
          if(this===mesh&&r===renderer&&s===scene&&c===camera)rendered++
        }
      })
      scene.add(plane,one.scene,two.scene,new scope.AmbientLight(0xffffff,2))
    }
    // This first frame has neither loaded roots nor visible triangles.
    renderer.render(scene,camera)
    load()
    renderer.setAnimationLoop(()=>renderer.render(scene,camera))
    function teardown(){
      renderer.setAnimationLoop(null)
      const objects=new Set()
      scene.traverse(o=>{
        if(!o.isMesh)return
        objects.add(o.geometry)
        objects.add(o.material)
        if(o.material.map)objects.add(o.material.map)
        if(o.skeleton)objects.add(o.skeleton)
      })
      for(const o of objects){
        o.dispose()
        if(o.image instanceof ImageBitmap)o.image.close()
      }
      scene.clear()
      if(!rendered)throw Error('CALLBACK')
      if(width===320)renderer.dispose()
      scope.dispose()
    }
    return {scope,scene,camera,renderer,node,left,top,width,height,api,
            a:0,b:0,c:0,d:0,teardown}
  }
  return [create,{}]
}
"""


def inputs(module=_MODULE):
    # The first eleven addresses are never requested. Give each a distinct
    # deterministic payload to detect accidental loading or address aliasing.
    media = [hashlib.sha256(bytes([i])).digest() for i in range(11)]
    media.extend([glb._texture(), glb.sample(), glb.sample(skinned=False)])
    extensions = [".webp"]*11+[".png", ".glb", ".glb"]
    urls = ["./r/"+digest(blob)+ext for blob, ext in zip(media, extensions, strict=True)]
    script = decoder_sample.BASE.encode("ascii")
    linked = module.replace("__PATHS__", json.dumps(urls)).encode("ascii")
    library, _ = view.room.library.read_library()
    with patch.multiple(view.decoder, SCRIPT_SIZE=len(script), SCRIPT_SHA256=digest(script)):
        entries, paths = view._assets(library, script, linked, media)
    assert paths == urls
    return entries, paths, view._entry(view._script("helmet-room-platform.js"))


class BrowserTest(unittest.TestCase):
    def test_draw_visibility_and_context_loss(self):
        with patch.object(view, "VIEWS", _SIZES):
            results = asyncio.run(view.run(*inputs()))
        for (stats, image), size, mask in zip(results, _SIZES, [3, 1], strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(stats, dict)
                self.assertEqual(view.frame(image, size), digest(image))
                self.assertEqual(stats["loadedMask"], 3)
                self.assertEqual(stats["modelsInScene"], 2)
                self.assertEqual(stats["drawnMask"], mask)
                self.assertEqual(stats["modelsDrawn"], mask.bit_count())
                self.assertEqual(stats["triangles"], 2+4*mask.bit_count())
                self.assertEqual(stats["textureLoaded"], 1)
                self.assertEqual(stats["requests"], 10)
                self.assertGreater(stats["pixels"], 0)
                self.assertGreater(stats["colors"], 1)
                self.assertGreater(stats["sampledAt"], stats["settledAt"])
                self.assertGreaterEqual(stats["renders"], stats["settledAt"]+2)

    def test_missing_scope_release_is_not_hidden_by_observer_fallback(self):
        module = _MODULE.replace("scope.dispose()", "renderer.dispose()")
        with patch.object(view, "VIEWS", _SIZES[:1]):
            self.assertEqual(asyncio.run(view.run(*inputs(module))), [("ROOM_RELEASE", None)])


class ProjectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = view.h.lab.ROOT / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
        assert node.is_absolute() and str(node) == view.h.lab.node(view.h.lab.ROOT)
        fixture = """
import {linkFixture} from './tools/helmet-room-link.test.mjs'
process.stdout.write(JSON.stringify(linkFixture()))
"""
        result = subprocess.run(
            [str(node), "--input-type=module", "-e", fixture], check=True,
            cwd=view.h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            capture_output=True, timeout=30)
        cls.source = json.loads(result.stdout)

    def test_linked_module_contains_only_pinned_media_paths(self):
        code = view.project(self.source)
        self.assertTrue(code.startswith(b"export function make(openScope,ready,decode){"))
        self.assertTrue(code.endswith(b"return [create,state];\n}\n"))
        self.assertNotRegex(code, rb"https:|example\.invalid|unused|interface |import ")
        self.assertEqual(code.count(b"./r/"), 14)
        for index, pin in enumerate(self.source["digests"]):
            ext = "webp" if index < 11 else "png" if index == 11 else "glb"
            self.assertIn(f"./r/{pin}.{ext}".encode(), code)

    def test_changed_order_binding_and_extra_capability(self):
        scene = self.source["scene"]
        for data, code in (
                (dict(origins=self.source["origins"][::-1]), "TABLE"),
                (dict(scene=scene.replace("Walls.item0", "Walls.item1")), "SCENE"),
                (dict(scene=scene.replace("new base.Scene()", "new base.Group()")), "SCOPE"),
                (dict(scene=scene.replace("const row=", "unbound();const row=")), "GLOBAL")):
            with self.subTest(code=code), self.assertRaisesRegex(
                    ValueError, "^ROOM_LINK_"+code+"$"):
                view.project(dict(self.source, **data))


if __name__ == "__main__":
    unittest.main()
