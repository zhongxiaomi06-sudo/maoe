"""Local reviewed dependency plus disposable synthetic trees. No model files or network."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).absolute().parent))
import helmet_glb_library as lib  # noqa: E402


_JS = ("build/three.module.js", "build/three.core.js", "examples/jsm/loaders/GLTFLoader.js",
       "examples/jsm/utils/BufferGeometryUtils.js")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def proof(files):
    rows = sorted([path, digest(blob)] for path, blob in files.items())
    return digest(json.dumps(["scene-glb-library", 1, rows], separators=(",", ":")).encode())


class ReviewedLibrary(unittest.TestCase):
    def test_verified_six_file_proof_and_four_file_result(self):
        files, seal = lib.read_library()
        self.assertEqual(tuple(files), _JS)
        self.assertTrue(all(type(b) is bytes for b in files.values()))
        self.assertEqual(sum(map(len, files.values())), 2_156_846)
        self.assertEqual(seal, "a86f15b2e33659ab6e0e9ab2d325f99a2b10938876e89c48b841616f5868619e")


class SyntheticTree(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tools = Path(temp.name).resolve() / "tools"
        self.spatial = self.tools / "spatial"
        self.base = self.spatial / "node_modules" / "three"
        self.lock = self.spatial / "package-lock.json"
        self.doc = {"lockfileVersion": 3, "packages": {
            "": {"dependencies": {"three": "0.180.0"}},
            "node_modules/three": {
                "integrity": lib._INTEGRITY, "version": "0.180.0", "license": "MIT",
                "resolved": "https://registry.npmjs.org/three/-/three-0.180.0.tgz",
            }}}
        self.parts = {name: f"// synthetic {i}\n".encode() for i, name in enumerate(_JS)}
        self.parts["package.json"] = json.dumps(
            dict(name="three", version="0.180.0", license="MIT", type="module")).encode()
        self.parts["LICENSE"] = ('The MIT License\n\nCopyright © 2010-2025 three.js authors\n'
                                 'Permission is hereby granted\nPROVIDED "AS IS"\n').encode()
        self.pins = {}
        for name, body in self.parts.items():
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_bytes(body)
            self.pins[name] = len(body), digest(body)
        self.lock.write_text(json.dumps(self.doc))
        replacements = patch.multiple(lib, _TOOLS=self.tools, _PINS=self.pins)
        replacements.start()
        self.addCleanup(replacements.stop)

    def reject(self, key="[A-Z_]+"):
        with self.assertRaisesRegex(ValueError, "^GLB_LIBRARY_" + key + "$"):
            lib.read_library()

    def test_returns_only_allowed_paths_and_no_mutable_cache(self):
        (self.base / "not-a-dependency.js").write_bytes(b"unread")
        (self.base / "other").symlink_to("missing")
        expected = {k: self.parts[k] for k in _JS}
        data, seal = lib.read_library()
        self.assertEqual((data, seal), (expected, proof(self.parts)))
        data.clear()
        self.assertEqual(lib.read_library(), (expected, seal))
        with self.assertRaises(TypeError):
            lib.read_library(self.base)

    def test_all_six_pins_and_read_limits(self):
        for name, raw in self.parts.items():
            path = self.base / name
            with self.subTest(name=name):
                path.write_bytes(b"!" + raw[1:])
                self.reject("DIGEST")
                path.write_bytes(raw + b"\0")
                self.reject("SIZE")
                path.write_bytes(raw)
        self.lock.write_bytes(b" " * (lib._LOCK_LIMIT + 1))
        self.reject("SIZE")

    def test_lock_version_sri_registry_and_duplicate_keys(self):
        packages = self.doc["packages"]
        for target, field in [
            (packages[""]["dependencies"], "three"),
            *((packages["node_modules/three"], k) for k in
              ("version", "integrity", "resolved", "license")),
        ]:
            with self.subTest(field=field), patch.dict(target, {field: "different"}):
                self.lock.write_text(json.dumps(self.doc))
                self.reject("LOCK")
        self.lock.write_text('{"packages":{},' + json.dumps(self.doc)[1:])
        self.reject("METADATA")
        self.lock.write_bytes(b"\xff")
        self.reject("METADATA")

    def test_metadata_is_checked_independently_of_the_digest(self):
        for name, bad, code in [
            ("package.json", self.parts["package.json"].replace(b"0.180", b"0.181"), "PACKAGE"),
            ("LICENSE", self.parts["LICENSE"].replace(b"authors", b"unlisted"), "LICENSE"),
        ]:
            with self.subTest(name=name):
                (self.base / name).write_bytes(bad)
                with patch.dict(self.pins, {name: (len(bad), digest(bad))}):
                    self.reject(code)
                (self.base / name).write_bytes(self.parts[name])

    def test_reject_links_at_any_level_even_with_identical_bytes(self):
        for path in [self.lock, self.base / _JS[0], self.base / "build",
                     self.base, self.base.parent, self.spatial, self.tools]:
            with self.subTest(level=path.name):
                alternate = path.rename(path.with_name("original"))
                path.symlink_to(alternate, target_is_directory=alternate.is_dir())
                self.reject("TYPE")
                path.unlink()
                alternate.rename(path)
        os.link(self.base / _JS[0], self.base / "duplicate.js")
        self.reject("TYPE")

    def test_missing_and_nonregular_inputs_fail_closed(self):
        leaf = self.base / _JS[2]
        leaf.unlink()
        self.reject("IO")
        os.mkfifo(leaf)
        self.reject("TYPE")

    def test_identical_replacements_after_read_are_detected(self):
        real = lib._metadata
        for target in (self.lock, self.base / _JS[0], self.base / "build", self.spatial):
            def swap(*args):
                real(*args)
                tmp = target.with_name("replacement")
                if target.is_dir():
                    shutil.copytree(target, tmp)
                    target.rename(target.with_name("retired"))
                else:
                    shutil.copy2(target, tmp)
                tmp.rename(target)

            with self.subTest(level=target.name), patch.object(lib, "_metadata", side_effect=swap):
                self.reject("CHANGED")


if __name__ == "__main__":
    unittest.main()
