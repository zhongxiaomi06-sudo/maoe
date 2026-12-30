"""Localize only pinned font URLs in a root-level @font-face sheet, entirely offline."""

from __future__ import annotations

import hashlib
import re
import struct
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit

if __package__:
    from . import helmet_package as archive
    from . import helmet_resources as resources
else:
    import helmet_package as archive
    import helmet_resources as resources

MAX_URLS = 512
MAX_REFS = 16384
FORMATS = {"woff2": "woff2", "woff": "woff", "truetype": "ttf", "opentype": "otf"}
FLAGS = re.ASCII | re.IGNORECASE
SPACE = re.compile(r"[ \t\r\n\f]+")
CHARSET = re.compile(r'@charset "UTF-8";', FLAGS)
FACE = re.compile(r"@font-face", FLAGS)
NAME = re.compile(r"[a-z-]+", FLAGS)
VALUE = re.compile(r"[^;{}]+")
URL = re.compile(r"""url\(\s*(?:"([^"]+)"|'([^']+)'|([^\s'"()]+))\s*\)""", FLAGS)
FORMAT = re.compile(r"""format\(\s*(["']?)([a-z0-9-]+)\1\s*\)""", FLAGS)
RANGE = re.compile(r"U\+([0-9a-f]{1,6})(?:-([0-9a-f]{1,6}))?", FLAGS)
WILDCARD = re.compile(r"U\+([0-9a-f]*\?+)", FLAGS)
FAMILY = re.compile(r"""(["']?)([\w][\w .+-]*)\1""")
NUMBER = r"(?:[0-9]{1,4}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
STATIC = {
    "font-display": r"auto|block|swap|fallback|optional",
    "font-style": rf"normal|italic|oblique(?:\s+-?{NUMBER}deg){{0,2}}",
    "font-stretch": (
        rf"(?:(?:ultra-|extra-|semi-)?(?:condensed|expanded)|normal|"
        rf"{NUMBER}%(?:\s+{NUMBER}%)?)"
    ),
    "font-weight": rf"normal|bold|{NUMBER}(?:\s+{NUMBER})?",
    "size-adjust": rf"{NUMBER}%",
    **{key + "-override": rf"normal|{NUMBER}%" for key in ("ascent", "descent", "line-gap")},
}


def _check(ok, code="FONT_CSS"):
    if not ok:
        raise ValueError(code)


def _descriptor(name, value):
    if name == "font-family":
        _check(len(value) <= 256 and FAMILY.fullmatch(value))
    elif name == "unicode-range":
        _check(value.count(",") < 65536, "FONT_LIMIT")
        for item in value.split(","):
            item = item.strip(" \r\t\n\f")
            match = RANGE.fullmatch(item)
            if match:
                _check(int(match[1], 16) <= int(match[2] or match[1], 16) <= 0x10FFFF)
            else:
                wild = WILDCARD.fullmatch(item)
                _check(
                    wild and len(wild[1]) <= 6 and int(wild[1].replace("?", "f"), 16) <= 0x10FFFF
                )
    else:
        _check(name in STATIC and re.fullmatch(STATIC[name], value, FLAGS))
        if name == "font-weight" and not value[0].isalpha():
            _check(all(1 <= float(n) <= 1000 for n in value.split()))


class _Ref(NamedTuple):
    start: int
    end: int
    digest: str
    extension: str | None


class _Sheet:
    """Parse a closed descriptor grammar. Never search and replace arbitrary CSS."""

    def __init__(self, text):
        self.text = text
        self.pos = int(text.startswith("\ufeff"))
        self.refs = []

    def skip(self):
        while True:
            blank = SPACE.match(self.text, self.pos)
            if blank:
                self.pos = blank.end()
            if not self.text.startswith("/*", self.pos):
                return
            end = self.text.find("*/", self.pos + 2)
            _check(end != -1)
            comment = self.text[self.pos + 2 : end]
            _check(not re.search(r"source(?:Mapping)?URL\s*=|/\*", comment, FLAGS))
            self.pos = end + 2

    def eat(self, char):
        self.skip()
        if not self.text.startswith(char, self.pos):
            return False
        self.pos += 1
        return True

    def take(self, pattern):
        self.skip()
        match = pattern.match(self.text, self.pos)
        _check(match)
        self.pos = match.end()
        return match

    def source(self):
        match = self.take(URL)
        start, end = match.span(match.lastindex)
        value = self.text[start:end]
        _check(not re.search(r"""["'(){}]|\$\{|/\*""", value), "FONT_URL")
        try:
            digest = resources._digest(value)
            leaf = unquote(urlsplit(value).path, errors="strict").rsplit("/", 1)[-1]
        except ValueError:
            raise ValueError("FONT_URL") from None
        # Extensionless CDN endpoints may specify a format in the descriptor.
        ext = leaf.rsplit(".", 1)[-1].lower() if "." in leaf else None
        _check(ext is None or ext in FORMATS.values(), "FONT_TYPE")
        self.skip()
        fmt = FORMAT.match(self.text, self.pos)
        if fmt:
            self.pos = fmt.end()
            kind = FORMATS.get(fmt[2].lower().removesuffix("-variations"))
            _check(kind and (not ext or ext == kind), "FONT_TYPE")
            ext = kind
        _check(len(self.refs) < MAX_REFS, "FONT_LIMIT")
        self.refs.append(_Ref(start, end, digest, ext))

    def parse(self):
        charset = CHARSET.match(self.text, self.pos)
        if charset:
            self.pos = charset.end()
        self.skip()
        while self.pos < len(self.text):
            self.take(FACE)
            _check(self.eat("{"))
            seen = set()
            while not self.eat("}"):
                key = self.take(NAME)[0].lower()
                _check(key not in seen and self.eat(":"))
                seen.add(key)
                if key == "src":
                    self.source()
                    while self.eat(","):
                        self.source()
                else:
                    _descriptor(key, self.take(VALUE)[0].strip(" \t\r\n\f"))
                if not self.eat(";"):
                    _check(self.eat("}"))
                    break
            _check({"src", "font-family"} <= seen)
            self.skip()
        _check(self.refs)
        _check(len({r.digest for r in self.refs}) <= MAX_URLS, "FONT_LIMIT")
        return self.refs


def _parse(css):
    _check(type(css) is bytes and 0 < len(css) <= archive.MAX_TEXT, "FONT_LIMIT")
    try:
        text = css.decode("utf-8")
    except UnicodeError:
        raise ValueError("FONT_CSS") from None
    _check(not re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f<>\\]", text))
    _check(not archive.SECRETS.search(css), "FONT_PRIVATE")
    return text, _Sheet(text).parse()


def locate(css: bytes) -> list[dict[str, str]]:
    """Return only distinct fingerprints, in first-use order."""
    _, refs = _parse(css)
    return [{"kind": "font", "sha256": key} for key in dict.fromkeys(r.digest for r in refs)]


def _font(ext, data):
    # Structural header checks only. Never load, decompress or execute font bytes.
    signatures = {"woff2": b"wOF2", "woff": b"wOFF", "ttf": b"\0\1\0\0", "otf": b"OTTO"}
    _check(ext in signatures and data[:4] == signatures[ext], "FONT_TYPE")
    if ext in ("woff", "woff2"):
        header = 48 if ext == "woff2" else 44
        _check(len(data) >= header and data[4:8] in (b"OTTO", b"\0\1\0\0"), "FONT_CONTENT")
        size, count, reserved, sfnt = struct.unpack_from(">IHHI", data, 8)
        _check(size == len(data) and 0 < count <= 4095 and not reserved, "FONT_CONTENT")
        _check(12 + 16 * count <= sfnt <= archive.MAX_FILE, "FONT_CONTENT")
        if ext == "woff2":
            compressed = struct.unpack_from(">I", data, 20)[0]
            _check(0 < compressed <= size - header - count * 2, "FONT_CONTENT")
            return
        stride = 20
    else:
        header, stride = 12, 16
        _check(len(data) >= header, "FONT_CONTENT")
        count = struct.unpack_from(">H", data, 4)[0]
        _check(0 < count <= 4095, "FONT_CONTENT")
    end = header + count * stride
    _check(end < len(data), "FONT_CONTENT")
    for index in range(count):
        pos = header + index * stride
        offset, length = struct.unpack_from(">II", data, pos + (4 if ext == "woff" else 8))
        _check(end <= offset <= len(data) - length, "FONT_CONTENT")


def _targets(files, mapping):
    _check(type(files) is dict and type(mapping) is dict and len(mapping) <= MAX_URLS, "FONT_MAP")
    paths = {}
    for key, item in mapping.items():
        _check(type(key) is str and resources.HEX.fullmatch(key), "FONT_HASH")
        _check(type(item) is dict and set(item) == {"path", "sha256"}, "FONT_MAP")
        path, digest = item["path"], item["sha256"]
        _check(type(path) is str and path in files and type(files[path]) is bytes, "FONT_PATH")
        _check(type(digest) is str and resources.HEX.fullmatch(digest), "FONT_HASH")
        _check(paths.setdefault(path, digest) == digest, "FONT_HASH")
    try:
        archive._names([("index.html", 1), *((path, len(files[path])) for path in paths)])
    except (archive._RefusalError, UnicodeError):
        raise ValueError("FONT_PATH") from None
    for path, digest in paths.items():
        data = files[path]
        _check(hashlib.sha256(data).hexdigest() == digest, "FONT_HASH")
        _font(path.rsplit(".", 1)[-1].lower(), data)


def localize(css: bytes, files: dict[str, bytes], mapping: dict) -> bytes:
    """Only for CSS beside index.html. The host binds the sheet path, bytes and final ZIP."""
    text, refs = _parse(css)
    _targets(files, mapping)
    used = {r.digest for r in refs}
    _check(used <= mapping.keys(), "FONT_UNBOUND")
    _check(used == mapping.keys(), "FONT_UNUSED")
    result, pos = [], 0
    for ref in refs:
        path = mapping[ref.digest]["path"]
        _check(not ref.extension or path.lower().endswith("." + ref.extension), "FONT_TYPE")
        result.extend((text[pos : ref.start], "./" + quote(path, safe="/")))
        pos = ref.end
    result.append(text[pos:])
    data = "".join(result).encode()
    _check(len(data) <= archive.MAX_TEXT, "FONT_LIMIT")
    return data
