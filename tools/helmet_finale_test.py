"""Recompute a single synthetic source chain and inspect its offline four-chapter archive."""

import base64
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book as book  # noqa: E402
import helmet_finale as finale  # noqa: E402
import helmet_finale_material_test as swatches  # noqa: E402
import helmet_finale_plan as route  # noqa: E402
import helmet_orbit_test as prior  # noqa: E402

h = book.h
_SAMPLE = """
import {linkFixture} from './tools/helmet-finale-fixture.mjs';
import {analyze} from './tools/helmet-finale.mjs';
const {scope}=linkFixture();
process.stdout.write(JSON.stringify({scope,proof:analyze(scope).proof}));
"""


def fixture():
    data = prior.fixture()
    example = subprocess.run(
        [h.lab.node(h.lab.ROOT), "--input-type=module", "--max-old-space-size=512", "-"],
        input=_SAMPLE.encode(), cwd=h.lab.ROOT, stdout=subprocess.PIPE,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"}, check=True, timeout=40)
    request = json.loads(example.stdout, object_pairs_hook=h.unique)
    scope = request["scope"]
    nested = scope["scope"]
    data["second"].update(data=nested["data"], isolation=nested["isolation"])
    data["third"].update(orbit=nested["orbit"], proof=scope["proof"])
    part = swatches._fixture()[0]["fourth"]
    part.update({k: scope[k] for k in ("finale", "notice", "phrase")}, proof=request["proof"])
    chapter = part["chapter"]
    dish = chapter["target"] = chapter.pop("plate")
    dish["frames"] = dish.pop("steps")
    # Fourth independent lossless 16x16 swatch, RGB (55,100,148).
    part["images"][0] = "UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAdQst6Usv+BiOh/AAA="
    part["assets"][0]["sha256"] = h.sha(base64.b64decode(part["images"][0]))
    for i, k, j in ((1, "second", 7), (7, "first", 9)):
        part["images"][i] = data[k]["images"][j]
        row = data[k]["assets"][j]
        part["assets"][i].update({name: row[name] for name in ("bytes", "sha256", "origin")})
    data["fourth"] = part
    data["plans"] = route.plans([[s for s in p["steps"] if s["action"] == "drag"][:3]
                                 for p in data["plans"]])
    return data


class RoundTrip(unittest.TestCase):
    def test_join_and_view_admission(self):
        req = fixture()
        route.validate(req["plans"])
        files, digest, size = finale.assemble(req)
        self.assertEqual(len(files), 34)
        self.assertEqual(len({h.sha(data) for data in files.values()}), 34)
        blob = h.archive.package(files)
        self.assertEqual((len(blob), h.sha(blob)), (size, digest))
        self.assertEqual(h.archive.verify_package(blob), files)
        js = files["maoe-book.js"]
        self.assertNotIn(b"DISCARDED_START", js)
        self.assertNotIn(b"NO_LOOKUP", js)
        self.assertIn(b"function __maoeFinale(", js)
        for i, plan in enumerate(req["plans"]):
            self.assertEqual(h.browser._check_book_view(plan, files), bool(i))
        changed = dict(files)
        changed["unknown.png"] = changed.pop("d5.png")
        with self.assertRaises(ValueError):
            h.browser._check_book_view(req["plans"][1], changed)


if __name__ == "__main__":
    unittest.main()
