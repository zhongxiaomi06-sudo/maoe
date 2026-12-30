"""Private two-view collection observation. The original launcher never enters the page."""

import argparse
import base64
import gc
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_folio as folio  # noqa: E402
import helmet_folio_bridge as bridge  # noqa: E402
from helmet_frame_store import FrameStore  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402

check = h.check
LIMIT = 10 * 1024 * 1024
LINK = """
import {link} from './tools/helmet-folio.mjs';
import {readFileSync} from 'node:fs';
try {
  process.stdout.write(JSON.stringify(link(JSON.parse(readFileSync(0,'utf8')))));
} catch(e) {
  const code=/^(?:GESTURE|FOLIO)_[A-Z_]{1,38}$/.test(e.message)?e.message:'FOLIO_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""
RESERVED = {"__proto__", "constructor", "prototype", "then", "toString", "valueOf"}
COUNTS = tuple(h.sha(f"{n} / 3".encode()) for n in range(4))


def material(req):
    rows, values = req["assets"], req["images"]
    check(type(rows) is list and type(values) is list and len(rows) == len(values) == 10,
          "FOLIO_ASSETS")
    files = {}
    for i, (row, encoded) in enumerate(zip(rows, values)):
        check(type(row) is dict and set(row) == {"key", "sha256", "origin", "bytes"}
              and type(row["key"]) is str
              and re.fullmatch(f"a{i}[.](png|webp)", row["key"])
              and type(row["bytes"]) is int and 32 <= row["bytes"] <= 5_000_000
              and type(encoded) is str, "FOLIO_ASSETS")
        h.require_hash(row["origin"])
        data = base64.b64decode(encoded, validate=True)
        check(row["bytes"] == len(data) and h.sha(data) == row["sha256"]
              and base64.b64encode(data).decode() == encoded, "FOLIO_ART")
        if row["key"].endswith(".png"):
            check(data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
                  and data.endswith(b"IEND\xaeB\x60\x82"), "FOLIO_PNG")
        else:
            check(data[:4] == b"RIFF" and data[8:12] == b"WEBP"
                  and int.from_bytes(data[4:8], "little") + 8 == len(data), "FOLIO_WEBP")
        files[row["key"]] = data
    keys = list(files)
    check(len({r["sha256"] for r in rows}) == len({r["origin"] for r in rows}) == 10
          and keys[-1].endswith(".webp")
          and sum(k.endswith(".png") for k in keys[:6]) == 5
          and all(k.endswith(".png") for k in keys[6:9]), "FOLIO_ASSETS")
    seen, captions = [], []

    def tree(item, depth=0):
        check(depth <= 7, "FOLIO_DEPTH")
        if type(item) is dict:
            check(len(item) <= 40, "FOLIO_FIELDS")
            for field, child in item.items():
                check(re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,47}", field)
                      and field not in RESERVED, "FOLIO_FIELDS")
                tree(child, depth+1)
        elif type(item) is list:
            check(len(item) <= 24, "FOLIO_FIELDS")
            for child in item:
                tree(child, depth+1)
        elif type(item) is str:
            if item in keys[:6]:
                seen.append(item)
            elif re.fullmatch(r"[\u4e00-\u9fff] · [\u4e00-\u9fff]{4}", item):
                captions.append("section")
            elif re.fullmatch(r"[\u4e00-\u9fff]{9}。", item):
                captions.append("line")
            else:
                check(re.fullmatch(r"[\w -]{1,64}(?:\.[a-zA-Z0-9_-]{1,32}){0,4}", item)
                      and not re.search(r"\.(png|webp|jpe?g|gif|svg)$", item, re.I),
                      "FOLIO_VALUE")
        elif type(item) in (float, int):
            check(-10000 <= item <= 10000, "FOLIO_VALUE")
        else:
            check(item is None or type(item) is bool, "FOLIO_VALUE")

    check(type(req["chapter"]) is dict and len(h.canonical(req["chapter"])) <= 8192,
          "FOLIO_CHAPTER")
    tree(req["chapter"])
    check(captions.count("section") <= 1 and captions.count("line") <= 2, "FOLIO_CAPTION")
    check(len(seen) == 7 and set(seen) == set(keys[:6]), "FOLIO_REFERENCES")
    words = req["words"]
    check(type(words) is list and len(words) == 4 and all(
        type(s) is str and 1 <= len(s) <= n and s.strip()
        and not re.search(r"[<>:/\\@{}\x00-\x1f]|\d{7}", s)
        for s, n in zip(words, [16, 112, 48, 40])), "FOLIO_WORDS")
    return files


def sources(req):
    only = {k: req[k] for k in ("input", "proofs", "foreground", "ctx", "style", "chapter")}
    only["short"] = [r["key"] for r in req["assets"][:6]]
    node = h.lab.node(h.lab.ROOT)
    check(Path(node).is_absolute(), "RUNTIME")
    p = subprocess.run(
        [node, "--max-old-space-size=512", "--input-type=module", "-e", LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=h.canonical(only), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=40,
    )
    check(0 < len(p.stdout) <= 1_000_000, "FOLIO_LINK")
    out = json.loads(p.stdout, object_pairs_hook=h.unique)
    check(p.returncode == 0, out.get("code", "FOLIO_LINK"))
    check(set(out) == {"text", "ctx", "style", "sound", "fx", "foreground", "lockValue",
                       "requireArrival"} and type(out["requireArrival"]) is bool
          and type(out["lockValue"]) is str and 1 <= len(out["lockValue"]) <= 32,
          "FOLIO_LINK")
    return out


def assemble(req):
    files = material(req)
    linked = sources(req)
    front = linked.pop("foreground")
    text = linked.pop("text").encode()
    # The three verified call sites map in drawing order, without exposing
    # source names in the assembled page, filenames or private receipt.
    keys = list(files)
    names = keys[:6] + front + keys[9:]
    check(len(set(names)) == 10 and all(h.sha(v.encode()) == d
          for v, d in zip(front, req["foreground"])), "FOLIO_FOREGROUND")
    cfg = dict(linked, words=req["words"], chapter=req["chapter"], images=list(zip(keys, keys)))
    pointer = (Path(__file__).parent / "helmet-pointer-session.mjs").read_bytes()
    check(pointer.count(b"export function pointerSession") == 1, "FOLIO_SESSION")
    pointer = pointer.replace(b"export function pointerSession", b"function pointerSession")
    files["reader.js"] = b"\n".join((
        b';(()=>{"use strict";const cfg='+h.canonical(cfg)+b";", pointer,
        ROUNDS.encode(), text, bridge.script(), b"})();",
    ))
    files["index.html"] = (
        folio.page().replace(b"<title></title>",
                             ("<title>"+html.escape(req["words"][0])+"</title>").encode())
        .replace(b"</style>", bridge.style()+b"</style>")
        .replace(b"</head>", b'<script defer src="./reader.js"></script></head>')
    )
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)


def validate_plans(plans, words=None):
    check(type(plans) is list and len(plans) == 2, "FOLIO_PLAN")
    prompts = ()
    if words is not None:
        check(type(words) is list and len(words) == 4 and type(words[2]) is str, "FOLIO_WORDS")
        prompts = tuple(h.sha(line.encode()) for line in (words[2], *bridge.PROMPTS))
    for plan, (w, ht) in zip(plans, ((1366, 768), (1920, 1080))):
        h.browser.validate_plan(plan)
        steps = plan["steps"]
        check(set(plan) == {"width", "height", "subdirectory", "steps"}
              and (plan["width"], plan["height"]) == (w, ht) and plan["subdirectory"] is True
              and 2 <= len(steps) <= 32 and steps[0]["action"] == "wait"
              and steps[0]["selector"] == "#ready" and steps[1]["action"] == "assert"
              and steps[1].get("textSha256") == COUNTS[0], "FOLIO_PLAN")
        height = ht-max(64, min(.08*ht, 88))
        # A cancellation probe must repeat the same gesture successfully.
        # First verify zero again after the physical release. No arbitrary keys.
        split = [j for j, item in enumerate(steps)
                 if item["action"] in {"down", "move", "key", "up"}]
        if split:
            j = split[0]
            check(split == list(range(j, j+4)) and j in (2, 3) and j+7 < len(steps)
                  and (j == 2 or steps[2].get("selector") == "#instruction"), "FOLIO_CANCEL")
            down, move, esc, up, zero, hint, drag, one = steps[j:j+8]
            check(drag["action"] == "drag"
                  and down == dict(action="down", x=drag["x"], y=drag["y"])
                  and move == dict(action="move", x=drag["toX"], y=drag["toY"])
                  and (down["x"], down["y"]) != (move["x"], move["y"])
                  and esc == dict(action="key", key="Escape") and up == dict(action="up")
                  and zero == dict(action="assert", selector="#count", textSha256=COUNTS[0])
                  and hint.get("selector") == "#instruction"
                  and one.get("selector") == "#count" and one.get("textSha256") == COUNTS[1]
                  and one.get("textTransition") is True, "FOLIO_CANCEL")
        for i, s in enumerate(steps):
            if i in split:
                continue
            action = s["action"]
            target = s.get("selector")
            if action == "drag":
                check(set(s) == {"action", "x", "y", "toX", "toY", "ms"}
                      and all(abs(x-w/2) < height*384/1376 and abs(y-ht/2) < height/2
                              for x, y in ((s["x"], s["y"]), (s["toX"], s["toY"]))),
                      "FOLIO_HIT")
            elif action == "click":
                check(s == dict(action="click", selector="#restart"), "FOLIO_RESTART")
            elif action == "wait":
                check(target in ("#ready", "#finished"), "FOLIO_WAIT")
            elif action == "assert":
                if target == "#instruction":
                    prior = steps[i-1]
                    check(i > 1 and prior.get("selector") == "#count"
                          and prior["action"] == "assert" and prior.get("textSha256") in COUNTS
                          and len(prompts) == 4 and set(s) == {"action", "selector", "textSha256"}
                          and s["textSha256"] == prompts[COUNTS.index(prior["textSha256"])],
                          "FOLIO_PROMPT")
                    continue
                check((target == "#count" and s.get("textSha256") in COUNTS
                       and set(s) <= {"action", "selector", "visible", "textSha256",
                                      "textTransition"})
                      or (target == "#finished" and set(s) <= {"action", "selector", "visible"}),
                      "FOLIO_COUNT")
            else:
                raise ValueError("FOLIO_PLAN")


def frames_count(view, plan, files=None):
    code = view.get("code") if type(view) is dict else None
    frame_error = type(code) is str and code.startswith("ORBIT_FRAME_")
    scoped = code == "ART_TIMEOUT" and "timeoutSource" in view
    if frame_error or scoped:
        try:
            check(files is not None, "CHANGED")
            large, cancel = h.browser._book_scope(plan, files)
            check(large or (scoped and cancel), "CHANGED")
        except (ValueError, h.browser._RefusalError):
            raise ValueError("CHANGED") from None
        if frame_error:
            check(code in {"ORBIT_FRAME_FORMAT", "ORBIT_FRAME_VIEW", "ORBIT_FRAME_SIZE",
                           "ORBIT_FRAME_TOTAL", "ORBIT_FRAME_DISTINCT"}
                  and set(view) == {"ok", "code"} and view["ok"] is False, "CHANGED")
            return 0
        check(view.get("failedPhase") == "CAPTURE"
              and view["timeoutSource"] in ("FRAME", "VIEW"), "CHANGED")
        view = {k: v for k, v in view.items() if k != "timeoutSource"}
    if type(view) is dict and view.get("code") == "ART_TIMEOUT":
        index = view.get("failedStep")
        phase = view.get("failedPhase")
        check(set(view) == {"ok", "code", "failedStep", "failedPhase"} and view["ok"] is False
              and type(index) is int and 0 <= index <= len(plan["steps"]), "CHANGED")
        allowed = {"BEFORE_CAPTURE", "CAPTURE", "AFTER_CAPTURE"}
        if index == 0:
            allowed.update(("START", "CONTEXT", "LOAD", "READY"))
        else:
            kind = plan["steps"][index-1]["action"]
            allowed.add("CLAIM" if kind in ("wait", "assert") else "INPUT")
            # A failed expectation breaks the observation loop early. A timeout
            # during cleanup retains that step number and discards all frames.
            allowed.update(("SETTLE", "TEARDOWN", "BROWSER_CLOSE"))
        check(type(phase) is str and phase in allowed, "CHANGED")
        return 0
    h.check_view(view, plan)
    if view["ok"] is False and "partial" not in view:
        check(set(view) == {"code", "ok"}, "CHANGED")
        return 0
    return h.evidence_length(view, plan)+1


def report(common, views):
    check(type(views) is list and len(views) == 2, "CHANGED")
    complete = all(v["ok"] is True for v in views)
    return dict(common, status="observed" if complete else "blocked", views=views,
                executed=True, accepted=False, submitted=False, modelCalls=0)


def audit(path, manifest, common):
    folder = h.lab.private(path)
    check(h.regular(folder / "manifest.json", 65536) == h.canonical(manifest), "CHANGED")
    raw = h.regular(folder / "report.json", 500000)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(raw).encode(), "CHANGED")
    views = json.loads(raw, object_pairs_hook=h.unique)["views"]
    result = report(common, views)
    check(h.canonical(result) == raw, "CHANGED")
    expected = {"manifest.json", "report.json", "receipt.sha256"}
    for n, (view, plan) in enumerate(zip(views, manifest["plans"])):
        for i in range(frames_count(view, plan, manifest["files"])):
            filename = f"view-{n}-{i:02}.png"
            data = h.regular(folder / filename, 16_000_000)
            check(h.sha(data) == view["sha256"][i] and data.startswith(b"\x89PNG\r\n\x1a\n")
                  and int.from_bytes(data[16:20], "big") == plan["width"]
                  and int.from_bytes(data[20:24], "big") == plan["height"], "CHANGED")
            expected.add(filename)
    check({p.name for p in folder.iterdir()} == expected, "CHANGED")
    return dict(result, verified=True, current=True)


def check_driver():
    """Check the same isolated interpreter as the eventual observation, without launching."""
    try:
        from playwright.async_api import TimeoutError as FrameTimeout
        from playwright.async_api import async_playwright
    except ImportError:
        raise ValueError("DEPENDENCY") from None
    check(callable(async_playwright) and isinstance(FrameTimeout, type)
          and issubclass(FrameTimeout, Exception), "DEPENDENCY")


def handoff(store, key, release, incoming, guard, pipe):
    check(type(incoming) is dict, "INPUT")
    req = dict(incoming)
    check(not ("confirm" in req and "audit" in req), "SCOPE")
    op = "confirm" if "confirm" in req else "audit" if "audit" in req else "preview"
    token = None
    if op != "preview":
        token = req.pop(op)
        h.require_hash(token)
    check(set(req) == {"input", "proofs", "ctx", "style", "foreground", "assets", "images",
                       "chapter", "words", "plans"}, "SCOPE")
    plans = req["plans"]
    validate_plans(plans, req["words"])
    snapshot = pipe([], False)
    check(snapshot["patches"] == [], "SCOPE")
    if op != "audit":
        check_driver()
    files, digest, size = assemble(req)
    return observe(store, key, release, guard, pipe, op, token, snapshot, "collection",
                   req, files, digest, size)


def observe(store, key, release, guard, pipe, op, token, snapshot, scope, req, files, digest, size):
    """Persist only the measurements and pinned file digests of a private observation."""
    check(scope in ("collection", "illustration", "heating", "book")
          and op in ("preview", "confirm", "audit"), "SCOPE")
    plans = req["plans"]
    manifest = dict(schema=1, scope=scope, project=key, release=release,
                    binding=snapshot["binding"], source=h.sha(h.canonical(req)),
                    zip=digest, files=h.fingerprint(files), plans=plans)
    raw = h.canonical(manifest)
    seal = h.sha(raw)
    common = dict(seal=seal, scope=scope, release=release, zip=digest,
                  bytes=size, files=len(files), privateOnly=True, accepted=False,
                  modelCalls=0, submitted=False)
    guard()
    if op == "preview":
        return dict(common, status="preview", executed=False)
    check(seal == token, "CHANGED")
    start = op == "confirm"
    folder = h.lab.private(h.lab.private(store / "helmet", start) / (scope+"s"), start)
    path = folder / seal
    tag = h.observation_key(key, release, digest, plans)
    claim = folder / (tag+".claim")

    def verify():
        check(h.regular(claim, 64) == seal.encode(), "CHANGED")
        check(pipe([], False) == snapshot, "CHANGED")
        result = audit(path, manifest, common)
        guard()
        return dict(result, readOnly=not start)

    if not start:
        return verify()
    check(not os.path.lexists(path) and not os.path.lexists(claim), "ALREADY_STARTED")
    check(pipe([], True) == snapshot and pipe([], False) == snapshot, "CHANGED")
    h.save(claim, seal.encode())
    path.mkdir(mode=0o700)
    identity = path.stat()
    h.save(path / "manifest.json", raw)
    views = []
    with FrameStore(path) as writer:
        for n, plan in enumerate(plans):
            guard()
            check(os.path.samestat(identity, h.lab.private(path).stat())
                  and h.fingerprint(files) == manifest["files"], "CHANGED")
            try:
                view, frames = h.browser.observe_desktop(files, plan, evidence=True, artwork=True)
            except ValueError as exc:
                view, frames = dict(ok=False, code=h.reason(exc)), []
            check(frames_count(view, plan, manifest["files"]) == len(frames)
                  and view.get("sha256", []) == [h.sha(data) for data in frames], "EVIDENCE")
            check(os.path.samestat(identity, h.lab.private(path).stat()), "CHANGED")
            for i in range(len(frames)):
                writer.write(path / f"view-{n}-{i:02}.png", frames[i])
            # FrameStore keeps only verified disk identities. Do not retain
            # the previous view's image bytes while opening the next context.
            del frames
            # Collect cycles left behind by the closed browser context.
            gc.collect()
            views.append(view)
        writer.check_folder()
    guard()
    check(os.path.samestat(identity, h.lab.private(path).stat()), "CHANGED")
    payload = h.canonical(report(common, views))
    h.save(path / "report.json", payload)
    h.save(path / "receipt.sha256", h.sha(payload).encode())
    return verify()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(LIMIT+1)
        check(len(raw) <= LIMIT, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        with h.controller_session(args.project, args.release, folio=True) as (store, guard, pipe):
            result = handoff(store, args.project, args.release, request, guard, pipe)
        print(h.canonical(result).decode())
        return 2 if result["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), accepted=False,
                              submitted=False, modelCalls=0)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
