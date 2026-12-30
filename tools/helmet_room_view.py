"""Original camera, fixed resource routes, bounded desktop observations."""

import asyncio
import base64
import collections
import json
from pathlib import Path
import re
import subprocess

import engineering_ui as ui
import helmet as h
import helmet_atlas_png as png
import helmet_decoder_ready as decoder
import helmet_room_scope as scope

room = scope.bind.room
render = room.render
check = h.check
VIEWS = ((1366, 768), (1920, 1080))
_BASE = "https://room.invalid/private/"
_PAGE = _BASE + "index.html"
_PIPE = """
import {readFileSync} from 'node:fs'
import {linkRoom} from './tools/helmet-room-link.mjs'
try {
  const {scene,table,origins,digests}=JSON.parse(readFileSync(0,'utf8'))
  const text=linkRoom(scene,table,origins,digests)
  process.stdout.write(JSON.stringify({text}))
}catch(e){
  const code=/^ROOM_LINK_[A-Z_]{1,26}$/.test(e?.message)?e.message:'ROOM_LINK_FAILURE'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def project(source):
    node = h.lab.node(h.lab.ROOT)
    check(Path(node).is_absolute(), "ROOM_RUNTIME")
    proc = subprocess.run(
        [node, "--max-old-space-size=256", "--input-type=module", "-e", _PIPE],
        input=h.canonical(source), cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=75)
    check(0 < len(proc.stdout) <= 160000, "ROOM_PIPE")
    row = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(type(row) is dict, "ROOM_PIPE")
    if proc.returncode:
        code = row.get("code")
        raise ValueError(code if type(code) is str and re.fullmatch(
            "ROOM_LINK_[A-Z_]{1,26}", code) else "ROOM_PIPE")
    check(set(row) == {"text"} and type(row["text"]) is str and row["text"], "ROOM_PIPE")
    return row["text"].encode()


def _script(leaf):
    path = Path(__file__).with_name(leaf)
    check(path.resolve() == path and path.stat().st_nlink == 1, "ROOM_HOST")
    data = path.read_bytes()
    check(0 < len(data) <= 24000, "ROOM_HOST")
    return data


def _entry(platform):
    body = _script("helmet-room-start.js")
    for key, value in [(b"__PLATFORM__", platform),
                       (b"__OBSERVER__", _script("helmet-room-observer.js"))]:
        check(body.count(key) == 1, "ROOM_HOST")
        body = body.replace(key, value)
    return body


def _assets(library, script, linked, media):
    decoder.check_script(script)
    check(set(library) == set(render._FILES) and len(media) == 14, "ROOM_FILES")
    integrity = base64.b64encode(bytes.fromhex(decoder.SCRIPT_SHA256)).decode()
    html = (render._HTML + '<style>*{margin:0}canvas{display:block}</style>'
            f'<script integrity="sha256-{integrity}" src="./decoder.js"></script><canvas></canvas>')
    entries = {_PAGE: ("document", "text/html", html.encode())}
    for k, b in dict(library, **{"decoder.js": script, "scene.js": linked}).items():
        entries[_BASE+k] = ("script", "text/javascript", b)
    paths = []
    for i, binary in enumerate(media):
        ext = "webp" if i < 11 else "png" if i == 11 else "glb"
        path = "r/" + h.sha(binary) + "." + ext
        kind, mime = ("image", "image/"+ext) if i < 12 else ("fetch", "model/gltf-binary")
        entries[_BASE+path] = (kind, mime, binary)
        paths.append("./"+path)
    check(len(entries) == 21, "ROOM_FILES")
    return entries, paths


def assemble(req, anchor):
    h.require_hash(req["scopeProof"])
    check(anchor == req["scopeProof"].encode(), "ROOM_ANCHOR")
    before = scope.verify({k: req[k] for k in scope._FIELDS})
    check(before["scopeProof"] == req["scopeProof"], "ROOM_HISTORY")
    value = req["decoder"]
    check(type(value) is str and len(value) <= 1398104 and value.isascii(), "ROOM_DECODER")
    try:
        blob = base64.b64decode(value, validate=True)
        check(base64.b64encode(blob).decode() == value, "ROOM_DECODER")
        script = decoder.unpack(blob)
    except ValueError:
        raise ValueError("ROOM_DECODER") from None
    library, token = room.library.read_library()
    platform = _script("helmet-room-platform.js")
    check(token == before["libraryProof"] and h.sha(platform) == before["platform"], "ROOM_CHANGED")
    images, actors = req["images"], req["actors"]
    source = dict(scene=req["scene"], table=req["table"],
                  origins=images["origins"] + req["modelOrigins"],
                  digests=images["sha256"] + actors["sha256"])
    linked = project(source)
    media = room.check_images(images) + [base64.b64decode(v, validate=True) for v in actors["models"]]
    check(list(map(h.sha, media)) == source["digests"], "ROOM_CHANGED")
    return (*_assets(library, script, linked, media), _entry(platform))


def fingerprints(entries, paths, program):
    # Order and types are fixed by the host. Keep paths and asset identities private.
    rows = [[key[len(_BASE):], kind, mime, h.sha(b)] for key, (kind, mime, b) in entries.items()]
    return dict(module=h.sha(entries[_BASE+"scene.js"][2]), observer=h.sha(program),
                resources=h.sha(h.canonical([rows, paths])), decoder=decoder.SCRIPT_SHA256)


def frame(data, size):
    check(type(data) is bytes and 50 < len(data) <= 9_000_000 and data[25] in (2, 6),
          "ROOM_PNG")
    check(png._dimensions(data, data[25] == 2, size[0]*size[1]) == list(size), "ROOM_PNG")
    return h.sha(data)


_STATS = set(("first settledAt modelLoads modelUnique modelLoaded modelErrors textureLoads "
              "textureUnique textureLoaded textureErrors renders triangles pixels colors "
              "sampledAt modelsInScene modelsDrawn loadedMask drawnMask requests images").split())
_ALPHA = {"alphaLoads", "alphaMaterials", "alphaDraws"}


def validate(s, size, *, legacy=False):
    expected = _STATS if legacy else _STATS | _ALPHA
    check(type(s) is dict and set(s) == expected and all(
        type(v) is int and 0 <= v <= 100_000_000 for v in s.values()), "ROOM_STATS")
    check(s["modelLoads"] == s["modelUnique"] == s["modelLoaded"] == 2
          and s["loadedMask"] == 3 and s["modelErrors"] == 0, "ROOM_ACTORS")
    check(1 <= s["textureUnique"] <= 12 and
          s["textureUnique"] <= s["textureLoads"] == s["textureLoaded"] <= 64 and
          s["textureErrors"] == 0 and s["textureUnique"] == s["images"] and
          9+s["images"] <= s["requests"] <= 9+s["textureLoads"], "ROOM_IMAGES")
    check(0 < s["first"] <= s["settledAt"] < s["sampledAt"] <= s["renders"]
          and s["settledAt"]+2 <= s["renders"] and s["triangles"] > 0
          and 0 < s["pixels"] <= size[0]*size[1] and 1 < s["colors"] <= 4096,
          "ROOM_DRAW")
    if not legacy:
        check((s["alphaLoads"] == s["alphaMaterials"] == s["alphaDraws"] == 0) or
              (1 <= s["alphaLoads"] <= s["textureLoaded"] and s["alphaMaterials"] == 1 and
               1 <= s["alphaDraws"] <= s["renders"]), "ROOM_ALPHA")
    check(s["drawnMask"] <= 3 and s["modelsDrawn"] == s["drawnMask"].bit_count()
          and s["modelsDrawn"] <= s["modelsInScene"] <= 2, "ROOM_ACTORS")


def _policy(html):
    headers = ui.headers(html)
    key = "Content-Security-Policy"
    headers[key] = headers[key].replace(
        "connect-src 'self';", "connect-src 'self' blob:; img-src 'self';").replace(
        "script-src 'self' ", "script-src 'self' 'wasm-unsafe-eval' ")
    return headers


async def _view(browser, entries, paths, program, size, *, interact=None):
    width, height = size
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False, device_scale_factor=1,
                                    viewport=dict(width=width, height=height))
    seen, done, bad = [], [], []
    headers = _policy(entries[_PAGE][2].decode())
    stage = "ROOM_OPEN"

    async def route(task):
        req = task.request
        if (req.url not in entries or req.method != "GET" or len(seen) >= 73 or
                req.frame != page.main_frame or req.redirected_from is not None or
                req.resource_type != entries[req.url][0] or
                req.is_navigation_request() != (req.url == _PAGE) or
                (req.url in seen and req.resource_type != "image")):
            bad.append("ROOM_ROUTE")
            await task.abort()
            return
        seen.append(req.url)
        _, mime, body = entries[req.url]
        await task.fulfill(content_type=mime, body=body, headers=headers)

    async def socket(ws):
        bad.append("ROOM_SOCKET")
        await ws.close()

    try:
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        await ctx.add_init_script(script=ui.GUARD)
        page = await ctx.new_page()
        for kind in ("page", "serviceworker", "requestfailed"):
            ctx.on(kind, lambda *_: bad.append("ROOM_CONTEXT"))
        for kind in ("frameattached", "pageerror", "popup", "crash", "dialog", "download", "worker"):
            page.on(kind, lambda *_: bad.append("ROOM_PAGE"))
        page.on("console", lambda m: bad.append("ROOM_CONSOLE") if m.type == "error" else None)
        ctx.on("requestfinished", lambda q: done.append(q.url))
        await page.goto(_PAGE, wait_until="load", timeout=20000)
        stage = "ROOM_START"
        handle = await page.evaluate_handle(program.decode(), dict(
            models=paths[12:], textures=paths[:12], width=width, height=height))
        payload = await handle.evaluate("s=>s.failure||s.observed")
        if type(payload) is str:
            raise ValueError("ROOM_"+payload if payload in (
                "MODULE", "DECODER", "FACTORY", "LOAD", "DRAW") else
                payload if re.fullmatch("ROOM_OBSERVER_[A-Z_]{1,16}", payload) else "ROOM_START")
        try:
            stage = "ROOM_CAPTURE"
            picture = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
            frame(picture, size)
            if interact is not None:
                stage = "ROOM_CONTROL_DRIVER"
                picture = await interact(page, handle, picture)
        finally:
            closed = await handle.evaluate("s=>s.finish()")
        check(closed is True, "ROOM_RELEASE")
        check(page.url == _PAGE and len(page.frames) == len(ctx.pages) == 1 and
              not page.workers and not ctx.service_workers, "ROOM_CONTEXT")
    except Exception as e:
        if isinstance(e, ValueError):
            raise
        raise ValueError(bad[0] if bad else stage) from None
    finally:
        await ctx.close()
    check(not bad, bad[0] if bad else "ROOM_ROUTE")
    fixed = {url for url, row in entries.items() if row[0] != "image"}
    check(fixed <= set(seen) and collections.Counter(seen) == collections.Counter(done),
          "ROOM_REQUESTS")
    sample = dict(payload, requests=len(seen), images=len(set(seen)-fixed))
    validate(sample, size)
    return sample, picture


async def run(entries, paths, program):
    out = []
    async with render.desktop._browser() as browser:
        for size in VIEWS:
            try:
                out.append(await asyncio.wait_for(_view(browser, entries, paths, program, size), 140))
            except Exception as exc:
                code = h.reason(exc)
                if isinstance(exc, TimeoutError):
                    code = "ROOM_TIMEOUT"
                out.append((code if code.startswith("ROOM_") else "ROOM_BROWSER", None))
    return out
