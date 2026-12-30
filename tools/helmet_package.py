"""Canonical Helmet HTML archives. Never execute, fetch or extract project content."""

import base64
import io
import json
import re
import struct
import unicodedata
import zipfile
from collections import deque
from html.parser import HTMLParser
from urllib.parse import unquote, unquote_to_bytes, urlsplit

MAX_ZIP = 100_000_000
MAX_TOTAL = 256_000_000
MAX_FILE = 128_000_000
MAX_TEXT = 16_000_000
MAX_FILES = 4096
MAX_PATH = 240
TEXT = set("html htm css js mjs svg json gltf webmanifest txt xml vert frag glsl wgsl vtt".split())
MEDIA = set(
    "png jpg jpeg gif webp svg avif bmp ico tga hdr exr dds ktx ktx2 basis webm mp4 mov "
    "mp3 m4a ogg oga wav opus flac aac woff woff2 ttf otf eot glb gltf wasm".split()
)
EXTENSIONS = TEXT | MEDIA | set("bin data atlas dat fbx obj mtl".split())
RESERVED = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)
SENSITIVE = re.compile(
    r"(?:^|[-_. ])(?:credentials?|secrets?|password|private[-_]?key|api[-_]?key|"
    r"access[-_]?token|id_rsa|id_ed25519|npmrc|env|node_modules)(?:[-_. ]|$)",
    re.I,
)
SECRETS = re.compile(
    rb"""-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_[\w]{30,}|github_pat_[\w]{40,}"""
    rb"""|AKIA[A-Z0-9]{16}|sk-[a-z\d_-]{18,}|AIza[\w-]{32,}|Bearer[ \t]+[\w./+-]{10,})"""
    rb"""|\b(?:api[-_]?key|(?:access|refresh|auth)[-_]?token|password|(?:client|app)[-_]?secret"""
    rb"""|secret|token|authorization)["']?\s*[:=]\s*["'\x60][^"'\x60\r\n]{5,}["'\x60]"""
    rb"""|[?&](?:token|access_token|api[_-]?key|signature)=[^&#'"\s]{4,}"""
    rb"""|https?://[^/\s"'@]{1,128}:[^/\s"'@]{1,128}@""",
    re.I,
)
ORIGIN = re.compile(
    r"https://(?:[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?::[1-9][0-9]{0,4})?"
)
CSS_TOKEN = re.compile(
    r"""(?P<comment>/\*.*?\*/)|(?P<link>@import\b)|(?P<images>image-set\s*\()|(?P<end>\))"""
    r"""|url\s*\(\s*(?:"(?P<double>[^"]*)"|'(?P<single>[^']*)'|(?P<raw>[^'"\s)]+))"""
    r"""|(?P<quoted>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')""",
    re.I | re.S,
)
JS_TOKEN = re.compile(
    r"""//[^\n\r]*|/\*.*?\*/|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'"""
    r"""|\x60(?:\\.|[^\x60\\])*\x60|[\w$]+|[^\s]""",
    re.S,
)
JS_UNESCAPE = re.compile(r"""\\(?:x([a-fA-F\d]{2})|u([a-fA-F\d]{4})|([\\/'"\x60]))""")
DATA_TYPE = re.compile(
    r"(?:image/(?:png|jpeg|webp|gif|avif|svg\+xml|x-icon)|audio/[\w.+-]+|video/[\w.+-]+|"
    r"font/[\w.+-]+|application/(?:octet-stream|font-woff|x-font-ttf|wasm))"
)


class _RefusalError(Exception):
    pass


def _require(ok, code):
    if not ok:
        raise _RefusalError(code)


def _ext(path):
    return path.rsplit(".", 1)[-1].lower()


def _names(entries):
    """Check declared sizes, normalized aliases and file/directory collisions first."""
    _require(1 <= len(entries) <= MAX_FILES, "FILE_COUNT")
    seen, folders, total = set(), {}, 0
    for name, size in entries:
        _require(type(name) is str and 0 < len(name.encode()) <= MAX_PATH, "PATH")
        _require(0 < size <= MAX_FILE, "FILE_SIZE")
        total += size
        _require(total <= MAX_TOTAL, "TOTAL_SIZE")
        normalized = unicodedata.normalize("NFKC", name)
        _require(not re.search(r'[\\:*?"<>|%#]', normalized), "PATH")
        _require(not any(unicodedata.category(c).startswith("C") for c in normalized), "PATH")
        parts = normalized.split("/")
        _require(len(parts) == len(name.split("/")) <= 24, "PATH")
        for part in parts:
            _require(part and part[0] != "." and part == part.strip() and part[-1] != ".", "PATH")
            _require(not RESERVED.match(part), "PATH")
            _require(not SENSITIVE.search(part), "CREDENTIALS")
        key = normalized.casefold()
        _require(key not in seen and key not in folders, "NAME_CONFLICT")
        for i in range(1, len(parts)):
            parent = "/".join(name.split("/")[:i])
            alias = "/".join(parts[:i]).casefold()
            _require(
                alias not in seen and folders.setdefault(alias, parent) == parent,
                "NAME_CONFLICT",
            )
        seen.add(key)
        _require("." in parts[-1] and _ext(name) in EXTENSIONS, "FILE_TYPE")
        _require(_ext(name) not in TEXT or size <= MAX_TEXT, "TEXT_SIZE")
    _require(any(name == "index.html" for name, _ in entries), "ENTRY")


def _srcset(value):
    # Commas inside a data URI belong to the URL up to the first whitespace.
    for item in re.finditer(r"(?:^|,)\s*([^\s,]+(?:,[^\s]+)?)(?:\s+[^,]*)?", value):
        ref = item[1]
        if ref.lower().startswith("data:"):
            yield ref.rstrip(",")
        else:
            yield from filter(None, ref.split(","))


def _css(text, ref):
    link = images = False
    for m in CSS_TOKEN.finditer(text):
        if m["comment"]:
            continue
        if m["link"]:
            link = True
            continue
        if m["images"]:
            images = True
        if m["end"]:
            images = False
        url = m["double"] or m["single"] or m["raw"]
        if url is not None:
            ref(url)
        elif m["quoted"] and (link or images):
            ref(m["quoted"][1:-1])
        link = False


# Recognize only the DOM serializer operand, never a literal payload, external
# URL, empty string or arbitrary function. Runtime requests remain isolated.
SERIALIZED_SVG = re.compile(
    r"\s*\+\s*encodeURIComponent\s*\(\s*\(\s*new\s+XMLSerializer(?:\s*\(\s*\))?\s*\)"
    r"\s*\.\s*serializeToString\s*\(\s*[a-zA-Z_$][\w$]{0,79}\s*\)\s*\)"
    r"(?=\s*(?:[,;)}\]]|\Z))",
    re.ASCII,
)


def _js(text, ref, document, module=None):
    """Literal operands only. Module imports and DOM loads have different URL bases."""
    prev = deque(maxlen=6)
    for match in JS_TOKEN.finditer(text):
        tok = match[0]
        if tok.startswith(("//", "/*")):
            continue
        if tok[0] in "'\"\x60" and len(tok) >= 2:
            literal = tok[1:-1]
            prefix = list(prev)
            tail = prefix[-1] if prev else ""
            fn = prefix[-2] if len(prev) >= 2 and tail == "(" else ""
            operand = fn == "import" or tail in ("import", "from")
            after = text[match.end() : match.end() + 100]
            module_url = fn == "URL" and re.match(r"\s*,\s*import\s*\.\s*meta\s*\.\s*url\b", after)
            api = fn in ("fetch", "Request", "EventSource", "sendBeacon", "WebSocket")
            api |= tail == "," and len(prev) >= 4 and prefix[-4:-2] == ["open", "("]
            if "\\" in literal:
                literal = JS_UNESCAPE.sub(lambda m: m[3] or chr(int(m[1] or m[2], 16)), literal)
            # A fixed origin is checkable even when the path is interpolated.
            dynamic = "\x24{" in literal or re.match(r"\s*\+", after)
            svg_builder = (
                literal.lower() == "data:image/svg+xml;charset=utf-8,"
                and tail == "="
                and prefix[-2:-1] == ["src"]
                and (expr := SERIALIZED_SVG.match(text, match.end()))
                and expr.end() - match.end() <= 240
            )
            if not svg_builder and (
                not dynamic or re.match(r"^(?:[a-z][\w+.-]*:|//)", literal, re.I)
            ):
                if operand:
                    (module or ref)(literal)
                elif module_url:
                    ref(literal)
                elif api:
                    document(literal, service=True)
                elif (
                    fn in ("Audio", "Worker", "SharedWorker", "importScripts", "load", "loadAsync")
                    or tail in ("=", ":")
                    and len(prev) > 1
                    and prefix[-2] in ("src", "poster")
                    or prefix[-4:] == ["setAttribute", "(", "src", ","]
                ):
                    document(literal)
                elif fn == "FontFace" or "url(" in literal and tail in ("=", ":"):
                    _css(literal, document)
                elif (
                    1 < len(literal) <= 1024
                    and not re.search(r"""[\s<>{}'"\\]""", literal)
                    and "." in literal
                    and _ext(re.split("[?#]", literal, maxsplit=1)[0]) in MEDIA
                    and not literal.startswith(("#", "data:"))
                    and (not literal.startswith(".") or literal.startswith(("./", "../")))
                ):
                    document(literal)
            tok = literal if literal == "src" else "<literal>"
        prev.append(tok)


class _Page(HTMLParser):
    def __init__(self, ref, document, module=None, mapping=None):
        super().__init__(convert_charrefs=True)
        self.ref, self.document = ref, document
        self.module, self.mapping = module, mapping
        self.content = None
        self.entry = False

    def handle_starttag(self, tag, attrs):
        _require(tag != "base", "BASE")
        self.entry = True
        values = dict(attrs)
        _require(len(values) == len(attrs), "HTML")
        kind = (values.get("type") or "").lower().partition(";")[0].strip()
        if tag == "script" and kind == "importmap":
            self.content = "importmap"
        elif tag == "script" and kind in (
            "",
            "module",
            "text/javascript",
            "application/javascript",
        ):
            self.content = "script"
        elif tag == "style":
            self.content = "style"
        for k, v in attrs:
            if not v:
                continue
            if k == "srcdoc" or (
                tag == "meta" and k == "http-equiv" and v.strip().lower() == "refresh"
            ):
                raise _RefusalError("HTML")
            if k in ("src", "poster", "xlink:href", "background") or (
                k == "href" and tag not in ("a", "area") or tag == "object" and k == "data"
            ):
                self.ref(v)
            elif k in ("srcset", "imagesrcset"):
                for url in _srcset(v):
                    self.ref(url)
            elif k == "style" or "url(" in v.lower():
                _css(v, self.ref)
            elif k.startswith("on"):
                _js(v, self.ref, self.document, self.module)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.content = None

    def handle_data(self, data):
        if self.content == "style":
            _css(data, self.ref)
        elif self.content == "script":
            _js(data, self.ref, self.document, self.module)
        elif self.content == "importmap":
            _require(self.mapping is not None, "IMPORT_MAP")
            self.mapping(data)


def _validate(files, services):
    _require(type(services) is tuple and len(services) <= 16, "SERVICES")
    for origin in services:
        _require(
            type(origin) is str and len(origin) <= 256 and ORIGIN.fullmatch(origin), "SERVICES"
        )
        if origin.count(":") > 1:
            _require(int(origin.rpartition(":")[2]) <= 65535, "SERVICES")
    _require(len(set(services)) == len(services), "SERVICES")
    budget = 0
    aliases = {}

    def check(url, owner, *, service=False, depth=0):
        nonlocal budget
        budget += 1
        _require(budget <= 100_000 and depth < 4, "REFERENCE_LIMIT")
        url = url.strip()
        _require(url and "\\" not in url and not any(ord(c) < 32 for c in url), "REFERENCE")
        if url.startswith("#"):
            return
        if url.lower().startswith("data:"):
            head, comma, encoded = url[5:].partition(",")
            mime, *options = head.lower().split(";")
            _require(comma and DATA_TYPE.fullmatch(mime), "DATA")
            raw = unquote_to_bytes(encoded)
            if "base64" in options:
                raw = base64.b64decode(b"".join(raw.split()), validate=True)
            _require(raw and len(raw) <= MAX_TEXT, "DATA")
            _require(not SECRETS.search(raw), "CREDENTIALS")
            if mime == "image/svg+xml":
                page = _Page(lambda u: check(u, owner, depth=depth + 1), reject)
                page.feed(raw.decode("utf-8"))
                page.close()
            return
        _require(len(url) <= 4096, "REFERENCE")
        parsed = urlsplit(url)
        path = unquote(parsed.path, errors="strict")
        if parsed.scheme or parsed.netloc or url.startswith("//"):
            static = MEDIA | {"js", "mjs", "css", "html", "htm", "bin", "webmanifest"}
            allowed = service and parsed.scheme == "https" and _ext(path) not in static
            _require(allowed and "https://" + parsed.netloc in services, "EXTERNAL")
            return
        _require(not re.search(r"[%\\:\x00-\x1f]", path) and not path.startswith("/"), "REFERENCE")
        parts = owner.split("/")[:-1]
        for piece in path.split("/"):
            if piece in ("", "."):
                continue
            if piece == "..":
                _require(parts, "TRAVERSAL")
                parts.pop()
            else:
                parts.append(piece)
        _require("/".join(parts) in files, "MISSING_ASSET")

    def reject(*args, **kwargs):
        raise _RefusalError("DATA")

    def mapping(data):
        obj = json.loads(data)
        _require(not aliases and set(obj) == {"imports"}, "IMPORT_MAP")
        entries = obj["imports"]
        _require(type(entries) is dict and 0 < len(entries) <= 128, "IMPORT_MAP")
        for symbol, target in entries.items():
            _require(re.fullmatch(r"[@a-zA-Z0-9][@a-zA-Z0-9/._-]{0,126}", symbol), "IMPORT_MAP")
            _require(type(target) is str and target.startswith("./"), "IMPORT_MAP")
            if symbol.endswith("/"):
                _require(target.endswith("/") and ".." not in target.split("/"), "IMPORT_MAP")
                _require(any(path.startswith(target[2:]) for path in files), "MISSING_ASSET")
            else:
                check(target, "index.html")
            aliases[symbol] = target

    for name in sorted(files, key=lambda x: x != "index.html"):
        data = files[name]
        ext = _ext(name)
        _require(not SECRETS.search(data), "CREDENTIALS")
        if ext not in TEXT and ext != "glb":
            continue
        text = data.decode("utf-8-sig") if ext in TEXT else ""
        _require("\x00" not in text, "TEXT")
        owner = name if ext in ("html", "htm", "svg") else "index.html"

        def ref(url, *, current=name):
            check(url, current)

        def document(url, *, service=False, current=owner):
            check(url, current, service=service)

        def module(url, *, current=name):
            for alias in sorted(aliases, key=len, reverse=True):
                if alias == url or alias.endswith("/") and url.startswith(alias):
                    check(aliases[alias] + url[len(alias) :], "index.html")
                    return
            check(url, current)

        if ext in ("html", "htm", "svg"):
            page = _Page(ref, document, module, mapping if name == "index.html" else None)
            page.feed(text)
            page.close()
            _require(page.entry, "HTML")
        elif ext == "css":
            _css(text, ref)
        elif ext in ("mjs", "js"):
            _js(text, ref, document, module)
        elif ext in ("gltf", "glb"):
            if ext == "glb":
                _require(len(data) >= 20, "GLB")
                magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
                _require(magic == b"glTF" and version == 2 and size == len(data), "GLB")
                _require(kind == b"JSON" and length <= min(MAX_TEXT, size - 20), "GLB")
                text = data[20 : 20 + length].decode()
            model = json.loads(text)
            for group in ("buffers", "images"):
                for item in model.get(group, []):
                    if "uri" in item:
                        ref(item["uri"])
        elif ext == "webmanifest":
            for image in json.loads(text).get("icons", []):
                ref(image["src"])


def _encode(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", allowZip64=False) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            _require(out.tell() <= MAX_ZIP, "ZIP_SIZE")
    _require(out.tell() <= MAX_ZIP, "ZIP_SIZE")
    return out.getvalue()


def package(files: dict[str, bytes], *, services: tuple = ()) -> bytes:
    """Return stable, relative-path ZIP bytes validated against the selected service origins."""
    try:
        _require(type(files) is dict and 1 <= len(files) <= MAX_FILES, "FILE_COUNT")
        files = files.copy()
        _require(all(type(data) is bytes for data in files.values()), "INPUT")
        _names([(name, len(data)) for name, data in files.items()])
        _validate(files, services)
        return _encode(files)
    except _RefusalError as exc:
        raise ValueError(str(exc)) from None
    except Exception:
        raise ValueError("PACKAGE") from None


def verify_package(blob: bytes, *, services: tuple = ()) -> dict[str, bytes]:
    """Read only this producer's canonical ZIP format, entirely in memory."""
    try:
        _require(type(blob) is bytes and 22 <= len(blob) <= MAX_ZIP, "ZIP_SIZE")
        # Reject comments, multi-disk, unbounded central directories and ZIP64
        # before handing the archive to ZipFile. No member is opened here.
        sig, disk, start, count, total, size, offset, note = struct.unpack_from(
            "<4s4H2IH", blob, len(blob) - 22
        )
        _require(sig == b"PK\x05\x06" and disk == start == note == 0, "ARCHIVE")
        _require(count == total and 1 <= count <= MAX_FILES, "FILE_COUNT")
        _require(offset + size == len(blob) - 22 and size <= count * (46 + MAX_PATH), "ARCHIVE")
        _require(blob[-42:-38] != b"PK\x06\x07", "ARCHIVE")
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            rows = archive.infolist()
            _require(len(rows) == count, "ARCHIVE")
            _names([(row.filename, row.file_size) for row in rows])
            for row in rows:
                _require(
                    row.orig_filename == row.filename
                    and not row.extra
                    and not row.comment
                    and row.compress_type == zipfile.ZIP_DEFLATED
                    and row.flag_bits in (0, 0x800)
                    and row.external_attr == 0o100644 << 16
                    and 0 < row.compress_size <= len(blob),
                    "ARCHIVE",
                )
            files = {row.filename: archive.read(row) for row in rows}
        _validate(files, services)
        _require(_encode(files) == blob, "ARCHIVE")
        return files
    except _RefusalError as exc:
        raise ValueError(str(exc)) from None
    except Exception:
        raise ValueError("ARCHIVE") from None
