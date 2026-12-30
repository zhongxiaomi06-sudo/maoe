"""Synthetic numeric-surface plane binding. No browser or game code is run."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_projection as projection  # noqa: E402
import helmet_surface_test as surface  # noqa: E402
from helmet_projection_test import fixture  # noqa: E402

GROUP = b"const knob=new three.Group();"
POSITION = b"knob.position.set(0,0,5);"
RETURN = b"return {x:hit.x-knob.position.x,y:hit.y-knob.position.y};"
DEPTH = b"const ground=new three.Plane(new three.Vector3(0,0,1),-knob.position.z);"
SCENE = b"""
export function mount(three){
    """ + GROUP + b"""
    """ + POSITION + b"""
    function project(x:number,y:number){
        const hit={x,y};
        if(x<0)return null;
        """ + RETURN + b"""
    }
    function down(x:number,y:number){return !!project(x,y)}
    function move(x:number,y:number){return project(x,y)}
    return {down,move};
}
"""


class Plane(unittest.TestCase):
    handoff = surface.Surface.handoff

    def setUp(self):
        surface.Surface.fixture(self, SCENE)
        self.old = copy.deepcopy(self.req)
        note = b"Copyright Synthetic Authors. Example second notice for a local fixture only."
        h.save(self.entry / "NOTICE.txt", note)
        self.originals["NOTICE.txt"] = note
        self.req["factory"]["notices"]["NOTICE.txt"] = h.sha(note)
        geometry = fixture()
        geometry["press"]["center"] = [0, 0, 5]
        geometry["sizes"] = [[800, 800], [390, 844]]
        self.plane = dict(sceneSha256=h.sha(SCENE), groupSha256=h.sha(GROUP),
                          positionSha256=h.sha(POSITION), returnSha256=h.sha(RETURN),
                          projection=geometry)
        self.req["modules"]["plane"] = self.plane

    def test_plane_is_optional_and_surface_only(self):
        h.validate(self.old)
        h.validate(self.req)
        for k, change in (("orders", []), ("orders", ["a"*64]), ("early", True),
                          ("touch", {}), ("hooks", {}), ("data", {})):
            with self.subTest(key=k), self.assertRaises(ValueError):
                h.validate(dict(self.req, **{k: change}))
        for field in ("factory", "source", "surface"):
            req = copy.deepcopy(self.req)
            del req[field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                h.validate(req)
        for update in (dict(scene="scene.js"), dict(scene="scene.mts"), dict(scene="scene.TS"),
                       dict(scene="core.ts"), dict(scene=None), dict(bindFactory=True)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                h.validate(dict(self.req, modules=dict(self.req["modules"], **update)))
        with self.assertRaises(ValueError):
            h.validate(dict(self.req, factory=self.old["factory"]))
        self.req["factory"]["notices"]["EXTRA.txt"] = h.sha(b"extra")
        h.validate(self.req)

    def test_no_overrides_or_malformed_pins(self):
        def validate(plane):
            h.validate(dict(self.req, modules=dict(self.req["modules"], plane=plane)))

        for key in self.plane:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate({k: v for k, v in self.plane.items() if k != key})
        for k in ("scale", "down", "center", "script"):
            with self.subTest(extra=k), self.assertRaises(ValueError):
                validate(dict(self.plane, **{k: 1}))
        for key in self.plane.keys() - {"projection"}:
            for value in ("A"*64, "a"*63, "a"*65, 0, [], None):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate(dict(self.plane, **{key: value}))
        with self.assertRaises(ValueError):
            validate(dict(self.plane, sceneSha256=self.plane["groupSha256"]))
        for plane in (None, [], True):
            with self.assertRaises(ValueError):
                validate(plane)

    def test_sizes_are_logical_and_geometry_is_numeric(self):
        shape = self.plane["projection"]
        for dims in ([[390, 844], [800, 800]], [[800, 800], [390, 844]]):
            shape["sizes"] = dims
            h.validate(self.req)
        for update in (dict(sizes=[[1366, 768], [1920, 1080]]),
                       dict(sizes=[[390.0, 844], [800, 800]]), dict(deadRadius=False),
                       dict(deadRadius=float("inf")), dict(scale=1)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                with patch.dict(shape, update):
                    h.validate(self.req)

    def test_only_computed_values_reach_the_linker(self):
        request = copy.deepcopy(self.req)
        proc = subprocess.CompletedProcess([], 0, stdout=b'{"script":"example"}')
        with patch.object(h.subprocess, "run", return_value=proc) as compiler:
            pins, _ = h.compile_modules(self.store, self.req)
            payload = json.loads(compiler.call_args.kwargs["input"])
            h.compile_modules(self.store, self.old)
            legacy = json.loads(compiler.call_args.kwargs["input"])
        self.assertNotIn("plane", legacy)
        binding = payload.pop("plane")
        self.assertEqual(payload, legacy)
        result = projection.fit(self.plane["projection"])
        expected = {k: v for k, v in self.plane.items() if k != "projection"}
        expected.update(center=[0, 0, 5], scale=result["scale"], down=result["down"])
        self.assertEqual(binding, expected)
        self.assertEqual(pins, h.fingerprint({"scene.ts": SCENE, "core.ts": surface.CORE}))
        self.assertEqual(payload["files"]["scene.ts"].encode(), SCENE)
        self.assertEqual(self.req, request)

    def test_moving_the_group_requires_both_the_plane_and_the_clearance(self):
        self.plane["depthSha256"] = h.sha(DEPTH)
        with self.assertRaises(ValueError):
            h.validate(self.req)
        self.plane["clearance"] = dict(frontZ=6, halfDepth=0.25)
        for change in (dict(depthSha256=self.plane["groupSha256"]), dict(forward=1),
                       dict(clearance=None), dict(clearance=dict(frontZ=7, halfDepth=0.25)),
                       dict(clearance=dict(frontZ=6, halfDepth=0.25, ratio=0.5))):
            with patch.dict(self.plane, change), self.assertRaises(ValueError):
                h.validate(self.req)
        with self.assertRaisesRegex(ValueError, "^PLANE_"):
            h.compile_modules(self.store, self.req)
        del self.plane["depthSha256"]
        with self.assertRaises(ValueError):
            h.validate(self.req)

    def test_live_depth_transformation_is_bound_to_source_and_audited(self):
        scene = SCENE.replace(b"const hit={x,y};", b"""
        const picker=new three.Raycaster();
        """ + DEPTH + b"""
        const hit=new three.Vector3();""").replace(
            b"if(x<0)", b"if(!picker.ray.intersectPlane(ground,hit))")
        (self.modules / "scene.ts").write_bytes(scene)
        self.plane["sceneSha256"] = h.sha(scene)
        prior = self.handoff()
        self.plane.update(depthSha256=h.sha(DEPTH), clearance=dict(frontZ=6, halfDepth=0.25))
        binding = h.validate(self.req)
        self.assertEqual(binding["forward"], 1.25)
        self.assertNotIn("clearance", binding)
        self.assertEqual(binding["scale"], projection.fit(self.plane["projection"])["scale"]*0.75)
        preview = self.handoff()
        self.assertNotEqual(prior["sha256"], preview["sha256"])
        self.plane["clearance"]["frontZ"] -= 0.1
        other = self.handoff()
        self.assertEqual(other["sha256"], preview["sha256"])
        self.assertNotEqual(other["seal"], preview["seal"])
        with patch.object(h.browser, "observe_desktop", side_effect=ValueError("SURFACE_UNSTABLE")):
            self.assertEqual(self.handoff(confirm=other["seal"])["status"], "blocked")
        self.assertTrue(h.audit(self.store, "fixture", other["seal"])["verified"])
        self.assertEqual((self.modules / "scene.ts").read_bytes(), scene)

    def test_source_drift_cannot_reach_linker(self):
        with patch.object(h.subprocess, "run", side_effect=AssertionError("compiler reached")):
            for scene in ("absent.ts", "scene.ts"):
                with self.subTest(scene=scene), self.assertRaises(ValueError):
                    self.req["modules"]["scene"] = scene
                    self.plane["sceneSha256"] = h.sha(SCENE+b"\n")
                    h.compile_modules(self.store, self.req)

    def test_static_link_and_pinned_preview(self):
        pins, linked = h.compile_modules(self.store, self.req)
        plain = copy.deepcopy(self.req)
        del plain["modules"]["plane"]
        prior, unmodified = h.compile_modules(self.store, plain)
        self.assertEqual(pins, prior)
        self.assertNotEqual(linked, unmodified)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)
        preview = self.handoff()
        self.assertEqual((preview["status"], preview["executed"]), ("preview", False))
        self.assertEqual(preview["sourceModules"], 2)
        for key in ("groupSha256", "positionSha256", "returnSha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                with patch.dict(self.plane, {key: "d"*64}):
                    h.compile_modules(self.store, self.req)

    def test_notice_drift_and_incompatible_centers_are_refused(self):
        with patch.dict(self.req["factory"]["notices"], {"NOTICE.txt": h.sha(b"changed")}):
            with self.assertRaisesRegex(ValueError, "^FACTORY_NOTICE$"):
                self.handoff()
        for key in ("press", "ring", "face"):
            self.plane["projection"][key]["center"] = [0, 0, 4]
        with self.assertRaisesRegex(ValueError, "^PLANE_CENTER$"):
            self.handoff()
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_manifest_preserves_projection_and_raw_sources_even_on_refusal(self):
        preview = self.handoff()
        # Same transform but a different numeric request must obtain a new seal.
        self.plane["projection"]["sizes"].reverse()
        swapped = self.handoff()
        self.assertEqual(swapped["sha256"], preview["sha256"])
        self.assertNotEqual(swapped["seal"], preview["seal"])
        self.plane["projection"]["sizes"].reverse()
        seal = preview["seal"]
        with patch.object(h.browser, "observe_desktop",
                          side_effect=ValueError("SURFACE_UNSTABLE")) as observe:
            self.assertEqual(self.handoff(confirm=seal)["status"], "blocked")
            self.assertEqual(observe.call_count, 2)
        manifest = self.store / "helmet" / "runs" / seal / "manifest.json"
        data = json.loads(manifest.read_bytes())
        self.assertEqual(data["modules"], h.fingerprint({"core.ts": surface.CORE,
                                                        "scene.ts": SCENE}))
        self.assertEqual(data["request"], self.req)
        self.assertEqual(data["originals"], h.fingerprint(self.originals))
        self.assertTrue(h.audit(self.store, "fixture", seal)["verified"])


if __name__ == "__main__":
    unittest.main()
