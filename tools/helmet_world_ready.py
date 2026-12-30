"""Private module-load observation. No game factory call or worker creation."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_world_probe as probe  # noqa: E402

check = h.check
LIMIT = 8_001_024
LINK = """
import {readFileSync} from 'node:fs';
import {loadSealed} from './tools/helmet-modules.mjs';
try{
  const out=await loadSealed(readFileSync(0,'utf8'));
  process.stdout.write(JSON.stringify(out));
}catch(e){
  const code=/^HOST_[A-Z_]{1,40}$/.test(e.message)?e.message:'HOST_LINK';
  process.stdout.write(JSON.stringify({code}));
  process.exitCode=2;
}
"""


def compile_host(spec):
    """Rebuild both proofs before every mode, even a read-only audit."""
    check(type(spec) is dict and set(spec) == {"original", "binding", "hostSha256", "bytes"},
          "HOST_INPUT")
    for field in ("binding", "hostSha256"):
        h.require_hash(spec[field])
    check(type(spec["bytes"]) is int and 0 < spec["bytes"] <= 16_000_000, "HOST_SIZE")
    raw = h.canonical(spec)
    check(len(raw) <= LIMIT and len(h.canonical(spec["original"])) <= 8_000_000, "LIMIT")
    engine = h.lab.node(h.lab.ROOT)
    check(Path(engine).is_absolute(), "RUNTIME")
    proc = subprocess.run(
        [engine, "--max-old-space-size=512", "--input-type=module", "-e", LINK],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=220)
    check(0 < len(proc.stdout) <= 32_000_000, "HOST_PIPE")
    out = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(type(out) is dict, "HOST_PIPE")
    check(proc.returncode == 0, out.get("code", "HOST_PIPE"))
    check(set(out) == {"script", "roles"} and type(out["script"]) is str, "HOST_PIPE")
    body = out["script"].encode()
    check(len(body) == spec["bytes"] and h.sha(body) == spec["hostSha256"], "HOST_CHANGED")
    probe.validate_roles(out["roles"])
    return body, out["roles"]


def result(meta, sample):
    if type(sample) is dict and set(sample) == {"blocked"}:
        reason = sample["blocked"]
        check(reason in probe.CODES, "HOST_RECEIPT")
        return dict(meta, status="blocked", code=reason)
    probe.validate(sample)
    return dict(meta, status="observed", sample=sample)


def handoff(store, key, release, request, guard, bind):
    guard()
    check(type(request) is dict and set(request) in (
        {"host"}, {"host", "confirm"}, {"host", "audit"}), "SCOPE")
    spec = request["host"]
    snapshot = bind([], False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    body, roles = compile_host(spec)
    info = dict(schema=1, project=key, release=release, scope="module-load",
                identity=snapshot["binding"], source=h.sha(h.canonical(spec)),
                binding=spec["binding"], bytes=len(body), sha256=h.sha(body),
                names=h.sha(h.canonical(roles)))
    raw = h.canonical(info)
    seal = h.sha(raw)
    summary = dict(seal=seal, release=release, bytes=len(body), scope=info["scope"],
                   privateOnly=True, modelCalls=0, accepted=False, submitted=False)
    guard()
    if len(request) == 1:
        return dict(summary, status="preview", executed=False)
    start = "confirm" in request
    check(request["confirm" if start else "audit"] == seal, "CHANGED")
    root = h.lab.private(h.lab.private(store / "helmet", start) / "worlds", start)
    folder = root / seal
    claim = root / (h.sha(h.canonical([key, release, info["sha256"]])) + ".claim")
    if start:
        check(not os.path.lexists(claim) and not os.path.lexists(folder), "ALREADY_STARTED")
        check(bind([], True) == snapshot and bind([], False) == snapshot, "CHANGED")
        guard()
        h.save(claim, seal.encode())
        folder.mkdir(mode=0o700)
        stat = h.lab.private(folder).stat()
        h.save(folder / "manifest.json", raw)
        try:
            observed = asyncio.run(probe.run(body, info["sha256"], roles))
        except Exception as exc:
            code = h.reason(exc)
            observed = {"blocked": code if code in probe.CODES else "HOST_BROWSER"}
        guard()
        check(os.path.samestat(h.lab.private(folder).stat(), stat) and
              bind([], False) == snapshot, "CHANGED")
        report = h.canonical(result(summary, observed))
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
    checked = result(summary, report.get("sample", {"blocked": report.get("code")}))
    check(h.canonical(checked) == record and bind([], False) == snapshot, "CHANGED")
    guard()
    return dict(checked, current=True, verified=True, readOnly=not start)


def execute(key, release, request):
    return _session(key, release, request, handoff)


def _session(key, release, request, handler):
    """Same immutable card identity and idle-proof domain across world phases."""
    with h.controller_session(key, release) as (store, guard, bind):
        held = h.registry.idle(store, False, preserve=True)

        def stable():
            guard()
            check(h.registry.idle(store, False, preserve=True) == held, "CHANGED")

        def identity(orders, online):
            check(orders == [], "SCOPE")
            stable()
            out = bind([], online)
            stable()
            check(out["patches"] == [], "BINDING")
            stamp = h.sha(h.canonical(["world-load-v1", out["binding"], held]))
            return dict(binding=stamp, patches=[])

        return handler(store, key, release, request, stable, identity)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        payload = sys.stdin.buffer.read(LIMIT+1)
        check(len(payload) <= LIMIT, "LIMIT")
        request = json.loads(payload.decode(), object_pairs_hook=h.unique)
        out = execute(args.project, args.release, request)
        print(h.canonical(out).decode())
        return 2 if out["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), accepted=False,
                              submitted=False, modelCalls=0)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
