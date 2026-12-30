"""Analytic bounds versus known configurations and independent point samples."""

import copy
import json
import math
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_projection as projection  # noqa: E402


def fixture():
    return dict(camera=dict(position=[0, 0, 10], target=[0, 0, 0], near=0.1, far=100, fov=90),
                face=dict(center=[0, 0, 5], radius=2),
                ring=dict(center=[0, 0, 5], radius=3),
                press=dict(center=[0, 0, 4], radius=2.5),
                deadRadius=0.5, reference=[0, 2, 0], sizes=[[800, 800], [1600, 800]])


class Projection(unittest.TestCase):
    def test_analytic_on_axis_and_hit_plane(self):
        output = projection.analyze(fixture())
        self.assertFalse(output["executed"] or output["accepted"])
        p, q = output["views"]
        self.assertEqual(p["reference"], [0.5, 0.4])
        self.assertEqual(p["face"]["bounds"], [0.3, 0.3, 0.7, 0.7])
        self.assertEqual(q["face"]["bounds"], [0.4, 0.3, 0.6, 0.7])
        self.assertEqual(p["face"]["height"], q["face"]["height"])
        self.assertEqual(p["ring"]["height"], 0.6)
        self.assertEqual(p["face"]["plane"], "IN_FRONT")
        self.assertEqual(p["face"]["radiusRatio"], 0.5)
        self.assertEqual(p["press"]["radiusRatio"], 0.48)
        self.assertTrue(p["press"]["withinRadius"])
        self.assertFalse(p["dead"]["withinRadius"])

    def test_tilt_and_noncentral_against_ray_samples(self):
        case = fixture()
        case["camera"].update(position=[3, 4, 12], fov=60)
        case["face"].update(center=[2, -1, 1], radius=3)
        # A separately computed orthonormal frame faces the origin.
        horizontal = (4/math.sqrt(17), 0, -1/math.sqrt(17))
        up = (-4/(13*math.sqrt(17)), 3*math.sqrt(17)/13, -16/(13*math.sqrt(17)))
        forward = (-3/13, -4/13, -12/13)
        coords = [[], []]
        for i in range(10000):
            t = 2*math.pi*i/10000
            ray = (3*math.cos(t)-1, 3*math.sin(t)-5, -11)
            x, y, d = [sum(a*b for a, b in zip(v, ray)) for v in (horizontal, up, forward)]
            coords[0].append(0.5+math.sqrt(3)*x/(4*d))
            coords[1].append(0.5-math.sqrt(3)*y/(2*d))
        expected = [fn(points) for fn in (min, max) for points in coords]
        bounds = projection.analyze(case)["views"][1]["face"]["bounds"]
        self.assertEqual(len(bounds), len(expected))
        for measured, computed in zip(bounds, expected):
            self.assertAlmostEqual(measured, computed, delta=1e-6)

    def test_mismatched_vectors_do_not_silently_truncate(self):
        for operation in (projection._dot, projection._sub):
            with self.assertRaisesRegex(ValueError, "^PROJECTION_INPUT$"):
                operation((1, 2, 3), (1, 2))

    def test_not_intersecting_and_clipped(self):
        case = fixture()
        case["face"].update(center=[0, 1, 6], radius=6)
        case["ring"].update(center=[0, 0, -2], radius=3)
        a, b = projection.analyze(case)["views"]
        self.assertEqual(a["face"]["overflow"], [True]*4)
        self.assertEqual(b["face"]["overflow"], [False, True, False, True])
        self.assertEqual(a["ring"]["plane"], "BEYOND")
        self.assertTrue(a["ring"]["withinRadius"])
        case["reference"] = [0, 10, 4]
        row = projection.analyze(case)["views"][0]
        self.assertFalse(row["referenceVisible"] or row["press"]["withinRadius"])
        self.assertEqual(row["press"]["plane"], "SAME")

    def test_input_domain(self):
        original = fixture()
        for update in [
            {"face": dict(center=[0, 0, 10], radius=2)}, {"deadRadius": True},
            {"deadRadius": 3}, {"deadRadius": float("nan")}, {"sizes": [[0, 720], [1, 2]]},
            {"reference": [0, 2, 10]}, {"camera": dict(original["camera"], near=9)},
            {"camera": dict(original["camera"], target=[0, 2, 10])},
            {"camera": dict(original["camera"], fov=0)}, {"code": "ignored"},
        ]:
            case = copy.deepcopy(original)
            case.update(update)
            with self.assertRaises(ValueError):
                projection.analyze(case)

    def test_protocol(self):
        payload = json.dumps(fixture())
        for body, code in [(payload, 0), (payload[:-1]+',"deadRadius":0.1}', 2),
                           (payload+' '*4096, 2), ('{"value": "private"}', 2)]:
            proc = subprocess.run([sys.executable, "-IB", projection.__file__], input=body,
                                  capture_output=True, env={}, timeout=5, text=True)
            self.assertEqual(proc.returncode, code)
            self.assertEqual(proc.stderr, "")
            self.assertNotIn("private", proc.stdout)
            if code:
                self.assertEqual(json.loads(proc.stdout), {"code": "PROJECTION_INPUT"})
            else:
                self.assertEqual(json.loads(proc.stdout), projection.analyze(fixture()))


def fit_fixture():
    spec = fixture()
    spec["ring"]["center"] = spec["press"]["center"].copy()
    spec["sizes"] = [[1366, 768], [1920, 1080]]
    return spec


def apply_fit(spec, report):
    """Reconstruct the proposal from public scalars, independently of the solver."""
    pivot = spec["press"]["center"]
    scale = report["scale"]
    placed = copy.deepcopy(spec)
    for key in ("face", "press", "ring"):
        placed[key]["center"][1] -= report["down"]
        placed[key]["center"][2] = pivot[2] + (spec[key]["center"][2]-pivot[2])*scale
        placed[key]["radius"] *= scale
    placed["deadRadius"] *= scale
    return placed


class Fit(unittest.TestCase):
    def test_shared_fit_with_fixed_camera_and_depth(self):
        case = fit_fixture()
        snapshot = copy.deepcopy(case)
        result = projection.fit(case)
        self.assertEqual(snapshot, case)
        self.assertEqual(result, projection.fit(case))
        self.assertEqual(result["status"], "static")
        self.assertFalse(result["executed"] or result["accepted"])
        self.assertAlmostEqual(result["scale"], 0.72)
        self.assertAlmostEqual(result["down"], 3.36)
        self.assertAlmostEqual(result["minWidthPx"], 230.4)
        self.assertAlmostEqual(result["minHeightPx"], 230.4)
        self.assertAlmostEqual(result["minTravelPx"], 92.16)
        placed = apply_fit(case, result)
        self.assertEqual(placed["camera"], case["camera"])
        self.assertEqual(placed["press"]["center"][2], 4)
        self.assertAlmostEqual(placed["face"]["center"][2], 4.72)
        self.assertEqual(result["views"], projection.analyze(placed)["views"])
        for row in result["views"]:
            self.assertEqual(row["ring"]["bounds"][3], 0.96)
            for k in ("face", "ring", "press", "dead"):
                self.assertFalse(row[k]["withinRadius"] or any(row[k]["overflow"]))
                self.assertEqual(row[k]["plane"], "IN_FRONT")
        self.assertEqual(set(result["inverse"]), {"point", "threshold", "angle"})
        self.assertLess(max(result["inverse"].values()), 1e-12)
        matched = projection.fit(placed)
        self.assertEqual((matched["scale"], matched["down"]), (1.0, 0.0))
        self.assertEqual(matched["views"], result["views"])

    def test_tilted_rims_inverse_and_radial_travel(self):
        case = fit_fixture()
        case["camera"].update(position=[3, 4, 12], fov=48)
        result = projection.fit(case)
        self.assertLess(result["scale"], 1)
        self.assertLess(max(result["inverse"].values()), 1e-12)
        placed = apply_fit(case, result)
        # Independent camera basis and a dense angular sweep in CSS pixels.
        def pixel(key, radius, angle, w, h):
            cx, cy, cz = placed[key]["center"]
            x, y, z = cx-3+radius*math.cos(angle), cy-4+radius*math.sin(angle), cz-12
            u = (4*x-z)/math.sqrt(17)
            v = (-4*x+51*y-16*z)/(13*math.sqrt(17))
            depth = (-3*x-4*y-12*z)/13
            f = h/2/math.tan(math.radians(24))/depth
            return w/2+u*f, h/2-v*f

        for w, h in case["sizes"]:
            self.assertAlmostEqual(pixel("press", 0, 0, w, h)[1]/h, 0.78)
            for i in range(1024):
                angle = i*math.tau/1024
                for k in ("face", "ring", "press"):
                    x, y = pixel(k, placed[k]["radius"], angle, w, h)
                    self.assertTrue(0.02 <= x/w <= 0.98 and 0.57 <= y/h <= 0.96)
                inside = pixel("press", placed["deadRadius"], angle, w, h)
                self.assertGreaterEqual(math.dist(inside, (x, y))+1e-8, result["minTravelPx"])
        self.assertEqual(projection.fit(placed)["scale"], 1.0)

        # At full size the translated ring would exactly touch the far clip.
        case["camera"]["fov"] = 75
        case["reference"] = [0, 2, 2]
        full = projection.fit(case)
        self.assertEqual(full["scale"], 1.0)
        case["camera"]["far"] = (9 + 4*(4+full["down"]) + 12*8 + 3*5)/13
        inset = projection.fit(case)
        self.assertTrue(0.99999 < inset["scale"] < 1)
        self.assertEqual(projection.fit(apply_fit(case, inset))["scale"], 1.0)

    def test_narrower_view_limits_both_then_swaps(self):
        case = fit_fixture()
        case["sizes"][0] = [800, 800]
        for key in ("press", "ring", "face"):
            case[key]["center"][0] = 5.16
        result = projection.fit(case)
        self.assertEqual(result["views"][0]["ring"]["bounds"][2], 0.98)
        self.assertAlmostEqual(result["scale"], 0.2)
        case["sizes"].reverse()
        self.assertEqual(projection.fit(case), dict(result, views=result["views"][::-1]))

    def test_reference_binds_on_moving_face_plane(self):
        case = fit_fixture()
        case["face"]["radius"] = 3.4
        case["reference"][1] = -3.6
        result = projection.fit(case)
        # Face-plane ray distance is 1.2 + 0.36*s, face radius is 3.4*s.
        self.assertAlmostEqual(result["scale"], 1.2/(3.4-0.36), delta=2e-6)
        self.assertFalse(result["views"][0]["face"]["withinRadius"])
        larger = apply_fit(case, dict(result, scale=result["scale"]+1e-5))
        self.assertTrue(projection.analyze(larger)["views"][0]["face"]["withinRadius"])

    def test_unsupported_alignment_and_invisible_reference(self):
        case = fit_fixture()
        for change in (
            {"ring": dict(center=[0, 0, 5], radius=3)},
            {"face": dict(center=[1, 0, 5], radius=2)},
            {"reference": [0, 1, 6]}, {"reference": [0, 15, 0]},
            {key: dict(case[key], center=[0, -4, case[key]["center"][2]])
             for key in ("face", "ring", "press")},
        ):
            with self.assertRaisesRegex(ValueError, "^FIT_GEOMETRY$"):
                projection.fit(dict(case, **change))

    def test_tiny_target_and_unrecoverable_threshold(self):
        case = fit_fixture()
        for change in ({"sizes": [[1366, 100], [1920, 1080]]}, {"deadRadius": 2.45}):
            with self.assertRaisesRegex(ValueError, "^FIT_TARGET$"):
                projection.fit(dict(case, **change))
        with self.assertRaisesRegex(ValueError, "^FIT_INVERSE$"):
            projection.fit(dict(case, deadRadius=1e-13))

    def test_fit_cli_is_explicit_and_redacted(self):
        case = fit_fixture()
        for data, args, expected in (
            (case, ["--fit"], projection.fit(case)),
            (case, [], projection.analyze(case)),
            (dict(case, private="NEVER_ECHO"), ["--fit"], {"code": "PROJECTION_INPUT"}),
            (case, ["--fit", "--other"], {"code": "PROJECTION_INPUT"}),
            (fixture(), ["--fit"], {"code": "FIT_GEOMETRY"}),
            (dict(case, deadRadius=2.45), ["--fit"], {"code": "FIT_TARGET"}),
        ):
            cmd = [sys.executable, "-IB", projection.__file__, *args]
            proc = subprocess.run(cmd, input=json.dumps(data), capture_output=True, text=True,
                                  timeout=5, env={})
            self.assertEqual(proc.returncode, 2 if "code" in expected else 0)
            self.assertEqual(proc.stderr, "")
            self.assertNotRegex(proc.stdout, "NEVER_ECHO|position|camera|deadRadius|center")
            self.assertEqual(json.loads(proc.stdout), expected)


class Front(unittest.TestCase):
    clearance = dict(frontZ=4, halfDepth=1)

    def test_public_transform_moves_all_four_circles_without_changing_fit(self):
        for face_z in (3, 4, 5):
            spec = fit_fixture()
            spec["face"]["center"][2] = face_z
            original = copy.deepcopy(spec)
            bound = dict(self.clearance)
            base = projection.fit(spec)
            out = projection.front(spec, bound)
            self.assertEqual(spec, original)
            self.assertEqual(bound, self.clearance)
            self.assertEqual(out, projection.front(spec, bound))
            self.assertEqual(set(out), set(base) | {"forward", "clearance"})
            self.assertEqual(out["status"], "static")
            self.assertFalse(out["executed"] or out["accepted"])
            self.assertEqual(out["scale"], 0.75*base["scale"])
            self.assertAlmostEqual(out["down"], 2.52)
            self.assertEqual(out["forward"], 1.5)
            self.assertAlmostEqual(out["clearance"], 1.5-out["scale"])
            # Reconstruct solely from the three published transform scalars.
            moved = apply_fit(spec, out)
            for key in ("face", "press", "ring"):
                moved[key]["center"][2] += out["forward"]
            self.assertEqual(moved["camera"], spec["camera"])
            self.assertEqual(moved["reference"], spec["reference"])
            self.assertEqual(projection.analyze(moved)["views"], out["views"])
            self.assertEqual(out["views"], base["views"])
            self.assertLess(max(out["inverse"].values()), 1e-12)
            for key in ("minWidthPx", "minHeightPx", "minTravelPx"):
                self.assertAlmostEqual(out[key], base[key])
            self.assertEqual(base, projection.fit(spec))

    def test_pitched_camera_can_require_negative_down(self):
        spec = fit_fixture()
        spec["camera"].update(position=[7, 5, 10], target=[7, 3, 0])
        for key in ("face", "press", "ring"):
            spec[key]["center"][0] = 7
        spec["reference"][0] = 7
        base = projection.fit(spec)
        out = projection.front(spec, self.clearance)
        self.assertGreater(base["down"], 0)
        self.assertLess(out["down"], 0)
        self.assertEqual(out["views"], base["views"])
        self.assertLess(max(out["inverse"].values()), 1e-12)
        before, after = apply_fit(spec, base), apply_fit(spec, out)
        # Independent camera projection for aim (0, -1, -5), world Y up.
        def pixel(center, radius, theta, width, height):
            x = center[0]-7+radius*math.cos(theta)
            y = center[1]-5+radius*math.sin(theta)
            z = center[2]-10
            d = -y-5*z
            return (width/2+height*math.sqrt(26)*x/(2*d),
                    height/2-height*(5*y-z)/(2*d))

        for key in ("face", "press", "ring"):
            after[key]["center"][2] += out["forward"]
        for key in ("face", "press", "ring", "dead"):
            name = "press" if key == "dead" else key
            for width, height in spec["sizes"]:
                for j in range(128):
                    pair = [pixel(layout[name]["center"],
                                  layout["deadRadius"] if key == "dead" else layout[key]["radius"],
                                  math.tau*j/128, width, height) for layout in (before, after)]
                    self.assertLess(math.dist(*pair), 1e-9)
        spec["sizes"].reverse()
        self.assertEqual(projection.front(spec, self.clearance),
                         dict(out, views=out["views"][::-1]))

    def test_clearance_encloses_the_face_and_rejects_tangency(self):
        spec = fit_fixture()
        for z in (3, 5):
            spec["face"]["center"][2] = z
            with self.assertRaisesRegex(ValueError, "^FRONT_CLEARANCE$"):
                projection.front(spec, dict(self.clearance, halfDepth=0.99))
        out = projection.front(spec, self.clearance)
        rear = 4 + out["forward"] - out["scale"]
        for front_z in (rear, rear+0.001, math.nextafter(rear, -math.inf)):
            with self.assertRaisesRegex(ValueError, "^FRONT_CLEARANCE$"):
                projection.front(spec, dict(self.clearance, frontZ=front_z))
        gap = projection.front(spec, dict(self.clearance, frontZ=rear-0.001))
        self.assertAlmostEqual(gap["clearance"], 0.001)

    def test_clipping_tests_full_thickness_even_when_disks_are_visible(self):
        for clip, depth, half in (("near", 3.5, 2), ("far", 7.2, 5.5)):
            spec = fit_fixture()
            spec["camera"][clip] = depth
            spec["reference"][2] = 3
            self.assertTrue(projection.front(spec, self.clearance)["forward"] > 0)
            with self.assertRaisesRegex(ValueError, "^FRONT_CLIP$"):
                projection.front(spec, dict(frontZ=2, halfDepth=half))

    def test_rejects_off_axis_backwards_and_unusable_inputs(self):
        for variant in ("eye", "target", "group", "backwards"):
            spec = fit_fixture()
            if variant == "eye":
                spec["camera"]["position"][0] = 0.1
            if variant == "target":
                spec["camera"]["target"][0] = 0.1
            if variant == "group":
                for key in ("face", "press", "ring"):
                    spec[key]["center"][0] = 0.1
            if variant == "backwards":
                spec["camera"]["position"][2] *= -1
                for key in ("face", "press", "ring"):
                    spec[key]["center"][2] *= -1
            projection.fit(spec)
            with self.assertRaisesRegex(ValueError, "^FIT_GEOMETRY$"):
                projection.front(spec, self.clearance)
        for dead, code in ((2.45, "FIT_TARGET"), (1e-13, "FIT_INVERSE")):
            with self.assertRaisesRegex(ValueError, "^"+code+"$"):
                projection.front(dict(fit_fixture(), deadRadius=dead), self.clearance)
        # The original depth is exact. Three quarters of it cannot be represented
        # at this large world offset without a measurable change in projection.
        spec = fit_fixture()
        z = 1_000_000
        u = 4097*math.ulp(z)
        spec["camera"].update(position=[0, 0, z], target=[0, 0, z-100*u], near=1e-6, far=1)
        spec["reference"] = [0, 0, z-60*u]
        spec["deadRadius"] = u
        for key in ("face", "ring", "press"):
            spec[key].update(center=[0, -14*u, z-25*u], radius=2*spec[key]["radius"]*u)
        self.assertEqual(projection.fit(spec)["scale"], 1.0)
        with self.assertRaisesRegex(ValueError, "^FRONT_PROJECTION$"):
            projection.front(spec, dict(frontZ=z-1, halfDepth=u))

    def test_closed_numeric_domain(self):
        for invalid in (None, {}, {"halfDepth": 1}, {"frontZ": 1},
                        dict(self.clearance, forward=1), dict(self.clearance, k=0.75)):
            with self.assertRaisesRegex(ValueError, "^PROJECTION_INPUT$"):
                projection.front(fit_fixture(), invalid)
        for key in self.clearance:
            for value in (False, True, None, "1", math.inf, -math.inf, math.nan, 1_000_001):
                with self.assertRaisesRegex(ValueError, "^PROJECTION_INPUT$"):
                    projection.front(fit_fixture(), dict(self.clearance, **{key: value}))
        for value in (0, -1):
            with self.assertRaisesRegex(ValueError, "^PROJECTION_INPUT$"):
                projection.front(fit_fixture(), dict(self.clearance, halfDepth=value))

    def test_front_cli_rejects_overrides_duplicates_and_input_disclosure(self):
        spec = fit_fixture()
        request = dict(projection=spec, clearance=self.clearance)
        body = json.dumps(request)
        for args, payload, error in (
            (["--front"], body, None),
            ([], body, "PROJECTION_INPUT"),
            (["--fit"], body, "PROJECTION_INPUT"),
            (["--front", "--fit"], body, "PROJECTION_INPUT"),
            (["--front"], json.dumps(spec), "PROJECTION_INPUT"),
            (["--front"], json.dumps(dict(request, down="NEVER_ECHO")), "PROJECTION_INPUT"),
            (["--front"], body.replace('"frontZ":', '"frontZ":1,"frontZ":'), "PROJECTION_INPUT"),
            (["--front"], body + " "*4096, "PROJECTION_INPUT"),
            (["--front"], body.replace('"frontZ": 4', '"frontZ": 5'), "FRONT_CLEARANCE"),
        ):
            proc = subprocess.run([sys.executable, "-IB", projection.__file__, *args],
                                  input=payload, capture_output=True, text=True, env={}, timeout=5)
            self.assertEqual(proc.returncode, 2 if error else 0)
            self.assertEqual(proc.stderr, "")
            self.assertNotRegex(proc.stdout, "NEVER_ECHO|position|camera|frontZ|halfDepth|center")
            expected = {"code": error} if error else projection.front(spec, self.clearance)
            self.assertEqual(json.loads(proc.stdout), expected)


if __name__ == "__main__":
    unittest.main()
