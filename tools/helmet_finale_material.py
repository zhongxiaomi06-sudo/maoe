"""Check the fourth folio projection and six additional pictures in memory."""

import base64
from collections import Counter
import re

import helmet_collection as c

h = c.h
check = h.check
KEYS = ("d0.webp", "b7.png", "d2.png", "d3.png", "d4.png", "d5.png", "d6.png", "a9.webp")
_ROW = {"key", "sha256", "origin", "bytes", "width", "height"}
_PINS = ("finale", "notice", "phrase", "proof")
_HAN = r"[\u4e00-\u9fff]"


def _pin(value):
    return type(value) is str and h.HEX.fullmatch(value)


def _webp(blob, size):
    """Verify a still image's RIFF framing, optional canvas and actual frame dimensions."""
    def le(start, length):
        return int.from_bytes(blob[start:start+length], "little")

    check(blob[:4] == b"RIFF" and blob[8:12] == b"WEBP"
          and le(4, 4) + 8 == len(blob), "FINALE_WEBP")
    at, image, chunks = 12, False, set()
    while at < len(blob):
        kind, length = blob[at:at+4], le(at+4, 4)
        start, end = at + 8, at + 8 + length
        check(end <= len(blob) and kind not in chunks and
              (not length % 2 or blob[end:end+1] == b"\0"), "FINALE_WEBP")
        if kind == b"VP8X":
            check(at == 12 and length == 10 and not le(start, 4) & ~0x3C and
                  size == (1 + le(start+4, 3), 1 + le(start+7, 3)), "FINALE_WEBP")
        elif kind in (b"VP8 ", b"VP8L"):
            check(not image, "FINALE_WEBP")
            if kind == b"VP8 ":
                check(length >= 10 and not blob[start] & 1 and
                      blob[start+3:start+6] == b"\x9d\x01\x2a", "FINALE_WEBP")
                frame = (le(start+6, 2) & 16383, le(start+8, 2) & 16383)
            else:
                bits = le(start+1, 4)
                check(length >= 5 and blob[start] == 0x2F and bits >> 29 == 0, "FINALE_WEBP")
                frame = (1 + (bits & 16383), 1 + ((bits >> 14) & 16383))
            check(frame == size, "FINALE_WEBP")
            image = True
        else:
            check(b"VP8X" in chunks and kind in (b"ICCP", b"ALPH", b"EXIF", b"XMP "),
                  "FINALE_WEBP")
        at = end + (length % 2)
        chunks.add(kind)
    check(image, "FINALE_WEBP")


def _prior(req, base):
    """The caller has already verified and rekeyed the first three chapters."""
    check(type(base) is dict and len(base) == 26 and "maoe-progress.js" in base
          and all(type(blob) is bytes for blob in base.values()), "FINALE_BASE")
    by_hash = {h.sha(blob): name for name, blob in base.items() if name != "maoe-progress.js"}
    origins = {}
    for chapter, count in (("first", 10), ("second", 9), ("third", 11)):
        part = req.get(chapter)
        check(type(part) is dict and type(part.get("assets")) is list
              and len(part["assets"]) == count, "FINALE_BASE")
        for row in part["assets"]:
            check(type(row) is dict and _pin(row.get("origin")) and _pin(row.get("sha256")),
                  "FINALE_BASE")
            origin, digest = row["origin"], row["sha256"]
            check(digest in by_hash and origins.setdefault(origin, digest) == digest,
                  "FINALE_BASE")
    check(len(origins) == len(by_hash) == 25 and set(origins.values()) == set(by_hash),
          "FINALE_BASE")
    return origins, by_hash


def _pictures(req, base, part):
    rows, images = part["assets"], part["images"]
    check(type(rows) is list and type(images) is list and
          len(rows) == len(images) == len(KEYS), "FINALE_ASSETS")
    old, previous = _prior(req, base)
    shared = {"b7.png": req["second"]["assets"][7], "a9.webp": req["first"]["assets"][9]}
    origins, hashes, extra = set(), set(), {}
    for key, row, text in zip(KEYS, rows, images):
        check(type(row) is dict and set(row) == _ROW and row["key"] == key
              and _pin(row["origin"]) and _pin(row["sha256"])
              and all(type(row[k]) is int and 1 <= row[k] <= 2048 for k in ("width", "height"))
              and type(row["bytes"]) is int and 32 <= row["bytes"] <= 5_000_000, "FINALE_ROW")
        check(type(text) is str and len(text) == 4*((row["bytes"]+2)//3), "FINALE_BYTES")
        try:
            blob = base64.b64decode(text, validate=True)
        except ValueError:
            raise ValueError("FINALE_BYTES") from None
        origin, digest = row["origin"], row["sha256"]
        check(len(blob) == row["bytes"] and base64.b64encode(blob).decode("ascii") == text
              and h.sha(blob) == digest, "FINALE_BYTES")
        size = (row["width"], row["height"])
        if key.endswith(".webp"):
            _webp(blob, size)
        else:
            check(blob.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
                  and blob.endswith(b"\0\0\0\0IEND\xaeB\x60\x82")
                  and size == (int.from_bytes(blob[16:20], "big"),
                               int.from_bytes(blob[20:24], "big")), "FINALE_PNG")
        check(origin not in origins and digest not in hashes, "FINALE_DUPLICATE")
        origins.add(origin)
        hashes.add(digest)
        if key in shared:
            # The original row's key can differ before join_art renames chapter two.
            source = shared[key]
            fields = _ROW - {"key"} if key == "b7.png" else {"origin", "sha256", "bytes"}
            check(all(row[k] == source.get(k) for k in fields)
                  and previous.get(digest) == key and base[key] == blob, "FINALE_SHARED")
        else:
            check(key not in base and origin not in old and digest not in previous, "FINALE_SHARED")
            extra[key] = blob
    return extra


def _words(words):
    sentence = _HAN+"+，"+_HAN+"+。"
    check(type(words) is list and len(words) == 4
          and all(type(s) is str and len(s) == n for s, n in zip(words, (4, 41, 10, 13)))
          and re.fullmatch(_HAN+"{4}", words[0]) and re.fullmatch(sentence*2, words[1])
          and re.fullmatch(sentence, words[2]) and re.fullmatch(_HAN+"{12}。", words[3]),
          "FINALE_WORDS")


def _chapter(chapter, words):
    check(type(chapter) is dict, "FINALE_FIELDS")
    labels, props, vessels = [], [], []

    def visit(record, depth=0):
        check(depth <= 4 and 0 < len(record) <= 40, "FINALE_FIELDS")
        page = depth == 0
        positions, pictures, frames = [], [], []
        for k, it in record.items():
            check(type(k) is str and re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,47}", k)
                  and k not in c.RESERVED | {"filter", "filters"}, "FINALE_FIELDS")
            if type(it) is dict:
                visit(it, depth+1)
            elif type(it) is list:
                check(depth == 1 and not frames and it == list(KEYS[2:6]), "FINALE_LIST")
                frames.extend(it)
            elif type(it) in (int, float):
                check(-10000 <= it <= 10000, "FINALE_VALUE")
                if it == 2:
                    labels.append("count")
                else:
                    positions.append(it)
            elif type(it) is str and it in KEYS[:7]:
                pictures.append(KEYS.index(it))
            elif page and type(it) is str and it in (words[0], words[2], words[3]):
                labels.append(it)
            elif page and type(it) is str and re.fullmatch("[A-Za-z]{7}", it):
                labels.append("action")
            elif page and type(it) is str and re.fullmatch(_HAN+" · "+_HAN+"{5}", it):
                labels.append("section")
            elif page and type(it) is str and re.fullmatch(_HAN+"{8}", it):
                labels.append("hint")
            else:
                check(type(it) is str and re.fullmatch(
                    r"rgba\([0-9]{3},[0-9]{3},[0-9]{2},\.[0-9]{1,2}\)", it)
                    and max(map(int, it[5:-1].split(",")[:3])) <= 255, "FINALE_VALUE")
                labels.append(len(it))

        # Canonical serialization sorts object keys. Bind each scope by shape.
        if page:
            check(sorted(pictures) == [0, 1] and not positions, "FINALE_PAGE")
        elif frames:
            check(not pictures and sorted(positions) == [39, 50, 73], "FINALE_CONTAINER")
            vessels.append(frames)
        elif positions or pictures:
            check(depth == 1 and len(pictures) == 1, "FINALE_PROP")
            props.append((pictures[0], sorted(positions)))

    visit(chapter)
    check(len(h.canonical(chapter)) <= 8192, "FINALE_FIELDS")
    check(len(vessels) == 1 and sorted(props) == [(1, [-10, 13, 17, 65]), (6, [8, 12, 57, 86])],
          "FINALE_GEOMETRY")
    check(Counter(labels) == Counter((words[0], words[2], words[3], "action", "section",
                                     "hint", "count", 19, 20)), "FINALE_TEXT")


def material(req, base):
    """Return only new files. The existing 25 pictures and progress script stay in base."""
    check(type(req) is dict and type(req.get("fourth")) is dict, "FINALE_INPUT")
    part = req["fourth"]
    check(set(part) == {*_PINS, "chapter", "assets", "images", "words"}, "FINALE_INPUT")
    check(all(_pin(part[k]) for k in _PINS) and len({part[k] for k in _PINS}) == 4, "FINALE_PIN")
    _words(part["words"])
    _chapter(part["chapter"], part["words"])
    return _pictures(req, base, part)
