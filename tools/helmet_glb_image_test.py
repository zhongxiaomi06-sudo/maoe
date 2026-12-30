"""Synthetic image containers. These tests neither decode pixels nor load any models."""

import binascii
import copy
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_glb_image import images  # noqa: E402


def chunk(kind, body=b""):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", binascii.crc32(kind+body))


def png(width=2048, height=2048, color=2, depth=8, compression=0, filters=0,
        interlace=0, *, before=b"", middle=None, after=b"", tail=None):
    header = struct.pack(">IIBBBBB", width, height, depth, color, compression, filters, interlace)
    # Deliberately opaque data. Only the container and CRC are under test.
    data = chunk(b"IDAT", b"body") if middle is None else middle
    final = chunk(b"IEND") if tail is None else tail
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + before + data + after + final


def seg(code, payload):
    return bytes([0xFF, code]) + struct.pack(">H", len(payload) + 2) + payload


def scan(names=(1, 2, 3), *, select=0, limits=b"\0\x3f\0", payload=b"\x11\xff\0\x22"):
    parts = b"".join(bytes([x, select]) for x in names)
    return seg(0xDA, bytes([len(names)]) + parts + limits) + payload


_Q = seg(0xDB, b"\0" + b"\1" * 64)
_TREE = b"\1" + b"\0" * 16
_H = seg(0xC4, b"\0" + _TREE + b"\x10" + _TREE)


def jpeg(width=2048, height=2048, depth=8, *, names=(1, 2, 3), sampling=0x11,
         marker=0xC0, table=0, tables=_Q + _H, before=b"", after=b"", scans=None):
    header = struct.pack(">BHHB", depth, height, width, len(names))
    components = b"".join(bytes([name, sampling, table]) for name in names)
    body = scan(names) if scans is None else scans
    return (b"\xff\xd8" + before + tables + seg(marker, header + components) +
            after + body + b"\xff\xd9")


def packed(*payloads):
    entries, views = [], []
    buf = bytearray(b"glb-")
    for i, blob in enumerate(payloads):
        entries.append({"bufferView": i, "mimeType": "image/png" if blob.startswith(b"\x89")
                        else "image/jpeg"})
        views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(blob)})
        buf.extend(blob)
        buf.extend(b"\0" * (-len(buf) % 4))
    return {"images": entries, "bufferViews": views}, bytes(buf)


class ImageTest(unittest.TestCase):
    def reject(self, *blobs):
        with self.assertRaisesRegex(ValueError, "^GLB_IMAGE_[A-Z_]+$"):
            images(*packed(*blobs))

    def test_empty_and_three_views_preserve_original_bytes_and_document_order(self):
        self.assertEqual(images({}, b""), [])
        first, second, third = png(), jpeg(), png(before=chunk(b"tEXt", b"Comment\0test"))
        doc, binary = packed(third, first, second)
        doc["images"] = [doc["images"][i] for i in (1, 2, 0)]
        original = copy.deepcopy(doc)
        rows = images(doc, binary)
        self.assertEqual(doc, original)
        self.assertEqual(rows, images(doc, binary))
        self.assertEqual([blob for _, blob in rows], [first, second, third])
        for i, (record, data) in enumerate(rows):
            self.assertEqual(record, dict(width=2048, height=2048, bytes=len(data),
                                          channels=3, png=i != 1))
            self.assertIs(type(data), bytes)
            self.assertIs(record["png"], i != 1)

    def test_distinct_mime_and_view_bounds(self):
        self.reject(png(), png())
        self.reject(png(1), png(2), png(3), png(4))
        for edit in [
            lambda d: d["images"][0].update(mimeType="image/jpeg"),
            lambda d: d["images"][1].update(mimeType="image/png"),
            lambda d: d["images"][0].update(mimeType="image/webp"),
            lambda d: d["images"][1].update(bufferView=0),
            lambda d: d["images"][1].update(bufferView=True),
            lambda d: d["images"][0].update(uri="missing.png"),
            lambda d: d["bufferViews"][0].update(byteOffset=-1),
            lambda d: d["bufferViews"][1].update(byteLength=100000),
            lambda d: d["bufferViews"][0].update(byteStride=4),
            lambda d: d["bufferViews"][1].update(buffer=1),
        ]:
            doc, binary = packed(png(), jpeg())
            edit(doc)
            with self.assertRaisesRegex(ValueError, "^GLB_IMAGE_"):
                images(doc, binary)

    def test_dimensions_total_and_channels(self):
        for factory in (png, jpeg):
            for width, height in ((0, 2), (2, 0), (4097, 1), (1, 4097)):
                self.reject(factory(width, height))
            self.reject(factory(depth=16))
        a, b = png(4096, 4096), jpeg(4096, 4096)
        self.assertEqual(len(images(*packed(a, b))), 2)
        self.reject(a, b, png(1, 1))
        for blob, n in [(png(color=0), 1), (png(color=4), 2),
                        (png(color=6), 4), (jpeg(names=(7,)), 1)]:
            self.assertEqual(images(*packed(blob))[0][0]["channels"], n)

    def test_png_order_lengths_crc_and_animation(self):
        crc = bytearray(png())
        crc[-13] ^= 1
        single = chunk(b"IDAT", b"\x01")
        valid = png(middle=single + single, after=chunk(b"tEXt", b"Note\0one"))
        self.assertEqual(images(*packed(valid))[0][1], valid)
        for bad in [
            b"\x89not PNG", bytes(crc), png() + png(), png(tail=b""),
            png(tail=chunk(b"IEND", b"x")), png(before=chunk(b"IHDR")),
            png(before=chunk(b"ABCD")), png(before=chunk(b"abca")),
            png(middle=b""), png(middle=chunk(b"IDAT")),
            png(middle=single+chunk(b"tEXt", b"k\0v")+single),
            png(before=chunk(b"PLTE", b"xx")), png(after=chunk(b"PLTE", b"123")),
            png(before=chunk(b"tRNS", b"\0" * 5)),
            png(compression=1), png(filters=1), png(interlace=2), png(color=1),
            png(before=struct.pack(">I4s", 0xffffffff, b"IDAT")),
            *(png(before=chunk(key, b"x")) for key in (b"acTL", b"fcTL", b"fdAT")),
        ]:
            with self.subTest(length=len(bad)):
                self.reject(bad)

    def test_many_idat_chunks_and_opaque_ancillary_metadata(self):
        meta = b"".join(chunk(key, b"opaque") for key in
                        (b"sRGB", b"gAMA", b"cHRM", b"eXIf", b"pHYs", b"vpAg"))
        part = chunk(b"IDAT", b"\x01")
        left = png(middle=part * 14)
        right = png(before=meta, middle=part * 376)
        rows = images(*packed(left, jpeg(), right))
        self.assertEqual([item[0]["png"] for item in rows], [True, False, True])
        self.assertEqual(rows[2][1], right)
        bad = bytearray(meta)
        bad[-1] ^= 1
        self.reject(png(before=bytes(bad), middle=part * 376))

    def test_jpeg_segments_tables_scan_and_termination(self):
        multi = jpeg(scans=scan((1,)) + scan((2, 3)),
                     before=seg(0xE0, b"\xff\xd9") + seg(0xFE, b"note"))
        self.assertEqual(images(*packed(multi))[0][1], multi)
        for bad in [
            jpeg() + jpeg(), jpeg() + b"\0", jpeg(before=b"\xff\xd8"),
            jpeg(before=b"\xff\xe1\0\1"), jpeg(before=b"\xff\xe1\xff\xff"),
            jpeg(marker=0xC3), jpeg(names=(1, 1, 3)), jpeg(sampling=0),
            jpeg(sampling=0x44), jpeg(table=1), jpeg(tables=_Q), jpeg(tables=_H),
            jpeg(tables=seg(0xDB, b"\0" * 65) + _H),
            jpeg(tables=_Q + seg(0xC4, b"\0\2" + b"\0" * 17)),
            jpeg(scans=b""), jpeg(scans=scan(payload=b"")),
            jpeg(scans=scan((1, 2))), jpeg(scans=scan((1, 1, 3))),
            jpeg(scans=scan((1, 2, 4))), jpeg(scans=scan(select=0x11)),
            jpeg(scans=scan(limits=b"\0\x40\0")), jpeg(scans=scan()+scan()),
            jpeg(scans=scan(payload=b"data\xff\xc0\0\x02")),
            jpeg(scans=scan(payload=b"data\xff\xff\0")),
        ]:
            with self.subTest(length=len(bad)):
                self.reject(bad)

    def test_jpeg_restart_sequence_and_fill(self):
        dri = seg(0xDD, b"\0\1")
        scan_body = scan(payload=b"a\xff\xd0b\xff\xff\xd1c")
        valid = jpeg(after=dri, scans=scan_body)
        self.assertEqual(images(*packed(valid))[0][1], valid)
        self.reject(jpeg(scans=scan_body))
        self.reject(jpeg(after=dri, scans=scan(payload=b"a\xff\xd1b")))
        self.reject(jpeg(after=dri, scans=scan(payload=b"a\xff\xd0")))

    def test_every_truncated_prefix_fails_with_a_fixed_reason(self):
        for data in (png(), jpeg()):
            for cut in range(len(data)):
                with self.subTest(cut=cut):
                    self.reject(data[:cut])


if __name__ == "__main__":
    unittest.main()
