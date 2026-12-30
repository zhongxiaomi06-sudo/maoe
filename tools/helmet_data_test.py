"""Synthetic projections only. No project, browser, provider or remote resource."""

import base64
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_data as data  # noqa: E402
import helmet_package as archive  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
PATH = "art/图 1.png"
URL = "https://cdn.example/a%2Eb.png?a=1&b=2#v1"


def sha(value):
    return hashlib.sha256(value.encode() if type(value) is str else value).hexdigest()


def raw(value):
    return json.dumps(value, separators=(",", ":")).encode()


def mapping(url=URL, path=PATH, image=PNG):
    return {sha(url): {"path": path, "sha256": sha(image)}}


class Projection(unittest.TestCase):
    def reject(self, payload, fields=None, images=None, files=None, code=None):
        with self.assertRaises(ValueError) as caught:
            data.project(
                payload,
                ["quiz"] if fields is None else fields,
                {} if images is None else images,
                {} if files is None else files,
            )
        message = str(caught.exception)
        self.assertRegex(message, r"^DATA_[A-Z_]+$")
        if code:
            self.assertEqual(message, code)

    def test_projection_round_trips_independent_json_only(self):
        quiz = [
            {
                "id": "q1",
                "text": "你选 A/B？\nA：甜，B：咸。\n下一题 🥕",
                "options": [True, False, None, 2.5],
                "scores": {"A": 1, "B": -1},
                "cover": URL,
                "alt": [URL],
            }
        ]
        payload = raw(
            {
                "skip": {"phone": "private", "link": "https://other.example/"},
                "quiz": quiz,
                "标题": "甜 & 咸",
            }
        )
        payload = payload.replace(b"/", rb"\/").replace(b"&", rb"\u0026")
        files = {
            PATH: PNG,
            "index.html": b'<script src="./play.js"></script>',
            "play.js": b'fetch("./content.json")',
        }
        original = files.copy()
        with patch("socket.socket", side_effect=AssertionError("unexpected network")):
            result = data.project(payload, ["标题", "quiz"], mapping(), files)
            self.assertEqual(result, data.project(payload, ["标题", "quiz"], mapping(), files))
        self.assertEqual(files, original)
        path = "./art/%E5%9B%BE%201.png"
        quiz[0].update(cover=path, alt=[path])
        self.assertEqual(json.loads(result), {"标题": "甜 & 咸", "quiz": quiz})
        for excluded in (b"private", b"skip", b"https", b"cdn.example", b"<script"):
            self.assertNotIn(excluded, result)
        self.assertIn("甜".encode(), result)
        files["content.json"] = result
        self.assertEqual(archive.verify_package(archive.package(files)), files)

    def test_only_exact_decoded_url_can_select_verified_bytes(self):
        payload = raw({"quiz": URL})
        for other in (
            URL.lower(),
            URL.split("#")[0],
            URL.replace("%2E", "."),
            URL.replace("a=1&b=2", "b=2&a=1"),
            URL + "x",
        ):
            self.reject(payload, images=mapping(other), files={PATH: PNG})
        for images, files in [
            ({}, {PATH: PNG}),
            (mapping(), {}),
            (mapping(), {PATH: PNG + b"x"}),
            (mapping(image=b"wrong"), {PATH: PNG}),
            (mapping(), {PATH: bytearray(PNG)}),
            ({URL: mapping()[sha(URL)]}, {PATH: PNG}),
            ({sha(URL): {**mapping()[sha(URL)], "extra": True}}, {PATH: PNG}),
            ({sha(URL): {"path": PATH, "sha256": sha(PNG).upper()}}, {PATH: PNG}),
        ]:
            self.reject(payload, images=images, files=files)
        self.reject(
            raw({"quiz": True, "ignored": URL}),
            images=mapping(),
            files={PATH: PNG},
            code="DATA_UNUSED",
        )
        self.reject(
            raw({"quiz": URL}),
            images={**mapping(), **mapping(URL + "2", "x.png")},
            files={PATH: PNG, "x.png": PNG},
            code="DATA_UNUSED",
        )

    def test_reject_unsafe_images_even_if_approved(self):
        for url in [
            "http://cdn.example/a",
            "https://foo:bar@cdn.example/a",
            "https://127.0.0.1/a",
            "https://local.internal/a",
            URL + "\n",
            "https://cdn.example/a?api%5fkey=test",
            "https://cdn.example/a?token=abcd",
            "https://cdn.example/%0a",
            "https://cdn.example/%ZZ",
        ]:
            self.reject(raw({"quiz": url}), images=mapping(url), files={PATH: PNG})
        for path in [
            "../art.png",
            "a/../../x.png",
            "a/%2e%2e.png",
            "a\\x.png",
            "/art.png",
            "https://cdn.example/x.png",
            "a/.private.png",
            "con.png",
            "a.gif",
            "a.js",
            "a.svg",
            "a.png#x",
            "a.png?x",
            "art/access_token.png",
        ]:
            self.reject(raw({"quiz": URL}), images=mapping(path=path), files={path: PNG})
        for blob in [
            b"",
            b"<script>throw 1</script>",
            b"<svg/>",
            PNG + b"-----BEGIN " + b"PRIVATE KEY-----",
        ]:
            self.reject(raw({"quiz": URL}), images=mapping(image=blob), files={PATH: blob})
        self.reject(raw({"quiz": URL}), images=mapping(), files={PATH: PNG, PATH.upper(): PNG})

    def test_bound_replacement_expansion_before_serialization(self):
        url, path = "https://x.example/i", "图" * 76 + ".png"
        payload = raw({"quiz": [url] * 6000})
        with patch.object(
            data.json, "dumps", side_effect=AssertionError("unbounded serialization")
        ):
            self.reject(payload, images=mapping(url, path), files={path: PNG}, code="DATA_LIMIT")

    def test_fields_duplicate_and_reserved_names(self):
        payload = raw({"quiz": {"q": "hello"}})
        for fields in [[], ["quiz", "quiz"], ["absent"], ["quiz.q"], [1], "quiz", ["*"]]:
            self.reject(payload, fields=fields)
        for key in (
            "__proto__",
            "constructor",
            "prototype",
            "toJSON",
            "a.b",
            "../q",
            "innerHTML",
            "onerror",
            "userInfo",
            "个人信息",
            "accessToken",
            "api_key",
            "authToken",
            "openId",
            "user_ID",
            "fullName",
            "email",
            "手机号",
            "身份证",
            "cookie",
            "credentials",
            "gpsLocation",
            "sessionId",
            "password",
            "privateKey",
            "apiSecret",
            "token",
            "phoneNumber",
        ):
            self.reject(raw({"quiz": [{"deep": {key: "x"}}]}))
            self.reject(raw({key: "x"}), fields=[key])
        for payload in [
            rb'{"quiz":1,"qu\u0069z":2}',
            rb'{"quiz":{"Q":1,"q":2}}',
            rb'{"quiz":1,"drop":{"a":1,"a":1}}',
            rb'{"quiz":{"\uff41":1,"a":2}}',
        ]:
            self.reject(payload)

    def test_count_label_does_not_allow_path_or_template_expressions(self):
        labels = ["{{now}} / {{maximum}}", "{{step_2}} / 9 单位"]
        self.assertEqual(
            json.loads(data.project(raw({"quiz": labels}), ["quiz"], {}, {}))["quiz"], labels
        )
        for label in (
            "{{n}} / 7 /x",
            "{{n}} / ../../x",
            "{{n}} / {{a.b}}",
            "{{n}} / 1 file.png",
            "{{n}} / 0 ?q=1",
            "{{n}} / 1 天\\n",
            "{{n}} / 9 <img>",
            "{{n}} / 5 http://a",
            "{{n}} / {{value()}}",
            "{{n}} / 7 .",
            "{{n}} ／ 2",
        ):
            with self.subTest(label=label):
                self.reject(raw({"quiz": label}))

    def test_prohibit_remote_private_or_active_text_at_any_depth(self):
        for text in [
            "See " + URL,
            "//cdn.example/path",
            "http:%2f%2fcdn.example",
            "cdn.example/path",
            "ApiKey:sample",
            "open_id=x",
            "127.0.0.1",
            "onerror=alert(1)",
            "ｈｔｔｐｓ：／／cdn.example",
            "HTTPS://CDN.EXAMPLE/X",
            r"https:\u002f\u002fcdn.example",
            "https%3A%2F%2Fcdn.example",
            "data:image/png;base64,AA==",
            "javascript:alert(1)",
            "java\nscrip\tt:alert(1)",
            "/\r/host/x",
            "</script><script>1",
            "&#60;script&#62;",
            "url(https://cdn.example/x)",
            "file:/private/test",
            "/Users/demo/tmp.json",
            "../escape",
            "folder/../../escape",
            r"C:\data",
            "text\u0000",
            "\u202ehidden",
            "test@example.org",
            "13800000000",
            "身份证：110000200001010000",
            "Bearer abcdef123456",
            "token=synthetic",
            "sk-" + "a" * 40,
            "-----BEGIN " + "PRIVATE KEY-----",
        ]:
            with self.subTest(value=text):
                self.reject(raw({"quiz": [{"title": text}]}))
        self.reject(raw({"quiz": 13800000000}))

    def test_strict_json_and_limits(self):
        for payload in [
            b"",
            "{}",
            b"\xff",
            b"\xef\xbb\xbf{}",
            b"[]",
            b"null",
            b"{}{}",
            rb'{"quiz":"\ud800"}',
            b'{"quiz":NaN}',
            b'{"quiz":Infinity}',
            b'{"quiz":1e400}',
            b'{"quiz":1e-500}',
            b'{"quiz":9007199254740992}',
            b'{"quiz":' + b"1" * 5000 + b"}",
            b'{"quiz":' + b"[" * 2000 + b"]" * 2000 + b"}",
            raw({"quiz": "文" * 12000}),
            raw({"quiz": [1] * 50001}),
            b" " * 4_000_001,
        ]:
            self.reject(payload)
        self.reject(raw({"quiz": []}), fields=["f" + str(i) for i in range(65)])
        self.reject(raw({"quiz": []}), images={str(i): {} for i in range(513)})


if __name__ == "__main__":
    unittest.main()
