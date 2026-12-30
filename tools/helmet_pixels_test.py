"""In-memory PNG fixtures only. No browser, project, screenshot or output files."""

import hashlib
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_pixels import sample  # noqa: E402


def _chunk(tag, body):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))


def _png(width, height, rows, *, rgba=False, level=6):
    header = struct.pack(">IIBBBBB", width, height, 8, 6 if rgba else 2, 0, 0, 0)
    pixels = b"".join(b"\0" + row for row in rows)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(pixels, level))
        + _chunk(b"IEND", b"")
    )


BLACK = b"\0\0\0"
A = b"\x10\x20\x30"
B = b"\xb1\xc0\xd4"
SQUARE = {"width": 100, "height": 100}


class SurfaceFrame(unittest.TestCase):
    def test_contain_ignores_horizontal_vertical_bars_and_outer_tenth(self):
        for w, h, x, y in ((200, 100, 60, 10), (100, 200, 10, 60)):
            with self.subTest(width=w):
                row = B * x + A * 80 + B * x
                padding = [B * w] * y
                data = _png(w, h, padding + [row] * 80 + padding)
                receipt = sample(data, w, h, SQUARE)
                self.assertEqual(receipt, {
                    "sha256": hashlib.sha256(struct.pack(">HH", 80, 80) + A * 6400).hexdigest(),
                    "colors": 1, "nonUniform": False,
                })

    def test_black_flat_and_one_sample_of_noise_are_not_evidence(self):
        for background in (BLACK, A):
            rows = [background * 100] * 100
            self.assertFalse(sample(_png(100, 100, rows), 100, 100, SQUARE)["nonUniform"])
            rows[50] = background * 50 + B + background * 49
            result = sample(_png(100, 100, rows), 100, 100, SQUARE)
            self.assertEqual(result["colors"], 2)
            self.assertIs(result["nonUniform"], False)

    def test_minority_boundary_and_small_grid(self):
        for count, enough in ((63, False), (64, True)):
            rows = [A * 100] * 100
            rows[10] = A * 10 + B * count + A * (90 - count)
            result = sample(_png(100, 100, rows), 100, 100, SQUARE)
            self.assertIs(result["nonUniform"], enough)
        for count, enough in ((1, False), (2, True)):
            rows = [A * 10] * 10
            rows[1] = A + B * count + A * (9 - count)
            result = sample(_png(10, 10, rows), 10, 10, SQUARE)
            self.assertIs(result["nonUniform"], enough)

    def test_color_bins_do_not_reduce_the_rgb_digest(self):
        row = A * 50 + b"\x1f\x2f\x3f" * 50
        one = sample(_png(100, 100, [row] * 100), 100, 100, SQUARE)
        two = sample(_png(100, 100, [A * 100] * 100), 100, 100, SQUARE)
        self.assertEqual(one["colors"], 1)
        self.assertFalse(one["nonUniform"])
        self.assertNotEqual(one["sha256"], two["sha256"])

    def test_wide_frames_are_bounded_and_independent_of_encoding(self):
        expected = hashlib.sha256(struct.pack(">HH", 96, 96) + (A * 48 + B * 48) * 96).hexdigest()
        for w, h in ((1366, 768), (1920, 1080)):
            row = (A * (w // 2)) + (B * (w // 2))
            frame = _png(w, h, [row] * h, level=1)
            result = sample(frame, w, h, {"width": 9, "height": 16})
            self.assertEqual(result, {"sha256": expected, "colors": 2, "nonUniform": True})
            self.assertEqual(result, sample(frame, w, h, {"width": 9, "height": 16}))
            self.assertEqual(result, sample(_png(w, h, [row] * h), w, h, SQUARE))

    def test_opaque_rgba_matches_rgb_and_transparency_is_rejected(self):
        color = _png(10, 10, [A * 10] * 10)
        opaque = _png(10, 10, [(A + b"\xff") * 10] * 10, rgba=True)
        self.assertEqual(sample(opaque, 10, 10, SQUARE), sample(color, 10, 10, SQUARE))
        self.reject(_png(10, 10, [(A + b"\0") * 10] * 10, rgba=True))

    def reject(self, data, width=10, height=10, options=SQUARE):
        with self.assertRaisesRegex(ValueError, "^SURFACE_FRAME$"):
            sample(data, width, height, options)

    def test_reject_second_png_extra_chunk_and_animation(self):
        data = _png(10, 10, [A * 10] * 10)
        self.reject(data + data)
        self.reject(data + data[-12:])
        animation = _chunk(b"acTL", struct.pack(">II", 1, 0))
        self.reject(data[:33] + animation + data[33:])

    def test_fractional_canvas_center_is_computed_before_grid_sampling(self):
        # 3:2 within 51 by 25 => center width 30, including both boundary centers.
        row = B * 10 + A * 31 + B * 10
        frame = _png(51, 25, [row] * 25)
        result = sample(frame, 51, 25, {"width": 3, "height": 2})
        self.assertEqual(result["sha256"],
                         hashlib.sha256(struct.pack(">HH", 31, 21) + A * 651).hexdigest())
        self.assertEqual(result["colors"], 1)

    def test_invalid_png_or_mismatched_dimensions_are_not_evidence(self):
        data = _png(10, 10, [A * 10] * 10)
        for bad in (None, "input", bytearray(data), b"", b"abc", data[:-1], data + b"extra",
                    data[:29] + bytes([data[29] ^ 1]) + data[30:], data[:-13] + data[-12:]):
            self.reject(bad)
        for w, h in ((True, 10), (10, False), (10, 10.0), (20, 20), (0, 1), (8192, 8192)):
            self.reject(data, w, h)
        for options in (None, {}, [], {"width": True, "height": 10},
                        {"width": 0, "height": 1}, {"width": 1, "height": -1}):
            self.reject(data, options=options)


if __name__ == "__main__":
    unittest.main()
