"""Structural checks only for embedded GLB textures. No codecs or external I/O."""

import binascii
import struct

_PNG = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}
_PIXELS = 32 * 1024 * 1024


def _check(ok, reason):
    if not ok:
        raise ValueError("GLB_IMAGE_" + reason)


def _size(w, h):
    _check(1 <= w <= 4096 and 1 <= h <= 4096, "SIZE")


def _png(buf):
    _check(buf.startswith(_PNG), "PNG")
    pos = len(_PNG)
    width = height = color = None
    palette = transparency = False
    amount = 0
    started = ended = False
    view = memoryview(buf)
    while pos < len(buf):
        _check(pos + 12 <= len(buf), "PNG_CHUNK")
        size, kind = struct.unpack_from(">I4s", buf, pos)
        start = pos + 8
        end = start + size
        _check(end + 4 <= len(buf) and kind.isalpha() and 65 <= kind[2] <= 90, "PNG_CHUNK")
        _check(binascii.crc32(view[pos+4:end]) == struct.unpack_from(">I", buf, end)[0],
               "PNG_CRC")
        pos = end + 4
        if width is None:
            _check(kind == b"IHDR" and size == 13, "PNG_HEADER")
            width, height, depth, color, compression, filters, interlace = struct.unpack_from(
                ">IIBBBBB", buf, start)
            _size(width, height)
            _check(depth == 8 and color in _CHANNELS and compression == filters == 0
                   and interlace in (0, 1), "PNG_FORMAT")
        elif kind == b"IDAT":
            _check(not ended, "PNG_ORDER")
            started = True
            amount += size
        elif kind == b"IEND":
            _check(size == 0 and amount > 0 and pos == len(buf), "PNG_END")
            return width, height, _CHANNELS[color]
        elif kind == b"PLTE":
            _check(not started and not palette and not transparency and color in (2, 6)
                   and 0 < size <= 768 and size % 3 == 0, "PNG_PALETTE")
            palette = True
        elif kind == b"tRNS":
            _check(not started and not transparency and size == {0: 2, 2: 6}.get(color),
                   "PNG_TRANSPARENCY")
            transparency = True
        else:
            # Ignore opaque ancillary metadata, but not APNG controls, duplicate
            # headers, unknown critical chunks or a later second IDAT run.
            _check(97 <= kind[0] <= 122 and kind not in (b"acTL", b"fcTL", b"fdAT"),
                   "PNG_CHUNK")
            if started:
                ended = True
    raise ValueError("GLB_IMAGE_PNG_END")


def _tables(segment, marker, quant, codes):
    """Check packed baseline table declarations, never construct decoder tables."""
    _check(len(segment) > 0, "JPEG_TABLE")
    pos = 0
    while pos < len(segment):
        tag = segment[pos]
        pos += 1
        if marker == 0xDB:
            _check(tag <= 3 and pos + 64 <= len(segment) and
                   all(segment[pos:pos+64]), "JPEG_QUANT")
            quant.add(tag)
            pos += 64
        else:
            _check(tag in (0, 1, 0x10, 0x11) and pos + 16 <= len(segment), "JPEG_CODE")
            count = 0
            remaining = 1
            for n in segment[pos:pos+16]:
                remaining = 2 * remaining - n
                _check(remaining > 0, "JPEG_CODE")
                count += n
            pos += 16
            _check(0 < count <= 256 and pos + count <= len(segment), "JPEG_CODE")
            codes.add(tag)
            pos += count


def _entropy(buf, start, restart):
    """Find the end of a scan, respecting stuffed bytes, fill and restart markers."""
    pos = start
    expected = 0
    while True:
        mark = buf.find(b"\xff", pos)
        _check(mark >= 0, "JPEG_END")
        pos = mark + 1
        while pos < len(buf) and buf[pos] == 0xFF:
            pos += 1
        _check(pos < len(buf), "JPEG_END")
        tag = buf[pos]
        pos += 1
        if tag == 0:
            _check(pos == mark + 2, "JPEG_STUFF")
            continue
        _check(mark > start, "JPEG_SCAN")
        if not 0xD0 <= tag <= 0xD7:
            return mark
        _check(restart and tag == 0xD0 + expected, "JPEG_RESTART")
        expected = (expected + 1) % 8
        start = pos


def _jpeg(buf):
    """One eight-bit sequential frame. Scans may interleave components."""
    _check(buf.startswith(b"\xff\xd8"), "JPEG")
    pos = 2
    data = memoryview(buf)
    frame, seen = {}, set()
    quant, codes = set(), set()
    restart = 0
    while pos < len(buf):
        _check(buf[pos] == 0xFF, "JPEG_MARKER")
        while pos < len(buf) and buf[pos] == 0xFF:
            pos += 1
        _check(pos < len(buf), "JPEG_END")
        marker = buf[pos]
        pos += 1
        if marker == 0xD9:
            _check(frame and seen == set(frame) and pos == len(buf), "JPEG_END")
            return width, height, len(frame)
        _check(pos + 2 <= len(buf), "JPEG_SEGMENT")
        length = struct.unpack_from(">H", buf, pos)[0]
        _check(2 <= length <= len(buf) - pos, "JPEG_SEGMENT")
        seg = data[pos+2:pos+length]
        pos += length
        if marker == 0xC0:
            _check(not frame and len(seg) >= 6, "JPEG_FRAME")
            depth, height, width, n = struct.unpack_from(">BHHB", seg)
            _size(width, height)
            _check(depth == 8 and n in (1, 3) and len(seg) == 6 + 3*n, "JPEG_FRAME")
            units = 0
            for i in range(6, len(seg), 3):
                name, sampling, table = seg[i:i+3]
                x, y = sampling >> 4, sampling & 15
                _check(name not in frame and 1 <= x <= 4 and 1 <= y <= 4 and table <= 3,
                       "JPEG_COMPONENT")
                frame[name] = table
                units += x*y
            _check(units <= 10, "JPEG_COMPONENT")
        elif marker in (0xDB, 0xC4):
            _tables(seg, marker, quant, codes)
        elif marker == 0xDD:
            _check(len(seg) == 2, "JPEG_RESTART")
            restart = int.from_bytes(seg, "big")
        elif marker == 0xDA:
            _check(frame and len(seg) >= 6 and 1 <= seg[0] <= len(frame) and
                   len(seg) == 4 + 2*seg[0] and seg[-3:] == b"\x00\x3f\x00", "JPEG_SCAN")
            for i in range(1, len(seg) - 3, 2):
                name, selector = seg[i:i+2]
                _check(name in frame and name not in seen and frame[name] in quant and
                       selector >> 4 in codes and (0x10 | (selector & 15)) in codes, "JPEG_SCAN")
                seen.add(name)
            pos = _entropy(buf, pos, restart)
        else:
            _check(marker == 0xFE or 0xE0 <= marker <= 0xEF, "JPEG_MARKER")
    raise ValueError("GLB_IMAGE_JPEG_END")


def images(doc, binary) -> list[tuple[dict, bytes]]:
    """After GLB resource checks, return metadata and the exact unpadded views in image order."""
    _check(type(doc) is dict and type(binary) is bytes, "INPUT")
    entries, views = doc.get("images", []), doc.get("bufferViews", [])
    _check(type(entries) is list and len(entries) <= 3 and type(views) is list, "COUNT")
    rows = []
    spans = []
    pixels = 0
    for entry in entries:
        _check(type(entry) is dict and "uri" not in entry, "ENTRY")
        i, mime = entry.get("bufferView"), entry.get("mimeType")
        _check(type(i) is int and 0 <= i < len(views) and type(views[i]) is dict, "VIEW")
        view = views[i]
        offset, length = view.get("byteOffset", 0), view.get("byteLength")
        _check(type(view.get("buffer")) is int and view["buffer"] == 0 and
               type(offset) is type(length) is int and offset >= 0 and length > 0 and
               offset + length <= len(binary) and "byteStride" not in view, "SPAN")
        end = offset + length
        _check(all(b <= offset or a >= end for a, b in spans), "OVERLAP")
        spans.append((offset, end))
        _check(mime in ("image/png", "image/jpeg"), "MIME")
        blob = binary[offset:end]
        _check(all(blob != other for _, other in rows), "DUPLICATE")
        png = mime == "image/png"
        width, height, channels = (_png if png else _jpeg)(blob)
        pixels += width * height
        _check(pixels <= _PIXELS, "PIXELS")
        rows.append((dict(width=width, height=height, bytes=length, channels=channels, png=png),
                     blob))
    return rows
