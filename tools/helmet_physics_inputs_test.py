"""Static linker regressions with disposable modules and generated image mappings."""

import base64
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_physics_inputs as physics  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY"
    "42YAAAAASUVORK5CYII="
)
ENTRY = "engine/step.ts"
SCENE = "setup/levels.ts"


def pin(i):
    reference = f"art/piece-{i}.png"
    target = dict(path=f"bound/image-{i}.png", sha256=h.sha(PNG))
    return reference, {h.sha(reference.encode()): target}


def _inputs(store, core, levels):
    root = store / "helmet"
    src, media = root / "modules" / "sample", root / "incoming" / "images"
    for folder in (root, src.parent, src, media.parent, media,
                   src / "engine", src / "setup", src / "config",
                   media / "bound"):
        folder.mkdir(mode=0o700)
    for i in range(16):
        # A duplicate byte digest does not collapse two separately pinned paths.
        h.save(media / f"bound/image-{i}.png", PNG)
    files = {ENTRY: core}
    code, pins = [], {}
    for i in range(7):
        path = f"config/part{i}.json"
        code.append(f'import part{i} from "../{path}";')
        row = dict(kind="content")
        if i < 6:
            row["constant"] = dict(owner=SCENE, name=f"TABLE{i}")
            contents = dict(value=i)
            code.append(f"export const TABLE{i} = part{i} as {{value:number}};")
            if i == 0:
                contents["icon"], row["images"] = pin(0)
        else:
            contents = dict(demo="archive/view.html", rows=[], levels=levels)
            row.update(omitDemo=h.sha(b"demo\0archive/view.html"), images={})
            for j in range(8):
                left, a = pin(2 * j)
                right, b = pin(2 * j + 1)
                contents["rows"].append(dict(left=left, right=right))
                row["images"].update(a | b)
            code.append("export const levels=part6.levels.map(row=>({...row}));")
        files[path] = json.dumps(contents).encode()
        pins[path] = dict(row, sha256=h.sha(files[path]))
    files[SCENE] = "\n".join(code).encode()
    for name, data in files.items():
        h.save(src / name, data)
    return dict(
        source="images", expected="a" * 64, plan={},
        modules=dict(source="sample", entry=ENTRY, scene=SCENE, aliases={}, json=pins),
        sha256=h.fingerprint(files),
    )


def fixture(store, core, levels=None):
    """Link a disposable graph and return its pins. The caller supplies the probe plan."""
    if levels is None:
        levels = [dict(id=i) for i in range(1, 9)]
    spec = _inputs(store, core, levels)
    req = {key: spec[key] for key in ("source", "modules")}
    hashes, script = h.compile_modules(store, req)
    h.check(hashes == spec["sha256"], "PHYSICS_HASH")
    spec["expected"] = h.sha(script)
    return spec


class PhysicsInputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.src = self.store / "helmet" / "modules" / "sample"
        self.media = self.store / "helmet" / "incoming" / "images"
        levels = [dict(id=i) for i in range(1, 9)]
        self.spec = _inputs(self.store, b"export function move(x:number){return x+1}", levels)

    def test_real_link_is_pinned_and_only_projected_paths_are_linked(self):
        physics.validate(self.spec)
        req = {key: self.spec[key] for key in ("source", "modules")}
        hashes, expected = h.compile_modules(self.store, req)
        self.assertEqual(hashes, self.spec["sha256"])
        self.spec["expected"] = h.sha(expected)
        result = physics.compile_pinned(self.store, self.spec)
        self.assertEqual(result, expected)
        for token in (b"MAOECore", b"MAOEScene", b"TABLE5", b"levels", b"./bound/image-15.png"):
            self.assertIn(token, result)
        for token in (b"archive/view.html", b"art/piece-", PNG):
            self.assertNotIn(token, result)
        children = {p.name for p in (self.store / "helmet").iterdir()}
        self.assertEqual(children, {"incoming", "modules"})

    def test_reusable_fixture_binds_the_supplied_entry_and_eight_levels(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder).resolve()
            core = b"export const physics = () => 42;"
            spec = fixture(store, core)
            self.assertEqual(spec["sha256"][ENTRY], h.sha(core))
            self.assertEqual(spec["plan"], {})
            path = store / "helmet" / "modules" / "sample" / "config" / "part6.json"
            self.assertEqual(json.loads(path.read_bytes())["levels"],
                             [dict(id=i) for i in range(1, 9)])
            spec["plan"] = {"placeholder": True}
            result = physics.compile_pinned(store, spec)
            self.assertEqual(h.sha(result), spec["expected"])
            self.assertIn(b"levels", result)

    def test_required_shape_and_closed_module_graph(self):
        m = self.spec["modules"]
        for bad in (dict(self.spec, orders=[]), dict(self.spec, source="../images"),
                    dict(self.spec, expected=True), dict(self.spec, sha256={}),
                    dict(self.spec, sha256=self.spec["sha256"] | {"extra.ts": "a" * 64}),
                    *(dict(self.spec, modules=m | change) for change in (
                        dict(source="/tmp"), dict(aliases={"alias": ENTRY}),
                        dict(entry=SCENE), dict(scene="fake.js"), dict(bindFactory=True),
                        dict(json={}), dict(entry="../private.ts"),
                    ))):
            with self.subTest(case=len(bad)), self.assertRaises(ValueError):
                physics.validate(bad)

    def test_constant_owners_counts_names_and_json_digests_are_bound(self):
        for change in ("missing", "seven", "owner", "repeat", "digest", "kind"):
            spec = copy.deepcopy(self.spec)
            pins = spec["modules"]["json"]
            first = pins["config/part0.json"]
            if change == "missing":
                del first["constant"]
            elif change == "seven":
                pins["config/part6.json"]["constant"] = dict(owner=SCENE, name="TABLE6")
            elif change == "owner":
                first["constant"]["owner"] = ENTRY
            elif change == "repeat":
                first["constant"]["name"] = "TABLE1"
            elif change == "digest":
                first["sha256"] = "f" * 64
            else:
                del first["kind"]
            with self.subTest(case=change), self.assertRaises(ValueError):
                physics.validate(spec)

    def test_images_are_a_closed_consistent_map(self):
        for change in ("missing", "extra", "digest", "target", "collision", "path", "type"):
            spec = copy.deepcopy(self.spec)
            images = spec["modules"]["json"]["config/part6.json"]["images"]
            ref = h.sha(pin(0)[0].encode())
            if change == "missing":
                del images[h.sha(pin(15)[0].encode())]
            elif change == "extra":
                images.update(pin(16)[1])
            elif change == "digest":
                images[ref]["sha256"] = "f" * 64
            elif change == "target":
                images[ref]["path"] = "bound/image-1.png"
            else:
                path = {"collision": "bound/IMAGE-0.png", "path": "../fake.png",
                        "type": "bound/start.html"}[change]
                images[h.sha(pin(15)[0].encode())]["path"] = path
            with self.subTest(case=change), self.assertRaises(ValueError):
                physics.validate(spec)

    def test_reject_unlisted_files_and_drift_before_linking(self):
        with patch.object(h, "compile_modules", side_effect=AssertionError("unexpected linker")):
            for path in (self.media / "index.html", self.src / "side.ts", self.src / "extra.json"):
                h.save(path, b"extra")
                with self.assertRaisesRegex(ValueError, "^PHYSICS_INPUT$"):
                    physics.compile_pinned(self.store, self.spec)
                path.unlink()
            for path in (self.media / "bound/image-12.png", self.src / ENTRY,
                         self.src / "config/part2.json"):
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                with self.assertRaisesRegex(ValueError, "^(DATA|PHYSICS)_HASH$"):
                    physics.compile_pinned(self.store, self.spec)
                path.write_bytes(old)
            (self.src / ENTRY).unlink()
            (self.src / ENTRY).symlink_to(self.src / SCENE)
            with self.assertRaisesRegex(ValueError, "^PRIVATE_FILE$"):
                physics.compile_pinned(self.store, self.spec)

    def test_static_linker_must_match_actual_constant_export(self):
        self.spec["modules"]["json"]["config/part0.json"]["constant"]["name"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "^JSON_IMPORT$"):
            physics.compile_pinned(self.store, self.spec)

    def test_unused_image_reference_cannot_satisfy_the_inventory(self):
        mapping = self.spec["modules"]["json"]["config/part6.json"]["images"]
        mapping[h.sha(b"different.png")] = mapping.pop(h.sha(pin(15)[0].encode()))
        with self.assertRaisesRegex(ValueError, "^DATA_UNBOUND$"):
            physics.compile_pinned(self.store, self.spec)

    def test_raster_signature_rechecked_even_for_matching_digest(self):
        bad = b"<!doctype html>"
        (self.media / "bound/image-15.png").write_bytes(bad)
        images = self.spec["modules"]["json"]["config/part6.json"]["images"]
        images[h.sha(pin(15)[0].encode())]["sha256"] = h.sha(bad)
        with patch.object(h.subprocess, "run", side_effect=AssertionError("unexpected compiler")):
            with self.assertRaisesRegex(ValueError, "^DATA_IMAGE$"):
                physics.compile_pinned(self.store, self.spec)

    def test_recheck_linker_proof_output_and_anonymous_errors(self):
        body = b"throw Error('must not execute')"
        self.spec["expected"] = h.sha(body)
        with patch.object(h, "compile_modules") as linker:
            linker.return_value = self.spec["sha256"], body
            self.assertEqual(physics.compile_pinned(self.store, self.spec), body)
            self.assertEqual(set(linker.call_args.args[1]), {"modules"})
            linker.return_value = {}, body
            with self.assertRaisesRegex(ValueError, "^PHYSICS_HASH$"):
                physics.compile_pinned(self.store, self.spec)
            linker.return_value = self.spec["sha256"], body + b" "
            with self.assertRaisesRegex(ValueError, "^PHYSICS_BUNDLE$"):
                physics.compile_pinned(self.store, self.spec)
            linker.side_effect = OSError("private/hidden.path")
            with self.assertRaisesRegex(ValueError, "^SCOPE$"):
                physics.compile_pinned(self.store, self.spec)


if __name__ == "__main__":
    unittest.main()
