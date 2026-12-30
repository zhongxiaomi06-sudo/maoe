"""Run the real pinned linkage on inert synthetic module inputs."""

import asyncio
import hashlib
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_soil_map as surface  # noqa: E402
from helmet_soil_map_fixture import fixture, sha  # noqa: E402


@unittest.skipUnless(os.environ.get("MAOE_PINNED_LIBRARY"), "three fixture directory required")
class Compiled(unittest.TestCase):
    def test_real_library(self):
        world, data = fixture()
        body, binding, library = surface._compile(world, data)
        self.assertEqual(len(binding), 64)
        self.assertEqual(len(library), 64)
        self.assertNotIn(b"must not execute", body)
        self.assertNotIn(b"Object.defineProperties(globalThis,{MAOECore:", body)
        self.assertEqual(body.count(b"globalThis.__maoeSurfaceBind("), 1)
        result = asyncio.run(surface.probe.run(body, hashlib.sha256(body).hexdigest()))
        surface.probe.validate(result)
        values = bytes(range(256))
        expected = b"".join(bytes([v, 0, 0, 255]) for v in values) * 100
        self.assertEqual(result["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual(result["channels"], 1)
        self.assertEqual(result["side"], 160)

    def test_rejected_profiles(self):
        world, data = fixture()
        name = data["entry"]
        head = data["files"][name]
        for old, new, err in (
                ("./values", "./table", "SURFACE_EDGE"),
                ("import {next,", "import {", "SURFACE_GRAPH"),
                ("DataTexture(buf,n,n", "DataTexture(buf,n,n+1", "SURFACE_CONSTRUCTOR"),
                ("make()", "make(key)", "SURFACE_ENTRY"),
                ("return obj", "T.Scene;return obj", "SURFACE_API"),
                ("return obj", "document.body;return obj", "SURFACE_UNBOUND"),
                ("return obj", "Math.random();return obj", "SURFACE_ACCESS"),
                ("return obj", "obj.constructor;return obj", "SURFACE_ACCESS"),
                ("three/webgpu", "three", "SURFACE_NAMESPACE")):
            with self.subTest(new=new):
                self.assertIn(old, head)
                code = head.replace(old, new)
                data["files"][name] = code
                data["sha256"][name] = sha(code)
                with self.assertRaisesRegex(Exception, err):
                    surface._compile(world, data)
        data["files"][name] = head
        with self.assertRaisesRegex(Exception, "SURFACE_PIN"):
            surface._compile(world, data)
        data["sha256"][name] = sha(head)
        world["library"]["LICENSE"] += " "
        with self.assertRaisesRegex(Exception, "SURFACE_LIBRARY_PIN"):
            surface._compile(world, data)

# Two unexported classes, no instantiation. Each of the 16 methods has one
# receiver: nine calls and seven reads (five dotted, one indexed, one direct).
# The constructor supplies the only write.
_RECEIVERS = """
class InkTray {
  declare inks: number[]
  constructor(inks:number[]){this.inks=inks}
  all(){return this.inks}
  first(){return this.inks[0]}
  size(){return this.inks.length}
  full(){return this.size()>0}
  tone(){return this.first()}
  amount(){return this.size()}
  edge(){return this.tone()}
  count(){return this.amount()}
}
class Swatch {
  declare tint: {r:number,g:number,b:number,a:number}
  red(){return this.tint.r}
  green(){return this.tint.g}
  blue(){return this.tint.b}
  opacity(){return this.tint.a}
  warm(){return this.red()}
  leaf(){return this.green()}
  cool(){return this.blue()}
  visible(){return this.opacity()>0}
}
"""


@unittest.skipUnless(os.environ.get("MAOE_PINNED_LIBRARY"), "three fixture directory required")
class SharedReceivers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world, cls.data = fixture()

    def compile_with(self, source, name="data/table.ts"):
        # Only replace the selected copy and its matching input digest.
        def extend(group):
            if name not in group["files"]:
                return group
            text = group["files"][name] + "\n" + source
            return dict(group, files={**group["files"], name: text},
                        sha256={**group["sha256"], name: sha(text)})

        self.assertNotEqual(name in self.world["files"], name in self.data["files"])
        return surface._compile(extend(self.world), extend(self.data))

    def test_shared_table_receivers(self):
        body, binding, library = self.compile_with(_RECEIVERS)
        self.assertEqual((len(binding), len(library)), (64, 64))
        self.assertIn(b"class InkTray", body)
        self.assertIn(b"class Swatch", body)
        self.assertEqual(body.count(b"globalThis.__maoeSurfaceBind("), 1)
        self.assertNotIn(b"must not execute", body)

    def test_wrong_receiver_shape(self):
        for before, after in (
                ("all(){return this.inks}", "all(){return this}"),
                ("red(){", "static red(){"),
                ("return this.tint.b", "return ()=>this.tint.b"),
                ("return this.tint.g", "return function(){return this.tint.g}"),
                ("first(){return this.inks[0]}", "first(k:string){return this[k][0]}"),
                ("this.inks.length", "this['inks'].length"),
                ("this.inks=inks", "this.inks+=inks"),
                ("constructor(inks:number[])", "fill(inks:number[])"),
                ("return this.amount()", "return 0"),
                ("return this.tint.a", "return this.tint.a+this.tint.r"),
                ("visible(){", "} class ExtraSwatch { visible(){")):
            with self.subTest(change=after):
                self.assertEqual(_RECEIVERS.count(before), 1)
                with self.assertRaisesRegex(ValueError, "^SURFACE_ACCESS$"):
                    self.compile_with(_RECEIVERS.replace(before, after))

    def test_same_module_inheritance(self):
        world, data = fixture()
        name = "data/table.ts"
        # The two public declarations take the place of two synthetic
        # exports without changing the number or order of graph edges.
        start = world["files"][name]
        pre, tail = start.rsplit(",prop32=", 1)
        self.assertIn("prop33=", tail)
        sample = """
        export class Grid {
          grid = [0,1]
          cell(){return this.grid[0]}
          a(){return this.grid.length}
          b(){return this.grid.length}
          c(){return this.grid.length}
          d(){return this.grid.length}
          e(){return this.grid.length}
          sample(){return this.cell()+this.a()+this.b()+this.c()+this.d()+
                          this.e()+this.cell()+this.a()+this.b()}
        }
        export class Slice extends Grid {
          declare index:number
          constructor(i:number){super();this.index=i}
          size(){return this.index}
        }
        """

        def link(classes):
            text = pre + ";\n" + classes
            record = dict(world, files={**world["files"], name: text},
                          sha256={**world["sha256"], name: sha(text)})
            return surface._compile(record, data)

        self.assertIn(b"extends Grid", link(sample)[0])
        for before, after in (
                ("extends Grid", "extends Array"),
                ("extends Grid", "extends (id=>id)(Grid)"),
                ("extends Grid", "extends Variant"),
                ("export class Slice", "const Variant=Grid;export class Slice"),
                ("export class Grid", "class Grid"),
                ("extends Grid", "extends Slice"),
                ("constructor(i:number)", "constructor(i:number,j=1)"),
                ("super();", "super(i);"),
                ("super();", "super();super.cell();"),
                ("this.index=i", "this.index=i+1"),
                ("this.index=i", "this.index=i;Grid=Slice"),
                ("size(){", "size(){[Grid]=[Slice];"),
                ("size(){return this.index}", "size(){return this.a()}"),
                ("return this.index", "return this.index+super.a()")):
            with self.subTest(after=after):
                self.assertEqual(sample.count(before), 1)
                rejected = sample.replace(before, after)
                if after == "class Grid":
                    rejected += "\nexport {Grid}"
                if "const Variant=" in after:
                    rejected = rejected.replace("extends Grid", "extends Variant")
                with self.assertRaisesRegex(ValueError, "^SURFACE_ACCESS$"):
                    link(rejected)

    def test_same_shape_outside_shared_table(self):
        for name in ("levels/one.ts", "data/base.ts", "data/values.ts", self.data["entry"]):
            with self.subTest(module=name), self.assertRaisesRegex(ValueError, "^SURFACE_ACCESS$"):
                self.compile_with(_RECEIVERS, name)
