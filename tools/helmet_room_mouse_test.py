"""Trusted mouse, actual Three ray hits and a frame-stepped synthetic walk."""

import asyncio
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_mouse as mouse  # noqa: E402
import helmet_room_view as view  # noqa: E402
import helmet_room_view_test as fixture  # noqa: E402

_IDS = ["ruby", "jade", "sky"]
# CSS points for the unmodified 50-degree camera at z=6. Ground precedes
# the three sphere centers in the plan, but is clicked last.
_POINTS = [
    [[160, 122], [112, 51], [160, 51], [208, 51]],
    [[200, 136], [146, 57], [200, 57], [254, 57]],
]
_EXPECTED = dict(trusted=4, picks=4, highlights=3, restores=3, moves=1,
                 arrivals=1, intermediate=1)

_ACTIONS = """
    const keys=['ruby','jade','sky']
    const spheres=keys.map((key,i)=>{
      const color=[0x702340,0x18754a,0x165da7][i]
      const object=new scope.Mesh(new scope.SphereGeometry(.3,16,12),
        new scope.MeshStandardMaterial({color}))
      object.position.set((i-1)*1.5,1.2,0)
      scene.add(object)
      return object
    })
    const picker=new scope.Raycaster()
    const ground=new scope.Plane(new scope.Vector3(0,1,0),1)
    function pick(x,y,rect){
      const u=(x-rect.left)/rect.width,v=(y-rect.top)/rect.height
      picker.setFromCamera(new scope.Vector2(2*v-1,2*u-1),camera)
      const [hit]=picker.intersectObjects(spheres,false)
      if(hit)return {type:'hit',key:keys[spheres.indexOf(hit.object)]}
      const p=picker.ray.intersectPlane(ground,new scope.Vector3())
      return p?{type:'ground',x:p.x,z:p.z}:null
    }
    function selected(key){return spheres[keys.indexOf(key)]}
    function highlight(key){
      const o=selected(key)
      o.scale.setScalar(1.4)
      o.material.emissive.setHex(0xff8546)
      o.material.emissiveIntensity=2
    }
    function restore(key){
      const o=selected(key)
      o.scale.setScalar(1)
      o.material.emissive.setHex(0)
      o.material.emissiveIntensity=1
    }
    let actor,journey=null
    function position(){
      return {x:actor.position.x,z:actor.position.z}
    }
    function walk(x,z,callback){
      const start=position()
      journey={x,z,start,callback,step:0}
    }
    const duration=12
    function draw(){
      const task=journey
      if(task){
        const t=++task.step/duration
        for(const axis of ['x','z']){
          actor.position[axis]=t===1?task[axis]:task.start[axis]*(1-t)+task[axis]*t
        }
      }
      renderer.render(scene,camera)
      if(task&&task.step===duration){
        journey=null
        task.callback()
      }
    }
"""
_SLOTS = """return {scope,pick,walk,scene,camera,renderer,node,api,
                   position,width,height,left,highlight,restore,teardown}"""


def module(change=None):
    source = fixture._MODULE
    start = source.index("return {scope,scene")
    end = source.index("teardown}", start)+len("teardown}")
    source = source[:start]+_SLOTS+source[end:]
    edits = [
        ("async function load()", _ACTIONS+"    async function load()"),
        ("one.scene.position.x=-1.4", "actor=one.scene;actor.position.x=-1.4"),
        ("setAnimationLoop(()=>renderer.render(scene,camera))", "setAnimationLoop(draw)"),
    ]
    if change:
        edits.append(change)
    for old, new in edits:
        assert source.count(old) == 1
        source = source.replace(old, new)
    return source


class RoomMouseTest(unittest.TestCase):
    @staticmethod
    def observe(change=None, points=None):
        clicks = copy.deepcopy(_POINTS if points is None else points)
        ids = _IDS.copy()
        with patch.object(view, "VIEWS", fixture._SIZES):
            mouse.validate_plan(ids, clicks)
            entries, paths, body = fixture.inputs(module(change))
            return asyncio.run(mouse.run(entries, paths, mouse.program(body), ids, clicks))

    def test_plan_ids_distinct_and_points_in_canvas(self):
        with patch.object(view, "VIEWS", fixture._SIZES):
            for name in ("jade", "__proto__", "constructor", "a.b"):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "^ROOM_IDS$"):
                    mouse.validate_plan([name, *_IDS[1:]], _POINTS)
            for point in ([0, 51], [320, 51], [80, 180], [True, 51], _POINTS[0][2]):
                invalid = copy.deepcopy(_POINTS)
                invalid[0][1] = point
                with self.subTest(point=point), self.assertRaisesRegex(ValueError, "^ROOM_POINTS$"):
                    mouse.validate_plan(_IDS, invalid)

    def test_reject_entry_drift(self):
        body = view._entry(view._script("helmet-room-platform.js"))
        with self.assertRaisesRegex(ValueError, "^ROOM_PROGRAM$"):
            mouse.program(body+b" ")

    def test_three_highlights_restored_before_ground_walk(self):
        results = self.observe()
        for size, (sample, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict)
                self.assertEqual(set(sample), {"draw", "input"})
                view.validate(sample["draw"], size)
                self.assertEqual(sample["input"], _EXPECTED)
                self.assertTrue(all(type(v) is int for v in sample["input"].values()))
                self.assertIsInstance(pictures, tuple)
                self.assertEqual(len(pictures), 5)
                frames = [view.frame(image, size) for image in pictures]
                self.assertEqual(len(set(frames)), 5)

    def assert_blocked(self, results, stage):
        for size, (code, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(code, str)
                self.assertEqual(code, "ROOM_CONTROL_"+stage)
                self.assertIsNone(pictures)

    def test_real_hit_on_wrong_sphere(self):
        points = copy.deepcopy(_POINTS)
        for row in points:
            row[1], row[2] = row[2], row[1]
        self.assert_blocked(self.observe(points=points), "PICK")

    def test_highlight_and_restore_both_apply_to_next_sphere(self):
        # Picking still returns the actual hit key. A cyclic assignment error
        # changes one distinct sphere per click and restores it cleanly.
        change = ("return spheres[keys.indexOf(key)]",
                  "return spheres[(keys.indexOf(key)+1)%keys.length]")
        self.assert_blocked(self.observe(change), "GLOW")

    def test_restore_that_leaves_emissive_intensity_changed(self):
        change = ("emissiveIntensity=1", "emissiveIntensity=1.5")
        self.assert_blocked(self.observe(change), "RESTORE")

    def test_instant_destination_with_real_callback_has_no_intermediate_frame(self):
        self.assert_blocked(self.observe(("const duration=12", "const duration=1")), "ARRIVAL")


if __name__ == "__main__":
    unittest.main()
