"""Small, synthetic, in-memory atlas cases. No assets or image libraries."""

import hashlib
import struct
import sys
import unittest
import zlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_atlas_png as atlas  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n"


def chunk(kind, payload=b""):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload)))


def header(w=1, h=1, depth=8, kind=6, compression=0, method=0, interlace=0):
    return chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind,
                                     compression, method, interlace))


def sha(data):
    return hashlib.sha256(data).hexdigest()


END = chunk(b"IEND")
HEAD = header()
RAW = b"\0\x44\x55\x66\xff"
STREAM = zlib.compress(RAW)
DATA = chunk(b"IDAT", STREAM)
PLTE = chunk(b"PLTE", b"\x44\x55\x66")
TEXT = chunk(b"tEXt", b"demo\0sample")


def fixture():
    blobs = []
    for i in range(22):
        rgb = i == 21
        row = bytes([0, i, 0, 10] + ([] if rgb else [255]))
        blobs.append(PNG + header(kind=2 if rgb else 6) + chunk(b"IDAT", zlib.compress(row)) + END)
    rows = [[sha(bytes([i])), sha(blob), len(blob)] for i, blob in enumerate(blobs)]
    return rows, blobs


class AtlasPNG(unittest.TestCase):
    def check_bad(self, rows, blobs, code):
        with self.assertRaisesRegex(ValueError, "^ATLAS_" + code + "$"):
            atlas.verify(rows, blobs)

    def image(self, blob, error, index=0):
        rows, blobs = fixture()
        blobs[index] = blob
        rows[index][1:] = [sha(blob), len(blob)]
        self.check_bad(rows, blobs, error)

    def test_sizes_preserve_input_and_split_zlib_chunks(self):
        rows, blobs = fixture()
        raw = b"".join(bytes([i]) + bytes(range(12)) for i in range(5))
        parts = b"".join(chunk(b"IDAT", bytes([v])) for v in zlib.compress(raw))
        blobs[9] = PNG + header(3, 5) + PLTE + parts + TEXT + END
        rows[9][1:] = [sha(blobs[9]), len(blobs[9])]
        expected = [[1, 1] for _ in range(22)]
        expected[9] = [3, 5]
        before = deepcopy((rows, blobs))
        for cap in (3, 16, 65536):
            with self.subTest(cap=cap), patch.object(atlas, "_BLOCK", cap):
                self.assertEqual(atlas.verify(rows, blobs), expected)
        self.assertEqual((rows, blobs), before)

    def test_binding_shape(self):
        rows, blobs = fixture()
        for bad in (None, tuple(rows), rows[:21], rows + [rows[-1]],
                    [tuple(rows[0]), *rows[1:]], [[], *rows[1:]]):
            self.check_bad(bad, blobs, "ROWS")
        for bad in (None, tuple(blobs), blobs[:-1], blobs + [blobs[-1]]):
            self.check_bad(rows, bad, "ROWS")
        for value in (True, None, 0, len(blobs[0])+1, float(len(blobs[0]))):
            bad = deepcopy(rows)
            bad[0][2] = value
            self.check_bad(bad, blobs, "BYTES")
        for bad in (bytearray(blobs[0]), memoryview(blobs[0]), None):
            self.check_bad(rows, [bad, *blobs[1:]], "BYTES")

    def test_binding_before_decode(self):
        rows, blobs = fixture()
        for column in (0, 1):
            for invalid in ("a"*63, "z"*64, "A"*64, True, b"a"*64, "a"*64+"\n"):
                bad = deepcopy(rows)
                bad[0][column] = invalid
                self.check_bad(bad, blobs, "HASH")
            duplicate = deepcopy(rows)
            duplicate[1][column] = rows[0][column]
            self.check_bad(duplicate, blobs, "DUPLICATE")
        self.check_bad(rows, [blobs[1], blobs[0], *blobs[2:]], "HASH")
        blobs[0] = b"invalid"
        rows[0][1:] = [sha(blobs[0]), len(blobs[0])]
        rows[-1][1] = "b"*64
        self.check_bad(rows, blobs, "HASH")

    def test_limits_without_large_fixtures(self):
        rows, blobs = fixture()
        maximum, total = max(map(len, blobs)), sum(map(len, blobs))
        with patch.object(atlas, "_MAX_BYTES", maximum), patch.object(atlas, "_TOTAL_BYTES", total):
            self.assertEqual(len(atlas.verify(rows, blobs)), 22)
        for key, limit, code in (("_MAX_BYTES", maximum-1, "LIMIT"),
                                 ("_TOTAL_BYTES", total-1, "LIMIT"),
                                 ("_TOTAL_PIXELS", 21, "DIMENSIONS"),
                                 ("_MAX_CHUNKS", 2, "LIMIT")):
            with self.subTest(key=key), patch.object(atlas, key, limit):
                self.check_bad(rows, blobs, code)

    def test_header_dimensions_and_kind(self):
        for w, h in ((0, 1), (1, 0), (8193, 1), (1, 8193), (8192, 8192), (2**32-1, 1)):
            self.image(PNG + header(w, h) + DATA + END, "DIMENSIONS")
        for bad in (header(depth=16), header(kind=2), header(kind=3), header(compression=1),
                    header(method=1), header(interlace=1)):
            self.image(PNG + bad + DATA + END, "FORMAT")
        self.image(PNG + HEAD + DATA + END, "FORMAT", 21)
        self.image(PNG + chunk(b"IHDR", b"") + DATA + END, "HEADER")
        self.image(PNG + TEXT + HEAD + DATA + END, "HEADER")

    def test_chunk_framing_crc_and_order(self):
        valid = PNG + HEAD + DATA + END
        self.image(valid[1:], "SIGNATURE")
        for i in (len(PNG)+9, len(PNG+HEAD)+9, len(valid)-1):
            self.image(valid[:i] + bytes([valid[i] ^ 1]) + valid[i+1:], "CRC")
        self.image(PNG + b"\xff"*4 + HEAD[4:] + DATA + END, "CHUNK")
        for invalid in (HEAD, chunk(b"ABCD"), chunk(b"abcD"), chunk(b"1BCD"),
                        chunk(b"acTL"), chunk(b"fcTL"), chunk(b"fdAT")):
            self.image(PNG + HEAD + invalid + DATA + END, "CHUNK")
        for invalid in (PLTE + PLTE, chunk(b"PLTE"), chunk(b"PLTE", b"one!"), DATA + PLTE):
            self.image(PNG + HEAD + invalid + DATA + END, "PALETTE")
        self.image(PNG + HEAD + chunk(b"tRNS", bytes(6)) + DATA + END, "FORMAT")
        self.image(PNG + HEAD + DATA + TEXT + DATA + END, "ORDER")
        self.image(PNG + HEAD + END, "ORDER")
        for invalid in (valid[:-12], valid[:-1], valid+b"extra", valid+END,
                        valid[:-12]+chunk(b"IEND", b"extra")):
            self.image(invalid, "END")

    def test_exact_inflation_and_scanline_filters(self):
        for compressed in (b"", b"not zlib", STREAM[:-1], STREAM + STREAM, STREAM + b"x",
                           zlib.compress(RAW[:-1]), zlib.compress(RAW+b"x"),
                           zlib.compress(bytes(4096))):
            self.image(PNG + HEAD + chunk(b"IDAT", compressed) + END, "STREAM")
        self.image(PNG + HEAD + DATA + chunk(b"IDAT", STREAM) + END, "STREAM")
        for code in (5, 255):
            raw = RAW + bytes([code]) + RAW[1:]
            bad = PNG + header(h=2) + chunk(b"IDAT", zlib.compress(raw)) + END
            with patch.object(atlas, "_BLOCK", 3):
                self.image(bad, "FILTER")


if __name__ == "__main__":
    unittest.main()
