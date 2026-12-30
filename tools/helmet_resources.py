"""Explicit offline substitutions for an HTML entry, never a downloader or a ZIP bypass."""

from __future__ import annotations

import base64
import hashlib
import re
from html import unescape
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit

if __package__:
    from . import helmet_markup as markup
    from . import helmet_package as archive
else:
    import helmet_markup as markup
    import helmet_package as archive

MAX_MAP = 128
MAX_HINTS = 32
HEX = re.compile(r"[a-f0-9]{64}")
HINTS = {"preconnect", "dns-prefetch"}
IMAGE = set("png jpg jpeg gif webp svg avif bmp ico".split())
AUDIO = set("mp3 m4a ogg oga wav opus flac aac webm".split())
VIDEO = set("mp4 mov webm".split())
KINDS = {
    "stylesheet": {"css"},
    "script": {"js", "mjs"},
    "img": IMAGE,
    "audio": AUDIO,
    "video": VIDEO,
    "source": IMAGE | AUDIO | VIDEO,
}
PRIVATE = re.compile(
    r"(?:^|[^a-z0-9])(?:password|passwd|private[-_]?key|api[-_]?key|credentials?|"
    r"secret|(?:access|refresh|id|auth)?[-_]?token|authorization|signature|session(?:id)?)"
    r"(?:$|[^a-z0-9])|[?&#;](?:key|auth|sig|cookie|code|jwt|pwd|sid)=",
    re.I,
)


def _check(ok, code="RESOURCE"):
    if not ok:
        raise ValueError(code)


def _digest(url):
    # HTML entities are already decoded. Never normalize the approved URL,
    # reorder its query, percent-decode for hashing, or discard fragments.
    _check(
        0 < len(url) <= 4096
        and url.startswith("https://")
        and not re.search(r"[\s\\\x00-\x1f\x7f]|%(?![0-9a-fA-F]{2})", url),
        "RESOURCE_URL",
    )
    parsed = urlsplit(url)
    _check(
        archive.ORIGIN.fullmatch("https://" + parsed.netloc.lower())
        and parsed.hostname
        and not parsed.hostname.endswith((".local", ".internal", ".localhost", ".lan"))
        and (parsed.port is None or parsed.port == 443),
        "RESOURCE_URL",
    )
    decoded = unquote(url, errors="strict")
    _check(
        not re.search(r"[\x00-\x1f\x7f\\]|%[a-fA-F0-9]{2}", decoded)
        and not PRIVATE.search(decoded)
        and not archive.SECRETS.search(decoded.encode()),
        "RESOURCE_PRIVATE",
    )
    return hashlib.sha256(url.encode()).hexdigest()


class _Ref(NamedTuple):
    kind: str
    digest: str
    start: int
    end: int
    integrity: str | None
    extensions: set[str]


class _Entry(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.html = html
        self.line, self.line_start = 1, 0
        self.raw, self.inert = None, []
        self.refs, self.seen = [], set()

    def _offset(self):
        line, col = self.getpos()
        while self.line < line:
            self.line_start = self.html.index("\n", self.line_start) + 1
            self.line += 1
        return self.line_start + col

    @staticmethod
    def _span(raw, attrs, key):
        # Match the parser's complete attribute list before changing any span.
        head = markup.TAG.match(raw)
        _check(head, "RESOURCE_MARKUP")
        pos, span = head.end(), None
        for name, value in attrs:
            match = markup.ATTR.match(raw, pos)
            _check(match and match["name"].lower() == name, "RESOURCE_MARKUP")
            pos = match.end()
            if name == key:
                group = next((g for g in ("dq", "sq", "uq") if match[g] is not None), None)
                _check(group and unescape(match[group]) == value, "RESOURCE_MARKUP")
                span = match.span(group)
        _check(span and markup.END.fullmatch(raw, pos), "RESOURCE_MARKUP")
        return span

    def handle_starttag(self, tag, attrs):
        if self.raw:
            return
        if tag in markup.RAW or tag == "plaintext":
            self.raw = tag
        if tag in ("svg", "math", "template"):
            self.inert.append(tag)
        if self.inert:
            return
        _check(tag != "base", "BASE")
        if tag not in ("link", "script", "img", "audio", "video", "source"):
            return
        values = dict(attrs)
        _check(len(values) == len(attrs), "RESOURCE_MARKUP")
        key = "href" if tag == "link" else "src"
        url = values.get(key)
        if not url:
            return
        test = re.sub(r"[\t\r\n]", "", url.strip())
        if test.lower().startswith("data:"):
            return
        if not re.match(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|[/\\]{2})", test):
            return
        digest = _digest(url)
        _check(digest not in self.seen, "RESOURCE_DUPLICATE")
        self.seen.add(digest)
        _check(len(self.seen) <= MAX_MAP + MAX_HINTS, "RESOURCE_LIMIT")
        kind = (values.get("rel") or "").strip().lower() if tag == "link" else tag
        _check(tag != "link" or kind in HINTS | {"stylesheet"}, "RESOURCE_KIND")
        _check((values.get("crossorigin") or "").lower() in ("", "anonymous"), "RESOURCE_PRIVATE")
        raw, offset = self.get_starttag_text(), self._offset()
        start, end = self._span(raw, attrs, key)
        integrity = values.get("integrity")
        if kind in HINTS:
            # Dropping handlers, IDs or additional link relations is not a hint removal.
            _check(
                set(values) <= {"rel", "href", "crossorigin", "referrerpolicy"}
                and re.fullmatch(r"https://[^/?#]+/?", url),
                "RESOURCE_HINT",
            )
            start, end, extensions = 0, len(raw), set()
        else:
            extensions = KINDS[kind]
            mime = (values.get("type") or "").partition(";")[0].strip().lower()
            if kind == "script":
                _check(
                    mime in ("", "module", "text/javascript", "application/javascript"),
                    "RESOURCE_KIND",
                )
            elif kind == "stylesheet":
                _check(mime in ("", "text/css"), "RESOURCE_KIND")
            elif kind == "source" and mime:
                by_type = {"audio": AUDIO, "video": VIDEO, "image": IMAGE}
                extensions = by_type.get(mime.partition("/")[0], set())
                _check(extensions, "RESOURCE_KIND")
            if "integrity" in values:
                _check(integrity and len(integrity) <= 1024, "RESOURCE_INTEGRITY")
        self.refs.append(_Ref(kind, digest, offset + start, offset + end, integrity, extensions))

    def handle_endtag(self, tag):
        if self.raw:
            if self.raw == tag and tag != "plaintext":
                self.raw = None
        elif self.inert and tag == self.inert[-1]:
            self.inert.pop()

    def handle_startendtag(self, tag, attrs):
        if self.raw:
            return
        _check(tag not in markup.RAW | {"plaintext", "template"}, "RESOURCE_MARKUP")
        super().handle_startendtag(tag, attrs)


def _references(html):
    _check(type(html) is str and len(html) <= archive.MAX_TEXT, "TEXT_SIZE")
    try:
        _check(len(html.encode()) <= archive.MAX_TEXT, "TEXT_SIZE")
        parser = _Entry(html)
        parser.feed(html)
        parser.close()
        return parser.refs
    except Exception as exc:
        if type(exc) is ValueError and re.fullmatch(r"[A-Z_]{2,40}", str(exc)):
            raise
        raise ValueError("RESOURCE_MARKUP") from None


def locate(html: str) -> list[dict[str, str]]:
    """List only the kinds and exact URL fingerprints of eligible external tags."""
    return [{"kind": r.kind, "sha256": r.digest} for r in _references(html)]


def _integrity(value, data):
    tokens = value.split()
    _check(1 <= len(tokens) <= 3, "RESOURCE_INTEGRITY")
    seen = set()
    for token in tokens:
        alg, _, expected = token.partition("-")
        _check(
            alg in {"sha256", "sha384", "sha512"} and alg not in seen,
            "RESOURCE_INTEGRITY",
        )
        seen.add(alg)
        actual = base64.b64encode(hashlib.new(alg, data).digest()).decode()
        _check(actual == expected, "RESOURCE_INTEGRITY")


def _targets(files, mapping, hints):
    _check(type(files) is dict and type(mapping) is dict and type(hints) is list)
    _check(len(mapping) <= MAX_MAP and len(hints) <= MAX_HINTS, "RESOURCE_LIMIT")
    _check(all(type(k) is str and HEX.fullmatch(k) for k in [*mapping, *hints]), "RESOURCE_HASH")
    _check(len(set(hints)) == len(hints) and not set(hints) & mapping.keys(), "RESOURCE_DUPLICATE")
    targets = {}
    for value in mapping.values():
        _check(type(value) is dict and set(value) == {"path", "sha256"}, "RESOURCE_MAP")
        path, digest = value["path"], value["sha256"]
        _check(type(digest) is str and HEX.fullmatch(digest), "RESOURCE_HASH")
        _check(type(path) is str and path in files and type(files[path]) is bytes, "RESOURCE_PATH")
        _check(path not in targets, "RESOURCE_DUPLICATE")
        targets[path] = len(files[path])
    try:
        # Reuse the ZIP name, type, byte and alias rules without packing or
        # scanning unrelated files. The final ZIP must still pass package().
        archive._names([("index.html", 1), *targets.items()])
    except (archive._RefusalError, UnicodeError):
        raise ValueError("RESOURCE_PATH") from None


def _content(data):
    try:
        text = data.decode("utf-8-sig").strip()
    except UnicodeError:
        raise ValueError("RESOURCE_CONTENT") from None
    _check(
        text
        and "\x00" not in text
        and not re.match(r"(?i)<(?:!doctype\s+html|html|head|body|script)\b", text),
        "RESOURCE_CONTENT",
    )


def localize(html: str, files: dict[str, bytes], mapping: dict, hints: list[str]) -> str:
    """Apply only pinned replacements. The caller must still validate the complete package."""
    _targets(files, mapping, hints)
    refs = _references(html)
    used, removed, out, pos = set(), set(), [], 0
    for ref in refs:
        out.append(html[pos : ref.start])
        if ref.kind in HINTS:
            _check(ref.digest in hints, "RESOURCE_HINT")
            removed.add(ref.digest)
        else:
            _check(ref.digest in mapping, "RESOURCE_UNBOUND")
            used.add(ref.digest)
            entry = mapping[ref.digest]
            path = entry["path"]
            ext = path.rsplit(".", 1)[-1].lower()
            _check(ext in ref.extensions, "RESOURCE_KIND")
            data = files[path]
            _check(hashlib.sha256(data).hexdigest() == entry["sha256"], "RESOURCE_HASH")
            if ref.kind in ("script", "stylesheet"):
                _content(data)
            if ref.integrity:
                _integrity(ref.integrity, data)
            out.append("./" + quote(path, safe="/"))
        pos = ref.end
    _check(used == mapping.keys() and removed == set(hints), "RESOURCE_UNUSED")
    out.append(html[pos:])
    result = "".join(out)
    _check(len(result.encode()) <= archive.MAX_TEXT, "TEXT_SIZE")
    return result
