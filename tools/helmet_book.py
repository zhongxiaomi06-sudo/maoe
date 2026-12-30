"""One private folio, two independently verified scenes and a bound progress module."""

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_collection as c  # noqa: E402
import helmet_heating as heat  # noqa: E402
import helmet_book_plan as route  # noqa: E402
import helmet_book_bridge as book  # noqa: E402

h = c.h
check = h.check
FIRST = set("ctx style foreground assets images chapter words".split())
SECOND = set("data isolation chapter frames foreground fallback assets images words".split())
LIMIT = 16 * 1024 * 1024


def compile_progress(spec):
    check(type(spec) is dict and set(spec) == {
        "source", "sha256", "entry", "fields", "advanced", "unchanged"
    }, "BOOK_CORE")
    src = spec["source"]
    check(type(src) is str and 0 < len(src.encode()) <= 32768
          and h.sha(src.encode()) == spec["sha256"], "BOOK_PIN")
    fields = spec["fields"]
    check(type(fields) is list and len(fields) == 5 and all(
        type(k) is str and re.fullmatch(r"[a-zA-Z_$][a-zA-Z0-9_$]{0,63}", k)
        and k not in c.RESERVED | {"__esModule", "default"}
        for k in [*fields, spec["entry"], spec["advanced"], spec["unchanged"]])
        and len(set(fields)) == 5 and spec["advanced"] != spec["unchanged"], "BOOK_BINDING")

    def run(tool, payload):
        node = h.lab.node(h.lab.ROOT)
        check(Path(node).is_absolute(), "RUNTIME")
        result = subprocess.run(
            [node, "--max-old-space-size=384", "tools/"+tool], cwd=h.lab.ROOT,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            input=h.canonical(payload), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
        )
        check(0 < len(result.stdout) <= 262144, "BOOK_COMPILE")
        out = json.loads(result.stdout, object_pairs_hook=h.unique)
        code = out.get("code", "")
        check(result.returncode == 0, code if re.fullmatch("BOOK_[A-Z_]{1,40}", code)
              else "BOOK_COMPILE")
        return out

    pins = {k: spec[k] for k in ("source", "entry", "sha256")}
    check(run("helmet-book-core.mjs", pins) == {"ok": True}, "BOOK_CORE")
    result = run("helmet-modules.mjs", dict(
        files={"progress.ts": src}, entry="progress.ts", aliases={}
    ))
    check(set(result) == {"script"} and type(result["script"]) is str
          and result["script"], "BOOK_COMPILE")
    return result["script"].encode()


def join_art(first, second):
    """Address both scenes by source identity, never by corresponding row numbers."""
    original = c.material(first)
    other = heat.material(second)
    by_origin = {r["origin"]: r for r in first["assets"]}
    by_digest = {r["sha256"]: r["origin"] for r in first["assets"]}
    shared, names = {}, {}
    for i, row in enumerate(second["assets"]):
        prev = by_origin.get(row["origin"])
        old = row["key"]
        if prev is None:
            check(row["sha256"] not in by_digest, "BOOK_IDENTITY")
            names[old] = "b"+str(i)+Path(old).suffix
        else:
            check(row["sha256"] == prev["sha256"] and other[old] == original[prev["key"]],
                  "BOOK_IDENTITY")
            names[old] = shared[i] = prev["key"]
    check(set(shared) == {1, 8} and shared[8] == "a9.webp"
          and shared[1] in list(original)[:6] and shared[1].endswith(".png"), "BOOK_SHARED")

    # Only the second projection changes. Re-validate using its original linker,
    # so even the inactive fixed branch uses the checked local file.
    def rename(item, mapping):
        if type(item) is dict:
            return {k: rename(v, mapping) for k, v in item.items()}
        if type(item) is list:
            return [rename(v, mapping) for v in item]
        return mapping.get(item, item) if type(item) is str else item

    inverse = {v: k for k, v in names.items()}
    check(len(inverse) == 9, "BOOK_ALIAS")
    projected = dict(second, assets=[dict(r, key=names[r["key"]]) for r in second["assets"]],
                     chapter=rename(second["chapter"], names), frames=rename(second["frames"], names))
    rekeyed = heat.material(projected)
    check({inverse[k]: v for k, v in rekeyed.items()} == other and all(
        h.canonical(rename(projected[k], inverse)) == h.canonical(second[k])
        for k in ("chapter", "frames")), "BOOK_RESTORE")
    return projected


def _pair(req):
    """Check both history chains before installing any additional leaf."""
    first, second = req["first"], req["second"]
    check(type(first) is dict and set(first) == FIRST
          and type(second) is dict and set(second) == SECOND
          and type(second["data"]) is dict and set(second["data"]) ==
          {"original", "proofs", "hold", "history", "sources"}, "BOOK_INPUT")
    source = second["data"]
    first = dict(first, input=source["original"], proofs=source["proofs"])
    projected = join_art(first, second)
    core = compile_progress(req["progress"])
    a, _, _ = c.assemble(first)
    b, _, _ = heat.assemble(projected)
    reader = a.pop("reader.js")
    heating = b.pop("heating.js")
    del a["index.html"], b["index.html"]
    check(len(a.keys() & b.keys()) == 2 and all(a[k] == b[k] for k in a.keys() & b.keys()),
          "BOOK_OVERLAP")
    spec = {k: v for k, v in req["progress"].items() if k != "source"}
    spec["storage"] = "maoe.folio.1."+h.sha(h.canonical([
        first["assets"][0]["origin"], second["assets"][0]["origin"], spec["sha256"]
    ]))
    return {**a, **b, "maoe-progress.js": core}, reader, heating, h.canonical(spec)


def assemble(req):
    base, reader, heating, spec = _pair(req)
    title = html.escape(req["first"]["words"][0])
    files = {**base, "maoe-book.js": book.script(reader, heating, spec),
             "index.html": book.page(title)}
    check(len(files) == 20, "BOOK_FILES")
    blob = h.archive.package(files)
    check(h.archive.verify_package(blob) == files, "CHANGED")
    return files, h.sha(blob), len(blob)


def handoff(store, key, release, incoming, guard, pipe):
    check(type(incoming) is dict, "INPUT")
    req = incoming.copy()
    op = "confirm" if "confirm" in req else "audit" if "audit" in req else "preview"
    token = None
    if op != "preview":
        token = req.pop(op)
        h.require_hash(token)
    three = "third" in req
    four = "fourth" in req
    expected = {"first", "second", "progress", "plans"}
    if four:
        check(set(req) == expected | {"third", "fourth"}, "SCOPE")
        import helmet_finale
        import helmet_finale_plan

        helmet_finale_plan.validate(req["plans"])
        builder = helmet_finale.assemble
    elif three:
        check(set(req) == expected | {"third"}, "SCOPE")
        import helmet_orbit
        import helmet_orbit_plan

        helmet_orbit_plan.validate(req["plans"])
        builder = helmet_orbit.assemble
    else:
        check(set(req) == expected, "SCOPE")
        route.validate(req["plans"])
        builder = assemble
    snapshot = pipe([], False)
    check(snapshot["patches"] == [], "SCOPE")
    if op != "audit":
        c.check_driver()
    files, digest, size = builder(req)
    return c.observe(store, key, release, guard, pipe, op, token, snapshot, "book",
                     req, files, digest, size)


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
