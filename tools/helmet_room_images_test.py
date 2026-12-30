"""Synthetic structural records. No image codecs, file fixtures or browser calls."""

import base64
import binascii
import copy
import hashlib
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_images as gate  # noqa: E402


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _chunk(kind, payload):
    return kind + struct.pack("<I", len(payload)) + payload + b"\0"*(len(payload) % 2)


def _webp(dims=(4, 3), alpha=False, *, marker=0, flags=16, extra=b"", tail=b"", size=None):
    w, h = dims
    raw = b""
    if alpha:
        header = bytes([flags, 0, 0, 0]) + (w-1).to_bytes(3, "little") + (h-1).to_bytes(3, "little")
        raw += _chunk(b"VP8X", header) + _chunk(b"ALPH", b"\x01ab")
    frame = b"\x10\0\0\x9d\x01\x2a" + struct.pack("<HH", w, h) + bytes([marker, 0])
    if size:
        frame += bytes(size - 20 - len(raw) - len(frame))
    raw += extra + _chunk(b"VP8 ", frame) + tail
    return b"RIFF" + struct.pack("<I", 4+len(raw)) + b"WEBP" + raw


def _png_chunk(name, payload=b""):
    crc = struct.pack(">I", binascii.crc32(name+payload))
    return struct.pack(">I", len(payload)) + name + payload + crc


def _png(dims=(4, 3), *, color=6, interlace=0, count=24, size=None, meta=b"opaque",
         reverse=False, intent=b"\0"):
    header = struct.pack(">IIBBBBB", *dims, 8, color, 0, 0, interlace)
    info = [_png_chunk(b"sRGB", intent), _png_chunk(b"eXIf", meta)]
    head = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", header)
    head += b"".join(info[::-1] if reverse else info)
    end = _png_chunk(b"IDAT", b"x")*(count-1) + _png_chunk(b"IEND")
    length = size-len(head)-len(end)-12 if size else 2
    return head + _png_chunk(b"IDAT", bytes(length)) + end


def _request():
    alpha = (2, 5, 6, 8, 9, 11)
    blobs = [_webp(dims, i+1 in alpha, marker=i, size=gate._LENGTHS[i])
             for i, dims in enumerate(gate.DIMS[:-1])]
    blobs.append(_png(gate.DIMS[-1], size=gate._LENGTHS[-1]))
    return dict(origins=[_digest(bytes([i])) for i in range(12)],
                sha256=[_digest(b) for b in blobs],
                roles=["texture"]*10 + ["foreground"]*2,
                images=[base64.b64encode(b).decode("ascii") for b in blobs]), blobs


class RoomImagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.request, cls.blobs = _request()

    def rejected(self, value, code="[A-Z_]+"):
        with self.assertRaisesRegex(ValueError, "^ROOM_IMAGE_" + code + "$"):
            gate.check_images(value)

    def test_exact_inventory_preserves_bytes_and_input(self):
        req = copy.deepcopy(self.request)
        result = gate.check_images(req)
        self.assertEqual(req, self.request)
        self.assertEqual(result, self.blobs)
        self.assertEqual(sum(map(len, result)), 853198)
        self.assertEqual(len(result), 12)
        self.assertTrue(all(type(blob) is bytes for blob in result))

    def test_only_four_ordered_lists(self):
        self.rejected(None)
        self.rejected(dict(self.request, more=[]))
        for key in self.request:
            bad = self.request.copy()
            bad.pop(key)
            self.rejected(bad)
            for wrong in (None, 12, self.request[key][1:], tuple(self.request[key])):
                self.rejected(dict(self.request, **{key: wrong}))

    def test_order_and_identity(self):
        for key, value in (("roles", "foreground"), ("origins", self.request["sha256"][3]),
                           ("sha256", self.request["sha256"][4]), ("origins", "0"*63),
                           ("sha256", "A"*64), ("origins", []),
                           ("origins", self.request["origins"][1])):
            bad = copy.deepcopy(self.request)
            bad[key][0] = value
            self.rejected(bad)
        changed = [_digest(b"wrong")]+self.request["sha256"][1:]
        self.rejected(dict(self.request, sha256=changed), "DIGEST")
        for indices in ((0, 3), (1, 2), (10, 11)):
            bad = copy.deepcopy(self.request)
            i, j = indices
            for key in ("origins", "sha256", "images"):
                bad[key][i], bad[key][j] = bad[key][j], bad[key][i]
            self.rejected(bad)

    def test_strict_ascii_base64_and_pad_bits(self):
        data = self.request["images"][1]
        self.assertTrue(data.endswith("="))
        invalid = data[:-2] + "B="
        self.assertEqual(base64.b64decode(data), base64.b64decode(invalid))
        for wrong in (None, invalid, data[:-1], data+"=", "!" + data[1:], "é" + data[1:]):
            bad = copy.deepcopy(self.request)
            bad["images"][1] = wrong
            self.rejected(bad, "ENCODING")

    def test_webp_profiles_and_mime(self):
        for alpha in (True, False):
            gate._still(_webp(alpha=alpha), (4, 3), alpha)
            for blob in (_webp(alpha=not alpha), _webp((4, 4), alpha),
                         _webp(alpha=alpha)[:-1], _png()):
                with self.assertRaisesRegex(ValueError, "^ROOM_IMAGE_WEBP$"):
                    gate._still(blob, (4, 3), alpha)
        for bad in (_webp(alpha=True, flags=0), _webp(alpha=True, flags=0x18),
                    _webp(alpha=True, extra=_chunk(b"ICCP", b"x")),
                    _webp(alpha=True, tail=_chunk(b"EXIF", b"x"))):
            with self.assertRaisesRegex(ValueError, "^ROOM_IMAGE_WEBP$"):
                gate._still(bad, (4, 3), True)

    def test_png_signature_crc_and_structure(self):
        original = _png()
        gate._foreground(original, (4, 3))
        gate._foreground(_png(meta=b"\0\xff\0"), (4, 3))
        for bad in (_png((1, 3)), _png(count=23), _png(count=25), _png(interlace=1),
                    _png(color=2), _png(reverse=True), _png(intent=b"\4"), original[1:],
                    original.replace(b"opaque", b"opaque"[:-1]+b"x"), _webp()):
            with self.assertRaisesRegex(ValueError, "^ROOM_IMAGE_PNG$"):
                gate._foreground(bad, (4, 3))

    def test_shared_validator_failures_are_redacted(self):
        for checker, code in (("_webp", "WEBP"), ("_png", "PNG")):
            with patch.object(gate, checker, side_effect=ValueError("synthetic metadata")):
                self.rejected(self.request, code)


if __name__ == "__main__":
    unittest.main()
