"""Pure in-memory scene graph tests. No buffers, renderers or model files."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_glb_graph import graph  # noqa: E402


def _accessor(shape, count, component=5126):
    return dict(type=shape, count=count, componentType=component)


def _channel(index, node, path):
    return dict(sampler=index, target=dict(node=node, path=path))


def _sample():
    attrs = dict(POSITION=0, JOINTS_0=1, WEIGHTS_0=2)
    return dict(
        scene=0, scenes=[dict(nodes=[0])],
        nodes=[dict(children=[1, 3, 4]), dict(children=[2]), dict(translation=[1, 2, 3]),
               dict(mesh=0, skin=0), dict(mesh=0, skin=0)],
        meshes=[dict(primitives=[dict(attributes=attrs)])],
        skins=[dict(skeleton=1, joints=[1, 2], inverseBindMatrices=3)],
        accessors=[_accessor("VEC3", 3), _accessor("VEC4", 3, 5121), _accessor("VEC4", 3),
                   _accessor("MAT4", 2), _accessor("SCALAR", 2), _accessor("VEC3", 2),
                   _accessor("VEC4", 6)],
        animations=[
            dict(samplers=[dict(input=4, output=5)],
                 channels=[_channel(0, 1, "translation"), _channel(0, 2, "scale")]),
            dict(samplers=[dict(input=4, output=6, interpolation="CUBICSPLINE"),
                           dict(input=4, output=5, interpolation="STEP")],
                 channels=[_channel(0, 1, "rotation"), _channel(1, 1, "translation")]),
        ])


class Graph(unittest.TestCase):
    def rejected(self, doc):
        with self.assertRaisesRegex(ValueError, "^GLB_[A-Z_]+$"):
            graph(doc)

    def reject_values(self, path, *values):
        for value in values:
            with self.subTest(path=path, value=value):
                doc = _sample()
                target = doc
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.rejected(doc)

    def test_shared_mesh_local_samplers_and_pure_result(self):
        doc = _sample()
        before = deepcopy(doc)
        result = graph(doc)
        self.assertEqual(result, dict(nodes=5, roots=1, reachable=5,
                                      instances=2, skins=1, channels=4))
        self.assertTrue(all(type(value) is int for value in result.values()))
        self.assertEqual(doc, before)
        # Detached transform-only nodes do not create instances.
        doc["nodes"].append(dict(matrix=[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]))
        self.assertEqual(graph(doc), dict(result, nodes=6))
        # No inverse binds or skeleton are required if implicit defaults apply.
        doc["skins"] = [dict(joints=[1, 2])]
        self.assertEqual(graph(doc), dict(result, nodes=6))

    def test_unskinned_chain_limit_and_nonzero_root(self):
        nodes = [dict(mesh=0)] + [dict(children=[i]) for i in range(511)]
        doc = dict(scene=0, scenes=[dict(nodes=[511])], nodes=nodes,
                   meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
                   accessors=[_accessor("VEC3", 3)])
        self.assertEqual(graph(doc), dict(nodes=512, roots=1, reachable=512,
                                          instances=1, skins=0, channels=0))
        nodes.append({})
        self.rejected(doc)

    def test_unique_scene_root_parent_and_no_hidden_mesh(self):
        self.reject_values(("scenes",), [], [dict(nodes=[0])]*2, [None])
        self.reject_values(("scenes", 0, "nodes"), [], [0, 1], [2], None)
        self.reject_values(("nodes", 0, "children"), [1, 3, 4, 4], [1, 3, 4, 2], [1, 3])
        self.reject_values(("nodes", 2, "children"), [0], [1], [2])
        doc = _sample()
        doc["nodes"].extend([dict(children=[6]), dict(children=[5])])
        self.rejected(doc)
        doc = _sample()
        doc["meshes"].append(deepcopy(doc["meshes"][0]))
        self.rejected(doc)
        doc["nodes"][4]["mesh"] = 1
        self.assertEqual(graph(doc)["instances"], 2)

    def test_no_coercing_indices(self):
        for path, size in (
            (("scene",), 1), (("scenes", 0, "nodes", 0), 5),
            (("nodes", 0, "children", 0), 5), (("nodes", 3, "mesh"), 1),
            (("nodes", 3, "skin"), 1), (("skins", 0, "joints", 0), 5),
            (("skins", 0, "skeleton"), 5), (("skins", 0, "inverseBindMatrices"), 7),
            (("meshes", 0, "primitives", 0, "attributes", "JOINTS_0"), 7),
            (("animations", 0, "channels", 0, "sampler"), 1),
            (("animations", 0, "channels", 0, "target", "node"), 5),
            (("animations", 0, "samplers", 0, "input"), 7),
            (("animations", 0, "samplers", 0, "output"), 7),
        ):
            self.reject_values(path, False, True, -1, 0.0, size, [], "0", None)

    def test_every_skin_has_a_reachable_instance(self):
        doc = _sample()
        doc["skins"].append(deepcopy(doc["skins"][0]))
        with self.assertRaisesRegex(ValueError, "^GLB_UNUSED_SKIN$"):
            graph(doc)
        doc["nodes"][4]["skin"] = 1
        self.assertEqual(graph(doc)["skins"], 2)
        for index in (3, 4):
            del doc["nodes"][index]["skin"]
        with self.assertRaisesRegex(ValueError, "^GLB_UNUSED_SKIN$"):
            graph(doc)

    def test_skeleton_and_bind_matrices(self):
        self.reject_values(("skins", 0, "skeleton"), 2, 3)
        self.reject_values(("skins", 0, "joints"), [], [1, 1], [1, 3], None)
        self.reject_values(("skins", 0, "inverseBindMatrices"), 0, 1)
        self.reject_values(("accessors", 3, "count"), 1, True, 2.0)
        self.reject_values(("accessors", 3, "componentType"), 5123, 5126.0)
        self.reject_values(("accessors", 3, "normalized"), True, 0)
        doc = _sample()
        doc["nodes"].append({})
        doc["skins"][0] = dict(joints=[1, 5])
        self.rejected(doc)
        doc = _sample()
        del doc["nodes"][3]["mesh"]
        self.rejected(doc)

    def test_each_skinned_primitive_has_paired_attributes(self):
        path = ("meshes", 0, "primitives", 0, "attributes")
        self.reject_values(path, {}, dict(POSITION=0, JOINTS_0=1),
                           dict(POSITION=0, WEIGHTS_0=2),
                           dict(POSITION=0, JOINTS_0=1, WEIGHTS_0=2, WEIGHTS_1=2))
        self.reject_values(("accessors", 1, "type"), "VEC3", "SCALAR")
        self.reject_values(("accessors", 1, "componentType"), 5126, 5125, 5120)
        self.reject_values(("accessors", 1, "normalized"), True)
        self.reject_values(("accessors", 2, "count"), 1, True, 3.0)
        self.reject_values(("accessors", 2, "componentType"), 5121, 5123, 5124)
        doc = _sample()
        doc["meshes"][0]["primitives"].append(dict(attributes=dict(POSITION=0)))
        self.rejected(doc)

    def test_shape_and_finite_components_only(self):
        for key, n in (("matrix", 16), ("rotation", 4), ("translation", 3), ("scale", 3)):
            bad = [None, [], [0] * (n-1), [0] * (n+1)]
            bad.extend([[0]*(n-1)+[x] for x in (True, "1", 10**400, float("inf"), float("nan"))])
            self.reject_values(("nodes", 4, key), *bad)
        self.reject_values(("nodes", 2, "matrix"), [0]*16)
        self.reject_values(("nodes", 1, "matrix"), [0]*16)

    def test_target_sampler_and_interpolation(self):
        self.reject_values(("animations", 0, "samplers", 0, "interpolation"), "linear", "CUBICSPLINE")
        self.reject_values(("animations", 1, "samplers", 0, "interpolation"), "STEP")
        self.reject_values(("animations", 0, "channels", 0, "target", "path"),
                           "rotation", "weights", "", None, {})
        self.reject_values(("animations", 0, "channels", 1), _channel(0, 1, "translation"))
        self.reject_values(("accessors", 4, "type"), "VEC3")
        self.reject_values(("accessors", 4, "componentType"), 5121, 5123)
        self.reject_values(("accessors", 5, "type"), "VEC4")
        self.reject_values(("accessors", 6, "type"), "VEC3")
        self.reject_values(("accessors", 6, "count"), 2, 5, 7, False)
        doc = _sample()
        doc["nodes"].append({})
        doc["animations"][1]["channels"][0]["target"]["node"] = 5
        self.rejected(doc)

    def test_bad_json_shapes_have_fixed_errors(self):
        for doc in (None, [], {}, True, "input"):
            self.rejected(doc)
        for path in (
            ("nodes",), ("nodes", 0), ("nodes", 0, "children"), ("meshes",),
            ("meshes", 0), ("meshes", 0, "primitives"), ("skins",), ("skins", 0),
            ("animations",), ("animations", 0), ("animations", 0, "samplers", 0),
            ("animations", 0, "channels", 0), ("animations", 0, "channels", 0, "target"),
            ("accessors",), ("accessors", 1),
        ):
            self.reject_values(path, None, "private", 0, False)


if __name__ == "__main__":
    unittest.main()
