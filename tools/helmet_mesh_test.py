"""Anonymous, in-memory mesh protocol fixtures. No worker or browser is launched."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_mesh as mesh  # noqa: E402


def plan():
    high = dict(type="sample", id=0, rev=0, x=-1, y=96, z=3)
    first = dict(high, id=1, y=2, rev=7)
    edit = dict(x=-0.5, y=1, z=3, size=2.25, delta=-1)
    return dict(
        kind="type", request="id", version="rev", payload="data", response="tile-result",
        vectors=["a", "b", "c"], indices="idx", growth=dict(vertices=8, indices=36),
        messages=[
            high, dict(type="edit", brush=edit), first,
            dict(type="edit", brush=dict(edit, delta=-2)), dict(first, id=2),
        ],
    )


def receipt():
    return dict(sent=5, replies=3, samples=[
        dict(vertices=24, indices=60), dict(vertices=32, indices=96),
    ])


class Mesh(unittest.TestCase):
    def bad_plan(self, value):
        with self.assertRaisesRegex(ValueError, "^MESH_PLAN$"):
            mesh.validate(value)

    def bad_result(self, value):
        with self.assertRaisesRegex(ValueError, "^MESH_RESULT$"):
            mesh.validate_result(plan(), value)

    def test_valid_custom_names_growth_and_exact_limits_do_not_modify_inputs(self):
        spec, result = plan(), receipt()
        saved = deepcopy((spec, result))
        self.assertIsNone(mesh.validate(spec))
        self.assertIsNone(mesh.validate_result(spec, result))
        self.assertEqual(saved, (spec, result))
        spec.update(kind="$kind", request="_id", version="version2", payload="content")
        for index, message in enumerate(spec["messages"]):
            message["$kind"] = message.pop("type")
            if index % 2 == 0:
                message["_id"] = message.pop("id")
                message["version2"] = message.pop("rev")
        spec["messages"][0].update(_id=2**53-1, version2=2**53-1, x=-1_000_000, y=1_000_000)
        spec["messages"][4]["version2"] += 1
        spec["growth"] = dict(vertices=499_999, indices=2_999_994)
        result["samples"] = [dict(vertices=1, indices=6), dict(vertices=500_000, indices=3_000_000)]
        self.assertIsNone(mesh.validate_result(spec, result))
        self.bad_result(result)

    def test_exact_envelope_and_forbidden_names_at_each_depth(self):
        spec = plan()
        for key in spec:
            self.bad_plan({k: v for k, v in spec.items() if k != key})
        for value in (None, [], 1, dict(spec, extra=0), dict(spec, messages=spec["messages"][:4]),
                      dict(spec, messages=spec["messages"] * 2)):
            self.bad_plan(value)
        for name in (
            "", "a" * 49, "a.b", "a b", "x\n", "1x", "非", "constructor", "prototype",
            "__proto__", "toString", "hasOwnProperty", "toJSON", None, True, [],
        ):
            self.bad_plan(dict(spec, payload=name))
            self.bad_plan(dict(spec, response=name))
            self.bad_plan(dict(spec, vectors=["a", "b", name]))
        for changes in (
            dict(request="type"), dict(payload="rev"), dict(indices="a"),
            dict(vectors=["a", "b", "a"]), dict(vectors=["a", "b"]),
            dict(vectors="abc"), dict(vectors=["a", "b", "c", "d"]), dict(indices="a-b"),
        ):
            self.bad_plan(dict(spec, **changes))
        for key in ("__proto__", "prototype", "constructor", "bad.key", "x-y", "a" * 49):
            bad = plan()
            for i in (0, 2, 4):
                query = bad["messages"][i]
                query[key] = query.pop("x")
            self.bad_plan(bad)
            for nested in (False, True):
                bad = plan()
                for i in (1, 3):
                    edit = bad["messages"][i]
                    if nested:
                        edit["brush"][key] = edit["brush"].pop("size")
                    else:
                        edit[key] = edit.pop("brush")
                self.bad_plan(bad)

    def test_query_edit_order_identity_and_fixed_shapes(self):
        def reject(index, **changes):
            bad = plan()
            bad["messages"][index].update(changes)
            self.bad_plan(bad)

        reject(0, type="different")
        reject(2, type="edit")
        reject(3, type="other")
        reject(1, type="sample")
        reject(4, id=0)
        reject(2, id=2)
        reject(4, x=50)
        reject(0, extra=1)
        reject(1, extra=1)
        reject(3, brush=plan()["messages"][1]["brush"])
        reject(1, brush=dict(a=0, b=0, c=0, d=0, e=0))
        reject(1, brush={})
        reject(1, brush=[])
        for index, key in ((0, "x"), (3, "brush")):
            bad = plan()
            record = bad["messages"][index]
            record["other"] = record.pop(key)
            self.bad_plan(bad)
        for i in range(5):
            bad = plan()
            bad["messages"][i] = {}
            self.bad_plan(bad)
        for label in ("sample", "bad label", "constructor", [], None):
            bad = plan()
            for i in (1, 3):
                bad["messages"][i]["type"] = label
            self.bad_plan(bad)

    def test_numeric_fields_reject_booleans_nonfinite_and_out_of_range(self):
        invalid = [None, [], {}, True, False, "2", float("nan"), float("inf"), -float("inf"),
                   10**1000]
        for value in invalid + [-1, 2**53, 0.0]:
            for key in ("id", "rev"):
                bad = plan()
                bad["messages"][0][key] = value
                self.bad_plan(bad)
        for value in invalid + [-1_000_001, 1_000_001]:
            bad = plan()
            bad["messages"][1]["brush"]["x"] = value
            self.bad_plan(bad)
        for value in invalid + [-1_000_001, 1_000_001, 1.5, 1.0]:
            bad = plan()
            bad["messages"][0]["x"] = value
            self.bad_plan(bad)

    def test_growth_is_explicit_positive_and_allows_at_least_one_valid_pair(self):
        for growth in (
            None, [], {}, dict(vertices=True, indices=6), dict(vertices=8, indices=6.0),
            dict(vertices=1, indices=12, extra=1), dict(vertices=0, indices=6),
            dict(vertices=1, indices=0), dict(vertices=1, indices=7),
            dict(vertices=500_000, indices=6), dict(vertices=1, indices=3_000_000),
        ):
            self.bad_plan(dict(plan(), growth=growth))

    def test_anonymous_receipt_rejects_mismatches_and_unsafe_extra_data(self):
        for bad in (None, [], {}, dict(receipt(), extra="unused"), dict(receipt(), sent=5.0),
                    dict(receipt(), replies=3.0), dict(receipt(), sent=4),
                    dict(receipt(), replies=4), dict(receipt(), samples=None),
                    dict(receipt(), samples=[{}, {}]), dict(receipt(), samples=[{}, {}, {}])):
            self.bad_result(bad)
        for key, bad_value in (("vertices", 33), ("indices", 102), ("indices", 97), ("extra", 0)):
            bad = receipt()
            bad["samples"][1][key] = bad_value
            self.bad_result(bad)
        for key, first, last in (
            ("vertices", 0, 8), ("vertices", True, 9), ("vertices", 1.0, 9),
            ("vertices", 499_993, 500_001), ("indices", 0, 36), ("indices", 7, 43),
            ("indices", 6, 42.0), ("indices", 2_999_970, 3_000_006),
        ):
            bad = receipt()
            bad["samples"][0][key], bad["samples"][1][key] = first, last
            self.bad_result(bad)


if __name__ == "__main__":
    unittest.main()
