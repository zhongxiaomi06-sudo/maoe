"""Reversible relocation of one pinned, statically verified module preload helper."""

import hashlib
import json
import re
import subprocess
from html.parser import HTMLParser

import lab

# Preserve the page's rem proportions and the internal scroll container.
# Never accept project CSS snippets or arbitrary selectors through the plan.
DESKTOP_COLUMN = b"""
@media screen and (min-width:1000px) and (min-height:700px) {
  html:root {font-size:clamp(16px,calc(100svh / 48),20px)!important}
  html:root > body {width:25rem!important;max-width:100%!important;
    margin-inline:auto!important;box-sizing:border-box!important}
}
"""


def require(value, code="PRELOAD_INPUT"):
    if not value:
        raise ValueError(code)


def validate(req):
    spec = req["preload"]
    require(
        set(req) <= {"preload", "source", "relative", "licenses", "orders", "plans", "confirm"}
        and "source" in req and not req.get("orders") and req.get("relative") is True
        and len(req["plans"]) == 2
        and all(p.get("bootstrapFragment") for p in req["plans"])
        and type(spec) is dict and set(spec) - {"desktopColumn"} == {"caller", "targets", "hashes"}
        and ("desktopColumn" not in spec or spec["desktopColumn"] is True)
    )
    pins, caller, targets = spec["hashes"], spec["caller"], spec["targets"]
    require(
        type(pins) is dict and len(pins) == 6 and "index.html" in pins
        and all(type(k) is str and len(k) <= 240 and
                re.fullmatch(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*", k)
                and type(v) is str and re.fullmatch("[a-f0-9]{64}", v)
                for k, v in pins.items())
        and type(caller) is str and caller.endswith(".js") and caller in pins
        and type(targets) is list and len(targets) == 3
        and all(type(v) is str and v in pins and v.endswith(ext)
                for v, ext in zip(targets, (".js", ".js", ".css"), strict=True))
        and len(set(targets + [caller])) == 4
        and sum(k.endswith(".css") for k in pins) == 2
        and len({k.lower() for k in pins}) == 6
    )


class _Refs(HTMLParser):
    """Verify the roles of all four references independently of the HTML relocator."""

    def __init__(self, files, spec, prefix):
        super().__init__(convert_charrefs=False)
        self.inline = self.icons = 0
        self.classic = False
        self.expected = {prefix + spec["caller"]: "module",
                         prefix + spec["targets"][1]: "modulepreload"}
        self.expected.update({prefix + k: "stylesheet" for k in files if k.endswith(".css")})

    def handle_data(self, data):
        if self.classic:
            require(not re.search(r"\bimport\b", data), "PRELOAD_HTML")

    def handle_endtag(self, tag):
        if tag == "script":
            self.classic = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        require(not ({"integrity", "srcset"} & fields.keys()) and
                tag not in {"base", "template", "iframe", "noscript", "object"}, "PRELOAD_HTML")
        if tag not in ("script", "link"):
            return
        require(len(fields) == len(attrs), "PRELOAD_HTML")
        path = fields.get("src" if tag == "script" else "href")
        role = fields.get("type" if tag == "script" else "rel")
        if tag == "script" and "src" not in fields:
            self.inline += 1
            self.classic = True
            require(self.inline == 1 and role in (None, "", "text/javascript",
                                                  "application/javascript"), "PRELOAD_HTML")
            return
        if tag == "link" and role == "icon" and (path or "").startswith("data:image/"):
            self.icons += 1
            require(self.icons == 1, "PRELOAD_HTML")
            return
        require(role in (("module",) if tag == "script" else ("modulepreload", "stylesheet"))
                and self.expected.pop(path, None) == role, "PRELOAD_HTML")


def _offset(original, spec):
    owner, caller = spec["targets"][1], spec["caller"]
    panel = spec["targets"][0]
    require(sum(len(original[n]) for n in (owner, caller, panel)) <= 8_000_000, "PRELOAD_LIMIT")
    data = dict(owner=owner, caller=caller, targets=spec["targets"], panel=original[panel].decode(),
                source=original[owner].decode(), entry=original[caller].decode())
    raw = json.dumps(data, ensure_ascii=False).encode()
    require(len(raw) <= 8_000_000, "PRELOAD_LIMIT")
    try:
        result = subprocess.run(
            [lab.node(lab.ROOT), "--max-old-space-size=512", "tools/helmet-preload.mjs"],
            input=raw, cwd=lab.ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=30, env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": "/dev/null"},
        )
        require(0 < len(result.stdout) <= 256)
        answer = json.loads(result.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        raise ValueError("PRELOAD_PARSER") from None
    require(type(answer) is dict, "PRELOAD_PARSER")
    if result.returncode:
        code = answer.get("code")
        require(type(code) is str and re.fullmatch("PRELOAD_[A-Z_]{1,30}", code), "PRELOAD_PARSER")
        raise ValueError(code)
    require(set(answer) == {"offset"} and type(answer["offset"]) is int, "PRELOAD_PARSER")
    i = answer["offset"]
    require(0 < i < len(original[owner])-1 and
            original[owner][i-1:i+2] in (b"'/'", b'"/"'), "PRELOAD_OFFSET")
    return i


def _column_sheet(spec):
    sheets = [key for key in spec["hashes"] if key.endswith(".css") and key not in spec["targets"]]
    require(len(sheets) == 1)
    return sheets[0]


def relocate(original, spec, adapted):
    """Use only supplied bytes. A byte offset returned by the analyzer is never source text."""
    require({k: hashlib.sha256(v).hexdigest() for k, v in original.items()} == spec["hashes"],
            "PRELOAD_CHANGED")
    before = original["index.html"]
    for data, prefix in ((before, "/"), (adapted, "./")):
        refs = _Refs(original, spec, prefix)
        refs.feed(data.decode())
        refs.close()
        require(not refs.expected, "PRELOAD_HTML")
    positions = []
    for i, value in enumerate(before):
        j = i + len(positions)
        if adapted[j:j+1] != before[i:i+1]:
            require(value == 47 and adapted[j:j+2] == b"./" and len(positions) < 4,
                    "PRELOAD_HTML")
            positions.append(j)
    require(len(positions) == 4 and len(adapted) == len(before)+4, "PRELOAD_HTML")
    offset = _offset(original, spec)
    owner = spec["targets"][1]
    source = original[owner]
    files = {**original, "index.html": adapted, owner: source[:offset] + b"." + source[offset:]}
    if spec.get("desktopColumn") is True:
        key = _column_sheet(spec)
        require(DESKTOP_COLUMN not in original[key], "PRELOAD_CHANGED")
        files[key] += DESKTOP_COLUMN
    return files, dict(html=positions, script=offset)


def reverse(files, spec, proof):
    """Recover exactly six input files without depending on a mutable input folder."""
    require(type(proof) is dict and set(proof) == {"html", "script"}
            and type(proof["html"]) is list and len(proof["html"]) == 4
            and files.keys() == spec["hashes"].keys(), "PRELOAD_PROOF")
    original = files.copy()
    if spec.get("desktopColumn") is True:
        key = _column_sheet(spec)
        require(files[key].endswith(DESKTOP_COLUMN), "PRELOAD_PROOF")
        original[key] = files[key][:-len(DESKTOP_COLUMN)]
    for key, offsets in (("index.html", proof["html"]), (spec["targets"][1], [proof["script"]])):
        data = files[key]
        require(all(type(i) is int and 0 < i < len(data)-1 for i in offsets)
                and sorted(set(offsets)) == offsets, "PRELOAD_PROOF")
        for i in reversed(offsets):
            require(data[i:i+2] == b"./", "PRELOAD_PROOF")
            data = data[:i] + data[i+1:]
        original[key] = data
    require({k: hashlib.sha256(v).hexdigest() for k, v in original.items()} == spec["hashes"],
            "PRELOAD_PROOF")
    return original
