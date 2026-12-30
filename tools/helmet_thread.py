"""Sealed local computation probe. This is not an admission path for any game or script."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_mesh as mesh  # noqa: E402
import helmet_probe as probe  # noqa: E402
import helmet_samples as samples  # noqa: E402
from helmet import canonical, check, lab, regular, save, sha  # noqa: E402

_LIBRARY = "db76324f803e8726b59615c842be1a462123e8a25edd966762162424e53f66d1"
_BUILD = {"three.core.js", "three.tsl.js", "three.webgpu.js"}
_PAIR_CONTINUATIONS = {"landingLevel", "restLevel"}


def protocol(spec):
    if "modules" in spec:
        import helmet_jump
        return helmet_jump
    return samples if "library" in spec else mesh


def validate(spec):
    if type(spec) is dict and "modules" in spec:
        import helmet_physics_inputs

        helmet_physics_inputs.validate(spec)
        protocol(spec).validate(spec["plan"])
        check(len(canonical(spec)) <= 120000, "LIMIT")
        return
    check(type(spec) is dict and
          set(spec) - {"library"} == {"source", "entry", "sha256", "expected", "plan"})
    check(type(spec["source"]) is str and h.SLUG.fullmatch(spec["source"]))
    if "library" in spec:
        lib = spec["library"]
        check(type(lib) is dict and set(lib) == {"source", "sha256"}
              and type(lib["source"]) is str and h.SLUG.fullmatch(lib["source"])
              and lib["source"].casefold() != spec["source"].casefold()
              and lib["sha256"] == _LIBRARY, "LIBRARY_PIN")
    pins = spec["sha256"]
    check(type(pins) is dict and 1 <= len(pins) <= 128)
    check(type(spec["entry"]) is str and spec["entry"] in pins)
    for name, pin in pins.items():
        check(type(name) is str and name.endswith(".ts") and 0 < len(name) <= 240)
        check("\\" not in name and all(
            part and not part.startswith(".") and not h.archive.SENSITIVE.search(part)
            for part in name.split("/")
        ), "WORKER_INPUT")
        h.require_hash(pin)
    h.require_hash(spec["expected"])
    protocol(spec).validate(spec["plan"])
    check(len(canonical(spec)) <= 120000, "LIMIT")


def sources(store, spec):
    if "modules" in spec:
        import helmet_physics_inputs

        return helmet_physics_inputs.compile_pinned(store, spec)
    folder = lab.private(lab.private(lab.private(store / "helmet") / "modules") / spec["source"])
    pins = spec["sha256"]
    result = {}
    total = visits = 0

    def walk(current, depth):
        nonlocal total, visits
        check(depth <= 16, "LIMIT")
        for path in lab.private(current).iterdir():
            visits += 1
            check(visits <= 512 and not path.name.startswith("."), "WORKER_INPUT")
            check(not h.archive.SENSITIVE.search(path.name), "CREDENTIALS")
            if stat.S_ISDIR(path.lstat().st_mode):
                walk(path, depth + 1)
                continue
            name = path.relative_to(folder).as_posix()
            check(name in pins, "WORKER_INPUT")
            data = regular(path, 8_000_000 - total)
            check(not h.archive.SECRETS.search(data), "CREDENTIALS")
            check(sha(data) == pins[name], "WORKER_HASH")
            total += len(data)
            result[name] = data.decode("utf-8")

    walk(folder, 1)
    check(result.keys() == pins.keys(), "WORKER_INPUT")
    if "library" in spec:
        # Keep public vendor bytes outside the original TS graph. Before a
        # subprocess sees them, bind the complete distribution and notice.
        root = lab.private(folder.parent / spec["library"]["source"])
        check({p.name for p in root.iterdir()} == {"LICENSE", "package.json", "build"}
              and {p.name for p in lab.private(root / "build").iterdir()} == _BUILD, "LIBRARY_PIN")
        library = {}
        records = []
        for name in sorted({"LICENSE", "package.json"} | {"build/" + p for p in _BUILD}):
            data = regular(root / name, 8_000_000 - total)
            total += len(data)
            records.append([name, sha(data)])
            library[name] = data.decode("utf-8")
        check(sha(canonical(records)) == _LIBRARY, "LIBRARY_PIN")
        return result, library
    return result


def compile_worker(spec, files, pipe=False):
    if "modules" in spec:
        check(type(files) is bytes and 0 < len(files) <= 8_000_000
              and sha(files) == spec["expected"], "WORKER_HASH")
        return files if pipe else len(files)
    args = [lab.node(lab.ROOT), "--max-old-space-size=512", "tools/helmet-modules.mjs"]
    library = None
    if "library" in spec:
        files, library = files
    data = dict(entry=spec["entry"], files=files, sha256=spec["sha256"])
    if library is not None:
        data["library"] = library
        args.append("--worker-library-pipe" if pipe else "--worker-library-proof")
    if pipe:
        if library is None:
            args.append("--worker-pipe")
        data.update(workerPipe=True, expected=spec["expected"])
    else:
        data["workerProof"] = True
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    check(len(raw) <= 8_000_000, "LIMIT")
    proc = subprocess.run(
        args,
        input=raw,
        cwd=lab.ROOT,
        env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": "/dev/null"},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=50,
    )
    check(0 < len(proc.stdout) <= 16_000_000, "MODULE_OUTPUT")
    obj = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(proc.returncode == 0, obj.get("code", "MODULE_OUTPUT"))
    if pipe:
        check(set(obj) == {"script"} and type(obj["script"]) is str, "MODULE_OUTPUT")
        script = obj["script"].encode()
        check(sha(script) == spec["expected"], "WORKER_HASH")
        return script
    if library is not None:
        check(obj.pop("librarySha256", None) == _LIBRARY and obj.pop("libraryModules", None) == 3,
              "LIBRARY_PIN")
    check(
        set(obj) == {"sha256", "status", "bytes", "count", "accepted", "executed"}
        and obj["sha256"] == spec["expected"]
        and obj["count"] == len(files)
        and obj["status"] == "static"
        and obj["accepted"] is obj["executed"] is False
        and type(obj["bytes"]) is int
        and 0 < obj["bytes"] <= 8_000_000,
        "WORKER_HASH",
    )
    return obj["bytes"]


def summary(info):
    spec = info["spec"]
    scope = "physics" if "modules" in spec else "samples" if "library" in spec else "worker"
    return dict(
        seal=sha(canonical(info)),
        status="preview",
        scope=scope,
        release=info["release"],
        count=len(info["spec"]["sha256"]),
        bytes=info["bytes"],
        sha256=info["spec"]["expected"],
        **({"parent": info["parent"]} if "parent" in info else {}),
        **({"librarySha256": _LIBRARY, "libraryModules": 3} if "library" in info["spec"] else {}),
        submitted=False,
        accepted=False,
        modelCalls=0,
        consumed=False,
        executed=False,
    )


def claim_key(info):
    spec = info["spec"]
    if "modules" in spec:
        # A different engine release or an alias change never buys another
        # execution. There is only one continuation per original computation.
        route = "physics-rejump-v1" if spec["plan"].get("rejump") is True else "physics-v1"
        if "springLevel" in spec["plan"]:
            route = "physics-spring-v1"
        if "landingLevel" in spec["plan"]:
            route = "physics-landing-v1"
        if "restLevel" in spec["plan"]:
            route = "physics-rest-v1"
        if "courseLevel" in spec["plan"]:
            route = "physics-course-v1-" + str(spec["plan"]["courseLevel"])
            if spec["plan"].get("diversify") is True:
                route = "physics-platforms-v1-" + str(spec["plan"]["courseLevel"])
        return sha(canonical([info["project"], spec["expected"], route]))
    # Assertions and aliases are sealed but cannot buy a duplicate execution.
    # Normalize integral doubles since the browser receives JavaScript Numbers.
    def normalize(value):
        if type(value) is dict:
            return {k: normalize(v) for k, v in value.items()}
        if type(value) is list:
            return [normalize(v) for v in value]
        if type(value) is float and value.is_integer():
            return int(value)
        return value

    messages = [normalize(msg) for msg in spec["plan"]["messages"]]
    return sha(canonical([info["project"], spec["expected"], messages]))


def _continuation(spec):
    fields = _PAIR_CONTINUATIONS | {"springLevel", "courseLevel"}
    return "modules" in spec and not fields.isdisjoint(spec["plan"])


def _check_contact(info, outcome):
    row = outcome if "courseLevel" in info["spec"]["plan"] else outcome["series"][0]
    fields = ("settle", "short")
    if not _PAIR_CONTINUATIONS.isdisjoint(info["spec"]["plan"]):
        fields += ("long",)
    check(all(row[k] == info["parent"][k] for k in fields), "JUMP_REPLAY")


def finish(info, outcome):
    result = summary(info)
    result.update(consumed=True)
    if type(outcome) is dict and set(outcome) == {"code"}:
        check(type(outcome["code"]) is str
              and outcome["code"] in probe.codes(info["spec"]["plan"]), "CHANGED")
        # Starting the browser is not proof the worker ran.
        result.update(status="blocked", code=outcome["code"], executed=None)
    else:
        protocol(info["spec"]).validate_result(info["spec"]["plan"], outcome)
        result.update(status="observed", executed=True, result=outcome)
        if "modules" in info["spec"] and info["spec"]["plan"].get("rejump") is True:
            if "parent" in info:
                _check_contact(info, outcome)
            if outcome["completed"] != (1 if "parent" in info else 8):
                result.update(status="blocked", code="JUMP_INCOMPLETE")
    return result


def _parent(root, info):
    """Resolve the prior claim locally, never from a caller-supplied seal or frame."""
    spec = info["spec"]
    plan = spec["plan"].copy()
    # The platform coverage experiment is a child of a completed but
    # unresolved course. Its parent must itself resolve the original contact.
    landing = next((k for k in _PAIR_CONTINUATIONS if k in plan), None)
    course = "courseLevel" in plan
    diverse = plan.pop("diversify", False)
    if diverse:
        level = plan["courseLevel"]
    else:
        level = plan.pop(landing or ("courseLevel" if course else "springLevel"))
    base = dict(spec, plan=plan)
    try:
        claim = lab.private(lab.private(root) / "claims") / claim_key(dict(info, spec=base))
        seal = regular(claim, 64).decode("ascii")
        prior, report = _record(root, info["project"], seal, parent_only=not diverse,
                                course_parent=diverse)
    except FileNotFoundError:
        raise ValueError("JUMP_PARENT") from None
    # The original temporary folders may already have been reclaimed. All
    # other fields, including relative filenames and media pins, stay fixed.
    old = prior["spec"]
    base.update(source=old["source"],
                modules=dict(base["modules"], source=old["modules"]["source"]))
    check(canonical(base) == canonical(old) and prior["binding"] == info["binding"]
          and prior["bytes"] == info["bytes"] and report is not None
          and report["executed"] is True, "JUMP_PARENT")
    if diverse:
        row = report["result"]
        check(report.get("code") == "JUMP_INCOMPLETE" and report["status"] == "blocked"
              and row["level"] == level and row["completed"] == 0 and row["end"] == "UNRESOLVED",
              "JUMP_PARENT")
        return dict(seal=seal, receipt=sha(canonical(report)), settle=row["settle"],
                    short=row["short"])
    row = report["result"]["series"][level - 1]
    contact = dict(seal=seal, receipt=sha(canonical(report)), settle=row["settle"],
                   short=row["short"])
    if course:
        check(row["level"] == level and row["short"] >= 2 and (
            row["phase"] == "LONG" or row["phase"] == "SHORT" and row["end"] == "SPRING"
        ), "JUMP_PARENT")
        return contact
    if landing:
        check(row["level"] == 1 and row["phase"] == "LONG" and row["end"] == "LAND"
              and row["settle"] == 0 and row["short"] >= 2 and row["long"] == 24,
              "JUMP_PARENT")
        return dict(contact, long=row["long"])
    check(report.get("code") == "JUMP_INCOMPLETE" and report["result"]["completed"] == 7
          and row["phase"] == "SHORT" and row["end"] == "SPRING" and row["short"] >= 2,
          "JUMP_PARENT")
    return contact


def _record(root, key, seal, *, parent_only=False, course_parent=False):
    h.require_hash(seal)
    run = lab.private(root / seal)
    raw = regular(run / "manifest.json", 131072)
    info = json.loads(raw, object_pairs_hook=h.unique)
    check(
        raw == canonical(info)
        and sha(raw) == seal
        and info["project"] == key
        and info["schema"] == 1,
        "CHANGED",
    )
    spec = info["spec"]
    validate(spec)
    continuation = _continuation(spec)
    check(("parent" in info) == continuation, "CHANGED")
    if parent_only:
        check("modules" in spec and spec["plan"].get("rejump") is True and not continuation,
              "JUMP_PARENT")
    if course_parent:
        # Enforce a strict depth decrease before following the recorded parent.
        check(continuation and "courseLevel" in spec["plan"] and "diversify" not in spec["plan"],
              "JUMP_PARENT")
    if continuation:
        check(canonical(info["parent"]) == canonical(_parent(root, info)), "CHANGED")
    claim = lab.private(root / "claims") / claim_key(info)
    check(regular(claim, 64) == seal.encode(), "CHANGED")
    marker = claim.with_suffix(".done")
    if not os.path.lexists(marker):
        return info, None
    outcome = regular(run / "outcome.json", 4096)
    data = json.loads(outcome, object_pairs_hook=h.unique)
    report = finish(info, data)
    check(
        outcome == canonical(data)
        and regular(run / "report.json", 4096) == canonical(report)
        and regular(run / "receipt.sha256", 64) == sha(canonical(report)).encode(),
        "CHANGED",
    )
    check(regular(marker, 64) == sha(canonical([seal, data, report])).encode(), "CHANGED")
    return info, report


def audit(store, key, release, seal, bind, guard):
    root = lab.private(lab.private(store / "helmet") / "computations")
    info, report = _record(root, key, seal)
    guard()
    if report is None:
        return dict(summary(info), status="blocked", code="INCOMPLETE", executed=None,
                    consumed=True, current=False, readOnly=True, verified=False)
    spec = info["spec"]
    current = info["release"] == release
    if current:
        check(
            compile_worker(spec, sources(store, spec)) == info["bytes"]
            and bind(False) == {"binding": info["binding"], "patches": []},
            "CHANGED",
        )
    guard()
    if not current:
        report["status"] = "historical"
    return dict(report, current=current, verified=True, readOnly=True)


def handoff(store, key, release, req, bind, guard, observe=probe.observe):
    guard()
    check(type(req) is dict)
    if set(req) == {"audit"}:
        return audit(store, key, release, req["audit"], bind, guard)
    scope = "physics" if "physics" in req else "worker"
    check(set(req) in ({scope}, {scope, "confirm"}))
    spec = req[scope]
    check(type(spec) is dict and ("modules" in spec) == (scope == "physics"), "SCOPE")
    validate(spec)
    snapshot = bind(False)
    check(set(snapshot) == {"binding", "patches"} and snapshot["patches"] == [], "BINDING")
    h.require_hash(snapshot["binding"])
    files = sources(store, spec)
    size = compile_worker(spec, files)
    info = dict(
        schema=1, project=key, release=release, spec=spec, bytes=size, binding=snapshot["binding"]
    )
    root = store / "helmet" / "computations"
    if _continuation(spec):
        info["parent"] = _parent(root, info)
    report = summary(info)
    guard()
    if "confirm" not in req:
        return report
    seal = report["seal"]
    check(req["confirm"] == seal, "APPROVAL")
    claim = root / "claims" / claim_key(info)
    run = root / seal
    check(not os.path.lexists(claim) and not os.path.lexists(run), "ALREADY_STARTED")
    # Verify the remote identity before reserving the run. The subsequent
    # Chrome session has no access to this process or its credentials.
    check(bind(True) == snapshot, "CHANGED")
    script = compile_worker(spec, files, pipe=True)
    check(
        len(script) == size and sources(store, spec) == files and bind(False) == snapshot, "CHANGED"
    )
    options = {}
    if "parent" in info:
        parent = _parent(root, info)
        check(parent == info["parent"], "CHANGED")
        if not _PAIR_CONTINUATIONS.isdisjoint(spec["plan"]):
            options["contact"] = (parent["short"], parent["long"])
        else:
            options["contact"] = (parent["settle"], parent["short"])
    guard()
    lab.private(lab.private(root, True) / "claims", True)
    save(claim, seal.encode())
    run.mkdir(mode=0o700)
    identity = run.stat()
    save(run / "manifest.json", canonical(info))
    try:
        outcome = observe(script, spec["expected"], spec["plan"], **options)
        protocol(spec).validate_result(spec["plan"], outcome)
        if "parent" in info:
            _check_contact(info, outcome)
    except Exception as exc:
        code = h.reason(exc)
        outcome = {"code": code if code in probe.codes(spec["plan"]) else "BROWSER"}
    guard()
    check(
        os.path.samestat(run.stat(), identity)
        and sources(store, spec) == files
        and bind(False) == snapshot,
        "CHANGED",
    )
    result = finish(info, outcome)
    save(run / "outcome.json", canonical(outcome))
    save(run / "report.json", canonical(result))
    save(run / "receipt.sha256", sha(canonical(result)).encode())
    save(claim.with_suffix(".done"), sha(canonical([seal, outcome, result])).encode())
    return dict(audit(store, key, release, seal, bind, guard), readOnly=False)


def execute(key, release, req):
    with h.controller_session(key, release) as (store, guard, pipe):
        return handoff(store, key, release, req, lambda online: pipe([], online), guard)


if __name__ == "__main__":
    sys.exit(h.main(execute))
