"""Bounded in-memory evidence for an opaque, twice-size canvas PNG."""

import base64
import hashlib
import struct
import zlib

import helmet_pixels

_PREFIX = "data:image/png;base64,"
_LIMIT = 9 * 1024**2
_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _check(condition):
    if not condition:
        raise ValueError("PRINT_IMAGE")


def _dimensions(width, height):
    _check(all(type(n) is int and 0 < n <= 4096 and n % 2 == 0 for n in (width, height)))
    _check(width * height <= 8 * 1024**2)


def _single_stream(data, width, height):
    # Restrict the container before Pillow sees ancillary chunks. In particular,
    # exclude text, profiles, palette, animation, transparency keys and trailers.
    _check(type(data) is bytes and 45 <= len(data) <= _LIMIT and data.startswith(_SIGNATURE))
    pos = len(_SIGNATURE)
    stream = zlib.decompressobj()
    remaining = None
    started = srgb = False
    for index in range(4096):
        _check(pos + 12 <= len(data))
        size, tag = struct.unpack_from(">I4s", data, pos)
        end = pos + size + 12
        _check(end <= len(data))
        body = memoryview(data)[pos + 8:end - 4]
        crc = struct.unpack_from(">I", data, end - 4)[0]
        _check(zlib.crc32(body, zlib.crc32(tag)) == crc)
        pos = end
        if index == 0:
            _check(tag == b"IHDR" and size == 13)
            w, h, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", body)
            _check((w, h) == (width, height) and color in (2, 6))
            _check((depth, compression, filtering, interlace) == (8, 0, 0, 0))
            remaining = h * (1 + w * (3 if color == 2 else 4))
        elif tag == b"sRGB":
            _check(not srgb and not started and size == 1 and body[0] <= 3)
            srgb = True
        elif tag == b"IDAT":
            _check(size and not stream.eof)
            started = True
            # Reject bytes hidden after zlib EOF, even in an otherwise valid
            # IDAT with an updated CRC. Bound output to exactly the scanlines.
            while body:
                part = stream.decompress(body, min(65536, remaining + 1))
                remaining -= len(part)
                _check(remaining >= 0 and not stream.unused_data)
                body = stream.unconsumed_tail
        elif tag == b"IEND":
            _check(started and stream.eof and remaining == 0 and size == 0 and pos == len(data))
            return
        else:
            raise ValueError("PRINT_IMAGE")
    raise ValueError("PRINT_IMAGE")


def evidence(data: bytes, width: int, height: int) -> dict:
    """Measure a single raster. The receipt identifies the full PNG, not the sample grid."""
    try:
        _dimensions(width, height)
        _single_stream(data, width, height)
        sample = helmet_pixels.sample(data, width, height, {"width": width, "height": height})
        _check(sample["nonUniform"] is True)
        return dict(width=width, height=height, bytes=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    colors=sample["colors"], nonUniform=True)
    except Exception:
        raise ValueError("PRINT_IMAGE") from None


def decode_url(value: str, width: int, height: int) -> bytes:
    """Accept only the exact canonical form produced by a PNG data URL."""
    try:
        _dimensions(width, height)
        _check(type(value) is str and len(value) <= len(_PREFIX) + 4 * ((_LIMIT + 2) // 3))
        _check(value.startswith(_PREFIX))
        encoded = value[len(_PREFIX):]
        data = base64.b64decode(encoded, validate=True)
        _check(base64.b64encode(data).decode("ascii") == encoded)
        evidence(data, width, height)
        return data
    except Exception:
        raise ValueError("PRINT_IMAGE") from None
