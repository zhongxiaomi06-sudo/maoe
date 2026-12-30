"""Private folio observation for one held control with four local images."""
import argparse
import base64
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_collection as c  # noqa: E402
import helmet_hold_bridge as bridge  # noqa: E402
from helmet_hold_clock import HOLD_CLOCK  # noqa: E402
from helmet_hold_images import HOLD_IMAGES  # noqa: E402
from helmet_hold_input import HOLD_INPUT  # noqa: E402

check = h.check
COUNTS = tuple(h.sha(f"{n} / 4".encode()) for n in range(1, 5))
LINK = """
import {link} from './tools/helmet-heating.mjs';
import {readFileSync} from 'node:fs';
try {
  process.stdout.write(JSON.stringify(link(JSON.parse(readFileSync(0,'utf8')))));
} catch(e) {
  const code=/^(?:GESTURE|PRESS)_[A-Z_]{1,38}$/.test(e.message)?e.message:'PRESS_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""


def material(req):
    """Require the same order for the projected list, verified rows and file bytes."""
    rows, images = req["assets"], req["images"]
    check(type(rows) is list and type(images) is list and len(rows) == len(images) == 9,
          "PRESS_ART")
    files = {}
    for i, (row, encoded) in enumerate(zip(rows, images)):
        check(type(row) is dict and set(row) == {
            "key", "sha256", "origin", "bytes", "width", "height"
        } and type(row["key"]) is str and re.fullmatch(
            r"[a-zA-Z0-9_-]{1,64}\.(?:png|webp)", row["key"]
        ) and row["key"].endswith(".webp" if i in (0, 8) else ".png")
            and type(row["bytes"]) is int and 32 <= row["bytes"] <= 5_000_000
            and all(type(row[k]) is int and 1 <= row[k] <= 2048 for k in ("width", "height"))
            and type(encoded) is str, "PRESS_ART")
        h.require_hash(row["origin"])
        blob = base64.b64decode(encoded, validate=True)
        check(len(blob) == row["bytes"] and h.sha(blob) == row["sha256"]
              and base64.b64encode(blob).decode() == encoded, "PRESS_BYTES")
        if row["key"].endswith(".png"):
            check(blob.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
                  and blob.endswith(b"IEND\xaeB\x60\x82")
                  and int.from_bytes(blob[16:20], "big") == row["width"]
                  and int.from_bytes(blob[20:24], "big") == row["height"], "PRESS_PNG")
        else:
            check(blob[:4] == b"RIFF" and blob[8:12] == b"WEBP"
                  and int.from_bytes(blob[4:8], "little")+8 == len(blob), "PRESS_WEBP")
        files[row["key"]] = blob
    names = list(files)
    check(len({k.lower() for k in names}) == len({r["origin"] for r in rows})
          == len({r["sha256"] for r in rows}) == 9, "PRESS_DUPLICATE")
    check(req["frames"] == names[2:6], "PRESS_ORDER")
    h.require_hash(req["foreground"])
    h.require_hash(req["fallback"])
    h.require_hash(req["isolation"])
    words = req["words"]
    check(type(words) is list and len(words) == 4 and all(
        type(s) is str and 1 <= len(s) <= n and s.strip()
        and not re.search(r"[<>:/\\@{}\x00-\x1f]|\d{7}", s)
        for s, n in zip(words, [16, 112, 48, 40])), "PRESS_WORDS")
    seen = []

    def visit(item, depth=0):
        check(depth <= 5, "PRESS_FIELDS")
        if type(item) is dict:
            for k, value in item.items():
                check(re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,47}", k) and
                      k not in c.RESERVED, "PRESS_FIELDS")
                visit(value, depth+1)
        elif type(item) is list:
            check(item == req["frames"], "PRESS_LIST")
            seen.extend(item)
        elif type(item) is str:
            if item in names[:7]:
                seen.append(item)
            else:
                check(re.fullmatch(r"[A-Za-z]{4}|[\u4e00-\u9fff] · [\u4e00-\u9fff]{4}"
                                   r"|[\u4e00-\u9fff]{4,5}|[\u4e00-\u9fff]{11}。"
                                   r"|(?=.{16}$)[\u4e00-\u9fff]+。[\u4e00-\u9fff]+。"
                                   r"|rgba\((?:[0-9]{1,3},){3}0?\.[0-9]{1,3}\)", item),
                      "PRESS_VALUE")
        elif type(item) in (int, float):
            check(-10000 <= item <= 10000, "PRESS_VALUE")
        else:
            check(item is None or type(item) is bool, "PRESS_VALUE")

    check(type(req["chapter"]) is dict and len(h.canonical(req["chapter"])) <= 8192,
          "PRESS_FIELDS")
    visit(req["chapter"])
    check(sorted(seen) == sorted(names[:7] + names[2:3]), "PRESS_COUNT")
    return files


def assemble(req):
    files = material(req)
    short = list(files)
    payload = {k: req[k] for k in ("data", "isolation", "foreground", "fallback", "chapter")}
    payload["short"] = short
    node = h.lab.node(h.lab.ROOT)
    check(Path(node).is_absolute(), "RUNTIME")
    result = subprocess.run(
        [node, "--max-old-space-size=512", "--input-type=module", "-e", LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=h.canonical(payload), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=40,
    )
    check(0 < len(result.stdout) <= 1_000_000, "PRESS_LINK")
    linked = json.loads(result.stdout, object_pairs_hook=h.unique)
    check(not result.returncode, linked.get("code", "PRESS_LINK"))
    check(set(linked) == {"text", "ctx", "frameKey", "style", "sound", "fx"}, "PRESS_LINK")
    text = linked.pop("text")
    cfg = dict(linked, words=req["words"], chapter=req["chapter"], images=short,
               size=[[r["width"], r["height"]] for r in req["assets"]])
    files["heating.js"] = "\n".join([
        ';(()=>{"use strict";const cfg='+h.canonical(cfg).decode()+";", c.ROUNDS,
        HOLD_CLOCK, HOLD_IMAGES, HOLD_INPUT, text, bridge.SCRIPT, "})();",
    ]).encode()
    files["index.html"] = (
        c.folio.page().replace(b"<title></title>",
                               ("<title>"+html.escape(req["words"][0])+"</title>").encode())
        .replace(b"</style>", c.bridge.style()+bridge.STYLE.encode()+b"</style>")
        .replace(b"</head>", b'<script defer src="./heating.js"></script></head>')
    )
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)


def route(w, height, kind):
    """A parked, held, or keyboard run. All coordinates are viewport CSS pixels."""
    if kind == "pause":
        plan = route(w, height, "resume")
        first = dict(plan["steps"][2], action="click", holdSecond=True)
        plan["steps"][2:4] = [first]
        return plan

    def wait(selector):
        return dict(action="wait", selector="#"+selector, ms=5000)

    def count(n):
        return dict(action="assert", selector="#count", textSha256=COUNTS[n-1])

    def key(name):
        return dict(action="key", key=name)

    steps = [wait("ready"), count(1)]
    if kind != "start":
        if kind in ("mouse", "resume"):
            scene = height-max(64, min(88, height*.08))
            down = dict(action="down", x=w//2, y=round(height/2+scene*.05))
            steps.append(down)
            if kind == "resume":
                # The driver waits for the second decoded frame immediately
                # before release. Its screenshot must not extend the press.
                steps += [dict(action="up"), wait("frame2"), wait("paused"), count(2), down.copy()]
            else:
                steps.append(wait("frame2"))
            steps += [wait("frame3"), wait("frame4"), dict(action="up")]
        else:
            steps += [key("Tab")]
            for n, code in enumerate(("Space", "Enter", "Space"), 2):
                steps += [key(code), wait("frame"+str(n)), count(n)]
        steps += [wait("finished"), count(4), dict(action="click", selector="#restart"),
                  wait("ready"), count(1),
                  dict(action="assert", selector="#finished", visible=False)]
    return dict(width=w, height=height, subdirectory=True, steps=steps)


def plans(kind):
    check(kind in ("start", "mouse", "resume", "keys", "pause"), "PRESS_ROUTE")
    return [route(w, hgt, kind) for w, hgt in ((1366, 768), (1920, 1080))]


def pause_pointer(plan):
    for expected in plans("pause"):
        if h.canonical(plan) == h.canonical(expected):
            del expected["steps"][2]["holdSecond"]
            return expected
    raise ValueError("PRESS_PLAN")


def handoff(store, key, release, request, guard, pipe):
    check(type(request) is dict, "INPUT")
    req = request.copy()
    op = "confirm" if "confirm" in req else "audit" if "audit" in req else "preview"
    token = None
    if op != "preview":
        token = req.pop(op)
        h.require_hash(token)
    check(set(req) == {"data", "isolation", "chapter", "frames", "foreground", "fallback",
                       "assets", "images", "words", "plans"}, "SCOPE")
    check(any(h.canonical(req["plans"]) == h.canonical(plans(k))
              for k in ("start", "mouse", "resume", "keys", "pause")), "PRESS_PLAN")
    for plan in req["plans"]:
        h.browser.validate_plan(pause_pointer(plan) if plan["steps"][2:3]
                                and plan["steps"][2].get("holdSecond") else plan)
    snapshot = pipe([], False)
    check(snapshot["patches"] == [], "SCOPE")
    if op != "audit":
        c.check_driver()
    files, digest, size = assemble(req)
    return c.observe(store, key, release, guard, pipe, op, token, snapshot, "heating",
                     req, files, digest, size)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(c.LIMIT+1)
        check(len(raw) <= c.LIMIT, "LIMIT")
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
