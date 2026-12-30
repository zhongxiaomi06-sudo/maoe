"""Round-trip the playable archive before testing the full offline mouse route."""

import asyncio
from io import BytesIO
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_compact as compact  # noqa: E402
import helmet_room_story_fixture as story  # noqa: E402
import helmet_room_play as play  # noqa: E402

view, h = story.view, story.view.h
_EXPECTED = dict(trusted=8, picks=8, moves=8, restores=8, arrivals=7, rejected=2,
                 opened=1, entered=1, ended=1, meshHit=1, cleared=1, results=1,
                 restarted=1, released=2, boots=2)

# The camera at (0,0,6) looks through (.106,0,3) to the arrival pose
# (.15,0,1.75). A cube off that ray shares the paint but must stay opaque.
_TABLE = b"""
      const shared=new scope.MeshStandardMaterial({color:0x875531})
      const slab=new scope.Mesh(new scope.BoxGeometry(.9,.14,.5),shared)
      const leg=new scope.Mesh(new scope.CylinderGeometry(.065,.065,.5,16),shared)
      const control=new scope.Mesh(new scope.BoxGeometry(.2,.2,.2),shared)
      slab.position.set(.106,0,3)
      leg.position.set(.106,-.22,3)
      control.position.set(.62,-.38,3)
      garden.add(slab,leg,control)

      const copies=new Map(), clone=shared.clone.bind(shared)
      const intact=()=>shared.opacity===1&&!shared.transparent&&shared.depthWrite&&control.material===shared
      shared.clone=()=>{
        const copy=clone()
        copies.set(copy,0)
        copy.addEventListener('dispose',()=>{
          if(slab.material===copy||leg.material===copy)throw Error('ATTACHED')
          copies.set(copy,copies.get(copy)+1)
        })
        return copy
      }
      const drawn=new Map()
      let frame=-1,veils,covered=false,clear=false
      for(const part of [slab,leg,control]){
        let before
        part.onBeforeRender=r=>{before=r.info.render.triangles}
        part.onAfterRender=(r,s,c,g,m)=>{
          if(r!==renderer||s!==scene||c!==camera||r.getRenderTarget()!==null||
             r.info.render.triangles<=before)return
          if(!intact()||part.material!==m)throw Error('SHARED')
          if(frame!==r.info.render.frame){frame=r.info.render.frame;drawn.clear()}
          drawn.set(part,m)
          if(drawn.size!==3||drawn.get(control)!==shared)return
          const a=drawn.get(slab),b=drawn.get(leg)
          if(actor.position.x===.15&&actor.position.z===1.75&&a!==b&&
             [a,b].every(v=>copies.get(v)===0&&v.opacity===.12&&v.transparent===true&&
               v.depthWrite===false)){
            covered=true
            veils=[a,b]
          }
          if(covered&&actor.position.z===.72&&a===shared&&b===shared)clear=true
        }
      }
      // Compare actual draws on the same camera, including the unmarked guest.
      const projection=camera.projectionMatrix.clone(), inverse=camera.projectionMatrixInverse.clone()
      const originalLens=()=>camera.view===null&&camera.aspect===width/height&&
        camera.projectionMatrix.equals(projection)&&camera.projectionMatrixInverse.equals(inverse)
      let indoor=false,wide=false,easing=false,near=false,arrived=false,visitorFrame=-1
      let magnification=1,arrivalCenter,portrait=false,framed=false
      two.scene.traverse(part=>{
        if(!part.isMesh)return
        let before
        part.onBeforeRender=r=>{before=r.info.render.triangles}
        part.onAfterRender=(r,s,c)=>{
          if(r===renderer&&s===scene&&c===camera&&r.getRenderTarget()===null&&
             r.info.render.triangles>before)visitorFrame=r.info.render.frame
        }
      })
      scene.onAfterRender=(r,s,c)=>{
        if(r!==renderer||s!==scene||r.getRenderTarget()!==null)return
        if(c!==camera)throw Error('CAMERA')
        if(!garden.visible){
          if(!originalLens())throw Error('INDOOR_LENS')
          indoor=true
          return
        }
        if(!indoor||visitorFrame!==r.info.render.frame||!intact())throw Error('GARDEN_PASS')
        if(document.body.dataset.portrait==='yes')portrait=true
        if(portrait){
          // The table can leave the frustum. Check the original meshes even when culled.
          if(!arrived||!clear||actor.position.z!==.72||!c.view)throw Error('PORTRAIT_ORDER')
          if(slab.material!==veils[0]||leg.material!==veils[1]||
             !veils.every(m=>copies.get(m)===0&&m.opacity===0&&m.transparent===true&&
               m.depthWrite===false))throw Error('PORTRAIT_VEIL')
        }else if(frame!==visitorFrame||drawn.size!==3||drawn.get(control)!==shared)
          throw Error('TABLE_PASS')
        const boxes=[two.scene,one.scene].map(root=>new scope.Box3().setFromObject(root))
        const p=boxes[0].getCenter(new scope.Vector3()).project(c)
        if(!portrait&&!(Math.abs(p.x-.5)<1e-6&&Math.abs(p.y)<1e-6))throw Error('ANCHOR')
        if(!c.view){
          if(!originalLens()||magnification!==1)throw Error('WIDE')
          wide=true
          return
        }
        const v=c.view,z=v.fullWidth/v.width
        const center=(v.offsetX+v.width/2)/v.fullWidth
        if(!wide||!v.enabled||!(z>=magnification-1e-6&&(portrait||z<=1.55+1e-6)&&
           Math.abs(z-v.fullHeight/v.height)<1e-6&&
           Math.abs(z-c.projectionMatrix.elements[0]/projection.elements[0])<1e-6))
          throw Error('MAGNIFICATION')
        // Enforce HUD margins at entry and full bounds through the walk and portrait.
        const entering=actor.position.z===1.75
        for(const bounds of boxes)for(let i=0;i<8;i++){
          const {min,max}=bounds
          p.set(i&1?max.x:min.x,i&2?max.y:min.y,i&4?max.z:min.z).project(c)
          if(!(Math.abs(p.x)<=(entering ? .88 : 1)+1e-6&&Math.abs(p.y)<=(entering ? .68 : 1)+1e-6&&
               Math.abs(p.z)<1))throw Error('CLIPPED')
        }
        if(portrait){
          // Require a real closer, rightward draw before the result overlay.
          if(document.body.dataset.page==='play'&&z>magnification+1e-6&&center>arrivalCenter+1e-6)
            framed=true
          return
        }
        magnification=z
        if(z>1.001&&z<1.549)easing=true
        if(entering&&Math.abs(z-1.55)<1e-6)near=true
        if(near&&actor.position.z===.72&&clear){arrived=true;arrivalCenter=center}
      }
      checkTable=()=>{
        if(!indoor||!originalLens())throw Error('LENS_RESTORE')
        if(!intact()||slab.material!==shared||leg.material!==shared)throw Error('RESTORE')
        if(door.room==='outside'){
          if(!arrived||(!easing&&!matchMedia('(prefers-reduced-motion: reduce)').matches))
            throw Error('CLOSE_UP')
          if(!framed)throw Error('PORTRAIT')
          if(!covered||!clear||copies.size!==2||[...copies.values()].some(n=>n!==1))
            throw Error('VEIL')
        }else if(copies.size||drawn.size)throw Error('REPLAY')
      }
"""


class ResultPaint(unittest.IsolatedAsyncioTestCase):
    HTML = """<!doctype html><style>
      body { margin:0 }
      #result { position:absolute; inset:0 }
      .end { margin:20px; width:160px; height:120px; background:#347665 }
      .end i { display:block; animation:twinkle 1s infinite }
      @keyframes twinkle { from { opacity:.4 } }
      @keyframes unfold { from { opacity:.2; transform:translateY(12px) } }
      @media (prefers-reduced-motion:reduce) {
        * { animation:none!important; transition:none!important }
      }
      %s
    </style><body data-page="result"><section id="result">
      <div class="end"><i>star</i></div></section></body>"""

    async def asyncSetUp(self):
        browser = await self.enterAsyncContext(view.render.desktop._browser(raster_2d=True))
        self.page = await browser.new_page(offline=True, service_workers="block")
        self.addAsyncCleanup(self.page.close)

    async def test_delayed_entry_ignores_looping_child(self):
        # No backwards fill: a check of opacity alone would pass during the delay.
        await self.page.set_content(self.HTML % """
          #result { animation:unfold .2s .65s }
          .end { animation:unfold .2s .95s }
        """)
        await play._wait_result(self.page)
        self.assertEqual(await self.page.evaluate("""()=>document.getAnimations().map(
            a=>a.animationName)"""), ["twinkle"])
        with Image.open(BytesIO(await self.page.screenshot())) as image:
            self.assertEqual(image.convert("RGB").getpixel((70, 90)), (52, 118, 101))

    async def test_reduced_motion_needs_no_animation_event(self):
        await self.page.emulate_media(reduced_motion="reduce")
        await self.page.set_content(self.HTML % ".end { animation:unfold 1s 50s }")
        await play._wait_result(self.page)
        self.assertEqual(await self.page.evaluate("()=>document.getAnimations().length"), 0)

    async def test_unfinished_result_cannot_be_recorded(self):
        for css in ("#result { opacity:.8 }", ".end { opacity:.999 }",
                    ".end { transform:translateY(1px) }", ".end { margin-left:-10px }"):
            with self.subTest(css=css):
                await self.page.set_content(self.HTML % css)
                with self.assertRaisesRegex(ValueError, "^ROOM_PLAY_RESULT_TIMEOUT$"):
                    await play._wait_result(self.page, timeout_ms=300)


class Story(unittest.TestCase):
    def package(self, *, conflict=False, table=False):
        assets = story.inputs(conflict=conflict)
        entries, paths, _ = assets
        if table:
            key = view._BASE + "scene.js"
            kind, mime, source = entries[key]
            # Assert cleanup just before the original scene disposes its assets.
            for token, replacement in (
                (b"let visitor", b"let visitor,checkTable"),
                (b"garden.add(hedge)", b"garden.add(hedge)" + _TABLE),
                (b"const objects=new Set()", b"checkTable()\n      const objects=new Set()"),
            ):
                self.assertEqual(source.count(token), 1)
                source = source.replace(token, replacement)
            entries[key] = kind, mime, source
        files = play._files(assets, story.NOTICE)
        archived = h.archive.verify_package(h.archive.package(files))
        originals = {url.removeprefix(view._BASE): asset[2]
                     for url, asset in entries.items() if url != view._PAGE}
        self.assertEqual(set(archived), set(originals) | {"index.html", "story.js", "three.txt", "meshopt.txt"})
        self.assertEqual(len(archived), 24)
        self.assertEqual(archived.keys(), files.keys())
        for name, data in files.items():
            self.assertEqual(h.sha(archived[name]), h.sha(data), name)
        for name, original in originals.items():
            self.assertEqual(h.sha(archived[name]), h.sha(original), name)
        self.assertEqual(len(set(paths)), 14)
        # Check the content addresses and decode even the ten unused WebPs.
        for path in paths:
            name = path.removeprefix("./")
            data = archived[name]
            self.assertEqual(Path(name).stem, h.sha(data))
            if name.endswith((".webp", ".png")):
                with Image.open(BytesIO(data)) as image:
                    image.load()
                    self.assertEqual(image.format, Path(name).suffix[1:].upper())
        return archived

    def observe(self, files):
        with patch.object(view, "VIEWS", story.SIZES):
            return asyncio.run(play.run(files, story.IDS, story.POINTS))

    def check_rebuilt_scene(self, pictures, size, points):
        # Compare the actual key and actor regions, excluding the HUD.
        width, height = size
        focal = height / (2 * math.tan(math.radians(25)))
        start = round(width / 2 - 1.4 * focal / 6), height // 2
        tall = round(width / 2 - .75 * focal / 5.5), height // 2

        def changed(a, b, target):
            x, y = target
            region = (x - 5, y - 5, x + 6, y + 6)
            with Image.open(BytesIO(pictures[a])) as first, Image.open(BytesIO(pictures[b])) as last:
                diff = ImageChops.difference(first.convert("RGB").crop(region),
                                             last.convert("RGB").crop(region))
                return sum(n for n, rgb in diff.getcolors(121) if max(rgb) > 15)

        # The key was removed in frame 4, then reappears and stays available
        # when the fresh game eats the cake without visiting the key first.
        key = points[2]
        self.assertGreater(changed(4, 8, key), 40)
        for target in points[1:] + [start]:
            self.assertLess(changed(0, 8, target), 8)
        for target in (key, tall):
            self.assertLess(changed(3, 9, target), 8)
        self.assertGreater(changed(8, 9, tall), 40)

    def check_replay(self, results):
        for size, points, result in zip(story.SIZES, story.POINTS, results, strict=True):
            with self.subTest(size=size):
                sample, pictures = result
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(sample, _EXPECTED)
                self.assertTrue(all(type(n) is int for n in sample.values()))
                self.assertIsInstance(pictures, tuple)
                self.assertEqual(len(pictures), 10)
                hashes = [view.frame(pic, size) for pic in pictures]
                self.assertNotIn(hashes[6], hashes[:6])
                self.assertNotIn(hashes[7], hashes[:7])
                self.assertNotEqual(hashes[7], hashes[8])
                self.check_rebuilt_scene(pictures, size, points)

    def test_replay(self):
        self.check_replay(self.observe(self.package()))

    def test_compact_replay(self):
        # Project the fixture's three spheres into the original viewports.
        # The synthetic gate and visitor are on the midline at 1/2 and 3/4.
        points, targets = [], {}
        for width, height in view.VIEWS:
            focal = height / (2 * math.tan(math.radians(25)))
            group = [[width // 2, 2 * height // 3]]
            for offset in (-1.5, 0, 1.5):
                group.append([round(width / 2 + offset * focal / 6),
                              round(height / 2 - 1.2 * focal / 6)])
            points.append(group)
            targets[width, height] = ((width // 2, height // 2), (3 * width // 4, height // 2))
        files = self.package()
        with patch.dict(play._TARGET, targets):
            results = asyncio.run(compact._run(files, story.IDS, points))
            taps = compact._taps(points)
        for size, group, (sample, pictures) in zip(compact.VIEWS, taps, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(sample, _EXPECTED)
                self.assertEqual(len(pictures), 10)
                for picture in pictures:
                    view.frame(picture, size)
                self.check_rebuilt_scene(pictures, size, [None, *group[2:5]])

    def test_garden_table_fades_restores_and_releases_on_replay(self):
        self.check_replay(self.observe(self.package(table=True)))

    def test_existing_mark_conflicts(self):
        results = self.observe(self.package(conflict=True))
        for size, (code, pictures) in zip(story.SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(code, "ROOM_PLAY_CONFLICT")
                self.assertIsNone(pictures)


if __name__ == "__main__":
    unittest.main()
