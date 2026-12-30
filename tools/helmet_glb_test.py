"""Tiny synthetic GLB integrations. No real models, external files, or rendering."""

import base64
import copy
import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_glb as glb  # noqa: E402


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def triangle(span=1, *, mutate=None, indices=(0, 1, 2), duplicate=False):
    # Nine float32 coordinates followed by tightly packed uint16 indices.
    # The unpadded buffer length intentionally excludes the BIN padding.
    positions = struct.pack("<9f", 0, 0, 0, span, 0, 0, 0, 1, 0)
    faces = struct.pack(f"<{len(indices)}H", *indices)
    payload = positions + faces
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "buffers": [{"byteLength": len(payload)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": len(faces), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "byteOffset": 0, "componentType": 5126, "type": "VEC3",
             "count": 3, "min": [0, 0, 0], "max": [span, 1, 0]},
            {"bufferView": 1, "byteOffset": 0, "componentType": 5123, "type": "SCALAR",
             "count": len(indices), "min": [min(indices)], "max": [max(indices)]},
        ],
    }
    if mutate:
        mutate(doc)
    text = canonical(doc)
    if duplicate:
        # Same decoded name and same value, hidden inside a nested object.
        text = text.replace(b'"mesh":0', b'"m\\u0065sh":0,"mesh":0')
    text += b" " * (-len(text) % 4)
    payload += b"\0" * (-len(payload) % 4)
    blob = (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(payload))
            + struct.pack("<I4s", len(text), b"JSON") + text
            + struct.pack("<I4s", len(payload), b"BIN\0") + payload)
    profile = dict(bytes=len(blob), jsonBytes=len(text), binBytes=len(payload),
                   nodes=1, meshes=1, views=2, accessors=2, vertices=3, indices=len(indices),
                   skins=0, joints=0, images=0, strided=0, channels=0)
    return blob, profile


def request(blobs):
    return dict(sha256=[digest(b) for b in blobs],
                models=[base64.b64encode(b).decode("ascii") for b in blobs])


def changed(blob, at, value):
    return blob[:at] + value + blob[at + len(value):]


class GlbTest(unittest.TestCase):
    def setUp(self):
        self.one, self.two = triangle(), triangle(12345)
        self.profiles = (self.one[1], self.two[1])
        self.req = request([self.one[0], self.two[0]])

    def reject(self, blob, profile, pin=None):
        # Recompute the digest for malformed cases so an unrelated digest
        # failure cannot hide a missed structural check.
        with self.assertRaises(ValueError):
            glb.inspect_model(blob, digest(blob) if pin is None else pin, profile)

    def test_two_small_static_models_and_ordered_proof(self):
        self.assertIsInstance(glb.PROFILES, tuple)
        self.assertNotEqual(self.one[1]["bytes"], self.two[1]["bytes"])
        original = copy.deepcopy(self.req)
        for blob, profile in (self.one, self.two):
            stats = glb.inspect_model(blob, digest(blob), profile)
            expected = dict(profile, roots=1, reachable=1, instances=1, primitives=1,
                            triangles=1, degenerate=0, skinned=0)
            for field, value in expected.items():
                self.assertIs(type(stats[field]), int)
                self.assertEqual(stats[field], value)
        with patch.object(glb, "PROFILES", self.profiles):
            result = glb.verify(self.req)
        self.assertEqual(self.req, original)
        models = result["models"]
        stats = [glb.inspect_model(b, digest(b), p) for b, p in (self.one, self.two)]
        self.assertEqual(models, stats)
        proof = digest(canonical(["scene-glb", 1, original["sha256"], models]))
        self.assertEqual(result, dict(status="static", models=models, proof=proof,
                                     executed=False, accepted=False))
        self.assertIs(result["executed"], False)
        self.assertIs(result["accepted"], False)

    def test_mixed_faces_and_explicit_vertex_stride(self):
        blob, profile = triangle(
            indices=(0, 1, 2, 1, 1, 2),
            mutate=lambda d: d["bufferViews"][0].update(byteStride=12),
        )
        profile["strided"] = 1
        stats = glb.inspect_model(blob, digest(blob), profile)
        self.assertEqual((stats["triangles"], stats["degenerate"], stats["strided"]), (2, 1, 1))

    def test_seals_and_individual_profile_fields(self):
        blob, profile = self.one
        self.reject(blob, profile, digest(self.two[0]))
        for key, value in profile.items():
            with self.subTest(field=key):
                self.reject(blob, {**profile, key: value + 1})

    def test_header_chunk_lengths_order_and_padding(self):
        blob, profile = self.one
        second = 20 + profile["jsonBytes"]
        self.assertEqual(blob[-2:], b"\0\0")
        for name, offset, replacement in [
            ("magic", 0, b"TEST"),
            ("version", 4, struct.pack("<I", 1)),
            ("length", 8, struct.pack("<I", len(blob) - 4)),
            ("json-length", 12, struct.pack("<I", profile["jsonBytes"] - 1)),
            ("json-kind", 16, b"BIN\0"),
            ("utf8", 21, b"\xff"),
            ("bin-length", second, struct.pack("<I", profile["binBytes"] - 4)),
            ("bin-kind", second + 4, b"JSON"),
            ("bin-padding", len(blob) - 1, b"!"),
        ]:
            with self.subTest(name=name):
                self.reject(changed(blob, offset, replacement), profile)

    def test_nested_duplicate_and_uri_are_not_self_contained(self):
        dup = triangle(duplicate=True)
        self.assertIn(b'"m\\u0065sh":0,"mesh":0', dup[0])
        self.reject(*dup)
        for uri in ("outside.bin", "data:application/octet-stream;base64,AAAA"):
            with self.subTest(uri=uri):
                self.reject(*triangle(mutate=lambda d: d["buffers"][0].update(uri=uri)))

    def test_scene_ownership_and_view_ranges(self):
        for name, mutate in [
            ("scene-index", lambda d: d.update(scene=1)),
            ("root", lambda d: d["scenes"][0].update(nodes=[1])),
            ("cycle", lambda d: d["nodes"][0].update(children=[0])),
            ("missing-mesh", lambda d: d["nodes"][0].update(mesh=1)),
            ("sparse", lambda d: d["accessors"][0].update(sparse={})),
            ("normalized", lambda d: d["accessors"][0].update(normalized=True)),
            ("max", lambda d: d["accessors"][0].update(max=[1, 1, 1])),
            ("min", lambda d: d["accessors"][1].update(min=[1])),
            ("view", lambda d: d["bufferViews"][1].update(byteOffset=40)),
            ("accessor", lambda d: d["accessors"][0].update(byteOffset=4)),
            ("mode", lambda d: d["meshes"][0]["primitives"][0].update(mode=1)),
        ]:
            with self.subTest(name=name):
                self.reject(*triangle(mutate=mutate))

    def test_bad_geometry_with_matching_digest_and_chunk_sizes(self):
        blob, profile = self.one
        start = 28 + profile["jsonBytes"]
        for n in (float("inf"), float("nan")):
            with self.subTest(nonfinite=repr(n)):
                self.reject(changed(blob, start, struct.pack("<f", n)), profile)
        self.reject(*triangle(indices=(0, 1, 3)))
        self.reject(*triangle(indices=(0, 0, 0)))
        self.reject(*triangle(span=0))

    def test_top_level_wrong_inputs_and_replacement(self):
        hashes, models = self.req["sha256"], self.req["models"]
        bad = [None, [], {}, dict(self.req, extra=1), dict(models=models), dict(sha256=hashes),
               dict(self.req, sha256=hashes[::-1]), dict(self.req, models=models[::-1]),
               dict(sha256=hashes[::-1], models=models[::-1]),
               dict(self.req, sha256=[hashes[0]] * 2),
               dict(self.req, models=[models[0]] * 2),
               dict(self.req, sha256=["0" * 64, hashes[1]]),
               dict(self.req, models=[models[0] + "\n", models[1]]),
               dict(self.req, models=["!" + models[0][1:], models[1]]),
               dict(self.req, models=[None, models[1]]),
               dict(self.req, models=models[:1]), dict(self.req, models=models + models[:1])]
        with patch.object(glb, "PROFILES", self.profiles):
            for i, req in enumerate(bad):
                with self.subTest(case=i), self.assertRaises(ValueError):
                    glb.verify(req)
        # Identical content must fail even when both mock profiles fit.
        same = (self.one[1], self.one[1])
        with patch.object(glb, "PROFILES", same), self.assertRaises(ValueError):
            glb.verify(request([self.one[0]] * 2))

    def test_real_cli_fails_closed_without_disclosing_input(self):
        # No patches in the child. The tiny fixtures do not fit production profiles.
        marker = b"PRIVATE_SYNTHETIC_GLB"
        wire = canonical(self.req)
        for raw in (wire, b'{"unknown":"' + marker + b'"}',
                    b'{"models":"' + marker + b'",' + wire[1:]):
            run = subprocess.run(
                [sys.executable, "-IB", str(Path(glb.__file__).resolve())],
                input=raw, capture_output=True, check=False, timeout=15,
                cwd="/", env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stderr, b"")
            self.assertNotIn(marker, run.stdout)
            for item in self.req["models"] + self.req["sha256"]:
                self.assertNotIn(item.encode(), run.stdout)
            reply = json.loads(run.stdout)
            self.assertEqual(reply["status"], "blocked")
            self.assertRegex(reply["code"], r"^[A-Z][A-Z0-9_]{1,63}$")
            self.assertLessEqual(reply.keys(), {"status", "code", "executed", "accepted"})
            self.assertIs(reply.get("executed", False), False)
            self.assertIs(reply.get("accepted", False), False)


if __name__ == "__main__":
    unittest.main()
