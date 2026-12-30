"""Observe one terrain data texture derived from the previously sealed world."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_terrain as terrain  # noqa: E402
import helmet_soil_map_probe as probe  # noqa: E402

world, h = terrain.world, terrain.h
check = h.check
LIMIT = world.LIMIT + 150_000
FIELDS = {"host", "loadRelease", "loadSeal", "surface"}
_SCOPE = "surface-data"
_LINK = """
import {readFileSync} from 'node:fs';
import {surfaceData} from './tools/helmet-modules.mjs';
try{
  const out=surfaceData(JSON.parse(readFileSync(0,'utf8')));
  process.stdout.write(JSON.stringify(out));
}catch(e){
  const code=/^SURFACE_[A-Z_]{1,40}$/.test(e.message)?e.message:'SURFACE_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""


def _source(spec, host):
    check(type(spec) is dict and set(spec) == {"entry", "files", "sha256"}, "SURFACE_INPUT")
    files, hashes, entry = spec["files"], spec["sha256"], spec["entry"]
    check(type(files) is type(hashes) is dict and type(entry) is str and entry in files
          and set(files) == set(hashes) and len(files) == 2 and all(
              isinstance(k, str) and k.endswith(".ts") and isinstance(v, str)
              for k, v in files.items()), "SURFACE_SOURCE")
    check(h.fingerprint({k: v.encode() for k, v in files.items()}) == hashes
          and not files.keys() & host["original"]["files"].keys()
          and len(h.canonical(spec)) <= 149_000, "SURFACE_FILES")
    # The archive owner pins both new units together, including their relative
    # paths. The eight older units and library come from the recorded world.
    return h.sha(h.canonical([host["binding"], entry, hashes]))


def _compile(original, spec):
    raw = h.canonical(dict(files=original["files"], sha256=original["sha256"],
                           library=original["library"], surface=spec))
    check(len(raw) <= LIMIT, "LIMIT")
    engine = h.lab.node(h.lab.ROOT)
    check(Path(engine).is_absolute(), "RUNTIME")
    out = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-e", _LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=155)
    check(0 < len(out.stdout) <= 32_000_000, "SURFACE_LINK")
    rec = json.loads(out.stdout, object_pairs_hook=h.unique)
    check(type(rec) is dict, "SURFACE_LINK")
    check(out.returncode == 0, rec.get("code", "SURFACE_LINK"))
    check(set(rec) == {"script", "library", "binding"} and isinstance(rec["script"], str),
          "SURFACE_LINK")
    body = rec["script"].encode()
    check(0 < len(body) <= 16_000_000, "SURFACE_SIZE")
    for field in ("binding", "library"):
        h.require_hash(rec[field])
    return body, rec["binding"], rec["library"]


def _result(summary, observed):
    if type(observed) is dict and set(observed) == {"blocked"}:
        code = observed["blocked"]
        check(type(code) is str and code in probe.CODES, "SURFACE_RECEIPT")
        return dict(summary, status="blocked", code=code)
    probe.validate(observed)
    return dict(summary, status="observed", sample=observed)


def _audit(folder, raw, summary):
    h.lab.private(folder)
    check({p.name for p in folder.iterdir()} == {
        "manifest.json", "report.json", "receipt.sha256"
    } and h.regular(folder / "manifest.json", 4096) == raw, "SURFACE_CHANGED")
    data = h.regular(folder / "report.json", 4096)
    check(h.regular(folder / "receipt.sha256", 64) == h.sha(data).encode(), "SURFACE_CHANGED")
    report = json.loads(data, object_pairs_hook=h.unique)
    check(type(report) is dict, "SURFACE_RECEIPT")
    checked = _result(summary, report.get("sample", {"blocked": report.get("code")}))
    check(h.canonical(checked) == data, "SURFACE_CHANGED")
    return checked


def _ledger(base, request, info, body, snapshot, bind, stable):
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=info["release"], scope=_SCOPE,
                   script=info["script"], bytes=len(body), privateOnly=True,
                   modelCalls=0, accepted=False, submitted=False, rightsVerified=False)
    stable()
    if not {"confirm", "audit"}.intersection(request):
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "SURFACE_CHANGED")
    root = h.lab.private(base / _SCOPE, start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([info["project"], info["release"], info["host"]])) + ".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot, "SURFACE_CHANGED")
        stable()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        stat = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        try:
            result = asyncio.run(probe.run(body, info["script"]))
            probe.validate(result)
        except Exception as exc:
            code = h.reason(exc)
            result = {"blocked": code if code in probe.CODES else "SURFACE_BROWSER"}
        stable()
        check(os.path.samestat(h.lab.private(folder).stat(), stat), "SURFACE_CHANGED")
        report = h.canonical(_result(summary, result))
        h.save(folder / "report.json", report)
        h.save(folder / "receipt.sha256", h.sha(report).encode())
    check(h.regular(claim, 64) == seal.encode(), "SURFACE_CHANGED")
    result = _audit(folder, raw, summary)
    stable()
    return dict(result, current=True, verified=True, readOnly=not start)


def handoff(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in (
        FIELDS, FIELDS | {"confirm"}, FIELDS | {"audit"}), "SCOPE")
    for name in ("loadSeal", "audit", "confirm"):
        if name in request:
            h.require_hash(request[name])
    host = request["host"]
    older = request["loadRelease"]
    terrain.trial._history(older, release)
    snapshot = bind([], False)
    check(type(snapshot) is dict and set(snapshot) == {"binding", "patches"}
          and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    prior = world.handoff(store, key, older, dict(host=host, audit=request["loadSeal"]),
                          guard, bind)
    check(prior["status"] == "observed" and prior["verified"] is prior["readOnly"] is True
          and prior["seal"] == request["loadSeal"] and prior["scope"] == "module-load",
          "SURFACE_HISTORY")
    anchor = _source(request["surface"], host)
    base = h.lab.private(store / "helmet")

    def stable():
        guard()
        check(h.regular(base / "surface-source.sha256", 64) == anchor.encode()
              and bind([], False) == snapshot, "SURFACE_CHANGED")

    stable()
    body, proof, library = _compile(host["original"], request["surface"])
    info = dict(project=key, schema=1, release=release, scope=_SCOPE, identity=snapshot["binding"],
                loadRelease=older, loadSeal=prior["seal"], host=host["hostSha256"],
                source=anchor, library=library, proof=proof, script=h.sha(body), bytes=len(body),
                observer=probe.observer_digest())
    return _ledger(base, request, info, body, snapshot, bind, stable)


if __name__ == "__main__":
    sys.exit(terrain.main(handoff, limit=LIMIT))
