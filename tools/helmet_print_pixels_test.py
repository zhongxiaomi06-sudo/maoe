"""Synthetic in-memory canvas images. No output files, browser or network."""

import base64
import hashlib
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_print_pixels import decode_url, evidence  # noqa: E402

PREFIX = "data:image/png;base64,"


def chunk(tag, body):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))


def png(width=32, height=16, *, rgba=False, color=False, flat=False, metadata=b"",
        hidden=b"", trailer=b"", alpha=255, split=False, level=6):
    tail = b"\xff" if rgba else b""
    a, b = b"\xff\xee\xcc" + tail, b"\x11\x22\x33" + tail
    row = b"\0" + a * (width // 2) + (a if flat else b) * (width - width // 2)
    first = row[:4] + bytes([alpha]) + row[5:] if rgba else row
    raw = first + row * (height - 1) + hidden
    compressed = zlib.compress(raw, level) + trailer
    header = struct.pack(">IIBBBBB", width, height, 8, 6 if rgba else 2, 0, 0, 0)
    streams = [compressed[:5], compressed[5:]] if split else [compressed]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + (chunk(b"sRGB", b"\0") if color else b"") + metadata
            + b"".join(chunk(b"IDAT", part) for part in streams) + chunk(b"IEND", b""))


def url(data):
    return PREFIX + base64.b64encode(data).decode("ascii")


class PrintImage(unittest.TestCase):
    def reject(self, fn, value, width=32, height=16):
        with self.assertRaisesRegex(ValueError, "^PRINT_IMAGE$"):
            fn(value, width, height)

    def test_complete_receipt_and_exact_bytes(self):
        for data in (png(), png(rgba=True, color=True, split=True), png(level=0)):
            self.assertEqual(decode_url(url(data), 32, 16), data)
            self.assertEqual(evidence(data, 32, 16), {
                "width": 32, "height": 16, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(), "colors": 2, "nonUniform": True,
            })

    def test_full_digest_changes_across_encodings(self):
        first = evidence(png(), 32, 16)
        second = evidence(png(split=True), 32, 16)
        self.assertEqual(first["colors"], second["colors"])
        self.assertNotEqual(first["sha256"], second["sha256"])

    def test_canonical_url_only(self):
        good = url(png())
        for bad in (None, 0, good.encode(), "", PREFIX, good.upper(), good + "\n",
                    good.replace(",", ", "), good.replace(";base64", ";utf8;base64"),
                    good.replace("png", "gif"), good.replace("image/png", "image/svg+xml"),
                    good + "=", good + good, "blob:local", "https://invalid.test/", PREFIX + "✨"):
            self.reject(decode_url, bad)
        variants = [url(png(level=i, color=c)) for i in range(10) for c in (True, False)]
        padded = next(item for item in variants if item.endswith("="))
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        body = padded.rstrip("=")
        alias = body[:-1] + alphabet[alphabet.index(body[-1]) + 1] + padded[len(body):]
        self.assertEqual(base64.b64decode(alias[len(PREFIX):], validate=True),
                         base64.b64decode(padded[len(PREFIX):], validate=True))
        self.reject(decode_url, alias)

    def test_dimensions_and_caps(self):
        for w, h in ((False, 16), (32.0, 16), (32, "16"), (32, 0), (-32, 16),
                     (16, 32), (32, 14), (4098, 16), (32, 4098), (4096, 2050)):
            self.reject(evidence, png(), w, h)
            self.reject(decode_url, url(png()), w, h)
        for w, h in ((31, 16), (32, 17)):
            self.reject(evidence, png(w, h), w, h)
        self.assertTrue(evidence(png(4096, 2048), 4096, 2048)["nonUniform"])
        self.reject(evidence, b"\0" * (9 * 1024**2 + 1))
        self.reject(decode_url, PREFIX + "A" * (12 * 1024**2 + 4))

    def test_no_flat_or_transparent_png(self):
        for data in (png(flat=True), png(rgba=True, alpha=254), png(rgba=True, alpha=0)):
            self.reject(evidence, data)
            self.reject(decode_url, url(data))

    def test_chunks_and_crc(self):
        data = png(color=True)
        for i in (29, 42, len(data) - 13, len(data) - 1):
            self.reject(evidence, data[:i] + bytes([data[i] ^ 1]) + data[i+1:])
        for bad in (None, b"", bytearray(data), data[:-1], data + data, data + b"extra",
                    data + data[-12:], data[:33] + data, data[:33] + data[-12:]):
            self.reject(evidence, bad)

    def test_only_one_known_color_chunk(self):
        for tag in (b"acTL", b"fcTL", b"fdAT", b"tEXt", b"zTXt", b"iTXt",
                    b"eXIf", b"iCCP", b"tRNS", b"PLTE", b"abcd"):
            self.reject(evidence, png(metadata=chunk(tag, b"surplus")))
        for value in (b"", b"\4", b"\0\0"):
            self.reject(evidence, png(metadata=chunk(b"sRGB", value)))
        self.reject(evidence, png(color=True, metadata=chunk(b"sRGB", b"\0")))
        original = png()
        self.reject(evidence, original[:-12] + chunk(b"sRGB", b"\0") + original[-12:])

    def test_no_payload_after_zlib_eof_or_extra_scanlines(self):
        for data in (png(trailer=zlib.compress(b"")), png(trailer=b"extra"),
                     png(hidden=b"\0" * 1_000_000), png(hidden=b"\0")):
            self.reject(evidence, data)
        original = png()
        self.reject(evidence, original[:-12] + chunk(b"IDAT", b"extra") + original[-12:])


if __name__ == "__main__":
    unittest.main()
