"""Assemble a four-chapter book from verified source, retaining the previous three mounts."""

import html
import json
from pathlib import Path
import subprocess

import helmet_book_bridge as rail
import helmet_collection as c
import helmet_finale_bridge as bridge
import helmet_orbit as orbit
from helmet_finale_material import KEYS, material

h = c.h
check = h.check
LINK = """
import {link} from './tools/helmet-finale-link.mjs';
import {readFileSync} from 'node:fs';
try {
  process.stdout.write(JSON.stringify(link(JSON.parse(readFileSync(0,'utf8')))));
} catch(e) {
  const code=/^FINALE_[A-Z_]{1,38}$/.test(e.message)?e.message:'FINALE_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""


def mount(cfg, source):
    pointer = Path(__file__).with_name("helmet-pointer-session.mjs").read_bytes()
    check(pointer.count(b"export function pointerSession") == 1, "FOLIO_SESSION")
    pointer = pointer.replace(b"export function pointerSession", b"function pointerSession")
    return b"\n".join((
        b'function(__folioOwner92){"use strict";const cfg='+h.canonical(cfg)+b";",
        pointer, c.ROUNDS.encode(), source.encode(), bridge.SCRIPT.encode(), b"}",
    ))


def presentation(req):
    second, third, fourth = (req[k] for k in ("second", "third", "fourth"))
    previous = dict(data=second["data"], isolation=second["isolation"], orbit=third["orbit"])
    scope = dict(scope=previous, proof=third["proof"], finale=fourth["finale"],
                 notice=fourth["notice"], phrase=fourth["phrase"])
    selection = dict(scope=scope, proof=fourth["proof"], chapter=fourth["chapter"],
                     local=list(KEYS))
    engine = h.lab.node(h.lab.ROOT)
    check(Path(engine).is_absolute(), "RUNTIME")
    proc = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-e", LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=h.canonical(selection), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=40)
    check(0 < len(proc.stdout) <= 1_000_000, "FINALE_LINK")
    linked = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(proc.returncode == 0, linked.get("code", "FINALE_LINK"))
    check(set(linked) == {"text", "ctx", "style", "sound", "fx", "hint"}, "FINALE_LINK")
    source = linked.pop("text")
    cfg = dict(linked, chapter=fourth["chapter"], words=fourth["words"], images=list(KEYS),
               size=[[r["width"], r["height"]] for r in fourth["assets"]])
    return mount(cfg, source)


def page(title):
    sheet = rail.page(title, third=True, fourth=True)
    check(sheet.count(b"</head>") == 1, "FINALE_TEMPLATE")
    styles = (orbit.bridge.STYLE + bridge.STYLE).encode()
    return sheet.replace(b"</head>", b"<style>"+styles+b"</style></head>")


def assemble(req):
    from helmet_book import _pair

    base, reader, heating, spec = _pair(req)
    pictures = {**base, **orbit.material(req, base)}
    extra = material(req, pictures)
    title = html.escape(req["first"]["words"][0])
    script = rail.script(reader, heating, spec, third=orbit.presentation(req),
                         fourth=presentation(req))
    files = {**pictures, **extra, "index.html": page(title), "maoe-book.js": script}
    check(len(files) == 34, "FINALE_FILES")
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)
