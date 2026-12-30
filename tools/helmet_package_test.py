"""Synthetic, in-memory regression fixtures for the Helmet desktop package."""

import io
import json
import struct
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_package as app  # noqa: E402


def page(content):
    return {"index.html": ("<!doctype html><main>" + content + "</main>").encode()}


def model():
    data = json.dumps({"asset": {"version": "2.0"}, "images": [{"uri": "../img/peach.png"}]})
    chunk = data.ljust((len(data) + 3) // 4 * 4).encode()
    return struct.pack("<4sIII4s", b"glTF", 2, len(chunk) + 20, len(chunk), b"JSON") + chunk


def scene():
    return {
        **page(
            '<link rel="stylesheet" href="css/view.css">'
            '<img src="img/%E9%85%8D%E8%89%B2.svg#main">'
            '<source srcset="img/s.png 1x, img/l.png 2x">'
            '<script type="module">import "./js/start.mjs";</script>'
            '<script>new Audio("audio/tone.ogg")</script>'
            '<svg xmlns="http://www.w3.org/2000/svg"><use href="#main"/></svg>'
        ),
        "img/配色.svg": b'<svg xmlns="http://www.w3.org/2000/svg"><image href="tile.png"/></svg>',
        "img/tile.png": b"tile",
        "img/s.png": b"small",
        "img/l.png": b"large",
        "img/peach.png": b"texture",
        "img/ground.webp": b"ground",
        "img/model.bin": b"buffer",
        "audio/tone.ogg": b"audio",
        "type/a.woff2": b"font",
        "css/view.css": b'@import url("base.css");body{background:url(../img/ground.webp?q=1)}',
        "css/base.css": b'@font-face{font-family:"a";src:url("../type/a.woff2") format("woff2")}',
        "js/start.mjs": (
            b'import {game} from "./play.js"; export * from "./module.js";'
            b'import("./hud.mjs"); const url=new URL("../models/p.glb",import.meta.url);'
        ),
        "js/play.js": b'export const game=()=>loader.load("models/mesh.gltf");',
        "js/module.js": b"export const size=3;",
        "js/hud.mjs": b"export default 1;",
        "models/p.glb": model(),
        "models/mesh.gltf": b'{"buffers":[{"uri":"../img/model.bin"}]}',
    }


class HelmetPackageTest(unittest.TestCase):
    def reject(self, content, code=None, *, services=(), verify=False):
        fn = app.verify_package if verify else app.package
        with self.assertRaises(ValueError) as caught:
            fn(content, services=services)
        self.assertRegex(str(caught.exception), r"^[A-Z_]{2,40}$")
        if code:
            self.assertEqual(str(caught.exception), code)

    def test_canonical_bytes_and_unmodified_sources(self):
        files = scene()
        original = files.copy()
        blob = app.package(files)
        self.assertEqual(blob, app.package(dict(reversed(files.items()))))
        self.assertEqual(app.verify_package(blob), original)
        self.assertEqual(files, original)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            self.assertEqual(z.namelist(), sorted(files))
            self.assertTrue(all(row.date_time == (1980, 1, 1, 0, 0, 0) for row in z.infolist()))

    def test_each_missing_dependency_breaks_the_chain(self):
        for name in scene():
            if name == "index.html":
                continue
            files = scene()
            del files[name]
            with self.subTest(name=name):
                self.reject(files, "MISSING_ASSET")

    def test_runtime_svg_from_explicit_serializer_preserves_static_checks(self):
        start = 'image.src="data:image/svg+xml;charset=utf-8,"'
        emit = "+encodeURIComponent((new XMLSerializer).serializeToString(el))"

        def bundle(script):
            return {**page('<script src="view.js"></script>'), "view.js": script.encode()}

        data = bundle(start + emit + ";")
        self.assertEqual(app.verify_package(app.package(data)), data)
        for suffix in [
            ";",
            ' + "";',
            '+encodeURIComponent("");',
            "+other(el);",
            emit + '+"/other";',
            emit + " " * 250 + '+"/other";',
            emit.replace("el)", "fn())") + ";",
            emit + ';image.src="https://host.invalid/i.png";',
            emit + ';image.src="data:image/svg+xml;charset=utf-8,";',
        ]:
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                app.package(bundle(start + suffix))

    def test_legal_bundle_strings_comments_and_inline_svg(self):
        files = {
            **page(
                '<svg xmlns="http://www.w3.org/2000/svg"><defs><path id="p"/></defs>'
                '<use xlink:href="#p"/></svg><style>/*url(absent)*/#p{fill:url(#p)}</style>'
                '<img src="data:image/svg+xml,%3Csvg%20xmlns=%22http://www.w3.org/2000/svg%22/%3E">'
                '<script src="three.js"></script>'
            ),
            "three.js": (
                b'/*! https://example.invalid/logo.png */const ns="http://www.w3.org/1999/xlink";'
                b'const guide="https://threejs.org/docs/index.html";'
                b'const detail="See https://example.invalid/help for more";'
                b'// import "missing.js";\nconst text="import foo from \'missing\'";'
            ),
            "LICENSE.txt": b"Synthetic notice https://example.invalid",
        }
        self.assertEqual(app.verify_package(app.package(files)), files)

    def test_absolute_traversal_and_remote_resources(self):
        for tag in (
            '<base href="https://example.invalid/">',
            '<img src="/asset.png">',
            '<img src="../asset.png">',
            '<img src="%2e%2e/asset.png">',
            '<img src="%252e%252e/asset.png">',
            '<img src="file:///asset.png">',
            '<img src="//example.invalid/asset.png">',
            '<img src="https://example.invalid/asset.png">',
            '<style>@import "https://example.invalid/style.css";</style>',
            '<style>@import"https://example.invalid/style.css";</style>',
            '<style>div{background:image-set("https://example.invalid/p.png" 1x)}</style>',
            '<div style="background:url(//example.invalid/p.png)"></div>',
            '<script>import("https://example.invalid/mod.js");</script>',
            '<script>img.src="https://example.invalid/img";</script>',
            '<script>img.setAttribute("src","https://example.invalid/img");</script>',
            '<script>loader.load("https://example.invalid/data");</script>',
            '<script>new URL("https://example.invalid/a",import.meta.url);</script>',
            '<script>fetch("https://example.invalid/api/"+player);</script>',
            '<script>fetch(\x60https://example.invalid/api/\x24{player}\x60);</script>',
            '<meta http-equiv="refresh" content="1;url=https://example.invalid">',
            '<svg><image href="https://example.invalid/i"/></svg>',
            '<img src="data:image/svg+xml,%3Csvg%3E%3Cimage%20href='
            '%27https://x.invalid/p%27/%3E%3C/svg%3E">',
        ):
            with self.subTest(tag=tag):
                self.reject({**page(tag), "asset.png": b"x"})

    def test_local_module_map_and_bundle_literals_are_resolved_without_network(self):
        html = (
            '<script type="importmap">{"imports":{"three":"./lib/three.mjs",'
            '"addons/":"./lib/addons/"}}</script>'
            '<script type="module" src="src/entry.js"></script>'
        )
        files = {
            "src/entry.js": b'import {x} from "three";import "addons/loader.js";',
            "lib/three.mjs": b"export const x=2;",
            "lib/addons/loader.js": b'const icon="./media/local.png";',
            "media/local.png": b"opaque",
            **page(html),
        }
        self.assertEqual(app.verify_package(app.package(files)), files)
        del files["media/local.png"]
        self.reject(files, "MISSING_ASSET")
        self.reject(page(html.replace("./lib/three.mjs", "https://example.invalid/three.js")))

    def test_dynamic_requests_need_specific_origin_and_cannot_import_assets(self):
        origin = ("https://api.example.invalid",)
        files = page('<script>fetch("https://api.example.invalid/v1/score")</script>')
        self.reject(files, "EXTERNAL")
        blob = app.package(files, services=origin)
        self.assertEqual(app.verify_package(blob, services=origin), files)
        self.reject(blob, "EXTERNAL", verify=True)
        for ref in (
            "https://api.example.invalid.other/path",
            "http://api.example.invalid/path",
            "https://api.example.invalid:3000/path",
            "https://api.example.invalid/model.glb",
            "https://api.example.invalid/loader.js",
        ):
            self.reject(page(f'<script>fetch("{ref}")</script>'), "EXTERNAL", services=origin)
        self.reject(page('<img src="https://api.example.invalid/image">'), services=origin)
        for invalid in (
            "*", "http://host.invalid", "https://x.invalid/svc", "https://u:p@x.invalid",
            "https://api.example.invalid:65536",
        ):
            self.reject(files, "SERVICES", services=(invalid,))

    def test_path_policy_and_conflicting_names(self):
        self.reject({"dir/index.html": b"<html>"}, "ENTRY")
        for name in (
            "../x.js", "/x.js", "d//x.js", "dir/./x.js", "x\\x.js", "C:/x.js", "CON.txt",
            ".env", ".git/config", "out%2fpath.js", "a\x00.js", "a.exe", "a/.x.js", "a.zip",
        ):
            with self.subTest(name=name):
                self.reject({**page("safe"), name: b"ok"})
        for left, right in (
            ("Icon.png", "icon.png"), ("é.txt", "e\u0301.txt"), ("h.js", "h.js/style.css"),
            ("Folder/a.png", "folder/b.png"),
        ):
            for a, b in ((left, right), (right, left)):
                self.reject({**page("safe"), a: b"a", b: b"b"}, "NAME_CONFLICT")

    def test_credentials_and_sanitized_errors(self):
        self.reject({**page("safe"), "private-key.txt": b"example"}, "CREDENTIALS")
        for text in (
            'const apiKey="synthetic-example"', '"password":"not-real"',
            "-----BEGIN PRIVATE KEY-----", "Bearer synthetic-credential",
            "https://test:example@fixture.invalid/",
        ):
            self.reject(page(text), "CREDENTIALS")
        self.reject({**page("safe"), "invalid.js": b"\xffPRIVATE"})
        self.reject({**page("safe"), "asset.glb": b"missing"}, "GLB")

    def test_limits_are_inclusive_and_applied_before_decompression(self):
        files = page("safe")
        blob = app.package(files)
        self.assertEqual(app.MAX_ZIP, 100_000_000)
        with patch.object(app, "MAX_ZIP", len(blob)):
            self.assertEqual(app.package(files), blob)
            self.assertEqual(app.verify_package(blob), files)
        with patch.object(app, "MAX_ZIP", len(blob) - 1):
            self.reject(files, "ZIP_SIZE")
            self.reject(blob, "ZIP_SIZE", verify=True)
        with patch.object(app, "MAX_TOTAL", 2), patch.object(
            zipfile.ZipFile, "read", side_effect=AssertionError("untrusted member opened")
        ):
            self.reject(blob, "TOTAL_SIZE", verify=True)
        data = bytearray(blob)
        central = data.index(b"PK\x01\x02")
        struct.pack_into("<I", data, central + 24, app.MAX_FILE + 1)
        with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("member opened")):
            self.reject(bytes(data), "FILE_SIZE", verify=True)

    def test_excess_entry_count_and_noncanonical_duplicates_never_extract(self):
        files = {**page("safe"), "a.png": b"same", "b.png": b"same"}
        blob = app.package(files)
        with patch.object(app, "MAX_FILES", 2):
            self.reject(files, "FILE_COUNT")
            with patch.object(zipfile, "ZipFile", side_effect=AssertionError("opened")):
                self.reject(blob, "FILE_COUNT", verify=True)
        duplicate = blob.replace(b"b.png", b"A.png")
        with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("read member")):
            self.reject(duplicate, "NAME_CONFLICT", verify=True)

    def test_malformed_archives_and_noncanonical_headers_are_rejected(self):
        blob = app.package(page("ok"))
        data = bytearray(blob)
        data[10] ^= 1
        crc = bytearray(blob)
        crc[crc.index(b"PK\x01\x02") + 16] ^= 1
        link = bytearray(blob)
        struct.pack_into("<I", link, link.index(b"PK\x01\x02") + 38, 0o120777 << 16)
        for damaged in (
            b"x", blob[:-1], blob + b"x", b"x" + blob, bytes(data), bytes(crc), bytes(link)
        ):
            self.reject(damaged, verify=True)
        invalid = app._encode({**page("safe"), "../image.png": b"content"})
        self.reject(invalid, "PATH", verify=True)
        invalid = app._encode(page('<img src="absent.png">'))
        self.reject(invalid, "MISSING_ASSET", verify=True)


if __name__ == "__main__":
    unittest.main()
