"""Keep one verified, local-only rebuild. The prior observation stays immutable."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_trial_evidence as evidence  # noqa: E402
import helmet_trial_store as storage  # noqa: E402

check = h.check
_LIMIT = 32 * 1024**2


def _history(source, current):
    for name in (source, current):
        check(type(name) is str and re.fullmatch("[a-f0-9]{40}", name), "TRIAL_VERSION")
    # Do not switch branches or import a former release's code. It identifies
    # evidence only; compilation always runs under the current controller.
    ref = "refs/maoe/releases/" + source + "^{commit}"
    check(h.lab.git(h.lab.ROOT, "rev-parse", "--verify", ref) == source, "TRIAL_VERSION")
    check(h.lab.git(h.lab.ROOT, "merge-base", source, current) == source, "TRIAL_ANCESTOR")


def _build(scope, store, req):
    check(type(req) is dict and type(req.get("plans")) is list, "TRIAL_REQUEST")
    if scope == "book":
        import helmet_finale
        import helmet_finale_plan as plan

        check(set(req) == {"first", "second", "third", "fourth", "progress", "plans"},
              "TRIAL_REQUEST")
        check(len(h.canonical(req)) <= 16 * 1024**2, "TRIAL_LIMIT")
        plan.validate(req["plans"])
        check(all(len(view["steps"]) == 57 for view in req["plans"]), "TRIAL_ROUTE")
        built = helmet_finale.assemble(req)
        scripts = {"maoe-book.js", "maoe-progress.js"}
        count = 34
    else:
        import helmet_airpress
        import helmet_illustrated

        check(scope == "illustration" and set(req) == {"original", "sealed", "plans"}
              and h.canonical(req["plans"]) == h.canonical(helmet_airpress.plans()), "TRIAL_ROUTE")
        built = helmet_illustrated.assemble(store, req)
        scripts = {"maoe-paint.js", "maoe-core.js"}
        count = 25
    files, digest, size = built
    check(len(files) == count and {k for k in files if not k.endswith((".png", ".webp"))}
          == scripts | {"index.html"}, "TRIAL_FILES")
    return files, digest, size


def handoff(store, key, release, scope, incoming, guard, pipe):
    check(type(incoming) is dict and scope in ("book", "illustration"), "TRIAL_INPUT")
    fields = {"sourceRelease", "seal", "zip", "request"}
    check(set(incoming) in (fields, fields | {"keep"}, fields | {"inspect"}), "TRIAL_INPUT")
    for field in ("seal", "zip", "keep", "inspect"):
        if field in incoming:
            h.require_hash(incoming[field])
    source, seal, req = (incoming[k] for k in ("sourceRelease", "seal", "request"))
    guard()
    _history(source, release)
    snapshot = pipe([], False)
    check(snapshot["patches"] == [], "TRIAL_BINDING")
    binding = snapshot["binding"]
    h.require_hash(binding)
    files, digest, size = _build(scope, store, req)
    check(digest == incoming["zip"], "TRIAL_DIGEST")
    blob = h.archive.package(files)
    check(len(blob) == size and h.sha(blob) == digest and h.archive.verify_package(blob) == files,
          "TRIAL_ARCHIVE")
    prior = evidence.verify_observation(store, key, binding, scope, source, seal,
                                        req, files, digest, size)
    h.require_hash(prior)
    guard()
    check(pipe([], False) == snapshot, "TRIAL_BINDING")
    base = dict(schema=1, scope=scope, release=release, sourceRelease=source, seal=seal,
                observation=prior, zip=digest, bytes=size, privateOnly=True, accepted=False,
                executed=False, submitted=False, rightsVerified=False, modelCalls=0)
    receipt = dict(base, files=h.fingerprint(files))
    trial = h.sha(h.canonical(receipt))
    create = "keep" in incoming
    if create or "inspect" in incoming:
        check(incoming.get("keep" if create else "inspect") == trial, "TRIAL_TOKEN")
        if create:
            check(pipe([], True) == snapshot and pipe([], False) == snapshot, "TRIAL_BINDING")
        guard()
        storage.persist(store, trial, receipt, blob, create=create)
        check(pipe([], False) == snapshot, "TRIAL_BINDING")
        guard()
        status = "retained" if create else "verified"
    else:
        status = "preview"
    return dict(base, files=len(files), status=status, trial=trial, readOnly=not create)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    parser.add_argument("--scope", choices=("book", "illustration"), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(_LIMIT + 1)
        check(len(raw) <= _LIMIT, "TRIAL_LIMIT")
        req = json.loads(raw.decode("utf-8"), object_pairs_hook=h.unique)
        with h.controller_session(args.project, args.release, folio=args.scope == "book") as parts:
            store, guard, pipe = parts
            result = handoff(store, args.project, args.release, args.scope, req, guard, pipe)
    except Exception as error:
        result = dict(status="blocked", code=h.reason(error), accepted=False, executed=False,
                      privateOnly=True, rightsVerified=False, submitted=False, modelCalls=0)
    print(h.canonical(result).decode("ascii"))
    return 2 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
