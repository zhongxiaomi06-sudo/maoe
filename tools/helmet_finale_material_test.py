"""Synthetic swatches and chapter values. No source scripts or renderer."""

import base64
import copy
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_finale_material as gate  # noqa: E402
from helmet_collection_fixture import _png, _WEBP  # noqa: E402

KEYS, h = gate.KEYS, gate.h


def _chunk(tag, payload):
    return tag + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) % 2)


def _webp(raw):
    return b"RIFF" + struct.pack("<I", len(raw)+4) + b"WEBP" + raw


def _header(w=16, flag=0):
    return _chunk(b"VP8X", bytes([flag, 0, 0, 0, w-1, 0, 0, 15, 0, 0]))


def _row(key, blob):
    return dict(key=key, origin=h.sha(key.encode()), sha256=h.sha(blob), bytes=len(blob),
                width=16, height=16)


def _fixture():
    rows, base = [], {"maoe-progress.js": b"/* synthetic */"}
    for i in range(25):
        key = {9: "a9.webp", 16: "b7.png"}.get(i, f"sample{i}.png")
        blob = base64.b64decode(_WEBP[9]) if i == 9 else _png(f"3491{i:02x}")
        base[key] = blob
        rows.append(_row(key, blob))
    first = [{k: v for k, v in r.items() if k not in ("width", "height")} for r in rows[:10]]
    second = [rows[10], rows[1], *rows[11:16], dict(rows[16], key="early.png"), rows[9]]
    third = [*rows[17:23], rows[5], *rows[23:], rows[7], rows[9]]
    words = ["山间点心", "小熊沿着石子路走来，篮子里装着几颗果子。山风轻轻吹动了树叶，小鸟也探出头来看热闹。",
             "先淋糖浆，再撒果仁。", "每一块点心都撒上了小果仁。"]
    chapter = dict(back=KEYS[0], stamp=KEYS[1], plate=dict(x=50, y=73, width=39, steps=list(KEYS[2:6])),
                   left=dict(x=86, y=57, w=12, angle=8, src=KEYS[6]),
                   right=dict(x=13, y=65, w=17, angle=-10, src=KEYS[1]), times=2,
                   action="example", label="山 · 午后的点心", help="先浇糖浆再撒果仁",
                   title=words[0], prompt=words[2], end=words[3],
                   color="rgba(240,130,22,.5)", glow="rgba(240,130,25,.57)")
    assets, images = [], []
    for i, key in enumerate(KEYS):
        blob = base[key] if key in base else base64.b64decode(_WEBP[5]) if i == 0 else _png(f"af12{i:02x}")
        assets.append(_row(key, blob))
        images.append(base64.b64encode(blob).decode())
    part = dict(chapter=chapter, assets=assets, words=words, images=images,
                **{k: h.sha(k.encode()) for k in ("finale", "notice", "phrase", "proof")})
    return dict(first=dict(assets=first), second=dict(assets=second), third=dict(assets=third),
                fourth=part), base


class MaterialTest(unittest.TestCase):
    def setUp(self):
        self.req, self.base = _fixture()
        self.part = self.req["fourth"]
        self.chapter = self.part["chapter"]

    def reject(self, code=None):
        with self.assertRaisesRegex(ValueError, "^FINALE_" + (code or "[A-Z_]+") + "$"):
            gate.material(self.req, self.base)

    def replace(self, index, blob):
        self.part["images"][index] = base64.b64encode(blob).decode()
        self.part["assets"][index].update(sha256=h.sha(blob), bytes=len(blob))

    def test_six_extra_only_and_roundtrip_under_key_sorting(self):
        before = copy.deepcopy((self.req, self.base))
        result = gate.material(self.req, self.base)
        self.assertEqual((self.req, self.base), before)
        expected = {KEYS[i]: base64.b64decode(self.part["images"][i]) for i in (0, 2, 3, 4, 5, 6)}
        self.assertEqual(expected, result)
        self.assertEqual(gate.material(json.loads(h.canonical(self.req)), self.base), result)
        self.assertFalse(result.keys() & self.base.keys())

    def test_strict_scope_and_unique_pins(self):
        for k, v in (("proof", "F"*64), ("phrase", self.part["notice"]), ("finale", {}),
                     ("notice", "a"*63), ("debug", True), ("images", []), ("assets", None)):
            with self.subTest(field=k):
                self.req["fourth"] = dict(self.part, **{k: v})
                self.reject()

    def test_prior_set_and_each_reused_original(self):
        for book, i in (("first", 9), ("second", 7), ("third", 10)):
            row = self.req[book]["assets"][i]
            old = row["origin"]
            row["origin"] = "9"*64
            self.reject()
            row["origin"] = old
        original = self.req["second"]["assets"][7]
        original["height"] += 1
        self.reject("SHARED")
        original["height"] -= 1
        self.base["b7.png"], self.base["sample1.png"] = self.base["sample1.png"], self.base["b7.png"]
        self.reject("SHARED")
        del self.base["maoe-progress.js"]
        self.reject("BASE")

    def test_origin_content_and_shared_key_cannot_be_substituted(self):
        for i, row in enumerate(self.part["assets"]):
            with self.subTest(row=i):
                old = row["origin"]
                row["origin"] = self.req["third"]["assets"][0]["origin"]
                self.reject("SHARED")
                row["origin"] = old
        self.replace(2, self.base["sample3.png"])
        self.reject("SHARED")
        self.replace(2, base64.b64decode(self.part["images"][3]))
        self.reject("DUPLICATE")

    def test_asset_rows_are_exact_and_base64_is_canonical(self):
        rows = self.part["assets"]
        for i, original in enumerate(rows):
            for field, value in (("key", "../bad.png"), ("width", True), ("height", 17),
                                 ("bytes", 31), ("sha256", "f"*64), ("other", None)):
                with self.subTest(index=i, field=field):
                    rows[i] = dict(original, **{field: value})
                    self.reject()
            rows[i] = original
        self.part["images"][2] = "!" + self.part["images"][2][1:]
        self.reject("BYTES")

    def test_webp_three_headers_and_rejections_even_with_matching_digest(self):
        lossless = base64.b64decode(_WEBP[5])[12:]
        lossy = _chunk(b"VP8 ", b"\x10\0\0\x9d\x01\x2a\x10\0\x10\0" + bytes(8))
        for chunks in (lossy, _header() + lossy, _header() + lossless):
            self.replace(0, _webp(chunks))
            self.assertEqual(gate.material(self.req, self.base)[KEYS[0]], _webp(chunks))
        self.replace(0, _webp(_header()))
        self.reject("ROW")  # A bare 30-byte extended header is below the row minimum.
        for chunks in (_header() + _chunk(b"EXIF", b"ab"),
                       _header(15) + lossless, _header(flag=2) + lossless,
                       lossy[:11] + b"x" + lossy[12:], lossless[:-1], lossless * 2,
                       _header() + lossy[:14] + b"x" + lossy[15:]):
            self.replace(0, _webp(chunks))
            self.reject("WEBP")

    def test_chapter_shape_numeric_geometry_and_ordered_frames(self):
        for k, value in (("times", True), ("times", 3), ("angle", 0), ("__proto__", "example"),
                         ("constructor", "example"), ("more", []), ("bad-key", {}),
                         ("one", {"two": {"three": {"four": {"five": {"six": 2}}}}}),
                         ("back", KEYS[1]), ("more", KEYS[7]), ("filter", "example"),
                         ("action", "rgba(1,2,3,.4);"), ("color", "rgba(999,120,10,.4)"),
                         ("color", "url(../test.png)"), ("glow", self.chapter["color"])):
            with self.subTest(field=k, value=value):
                self.part["chapter"] = dict(self.chapter, **{k: value})
                self.reject()

    def test_precise_text_and_caption_binding(self):
        for i, word in enumerate(self.part["words"].copy()):
            self.part["words"][i] = "<" + word[1:]
            self.reject("WORDS")
            self.part["words"][i] = word
        for k in ("title", "prompt", "end"):
            self.part["chapter"] = dict(self.chapter, **{k: "草" + self.chapter[k][1:]})
            self.reject()

    def test_punctuation_sequence_and_label_split(self):
        for i in (1, 2, 3):
            words = self.part["words"].copy()
            words[i] = words[i].translate(str.maketrans("，。", "。，"))
            self.req["fourth"] = dict(self.part, words=words)
            self.reject("WORDS")
        self.req["fourth"] = dict(self.part, chapter=dict(self.chapter, label="山间 · 午后点心"))
        self.reject()

    def test_light_shapes_without_assuming_field_order_or_owner(self):
        self.chapter["plate"]["color"] = self.chapter.pop("color")
        self.assertEqual(len(gate.material(self.req, self.base)), 6)
        for bad in ("rgba(111,222,3,0.5)", "rgba(230,120,334,.4)", "rgba(12,234,223,.4)",
                    "rgba(240,130,22, .5)", "RGBA(240,130,22,.5)", "rgba(240,130,22,.15)"):
            self.chapter["plate"]["color"] = bad
            self.reject()

    def test_geometry_and_frames_cannot_trade_places(self):
        top = copy.deepcopy(self.chapter)
        top["steps"] = top["plate"].pop("steps")
        self.part["chapter"] = top
        self.reject()  # The empty vessel or the stray array can be inspected first.
        for frames in (list(reversed(KEYS[2:6])), [KEYS[2]]*4):
            self.part["chapter"] = dict(self.chapter, plate=dict(self.chapter["plate"], steps=frames))
            self.reject("LIST")
        self.part["chapter"] = self.chapter
        self.chapter["left"]["src"], self.chapter["right"]["src"] = KEYS[1], KEYS[6]
        self.reject("GEOMETRY")


if __name__ == "__main__":
    unittest.main()
