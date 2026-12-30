"""Validate a fixed, ordered room image inventory in memory. No decoder or I/O."""

import base64
import hashlib
import re

from helmet_finale_material import _webp
from helmet_glb_image import _png

# Origin digests come from the project inventory. They cannot be derived from pixels.
DIMS = ((768, 768), (1024, 683), (2046, 682), (768, 768), (768, 512),
        (535, 768), (768, 768), (1024, 683), (768, 512), (1536, 512),
        (640, 427), (934, 623))
_LENGTHS = (11034, 38036, 79210, 28576, 44870, 36808, 21550, 87430, 44950,
            46554, 23082, 391098)
_ALPHA = frozenset((1, 4, 5, 7, 8, 10))
_ROLES = ("texture",) * 10 + ("foreground",) * 2
_FIELDS = {"origins", "sha256", "roles", "images"}
_PNG_CHUNKS = (b"IHDR", b"sRGB", b"eXIf") + (b"IDAT",) * 24 + (b"IEND",)


def _require(ok, code):
    if not ok:
        raise ValueError("ROOM_IMAGE_" + code)


def _still(blob, dims, alpha):
    # The shared check covers RIFF length, chunk sizes, odd-byte padding,
    # VP8X dimensions and the actual frame. Further restrict the allowed profiles.
    try:
        _webp(blob, dims)
    except ValueError:
        raise ValueError("ROOM_IMAGE_WEBP") from None
    at = 12
    for kind in ((b"VP8X", b"ALPH", b"VP8 ") if alpha else (b"VP8 ",)):
        _require(blob[at:at+4] == kind, "WEBP")
        length = int.from_bytes(blob[at+4:at+8], "little")
        if kind == b"VP8X":
            _require(blob[at+8] == 0x10, "WEBP")
        if kind == b"ALPH":
            _require(length > 1, "WEBP")
        at += 8 + length + (length % 2)
    _require(at == len(blob), "WEBP")


def _foreground(blob, dims):
    # The shared PNG validator checks the signature, dimensions, RGBA depth,
    # chunk boundaries and every CRC. Never interpret the eXIf payload.
    try:
        shape = _png(blob)
    except ValueError:
        raise ValueError("ROOM_IMAGE_PNG") from None
    _require(shape == (*dims, 4) and blob[28] == 0, "PNG")
    at = 8
    for expected in _PNG_CHUNKS:
        _require(blob[at+4:at+8] == expected, "PNG")
        length = int.from_bytes(blob[at:at+4], "big")
        if expected == b"sRGB":
            _require(length == 1 and blob[at+8] <= 3, "PNG")
        at += 12 + length
    _require(at == len(blob), "PNG")


def check_images(request):
    """Return only the original bytes, in the supplied order, after all checks."""
    _require(type(request) is dict and set(request) == _FIELDS and
             all(type(items) is list and len(items) == 12 for items in request.values()), "INPUT")
    _require(all(type(r) is str and r == role for r, role in
                 zip(request["roles"], _ROLES, strict=True)), "ROLES")
    pins = request["origins"] + request["sha256"]
    _require(all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in pins)
             and len(set(pins)) == 24, "PINS")
    blobs = []
    for i, (text, pin, length, dims) in enumerate(zip(
            request["images"], request["sha256"], _LENGTHS, DIMS, strict=True)):
        _require(type(text) is str and len(text) == 4*((length+2)//3) and text.isascii(),
                 "ENCODING")
        try:
            blob = base64.b64decode(text, validate=True)
        except ValueError:
            raise ValueError("ROOM_IMAGE_ENCODING") from None
        _require(len(blob) == length and base64.b64encode(blob).decode("ascii") == text,
                 "ENCODING")
        _require(hashlib.sha256(blob).hexdigest() == pin, "DIGEST")
        if i < 11:
            _still(blob, dims, i in _ALPHA)
        else:
            _foreground(blob, dims)
        blobs.append(blob)
    return blobs
