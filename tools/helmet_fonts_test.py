"""Synthetic, in-memory checks of the restricted root-level CSS substitution."""

import hashlib
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_fonts as fonts  # noqa: E402
import helmet_package as archive  # noqa: E402
import helmet_resources as resources  # noqa: E402


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def item(path, data):
    return {"path": path, "sha256": sha(data)}


def synthetic(ext):
    # Test header bounds only. No operating-system font parser is used.
    sfnt = b"OTTO" if ext == "otf" else b"\0\1\0\0"
    if ext == "woff2":
        head = struct.pack(">4s4sIHHII", b"wOF2", sfnt, 56, 1, 0, 32, 6)
        return head + bytes(24) + b"\0\4" + bytes(6)
    if ext == "woff":
        head = struct.pack(">4s4sIHHI", b"wOFF", sfnt, 68, 1, 0, 32)
        table = struct.pack(">4sIIII", b"name", 64, 4, 4, 0)
        return head + bytes(24) + table + bytes(4)
    table = struct.pack(">4sIII", b"name", 0, 28, 4)
    return sfnt + b"\0\1" + bytes(6) + table + bytes(4)


A = "https://fonts.example/s/v1/a.woff2?part=one&v=%32"
B = "https://fonts.example/s/v1/b.woff2"
PATH = "fonts/demo.woff2"
DATA = synthetic("woff2")
FILES = {PATH: DATA}
TARGET = item(PATH, DATA)


def sheet(source, extra=""):
    return f"@font-face{{font-family:Demo;src:{source};{extra}}}".encode()


class Fonts(unittest.TestCase):
    def test_multiple_subsets_one_pinned_font_preserves_all_other_bytes(self):
        css = (
            '\ufeff@charset "UTF-8";\r\n'
            '/* latin-ext */\n'
            '@font-face {\n'
            "  font-family: 'Sample Sans'; font-style: normal;\n"
            "  font-weight: 100 900; font-stretch: 80% 110%;\n"
            f"  src: url( {A} ) format('woff2');\n"
            "  font-display: swap; unicode-range: U+0000-00ff, U+103?,u+400;\n"
            '}\r\n'
            '/* 字体子集 */\r\n'
            "@FONT-FACE {FONT-FAMILY: 示例; font-style: italic;\n"
            f' SRC: URL("{B}") format("woff2"); unicode-range:U+4E00-9FFF}}\n'
        ).encode()
        original = dict(FILES)
        mapping = {sha(A): dict(TARGET), sha(B): dict(TARGET)}
        self.assertEqual(fonts.locate(css), [
            {"kind": "font", "sha256": sha(A)},
            {"kind": "font", "sha256": sha(B)},
        ])
        converted = fonts.localize(css, FILES, mapping)
        expected = css.replace(A.encode(), b"./fonts/demo.woff2").replace(
            B.encode(), b"./fonts/demo.woff2"
        )
        self.assertEqual(converted, expected)
        self.assertEqual(FILES, original)
        self.assertEqual(fonts.localize(css, FILES, mapping), converted)
        for url in (A, B):
            with self.assertRaisesRegex(ValueError, "^FONT_UNBOUND$"):
                fonts.localize(css, FILES, {sha(url): TARGET})

    def test_multiple_fallbacks_all_formats_and_repeats(self):
        for ext, fmt in (("woff", "woff"), ("woff2", "woff2"), ("ttf", "truetype"),
                         ("otf", "opentype")):
            url = "https://fonts.example/subset." + ext
            data, path = synthetic(ext), "font files/a." + ext
            source = f"url('{url}') format('{fmt}'), url({url})"
            css = sheet(source)
            target = {sha(url): item(path, data)}
            self.assertEqual(fonts.locate(css), [{"kind": "font", "sha256": sha(url)}])
            self.assertEqual(
                fonts.localize(css, {path: data}, target),
                sheet(source.replace(url, "./font%20files/a." + ext)),
            )

    def test_large_subset_sheet_matches_controller_bound(self):
        urls = [f"https://fonts.example/s/{i}.woff2" for i in range(512)]
        css = b"".join(sheet(f"url({url})") for url in urls)
        mapping = {sha(url): TARGET for url in urls}
        self.assertEqual(len(fonts.locate(css)), 512)
        data = fonts.localize(css, FILES, mapping)
        self.assertEqual(data.count(b"./fonts/demo.woff2"), 512)
        with self.assertRaisesRegex(ValueError, "^FONT_LIMIT$"):
            fonts.locate(css + sheet(f"url({A})"))

    def test_explicit_extensionless_endpoint_and_preserved_comment(self):
        url = "https://fonts.example/download?v=25&family=alpha"
        comment = f"/* trace {url} */".encode()
        css = comment + sheet(f"url({url}) format(woff2)")
        self.assertEqual(
            fonts.localize(css, FILES, {sha(url): TARGET}),
            comment + sheet("url(./fonts/demo.woff2) format(woff2)"),
        )
        with self.assertRaisesRegex(ValueError, "^FONT_UNBOUND$"):
            fonts.localize(css, FILES, {sha(url.replace("&", "&amp;")): TARGET})

    def test_full_zip_keeps_all_static_references(self):
        sheet_url = "https://assets.example/fonts.css"
        html = f'<link rel="stylesheet" href="{sheet_url}">'
        css = sheet(f"url({A})")
        files = {"root.css": css, **FILES}
        with self.assertRaisesRegex(ValueError, "^EXTERNAL$"):
            archive.package({**files, "index.html": b'<link rel="stylesheet" href="./root.css">'})
        files["root.css"] = fonts.localize(css, files, {sha(A): TARGET})
        mapping = {sha(sheet_url): item("root.css", files["root.css"])}
        files["index.html"] = resources.localize(html, files, mapping, []).encode()
        self.assertEqual(archive.verify_package(archive.package(files)), files)

    def test_refuses_ambiguous_non_font_or_sensitive_urls(self):
        for value in (
            "http://fonts.example/a.woff2",
            "//fonts.example/a.woff2",
            "/a.woff2",
            "data:font/woff2;base64,AAAA",
            "javascript:run()",
            "https://user@fonts.example/a.woff2",
            "https://fonts.example/a.woff2?%74oken=example",
            "https://fonts.example/a.woff2?signature=example",
            "https://fonts.example/a%0A.woff2",
            "https://fonts.example/b.js",
            "https://fonts.example/a.png",
            "https://fonts.example/a.woff2?part=\x24{item}",
        ):
            with self.assertRaisesRegex(ValueError, "^FONT_[A-Z_]+$"):
                fonts.locate(sheet(f'url("{value}")'))

    def test_rules_are_never_removed_or_implicitly_approved(self):
        css = sheet(f"url({A})")
        for body in (
            css + b"body{font-family:Demo}",
            b"@import 'other.css';" + css,
            b"/*# sourceMappingURL=external */" + css,
            b"/*" + css + b"*/",
            css + b"/*",
            css + b"\x00",
            css + b"\xff",
            css + b"}",
            css[:-1],
            css.replace(b"font-family:Demo;", b""),
            css.replace(b"font-family:Demo;", b"font-family:'</style><script>' ;"),
            css.replace(b"src:", b"src:local(other);src:"),
            css.replace(b"src:", b"src:local(other),"),
            css.replace(b"src:", b"src:var(--font),"),
            css.replace(b"url(", b"u\\72l("),
            sheet(f"url({A})", "font-weight:calc(1 + 2)"),
            sheet(f"url({A})", "unicode-range:U+110000;"),
            sheet(f"url({A})", "behavior:expression(run());"),
            sheet(f"url({A})", "background:url(/other.png)"),
            sheet(f"url({A}) format('woff')"),
            sheet(f"url({A}) format('woff2') tech(unknown)"),
            sheet(f"url({A}),url(/other.woff2)"),
        ):
            with self.assertRaisesRegex(ValueError, "^FONT_[A-Z_]+$"):
                fonts.localize(body, FILES, {sha(A): TARGET})

    def test_rejects_bad_mapping_unapproved_endpoint_or_conflicting_digest(self):
        css = sheet(f"url({A})")
        for mapping in (
            {sha(A): {**TARGET, "hidden": True}},
            {A: TARGET},
            {},
            {sha(A): dict(TARGET, sha256="a" * 64)},
            {sha(A): dict(TARGET, path="missing.woff2")},
            {sha(A): TARGET, sha(B): TARGET},
            {sha(A): TARGET, sha(B): dict(TARGET, sha256="b" * 64)},
            {sha(A.replace("%32", "2")): TARGET},
        ):
            with self.assertRaisesRegex(ValueError, "^FONT_[A-Z_]+$"):
                fonts.localize(css, FILES, mapping)
        for path in ("../a.woff2", "/a.woff2", "a.woff2#x", "a\\b.woff2", "a.js"):
            with self.assertRaisesRegex(ValueError, "^FONT_[A-Z_]+$"):
                fonts.localize(css, {path: DATA}, {sha(A): item(path, DATA)})

    def test_wrong_font_bytes_cannot_be_laundered_by_approval(self):
        for data in (
            b"<html>failure</html>", DATA[:-1], DATA + b"x", b"wOF2",
            DATA[:4] + b"fake" + DATA[8:], synthetic("woff"),
        ):
            with self.assertRaisesRegex(ValueError, "^FONT_(TYPE|CONTENT)$"):
                fonts.localize(sheet(f"url({A})"), {PATH: data}, {sha(A): item(PATH, data)})
        with self.assertRaisesRegex(ValueError, "^FONT_TYPE$"):
            fonts.localize(
                sheet(f"url({A})"),
                {"other.ttf": synthetic("ttf")},
                {sha(A): item("other.ttf", synthetic("ttf"))},
            )


if __name__ == "__main__":
    unittest.main()
