"""One private start of an already observed, height-bound offline world."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_terrain_probe as probe  # noqa: E402
import helmet_thread as thread  # noqa: E402
import helmet_trial as trial  # noqa: E402
import helmet_world_ready as world  # noqa: E402

check = h.check
_LIMIT = 9_002_048
_BRIDGE = b"globalThis.__maoeTerrainLink(__maoeLinkApi);\n"
_END = b"})();\n"
_PIPE = """
import {readFileSync} from 'node:fs';
import {recoverHeight} from './tools/helmet-height.mjs';
try{
  const out=await recoverHeight(readFileSync(0));
  process.stdout.write(JSON.stringify(out));
}catch{
  process.exitCode=2;
}
"""


def _worker(original, role):
    # The dual proof already aligned the full graph. Recover the same exact
    # member names including the optional *one* common directory on mesh.
    rec = original["history"][role]
    root = original[role]
    prefix = "" if rec["entry"] == root else root.partition("/")[0] + "/"
    check((role == "mesh" or not prefix) and prefix + rec["entry"] == root, "TERRAIN_PATH")
    files = {name: original["files"][prefix+name] for name in rec["sha256"]}
    check(len(files) == (3 if role == "mesh" else 6) and
          h.fingerprint({k: v.encode() for k, v in files.items()}) == rec["sha256"], "TERRAIN_FILES")
    spec = dict(entry=rec["entry"], sha256=rec["sha256"], expected=rec["digest"])
    if role == "detail":
        spec["library"] = True
        files = (files, original["library"])
    script = thread.compile_worker(spec, files, pipe=True)
    check(len(script) == rec["bytes"] and h.sha(script) == rec["digest"], "TERRAIN_WORKER")
    return script


def assemble(height, proof):
    """Compile originals in the controller only. Nothing executable goes into a receipt."""
    h.require_hash(proof)
    raw = h.canonical(height)
    check(len(raw) <= 9_001_024, "LIMIT")
    engine = h.lab.node(h.lab.ROOT)
    check(Path(engine).is_absolute(), "RUNTIME")
    proc = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-e", _PIPE],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=230)
    check(proc.returncode == 0 and 0 < len(proc.stdout) <= 32_000_000, "TERRAIN_HEIGHT")
    data = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(type(data) is dict and set(data) == {"script", "roles", "numbers", "receipt"},
          "TERRAIN_PIPE")
    rec, host = data["receipt"], height["host"]
    check(rec["proof"] == proof and rec["status"] == "observed" and
          rec["factoryCalled"] is rec["accepted"] is False and rec["workers"] == 0,
          "TERRAIN_PROOF")
    check(re.fullmatch("[0-9a-f]{80}", data["numbers"]), "TERRAIN_POSITION")
    block = bytes.fromhex(data["numbers"])
    x, z, y, offset, vertical = struct.unpack(">5d", block)
    check(h.sha(block) == rec["observation"]["coordinates"] and y+offset == vertical,
          "TERRAIN_POSITION")
    body = data["script"].encode()
    roles = data["roles"]
    world.probe._check(body, host["hostSha256"], roles)
    check(len(body) == host["bytes"] and body.endswith(_END) and
          b"__maoeTerrainLink" not in body, "TERRAIN_LINK")
    linked = body[:-len(_END)] + _BRIDGE + _END
    check(linked.count(_BRIDGE) == 1 and linked.replace(_BRIDGE, b"") == body, "TERRAIN_RESTORE")
    scripts = {role: _worker(host["original"], role) for role in ("mesh", "detail")}
    scripts["host"] = linked
    # Preserve all IEEE bits (including negative zero) across the browser pipe.
    return scripts, roles, struct.pack(">3d", x, vertical, z).hex()


def _result(summary, sample, phase=probe):
    if type(sample) is dict and set(sample) == {"blocked"}:
        code = sample["blocked"]
        check(type(code) is str and code in phase.CODES, "TERRAIN_RECEIPT")
        return dict(summary, status="blocked", code=code)
    phase.validate(sample)
    return dict(summary, status="observed", sample=sample)


def handoff(store, key, release, request, guard, bind):
    return _handoff(store, key, release, request, guard, bind)


def _handoff(store, key, release, request, guard, bind, *, rebuild=False):
    # A later phase may reuse in-memory inputs only after the original audit.
    if rebuild:
        check(type(request) is dict and "audit" in request, "TERRAIN_HISTORY")
    guard()
    fields = {"height", "proof", "loadRelease", "loadSeal"}
    check(type(request) is dict and set(request) in (fields, fields | {"confirm"},
          fields | {"audit"}), "SCOPE")
    for name in set(request) - {"height", "loadRelease"}:
        h.require_hash(request[name])
    height = request["height"]
    check(type(height) is dict and set(height) == {"host", "name", "caller", "sha256", "pins"},
          "TERRAIN_INPUT")
    older = request["loadRelease"]
    trial._history(older, release)
    snapshot = bind([], False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    # Reuse the original read-only verifier. Never switch or run a former release.
    prior = world.handoff(store, key, older, dict(host=height["host"], audit=request["loadSeal"]),
                          guard, bind)
    check(prior["status"] == "observed" and prior["verified"] is prior["readOnly"] is True
          and prior["seal"] == request["loadSeal"], "TERRAIN_HISTORY")
    scripts, roles, point = assemble(height, request["proof"])
    digests = h.fingerprint(scripts)
    check(len(set(digests.values())) == 3, "TERRAIN_FILES")
    info = dict(schema=1, project=key, release=release, scope="terrain-start",
                identity=snapshot["binding"], source=h.sha(h.canonical(height)),
                loadRelease=older, loadSeal=prior["seal"], heightProof=request["proof"],
                files=digests, observer=probe.observer_digest())
    return _ledger(store, request, guard, bind, snapshot, info, scripts, roles, point,
                   rebuild=rebuild)


def _ledger(store, request, guard, bind, snapshot, info, scripts, roles, point,
            *, ground=False, rebuild=False):
    phase = probe._phase(ground)
    key, release, digests = info["project"], info["release"], info["files"]
    if type(ground) is bool:
        scope, domain = ("ground-contact", "contacts") if ground else ("terrain-start", "terrains")
    else:
        import helmet_density_probe as density
        if type(ground) is density.Phase:
            scope, domain = "density-contact", "densities"
        else:
            # Display observers keep their own separate frame ledgers.
            import helmet_excavate_probe as excavate
            check(type(ground) is excavate.Phase, "SCOPE")
            scope, domain = "terrain-edit", "terrain-edits"
    check(info["scope"] == scope, "SCOPE")
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=release, scope=info["scope"], privateOnly=True,
                   modelCalls=0, accepted=False, submitted=False, files=digests)
    guard()
    check(bind([], False) == snapshot, "CHANGED")
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "CHANGED")
    # The preceding read-only audit rebuilt this host and checked its digest.
    # Only the old private manifest contains sha256, not the audit response.
    source_digest = request["height"]["host"]["hostSha256"]
    h.require_hash(source_digest)
    root = h.lab.private(h.lab.private(store / "helmet") / domain, start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([key, release, source_digest])) + ".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot and bind([], False) == snapshot, "CHANGED")
        guard()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        st = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        try:
            observed = asyncio.run(probe.run(scripts, digests, roles, point, info["observer"],
                                              ground=ground))
            phase.validate(observed)
        except Exception as exc:
            code = h.reason(exc)
            observed = {"blocked": code if code in phase.CODES else "TERRAIN_BROWSER"}
        guard()
        check(os.path.samestat(h.lab.private(folder).stat(), st) and
              bind([], False) == snapshot, "CHANGED")
        report = h.canonical(_result(summary, observed, phase))
        h.save(folder / "report.json", report)
        h.save(folder / "receipt.sha256", h.sha(report).encode())
    check(h.regular(claim, 64) == seal.encode(), "CHANGED")
    h.lab.private(folder)
    check({p.name for p in folder.iterdir()} == {
        "manifest.json", "report.json", "receipt.sha256"
    } and h.regular(folder / "manifest.json", 4096) == raw, "CHANGED")
    record = h.regular(folder / "report.json", 4096)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(record).encode(), "CHANGED")
    report = json.loads(record, object_pairs_hook=h.unique)
    checked = _result(summary, report.get("sample", {"blocked": report.get("code")}), phase)
    check(h.canonical(checked) == record and bind([], False) == snapshot, "CHANGED")
    guard()
    result = dict(checked, current=True, verified=True, readOnly=not start)
    if rebuild:
        check(not start and result["status"] == "observed", "TERRAIN_HISTORY")
        return result, scripts, roles, point
    return result


def main(handler=handoff, *, limit=_LIMIT):
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(limit+1)
        check(len(raw) <= limit, "LIMIT")
        request = json.loads(raw.decode(), object_pairs_hook=h.unique)
        result = world._session(args.project, args.release, request, handler)
        print(h.canonical(result).decode())
        return 2 if result["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), accepted=False,
                              submitted=False, modelCalls=0)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
