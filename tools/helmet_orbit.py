"""Bind the next original scene to the same book. No standalone progress shortcut."""

import base64
import html
import json
from pathlib import Path
import re
import subprocess

import helmet_book_bridge as rail
import helmet_collection as c

import helmet_orbit_bridge as bridge
from helmet_orbit_input import ORBIT_INPUT

KEYS = ("c0.webp", "c1.png", "c2.png", "c3.png", "c4.png", "c5.png",
        "a5.png", "c7.png", "c8.png", "a7.png", "a9.webp")
LINK = """
import {link} from './tools/helmet-orbit.mjs';
import {readFileSync} from 'node:fs';
try {
  process.stdout.write(JSON.stringify(link(JSON.parse(readFileSync(0,'utf8')))));
} catch(e) {
  const code=/^ORBIT_[A-Z_]{1,38}$/.test(e.message)?e.message:'ORBIT_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""

h = c.h
check = h.check


def _pictures(first, second, third, base):
    """Reconcile origins and bytes independently. No storage or URL lookups."""
    rows, values = third["assets"], third["images"]
    check(type(rows) is list and type(values) is list and
          len(rows) == len(values) == len(KEYS), "ORBIT_ASSETS")
    old = {}
    for part in (first, second):
        for row in part["assets"]:
            old.setdefault(row["origin"], row["sha256"])
    check(len(old) == len(set(old.values())) == 17, "ORBIT_ORIGINS")
    seen, content, extra = set(), set(), {}
    for index, (row, value) in enumerate(zip(rows, values)):
        check(type(row) is dict and set(row) == {
            "key", "sha256", "origin", "bytes", "width", "height"
        } and type(row["key"]) is str and type(value) is str and
            all(type(row[k]) is int and 1 <= row[k] <= 2048 for k in ("width", "height")) and
            type(row["bytes"]) is int and 32 <= row["bytes"] <= 5_000_000, "ORBIT_ROW")
        key = row["key"]
        check(key == KEYS[index], "ORBIT_NAME")
        h.require_hash(row["origin"])
        h.require_hash(row["sha256"])
        blob = base64.b64decode(value, validate=True)
        check(base64.b64encode(blob).decode() == value and len(blob) == row["bytes"]
              and h.sha(blob) == row["sha256"], "ORBIT_BYTES")
        if key.endswith(".webp"):
            check(blob[:4] == b"RIFF" and blob[8:12] == b"WEBP" and
                  int.from_bytes(blob[4:8], "little")+8 == len(blob), "ORBIT_WEBP")
        else:
            check(blob.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
                  and blob.endswith(b"IEND\xaeB\x60\x82")
                  and int.from_bytes(blob[16:20], "big") == row["width"]
                  and int.from_bytes(blob[20:24], "big") == row["height"], "ORBIT_PNG")
        check(row["origin"] not in seen and row["sha256"] not in content, "ORBIT_DUPLICATE")
        seen.add(row["origin"])
        content.add(row["sha256"])
        if key in base:
            check(old.get(row["origin"]) == row["sha256"] and base[key] == blob, "ORBIT_SHARED")
        else:
            check(row["origin"] not in old and row["sha256"] not in old.values(), "ORBIT_SHARED")
            extra[key] = blob
    return extra

def material(req, base):
    part = req["third"]
    check(type(part) is dict and set(part) == {
        "orbit", "chapter", "fixed", "assets", "images", "words", "proof"
    }, "ORBIT_INPUT")
    for k in ("orbit", "proof"):
        h.require_hash(part[k])
    fixed = part["fixed"]
    check(type(fixed) is list and len(fixed) == 3, "ORBIT_FIXED")
    for pin in fixed:
        h.require_hash(pin)
    check(len(set(fixed)) == 3, "ORBIT_FIXED")
    words = part["words"]
    check(type(words) is list and len(words) == 4 and all(
        type(s) is str and 1 <= len(s) <= n and re.fullmatch(r"[\u4e00-\u9fff，。！？、]+", s)
        for s, n in zip(words, [16, 112, 48, 40])), "ORBIT_WORDS")
    seen, lists = [], []

    def visit(it, depth=0):
        check(depth <= 5, "ORBIT_FIELDS")
        if type(it) is dict:
            for k, v in it.items():
                check(re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,47}", k) and
                      k not in c.RESERVED, "ORBIT_FIELDS")
                visit(v, depth+1)
        elif type(it) is list:
            check(not lists and len(it) == 4 and all(type(v) is dict for v in it), "ORBIT_LIST")
            lists.append(it)
            for v in it:
                visit(v, depth+1)
        elif type(it) is str:
            if it in KEYS[:8]:
                seen.append(it)
            else:
                check(re.fullmatch(r"[A-Za-z]{4}|[\u4e00-\u9fff] · [\u4e00-\u9fff]{4}"
                                   r"|[\u4e00-\u9fff]{4}|[\u4e00-\u9fff]{8}"
                                   r"|[\u4e00-\u9fff]{10}。|[\u4e00-\u9fff]{14}。", it),
                      "ORBIT_VALUE")
        elif type(it) in (int, float):
            check(-10000 <= it <= 10000, "ORBIT_VALUE")
        else:
            check(it is None or type(it) is bool, "ORBIT_VALUE")

    check(type(part["chapter"]) is dict and len(h.canonical(part["chapter"])) <= 8192,
          "ORBIT_FIELDS")
    visit(part["chapter"])
    check(len(lists) == 1 and sorted(seen) == sorted(KEYS[:8]+KEYS[1:2]), "ORBIT_COUNT")
    extra = _pictures(req["first"], req["second"], part, base)
    check(len(extra) == 8, "ORBIT_SHARED")
    return extra


def presentation(req):
    third, previous = req["third"], req["second"]
    payload = dict(data=previous["data"], isolation=previous["isolation"], orbit=third["orbit"])
    selection = dict(scope=payload, proof=third["proof"], chapter=third["chapter"],
                     local=list(KEYS), fixed=third["fixed"])
    engine = h.lab.node(h.lab.ROOT)
    check(Path(engine).is_absolute(), "RUNTIME")
    proc = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-e", LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=h.canonical(selection), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=40)
    check(0 < len(proc.stdout) <= 1_000_000, "ORBIT_LINK")
    linked = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(proc.returncode == 0, linked.get("code", "ORBIT_LINK"))
    source = linked.pop("text")
    cfg = dict(linked, chapter=third["chapter"], words=third["words"], images=list(KEYS),
               size=[[r["width"], r["height"]] for r in third["assets"]])
    return b"\n".join((
        b'function(__folioOwner92){"use strict";const cfg='+h.canonical(cfg)+b";",
        c.ROUNDS.encode(), source.encode(), ORBIT_INPUT.encode(), bridge.SCRIPT.encode(), b"}",
    ))


def assemble(req):
    from helmet_book import _pair

    base, reader, heating, spec = _pair(req)
    extra = material(req, base)
    title = html.escape(req["first"]["words"][0])
    page = rail.page(title, third=True)
    check(page.count(b"</head>") == 1, "ORBIT_TEMPLATE")
    page = page.replace(b"</head>", b"<style>"+bridge.STYLE.encode()+b"</style></head>")
    files = {**base, **extra, "index.html": page,
             "maoe-book.js": rail.script(reader, heating, spec, third=presentation(req))}
    check(len(files) == 28, "ORBIT_FILES")
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)
