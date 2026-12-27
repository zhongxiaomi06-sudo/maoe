"""Read-only engineering checkpoints. No prompt, output, log or application file reads."""

import argparse
import contextlib
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab  # noqa: E402 - only the co-located controller is trusted

CALLS = ("test", "implement", "review")
LOCAL = ("tests", "ui", "structure", "types", "package", "accept")
PHASES = (*CALLS, "validate", "package")
STATES = (
    "running",
    "check_usage",
    "interrupted",
    "stopped",
    "failed",
    "blocked",
    "needs_review",
    "accepted",
)
CODES = (
    "UNAVAILABLE",
    "LIMIT",
    "TIMEOUT",
    "CANCELLED",
    "CHECK_USAGE",
    "NO_RECEIPT",
    "TEST_PROTOCOL",
    "TEST_BYTES",
    "REVIEW_PROTOCOL",
    "TEST_ENVIRONMENT",
    "UI_ENVIRONMENT",
    "TEST_TARGET",
    "TEST_EVIDENCE",
    "PROJECT_INCOMPLETE",
    "REPAIR_LIMIT",
    "NO_ROUTE",
    "BUSY",
    "BUDGET",
    "PROTOCOL",
    "SCOPE",
    "CHANGED",
    "WITHDRAWN",
    "CLOUD_UNREACHABLE",
    "CLOUD_UNAVAILABLE",
    "CLOUD_AUTH",
    "ROUTING_POLICY",
    "BASELINE_GREEN",
    "BASELINE_TYPES",
    "BASELINE_EVIDENCE",
    "BASELINE_RUNTIME",
    "BASELINE_SCOPE",
    "BASELINE_LAYOUT",
    "BASELINE_CHANGED",
)


def require(ok):
    if not ok:
        raise ValueError()


def number(n, minimum=0):
    return type(n) is int and minimum <= n < 2**53


@contextlib.contextmanager
def local_git():
    # lab.git runs local object/index queries. Disable inherited repositories, hooks,
    # fsmonitor, index refresh, credential prompts and network/lazy fetch.
    previous = os.environ.copy()
    try:
        os.environ.clear()
        os.environ.update(
            PATH="/usr/bin:/bin",
            HOME=previous.get("HOME", "/dev/null"),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_ALLOW_PROTOCOL="",
            GIT_OPTIONAL_LOCKS="0",
            GIT_NO_LAZY_FETCH="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_CONFIG_COUNT="2",
            GIT_CONFIG_KEY_0="core.fsmonitor",
            GIT_CONFIG_VALUE_0="false",
            GIT_CONFIG_KEY_1="core.hooksPath",
            GIT_CONFIG_VALUE_1=os.devnull,
        )
        yield
    finally:
        os.environ.clear()
        os.environ.update(previous)


@contextlib.contextmanager
def opened(parent, name, *, directory=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
        if not directory:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 65536)
        yield fd
    finally:
        os.close(fd)


def unique_fields(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def read(parent, name, *, optional=False, strict=False, with_hash=False):
    try:
        with opened(parent, name) as fd:
            info = os.fstat(fd)
            if strict and name in ("intent.json", "receipt.json"):
                require(stat.S_IMODE(info.st_mode) == 0o600)
                require(0 < info.st_size <= (1024 if name == "intent.json" else 65536))
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(65537)
            require(len(raw) == os.fstat(fd).st_size <= 65536)
            obj = json.loads(
                raw.decode("utf-8"), object_pairs_hook=unique_fields if strict else None
            )
            require(isinstance(obj, dict))
            if strict and name in ("intent.json", "receipt.json"):
                require(
                    json.dumps(
                        obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                    ).encode()
                    == raw
                )
                require(info.st_ctime_ns == os.fstat(fd).st_ctime_ns)
            if with_hash:
                identity = (info.st_dev, info.st_ino, info.st_ctime_ns)
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                require(identity == (current.st_dev, current.st_ino, current.st_ctime_ns))
                return obj, hashlib.sha256(raw).hexdigest(), identity
            return obj
    except FileNotFoundError:
        if not optional:
            raise
        return None


def live(pid):
    require(number(pid, 1) and pid < 2**31)
    try:
        os.kill(pid, 0)  # Existence probe only. No signal and no command line inspection.
    except ProcessLookupError:
        return False
    return True


def has_meter(job, step):
    # Compare ledger metadata only. Never open prompts, output, files or logs.
    # This is not full receipt replay and is not authority to resume an order.
    if not (
        lab.SHA.fullmatch(step.get("hash", ""))
        and number(step.get("ms"))
        and number(step.get("input"), 1)
        and number(step.get("output"), 1)
    ):
        return False
    node = step["node"]
    receipt = read(job, node + ".receipt.json", optional=True)
    request = read(job, node + ".request.json", optional=True)
    provider, harness = (
        ("kimi-code-cli", "kimi-code") if step["id"] == "kimi" else ("codex-cli", "native-v1")
    )
    return bool(
        request
        and receipt
        and request.get("node") == node
        and request.get("provider") == provider
        and receipt.get("harness") == harness
        and lab.SHA.fullmatch(receipt.get("key", ""))
        and request.get("key") == receipt["key"]
        and isinstance(step.get("model"), str)
        and step["model"]
        and request.get("model") == receipt.get("model")
        and receipt.get("model")
        and receipt.get("actual") == step["model"]
        and all(
            type(receipt.get(k)) is type(step[k]) and receipt[k] == step[k]
            for k in ("node", "hash", "ms", "input", "output")
        )
    )


def summarize(job, state):
    status, phase, steps = state["status"], state["phase"], state["steps"]
    require(status in STATES and phase in PHASES and isinstance(steps, list) and len(steps) <= 64)
    require(number(state["repairs"]) and state["repairs"] <= 64)
    out = dict(
        status=status,
        phase=phase,
        repairs=state["repairs"],
        metered=dict.fromkeys(CALLS, 0),
        tests=dict(passed=0, failed=0),
        reviews=dict(approved=0, rejected=0),
    )
    if "code" in state:
        code = state["code"]
        require(isinstance(code, str))
        out["code"] = code if code in CODES else "OTHER"
    if "baseline" in state:
        base = state["baseline"]
        require(
            base["kind"] == "assertion"
            and lab.SHA.fullmatch(base["testHash"])
            and number(base["tests"], 1)
            and number(base["failures"], 1)
            and base["failures"] <= base["tests"]
        )
        out["baseline"] = dict(kind="assertion", tests=base["tests"], failures=base["failures"])

    pending = state.get("pending")
    if pending is not None:
        require(
            steps
            and phase in CALLS
            and pending["phase"] == phase
            and all(pending[k] == steps[-1][k] for k in ("node", "id", "phase"))
        )
        out["pending"] = phase
    if status == "running":
        out["pidLive"] = live(state["pid"])
        if not out["pidLive"]:
            out["status"] = "check_usage" if pending else "interrupted"
    if status == "check_usage":
        require(pending is not None)

    # The prior retry marker and its unconfirmed node represent ONE reservation.
    unresolved = set()
    if status == "check_usage":
        unresolved.add(pending["node"])
    if "reservedRetry" in state:
        unresolved.add(state["reservedRetry"]["node"])
    nodes = set()
    writer = None
    tested = approved = False
    for index, step in enumerate(steps, 1):
        stage = step["phase"]
        require(type(step["ok"]) is bool)
        if stage in LOCAL:
            require("node" not in step and "id" not in step)
            if stage == "tests":
                tested = step["ok"]
                out["tests"]["passed" if tested else "failed"] += 1
            elif not step["ok"]:
                tested = False
            continue
        require(
            stage in CALLS
            and step["id"] in ("kimi", "codex")
            and step["node"] == f"{stage}-{index}"
        )
        node = step["node"]
        nodes.add(node)
        if stage == "implement":
            writer, tested, approved = None, False, False
        if step.get("unconfirmed") is True or node in unresolved:
            unresolved.add(node)
        elif has_meter(job, step):
            out["metered"][stage] += 1
            if stage == "implement" and step["ok"]:
                writer = step["id"]
            if stage == "review":
                approved = step["ok"] and writer is not None and step["id"] != writer
                if approved:
                    out["reviews"]["approved"] += 1
                elif not step["ok"] and step.get("report"):
                    out["reviews"]["rejected"] += 1
        elif not (index == len(steps) and pending and out["status"] == "running"):
            unresolved.add(node)
    require(unresolved.issubset(nodes))
    out["incompleteCalls"] = len(unresolved)
    if status in ("accepted", "needs_review"):
        tail = ["review", "package"] + (["accept"] if status == "accepted" else [])
        require(
            not pending
            and tested
            and approved
            and out["metered"]["implement"]
            and [s["phase"] for s in steps[-len(tail) :] if s["ok"]] == tail
        )
    return out


# Fixed vocabulary only. A plan is a suggestion about the next evidence
# needed, never authority to call a provider, repeat work or change the ledger.
FORBIDDEN = ("DISPATCH", "RETRY", "RELEASE_USAGE", "EDIT_ORDER", "AUTO_ACCEPT", "PUBLISH")


def advice(diagnosis, next_step, *requires, mode="WAIT", forbid="EXECUTE"):
    return dict(
        diagnosis=diagnosis, mode=mode, next=next_step, requires=requires, forbidden=[forbid]
    )


def failure_pair(spec, state):
    # --audit-failures only accepts an archived, anonymous one-module pair.
    # Full receipt and frozen-frame authentication remains with the host.
    steps = state["steps"]
    return (
        state["phase"] == "validate"
        and state["repairs"] == spec.get("maxRepairs") == 1
        and state.get("author") == "kimi"
        and state.get("tester") == "codex"
        and not spec.get("ui")
        and all(isinstance(spec.get(k), list) and len(spec[k]) == 1 for k in ("files", "tests"))
        and [s["phase"] for s in steps] == ["test", "implement", "tests", "implement", "tests"]
        and [s["ok"] for s in steps] == [True, False, False, False, False]
        and steps[0]["id"] == "codex"
        and steps[1]["id"] == steps[3]["id"] == "kimi"
    )


def propose(row, spec, state, stopped):
    status, code = row["status"], row.get("code", "")
    if status == "running":
        return advice("IN_FLIGHT", "WAIT_SLOT", "IDLE_LOCKS", "FINAL_CHECKPOINT")
    if status == "check_usage" or row.get("incompleteCalls") or row.get("pending"):
        return advice(
            "UNKNOWN_USAGE", "RECONCILE_RECEIPTS", "VERIFIED_USAGE", "PRESERVE_RESERVATIONS"
        )
    if stopped or status == "stopped" or code in ("CANCELLED", "WITHDRAWN"):
        return advice("CANCELLED", "HOLD", "SEPARATE_APPROVAL")
    if status == "preview":
        return advice(
            "PREVIEW",
            "--audit-route",
            "UNSTARTED_ORDER",
            "MATCHED_BASELINE",
            "IDLE_LOCKS",
            mode="READ_ONLY",
            forbid="RESERVE_ROUTE",
        )
    if code in ("CHANGED", "SCOPE", "BASELINE_CHANGED", "BASELINE_SCOPE"):
        return advice(code, "RECHECK_BINDING", "MATCHED_BASELINE", "MATCHED_SCOPE")
    if code in (
        "NO_ROUTE",
        "ROUTING_POLICY",
        "BUDGET",
        "BUSY",
        "LIMIT",
        "UNAVAILABLE",
        "CLOUD_UNREACHABLE",
        "CLOUD_AUTH",
        "CLOUD_UNAVAILABLE",
    ):
        return advice(code, "CHECK_ROUTE_POLICY", "KNOWN_QUOTA", "AUTHORIZED_ROUTE", "IDLE_LOCKS")
    if code.startswith("BASELINE_"):
        return advice(code, "REVIEW_BASELINE", "FROZEN_TESTS", "ORIGINAL_ASSERTION_FAILURE")
    if code in ("TIMEOUT", "TEST_ENVIRONMENT", "UI_ENVIRONMENT"):
        return advice(code, "CHECK_ENVIRONMENT", "VALID_DEADLINE", "ISOLATED_HOST")
    if code in ("TEST_TARGET", "TEST_EVIDENCE", "PROJECT_INCOMPLETE", "REVIEW_PROTOCOL"):
        return advice(code, "REVIEW_EVIDENCE", "VALID_CONTRACT", "INDEPENDENT_REVIEW")

    steps = state["steps"]
    archived = (
        status == "failed"
        and not state.get("bundle")
        and not state.get("reservedRetry")
        and spec.get("sourceMode") == "contract"
        and spec.get("context") == []
    )
    if code in ("TEST_BYTES", "TEST_PROTOCOL", "PROTOCOL") and state["phase"] == "test":
        if archived and len(steps) == 1 and row["metered"]["test"] == 1 and not steps[0]["ok"]:
            return advice(
                code,
                "--audit-test",
                "MATCHED_SCOPE",
                "ORIGINAL_RECEIPT",
                mode="READ_ONLY",
                forbid="EXECUTE_TEST",
            )
        return advice(code, "REVIEW_TEST_RECEIPT", "ORIGINAL_RECEIPT")
    if code == "REPAIR_LIMIT":
        if archived and failure_pair(spec, state):
            return advice(
                code,
                "--audit-failures",
                "IDLE_LOCKS",
                "FROZEN_FRAMES",
                "ISOLATED_HOST",
                mode="OFFLINE",
                forbid="NEW_REPAIR",
            )
        return advice(
            code,
            "REVIEW_VETO" if row["reviews"]["rejected"] else "REVIEW_FAILURE",
            "INDEPENDENT_REVIEW",
            "PRESERVE_REPAIR_LIMIT",
        )
    if not code and status in ("accepted", "needs_review") and row["phase"] == "package":
        # Existing scoped tests are the only alternative to a metered test phase.
        existing = (
            spec.get("sourceMode") == "scoped"
            and isinstance(spec.get("tests"), list)
            and spec["tests"]
            and isinstance(spec.get("context"), list)
            and all(t in spec["context"] for t in spec["tests"])
        )
        if not existing and not (
            row["metered"]["test"] == 1 and steps[0]["phase"] == "test" and steps[0]["ok"]
        ):
            return advice("UNKNOWN_USAGE", "RECONCILE_RECEIPTS", "VERIFIED_USAGE")
        if status == "needs_review":
            return advice(
                "NEEDS_REVIEW", "REVIEW_DELIVERY", "MATCHED_BASELINE", "INDEPENDENT_SIGNOFF"
            )
        if row["scope"] == "patch":
            # Mirror the installed adapter's ID check for suggestions only.
            # A similarly named directory in an unrelated project is not a card.
            card = re.fullmatch(r"card_[0-9]{1,26}_ext", spec.get("project", ""))
            local = spec.get("local") if card else None
            if isinstance(local, list) and any(
                isinstance(path, str) and path.startswith("opencard/src/") for path in local
            ):
                # Source selection is only a hint. The owner must prove actual changes
                # against a separate composition before the compiler is allowed to run.
                only_card = all(
                    isinstance(path, str) and path.startswith("opencard/src/") for path in local
                )
                return advice(
                    "ACCEPTED_PATCH",
                    "--verify-face" if only_card else "REVIEW_SURFACES",
                    "CONFIRMED_COMPOSITION",
                    "VERIFY_CHANGED_SURFACES",
                    "MATCHED_BASELINE",
                    "IDLE_LOCKS",
                    "FROZEN_TESTS",
                    "PACKAGE_PERMISSION",
                )
            return advice(
                "ACCEPTED_PATCH",
                "--verify-host",
                "CONFIRMED_HOST_INPUT",
                "CONFIRMED_SEAL",
                "MATCHED_BASELINE",
                "IDLE_LOCKS",
                "FROZEN_TESTS",
                "OFFLINE_PERMISSION",
                mode="OFFLINE",
                forbid="ASSUME_PROJECT_ACCEPTANCE",
            )
        return advice(
            "ACCEPTED_PROJECT", "CHECK_NATIVE_EVIDENCE", "MATCHED_CANDIDATE", "DEVICE_PROOF"
        )
    return advice("UNKNOWN", "HOLD", "KNOWN_STATUS", "VERIFIED_USAGE")


PROBE_FAILURES = (
    "BASELINE_GREEN",
    "BASELINE_LAYOUT",
    "BASELINE_TYPES",
    "BASELINE_EVIDENCE",
    "BASELINE_SCOPE",
    "BASELINE_RUNTIME",
    "BASELINE_CHANGED",
    "TEST_ENVIRONMENT",
    "PROBE_NO_REPORT",
    "PROBE_STDERR",
    "PROBE_INCOMPLETE",
    "PROBE_MIXED",
    "PROBE_RUNTIME",
    "PROBE_TEST_SYNTAX",
    "PROBE_TARGET_SYNTAX",
    "PROBE_NOT_LOADED",
)


def probe_advice(root, meta, state, plan):
    # The receipt hash covers the complete answer. testHash covers only its
    # decoded test, which is never opened here. Compare both metadata links.
    if plan["mode"] == "WAIT":
        return plan
    name, spec = meta["approval"], meta["spec"]
    prefix = "test-probe-" + name

    def pair():
        return tuple(
            read(root, prefix + suffix, optional=True, strict=True)
            for suffix in (".once.json", ".result.json")
        )

    try:
        grant, result = pair()
        if grant is None and result is None:
            return plan
        require(
            plan["next"] == "--audit-test"
            and state["code"] in ("TEST_BYTES", "TEST_PROTOCOL")
            and state["repairs"] == 0
            and not any(state.get(k) for k in ("tester", "author", "baseline", "continuation"))
            and spec.get("acceptance") == "patch"
            and isinstance(spec.get("red"), dict)
            and spec["red"]
            and not spec.get("ui")
            and all(
                isinstance(spec.get(k), list) and len(spec[k]) == 1
                for k in ("files", "local", "tests")
            )
        )
        step = state["steps"][0]
        require(
            grant is not None
            and set(grant) == {"approval", "hash", "testHash", "bytes", "at"}
            and grant["approval"] == name
            and grant["hash"] == step["hash"]
            and lab.SHA.fullmatch(grant["testHash"])
            and number(grant["at"], meta["at"])
            and number(grant["bytes"], 8001)
            and grant["bytes"] <= 20000
        )
        if "testIssue" in step:
            require(step["testIssue"] == dict(reason="BYTES", bytes=grant["bytes"], limit=8000))

        evidence = dict(consumed=True, frozen=False)
        diagnosis, action = "PROBE_CONSUMED", "REVIEW_PROBE"
        if result is not None:
            keys = {
                "approval",
                "testHash",
                "bytes",
                "status",
                "consumed",
                "authorized",
                "accepted",
                "frozen",
                "modelCalls",
            }
            require(
                result["approval"] == name
                and result["testHash"] == grant["testHash"]
                and number(result["bytes"])
                and result["bytes"] == grant["bytes"]
                and result["consumed"] is True
                and result["frozen"] is False
                and result["authorized"] is False
                and result["accepted"] is False
                and number(result["modelCalls"])
                and result["modelCalls"] == 0
            )
            if result["status"] == "blocked":
                require(set(result) == keys | {"reason"} and result["reason"] in PROBE_FAILURES)
                diagnosis = "PROBE_BLOCKED"
                evidence.update(reason=result["reason"])
            else:
                require(
                    set(result) == keys | {"kind", "tests", "failures"}
                    and result["status"] == "reproduced"
                    and result["kind"] == "assertion"
                    and number(result["tests"], 1)
                    and number(result["failures"], 1)
                    and result["failures"] <= result["tests"] <= 64
                )
                diagnosis, action = "PROBE_ASSERTION", "INDEPENDENT_EVALUATION"
                evidence.update(tests=result["tests"], failures=result["failures"])
        require(json.dumps((grant, result)) == json.dumps(pair()))
        proposal = advice(diagnosis, action, "ORIGINAL_RECEIPT", "SEPARATE_APPROVAL")
        proposal["probe"] = evidence
    except Exception:
        proposal = advice("PROBE_UNVERIFIED", "HOLD", "VERIFIED_PROBE_METADATA")
    proposal["forbidden"].extend(["REPEAT_PROBE", "FREEZE_TEST"])
    return proposal


def host_frames(row, *, observed):
    fields = {"ok", "code", "actions", "frames", "directory"}
    require(set(row) == (fields | {"claim"} if observed else fields))
    frames, n = row["frames"], row["actions"]
    require(
        isinstance(frames, list) and len(frames) == 2 and all(lab.SHA.fullmatch(h) for h in frames)
    )
    require(number(n, 1) and n <= 8)
    if not observed:
        return
    claim = row["claim"]
    require(frames[0] != frames[1] and claim["ready"] is True)
    if "trend" in claim:
        require(
            set(claim) == {"ready", "trend"}
            and claim["trend"] in (["up", "down"], ["up", "down", "up"])
            and len(claim["trend"]) == n + 1
        )
    else:
        require(
            set(claim) == {"ready", "absentBefore", "visibleAfter"}
            and claim["absentBefore"] is True
            and claim["visibleAfter"] is True
        )


def check_comparison(attempt):
    # Same landing, separate graphics observation. It can never replace the
    # primary blocked result, change acceptance, or authorize another touch.
    observation = attempt["observation"]
    for sample in (attempt["interaction"], observation):
        require(
            set(sample) <= {"ok", "code", "startedInput", "diagnostic"}
            and sample["ok"] is False
            and sample["code"] == "SCRIPT"
            and sample["startedInput"] is False
        )
    diagnostic = observation["diagnostic"]
    failure = diagnostic["failure"]
    contexts = failure["contexts"]
    require(
        diagnostic["untrusted"] is True
        and isinstance(contexts, list)
        and "webgl2" in contexts
        and len(set(contexts)) == len(contexts)
        and set(contexts) <= {"2d", "webgl", "webgl2"}
        and failure["program"]["link"] in ("FAILED", "MIXED")
    )
    comparison = attempt["comparison"]
    require(isinstance(comparison, dict))
    result = dict(comparison)
    require(result.pop("graphics") == "webgl1" and result.pop("observationOnly") is True)
    check_interaction(result)


def check_interaction(result):
    require(type(result["ok"]) is bool and re.fullmatch("[A-Z][A-Z0-9_]{1,48}", result["code"]))
    if result["ok"] or result["code"] == "UNCHANGED":
        require(result["code"] == ("OBSERVED" if result["ok"] else "UNCHANGED"))
        host_frames(result, observed=result["ok"])
    else:
        require(
            set(result) <= {"ok", "code", "startedInput", "diagnostic"}
            and result["code"] not in ("OBSERVED", "DIAGNOSTIC", "REPLAY", "OK")
            and type(result.get("startedInput", False)) is bool
        )
        if "diagnostic" in result:
            require(result["diagnostic"]["untrusted"] is True)


def historical_host(report, job_path):
    # Validate the landing digest, never follow an output directory from a receipt.
    denied = ("accepted", "canAccept", "platform", "device")
    require(set(report) == {*denied, "scope", "plan", "seal", "status", "code", "attempts"})
    require(report["scope"] == "landing" and all(report[k] is False for k in denied))
    require(lab.SHA.fullmatch(report["plan"]) and lab.SHA.fullmatch(report["seal"]))
    status, code, attempts = report["status"], report["code"], report["attempts"]
    require(isinstance(attempts, list) and 1 <= len(attempts) <= 2)
    require(re.fullmatch("[A-Z][A-Z0-9_]{1,48}", code))
    for i, attempt in enumerate(attempts):
        profile = attempt["profile"]
        require(
            profile == "ordinary"
            if not i
            else profile != "ordinary" and re.fullmatch("[a-z][a-z0-9-]{0,47}", profile)
        )
        require(
            lab.SHA.fullmatch(attempt["candidate"])
            and attempt["candidate"] == attempts[0]["candidate"]
        )
        flags = ("structure", "partial", "replayed", "observationOnly", "build")
        require(all(type(attempt[k]) is bool for k in flags))
        require(
            attempt["observationOnly"]
            or (not i and attempt["structure"] and not attempt["partial"])
        )
        base = {"profile", "candidate", *flags}
        if not attempt["build"] or not attempt["replayed"]:
            require(i == len(attempts) - 1 and status == "blocked")
            require(code not in ("OK", "OBSERVED", "DIAGNOSTIC", "UNCHANGED"))
            require(set(attempt) == base and (code == "REPLAY") is (not attempt["replayed"]))
            return "HOST_BUILD_BLOCKED"
        require(
            set(attempt)
            <= base
            | {"dist", "dependencies", "evidence", "interaction", "observation", "comparison"}
        )
        proof = {"seal": report["seal"]}
        for k in ("candidate", "dependencies", "dist"):
            require(lab.SHA.fullmatch(attempt[k]))
            proof[k] = attempt[k]
        if i:
            require(attempt["dependencies"] == attempts[0]["dependencies"])
            proof.update(h5Profile=profile, observationOnly=True)
        require(
            hashlib.sha256(json.dumps(proof, separators=(",", ":")).encode()).hexdigest()
            == attempt["evidence"]
        )
        interaction = attempt["interaction"]
        check_interaction(interaction)
        if "observation" in attempt:
            require(
                not interaction["ok"]
                and interaction["code"] in ("SCRIPT", "CLAIM_READY")
                and interaction["startedInput"] is False
                and attempt["observation"]["ok"] is False
            )
        if "comparison" in attempt:
            require(i == 1 and code == "SCRIPT" and status == "blocked")
            check_comparison(attempt)
        for check in (interaction, attempt.get("observation", {}), attempt.get("comparison", {})):
            if "directory" in check:
                require(
                    re.fullmatch(
                        re.escape(str(job_path)) + r"/landing-[a-zA-Z0-9]{6}/host-[a-zA-Z0-9]{6}",
                        check["directory"],
                    )
                )
        if i + 1 < len(attempts):
            require(
                attempt["observation"]["code"] in ("DIAGNOSTIC", "SCRIPT")
                and attempt["observation"]["diagnostic"]["untrusted"] is True
            )
    require(interaction["code"] == code)
    if not interaction["ok"]:
        require(status == "blocked")
        if "comparison" in attempt and attempt["comparison"].get("startedInput") is not False:
            return "HOST_INTERACTION_BLOCKED"
        if code in ("CLAIM_READY", "SCRIPT") and interaction.get("startedInput") is False:
            return "HOST_STARTUP_BLOCKED"
        return "HOST_INTERACTION_BLOCKED"
    require(status == ("observed" if attempt["observationOnly"] else "host_checked"))
    return "HOST_OBSERVED" if status == "observed" else "HOST_CHECKED"


def host_record(folder, job_path):
    # The comparison uses the exact private bytes, not re-serialized JSON.
    # A complete pre-touch marker without a result says nothing about whether
    # input reached the page. Treat this as spent, even after an interruption.
    before = os.fstat(folder)
    entries = set()
    with os.scandir(folder) as listing:
        for entry in listing:
            require(entry.name in ("intent.json", "receipt.json") and len(entries) < 2)
            entries.add(entry.name)
    require(entries)
    marker, terminal = (
        read(folder, name, strict=True, with_hash=True) if name in entries else None
        for name in ("intent.json", "receipt.json")
    )
    entered = None
    if marker:
        intent = marker[0]
        require(set(intent) == {"version", "plan", "seal", "candidate", "dist", "gesture"})
        require(type(intent["version"]) is int and intent["version"] == 1)
        require(
            all(
                lab.SHA.fullmatch(intent[k])
                for k in ("plan", "seal", "candidate", "dist", "gesture")
            )
        )
    if terminal:
        report, receipt_hash, _ = terminal
        diagnosis = historical_host(report, job_path)
        # Only a single, ordinary pre-UI failure without an intent can be
        # discarded. A failed fallback build still follows an earlier UI run.
        first = report["attempts"][0]
        entered = first["build"] and first["replayed"]
        if marker:
            require(entered)
            require(all(intent[k] == report[k] for k in ("plan", "seal")))
            require(all(intent[k] == first[k] for k in ("candidate", "dist")))
        result = advice(
            diagnosis, "REVIEW_HOST_EVIDENCE", "CONFIRMED_SEAL", "INDEPENDENT_EVALUATION"
        )
        result["host"] = dict(historical=True, current=False, accepted=False)
        if report["status"] == "blocked":
            result["host"]["receiptHash"] = receipt_hash
    else:
        result = advice("HOST_INTERRUPTED", "HOLD", "REVIEW_HOST_INTENT", "SEPARATE_APPROVAL")
    require(before.st_ctime_ns == os.fstat(folder).st_ctime_ns)
    identity = (before.st_dev, before.st_ino, before.st_ctime_ns)
    return entered, result, identity, marker and marker[1:], terminal and terminal[1:]


def host_advice(job, job_path, plan):
    # Scan one bounded level relative to the already opened private job.
    # No uniqueness by timestamps, no screenshot or pointer dereference.
    names = []
    try:
        before = os.fstat(job).st_ctime_ns
        with os.scandir(job) as listing:
            for index, entry in enumerate(listing):
                require(index < 256)
                if entry.name.startswith("host-check-"):
                    names.append(entry.name)
                    require(len(names) <= 128)
        if not names:
            require(before == os.fstat(job).st_ctime_ns)
            return plan

        def scan():
            records = []
            for name in sorted(names):
                require(re.fullmatch("host-check-[a-zA-Z0-9]{6}", name))
                with opened(job, name, directory=True) as folder:
                    require(stat.S_IMODE(os.fstat(folder).st_mode) == 0o700)
                    records.append(host_record(folder, job_path))
            return records

        records = scan()
        require(records == scan() and before == os.fstat(job).st_ctime_ns)
        if len(records) > 1:
            require(all(entry[0] is not None for entry in records))
            records = [entry for entry in records if entry[0]]
            require(len(records) == 1)
        result = records[0][1]
    except Exception:
        reason = "HOST_AMBIGUOUS" if len(names) > 1 else "HOST_UNVERIFIED"
        result = advice(reason, "HOLD", "UNAMBIGUOUS_HOST_EVIDENCE")
    result["forbidden"].extend(["REPEAT_TOUCH", "AUTO_RECOVER", "ASSUME_DEVICE", "ACCEPT"])
    return result


def order(job, key, identity, name, *, probe_root=None):
    meta = read(job, "preview.json")
    spec, stamp = meta["spec"], meta["stamp"]
    require(
        meta["approval"] == name
        and spec["project"] == stamp["project"] == key
        and stamp["root"] == identity
        and number(meta["at"], 1)
    )
    payload = json.dumps(dict(stamp=stamp, spec=spec), ensure_ascii=False, separators=(",", ":"))
    require(hashlib.sha256(payload.encode()).hexdigest() == name)
    scope = spec.get("acceptance", "patch")
    require(scope in ("patch", "project"))
    state = read(job, "state.json", optional=True)
    stopped = (state is None or probe_root is not None) and read(
        job, "stop.json", optional=True
    ) is not None
    if state is None:
        row = dict(status="stopped" if stopped else "preview", scope=scope)
    else:
        row = dict(scope=scope, **summarize(job, state))
        if "red" in spec:
            require(scope == "patch")
            if "baseline" not in row:
                require(not row["metered"]["implement"])
                row["baseline"] = dict(kind="unproven")
        else:
            require("baseline" not in row)
    if probe_root is not None:
        row["_plan"] = probe_advice(probe_root, meta, state, propose(row, spec, state, stopped))
    return meta["at"], row


def plans(item, running):
    # An older order may still occupy the same slot, even outside --since.
    if item["status"] != "checked":
        return [
            dict(order=None, **advice(item["code"], "HOLD", "VERIFIED_RELEASE", "VALID_BINDING"))
        ]
    hold = None
    if item["head"] != "same":
        hold = advice("TOOL_VERSION", "RECHECK_BINDING", "VERIFIED_TOOL")
    elif item["marker"] != "ABSENT" or running:
        reason = "STALE_MARKER" if item["marker"] == "STALE" else "IN_FLIGHT"
        hold = advice(reason, "WAIT_SLOT", "IDLE_LOCKS", "FINAL_CHECKPOINT")
    if not item["orders"]:
        return [
            dict(
                order=None,
                **(hold or advice("NO_ORDER", "CHECK_PREVIEW", "LOCAL_PREVIEW_EVIDENCE")),
            )
        ]
    rows = []
    for index, row in enumerate(item["orders"], 1):
        plan = row.pop("_plan")
        rows.append(dict(order=index, **(hold or plan)))
    return rows


def observe(key, release, since, index, *, replan=False):
    item = dict(index=index, status="blocked")
    running = False
    error = "BINDING"
    try:
        require(lab.ID.fullmatch(key) and key != "maoe")
        _, tool, home, record = lab.binding(key)
        error = "BASE"
        item["base"] = record["base"] == release
        require(item["base"])
        error = "TOOL"
        require(lab.git(tool, "branch", "--show-current") == record["branch"])
        head = lab.git(tool, "rev-parse", "--verify", "HEAD")
        require(re.fullmatch("[a-f0-9]{40}", head))
        lab.git(tool, "merge-base", "--is-ancestor", release, head)
        item["head"] = "same" if head == release else "ahead"
        error = "STORE"
        previous = dict(orders=0, frozen=0, incompleteCalls=0)
        current = []
        marker = "ABSENT"
        with contextlib.ExitStack() as stack:
            owner = stack.enter_context(opened(None, home, directory=True))
            base = stack.enter_context(opened(owner, ".maoe-independent", directory=True))
            try:
                root = stack.enter_context(opened(base, "engineering", directory=True))
            except FileNotFoundError:
                root = None
            if root is not None:
                active = read(root, "active.json", optional=True)
                if active is not None:
                    require(lab.SHA.fullmatch(active["approval"]))
                    marker = "LIVE" if live(active["pid"]) else "STALE"
                error = "ORDER"
                names = [n for n in os.listdir(root) if lab.SHA.fullmatch(n)]
                for name in names:
                    with opened(root, name, directory=True) as job:
                        at, row = order(
                            job, key, record["identity"], name, probe_root=root if replan else None
                        )
                        if replan and at >= since and row["_plan"]["diagnosis"] == "ACCEPTED_PATCH":
                            job_path = home / ".maoe-independent" / "engineering" / name
                            row["_plan"] = host_advice(job, job_path, row["_plan"])
                            row["_plan"] = face_advice(job, job_path, row["_plan"])
                    running |= row["status"] == "running"
                    if at < since:
                        previous["orders"] += 1
                        previous["frozen"] += int(row["status"] == "check_usage")
                        previous["incompleteCalls"] += row.get("incompleteCalls", 0)
                    else:
                        if active and active["approval"] == name:
                            row["marker"] = marker
                        current.append((at, row))
                if replan:
                    # Reject an observed handoff, even to a job outside --since.
                    # Host locks and current state must still be checked on use.
                    error = "CHANGED"
                    require(active == read(root, "active.json", optional=True))
                    require(set(names) == {n for n in os.listdir(root) if lab.SHA.fullmatch(n)})
        error = "CHANGED"
        if replan:
            require(head == lab.git(tool, "rev-parse", "--verify", "HEAD"))
            require(record["branch"] == lab.git(tool, "branch", "--show-current"))
        require(lab.binding(key)[3] == record)
        current.sort(key=lambda pair: pair[0])
        item.update(
            status="checked", marker=marker, previous=previous, orders=[row for _, row in current]
        )
    except Exception:
        item["code"] = error
    if replan:
        item["plans"] = plans(item, running)
    return item


# Independent of engineering orders and composed candidates. The receipt
# omits the original Git snapshot and build inputs. We can check its binding
# to an intent and evidence, never reconstruct the seal or certify live bytes.
SURFACES = ("landing", "face")
BUILD_NEXT = {
    "NO_RECORD": "CHECK_BASELINE_INPUTS",
    "HISTORICAL": "CHECK_RELEASE_AND_INPUTS",
    "UNFINISHED": "HOLD_RESERVATION",
    "MISMATCH": "CHECK_BASELINE_BINDING",
    "AMBIGUOUS": "REVIEW_DISTINCT_SEALS",
    "FAILED": "REVIEW_BUILD_FAILURES",
    "ONE_SURFACE": "CHECK_MISSING_SURFACE",
    "MATCHED_METADATA": "VERIFY_BASE_AND_ARTIFACTS",
}


def bounded_names(fd, limit):
    names = set()
    with os.scandir(fd) as listing:
        for entry in listing:
            require(len(names) < limit)
            names.add(entry.name)
    return names


def private_identity(fd):
    info = os.fstat(fd)
    require(stat.S_IMODE(info.st_mode) == 0o700)
    return info.st_dev, info.st_ino, info.st_ctime_ns


def build_intent(data, name, *, approval=None):
    side = data["surface"]
    fields = {
        "scope",
        "surface",
        "accepted",
        "canAccept",
        "platform",
        "device",
        "interactions",
        "modelCalls",
        "release",
        "base",
        "candidate",
        "seal",
        "files",
    }
    if approval is None:
        require(data["scope"] == "baseline" and side in SURFACES)
    else:
        require(data["scope"] == "composition" and side == "face")
        require(data["approval"] == approval and lab.SHA.fullmatch(approval))
        require(lab.SHA.fullmatch(data["composition"]))
        fields.update(("approval", "composition"))
    require(all(data[k] is False for k in ("accepted", "canAccept", "platform", "device")))
    require(all(type(data[k]) is int and data[k] == 0 for k in ("interactions", "modelCalls")))
    require(number(data["files"], 1) and re.fullmatch("[0-9a-f]{40}", data["release"]))
    require(all(lab.SHA.fullmatch(data[k]) for k in ("base", "seal", "candidate")))
    if side == "face":
        fields.add("projection")
        require(lab.SHA.fullmatch(data["projection"]))
        if "packages" in data:
            fields.update(("packages", "packageCount"))
            require(data["packages"] == "public-locked")
            require(number(data["packageCount"], 1) and data["packageCount"] <= 1600)
    require(set(data) == fields)
    if approval is None:
        require(name == "baseline-" + data["seal"] or re.fullmatch("baseline-[A-Za-z0-9]{6}", name))
    else:
        require(name == "patch-" + data["seal"])
        # Canonical JS composition-face-v1 order. Reordering either payload
        # cannot change the identity to which this advisory evidence belongs.
        keys = (
            "scope", "surface", "accepted", "canAccept", "platform", "device", "interactions",
            "modelCalls", "release", "approval", "composition", "base", "candidate", "files",
            "projection", "packages", "packageCount",
        )
        body = {"schema": "composition-face-v1", **{k: data[k] for k in keys if k in data}}
        raw = json.dumps(body, separators=(",", ":")).encode()
        require(hashlib.sha256(raw).hexdigest() == data["seal"])


def build_result(intent, receipt, location, *, approval=None):
    require(set(receipt) == set(intent) | {"build", "status", "built"})
    # In Python false == 0. Check the types on BOTH copies.
    build_intent({k: receipt[k] for k in intent}, location.name, approval=approval)
    require(all(intent[k] == receipt[k] for k in intent))
    result = receipt["build"]
    built = receipt["built"]
    require(type(built) is bool and result["ok"] is built)
    require(receipt["status"] == ("built" if built else "blocked"))
    if not built:
        require(
            set(result) <= {"ok", "code", "dependencies", "stage", "reason", "progress", "packages"}
        )
        code = result["code"]
        require(re.fullmatch("[A-Z][A-Z0-9_]{1,49}", code) and code != "OK")
        if result.get("dependencies") is not None:
            require(lab.SHA.fullmatch(result["dependencies"]))
        if result.get("stage") == "PACKAGES":
            require("packages" in intent and code == "DEPENDENCIES")
            return "PACKAGES"
        if "packages" in result:
            require("packages" in intent)
        if code in (
            "SCOPE",
            "SANDBOX",
            "LIMIT",
            "CANCELLED",
            "CHANGED",
            "TIMEOUT",
            "DEPENDENCIES",
            "BUILD",
            "OUTPUT",
            "PREVIEW_INPUT",
        ):
            return code
        return "OTHER"
    fields = {"ok", "code", "directory", "dependencies", "dist", "evidence", "files", "bytes"}
    if "packages" in intent:
        fields.add("packages")
        p = result["packages"]
        require(set(p) == {"ok", "code", "count", "packages", "skipped", "verified", "bytes"})
        require(p["ok"] is True and p["code"] == "ASSEMBLED")
        require(all(number(p[k]) for k in ("count", "packages", "skipped", "verified", "bytes")))
        require(p["verified"] == p["count"] == intent["packageCount"] <= p["packages"] <= 1600)
        require(p["skipped"] <= p["packages"] - p["count"] and 0 < p["bytes"] <= 2048 * 1024**2)
    require(set(result) == fields and result["code"] == "OK")
    require(number(result["files"], 1) and number(result["bytes"], 1))
    require(all(lab.SHA.fullmatch(result[k]) for k in ("dependencies", "dist", "evidence")))
    evidence = dict(
        seal=intent["seal"],
        candidate=intent["candidate"],
        dependencies=result["dependencies"],
        dist=result["dist"],
    )
    if intent["surface"] == "face":
        evidence.update(surface="face", projection=intent["projection"])
    raw = json.dumps(evidence, separators=(",", ":")).encode()
    require(hashlib.sha256(raw).hexdigest() == result["evidence"])
    return "RECORDED"


def build_record(folder, location, *, approval=None):
    start = private_identity(folder)
    names = bounded_names(folder, 35)
    require("intent.json" in names)
    intent, *marker = read(folder, "intent.json", strict=True, with_hash=True)
    build_intent(intent, location.name, approval=approval)
    names.remove("intent.json")
    state, terminal = "UNFINISHED", None
    if "receipt.json" in names:
        receipt, *terminal = read(folder, "receipt.json", strict=True, with_hash=True)
        names.remove("receipt.json")
        state = build_result(intent, receipt, location, approval=approval)
    if ".receipt-pending" in names:
        require(terminal is None)
        with opened(folder, ".receipt-pending") as fd:
            require(stat.S_IMODE(os.fstat(fd).st_mode) == 0o600)
        names.remove(".receipt-pending")
    # Never follow the receipt's directory string. Match an independently
    # enumerated private child and inspect directory metadata only.
    # A reviewer can store a separate observation beside a terminal build.
    # Its contents cannot serve as evidence. Do not open any such material.
    ignored = []
    for name in sorted(names):
        if name.startswith(("landing-", "face-")):
            continue
        require(terminal is not None and len(ignored) < 32)
        require(re.fullmatch(r"[\w-]{1,100}(?:\.json)?", name, re.ASCII))
        require(not name.lower().startswith(("intent", "receipt", "landing", "face", "baseline")))
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
        require(info.st_uid == os.getuid())
        if stat.S_ISDIR(info.st_mode):
            require(stat.S_IMODE(info.st_mode) == 0o700)
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            require(stat.S_IMODE(info.st_mode) == 0o600 and name.endswith(".json"))
        ignored.append((name, info.st_dev, info.st_ino, info.st_ctime_ns))
        names.remove(name)
    artifact = None
    if names:
        require(len(names) == 1 and state in ("RECORDED", "UNFINISHED"))
        child = names.pop()
        require(re.fullmatch(intent["surface"] + "-[a-zA-Z0-9]{6}", child))
        with opened(folder, child, directory=True) as parent:
            here = private_identity(parent)
            with opened(parent, "dist", directory=True) as dist:
                artifact = here, private_identity(dist)
            require(here == private_identity(parent))
        if state == "RECORDED":
            require(receipt["build"]["directory"] == str(location / child / "dist"))
    require(state != "RECORDED" or artifact is not None)
    require(start == private_identity(folder))
    return intent, state, (start, marker, terminal, artifact, ignored)


def face_advice(job, job_path, plan):
    """Only inspect the owner's private receipt. No source, output bytes or model logs."""
    try:
        before = os.fstat(job).st_ctime_ns
        if "face-checks" not in bounded_names(job, 256):
            require(before == os.fstat(job).st_ctime_ns)
            return plan

        def scan():
            with opened(job, "face-checks", directory=True) as checks:
                identity = private_identity(checks)
                names = bounded_names(checks, 32)
                require(len(names) == 1)
                name = names.pop()
                require(re.fullmatch("patch-[0-9a-f]{64}", name))
                location = job_path / "face-checks" / name
                with opened(checks, name, directory=True) as folder:
                    record = build_record(folder, location, approval=job_path.name)
                require(identity == private_identity(checks))
                return identity, record

        identity, record = scan()
        require((identity, record) == scan() and before == os.fstat(job).st_ctime_ns)
        state = record[1]
        if state == "RECORDED":
            result = advice(
                "PATCH_FACE_RECORDED", "--audit-native",
                "VERIFY_CARD_RUNTIME", "VERIFY_CHANGED_OUTPUT",
                "MATCHED_CANDIDATE", "INDEPENDENT_EVALUATION", "DEVICE_PROOF",
            )
        elif state == "UNFINISHED":
            result = advice("PATCH_FACE_UNFINISHED", "HOLD", "REVIEW_BUILD_INTENT")
        else:
            result = advice("PATCH_FACE_BLOCKED", "REVIEW_BUILD_FAILURES", "REVIEW_FACE_EVIDENCE")
        result["face"] = dict(historical=True, current=False, accepted=False, state=state)
    except Exception:
        result = advice("PATCH_FACE_UNVERIFIED", "HOLD", "UNAMBIGUOUS_FACE_EVIDENCE")
    if plan["diagnosis"] != "ACCEPTED_PATCH":
        # A TT receipt never resolves (or hides) an independent landing hold.
        plan["faceDiagnosis"] = result["diagnosis"]
        if "face" in result:
            plan["face"] = result["face"]
        return plan
    result["forbidden"].extend(["REPEAT_BUILD", "AUTO_RECOVER", "ASSUME_DEVICE", "ACCEPT"])
    return result


def baseline_scan(home, release):
    path = home / ".maoe-independent" / "builds"
    records = {}
    with (
        opened(None, home, directory=True) as owner,
        opened(owner, ".maoe-independent", directory=True) as store,
    ):
        here = private_identity(store)
        try:
            os.stat("builds", dir_fd=store, follow_symlinks=False)
        except FileNotFoundError:
            require(here == private_identity(store))
            return (here, None), records
        with opened(store, "builds", directory=True) as builds:
            stamp = private_identity(builds)
            for name in sorted(bounded_names(builds, 128)):
                require(re.fullmatch("baseline-(?:[a-f0-9]{64}|[a-zA-Z0-9]{6})", name))
                with opened(builds, name, directory=True) as fd:
                    intent, state, witness = build_record(fd, path / name)
                seal = intent["seal"]
                require(seal not in records)
                current = intent["release"] == release and name == "baseline-" + seal
                records[seal] = intent, state, current, witness
            require(stamp == private_identity(builds))
        require(here == private_identity(store))
    return (here, stamp), records


def baseline_summary(records):
    def counts():
        return dict(recorded=0, unfinished=0, failed=0, failures={})

    current = {side: counts() for side in SURFACES}
    history = {side: counts() for side in SURFACES}
    candidates, projections = set(), set()
    # Count past observations of the same inputs without granting authority
    # to reuse any build. Neither this inventory nor a historic pair can
    # influence the current-release decision or clear a reservation.
    seen = {}
    for intent, state, same_release, _ in records.values():
        row = (current if same_release else history)[intent["surface"]]
        if state == "RECORDED":
            row["recorded"] += 1
            key = intent["base"], intent["candidate"], intent["files"]
            group = seen.setdefault(key, {"landing": set(), "face": set(), "projections": set()})
            group[intent["surface"]].add(intent["release"])
            if intent["surface"] == "face":
                group["projections"].add(intent["projection"])
        elif state == "UNFINISHED":
            row["unfinished"] += 1
        else:
            row["failed"] += 1
            row["failures"][state] = row["failures"].get(state, 0) + 1
        if same_release:
            candidates.add((intent["base"], intent["candidate"], intent["files"]))
            if intent["surface"] == "face":
                projections.add(intent["projection"])
    if not candidates:
        pair = "HISTORICAL" if records else "NO_RECORD"
    elif any(r["unfinished"] for r in current.values()):
        pair = "UNFINISHED"
    elif len(candidates) != 1 or len(projections) > 1:
        pair = "MISMATCH"
    elif any(r["recorded"] > 1 or (r["recorded"] and r["failed"]) for r in current.values()):
        pair = "AMBIGUOUS"
    elif all(r["recorded"] == 1 for r in current.values()):
        pair = "MATCHED_METADATA"
    elif any(r["failed"] for r in current.values()):
        pair = "FAILED"
    else:
        pair = "ONE_SURFACE"
    for row in current.values():
        if pair in ("UNFINISHED", "MISMATCH", "AMBIGUOUS"):
            row["next"] = BUILD_NEXT[pair]
        elif row["recorded"]:
            row["next"] = "VERIFY_BASE_AND_ARTIFACTS"
        elif row["failed"]:
            causes = set(row["failures"])
            row["next"] = (
                "CHECK_LOCKED_PACKAGES"
                if causes == {"PACKAGES"}
                else "CHECK_DEPENDENCIES"
                if causes == {"DEPENDENCIES"}
                else "REVIEW_BUILD_FAILURES"
            )
        else:
            row["next"] = "CHECK_SURFACE_INPUTS"
    inventory = {"sameRelease": 0, "differentReleasesOnly": 0, "projectionConflict": 0}
    for group in seen.values():
        if not group["landing"] or not group["face"]:
            continue
        if len(group["projections"]) != 1:
            inventory["projectionConflict"] += 1
        elif group["landing"] & group["face"]:
            inventory["sameRelease"] += 1
        else:
            inventory["differentReleasesOnly"] += 1
    return dict(
        currentRelease=current,
        historical=history,
        recordedInputPairs=inventory,
        pair=pair,
        next=BUILD_NEXT[pair],
    )


def baseline_item(key, release, index):
    code = "BINDING"
    try:
        require(lab.ID.fullmatch(key) and key != "maoe")
        _, tool, home, record = lab.binding(key)

        def version():
            require(record["base"] == release)
            require(lab.git(tool, "branch", "--show-current") == record["branch"])
            require(lab.git(tool, "rev-parse", "--verify", "HEAD") == release)
            require(not lab.git(tool, "status", "--porcelain"))

        code = "TOOL_VERSION"
        version()
        code = "BUILD_UNPROVEN"
        stamp, rows = baseline_scan(home, release)
        code = "CHANGED"
        require((stamp, rows) == baseline_scan(home, release))
        version()
        require(lab.binding(key)[3] == record)
        return dict(index=index, status="checked", **baseline_summary(rows))
    except Exception:
        return dict(index=index, status="blocked", code=code, next="HOLD")


def collect(keys, release, since, *, replan=False, baselines=False):
    with local_git():
        lab.installed_release(release)
        rows = [
            baseline_item(key, release, i)
            if baselines
            else observe(key, release, since, i, replan=replan)
            for i, key in enumerate(keys, 1)
        ]
        lab.installed_release(release)
    status = "checked" if all(row["status"] == "checked" for row in rows) else "partial"
    return dict(status=status, items=rows)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError()  # argparse normally echoes invalid arguments.


def main(argv=None):
    parser = Parser(
        prog="fleet_check",
        allow_abbrev=False,
        description="Read-only, local engineering checkpoints by input position.",
        epilog="Activity is only a hint. Metered counts compare receipt metadata. "
        "Accepted patch orders do not imply whole-project acceptance.",
    )
    parser.add_argument("--release", required=True, help="local release (40 lower-case hex)")
    parser.add_argument("--since", type=int, help="inclusive preview creation time (ms)")
    parser.add_argument(
        "--replan",
        action="store_true",
        help="suggest next checks only, without dispatch or authorization",
    )
    parser.add_argument(
        "--baselines",
        action="store_true",
        help="only compare registered landing and face receipt metadata by release",
    )
    parser.add_argument("keys", nargs="+", help="explicit registered keys, in report order")
    replan = False
    code = "INPUT"
    try:
        args = parser.parse_args(argv)
        replan = args.replan
        require(not args.baselines or (args.since is None and not replan))
        since = args.since or 0
        require(re.fullmatch("[0-9a-f]{40}", args.release) and number(since))
        code = "RELEASE"
        result = collect(args.keys, args.release, since, replan=replan, baselines=args.baselines)
        if args.baselines:
            result.update(
                scope="baseline",
                metadataOnly=True,
                authorized=False,
                accepted=False,
                artifactVerified=False,
                currentProjectVerified=False,
                sealRecomputed=False,
            )
    except Exception:
        result = dict(status="blocked", code=code)
    if replan:
        result.update(advisoryOnly=True, authorized=False, forbidden=FORBIDDEN)
    print(json.dumps(dict(readOnly=True, **result), separators=(",", ":")))
    return 0 if result["status"] == "checked" else 2


if __name__ == "__main__":
    sys.exit(main())
