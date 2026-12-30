"""Only synthetic HTML and in-memory bytes. No browser, network, or project checkout."""

import base64
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_package as archive  # noqa: E402
from helmet_resources import localize, locate  # noqa: E402


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def item(path, contents):
    return {"path": path, "sha256": sha(contents)}


CSS = "https://fonts.example/css2?family=Example+Sans:wght@400;600&display=swap"
LIB = "https://cdn.example/lib%2Emin.js?v=2#build"
ORIGIN = "https://fonts.example"
DNS = "https://data.example/"
BODY = b"window.exportSynthetic = function () { return true; };"
TAG = f'<script src="{LIB}"></script>'


class Resources(unittest.TestCase):
    def test_end_to_end_verified_zip_and_exact_spans(self):
        css = b'@font-face {font-family:Example;src:url("./a.woff2")}'
        sri = "sha384-" + base64.b64encode(hashlib.sha384(BODY).digest()).decode()
        font = CSS.replace("&", "&amp;")
        html = (
            '<!doctype html><html><head>中文\r\n'
            f'<LINK rel="preconnect" href="{ORIGIN}" crossorigin>\r\n'
            f'<link href="{DNS}" rel=dns-prefetch />\n'
            f'<LINK REL="StyleSheet"\n HREF = \'{font}\' media=all>\n'
            f'<script defer crossorigin="anonymous" integrity="{sri}" src="{LIB}"></script>'
            '</head><body>保留</body></html>'
        )
        self.assertEqual(locate(html), [
            {"kind": "preconnect", "sha256": sha(ORIGIN)},
            {"kind": "dns-prefetch", "sha256": sha(DNS)},
            {"kind": "stylesheet", "sha256": sha(CSS)},
            {"kind": "script", "sha256": sha(LIB)},
        ])
        files = {"fonts/a.css": css, "fonts/a.woff2": b"synthetic", "dist/lib.js": BODY}
        mapping = {sha(CSS): item("fonts/a.css", css), sha(LIB): item("dist/lib.js", BODY)}
        hints = [sha(DNS), sha(ORIGIN)]
        expected = (
            '<!doctype html><html><head>中文\r\n\r\n\n'
            '<LINK REL="StyleSheet"\n HREF = \'./fonts/a.css\' media=all>\n'
            f'<script defer crossorigin="anonymous" integrity="{sri}" src="./dist/lib.js"></script>'
            '</head><body>保留</body></html>'
        )
        converted = localize(html, files, mapping, hints)
        self.assertEqual(converted, expected)
        self.assertEqual(locate(converted), [])
        self.assertEqual(localize(html, files, mapping, hints), converted)
        self.assertEqual(len(files), 3)
        files["index.html"] = converted.encode()
        self.assertEqual(archive.verify_package(archive.package(files)), files)

    def test_all_media_and_quoted_filename(self):
        origin = "https://media.example/"
        html, expected, files, mapping = "", "", {}, {}
        for tag, src, path, attrs in (
            ("img", "p", "a b/图&.png", 'alt="src=/fake"'),
            ("audio", "a", "audio.ogg", "controls"),
            ("video", "b", "movie.mp4", "playsinline"),
            ("source", "c", "track.m4a", 'type="audio/mp4"'),
        ):
            url, data = origin + src, b"synthetic" + src.encode()
            files[path] = data
            mapping[sha(url)] = item(path, data)
            html += f"<{tag} {attrs} src={url}>"
            target = path if tag != "img" else "a%20b/%E5%9B%BE%26.png"
            expected += f"<{tag} {attrs} src=./{target}>"
        self.assertEqual(localize(html, files, mapping, []), expected)
        archive.package({"index.html": expected.encode(), **files})

    def test_no_rewriting_inert_inline_or_nonresource_text(self):
        html = (
            f'<!-- {TAG} --><template>{TAG}</template>'
            f'<textarea>{TAG}</textarea><title>{TAG}</title>'
            f'<noscript>{TAG}</noscript>'
            f'<script>const src="{LIB}";</script>'
            f'<style>i::after{{content:"{LIB}"}}</style>'
            f'<a href="{LIB}">link</a><img data-src="{LIB}" src="local.jpg">'
            f'<div title=\'{TAG}\'></div>'
        )
        self.assertEqual(locate(html), [])
        self.assertEqual(localize(html, {}, {}, []), html)
        files, mapping = {"x.js": BODY}, {sha(LIB): item("x.js", BODY)}
        with self.assertRaisesRegex(ValueError, "^RESOURCE_UNUSED$"):
            localize(html, files, mapping, [])
        self.assertEqual(localize(html + TAG, files, mapping, []),
                         html + '<script src="./x.js"></script>')

    def test_digest_binds_original_url_and_file(self):
        files = {"a.js": BODY}
        mapping = {sha(LIB): item("a.js", BODY)}
        for url in (LIB.replace("%2E", "."), LIB[:-1], LIB.replace("v=2", "v=1")):
            with self.assertRaisesRegex(ValueError, "^RESOURCE_UNBOUND$"):
                localize(TAG.replace(LIB, url), files, mapping, [])
        with self.assertRaisesRegex(ValueError, "^RESOURCE_HASH$"):
            localize(TAG, {"a.js": BODY + b" "}, mapping, [])
        with self.assertRaisesRegex(ValueError, "^RESOURCE_PATH$"):
            localize(TAG, {}, mapping, [])
        with self.assertRaisesRegex(ValueError, "^RESOURCE_UNBOUND$"):
            localize(TAG, {}, {}, [])

    def test_invalid_mapping_and_duplicate_declarations(self):
        files = {"a.js": BODY}
        t = item("a.js", BODY)
        mapping = {sha(LIB): t}
        for html, data, hints in (
            (TAG + TAG, mapping, []),
            (TAG, {**mapping, sha(ORIGIN): t}, []),
            (TAG, mapping, [sha(LIB)]),
            (TAG, mapping, [sha(DNS), sha(DNS)]),
            (TAG, mapping, [sha(ORIGIN)]),
            (TAG, {sha(LIB): {**t, "drop": True}}, []),
            (TAG, {sha(LIB): {**t, "sha256": "BAD"}}, []),
            (TAG, {LIB: t}, []),
            (TAG, mapping, [DNS]),
            (TAG, mapping, None),
            (TAG, [], []),
        ):
            with self.subTest(case=type(hints)), self.assertRaisesRegex(ValueError, "^RESOURCE"):
                localize(html, files, data, hints)

    def test_preconnect_removal_is_single_purpose(self):
        for link in (
            f'<link rel="preconnect stylesheet" href="{ORIGIN}">',
            f'<link rel=preconnect href="{ORIGIN}" onload="boot()">',
            f'<link rel=preconnect href="{ORIGIN}" id="x">',
            f'<link rel=dns-prefetch href="{ORIGIN}" integrity="bad">',
            f'<link rel=preconnect href="{ORIGIN}" crossorigin="use-credentials">',
            f'<link rel=preconnect href="{ORIGIN}/data">',
            f'<link rel=preconnect href="{ORIGIN}?x=1">',
            f'<link rel=preload href="{ORIGIN}">',
            f'<link rel=stylesheet href="{ORIGIN}">',
            f'<img src="{ORIGIN}">',
        ):
            with self.assertRaisesRegex(ValueError, "^RESOURCE"):
                localize(link, {}, {}, [sha(ORIGIN)])
        with self.assertRaisesRegex(ValueError, "^RESOURCE_HINT$"):
            localize(f'<link rel=preconnect href="{ORIGIN}">', {}, {}, [])

    def test_no_ambiguous_or_sensitive_urls_or_raw_values_in_errors(self):
        for url in (
            "http://cdn.example/a.js", "//cdn.example/a.js", r"https:\\cdn.example\a.js",
            "https:///cdn.example/a.js", " https://cdn.example/a.js", "https://user@cdn.example/",
            "https://cdn.example/a?access_token=marked", "https://cdn.example/a?%74oken=marked",
            "https://cdn.example/a?si%67nature=marked", "https://cdn.example/a?x=1&amp;key=marked",
            "https://cdn.example/a%0A.js", "https://cdn.example/a?%2574oken=marked",
            "https://cdn.example:8080/a.js", "https://127.0.0.1/", "javascript:run()",
        ):
            with self.assertRaisesRegex(ValueError, "^RESOURCE_[A-Z_]+$"):
                locate(f'<script src="{url}"></script>')

    def test_type_path_and_attributes(self):
        for path in ("/a.js", "../a.js", ".env.js", "a.js?x", "a.zip", "a.css", "a.svg"):
            with self.assertRaisesRegex(ValueError, "^RESOURCE_(PATH|KIND)$"):
                localize(TAG, {path: BODY}, {sha(LIB): item(path, BODY)}, [])
        bad = (
            f'<script src="{LIB}" SRC="b.js"></script>',
            f'<script type="importmap" src="{LIB}"></script>',
            f'<source type="video/mp4" src="{LIB}">',
            f'<base href="{ORIGIN}">{TAG}',
        )
        for html in bad:
            with self.assertRaisesRegex(ValueError, "^(RESOURCE_[A-Z_]+|BASE)$"):
                localize(html, {"a.js": BODY}, {sha(LIB): item("a.js", BODY)}, [])

    def test_conflicting_integrity_never_stripped(self):
        good = "sha256-" + base64.b64encode(hashlib.sha256(BODY).digest()).decode()
        for sri in ("", " ", "md5-x", "sha256-mismatch", good + " sha512-mismatch"):
            html = f'<script src="{LIB}" integrity="{sri}"></script>'
            with self.assertRaisesRegex(ValueError, "^RESOURCE_INTEGRITY$"):
                localize(html, {"a.js": BODY}, {sha(LIB): item("a.js", BODY)}, [])

    def test_pin_must_be_a_usable_text_resource(self):
        for data in (b" \n", b"\xef\xbb\xbf", b"\x00", b"\xff", b"<html>Oops</html>"):
            with self.assertRaisesRegex(ValueError, "^RESOURCE_CONTENT$"):
                localize(TAG, {"a.js": data}, {sha(LIB): item("a.js", data)}, [])
        path = "broken-\ud800.js"
        with self.assertRaisesRegex(ValueError, "^RESOURCE_PATH$"):
            localize(TAG, {path: BODY}, {sha(LIB): item(path, BODY)}, [])

    def test_zip_refuses_remaining_external_loads(self):
        css = b'@font-face{src:url(https://cdn.example/a.woff2)}'
        files = {"a.css": css}
        html = f'<link rel="stylesheet" href="{CSS}">'
        mapping = {sha(CSS): item("a.css", css)}
        converted = localize(html, files, mapping, [])
        with self.assertRaisesRegex(ValueError, "^EXTERNAL$"):
            archive.package({"index.html": converted.encode(), **files})


if __name__ == "__main__":
    unittest.main()
