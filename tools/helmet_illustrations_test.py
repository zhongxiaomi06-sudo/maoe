"""Synthetic static projection, isolated from both archives and real game material."""

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_atlas_png_test as images  # noqa: E402
import helmet_illustrations as art  # noqa: E402
import helmet_physics_inputs_test as pins  # noqa: E402
import helmet_track_test as track  # noqa: E402

RENDER = """
import type {Frames} from "./assets"
import type {State} from "../types"
import {TABLE1, TABLE2} from "../setup/levels"
import {HEIGHT, step, init, reset, type Extra} from "../engine/step"
let frames: Frames | undefined
export function bind(v:Frames){frames=v}
export function paint(ctx:any,state:State,hold=false,mode="run",height=HEIGHT){
  ctx.drawImage(frames.f1,0,0);
  return [hold, mode, height, TABLE1.value, TABLE2.value, state, step, init, reset];
}
"""


def sample():
    rows, blobs = images.fixture()
    names = [f"f{i}" for i in range(24)]
    declarations = []
    for i, name in enumerate(names):
        path = f"./tiles/image{i}." + ("png" if i < 22 else "jpg")
        if i < 22:
            rows[i][0] = h.sha(path.encode())
        declarations.append(f'import {name} from "{path}";')
    source = "\n".join(declarations + [
        "export const sheet={" + ",".join(names[:21]) + "} as const;",
        "export const page={sky:f21,f1,home:f22,cover:f23};",
        "export async function load(){throw Error('must not run')}",
    ])
    return dict(path="paint/scene.ts", source=RENDER, sha256=h.sha(RENDER.encode()),
                resources=source, resourceSha256=h.sha(source.encode()), rows=rows,
                images=[base64.b64encode(blob).decode() for blob in blobs])


class Art(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Path(folder.name).resolve()
        baseline = pins.fixture(self.store, b"""export const HEIGHT=515;
            export function step(){} export function init(){} export function reset(){}""")
        self.old = track.request(baseline, track.runner.PLAN)
        self.extra = sample()

    def inspect(self):
        return art.inspect(self.store, {**self.old, "drawing": self.extra})

    def test_height_requires_matching_exported_constant(self):
        for declaration in ("const HEIGHT=500", "let HEIGHT=515", "const HEIGHT=515-1"):
            with self.subTest(declaration=declaration), tempfile.TemporaryDirectory() as temp:
                store = Path(temp).resolve()
                core = (f"export {declaration}; export function step(){{}} "
                        "export function init(){} export function reset(){}")
                old = track.request(pins.fixture(store, core.encode()), track.runner.PLAN)
                with self.assertRaisesRegex(ValueError, "ATLAS_HEIGHT"):
                    art.inspect(store, {**old, "drawing": self.extra})

    def test_projection(self):
        old = h.canonical(self.old)
        actual = self.inspect()
        self.assertEqual(actual["original"], self.old["runner"]["expected"])
        self.assertEqual(actual["images"], 22)
        self.assertNotEqual(actual["linked"], actual["original"])
        self.assertEqual(actual["status"], "static")
        self.assertFalse(actual["executed"] or actual["accepted"] or actual["runnable"])
        self.assertNotIn("script", actual)
        self.assertNotIn('"f21"', json.dumps(actual))
        self.assertNotIn(self.extra["path"], json.dumps(actual))
        self.assertEqual(old, h.canonical(self.old))

    def test_seal_includes_untranspiled_input(self):
        a = self.inspect()
        self.extra["source"] += " \n"
        self.extra["sha256"] = h.sha(self.extra["source"].encode())
        b = self.inspect()
        self.assertEqual(a["linked"], b["linked"])
        self.assertNotEqual(a["proof"], b["proof"])

    def test_preserve_pins_and_order(self):
        self.extra["rows"].reverse()
        self.extra["images"].reverse()
        with self.assertRaises(ValueError):
            self.inspect()
        self.extra = sample()
        self.extra["rows"][0], self.extra["rows"][1] = self.extra["rows"][1], self.extra["rows"][0]
        self.extra["images"][0], self.extra["images"][1] = (
            self.extra["images"][1], self.extra["images"][0])
        with self.assertRaisesRegex(ValueError, "ATLAS"):
            self.inspect()

    def test_stale_source_hash(self):
        self.extra["source"] += " "
        with self.assertRaisesRegex(ValueError, "ATLAS_HASH"):
            self.inspect()

    def test_missing_import_and_incompatible_role(self):
        for source, code in ((RENDER.replace("step, init", "missing, init"), "EXPORT"),
                             (RENDER.replace("TABLE1, TABLE2", "TABLE1, TABLE1 as TABLE2"),
                              "ATLAS_IMPORT"),
                             (RENDER+'\nexport * from "../engine/step"', "ATLAS_EXPORTS"),
                             (RENDER.replace("height=HEIGHT", "height=state"), "ATLAS_PARAMETERS"),
                             (RENDER.replace("hold=false", "HEIGHT=false"), "ATLAS_PARAMETERS"),
                             (RENDER.replace("frames=v", "frames=undefined"), "ATLAS_BIND"),
                             (RENDER.replace("frames.f1", "frames.f21"), "ATLAS_KEY"),
                             (RENDER.replace("frames.f1", "frames[mode]"), "ATLAS_RECEIVER"),
                             (RENDER.replace("ctx.drawImage", "const frames=state;ctx.drawImage"),
                              "ATLAS_RECEIVER"),
                             (RENDER.replace("height=HEIGHT", "height=1"), "ATLAS_PARAMETERS")):
            self.extra.update(source=source, sha256=h.sha(source.encode()))
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                self.inspect()


if __name__ == "__main__":
    unittest.main()
