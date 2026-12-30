"""Verify the ordered, static PNG atlas in memory. Never decode an image to pixels."""

import hashlib
import re
import struct
import zlib

_COUNT = 22
_MAX_BYTES = 5 * 1024**2
_TOTAL_BYTES = 16 * 1024**2
_MAX_EDGE = 8192
_MAX_PIXELS = 16 * 1024**2
_TOTAL_PIXELS = 64 * 1024**2
_MAX_CHUNKS = 8192
_BLOCK = 64 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"
_SHA = re.compile("[0-9a-f]{64}")
_TYPE = re.compile(b"[A-Za-z]{2}[A-Z][A-Za-z]")


def _bind(rows, blobs):
    if not all(type(items) is list and len(items) == _COUNT for items in (rows, blobs)):
        raise ValueError("ATLAS_ROWS")
    # Snapshot only immutable byte references, not the image payloads.
    bound = blobs.copy()
    origins, images = set(), set()
    total = 0
    for row, blob in zip(rows, bound, strict=True):
        if type(row) is not list or len(row) != 3:
            raise ValueError("ATLAS_ROWS")
        origin, image, size = row
        if not all(type(s) is str and _SHA.fullmatch(s) for s in (origin, image)):
            raise ValueError("ATLAS_HASH")
        if origin in origins or image in images:
            raise ValueError("ATLAS_DUPLICATE")
        origins.add(origin)
        images.add(image)
        if type(blob) is not bytes or type(size) is not int or size != len(blob):
            raise ValueError("ATLAS_BYTES")
        total += size
        if not 0 < size <= _MAX_BYTES or total > _TOTAL_BYTES:
            raise ValueError("ATLAS_LIMIT")
        if hashlib.sha256(blob).hexdigest() != image:
            raise ValueError("ATLAS_HASH")
    return bound


class _Scan:
    """One zlib stream across adjacent IDAT chunks, including split filter bytes."""

    def __init__(self, width, height, channels):
        self.stream = zlib.decompressobj()
        self.stride = 1 + width * channels
        self.expected = self.stride * height
        self.used = 0

    def feed(self, data):
        # Cap input too, since unconsumed_tail and unused_data are copies.
        for start in range(0, len(data), _BLOCK):
            part = data[start:start + _BLOCK]
            while part:
                if self.stream.eof:
                    raise ValueError("ATLAS_STREAM")
                # Request one extra byte to detect overflow, never max_length=0.
                limit = min(_BLOCK, self.expected - self.used + 1)
                output = self.stream.decompress(part, limit)
                if (self.stream.unused_data or self.used + len(output) > self.expected
                        or (not output and len(self.stream.unconsumed_tail) == len(part))):
                    raise ValueError("ATLAS_STREAM")
                first = (-self.used) % self.stride
                if any(value > 4 for value in output[first::self.stride]):
                    raise ValueError("ATLAS_FILTER")
                self.used += len(output)
                part = self.stream.unconsumed_tail

    def finish(self):
        # flush() has no strict output ceiling. Require the complete Adler-checked
        # stream, with exactly the declared number of filtered scanline bytes.
        if not self.stream.eof or self.used != self.expected:
            raise ValueError("ATLAS_STREAM")


def _chunks(blob):
    if not blob.startswith(_PNG):
        raise ValueError("ATLAS_SIGNATURE")
    data = memoryview(blob)
    offset = len(_PNG)
    for _ in range(_MAX_CHUNKS):
        if len(data) - offset < 12:
            raise ValueError("ATLAS_END")
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        if end + 4 > len(data) or not _TYPE.fullmatch(kind):
            raise ValueError("ATLAS_CHUNK")
        if zlib.crc32(data[offset+4:end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError("ATLAS_CRC")
        if kind == b"IEND" and (size or end + 4 != len(data)):
            raise ValueError("ATLAS_END")
        yield kind, data[offset+8:end]
        offset = end + 4
    raise ValueError("ATLAS_LIMIT")


def _dimensions(blob, rgb, remaining):
    chunks = _chunks(blob)
    kind, header = next(chunks)
    if kind != b"IHDR" or len(header) != 13:
        raise ValueError("ATLAS_HEADER")
    width, height, depth, color, compression, method, interlace = struct.unpack(">IIBBBBB", header)
    if (not 0 < width <= _MAX_EDGE or not 0 < height <= _MAX_EDGE
            or width * height > min(_MAX_PIXELS, remaining)):
        raise ValueError("ATLAS_DIMENSIONS")
    if depth != 8 or color != (2 if rgb else 6) or compression or method or interlace:
        raise ValueError("ATLAS_FORMAT")
    palette = transparent = closed = False
    scan = None
    for kind, data in chunks:
        if kind == b"IDAT":
            if closed:
                raise ValueError("ATLAS_ORDER")
            if scan is None:
                scan = _Scan(width, height, 3 if rgb else 4)
            scan.feed(data)
            continue
        if scan is not None:
            closed = True
        if kind == b"IEND":
            if scan is None:
                raise ValueError("ATLAS_ORDER")
            scan.finish()
            return [width, height]
        if kind == b"PLTE":
            if palette or transparent or closed or not 3 <= len(data) <= 768 or len(data) % 3:
                raise ValueError("ATLAS_PALETTE")
            palette = True
        elif kind == b"tRNS":
            if not rgb or transparent or closed or len(data) != 6 or any(data[::2]):
                raise ValueError("ATLAS_FORMAT")
            transparent = True
        elif kind[:1].isupper() or kind in {b"acTL", b"fcTL", b"fdAT"}:
            # This includes a second IHDR. Ancillary metadata is never inflated.
            raise ValueError("ATLAS_CHUNK")
    raise ValueError("ATLAS_END")


def verify(rows, blobs):
    """Check all original byte bindings first, then return 21 RGBA sizes and one RGB size."""
    bound = _bind(rows, blobs)
    sizes = []
    remaining = _TOTAL_PIXELS
    for index, blob in enumerate(bound):
        try:
            size = _dimensions(blob, index == _COUNT - 1, remaining)
        except zlib.error:
            raise ValueError("ATLAS_STREAM") from None
        sizes.append(size)
        remaining -= size[0] * size[1]
    return sizes
