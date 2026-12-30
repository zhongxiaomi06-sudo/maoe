"""Owner-only registry migration. Preview is local, read-only and never initializes Git."""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab
import relocate as tx
from lab import LABS, REGISTRY, ROOT, check, private, read

STORE = REGISTRY.parent.parent
JOURNALS = STORE / "registry-migrations"
UID = re.compile(r"[0-9]+-[0-9]+")
exists = os.path.lexists


def data(obj):
    # Preserve the original path/hash key order used by JSON.stringify.
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def fingerprint(obj):
    return tx.sha(tx.encode(obj))


def node(method, payload):
    # No invocation of Node, scripts or dependencies from the old or new project.
    check(method in ("verifyMigration", "inspectMigration"), "INPUT")
    return tx.node(
        """
        import {inspectMigration,verifyMigration} from './web/registry-migrate.mjs'
        import {readFileSync} from 'node:fs'
        try {
          const {verify, input}=JSON.parse(readFileSync(0))
          const result=await (verify?verifyMigration:inspectMigration)(input)
          console.log(JSON.stringify(result))
        } catch(e) { console.error(e.code||'VERIFY');process.exitCode=1 }
        """,
        dict(verify=method == "verifyMigration", input=payload),
    )


def cloud(plan):
    check(node("verifyMigration", plan) is True, "CLOUD")


def timestamp():
    # System Python 3.9 does not provide datetime.UTC.
    utc = datetime.timezone.utc  # noqa: UP017
    return datetime.datetime.now(utc).isoformat(timespec="milliseconds")


def locations(key):
    check(
        lab.ID.fullmatch(key)
        and LABS not in ROOT.parents
        and not exists(ROOT.parent / "binding.json")
        and "MAOE_LAB_ID" not in os.environ
        and ".maoe-labs" not in Path.home().parts,
        "SCOPE",
    )
    private(STORE)
    private(REGISTRY.parent)
    owner = read(private(private(REGISTRY) / "maoe") / "project.json")
    check(
        owner["id"] == "maoe"
        and owner["root"] == str(ROOT)
        and owner["identity"] == tx.identity(ROOT)
        and (key == "maoe" or owner["parked"] is False and "activationRequired" not in owner),
        "CONTROLLER",
    )
    master = private(REGISTRY / key)
    pin = private(STORE / "git-remotes") / (key + ".json")
    files = {"master": master / "project.json", "pin": pin}
    if exists(LABS):
        private(LABS)
    folder = LABS / key
    if exists(folder):
        check(key != "maoe", "SCOPE")
        local = private(folder)
        for part in ["home", ".maoe-independent", "intake", "projects"]:
            local = private(local / part)
        check([p.name for p in local.iterdir()] == [key], "SCOPE")
        files.update(local=private(local / key) / "project.json", binding=folder / "binding.json")
        tx.identity(folder / "tool")
        tx.identity(folder / "tool/.git")
    return files


def check_order_usage(job, row):
    # task-order records timeout / stopped before considering a missing meter.
    # Compare metadata only. No prompt, source or model output is needed.
    steps = row.get("steps", [])
    check(isinstance(steps, list), "OPEN_ORDER")
    markers = {
        p.name
        for p in job.iterdir()
        if p.name.endswith((".request.json", ".receipt.json", ".failure.json"))
    }
    for number, step in enumerate(steps, 1):
        check(isinstance(step, dict) and step.get("phase") in ("implement", "review"), "OPEN_ORDER")
        node = f"{step['phase']}-{number}"
        request, receipt = node + ".request.json", node + ".receipt.json"
        check(
            step.get("node") == node
            and not step.get("unconfirmed")
            and type(step.get("ms")) is int
            and 0 <= step["ms"] < 2**53
            and {request, receipt} <= markers,
            "OPEN_ORDER",
        )
        req, meter = read(job / request), read(job / receipt)
        check(
            isinstance(req, dict)
            and isinstance(meter, dict)
            and req.get("node") == meter.get("node") == node
            and isinstance(req.get("model"), str)
            and req["model"]
            and req["model"] == meter.get("model")
            and isinstance(req.get("key"), str)
            and lab.SHA.fullmatch(req["key"])
            and req["key"] == meter.get("key")
            and all(
                type(step.get(k)) is int
                and 0 < step[k] < 2**53
                and type(meter.get(k)) is int
                and meter[k] == step[k]
                for k in ("input", "output")
            ),
            "OPEN_ORDER",
        )
        markers.difference_update((request, receipt))
    check(not markers, "OPEN_ORDER")


def frozen_digest(job, row):
    """Bind an expired failed attempt without resolving, moving or editing it."""
    steps = row.get("steps")
    check(isinstance(steps, list) and 1 <= len(steps) <= 64, "OPEN_ORDER")
    last = steps[-1]
    node = "implement-" + str(len(steps))
    check(
        isinstance(last, dict)
        and last == row.get("pending")
        and last.get("ok") is False
        and last.get("node") == node
        and last.get("id") == "kimi"
        and last.get("phase") == row.get("phase") == "implement"
        and row.get("code") in ("UNAVAILABLE", "LIMIT")
        and type(row.get("deadline")) is int
        and 0 < row["deadline"] < time.time_ns() // 1_000_000
        and not last.get("hash")
        and not row.get("bundle")
        and not exists(job / (node + ".receipt.json"))
        and not exists(job / (node + ".txt")),
        "OPEN_ORDER",
    )
    failure = read(job / (node + ".failure.json"))
    request = read(job / (node + ".request.json"))
    check(
        failure.get("code") == row["code"]
        and request.get("node") == node
        and request.get("provider") == "kimi-code-cli"
        and isinstance(request.get("key"), str)
        and lab.SHA.fullmatch(request["key"])
        and failure.get("stage") in ("EXIT", "RECEIPT")
        and failure.get("stage") == last.get("failureStage")
        and all(last.get(k) == failure.get(k) for k in ("input", "output")),
        "OPEN_ORDER",
    )
    # Only hash host records. No generated source, answers, tasks or logs are opened.
    files = {
        p.name
        for p in job.iterdir()
        if p.name.endswith((".request.json", ".failure.json", ".receipt.json"))
    }
    check({f.split(".")[0] for f in files} <= {s.get("node") for s in steps}, "OPEN_ORDER")
    return fingerprint(
        {n: tx.digest(job / n) for n in sorted(files | {"state.json", "preview.json"})}
    )


def require_exited(pid):
    check(type(pid) is int and 1 < pid < 2**31, "OPEN_ORDER")
    try:
        os.kill(pid, 0)  # Existence only. Neither an expired deadline nor a free lock proves exit.
    except ProcessLookupError:
        return
    except PermissionError as error:
        raise ValueError("BUSY") from error
    raise ValueError("BUSY")


def release_fingerprint(job, controls, opaque):
    check({p.name for p in job.iterdir()} == controls | opaque, "OPEN_ORDER")
    # No source, prompt, log, model output or project index is opened.
    metadata = {}
    for name in sorted(controls | opaque):
        s = (job / name).lstat()
        check(
            stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.getuid()
            and not s.st_mode & 0o077 and s.st_size > 0
            and (name in opaque or s.st_size <= 65536),
            "OPEN_ORDER",
        )
        if name in opaque:
            metadata[name] = [s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns]
    digests = {n: tx.digest(job / n) for n in sorted(controls)}
    check(all(not mode & 0o077 for _, mode in digests.values()), "OPEN_ORDER")
    return fingerprint([metadata, digests])


def recheck_release(job, row, controls, opaque, seal):
    check(
        tx.encode(read(job / "state.json")) == tx.encode(row)
        and release_fingerprint(job, controls, opaque) == seal,
        "STALE",
    )
    check(not exists(job.parent / "active.json"), "BUSY")
    return seal


def stopped_test_digest(job, row):
    """Read-only release coordination only. No resumability, refund or migration."""
    steps, pid, frame = row.get("steps"), row.get("pid"), row.get("frame")
    staged = type(row.get("pending")) is dict and "failureStage" in row["pending"]
    step_keys = {"id", "node", "ok", "phase", "reasons", "report"}
    failure_keys = {"at", "code"}
    if staged:
        step_keys.add("failureStage")
        failure_keys.update(("stage", "elapsedMs"))
    check(
        set(row) == {"steps", "pending", "pid", "frame", "code", "deadline", "phase",
                     "repairs", "status", "updated"}
        and row["status"] == "check_usage" and row["code"] == "UNAVAILABLE"
        and row["phase"] == "test" and type(row["repairs"]) is int and row["repairs"] == 0
        and type(row["deadline"]) is int and type(row["updated"]) is int
        and 0 < row["updated"] <= time.time_ns() // 1_000_000
        and row["deadline"] > 0 and type(pid) is int and 1 < pid < 2**31
        and type(frame) is str and lab.SHA.fullmatch(frame)
        and type(steps) is list and len(steps) == 1 and type(steps[0]) is dict
        and steps[0] == row["pending"] and set(steps[0]) == step_keys
        and steps[0]["id"] == "codex" and steps[0]["phase"] == "test"
        and steps[0]["node"] == "test-1" and steps[0]["ok"] is False,
        "OPEN_ORDER",
    )
    require_exited(pid)
    controls = {"state.json", "preview.json", "test-1.request.json", "test-1.failure.json"}
    opaque = {"approved-index.json", "test-1.task.md", frame + ".files.json"}
    seal = release_fingerprint(job, controls, opaque)
    request = read(job / "test-1.request.json")
    failure = read(job / "test-1.failure.json")
    check(
        type(request) is dict and set(request) == {
            "at", "deep", "key", "maxTokens", "model", "node", "provider", "role"
        }
        and request["provider"] == "codex-cli" and request["role"] == "director"
        and request["node"] == "test-1" and type(request["key"]) is str
        and lab.SHA.fullmatch(request["key"])
        and type(failure) is dict and set(failure) == failure_keys
        and (not staged or (
            failure["stage"] == steps[0]["failureStage"]
            and failure["stage"] in ("SETUP", "SPAWN", "INIT", "THREAD", "TURN", "STREAM",
                                     "TOOL", "EXIT", "RECEIPT")
            and type(failure["elapsedMs"]) is int and 0 <= failure["elapsedMs"] < 2**53
        ))
        and failure["code"] == "UNAVAILABLE"
        and all(type(t) is str and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", t
        ) for t in [request["at"], failure["at"]])
        and request["at"] <= failure["at"],
        "OPEN_ORDER",
    )
    return recheck_release(job, row, controls, opaque, seal)


def stopped_implementation_digest(job, row):
    """Fence a stopped first implementation for a tool release only. No retry or refund."""
    def integer(value, minimum=0):
        return type(value) is int and minimum <= value < 2**53

    def sha(value):
        return type(value) is str and lab.SHA.fullmatch(value)

    steps, frame = row.get("steps"), row.get("frame")
    empty = tx.sha(b"{}")
    check(
        set(row) == {"code", "deadline", "frame", "pending", "phase", "pid", "repairs",
                     "status", "steps", "tester", "updated"}
        and row["status"] == "check_usage" and row["code"] == "LIMIT"
        and row["phase"] == "implement" and row["tester"] == "codex"
        and integer(row["repairs"]) and row["repairs"] == 0
        and integer(row["deadline"], 1) and integer(row["updated"], 1)
        and row["updated"] <= min(row["deadline"], time.time_ns() // 1_000_000)
        and sha(frame) and frame != empty and type(steps) is list and len(steps) == 2
        and all(type(step) is dict for step in steps)
        and tx.encode(steps[1]) == tx.encode(row["pending"]),
        "OPEN_ORDER",
    )
    require_exited(row["pid"])
    first, last = steps
    common = {"id", "input", "node", "ok", "output", "phase", "reasons"}
    check(
        set(first) == common | {"hash", "model", "ms"}
        and first["phase"] == "test" and first["node"] == "test-1"
        and first["id"] == "codex" and first["ok"] is True and sha(first["hash"])
        and integer(first["ms"]) and first["model"] == "gpt-6.3-astra"
        and set(last) == common | {"effort", "failureStage", "journalHint", "report"}
        and last["phase"] == "implement" and last["node"] == "implement-2"
        and last["id"] == "kimi" and last["ok"] is False and last["effort"] == "low"
        and last["failureStage"] == "STREAM" and last["journalHint"] == "COMPLETED"
        and type(last["report"]) is str and all(
            integer(step["input"], 1) and integer(step["output"], 1)
            and type(step["reasons"]) is list and all(type(r) is str for r in step["reasons"])
            for step in steps
        ),
        "OPEN_ORDER",
    )
    controls = {"state.json", "preview.json", "test-1.request.json", "test-1.receipt.json",
                "implement-2.request.json", "implement-2.failure.json"}
    opaque = {"approved-index.json", "test-1.task.md", "test-1.txt", "implement-2.task.md",
              empty + ".files.json", frame + ".files.json"}
    seal = release_fingerprint(job, controls, opaque)
    test = read(job / "test-1.request.json")
    receipt = read(job / "test-1.receipt.json")
    impl = read(job / "implement-2.request.json")
    failure = read(job / "implement-2.failure.json")
    request = {"at", "deep", "key", "model", "node", "provider", "role"}
    check(
        all(type(v) is dict for v in (test, receipt, impl, failure))
        and set(test) == request | {"maxTokens"} and set(impl) == request | {"effort"}
        and test["node"] == "test-1" and test["provider"] == "codex-cli"
        and test["role"] == "director" and test["deep"] is True
        and integer(test["maxTokens"]) and test["maxTokens"] == 24000
        and first["input"] + first["output"] <= test["maxTokens"]
        and impl["node"] == "implement-2" and impl["provider"] == "kimi-code-cli"
        and impl["role"] == "builder" and impl["deep"] is True
        and impl["model"] == "kimi-code/k3.1-pro" and impl["effort"] == last["effort"]
        and sha(impl["key"]) and sha(test["key"]) and impl["key"] != test["key"]
        and set(receipt) == {"actions", "actual", "finished", "harness", "hash", "input",
                              "key", "model", "ms", "node", "output"}
        and receipt["key"] == test["key"] and receipt["node"] == "test-1"
        and receipt["harness"] == "native-v1" and receipt["hash"] == first["hash"]
        and receipt["actual"] == receipt["model"] == test["model"] == first["model"]
        and all(integer(receipt[k]) and receipt[k] == first[k] for k in ("input", "output", "ms"))
        and set(failure) == {"at", "code", "elapsedMs", "input", "journal", "journalHint",
                              "output", "stage"}
        and failure["code"] == row["code"] and failure["stage"] == last["failureStage"]
        and failure["journal"] == "PRESENT" and failure["journalHint"] == last["journalHint"]
        and integer(failure["elapsedMs"])
        and all(integer(failure[k]) and failure[k] == last[k] for k in ("input", "output")),
        "OPEN_ORDER",
    )
    actions = receipt["actions"]
    dates = [test["at"], receipt["finished"], impl["at"], failure["at"]]
    check(
        type(actions) is dict
        and set(actions) == {"commands", "edits", "views", "plans", "tools", "failed"}
        and all(integer(n) for n in actions.values())
        and sum(actions.values()) - actions["failed"] <= 48
        and actions["failed"] <= actions["commands"] + actions["edits"] + actions["tools"]
        and all(type(t) is str and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", t
        ) for t in dates) and dates == sorted(dates),
        "OPEN_ORDER",
    )
    try:
        times = [datetime.datetime.fromisoformat(t[:-1] + "+00:00") for t in dates]
    except ValueError as error:
        raise ValueError("OPEN_ORDER") from error
    check(round(times[-1].timestamp() * 1000) <= row["updated"], "OPEN_ORDER")
    return recheck_release(job, row, controls, opaque, seal)


def idle(base, moving, *, preserve=False, release_only=False, survey_only=False, folio_only=False):
    held = {}
    check(folio_only is False or (
        folio_only is True and moving is False and preserve is True
        and survey_only is False and release_only is False), "SCOPE")
    check(not (moving and preserve), "SCOPE")
    check(not release_only or preserve and not moving, "SCOPE")
    check(
        survey_only is False
        or survey_only is True and preserve is True and moving is False and release_only is False,
        "SCOPE",
    )
    # Only the execution store belonging to this registration. No traversal of
    # feedback, prior answers, model logs or a different project's order state.
    for kind in ("orders", "engineering"):
        folder = base / kind
        if not exists(folder):
            continue
        for job in private(folder).iterdir():
            check(job.name != "active.json", "BUSY")
            if not lab.SHA.fullmatch(job.name):
                continue
            private(job)
            state = job / ("state.json" if kind == "engineering" else "result.json")
            if not exists(state):
                check(
                    exists(job / "preview.json")
                    and all(p.name in {"preview.json", "stop.json"} for p in job.iterdir()),
                    "OPEN_ORDER",
                )
                continue
            row = read(state, 2**22)
            check(isinstance(row, dict), "OPEN_ORDER")
            if (survey_only or folio_only) and kind == "engineering":
                # These observations may preserve only their specific stopped job.
                # Neither may fall back to the other kind or use the release exception.
                if row.get("status") == "check_usage":
                    check(not held, "OPEN_ORDER")
                    verify = stopped_implementation_digest if folio_only else stopped_test_digest
                    held[job.name] = verify(job, row)
                    continue
                # A reserved retry can leave an unconfirmed debit in a terminal job.
                steps = row.get("steps", [])
                check(
                    not row.get("usageIncomplete") and type(steps) is list
                    and all(type(s) is dict and not s.get("unconfirmed") for s in steps),
                    "OPEN_ORDER",
                )
            if preserve and kind == "engineering" and row.get("status") == "check_usage":
                if release_only and row.get("phase") == "test":
                    held[job.name] = stopped_test_digest(job, row)
                elif release_only and row.get("phase") == "implement" and (
                    type(row.get("pending")) is dict
                    and row["pending"].get("failureStage") == "STREAM"
                ):
                    held[job.name] = stopped_implementation_digest(job, row)
                else:
                    held[job.name] = frozen_digest(job, row)
                continue
            terminal = {"failed", "accepted", "stopped"}
            if kind == "orders":
                terminal.update({"needs_review", "timeout"})
            check(row.get("status") in terminal and not row.get("pending"), "OPEN_ORDER")
            if kind == "orders":
                if folio_only:
                    check(not row.get("usageIncomplete"), "OPEN_ORDER")
                check_order_usage(job, row)
    if moving:
        for name in (
            "records/project-roots.json",
            "research-roots.json",
            "records/research-roots.json",
        ):
            check(not exists(base / name), "LEGACY_SCOPE")
    return held


@contextlib.contextmanager
def observe(path):
    # A dry run never creates a lock file. It observes existing locks without
    # claiming an execution slot, and apply always takes exclusive locks anew.
    if not exists(path):
        yield
        return
    private(path.parent)
    check(path.is_file(), "BUSY")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
        st = os.fstat(f.fileno())
        check(
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and st.st_uid == os.getuid()
            and stat.S_IMODE(st.st_mode) == 0o600,
            "LOCK",
        )
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("BUSY") from error
        check(os.path.samestat(st, path.lstat()), "LOCK")
        yield


def runtime(key, files):
    if key == "maoe":
        return STORE
    if "local" in files:
        return LABS / key / "home/.maoe-independent"
    return None


@contextlib.contextmanager
def guard(key, ids, write, *, preserve=False, release_only=False):
    check(not release_only or not write and preserve and len(ids) == 1, "SCOPE")
    files = locations(key)
    base = runtime(key, files)
    take = tx.hold if write else observe
    with contextlib.ExitStack() as stack:
        paths = []
        if "local" in files:
            paths.append(LABS / key / ".lock")
        for name in ("master", "local"):
            if name in files:
                folder = files[name].parents[2]
                paths.extend(folder / (".lock-" + tag) for tag in ("registry", key))
        if base and exists(base / "engineering"):
            paths.append(base / "engineering/.lock-engineering")
        for path in dict.fromkeys(paths):
            stack.enter_context(take(path))
        for uid in sorted(set(ids)):
            check(UID.fullmatch(uid), "IDENTITY")
            lock = (
                lab.project_lock(uid)
                if write
                else observe(STORE / "project-locks" / (uid + ".lock"))
            )
            stack.enter_context(lock)
        # Never hold the shared claim lock across a GitHub call.
        with observe(files["pin"].parent / ".lock-claim"):
            check(files == locations(key), "STALE")
        if base:
            idle(base, len(set(ids)) > 1, preserve=preserve, release_only=release_only)
        yield files


def unique(key, root, uid, pin):
    for folder in REGISTRY.iterdir():
        if folder.name != key and lab.ID.fullmatch(folder.name):
            other = read(private(folder) / "project.json")
            check(tx.separate(root, Path(other["root"])) and uid != other["identity"], "OVERLAP")
    for path in (STORE / "git-remotes").glob("*.json"):
        if lab.ID.fullmatch(path.stem) and path.stem != key:
            other = read(path)
            check(
                other["repository"] != pin["repository"] and other["full"] != pin["full"],
                "CLOUD_DUPLICATE",
            )


def metadata(files):
    records, digests = {}, {}
    for name, path in files.items():
        record = read(path)
        digest = tx.digest(path)[0]
        check(read(path) == record, "CHANGED")
        records[name], digests[name] = record, digest
    return records, digests


def binding(key, records, moving):
    p, pin = records["master"], records["pin"]
    for row in (p, records.get("local", p)):
        check(
            "activationRequired" not in row
            or row["activationRequired"] is True
            and row["parked"] is True,
            "ACTIVATION_REQUIRED",
        )
    check(
        p["id"] == key == pin["id"]
        and type(p["parked"]) is bool
        and pin["identity"] == p["identity"]
        and UID.fullmatch(pin["git"])
        and type(pin["private"]) is bool
        and isinstance(pin["full"], str)
        and all(type(pin[k]) is int and 0 < pin[k] < 2**53 for k in ("repository", "owner")),
        "CLOUD_MISMATCH",
    )
    if "local" in records:
        local, marker = records["local"], records["binding"]
        check(
            all(local[k] == p[k] for k in ("id", "root", "identity", "include"))
            and local.get("documentIndex") == p.get("documentIndex")
            and local["references"] == []
            and type(local["parked"]) is bool
            and (p["parked"] or not local["parked"])
            and local.get("activationRequired") is p.get("activationRequired")
            and marker["id"] == key
            and marker["controller"] == str(ROOT)
            and marker["identity"] == p["identity"]
            and lab.BRANCH.fullmatch(marker["branch"])
            and lab.SHA.fullmatch(marker["version"])
            and type(marker["port"]) is int
            and 20000 <= marker["port"] < 30000,
            "LAB_MISMATCH",
        )
    link = lab.account_path(key)
    if not exists(link):
        return None
    check(not moving, "LINKED")
    check(key == "maoe" or "local" in records, "LAB_MISMATCH")
    expected = dict(
        id=key,
        controller=str(ROOT),
        identity=p["identity"],
        port=0 if key == "maoe" else records["binding"]["port"],
    )
    check(read(link) == expected, "LINK_MISMATCH")
    return tx.digest(link)[0]


def target_profile(p, pin, target, include, documents, references, activate, upgrade_index=False):
    old = Path(p["root"])
    moving = target is not None
    check(old.is_absolute() and str(old) == p["root"] and ".." not in old.parts, "SCOPE")
    check((p["id"] == "maoe") == (old == ROOT), "SCOPE")
    if moving:
        check(p["parked"] and p["id"] != "maoe" and tx.separate(old, target), "PARK_REQUIRED")
        check(not any(exists(a / ".git") for a in target.parents), "GIT_NESTED")
        check(
            all(
                tx.separate(Path(r), old) and tx.separate(Path(r), target) for r in p["references"]
            ),
            "REFERENCE",
        )
    if not moving or exists(old):
        check(
            tx.identity(old) == p["identity"] and tx.identity(old / ".git") == pin["git"],
            "OLD_IDENTITY",
        )
    root = target if moving else old
    check(
        root.is_absolute()
        and tx.separate(root, STORE)
        and tx.separate(root, LABS)
        and (root == ROOT or tx.separate(root, ROOT)),
        "OVERLAP",
    )
    uid = tx.identity(root)
    if moving:
        check(uid != p["identity"] and tx.identity(root / ".git") != pin["git"], "IDENTITY")
    nxt = dict(p, root=str(root), identity=uid)
    if upgrade_index:
        check(
            not moving
            and not activate
            and not p["parked"]
            and p["id"] != "maoe"
            and include is None
            and not documents
            and references is None,
            "SCOPE",
        )
        # Reserved document roots are safe even before a handoff exists. Only
        # add known public entry points. Never opt arbitrary reference files in.
        extra = {"docs", "specs", "README.md", "HANDOFF.md", "AGENTS.md", "DESIGN.md"}
        for name in (
            "config",
            "pnpm-lock.yaml",
            "package-lock.json",
            "yarn.lock",
            "package.json",
            "tsconfig.json",
            "assets",
            "public",
            "static",
            "images",
            "resources",
        ):
            if not exists(root / name):
                continue
            if name == "config" and name not in p["include"]:
                # A generic config/ can contain exclusively private settings.
                # Reuse the exact public entry selector, without opening them.
                public = tx.node(
                    "import {publicIndex} from './web/project-proof.mjs';"
                    "import {readFileSync} from 'node:fs';"
                    "console.log(JSON.stringify(await publicIndex(JSON.parse(readFileSync(0)))))",
                    str(root),
                )
                check(type(public) is bool, "VERIFY")
                if not public:
                    continue
            extra.add(name)
        nxt["include"] = sorted(set(p["include"]) | extra)
        nxt.setdefault("documentIndex", dict(version=1, references=[]))
    if activate:
        check(p["parked"], "PARK_REQUIRED")
        nxt["parked"] = False
        nxt.pop("activationRequired", None)
    if include is not None:
        nxt["include"] = sorted(include)
    if documents:
        nxt["documentIndex"] = dict(version=1, references=sorted(references or []))
    check(upgrade_index or nxt != p, "UNCHANGED")
    if nxt["parked"]:
        nxt["activationRequired"] = True
    if "documentIndex" not in nxt:
        added = set(nxt["include"]) - set(p["include"])
        check(not any(s.lower() in {"references", "specs"} for s in added), "DOCUMENT_POLICY")
    return nxt


def inspect(key, files, **options):
    records, meta = metadata(files)
    p, pin = records["master"], records["pin"]
    moving = options["target"] is not None
    link = binding(key, records, moving or options["activate"])
    nxt = target_profile(p, pin, **options)
    unique(key, Path(nxt["root"]), nxt["identity"], pin)
    names = [name for name in ("master", "local") if name in files]
    stores = [
        dict(dir=str(private(files[name].parent / "versions")), profile=records[name])
        for name in names
    ]
    info = node(
        "inspectMigration",
        dict(next=nxt, pin=pin, stores=stores, preserveScope=options.get("upgrade_index", False)),
    )
    git, proof = info["git"], info["proof"]
    # Exact read-only image entries are selected by the host adapter from
    # already scoped source. Seal them in the same approval as their hashes.
    if "imageGrants" in info:
        check(options.get("upgrade_index") and "local" in files, "SCOPE")
        include = info["imageGrants"]
        check(
            isinstance(include, list)
            and len(include) <= 48
            and set(nxt["include"]).issubset(include)
            and all(
                path.count("/") == 1 and any(f["path"] == path for f in proof["files"])
                for path in set(include) - set(nxt["include"])
            ),
            "SCOPE",
        )
        nxt["include"] = include
    check((git["identity"] != pin["git"]) == moving, "GIT_INVALID")
    if options["activate"]:
        check(proof["version"] == p["version"], "CHANGED")
    old = p["identity"]
    plan = dict(
        schema=1,
        id=key,
        old=old,
        meta=meta,
        link=link,
        next=nxt,
        git=git,
        pin=pin,
        controller=tx.identity(ROOT),
        sourceGit=info["sourceGit"],
        version=proof["version"],
        history=fingerprint(info["archives"]),
        count=len(proof["files"]),
        moving=moving,
        activate=options["activate"],
    )
    if options.get("upgrade_index"):
        check("local" in files and not records["local"]["parked"], "LAB_MISMATCH")
        plan["held"] = idle(runtime(key, files), False, preserve=True)
    proposed(plan, records, timestamp())
    check(meta == metadata(files)[1] and locations(key) == files, "CHANGED")
    return plan, records, dict(zip(names, info["archives"])), proof


def versions(files, archives, snapshot):
    def store(path, value, limit):
        if not exists(path):
            # Same-directory exclusive rename cannot replace a competing file.
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                source = Path(tmp) / "record"
                tx.durable(source, data(value))
                tx.exclusive_move(source, path)
        check(read(path, limit) == value, "HISTORY")

    for name, archive in archives.items():
        folder = private(files[name].parent / "versions")
        for version, policy in archive["scopes"].items():
            check(lab.SHA.fullmatch(version), "HISTORY")
            store(folder / (version + ".scope.json"), policy, 65536)
        store(folder / (snapshot["version"] + ".json"), snapshot, 8 * 1024 * 1024)


def suspended(record):
    # The ordinary intake restore command cannot publish half-installed state.
    body = data(dict(record, parked=True, activationRequired=True))
    check(len(body) <= 65536, "LIMIT")
    return body


def proposed(plan, records, checked):
    nxt, result = plan["next"], {}
    for name, record in records.items():
        if name == "pin":
            row = dict(record, identity=nxt["identity"], git=plan["git"]["identity"])
        elif name == "binding":
            row = dict(record, identity=nxt["identity"], version=plan["version"])
        else:
            suspended(record)
            row = dict(
                record,
                checked=checked,
                version=plan["version"],
                parked=nxt["parked"],
                root=nxt["root"],
                identity=nxt["identity"],
                include=nxt["include"],
            )
            if "documentIndex" in nxt:
                row["documentIndex"] = nxt["documentIndex"]
            if plan["activate"]:
                row.pop("activationRequired", None)
            elif nxt["parked"]:
                row["activationRequired"] = True
            if row["version"] != record["version"]:
                row["previous"] = record["version"]
        # Re-use the exact bytes when no changes are needed (especially the pin).
        if record != row:
            result[name] = data(row)
            check(len(result[name]) <= 65536, "LIMIT")
    return result


def journal_path(key):
    for folder in (JOURNALS, JOURNALS / key):
        if exists(folder):
            private(folder)
    return JOURNALS / key / "pending"


def journal_start(plan, before, checked):
    folder = private(private(JOURNALS, True) / plan["id"], True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        draft = private(Path(tmp) / "draft", True)
        for name, payload in before.items():
            check(tx.sha(payload) == plan["meta"][name], "STALE")
            tx.durable(draft / name, payload)
        tx.durable(draft / "plan.json", data(dict(plan=plan, checked=checked)))
        tx.exclusive_move(draft, folder / "pending")
    return folder / "pending"


def finish(journal, state):
    tx.exclusive_move(journal, journal.parent / (state + "-" + uuid.uuid4().hex))


def switch(files, name, before, after):
    if before == after:
        check(tx.digest(files[name])[0] == tx.sha(before), "STALE")
        return
    if name == "pin":
        with tx.hold(files["pin"].parent / ".lock-claim"):
            pin = json.loads(after)
            # Pin writes never change repository ownership or visibility.
            for path in files["pin"].parent.glob("*.json"):
                if path != files["pin"] and lab.ID.fullmatch(path.stem):
                    check(read(path)["repository"] != pin["repository"], "CLOUD_DUPLICATE")
            tx.replace(files[name], before, after)
    else:
        tx.replace(files[name], before, after)


def revert(files, journal, plan, checked):
    for name in files:
        check(tx.digest(journal / name)[0] == plan["meta"][name], "RECOVERY_RECORD")
    before = {k: (journal / k).read_bytes() for k in files}
    check({k: tx.sha(b) for k, b in before.items()} == plan["meta"], "RECOVERY_RECORD")
    records = {k: json.loads(b) for k, b in before.items()}
    after = {**before, **proposed(plan, records, checked)}
    paused = suspended(records["master"])
    # Publication can precede a crash by one instruction. Do not roll back
    # a fully installed registration visible to subsequent callers.
    if tx.digest(files["master"])[0] == tx.sha(after["master"]):
        check(
            all(tx.digest(path)[0] == tx.sha(after[name]) for name, path in files.items()),
            "RECOVERY_CONFLICT",
        )
        finish(journal, "complete")
        return False
    if not records["master"]["parked"]:
        old = Path(records["master"]["root"])
        check(
            tx.identity(old) == plan["old"] and tx.identity(old / ".git") == plan["pin"]["git"],
            "RECOVERY_SOURCE",
        )
    current = {}
    for name, path in files.items():
        valid = [before[name], after[name]]
        if name in ("master", "local"):
            valid.append(suspended(records[name]))
        digest = tx.digest(path)[0]
        check(digest in [tx.sha(b) for b in valid], "RECOVERY_CONFLICT")
        current[name] = next(b for b in valid if tx.sha(b) == digest)
    switch(files, "master", current["master"], paused)
    for name in reversed(files):
        if name != "master":
            switch(files, name, current[name], before[name])
    switch(files, "master", paused, before["master"])
    finish(journal, "rolled-back")
    return True


def recover(key, receipt):
    check(lab.ID.fullmatch(key) and lab.SHA.fullmatch(receipt), "INPUT")
    locations(key)
    journal = private(journal_path(key))
    row = read(journal / "plan.json", 2**20)
    plan = row["plan"]
    check(
        plan["id"] == key
        and plan["controller"] == tx.identity(ROOT)
        and fingerprint(plan) == receipt,
        "RECOVERY_RECORD",
    )
    with guard(
        key, [plan["old"], plan["next"]["identity"]], True, preserve="held" in plan
    ) as files:
        if "held" in plan:
            check(idle(runtime(key, files), False, preserve=True) == plan["held"], "STALE")
        check(read(private(journal) / "plan.json", 2**20) == row, "STALE")
        rolled_back = revert(files, journal, plan, row["checked"])
    return dict(rolledBack=rolled_back, committed=not rolled_back, approval=receipt)


def apply(key, files, options, plan, records, archives, snapshot):
    cloud_request = {k: plan[k] for k in ("next", "pin", "git")}
    cloud(cloud_request)
    check(plan == inspect(key, files, **options)[0], "STALE")
    checked = timestamp()
    before = {k: p.read_bytes() for k, p in files.items()}
    after = {**before, **proposed(plan, records, checked)}
    paused = suspended(records["master"])
    journal = journal_start(plan, before, checked)
    try:
        # Publish the owner profile last. A terminated writer leaves the project
        # parked and a self-contained recovery record, never a new account link.
        switch(files, "master", before["master"], paused)
        installed = dict(after, master=paused)
        if "local" in files:
            installed["local"] = suspended(records["local"])
        for name in ("local", "pin", "binding"):
            if name in files:
                switch(files, name, before[name], installed[name])
        versions(files, archives, snapshot)
        cloud(cloud_request)
        base = runtime(key, files)
        if base:
            held = idle(base, plan["moving"], preserve="held" in plan)
            check(held == plan.get("held", {}), "STALE")
        nxt = plan["next"]
        unique(key, Path(nxt["root"]), nxt["identity"], plan["pin"])
        restricted = plan["moving"] or plan["activate"]
        check(
            files == locations(key) and binding(key, records, restricted) == plan["link"], "STALE"
        )
        stores = [dict(dir=str(files[n].parent / "versions"), profile=records[n]) for n in archives]
        fresh = node(
            "inspectMigration", dict(**cloud_request, stores=stores, preserveScope="held" in plan)
        )
        check(
            fresh["git"] == plan["git"]
            and fresh["proof"] == snapshot
            and fresh["sourceGit"] == plan["sourceGit"]
            and fingerprint(fresh["archives"]) == plan["history"],
            "CHANGED",
        )
        check(all(tx.digest(files[k])[0] == tx.sha(v) for k, v in installed.items()), "CHANGED")
        if "local" in files:
            switch(files, "local", installed["local"], after["local"])
        switch(files, "master", paused, after["master"])
    except BaseException:
        revert(files, journal, plan, checked)
        raise
    finish(journal, "complete")


def migrate(
    key,
    *,
    include=None,
    documents=False,
    references=None,
    target=None,
    activate=False,
    upgrade_index=False,
    approval=None,
):
    check(approval is None or lab.SHA.fullmatch(approval), "INPUT")
    check(target is None or target.is_absolute(), "INPUT")
    check(documents or references is None, "INPUT")
    check(
        int(activate)
        + int(target is not None)
        + int(include is not None or documents)
        + int(upgrade_index)
        == 1,
        "INPUT",
    )
    first = read(locations(key)["master"])
    ids = [first["identity"], tx.identity(target) if target is not None else first["identity"]]
    options = dict(
        include=include,
        documents=documents,
        references=references,
        target=target,
        activate=activate,
        upgrade_index=upgrade_index,
    )
    with guard(key, ids, approval is not None, preserve=upgrade_index) as files:
        check(not exists(journal_path(key)), "RECOVERY_REQUIRED")
        plan, records, archives, snapshot = inspect(key, files, **options)
        check([plan["old"], plan["next"]["identity"]] == ids, "STALE")
        ticket = fingerprint(plan)
        result = dict(
            approval=ticket,
            changed=False,
            version=plan["version"],
            count=plan["count"],
            parked=plan["next"]["parked"],
            activationRequired=plan["next"].get("activationRequired", False),
            lab="local" in files,
            operation="activate" if activate else "root" if target is not None else "scope",
            diff={k: v["diff"] for k, v in archives.items()},
        )
        if approval is None:
            if upgrade_index:
                result.update(operation="upgrade-index", frozen=len(plan["held"]))
                result["importedImages"] = sum(
                    "/" in name and name not in first["include"] for name in plan["next"]["include"]
                )
            return result
        check(approval == ticket, "STALE")
        apply(key, files, options, plan, records, archives, snapshot)
        return dict(result, changed=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("id")
    parser.add_argument("--include", nargs="+", help="complete replacement of top-level scope")
    parser.add_argument("--documents", action="store_true")
    parser.add_argument("--reference", action="append", dest="references")
    parser.add_argument("--root", type=Path, dest="target")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument(
        "--upgrade-index",
        action="store_true",
        help="同目录补公开入口、文档索引与适配器静态导入图片，保留过期待核账单",
    )
    button = parser.add_mutually_exclusive_group()
    button.add_argument("--apply", dest="approval")
    button.add_argument("--recover")
    args = vars(parser.parse_args())
    key, receipt = args.pop("id"), args.pop("recover")
    try:
        if receipt is not None:
            check(not any(args.values()), "INPUT")
            result = recover(key, receipt)
        else:
            result = migrate(key, **args)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        code = str(e) if type(e) is ValueError else ""
        print(json.dumps({"error": code if re.fullmatch("[A-Z_]{2,48}", code) else "REFUSED"}))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
