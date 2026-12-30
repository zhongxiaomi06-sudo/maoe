"""Project approved local quiz data to a standalone JSON asset, never JavaScript."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from urllib.parse import quote

if __package__:
    from . import helmet_package as archive
    from . import helmet_resources as resources
else:
    import helmet_package as archive
    import helmet_resources as resources

MAX_BYTES = 4_000_000
MAX_FIELDS = 64
MAX_NODES = 50_000
MAX_DEPTH = 24
MAX_STRING = 32_768
MAX_IMAGES = 512
MAX_SAFE_INTEGER = 2**53 - 1
KEY = re.compile(r"[\w-]{1,96}")
RESERVED = {
    "proto",
    "prototype",
    "constructor",
    "tojson",
    "tostring",
    "valueof",
    "innerhtml",
    "outerhtml",
    "srcdoc",
    "onclick",
    "onload",
    "onerror",
}
PRIVATE_KEY = re.compile(
    r"password|passwd|credential|secret|apikey|privatekey|publickey|token|authorization|"
    r"authentication|signature|session|cookie|openid|unionid|userid|username|userdata|"
    r"deviceid|accountid|fullname|realname|nickname|avatarurl|address|location|latitude|"
    r"longitude|phone|mobile|email|wechat|身份证|密码|地址|经纬度|姓名|手机号|电话|邮箱|微信|"
    r"^(?:auth|accesskey|keyid|pwd|jwt|sid|uid|gps|ip|lat|lng|qq|tel|contact|identity|"
    r"userinfo|user|profile|account|contacts|个人信息|联系方式)$"
)
PRIVATE_VALUE = re.compile(
    r"@|(?:^|[^\d])(?:1[3-9](?:[ -]?\d){9}|\d{15,18}[xX]?)(?!\d)|"
    r"\b(?:bearer\s+\S+|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.)|"
    r"(?:secret|password|api[-_]?key|token|signature|cookie|authorization|"
    r"(?:open|union|user|device)[-_]?id|(?:e[-_]?mail|phone|mobile|session)|"
    r"姓名|身份证|手机号|电话|微信|地址|邮箱|密码)\s*[:=]|"
    r"(?:[A-Za-z0-9+/_-]){96,}",
    re.I,
)
UNSAFE = re.compile(
    r"""[<>\\]|//|(?:^|[\s"'(])(?:/|\.\.?/|~/)|(?:^|/)\.\.(?:/|$)|%[a-fA-F0-9]{2}|"""
    r"&(?:#\w+|[a-z]+);|(?:https?|wss?|ftp|blob|data|javascript|vbscript|file|mailto|tel)\s*:|"
    r"""[a-z][a-z0-9+.-]{0,24}:/|(?:^|[^\w])(?:www\.|url\s*\(|@import\b)|"""
    r"""\b(?:[a-z0-9-]{1,63}\.){1,10}(?:com|net|org|cn|io|dev|app|example|invalid)\b|"""
    r"""\b(?:\d{1,3}\.){3}\d{1,3}\b|\b(?:on(?:click|error|load)\s*=|eval\s*\()|"""
    r"""(?:\.(?:png|jpe?g|webp|gif|avif|svg|js|mjs|html?))(?:$|[?#])""",
    re.I | re.ASCII,
)


class _DeniedError(Exception):
    pass


def _check(value, code):
    if not value:
        raise _DeniedError(code)


def _shape(raw):
    # Bound container allocation before calling the JSON decoder. Delimiters
    # within quoted strings (including escaped quotes) have no structural role.
    quoted = escaped = False
    depth = separators = 0
    for b in raw:
        if quoted:
            if escaped:
                escaped = False
            elif b == 92:
                escaped = True
            elif b == 34:
                quoted = False
        elif b == 34:
            quoted = True
        elif b in (91, 123):
            depth += 1
            separators += 1
            _check(depth <= MAX_DEPTH, "DATA_LIMIT")
        elif b in (93, 125):
            depth -= 1
        elif b == 44:
            separators += 1
        if separators > 2 * MAX_NODES:
            raise _DeniedError("DATA_LIMIT")


def _object(pairs):
    result, seen = {}, set()
    for key, value in pairs:
        _check(len(key.encode()) <= 256, "DATA_LIMIT")
        alias = unicodedata.normalize("NFKC", key).casefold()
        _check(alias not in seen, "DATA_DUPLICATE")
        seen.add(alias)
        result[key] = value
    return result


def _number(value):
    _check(len(value) <= 48, "DATA_NUMBER")
    if re.fullmatch(r"-?\d+", value):
        number = int(value)
    else:
        number = float(value)
        _check(math.isfinite(number), "DATA_NUMBER")
        if not number:
            _check(not re.search(r"[1-9]", value.lower().split("e")[0]), "DATA_NUMBER")
    _check(abs(number) <= MAX_SAFE_INTEGER, "DATA_NUMBER")
    return number


def _key(value):
    _check(
        type(value) is str
        and KEY.fullmatch(value)
        and unicodedata.normalize("NFKC", value) == value,
        "DATA_FIELD",
    )
    name = re.sub("[-_]", "", value.casefold())
    _check(
        name not in RESERVED and not PRIVATE_KEY.search(name) and not PRIVATE_VALUE.search(value),
        "DATA_PRIVATE",
    )


_COUNT_FIELD = r"\{\{[A-Za-z_][A-Za-z_0-9]{0,39}\}\}"
_COUNT_LABEL = re.compile(
    _COUNT_FIELD + r" / (?:" + _COUNT_FIELD + r"|[0-9]{1,6}(?: [\u3400-\u9fff]{1,12})?)"
)


_DISPLAY_INDEX = re.compile(r"[A-Z]{1,24} [A-Z]{1,24} / [0-9]{1,6}")
_DEMO = re.compile(r"(?:\./)?(?:\.?[\w-][\w.-]*/){1,8}[\w-][\w.-]*\.html")
_SERVICE_KEY = re.compile(
    r"endpoint|baseurl|webhook|clientid|appid|accesskey|secret|credential|^host(?:name)?$|"
    r"connectionstring|database|account|tenant|^(?:env|environment|port|proxy|server|"
    r"headers?|domain|region|service|registry|username|bearer|key|pem|dsn|private|oauth)$"
)
_RELATIVE_RASTER = re.compile(
    r"(?:\./)?(?:[\w-]+/){0,12}[\w-]+(?:\.[\w-]+)*\.(?:png|jpe?g|webp|gif|avif)", re.I
)


def _plain(value, *, module_data=False):
    norm = unicodedata.normalize("NFKC", value)
    _check(
        not any(unicodedata.category(c).startswith("C") and c not in "\t\n\r" for c in norm),
        "DATA_TEXT",
    )
    # Browsers remove internal tabs and ASCII newlines when parsing a URL.
    compact = re.sub(r"[\t\r\n]", "", norm).strip()
    for text in dict.fromkeys((norm.strip(), compact)):
        _check(
            not PRIVATE_VALUE.search(text) and not archive.SECRETS.search(text.encode()),
            "DATA_PRIVATE",
        )
        # A whole display counter has no path components. Do not generalize
        # this to other strings containing slash-separated paths or queries.
        is_label = _COUNT_LABEL.fullmatch(value) or module_data and _DISPLAY_INDEX.fullmatch(value)
        display = text.replace(" / ", " of ") if is_label else text
        _check(not UNSAFE.search(display), "DATA_REFERENCE")


def _raster(path, blob):
    ext = path.rsplit(".", 1)[-1].lower()
    # An extension alone must not turn a document or a script into an image.
    return (
        ext == "png"
        and blob.startswith(b"\x89PNG\r\n\x1a\n")
        or ext in {"jpg", "jpeg"}
        and blob.startswith(b"\xff\xd8\xff")
        or ext == "gif"
        and blob[:6] in {b"GIF87a", b"GIF89a"}
        or ext == "webp"
        and blob[:4] == b"RIFF"
        and blob[8:12] == b"WEBP"
        or ext == "avif"
        and blob[4:12] in {b"ftypavif", b"ftypavis"}
    )


def _targets(images, files):
    _check(
        type(images) is dict
        and len(images) <= MAX_IMAGES
        and type(files) is dict
        and len(files) <= archive.MAX_FILES,
        "DATA_MAP",
    )
    if not images:
        return {}
    _check(all(type(k) is str and type(v) is bytes for k, v in files.items()), "DATA_PATH")
    # Validate aliases even against other package entries, without reading a
    # path, packing the source dataset, or requiring the entry to be built yet.
    names = [(path, len(blob)) for path, blob in files.items()]
    if "index.html" not in files:
        names.append(("index.html", 1))
    try:
        archive._names(names)
    except (archive._RefusalError, UnicodeError):
        raise _DeniedError("DATA_PATH") from None
    result, verified = {}, {}
    for key, item in images.items():
        _check(
            type(key) is str
            and resources.HEX.fullmatch(key)
            and type(item) is dict
            and set(item) == {"path", "sha256"},
            "DATA_MAP",
        )
        path, sha = item["path"], item["sha256"]
        _check(
            type(path) is str
            and path in files
            and type(sha) is str
            and resources.HEX.fullmatch(sha),
            "DATA_MAP",
        )
        if path not in verified:
            blob = files[path]
            _check(_raster(path, blob), "DATA_IMAGE")
            _check(
                not PRIVATE_VALUE.search(unicodedata.normalize("NFKC", path))
                and not archive.SECRETS.search(blob),
                "DATA_PRIVATE",
            )
            verified[path] = hashlib.sha256(blob).hexdigest()
        _check(verified[path] == sha, "DATA_HASH")
        result[key] = "./" + quote(path, safe="/")
    return result


def _project(raw, fields, images, files, *, pin=None):
    _check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "DATA_LIMIT")
    _shape(raw)
    obj = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_object,
        parse_int=_number,
        parse_float=_number,
        parse_constant=_number,
    )
    _check(type(obj) is dict, "DATA_FIELD")
    if pin is not None:
        fields = list(obj)
        if "omitDemo" in pin:
            # Omit only a single explicitly pinned top-level demo reference.
            # It is never opened, resolved, sent to Node or bundled as a URL.
            omitted = [
                k for k, v in obj.items()
                if type(v) is str and len(v) <= 240 and _DEMO.fullmatch(v)
                and unicodedata.normalize("NFKC", v) == v
                and not PRIVATE_VALUE.search(v) and not archive.SECRETS.search(v.encode())
                and hashlib.sha256(k.encode() + b"\0" + v.encode()).hexdigest() == pin["omitDemo"]
            ]
            _check(len(omitted) == 1, "DATA_OMISSION")
            _key(omitted[0])
            fields.remove(omitted[0])
    _check(type(fields) is list and 1 <= len(fields) <= MAX_FIELDS, "DATA_FIELD")
    for key in fields:
        _key(key)
    _check(len(set(fields)) == len(fields), "DATA_DUPLICATE")
    _check(all(key in obj for key in fields), "DATA_FIELD")
    targets = _targets(images, files)
    used = set()
    remaining, image_bytes = MAX_NODES, 0

    def visit(value, selected):
        nonlocal remaining, image_bytes
        remaining -= 1
        _check(remaining >= 0, "DATA_LIMIT")
        if type(value) is dict:
            for key, child in value.items():
                if selected:
                    _key(key)
                    if pin is not None and pin.get("kind") == "content":
                        _check(
                            not _SERVICE_KEY.search(re.sub("[-_]", "", key.casefold())),
                            "DATA_PRIVATE",
                        )
                value[key] = visit(child, selected)
        elif type(value) is list:
            for i, child in enumerate(value):
                value[i] = visit(child, selected)
        elif type(value) is str:
            _check(len(value.encode()) <= MAX_STRING, "DATA_LIMIT")
            if selected and pin is not None and _RELATIVE_RASTER.fullmatch(value):
                # A relative reference is a lookup key, never a filesystem path.
                # The target must independently be present in the sealed inputs.
                _check(
                    unicodedata.normalize("NFKC", value) == value
                    and not PRIVATE_VALUE.search(value)
                    and not archive.SECRETS.search(value.encode()),
                    "DATA_PRIVATE",
                )
                key = hashlib.sha256(value.encode()).hexdigest()
            elif selected and value.startswith("https://") and pin is None:
                # Hash the decoded JSON string exactly, not a URL-decoded,
                # normalized, truncated or HTML-unescaped approximation.
                try:
                    key = resources._digest(value)
                except ValueError:
                    raise _DeniedError("DATA_REFERENCE") from None
            else:
                if selected:
                    _plain(value, module_data=pin is not None)
                return value
            _check(key in targets, "DATA_UNBOUND")
            used.add(key)
            # Percent-encoded target paths can be much longer than a
            # short source URL. Bound repeated references before dumps.
            image_bytes += len(targets[key])
            _check(image_bytes <= MAX_BYTES, "DATA_LIMIT")
            return targets[key]
        elif selected and type(value) in (int, float):
            # Do not interpret the fractional digits of a small, finite scalar
            # as a standalone phone or ID. Integers and strings remain checked.
            fractional = (
                pin is not None and type(value) is float and abs(value) < 10
                and not value.is_integer()
            )
            _check(fractional or not PRIVATE_VALUE.search(str(value)), "DATA_PRIVATE")
        return value

    for key, value in obj.items():
        obj[key] = visit(value, key in fields)
    _check(used == targets.keys(), "DATA_UNUSED")
    result = json.dumps(
        {key: obj[key] for key in fields},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    encoded = result.encode("utf-8")
    _check(len(encoded) <= MAX_BYTES, "DATA_LIMIT")
    _check(not archive.SECRETS.search(encoded), "DATA_PRIVATE")
    return encoded


def module(raw: bytes, pin: dict, files: dict[str, bytes]) -> bytes:
    """Project an entire hash-bound data object, with no implicit field exclusions."""
    try:
        _check(
            type(pin) is dict and set(pin) - {"images", "omitDemo", "kind"} == {"sha256"}
            and ("kind" not in pin or pin["kind"] == "content")
            and type(raw) is bytes and hashlib.sha256(raw).hexdigest() == pin["sha256"],
            "DATA_CHANGED",
        )
        return _project(raw, None, pin.get("images", {}), files, pin=pin)
    except _DeniedError as exc:
        raise ValueError(str(exc)) from None
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ValueError("DATA_JSON") from None


def project(raw: bytes, fields: list[str], images: dict, files: dict[str, bytes]) -> bytes:
    """Produce standalone UTF-8 JSON, not an HTML/JS snippet. Errors expose no input bytes."""
    try:
        return _project(raw, fields, images, files)
    except _DeniedError as exc:
        raise ValueError(str(exc)) from None
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ValueError("DATA_JSON") from None
