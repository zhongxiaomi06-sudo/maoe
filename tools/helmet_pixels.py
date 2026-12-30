"""Read-only spatial evidence from one native-resolution Chrome screenshot."""

import hashlib
import io
import math
import struct
from collections import Counter
from fractions import Fraction


def _positions(side, extent):
    # Keep pixel centers in the middle 80% of the fitted canvas, not of the screen.
    center = Fraction(side - 1, 2)
    radius = extent * 2 / 5
    start, last = math.ceil(center - radius), math.floor(center + radius)
    span = last - start + 1
    if span <= 0:
        raise ValueError
    count = min(96, span)
    return [start + (2 * i + 1) * span // (2 * count) for i in range(count)]


def _single_png(data):
    # Pillow can accept trailing bytes after IEND. Require exactly one bounded
    # chunk stream, and reject animation before parsing any frame payloads.
    offset = 33  # PNG signature + IHDR
    for _ in range(4096):
        if offset + 12 > len(data):
            return False
        length, tag = struct.unpack_from(">I4s", data, offset)
        offset += length + 12
        if tag == b"IEND":
            return length == 0 and offset == len(data)
        if tag in (b"IHDR", b"acTL", b"fcTL", b"fdAT"):
            return False
    return False


def sample(data: bytes, width: int, height: int, options: dict) -> dict:
    """Hash grid dimensions (two big-endian uint16s) and row-major sampled RGB bytes.

    Colors count occupied RGB444 bins, without affecting the full RGB digest.
    At least two samples and at least 1% must lie outside the most frequent bin.
    Spatial variation alone says nothing about the scene, content or playability.
    """
    try:
        from PIL import Image

        if type(options) is not dict:
            raise ValueError
        w, h = options["width"], options["height"]
        if not (
            type(data) is bytes and 45 <= len(data) <= 9 * 1024**2
            and all(type(n) is int and 0 < n <= 2**31 - 1 for n in (width, height, w, h))
            and width * height <= 8 * 1024**2
            and data.startswith(
                b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", width, height)
            )
            and data[24] == 8 and data[25] in (2, 6) and _single_png(data)
            and data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
        ):
            raise ValueError

        scale = min(Fraction(width, w), Fraction(height, h))
        xs, ys = _positions(width, w * scale), _positions(height, h * scale)
        rgb = bytearray(struct.pack(">HH", len(xs), len(ys)))
        bins = Counter()
        with Image.open(io.BytesIO(data), formats=("PNG",)) as frame:
            if frame.size != (width, height) or frame.n_frames != 1 or "transparency" in frame.info:
                raise ValueError
            frame.verify()
        # Pillow requires reopening after CRC verification. Both reads use the same bytes.
        with Image.open(io.BytesIO(data), formats=("PNG",)) as frame:
            pixels = frame.load()
            if frame.mode not in ("RGB", "RGBA"):
                raise ValueError
            if frame.mode == "RGBA" and frame.getextrema()[3] != (255, 255):
                raise ValueError
            for y in ys:
                for x in xs:
                    r, g, b = pixels[x, y][:3]
                    rgb.extend((r, g, b))
                    bins[r >> 4, g >> 4, b >> 4] += 1

        total = len(xs) * len(ys)
        minority = total - max(bins.values())
        return {
            "sha256": hashlib.sha256(rgb).hexdigest(),
            "colors": len(bins),
            "nonUniform": minority >= 2 and minority * 100 >= total,
        }
    except Exception:
        raise ValueError("SURFACE_FRAME") from None
