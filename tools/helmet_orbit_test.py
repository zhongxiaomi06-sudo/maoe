"""Offline three-chapter handoff on synthetic controllers and solid swatches."""

import base64
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book as book  # noqa: E402
import helmet_orbit_plan as route  # noqa: E402
from helmet_book_fixture import fixture as pair  # noqa: E402
from helmet_collection_fixture import _png  # noqa: E402

h = book.h
# Lossless 16x16 WebP, RGB (28,64,112). All other new swatches use the PNG helper.
_BACKGROUND = "UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAdQoHIUrv+BiOh/AAA="
_RGB = {"c1.png": "f79947", "c2.png": "91301e", "c3.png": "f1d851", "c4.png": "53b172",
        "c5.png": "df5248", "c7.png": "aa8963", "c8.png": "74aecd"}
_SHARED = {"a5.png": 5, "a7.png": 7, "a9.webp": 9}
_SAMPLE = """
import {example} from "./tools/helmet-orbit-fixture.mjs";
import {analyze} from "./tools/helmet-orbit.mjs";
const data=example();
process.stdout.write(JSON.stringify({...data,proof:analyze(data.scope).proof}));
"""


def _swatches(first, names):
    # Keep the repeated stamp untouched. Put the original synthetic WebP in
    # position zero and its previous PNG at five in this request alone.
    rows, images = first["assets"], first["images"]
    rows[0], rows[5] = dict(rows[5], key="a0.webp"), dict(rows[0], key="a5.png")
    images[0], images[5] = images[5], images[0]
    first["chapter"]["back"] = rows[0]["key"]
    first["chapter"]["items"][2]["src"] = rows[5]["key"]
    result, values = [], []
    for key in names:
        if key in _SHARED:
            index = _SHARED[key]
            row, encoded = rows[index].copy(), images[index]
        else:
            raw = base64.b64decode(_BACKGROUND, validate=True) if key == "c0.webp" else _png(_RGB[key])
            row = dict(key=key, origin=h.sha(key.encode()), sha256=h.sha(raw), bytes=len(raw))
            encoded = base64.b64encode(raw).decode("ascii")
        result.append(dict(row, width=16, height=16))
        values.append(encoded)
    return result, values


def fixture():
    req = pair()
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute(), "RUNTIME")
    sample = subprocess.run(
        [engine, "--input-type=module", "--max-old-space-size=512", "-"],
        input=_SAMPLE.encode("ascii"), cwd=h.lab.ROOT, stdout=subprocess.PIPE,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, check=True, timeout=40)
    data = json.loads(sample.stdout, object_pairs_hook=h.unique)
    scope = data["scope"]
    req["second"].update(data=scope["data"], isolation=scope["isolation"])
    assets, images = _swatches(req["first"], data["local"])
    req["third"] = dict(orbit=scope["orbit"], proof=data["proof"], chapter=data["chapter"],
                        fixed=data["fixed"], assets=assets, images=images,
                        words=["绕圈练习", "两次移动可以逐步点亮色块。", "按住移动，松开暂停。", "色块已点亮"])
    req["plans"] = route.plans([[s for s in plan["steps"] if s["action"] == "drag"][:3]
                                for plan in req["plans"]])
    return req


class OrbitHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import helmet_orbit

        cls.orbit = helmet_orbit
        cls.request = fixture()
        first, second = cls.request["first"], cls.request["second"]
        cls.base = {**book.c.material(first), **book.heat.material(book.join_art(first, second))}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.online = 0

    def send(self, **changes):
        def pipe(orders, online):
            self.assertEqual(orders, [])
            self.online += int(online)
            return dict(binding="2"*64, patches=[])

        return book.handoff(self.store, "sample", "1"*40, dict(self.request, **changes),
                            lambda: None, pipe)

    def test_all_eleven_origins_and_bytes(self):
        first, third = self.request["first"], self.request["third"]
        old = {r["origin"]: r["sha256"] for k in ("first", "second")
               for r in self.request[k]["assets"]}
        self.assertEqual((len(old), len(self.base)), (17, 17))
        extra = self.orbit.material(self.request, self.base)
        self.assertEqual(set(extra), {"c0.webp", *_RGB})
        self.assertEqual(len({*old.values(), *map(h.sha, extra.values())}), 25)
        self.assertEqual([row["key"] for row in third["assets"]], list(self.orbit.KEYS))
        for row, value in zip(third["assets"], third["images"], strict=True):
            key = row["key"]
            raw = base64.b64decode(value, validate=True)
            self.assertEqual((row["sha256"], row["bytes"]), (h.sha(raw), len(raw)))
            if key in _SHARED:
                source = first["assets"][_SHARED[key]]
                self.assertEqual(row, dict(source, width=16, height=16))
                self.assertEqual(raw, self.base[key])
                self.assertEqual(row["sha256"], old[row["origin"]])
            else:
                self.assertNotIn(row["origin"], old)
                self.assertEqual(raw, extra[key])

    def test_reject_changed_or_relabelled_art(self):
        def reject(data, code):
            with self.assertRaisesRegex(ValueError, "^ORBIT_" + code + "$"):
                self.orbit.material(dict(self.request, third=data), self.base)

        original = self.request["third"]
        for i, name in enumerate(self.orbit.KEYS):
            with self.subTest(key=name):
                changed = copy.deepcopy(original)
                row = changed["assets"][i]
                row["bytes"] += 1
                reject(changed, "BYTES")
                row["bytes"] -= 1
                row["origin"] = ("3"*64 if name in _SHARED else
                                 self.request["first"]["assets"][0]["origin"])
                reject(changed, "SHARED")
        changed = copy.deepcopy(original)
        changed["assets"][6]["key"] = "c6.png"
        reject(changed, "NAME")
        changed = copy.deepcopy(original)
        changed["assets"][1]["width"] += 1
        reject(changed, "PNG")
        changed = copy.deepcopy(original)
        changed["assets"][2]["origin"] = original["assets"][1]["origin"]
        reject(changed, "DUPLICATE")
        # The digest and the encoded bytes agree but belong to a different row.
        changed = copy.deepcopy(original)
        changed["images"][6] = self.request["first"]["images"][1]
        source = self.request["first"]["assets"][1]
        changed["assets"][6].update(sha256=source["sha256"], bytes=source["bytes"])
        reject(changed, "SHARED")

    def test_reject_wrong_scope_before_launch(self):
        part = self.request["third"]
        for key, value, reason in [
            ("fixed", part["fixed"][:2], "FIXED"),
            ("words", ["<img>", *part["words"][1:]], "WORDS"),
            ("chapter", dict(part["chapter"], alias="c1.png"), "COUNT"),
            ("chapter", dict(part["chapter"], constructor=True), "FIELDS"),
            ("chapter", dict(part["chapter"], path="../other.png"), "VALUE"),
            ("chapter", dict(part["chapter"], items=part["chapter"]["items"][:3]), "LIST"),
            ("extra", None, "INPUT"),
        ]:
            with self.subTest(key=key, reason=reason), self.assertRaisesRegex(
                    ValueError, "^ORBIT_" + reason + "$"):
                self.orbit.material(dict(self.request, third=dict(part, **{key: value})), self.base)
        with patch.object(h.browser, "observe_desktop") as driver:
            for altered in (dict(part, proof="0"*64), dict(part, fixed=part["fixed"][::-1])):
                with self.assertRaisesRegex(ValueError, "^ORBIT_"):
                    self.orbit.presentation(dict(self.request, third=altered))
            with self.assertRaisesRegex(ValueError, "ORBIT_PLAN"):
                self.send(plans=self.request["plans"][:1])
            driver.assert_not_called()
        self.assertEqual(self.online, 0)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_three_chapters_pause_restart_reread_and_audit(self):
        before = h.canonical(self.request)
        preview = self.send()
        self.assertEqual((preview["status"], preview["files"], preview["executed"]),
                         ("preview", 28, False))
        self.assertEqual(list(self.store.iterdir()), [])
        seal = preview["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]])
        self.assertTrue(result["verified"] and result["current"] and result["privateOnly"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertEqual(result["zip"], preview["zip"])
        self.assertEqual(len(result["views"]), 2)
        for plan, view in zip(self.request["plans"], result["views"], strict=True):
            with self.subTest(width=plan["width"]):
                self.assertEqual(len(plan["steps"]), 60)
                self.assertEqual([view[k] for k in ("frames", "actions", "assertions")],
                                 [61, 32, 15])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        path = self.store / "helmet" / "books" / seal
        self.assertEqual(len(list(path.glob("view-*.png"))), 122)
        self.assertEqual(self.online, 1)
        self.assertEqual(h.canonical(self.request), before)


if __name__ == "__main__":
    unittest.main()
