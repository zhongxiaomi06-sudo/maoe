"""Synthetic controller and registrations only. Run python3 -IB tools/fleet_check_test.py."""

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fleet_check as fleet

lab = fleet.lab
RELEASE = "1" * 40
PROJECT = "demo-private"
SECRET = "hidden-fixture"
BRANCH = "lab/" + "a" * 16


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def call(phase, index, *, pending=False):
    step = dict(
        phase=phase,
        node=f"{phase}-{index}",
        id="kimi" if phase == "implement" else "codex",
        ok=not pending,
    )
    if not pending:
        step.update(ms=8, hash="f" * 64, input=3, output=1, model=SECRET)
    return step


class FleetCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.umask, os.umask(0o077))
        self.home = Path(temp.name).resolve()
        root = self.home / "controller"
        root.mkdir()
        self.tool = root / "tool"
        self.tool.write_bytes(b"new")
        self.folder = self.home / ".maoe-labs" / PROJECT
        self.record = self.folder / "binding.json"
        (self.folder / "tool/.git").mkdir(parents=True)
        projects = self.home / ".maoe-independent/intake/projects"
        runtime = self.folder / "home/.maoe-independent"
        self.orders = runtime / "engineering"
        self.orders.mkdir(parents=True)
        target = self.home / "target"
        target.mkdir()
        self.identity = f"{target.stat().st_dev}-{target.stat().st_ino}"
        profile = dict(
            id=PROJECT,
            identity=self.identity,
            root=str(target),
            include=["src"],
            parked=False,
            references=[],
        )
        write(projects / PROJECT / "project.json", profile)
        write(runtime / "intake/projects" / PROJECT / "project.json", profile)
        write(
            self.record,
            dict(
                id=PROJECT,
                identity=self.identity,
                base=RELEASE,
                port=23456,
                controller=str(root),
                branch=BRANCH,
            ),
        )
        hooks = mock.patch.multiple(
            lab, ROOT=root, LABS=self.folder.parent, REGISTRY=projects, git=self.git
        )
        hooks.start()
        self.addCleanup(hooks.stop)

    def git(self, repo, *args):
        # Feed real installed_release a synthetic tree, deliberately different from HEAD.
        self.assertEqual(os.environ.get("GIT_ALLOW_PROTOCOL"), "")
        if repo == lab.ROOT:
            if args[0] == "ls-tree":
                blob = hashlib.sha1(b"blob 3\0new", usedforsecurity=False).hexdigest()
                return f"100644 blob {blob}\ttool\0"
            if args[0] == "ls-files":
                return "tool\0"
            if args[0] == "rev-parse" and "refs/maoe/releases/" in args[-1]:
                return RELEASE
        if repo == self.folder / "tool":
            if args == ("ls-files", "-vz"):
                return "H tool\0"
            if args[0] == "status":
                return ""
            if args[0] == "branch":
                return BRANCH
            if args[0] == "rev-parse":
                return RELEASE
        if args[0] == "merge-base":
            return ""
        raise AssertionError(SECRET)

    def order(self, at=10, *, status=None, phase="test", steps=None, spec_fields=None, **extra):
        stamp = dict(project=PROJECT, root=self.identity)
        spec = dict(
            project=PROJECT,
            acceptance="patch",
            goal=SECRET + str(at),
            sourceMode="contract",
            context=[],
            files=["src/demo.ts"],
            tests=["src/demo.test.mjs"],
            maxRepairs=1,
        )
        spec.update(spec_fields or {})
        if "baseline" in extra or extra.get("code", "").startswith("BASELINE_"):
            spec["red"] = {"header": SECRET}
        payload = dict(stamp=stamp, spec=spec)
        name = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
        job = self.orders / name
        write(job / "preview.json", dict(**payload, approval=name, at=at))
        if status:
            steps = steps or []
            state = dict(status=status, phase=phase, steps=steps, updated=40, repairs=0)
            state.update(extra)
            write(job / "state.json", state)
            for step in steps:
                if "hash" in step:
                    receipt = {k: step[k] for k in ("node", "hash", "input", "output", "ms")}
                    kimi = step["id"] == "kimi"
                    receipt.update(
                        actual=SECRET,
                        key="b" * 64,
                        model=SECRET,
                        harness="kimi-code" if kimi else "native-v1",
                    )
                    write(job / (step["node"] + ".receipt.json"), receipt)
                    req = dict(
                        node=step["node"],
                        key=receipt["key"],
                        model=SECRET,
                        provider="kimi-code-cli" if kimi else "codex-cli",
                    )
                    write(job / (step["node"] + ".request.json"), req)
        return job

    def run_cli(self, *keys, since="10", release=RELEASE, exit_code=0, replan=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            options = ["--replan"] if replan else []
            result = fleet.main(
                ["--release", release, "--since", since, *options, *(keys or (PROJECT,))]
            )
        self.assertEqual(stderr.getvalue(), "")
        output = stdout.getvalue()
        for leak in [SECRET, PROJECT, RELEASE, str(self.home), "preview.json", "state.json"]:
            self.assertNotIn(leak, output)
        # Only blocked host evidence can expose a digest, and only in replan.
        scrubbed = json.loads(output)
        for item in scrubbed.get("items", []):
            for plan in item.get("plans", []):
                host = plan.get("host", {})
                if "receiptHash" in host:
                    self.assertTrue(replan and plan["diagnosis"].endswith("_BLOCKED"))
                    self.assertRegex(host.pop("receiptHash"), "^[a-f0-9]{64}$")
        self.assertNotRegex(json.dumps(scrubbed), "[a-f0-9]{32,}")
        self.assertEqual(result, exit_code, output)
        return json.loads(output)

    def plans(self):
        result = self.run_cli(replan=True)
        self.assertTrue(result["readOnly"] and result["advisoryOnly"])
        self.assertFalse(result["authorized"])
        self.assertIn("DISPATCH", result["forbidden"])
        self.assertIn("RELEASE_USAGE", result["forbidden"])
        plans = result["items"][0]["plans"]
        for plan in plans:
            self.assertTrue(plan["requires"] and plan["forbidden"])
            self.assertIn(plan["mode"], ("WAIT", "OFFLINE", "READ_ONLY"))
        return plans

    def test_replan_empty_preview_and_default_protocol(self):
        before = self.run_cli()
        self.assertNotIn("advisoryOnly", before)
        self.assertNotIn("plans", before["items"][0])
        (empty,) = self.plans()
        self.assertEqual(
            (empty["order"], empty["diagnosis"], empty["mode"]), (None, "NO_ORDER", "WAIT")
        )
        self.order()
        old = self.run_cli()
        (draft,) = self.plans()
        self.assertEqual(
            (draft["order"], draft["mode"], draft["next"]), (1, "READ_ONLY", "--audit-route")
        )
        self.assertEqual(self.run_cli(), old)
        self.assertEqual(self.run_cli(replan=True)["items"][0]["orders"], old["items"][0]["orders"])

    def probe(self, at=10, *, legacy=False):
        step = dict(call("test", 1), ok=False)
        if not legacy:
            step["testIssue"] = dict(reason="BYTES", bytes=9012, limit=8000)
        job = self.order(
            at,
            status="failed",
            steps=[step],
            code="TEST_PROTOCOL" if legacy else "TEST_BYTES",
            spec_fields=dict(red=dict(header=SECRET), local=["src/scene.tsx"]),
        )
        grant = dict(approval=job.name, hash=step["hash"], testHash="a" * 64, bytes=9012, at=50)
        result = dict(
            status="reproduced",
            authorized=False,
            accepted=False,
            frozen=False,
            modelCalls=0,
            bytes=9012,
            consumed=True,
            kind="assertion",
            tests=4,
            failures=2,
            testHash=grant["testHash"],
            approval=job.name,
        )
        prefix = "test-probe-" + job.name
        return (
            job,
            self.orders / (prefix + ".once.json"),
            self.orders / (prefix + ".result.json"),
            grant,
            result,
        )

    def test_replan_probe_metadata_only_no_execution_or_freeze(self):
        job, once, path, grant, result = self.probe()
        _, legacy, _, grant2, _ = self.probe(11, legacy=True)
        _, blocked, out, grant3, block = self.probe(12)
        for name in ("test-1.txt", "test-1.task.md", "test-1.failure.json"):
            (job / name).symlink_to(self.record)
        default = self.run_cli()
        self.assertTrue(all(p["next"] == "--audit-test" for p in self.plans()))
        write(once, grant)
        write(path, result)
        write(legacy, grant2)
        write(blocked, grant3)
        for k in ("kind", "tests", "failures"):
            del block[k]
        write(out, dict(block, status="blocked", reason="BASELINE_GREEN"))
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        with mock.patch.object(fleet, "read", wraps=fleet.read) as reads:
            self.assertEqual(default, self.run_cli())
            self.assertFalse(any(c.args[1].startswith("test-probe-") for c in reads.call_args_list))
            plans = self.plans()
            self.assertFalse(
                any(
                    c.args[1].endswith((".txt", ".md", ".failure.json"))
                    for c in reads.call_args_list
                )
            )
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.home.rglob("*")})
        self.assertEqual(
            [p["diagnosis"] for p in plans], ["PROBE_ASSERTION", "PROBE_CONSUMED", "PROBE_BLOCKED"]
        )
        self.assertEqual(plans[0]["next"], "INDEPENDENT_EVALUATION")
        self.assertEqual(plans[0]["probe"], dict(consumed=True, frozen=False, tests=4, failures=2))
        self.assertEqual(plans[2]["probe"]["reason"], "BASELINE_GREEN")
        write(out, dict(block, status="blocked", reason="PROBE_NOT_LOADED"))
        self.assertEqual(self.plans()[2]["probe"]["reason"], "PROBE_NOT_LOADED")
        for plan in plans:
            self.assertEqual(plan["mode"], "WAIT")
            self.assertIn("REPEAT_PROBE", plan["forbidden"])
            self.assertNotIn("--", plan["next"])
        self.assertEqual(
            default["items"][0]["orders"], self.run_cli(replan=True)["items"][0]["orders"]
        )

    def test_replan_probe_refuses_unbound_or_untrusted_records(self):
        job, once, path, grant, result = self.probe(legacy=True)
        write(path, result)

        def refused():
            (plan,) = self.plans()
            self.assertEqual((plan["mode"], plan["diagnosis"]), ("WAIT", "PROBE_UNVERIFIED"))
            self.assertNotIn("probe", plan)

        refused()
        once.symlink_to(path)
        refused()
        once.unlink()
        write(once, grant)
        self.assertEqual(self.plans()[0]["diagnosis"], "PROBE_ASSERTION")
        for change in (
            dict(approval="e" * 64),
            dict(hash="a" * 64),
            dict(testHash="c" * 64),
            dict(bytes=8000),
            dict(at=False),
            dict(extra=SECRET),
        ):
            write(once, dict(grant, **change))
            refused()
        write(once, grant)
        for change in (
            dict(approval="e" * 64),
            dict(testHash="c" * 64),
            dict(bytes=9013),
            dict(status=SECRET),
            dict(tests=65),
            dict(failures=5),
            dict(failures=0),
            dict(frozen=True),
            dict(authorized=0),
            dict(consumed=False),
            dict(modelCalls=False),
            dict(accepted=True),
            dict(reason=SECRET),
        ):
            write(path, dict(result, **change))
            refused()
        path.write_text('{"accepted":true,' + json.dumps(result)[1:])
        refused()
        write(path, result)
        (job / "test-1.receipt.json").unlink()
        self.assertEqual(self.plans()[0]["diagnosis"], "UNKNOWN_USAGE")

    def test_replan_route_baseline_test_failures_and_veto(self):
        failed_test = dict(call("test", 1), ok=False)
        self.order(10, status="failed", code="NO_ROUTE")
        self.order(
            11, status="failed", code="BASELINE_GREEN", phase="implement", steps=[call("test", 1)]
        )
        self.order(12, status="failed", code="TEST_BYTES", steps=[failed_test])
        self.order(13, status="failed", code="TEST_PROTOCOL", steps=[failed_test])
        self.order(
            14,
            status="failed",
            code="TEST_PROTOCOL",
            steps=[failed_test],
            spec_fields={"sourceMode": "scoped"},
        )
        veto = [
            call("test", 1),
            call("implement", 2),
            dict(phase="tests", ok=True),
            dict(call("review", 4), ok=False, report=SECRET),
        ]
        self.order(15, status="failed", phase="review", code="REPAIR_LIMIT", steps=veto)
        self.order(16, status="blocked", code=SECRET)
        plans = self.plans()
        self.assertEqual(
            [p["diagnosis"] for p in plans],
            [
                "NO_ROUTE",
                "BASELINE_GREEN",
                "TEST_BYTES",
                "TEST_PROTOCOL",
                "TEST_PROTOCOL",
                "REPAIR_LIMIT",
                "UNKNOWN",
            ],
        )
        self.assertEqual([p["next"] for p in plans[2:4]], ["--audit-test"] * 2)
        self.assertEqual(plans[5]["next"], "REVIEW_VETO")
        self.assertTrue(all(p["mode"] == "WAIT" for p in plans[:2] + plans[4:]))
        self.assertNotIn("--audit-route", [p["next"] for p in plans])

    def test_no_change_checks_delivery_without_reissuing_or_losing_usage(self):
        steps = [call("test", 1), dict(call("implement", 2), ok=False)]
        self.order(10, status="failed", phase="implement", code="NO_CHANGE", steps=steps)
        self.order(
            11,
            status="failed",
            phase="implement",
            code="NO_CHANGE",
            steps=[steps[0], dict(steps[1], unconfirmed=True)],
        )
        self.order(12, status="failed", phase="test", code="NO_CHANGE")
        before = self.run_cli()
        plan, unresolved, invalid = self.plans()
        self.assertEqual(plan["diagnosis"], "NO_CHANGE")
        self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "REVIEW_DELIVERY_SCOPE"))
        self.assertIn("RETRY", plan["forbidden"])
        self.assertEqual(unresolved["diagnosis"], "UNKNOWN_USAGE")
        self.assertEqual(invalid["next"], "HOLD")
        self.assertEqual(before, self.run_cli())

    def test_replan_blocks_preexisting_and_midcheck_tool_edits(self):
        self.order()
        for command, change_at, value, reason in (
            ("status", 1, SECRET, "TOOL"),
            ("ls-files", 1, "h masked\0", "TOOL"),
            ("ls-files", 2, "S masked\0", "CHANGED"),
            ("status", 2, SECRET, "CHANGED"),
        ):
            seen = 0

            def modified(repo, *args):
                nonlocal seen
                if repo == self.folder / "tool" and args[0] == command:
                    seen += 1
                    if seen == change_at:
                        return value
                return self.git(repo, *args)

            with mock.patch.object(lab, "git", side_effect=modified):
                row = self.run_cli(replan=True, exit_code=2)["items"][0]
                self.assertEqual(row["code"], reason)
                self.assertEqual(row["plans"][0]["next"], "HOLD")
                self.assertNotIn("orders", row)

    def test_replan_two_local_failures_only_for_frozen_shape(self):
        steps = [
            call("test", 1),
            dict(call("implement", 2), ok=False),
            dict(phase="tests", ok=False),
            dict(call("implement", 4), ok=False),
            dict(phase="tests", ok=False),
        ]
        for i, fields in enumerate([{}, {"ui": {"selector": SECRET}}, {"maxRepairs": 2}]):
            self.order(
                10 + i,
                status="failed",
                phase="validate",
                code="REPAIR_LIMIT",
                steps=steps,
                repairs=1,
                author="kimi",
                tester="codex",
                spec_fields=fields,
            )
        plans = self.plans()
        self.assertEqual([p["mode"] for p in plans], ["OFFLINE", "WAIT", "WAIT"])
        self.assertEqual(plans[0]["next"], "--audit-failures")

    def accepted_patch(self):
        return self.order(
            status="accepted",
            phase="package",
            steps=[
                call("test", 1),
                call("implement", 2),
                dict(phase="tests", ok=True),
                call("review", 4),
                dict(phase="package", ok=True),
                dict(phase="accept", ok=True),
            ],
        )

    def patch_face(self, job, *, approval=None, public=False, blocked=False, unfinished=False):
        # JS seals the ordered metadata with a schema prefix. The prefix
        # itself is not part of either persisted document.
        def digest(value):
            return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()

        meta = dict(
            scope="composition",
            surface="face",
            accepted=False,
            canAccept=False,
            platform=False,
            device=False,
            interactions=0,
            modelCalls=0,
            release=RELEASE,
            approval=job.name if approval is None else approval,
            composition="b" * 64,
            base="a" * 64,
            candidate="c" * 64,
            files=8,
            projection="7" * 64,
        )
        if public:
            meta.update(packages="public-locked", packageCount=2)
        seal = digest(dict(schema="composition-face-v1", **meta))
        intent = dict(**meta, seal=seal)
        path = job / "face-checks" / ("patch-" + seal)
        write(path / "intent.json", intent)
        if unfinished:
            return path
        if blocked:
            build = dict(ok=False, code="BUILD", stage="BUILD", reason=SECRET)
        else:
            output = path / "face-Aa0bb2" / "dist"
            output.mkdir(parents=True)
            proof = dict(
                seal=seal,
                candidate=meta["candidate"],
                dependencies="d" * 64,
                dist="e" * 64,
                surface="face",
                projection=meta["projection"],
            )
            build = dict(
                ok=True,
                code="OK",
                directory=str(output),
                dependencies=proof["dependencies"],
                dist=proof["dist"],
                files=2,
                bytes=7,
                evidence=digest(proof),
            )
            if public:
                build["packages"] = dict(
                    ok=True, code="ASSEMBLED", count=2, packages=4, skipped=1, verified=2, bytes=150
                )
        write(
            path / "receipt.json",
            dict(
                **intent, status="blocked" if blocked else "built", built=not blocked, build=build
            ),
        )
        return path

    def test_patch_face_recorded_is_history_only_and_never_a_baseline(self):
        job = self.accepted_patch()
        self.build_record("landing")
        baseline, accounting = self.baseline(), self.run_cli()
        self.assertEqual(baseline["pair"], "ONE_SURFACE")
        self.patch_face(job, public=True)
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        plan = self.plans()[0]
        self.assertEqual(plan["diagnosis"], "PATCH_FACE_RECORDED")
        # An unrelated project's receipt does not install a native adapter.
        self.assertEqual(plan["next"], "REVIEW_FACE_EVIDENCE")
        self.assertIn("VERIFY_CARD_RUNTIME", plan["requires"])
        self.assertEqual(plan["mode"], "WAIT")
        self.assertEqual(
            plan["face"], dict(current=False, accepted=False, historical=True, state="RECORDED")
        )
        self.assertEqual(self.baseline(), baseline)
        self.assertEqual(self.run_cli(), accounting)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.home.rglob("*")})

    def test_patch_face_unfinished_and_blocked_are_never_retried(self):
        job = self.accepted_patch()
        path = self.patch_face(job, unfinished=True)
        plan = self.plans()[0]
        self.assertEqual((plan["diagnosis"], plan["mode"]), ("PATCH_FACE_UNFINISHED", "WAIT"))
        self.assertFalse((path / "receipt.json").exists())
        self.assertEqual(self.patch_face(job, blocked=True), path)
        plan = self.plans()[0]
        self.assertEqual((plan["diagnosis"], plan["mode"]), ("PATCH_FACE_BLOCKED", "WAIT"))

    def test_patch_face_tampered_receipt_or_unbound_dist_stays_unverified(self):
        job = self.accepted_patch()
        path = self.patch_face(job)
        receipt = path / "receipt.json"
        raw = receipt.read_bytes()
        self.assertEqual(self.plans()[0]["diagnosis"], "PATCH_FACE_RECORDED")
        for change in (
            lambda obj: obj.update(accepted=True),
            lambda obj: obj.update(composition="0" * 64),
            lambda obj: obj["build"].update(evidence="0" * 64),
            lambda obj: obj["build"].update(dist="0" * 64),
            lambda obj: obj["build"].update(directory=str(job / "face-Aa0bb2" / "dist")),
            lambda obj: obj["build"].update(directory=str(path / "landing-Aa0bb2" / "dist")),
        ):
            obj = json.loads(raw)
            change(obj)
            write(receipt, obj)
            plan = self.plans()[0]
            self.assertEqual((plan["diagnosis"], plan["mode"]), ("PATCH_FACE_UNVERIFIED", "WAIT"))

    def test_patch_face_foreign_order_is_rejected_even_with_matching_seal_and_proof(self):
        job = self.accepted_patch()
        self.patch_face(job, approval="9" * 64)
        plan = self.plans()[0]
        self.assertEqual((plan["diagnosis"], plan["mode"]), ("PATCH_FACE_UNVERIFIED", "WAIT"))

    def test_patch_face_cannot_replace_host_evidence_or_choose_between_seals(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job)
        write(path, report)
        host = self.plans()[0]
        self.patch_face(job)
        combined = self.plans()[0]
        self.assertEqual(combined["diagnosis"], host["diagnosis"])
        self.assertEqual(combined["next"], host["next"])
        self.assertEqual(combined["faceDiagnosis"], "PATCH_FACE_RECORDED")
        self.assertNotIn("patchPair", combined)
        self.assertTrue({"REPEAT_TOUCH", "REPEAT_BUILD"} <= set(combined["forbidden"]))
        self.assertTrue({"CONFIRMED_SEAL", "VERIFY_CHANGED_OUTPUT"} <= set(combined["requires"]))
        self.patch_face(job, public=True)
        disputed = self.plans()[0]
        self.assertEqual(disputed["faceDiagnosis"], "PATCH_FACE_UNVERIFIED")
        self.assertIn("UNAMBIGUOUS_FACE_EVIDENCE", disputed["requires"])
        self.assertIn("REPEAT_BUILD", disputed["forbidden"])

    def test_patch_pair_holds_on_either_conflict_without_leaking_private_bindings(self):
        job = self.accepted_patch()
        self.patch_face(job)
        for change in (
            dict(seal="f" * 64),
            dict(candidate="a" * 64),
            dict(seal="f" * 64, candidate="b" * 64),
        ):
            with self.subTest(change=change):
                path, report = self.host_receipt(job, **change)
                write(path, report)
                before = {p: p.stat().st_mtime_ns for p in job.rglob("*")}
                mixed = self.card_plan(job)
                for plan in (self.plans()[0], mixed):
                    self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "HOLD"))
                    self.assertEqual(plan["patchPair"], "MISMATCH")
                    self.assertEqual(plan["diagnosis"], "HOST_CHECKED")
                    self.assertEqual(plan["faceDiagnosis"], "PATCH_FACE_RECORDED")
                    needs = {"MATCHED_COMPOSITION", "MATCHED_CANDIDATE"}
                    bans = {"REPEAT_BUILD", "REPEAT_TOUCH", "ACCEPT"}
                    self.assertTrue(needs <= set(plan["requires"]))
                    self.assertTrue(bans <= set(plan["forbidden"]))
                    self.assertNotRegex(json.dumps(plan), "[a-f0-9]{32,}")
                self.assertEqual(mixed["surfaces"]["landing"]["diagnosis"], "HOST_CHECKED")
                self.assertEqual(mixed["surfaces"]["face"]["diagnosis"], "PATCH_FACE_RECORDED")
                self.assertEqual(before, {p: p.stat().st_mtime_ns for p in job.rglob("*")})

    def test_patch_pair_mismatch_preserves_blocked_host_review_and_face_failure(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job, candidate="a" * 64)
        report.update(status="blocked", code="SCRIPT")
        report["attempts"][0]["interaction"] = dict(ok=False, code="SCRIPT", startedInput=False)
        write(path, report)
        self.patch_face(job, blocked=True)
        plan = self.plans()[0]
        self.assertEqual((plan["next"], plan["patchPair"]), ("HOLD", "MISMATCH"))
        self.assertEqual(plan["diagnosis"], "HOST_STARTUP_BLOCKED")
        self.assertEqual(plan["faceDiagnosis"], "PATCH_FACE_BLOCKED")
        self.assertIn("REVIEW_FACE_EVIDENCE", plan["requires"])
        self.assertIn(plan["host"]["review"], plan["requires"])
        self.assertEqual(plan["host"]["receiptHash"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_patch_pair_interrupted_intents_hold_and_unverified_intents_never_pair(self):
        job = self.accepted_patch()
        self.patch_face(job, unfinished=True)
        path, report = self.host_receipt(job, seal="f" * 64)
        first = report["attempts"][0]
        marker = path.parent / "intent.json"
        write(
            marker,
            dict(
                version=1,
                plan=report["plan"],
                seal=report["seal"],
                candidate=first["candidate"],
                dist=first["dist"],
                gesture="9" * 64,
            ),
        )
        plan = self.plans()[0]
        self.assertEqual((plan["next"], plan["patchPair"]), ("HOLD", "MISMATCH"))
        self.assertEqual(plan["diagnosis"], "HOST_INTERRUPTED")
        self.assertEqual(plan["faceDiagnosis"], "PATCH_FACE_UNFINISHED")
        self.assertTrue({"REVIEW_HOST_INTENT", "REVIEW_BUILD_INTENT"} <= set(plan["requires"]))
        write(marker, {})
        invalid = self.plans()[0]
        self.assertEqual((invalid["next"], invalid["diagnosis"]), ("HOLD", "HOST_UNVERIFIED"))
        self.assertNotIn("patchPair", invalid)

    def card_plan(self, job, *, mixed=True):
        targets = ["opencard/src/view.ts"] + (["src/page.ts"] if mixed else [])
        row = dict(status="accepted", scope="patch", phase="package", metered=dict(test=1))
        spec = dict(project="card_123_ext", local=targets, acceptance="patch")
        plan = fleet.propose(row, spec, dict(steps=[call("test", 1)]), False)
        with fleet.opened(None, job, directory=True) as fd:
            return fleet.patch_advice(fd, job, plan)

    def test_patch_face_only_uses_local_preflight_before_separate_platform_and_device(self):
        job = self.accepted_patch()
        self.patch_face(job)
        plan = self.card_plan(job, mixed=False)
        self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "--audit-engineering"))
        self.assertEqual(plan["stage"], "ENGINEERING_CHECKS")
        self.assertEqual(plan["laterRequires"], ["PLATFORM_PROOF", "DEVICE_PROOF"])
        self.assertTrue(set(plan["laterRequires"]).isdisjoint(plan["requires"]))
        self.assertTrue({"REPEAT_BUILD", "ASSUME_DEVICE", "ACCEPT"} <= set(plan["forbidden"]))
        self.assertIn("CONFIRMED_COMPOSITION", plan["requires"])
        self.assertNotIn("PACKAGE_PERMISSION", plan["requires"])

    def test_patch_face_mixed_preserves_pending_landing_and_all_holds(self):
        job = self.accepted_patch()
        self.patch_face(job)
        plan = self.card_plan(job)
        self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "REVIEW_SURFACES"))
        self.assertEqual(plan["surfaces"]["landing"]["diagnosis"], "PENDING")
        self.assertEqual(plan["surfaces"]["face"]["diagnosis"], "PATCH_FACE_RECORDED")
        self.assertTrue({"CONFIRMED_HOST_INPUT", "VERIFY_CARD_RUNTIME"} <= set(plan["requires"]))
        self.assertIn("REPEAT_BUILD", plan["forbidden"])
        self.assertNotIn("--audit-engineering", json.dumps(plan))
        path, report = self.host_receipt(job)
        report.update(status="blocked", code="SCRIPT")
        report["attempts"][0]["interaction"] = dict(ok=False, code="SCRIPT", startedInput=False)
        write(path, report)
        both = self.card_plan(job)
        self.assertEqual(both["diagnosis"], "HOST_STARTUP_BLOCKED")
        self.assertEqual(both["faceDiagnosis"], "PATCH_FACE_RECORDED")
        self.assertIn("receiptHash", both["host"])
        self.assertTrue({"REPEAT_TOUCH", "REPEAT_BUILD"} <= set(both["forbidden"]))
        self.assertTrue({"CONFIRMED_SEAL", "VERIFY_CARD_RUNTIME"} <= set(both["requires"]))
        self.assertEqual(len(both["requires"]), len(set(both["requires"])))
        self.assertNotIn("--audit-engineering", json.dumps(both))

    def test_patch_face_mixed_preserves_pending_face_and_unfinished_intent(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job)
        write(path, report)
        plan = self.card_plan(job)
        self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "REVIEW_SURFACES"))
        self.assertEqual(plan["surfaces"]["landing"]["diagnosis"], "HOST_CHECKED")
        self.assertEqual(plan["surfaces"]["face"]["diagnosis"], "PENDING")
        self.assertTrue({"CONFIRMED_COMPOSITION", "CONFIRMED_SEAL"} <= set(plan["requires"]))
        self.assertIn("REPEAT_TOUCH", plan["forbidden"])
        self.assertNotIn("--verify-host", json.dumps(plan))
        self.patch_face(job, unfinished=True)
        both = self.card_plan(job)
        self.assertEqual(both["mode"], "WAIT")
        self.assertEqual(both["next"], "HOLD")
        self.assertEqual(both["faceDiagnosis"], "PATCH_FACE_UNFINISHED")
        self.assertIn("REVIEW_BUILD_INTENT", both["requires"])
        self.assertTrue({"REPEAT_TOUCH", "REPEAT_BUILD"} <= set(both["forbidden"]))
        self.assertNotIn("--verify-face", json.dumps(both))

    def test_patch_face_mixed_never_discards_a_hold_or_repeats_a_completed_step(self):
        job = self.accepted_patch()
        self.patch_face(job, blocked=True)
        alone = self.card_plan(job)
        self.assertEqual((alone["next"], alone["mode"]), ("REVIEW_SURFACES", "WAIT"))
        self.assertEqual(alone["surfaces"]["face"]["diagnosis"], "PATCH_FACE_BLOCKED")
        self.assertIn("REVIEW_FACE_EVIDENCE", alone["requires"])
        self.assertNotIn("PACKAGE_PERMISSION", alone["requires"])
        marker, _ = self.host_receipt(job)
        write(marker, {})
        blocked = self.card_plan(job)
        self.assertEqual((blocked["next"], blocked["mode"]), ("HOLD", "WAIT"))
        self.assertEqual(blocked["diagnosis"], "HOST_UNVERIFIED")
        self.assertIn("UNAMBIGUOUS_HOST_EVIDENCE", blocked["requires"])
        self.assertIn("REVIEW_FACE_EVIDENCE", blocked["requires"])
        self.assertTrue({"REPEAT_TOUCH", "REPEAT_BUILD", "ACCEPT"} <= set(blocked["forbidden"]))

    def test_patch_face_project_preflight_requires_pending_review_and_matching_adapter(self):
        row = dict(status="needs_review", scope="project", phase="package", metered=dict(test=1))
        spec = dict(project="card_123_ext", acceptance="project")
        state = dict(steps=[call("test", 1)], evidence=dict(adapter="douyin", scope="project"))
        plan = fleet.propose(row, spec, state, False)
        self.assertEqual((plan["mode"], plan["next"]), ("WAIT", "--audit-engineering"))
        self.assertEqual(plan["stage"], "ENGINEERING_CHECKS")
        self.assertEqual(plan["laterRequires"], ["PLATFORM_PROOF", "DEVICE_PROOF"])
        self.assertTrue(set(plan["laterRequires"]).isdisjoint(plan["requires"]))
        for r, s, data in (
            (dict(row, status="accepted"), spec, state),
            (row, dict(spec, project=PROJECT), state),
            (row, spec, dict(state, evidence=dict(adapter="other", scope="project"))),
            (row, spec, dict(state, evidence=dict(adapter="douyin", scope="patch"))),
            (row, spec, dict(state, continuation=True)),
        ):
            result = fleet.propose(r, s, data, False)
            self.assertEqual(result["mode"], "WAIT")
            self.assertNotIn("--audit-engineering", json.dumps(result))

    def test_patch_face_local_scope_selects_only_advisory_checks(self):
        card = "opencard/src/view.ts"
        row = dict(status="accepted", scope="patch", phase="package", metered=dict(test=1))
        state = dict(steps=[call("test", 1)])

        def plan(project, targets):
            return fleet.propose(row, dict(project=project, local=targets), state, False)

        self.assertEqual(plan(PROJECT, [card])["next"], "--verify-host")
        plans = [plan("card_123_ext", targets) for targets in [[card], [card, "src/page.ts"]]]
        self.assertEqual([p["next"] for p in plans], ["--verify-face", "REVIEW_SURFACES"])
        self.assertTrue(all(p["mode"] == "WAIT" for p in plans))

    def host_receipt(self, job, *, seal="b" * 64, candidate="c" * 64):
        receipt = job / "host-check-a1B2c3" / "receipt.json"
        report = dict(
            accepted=False,
            canAccept=False,
            platform=False,
            device=False,
            scope="landing",
            plan="f" * 64,
            seal=seal,
            status="host_checked",
            code="OBSERVED",
        )
        proof = dict(seal=report["seal"], candidate=candidate, dependencies="d" * 64, dist="e" * 64)
        evidence = hashlib.sha256(json.dumps(proof, separators=(",", ":")).encode()).hexdigest()
        del proof["seal"]
        check = dict(
            ok=True,
            code="OBSERVED",
            actions=1,
            frames=["8" * 64, "9" * 64],
            directory=str(job / "landing-ABC123" / "host-DEF456"),
            claim=dict(ready=True, absentBefore=True, visibleAfter=True),
        )
        report["attempts"] = [
            dict(
                profile="ordinary",
                structure=True,
                partial=False,
                replayed=True,
                observationOnly=False,
                build=True,
                evidence=evidence,
                interaction=check,
                **proof,
            )
        ]
        return receipt, report

    def test_replan_historical_host_receipt_stops_touch_without_path_reads(self):
        job = self.accepted_patch()
        default = self.run_cli()
        path, report = self.host_receipt(job)
        write(path, report)
        self.assertEqual(self.run_cli(), default)
        with mock.patch.object(fleet, "opened", wraps=fleet.opened) as opened:
            (plan,) = self.plans()
            self.assertFalse(
                any(
                    str(c.args[1]).endswith((".png", "DEF456", "ABC123"))
                    for c in opened.call_args_list
                )
            )
        self.assertEqual(plan["diagnosis"], "HOST_CHECKED")
        self.assertEqual(plan["host"], dict(historical=True, current=False, accepted=False))
        self.assertEqual(plan["mode"], "WAIT")
        self.assertIn("REPEAT_TOUCH", plan["forbidden"])
        self.assertNotIn("--verify-host", json.dumps(plan))
        attempt = report["attempts"][0]
        attempt.update(partial=True, observationOnly=True)
        write(path, dict(report, status="observed"))
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_OBSERVED")
        for code, started, expected in (
            ("CLAIM_READY", False, "HOST_STARTUP_BLOCKED"),
            ("CLAIM_EFFECT", True, "HOST_INTERACTION_BLOCKED"),
        ):
            attempt["interaction"] = dict(ok=False, code=code, startedInput=started)
            write(path, dict(report, status="blocked", code=code))
            self.assertEqual(self.plans()[0]["diagnosis"], expected)
        for k in ("interaction", "dependencies", "dist", "evidence"):
            del attempt[k]
        attempt["build"] = False
        write(path, dict(report, status="blocked", code="DEPENDENCIES"))
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_BUILD_BLOCKED")

    def fallback_receipt(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job)
        first = report["attempts"][0]
        profile = "offline-probe"
        other = dict(first, profile=profile, observationOnly=True, dist="2" * 64)
        proof = dict(
            seal=report["seal"],
            candidate=other["candidate"],
            dependencies=other["dependencies"],
            dist=other["dist"],
            h5Profile=profile,
            observationOnly=True,
        )
        other["evidence"] = hashlib.sha256(
            json.dumps(proof, separators=(",", ":")).encode()
        ).hexdigest()
        first["interaction"] = dict(ok=False, code="CLAIM_READY", startedInput=False)
        first["observation"] = dict(
            ok=False,
            code="SCRIPT",
            startedInput=False,
            diagnostic=dict(
                untrusted=True, limited=False, firstScript=dict(type="TYPE_ERROR", phase="READY")
            ),
        )
        report.update(status="observed", attempts=[first, other])
        return path, report

    def test_host_fallback_is_one_restricted_history_never_a_second_touch(self):
        path, report = self.fallback_receipt()
        first = report["attempts"][0]
        write(path, report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_OBSERVED")
        first["interaction"]["startedInput"] = True
        write(path, report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_UNVERIFIED")

    def test_host_replan_refuses_inconsistent_or_blocked_diagnostic_history(self):
        path, report = self.fallback_receipt()
        first = report["attempts"][0]
        script = first["observation"]
        d = script["diagnostic"]
        for bad in (
            dict(script, diagnostic=dict(untrusted=True, limited=False)),
            dict(script, diagnostic=dict(untrusted=True, firstScript=d["firstScript"])),
            dict(script, diagnostic=dict(d, loadHints=dict(untrusted=True, limited=0))),
            dict(script, diagnostic=dict(d, failure=dict(faults=["TYPE"] * 8 + ["SECURITY"]))),
            dict(script, diagnostic=dict(d, failure=dict(cspGroup="CONNECT"))),
            dict(script, accepted=True),
            dict(script, code="OBSERVED"),
            dict(script, startedInput=True),
            {k: v for k, v in script.items() if k != "startedInput"},
            dict(script, diagnostic=dict(untrusted=False)),
            dict(script, diagnostic=dict(untrusted=True, limited=True)),
            dict(script, diagnostic=dict(untrusted=True, failure=dict(consoleGroup="CSP"))),
            dict(script, diagnostic=dict(untrusted=True, failure=dict(faults=["SECURITY"]))),
            dict(script, diagnostic=dict(untrusted=True, loadHints=dict(after={}))),
            dict(script, diagnostic=dict(untrusted=True, policy=dict(reason="MISSING"))),
            dict(script, code="DIAGNOSTIC", actions=0),
        ):
            with self.subTest(bad=bad):
                first["observation"] = bad
                write(path, report)
                (plan,) = self.plans()
                self.assertEqual(plan["diagnosis"], "HOST_UNVERIFIED")
                self.assertNotIn("host", plan)
                self.assertIn("REPEAT_TOUCH", plan["forbidden"])

    def test_host_replan_separates_cold_start_checks_without_copying_page_data(self):
        path, report = self.host_receipt(self.accepted_patch())
        item = report["attempts"][0]
        item["interaction"] = dict(ok=False, code="SCRIPT", startedInput=False)
        report.update(status="blocked", code="SCRIPT")
        for expected, signal in (
            ("CHECK_OFFLINE_POLICY", dict(failure=dict(consoleGroup="CSP"))),
            ("CHECK_GRAPHICS_LINK", dict(failure=dict(program=dict(link="FAILED")))),
            ("CHECK_HOST_BINDINGS", dict(failure=dict(faults=["MISSING_GLOBAL"]))),
            (
                "CHECK_ASSET_INPUTS",
                dict(
                    loadHints=dict(
                        untrusted=True, limited=False, before=dict(exception=["ASSET_DECODE"])
                    )
                ),
            ),
            (
                "CHECK_DATA_INPUTS",
                dict(
                    loadHints=dict(
                        untrusted=True, limited=False, before=dict(warning=["INVALID_JSON"])
                    )
                ),
            ),
            ("CHECK_SCRIPT_LOCATION", dict(firstScript=dict(type="TYPE_ERROR"))),
            ("CHECK_EVIDENCE_LIMIT", dict(limited=True, firstScript=dict(type="TYPE_ERROR"))),
            ("CHECK_STARTUP_EVIDENCE", dict(firstScript=dict(type=SECRET))),
        ):
            item["observation"] = dict(
                ok=False,
                code="SCRIPT",
                startedInput=False,
                diagnostic=dict(untrusted=True, **signal),
            )
            write(path, report)
            (plan,) = self.plans()
            self.assertEqual(plan["mode"], "WAIT")
            self.assertEqual(plan["host"]["review"], expected)
            self.assertIn(expected, plan["requires"])
            self.assertNotIn(SECRET, json.dumps(plan))
            self.assertIn("AUTO_RECOVER", plan["forbidden"])

        del item["observation"]
        item["interaction"]["startedInput"] = True
        write(path, report)
        self.assertEqual(self.plans()[0]["host"]["review"], "CHECK_INPUT_EFFECT")
        item["interaction"] = dict(ok=False, code="CONTEXT_CLOSE_TIMEOUT")
        write(path, dict(report, code="CONTEXT_CLOSE_TIMEOUT"))
        self.assertEqual(self.plans()[0]["host"]["review"], "CHECK_RUNNER_SHUTDOWN")

    def test_host_replan_recognizes_framed_zero_input_only(self):
        path, report = self.fallback_receipt()
        first = report["attempts"][0]
        obs = first["observation"] = dict(
            ok=False,
            code="DIAGNOSTIC",
            actions=0,
            directory=report["attempts"][1]["interaction"]["directory"],
            frames=["e" * 64, "a" * 64],
            diagnostic=dict(untrusted=True, limited=False),
        )
        write(path, report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_OBSERVED")
        for change in (dict(actions=False), dict(actions=1), dict(frames=[]), dict(accepted=True)):
            first["observation"] = dict(obs, **change)
            write(path, report)
            self.assertEqual(self.plans()[0]["diagnosis"], "HOST_UNVERIFIED")

    def comparison_receipt(self):
        path, report = self.fallback_receipt()
        report.update(status="blocked", code="SCRIPT")
        attempt = report["attempts"][1]
        failure = dict(contexts=["webgl2"], program=dict(link="FAILED"))
        attempt.update(
            comparison=dict(attempt["interaction"], graphics="webgl1", observationOnly=True),
            interaction=dict(ok=False, code="SCRIPT", startedInput=False),
            observation=dict(
                ok=False,
                code="SCRIPT",
                startedInput=False,
                diagnostic=dict(
                    untrusted=True,
                    failure=failure,
                    limited=False,
                    firstScript=dict(type="CONSOLE_ERROR", phase="READY"),
                ),
            ),
        )
        return path, report

    def test_host_intent_alone_incomplete_or_invalid_never_recommends_replay(self):
        path, report = self.host_receipt(self.accepted_patch())
        default = self.run_cli()
        marker = path.parent / "intent.json"
        first = report["attempts"][0]
        intent = dict(
            plan=report["plan"],
            seal=report["seal"],
            candidate=first["candidate"],
            dist=first["dist"],
            gesture="9" * 64,
            version=1,
        )

        def blocked(expected="HOST_UNVERIFIED"):
            (plan,) = self.plans()
            self.assertEqual((plan["diagnosis"], plan["mode"]), (expected, "WAIT"))
            self.assertIn("REPEAT_TOUCH", plan["forbidden"])
            self.assertNotIn("host", plan)
            self.assertNotIn("--verify-host", json.dumps(plan))
            self.assertEqual(self.run_cli(), default)

        path.parent.mkdir()
        blocked()
        marker.write_bytes(b'{"plan":')
        blocked()
        write(marker, intent)
        blocked("HOST_INTERRUPTED")
        path.write_bytes(b"{")
        blocked()
        write(path, report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_CHECKED")
        for patch in (
            dict(plan="3" * 64),
            dict(seal="4" * 64),
            dict(dist="2" * 64),
            dict(candidate="2" * 64),
            dict(extra=SECRET),
            dict(version=True),
            dict(version=2),
        ):
            write(marker, dict(intent, **patch))
            blocked()
        write(marker, {k: v for k, v in intent.items() if k != "gesture"})
        blocked()
        write(marker, dict(intent, gesture="A" * 64))
        blocked()
        for target, obj in ((marker, intent), (path, report)):
            write(marker, intent)
            target.write_text(json.dumps(obj))
            blocked()
            write(target, obj)
            target.write_bytes(target.read_bytes() + b"\n")
            blocked()
            write(target, obj)
        extra = path.parent / "extra"
        extra.write_bytes(b"")
        blocked()
        extra.unlink()
        marker.chmod(0o644)
        blocked()
        marker.unlink()
        marker.symlink_to(path)
        blocked()

    def test_host_failure_digest_is_original_bytes_bound_to_first_build(self):
        path, report = self.comparison_receipt()
        first, other = report["attempts"]
        other["observation"]["diagnostic"]["failure"]["driver"] = {"label": SECRET}
        marker = path.parent / "intent.json"
        intent = dict(
            plan=report["plan"],
            seal=report["seal"],
            candidate=first["candidate"],
            dist=first["dist"],
            gesture="9" * 64,
            version=1,
        )
        write(path, report)
        raw = path.read_bytes()

        def receipt_hash():
            (plan,) = self.plans()
            self.assertEqual(plan["diagnosis"], "HOST_INTERACTION_BLOCKED")
            self.assertEqual(plan["mode"], "WAIT")
            return plan["host"]["receiptHash"]

        self.assertEqual(receipt_hash(), hashlib.sha256(raw).hexdigest())
        write(marker, intent)
        self.assertEqual(receipt_hash(), hashlib.sha256(raw).hexdigest())
        write(marker, dict(intent, dist=other["dist"]))
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_UNVERIFIED")
        write(marker, intent)
        old_read = fleet.read

        def change(parent, name, **kwargs):
            obj = old_read(parent, name, **kwargs)
            if name == "receipt.json":
                path.write_bytes(raw + b" ")
            return obj

        with mock.patch.object(fleet, "read", side_effect=change):
            self.assertEqual(self.plans()[0]["diagnosis"], "HOST_UNVERIFIED")

    def test_contradictory_host_failures_cannot_issue_a_hash(self):
        path, report = self.host_receipt(self.accepted_patch())
        report["status"] = "blocked"
        first = report["attempts"][0]
        unchanged = dict(first["interaction"], ok=False, code="UNCHANGED")
        del unchanged["claim"]
        for invalid in (
            dict(ok=False, code="OK"),
            dict(ok=False, code="UNCHANGED"),
            dict(ok=False, code="SCRIPT", startedInput=False, accepted=True),
            dict(ok=False, code="SCRIPT", diagnostic=dict(untrusted=False)),
        ):
            first["interaction"] = invalid
            write(path, dict(report, code=invalid["code"]))
            (plan,) = self.plans()
            self.assertEqual(plan["diagnosis"], "HOST_UNVERIFIED")
            self.assertNotIn("host", plan)
        first["interaction"] = unchanged
        write(path, dict(report, code="UNCHANGED"))
        self.assertEqual(
            self.plans()[0]["host"]["receiptHash"], hashlib.sha256(path.read_bytes()).hexdigest()
        )

    def test_host_comparison_rules_out_touch_only_with_explicit_pre_input_failure(self):
        path, report = self.comparison_receipt()
        second = report["attempts"][1]
        success = second.pop("comparison")
        unchanged = dict(success, ok=False, code="UNCHANGED")
        del unchanged["claim"]
        failure = dict(
            ok=False,
            code="GRAPHICS_UNAVAILABLE",
            startedInput=False,
            graphics="webgl1",
            observationOnly=True,
        )
        write(path, report)
        original = self.plans()
        self.assertEqual(
            original[0]["host"].pop("receiptHash"), hashlib.sha256(path.read_bytes()).hexdigest()
        )
        self.assertEqual(original[0]["diagnosis"], "HOST_STARTUP_BLOCKED")
        self.assertEqual(
            (original[0]["mode"], original[0]["next"]), ("WAIT", "REVIEW_HOST_EVIDENCE")
        )
        self.assertIn("REPEAT_TOUCH", original[0]["forbidden"])
        for sample in (
            success,
            unchanged,
            failure,
            dict(failure, code="SCRIPT", startedInput=True, diagnostic=dict(untrusted=True)),
            dict(ok=False, code="OBSERVATION_TIMEOUT", graphics="webgl1", observationOnly=True),
        ):
            second["comparison"] = sample
            write(path, report)
            compared = self.plans()
            self.assertEqual(
                compared[0]["host"].pop("receiptHash"),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
            if sample.get("startedInput") is not False:
                self.assertEqual(compared[0]["diagnosis"], "HOST_INTERACTION_BLOCKED")
            else:
                self.assertEqual(compared[0]["diagnosis"], "HOST_STARTUP_BLOCKED")
            self.assertEqual(compared[0]["mode"], "WAIT")
            self.assertIn("REPEAT_TOUCH", compared[0]["forbidden"])
            second["observation"]["diagnostic"]["failure"]["program"]["link"] = "MIXED"

    def add_pre_ui(self, job, name="AAAAAA", replay=True):
        path = job / ("host-check-" + name) / "receipt.json"
        _, report = self.host_receipt(job)
        first = report["attempts"][0]
        for k in ("interaction", "dependencies", "dist", "evidence"):
            del first[k]
        first.update(build=False, replayed=replay)
        write(path, dict(report, status="blocked", code="DEPENDENCIES" if replay else "REPLAY"))
        return path

    def test_multiple_records_pick_only_ui_history_regardless_of_timestamp(self):
        path, report = self.comparison_receipt()
        job = path.parent.parent
        build = self.add_pre_ui(job)
        write(path, report)
        self.add_pre_ui(job, "ZZZZZZ", replay=False)
        os.utime(path, (100, 100))
        for moment in (1, 200):
            os.utime(build, (moment, moment))
            (plan,) = self.plans()
            self.assertEqual(plan["diagnosis"], "HOST_INTERACTION_BLOCKED")
            self.assertEqual(
                plan["host"]["receiptHash"], hashlib.sha256(path.read_bytes()).hexdigest()
            )
            self.assertIn("REPEAT_TOUCH", plan["forbidden"])
        write(build.parent / "intent.json", {})
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")

    def test_multiple_histories_refuse_mixed_incomplete_or_no_ui(self):
        job = self.accepted_patch()
        self.add_pre_ui(job)
        self.add_pre_ui(job, "BBBBBB")
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")
        path, report = self.host_receipt(job)
        first = report["attempts"][0]
        write(
            path.parent / "intent.json",
            dict(
                plan=report["plan"],
                seal=report["seal"],
                version=1,
                gesture="9" * 64,
                candidate=first["candidate"],
                dist=first["dist"],
            ),
        )
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")
        write(path, report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_CHECKED")
        write(job / "host-check-ABCDE1" / "receipt.json", report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")

    def test_multi_record_limit_never_opens_excess_history(self):
        job = self.accepted_patch()
        for i in range(129):
            (job / f"host-check-{i:06}").mkdir()
        with mock.patch.object(fleet, "host_record") as records:
            self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")
            records.assert_not_called()

    def test_multi_record_scan_rejects_changed_earlier_receipt(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job)
        write(path, report)
        earlier = self.add_pre_ui(job)
        read = fleet.read

        def change(parent, name, **kwargs):
            record = read(parent, name, **kwargs)
            if name == "receipt.json" and record and record[0]["status"] == "host_checked":
                updated = json.loads(earlier.read_bytes())
                updated["plan"] = "4" * 64
                write(earlier, updated)
            return record

        with mock.patch.object(fleet, "read", side_effect=change):
            self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")

    def test_host_comparison_must_be_one_explicit_authority_free_sample(self):
        path, report = self.comparison_receipt()
        first, second = report["attempts"]
        sample = second["comparison"]
        observation = second["observation"]
        fail = observation["diagnostic"]["failure"]

        def refuse(target, **change):
            old = target.copy()
            target.update(change)
            write(path, report)
            target.clear()
            target.update(old)
            (plan,) = self.plans()
            self.assertEqual((plan["mode"], plan["diagnosis"]), ("WAIT", "HOST_UNVERIFIED"))

        refuse(first, comparison=sample)
        refuse(second["interaction"], startedInput=True)
        refuse(observation, startedInput=True)
        refuse(observation, code="DIAGNOSTIC")
        refuse(fail, contexts="webgl2")
        refuse(fail, contexts=["webgl"])
        refuse(fail["program"], link="OK")
        refuse(sample, observationOnly=False)
        refuse(sample, graphics="webgl2")
        refuse(sample, accepted=True)
        refuse(sample, ok=False)
        refuse(sample, directory=str(self.home))
        refuse(sample, frames=["5" * 64] * 2)
        refuse(sample, claim=dict(ready=True))
        refuse(
            second,
            comparison=dict(
                ok=False, code="SCRIPT", graphics="webgl1", observationOnly=True, startedInput=0
            ),
        )
        refuse(
            second,
            comparison=dict(ok=False, code="OBSERVED", graphics="webgl1", observationOnly=True),
        )

    def test_replan_host_rejects_ambiguous_untrusted_or_changed_evidence(self):
        job = self.accepted_patch()
        path, report = self.host_receipt(job)

        def refused():
            (plan,) = self.plans()
            self.assertEqual((plan["mode"], plan["diagnosis"]), ("WAIT", "HOST_UNVERIFIED"))
            self.assertNotIn("host", plan)

        for changes in (
            dict(status="observed"),
            dict(accepted=True),
            dict(code=SECRET),
            dict(seal="0" * 64),
            dict(attempts=[]),
        ):
            write(path, dict(report, **changes))
            refused()
        for changes in (
            dict(directory=str(self.home)),
            dict(actions=0),
            dict(ok=False),
            dict(frames=["1" * 64] * 2),
        ):
            attempt = report["attempts"][0]
            write(
                path,
                dict(
                    report,
                    attempts=[dict(attempt, interaction=dict(attempt["interaction"], **changes))],
                ),
            )
            refused()
        write(path, report)
        path.parent.chmod(0o755)
        refused()
        path.parent.chmod(0o700)
        path.chmod(0o644)
        refused()
        path.unlink()
        path.symlink_to(self.record)
        refused()
        path.unlink()
        path.parent.rmdir()
        path.parent.symlink_to(self.folder)
        refused()
        path.parent.unlink()
        write(path, report)
        write(job / "host-check-Qwerty" / "receipt.json", report)
        self.assertEqual(self.plans()[0]["diagnosis"], "HOST_AMBIGUOUS")

    def test_desktop_patch_has_no_platform_route(self):
        self.order(
            10,
            status="accepted",
            phase="package",
            steps=[
                call("test", 1),
                call("implement", 2),
                dict(phase="tests", ok=True),
                call("review", 4),
                dict(phase="package", ok=True),
                dict(phase="accept", ok=True),
            ],
            spec_fields={"desktop": True},
        )
        plan = self.plans()[0]
        self.assertEqual(plan["next"], "PREVIEW_DESKTOP")
        self.assertNotIn("surfaces", plan)
        self.assertIn("ASSUME_PROJECT_ACCEPTANCE", plan["forbidden"])

    def desktop_revision(
        self, at, *, status="accepted", spec=None, state=None, ui=False, css=False
    ):
        proposal = dict(
            desktop=True,
            local=[],
            files=["src/desktop/game.js"],
            tests=["src/desktop/maoe.test.mjs"],
            timeoutMs=300000,
            implementationEffort="low",
            subscriptions=dict(kimi=2, codex=2),
            testProtocol="utf8-8000-v1",
        )
        if ui:
            proposal["files"].append("src/desktop/index.html")
            if css:
                proposal["files"].append("src/desktop/style.css")
            proposal["ui"] = dict(
                entry="src/desktop/index.html",
                steps=[
                    dict(action="click", selector="#start"),
                    dict(action="visible", selector="[data-ready]"),
                ],
            )
        parent = self.order(at - 100, spec_fields=proposal)
        current = json.loads((parent / "preview.json").read_text())["spec"]
        link = dict(approval=parent.name, proof="c" * 64)
        current.update(subscriptions=dict(kimi=1, codex=1), maxRepairs=0, priorRevision=link)
        current.update(spec or {})
        reports = ["隔离测试通过 2 项"]
        if css:
            reports[0] += "。CSS 仅检查结构，未验证属性兼容性或视觉效果。"
        steps = [
            dict(call("implement", 1), effort="low"),
            dict(phase="tests", ok=True, report=reports[0]),
        ]
        if ui:
            reports.append("桌面和窄屏各通过 2 步，已观察到交互结果。")
            steps.append(dict(phase="ui", ok=True, report=reports[-1]))
        steps.extend([call("review", len(steps) + 1), dict(phase="package", ok=True)])
        if status == "accepted":
            steps.append(dict(phase="accept", ok=True))
        fields = dict(
            steps=steps,
            frame="e" * 64,
            inherited="d" * 64,
            author="kimi",
            tester="codex",
            feedback=reports,
        )
        fields.update(state or {})
        job = self.order(at, status=status, phase="package", spec_fields=current, **fields)
        data = json.loads((job / "state.json").read_text())
        write(job / "state.json", dict(data, bundle=dict(approval=job.name)))
        marker = self.orders / f"desktop-revision-{parent.name}.json"
        batch = self.orders / f"desktop-030-{hashlib.sha256(PROJECT.encode()).hexdigest()}.json"
        for path in (marker, batch):
            write(path, dict(approval=job.name, proof=link["proof"]))
        return job, marker

    def revision_plan(self, at):
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        result = self.run_cli(since=str(at), replan=True)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.home.rglob("*")})
        self.assertTrue(result["readOnly"] and result["advisoryOnly"])
        self.assertFalse(result["authorized"])
        item = result["items"][0]
        row, plan = item["orders"][0], item["plans"][0]
        self.assertEqual(row["metered"], dict(test=0, implement=1, review=1))
        self.assertEqual(row["tests"], dict(passed=1, failed=0))
        self.assertNotIn("surfaces", plan)
        self.assertNotIn("laterRequires", plan)
        return plan

    def test_desktop_revision_counts_only_new_calls_and_keeps_review_gate(self):
        for at, ui, css in ((110, False, False), (111, True, False), (112, True, True)):
            self.desktop_revision(at, status="needs_review", ui=ui, css=css)
            self.assertEqual(self.revision_plan(at)["diagnosis"], "NEEDS_REVIEW")
            self.desktop_revision(at, ui=ui, css=css)
            plan = self.revision_plan(at)
            self.assertEqual(plan["diagnosis"], "DESKTOP_PATCH")
            self.assertEqual(plan["next"], "PREVIEW_DESKTOP")
            self.assertIn("ASSUME_PROJECT_ACCEPTANCE", plan["forbidden"])
        self.assertEqual(self.revision_plan(110)["diagnosis"], "UNKNOWN_USAGE")

    def test_desktop_revision_ui_requires_batch_claim_and_passing_interaction(self):
        job, marker = self.desktop_revision(110, ui=True)
        (batch,) = self.orders.glob("desktop-030-*.json")
        batch.unlink()
        self.assertEqual(self.revision_plan(110)["diagnosis"], "UNKNOWN_USAGE")
        batch.write_text('{"proof":"other",' + marker.read_text()[1:])
        self.assertEqual(self.revision_plan(110)["diagnosis"], "UNKNOWN_USAGE")
        write(batch, json.loads(marker.read_text()))
        path = job / "state.json"
        state = json.loads(path.read_text())
        state["steps"][2]["report"] = "unsupported"
        write(path, state)
        self.assertEqual(self.revision_plan(110)["diagnosis"], "UNKNOWN_USAGE")

    def test_desktop_revision_css_caveat_is_exact_and_bound_to_the_style(self):
        suffix = "。CSS 仅检查结构，未验证属性兼容性或视觉效果。"
        for at, css in ((110, False), (111, True)):
            job, _ = self.desktop_revision(at, ui=True, css=css)
            path = job / "state.json"
            state = json.loads(path.read_text())
            for count, text in ((2, "" if css else suffix), (2, suffix[:-1]), (65, suffix)):
                report = f"隔离测试通过 {count} 项{text}"
                state["steps"][1]["report"] = state["feedback"][0] = report
                write(path, state)
                self.assertEqual(self.revision_plan(at)["diagnosis"], "UNKNOWN_USAGE")

    def test_desktop_revision_rejects_unbound_or_cross_scope_inheritance(self):
        changes = (
            dict(state=dict(inherited=True)),
            dict(state=dict(inherited="A" * 64)),
            dict(state=dict(tester="kimi")),
            dict(state=dict(repairs=1)),
            dict(state=dict(usageIncomplete=True)),
            dict(spec=dict(priorRevision={"approval": "x"})),
            dict(spec=dict(desktop=False)),
            dict(spec=dict(subscriptions=dict(kimi=True, codex=1))),
            dict(spec=dict(local=["src/other.js"])),
            dict(spec=dict(testProtocol="other")),
        )
        for index, change in enumerate(changes):
            at = 110 + index
            self.desktop_revision(at, **change)
            self.assertEqual(self.revision_plan(at)["diagnosis"], "UNKNOWN_USAGE")
        job, marker = self.desktop_revision(120)
        marker.unlink()
        self.assertEqual(self.revision_plan(120)["diagnosis"], "UNKNOWN_USAGE")
        job, marker = self.desktop_revision(121)
        write(marker, dict(approval=job.name, proof="a" * 64))
        self.assertEqual(self.revision_plan(121)["diagnosis"], "UNKNOWN_USAGE")
        job, marker = self.desktop_revision(122)
        write(marker, dict(approval="a" * 64, proof="c" * 64))
        self.assertEqual(self.revision_plan(122)["diagnosis"], "UNKNOWN_USAGE")
        job, marker = self.desktop_revision(123)
        write(marker, dict(approval=job.name, proof="c" * 64, extra=True))
        self.assertEqual(self.revision_plan(123)["diagnosis"], "UNKNOWN_USAGE")

    def test_replan_acceptance_is_scoped_and_conditional(self):
        steps = [
            call("test", 1),
            call("implement", 2),
            dict(phase="tests", ok=True),
            call("review", 4),
            dict(phase="package", ok=True),
        ]
        self.order(10, status="needs_review", phase="package", steps=steps)
        accepted = [*steps, dict(phase="accept", ok=True)]
        self.order(11, status="accepted", phase="package", steps=accepted)
        self.order(
            12,
            status="accepted",
            phase="package",
            steps=accepted,
            spec_fields={"acceptance": "project"},
        )
        unknown = self.order(13, status="accepted", phase="package", steps=accepted)
        (unknown / "test-1.receipt.json").unlink()
        stopped = self.order(14, status="accepted", phase="package", steps=accepted)
        write(stopped / "stop.json", dict(at=41))
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        plans = self.plans()
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.home.rglob("*")})
        self.assertEqual(
            [p["diagnosis"] for p in plans],
            ["NEEDS_REVIEW", "ACCEPTED_PATCH", "ACCEPTED_PROJECT", "UNKNOWN_USAGE", "CANCELLED"],
        )
        self.assertEqual([p["mode"] for p in plans], ["WAIT", "OFFLINE", "WAIT", "WAIT", "WAIT"])
        self.assertEqual(plans[1]["next"], "--verify-host")
        self.assertIn("CONFIRMED_HOST_INPUT", plans[1]["requires"])
        self.assertEqual(plans[2]["stage"], "ENGINEERING_CHECKS")
        self.assertEqual(plans[2]["laterRequires"], [])
        self.assertNotIn("DEVICE_PROOF", plans[2]["requires"])

    def test_replan_unknown_pending_change_and_cancel_never_scheduled(self):
        p = call("test", 1, pending=True)
        self.order(10, status="check_usage", code="LIMIT", steps=[p], pending=p)
        self.order(11, status="stopped", code="CANCELLED")
        self.order(12, status="failed", code="CHANGED")
        self.order(13, status="interrupted", code="CLOUD_UNREACHABLE")
        self.order(
            14,
            status="failed",
            code="TEST_PROTOCOL",
            steps=[dict(call("test", 1), unconfirmed=True)],
        )
        plans = self.plans()
        self.assertEqual(
            [p["diagnosis"] for p in plans],
            ["UNKNOWN_USAGE", "CANCELLED", "CHANGED", "CLOUD_UNREACHABLE", "UNKNOWN_USAGE"],
        )
        self.assertTrue(all(p["mode"] == "WAIT" and not p["next"].startswith("--") for p in plans))
        self.record.write_text(self.record.read_text().replace(RELEASE, "2" * 40))
        bad = self.run_cli(replan=True, exit_code=2)["items"][0]["plans"]
        self.assertEqual((bad[0]["mode"], bad[0]["diagnosis"]), ("WAIT", "BASE"))

    def test_replan_active_or_stale_marker_holds_all_orders(self):
        job = self.order(9, status="running", pid=os.getpid())
        self.order()
        self.assertEqual(self.plans()[0]["mode"], "WAIT")
        write(self.orders / "active.json", dict(approval=job.name, pid=os.getpid()))
        self.assertEqual(self.plans()[0]["mode"], "WAIT")
        with mock.patch.object(os, "kill", side_effect=ProcessLookupError):
            (plan,) = self.plans()
            self.assertEqual((plan["mode"], plan["diagnosis"]), ("WAIT", "STALE_MARKER"))

    def test_replan_release_and_active_drift_wait(self):
        job = self.order()

        def ahead(repo, *args):
            if repo == self.folder / "tool" and args[0] == "rev-parse":
                return "9" * 40
            return self.git(repo, *args)

        with mock.patch.object(lab, "git", side_effect=ahead):
            (plan,) = self.plans()
            self.assertEqual((plan["diagnosis"], plan["mode"]), ("TOOL_VERSION", "WAIT"))

        original = fleet.read

        def changed(parent, name, **options):
            result = original(parent, name, **options)
            if name == "preview.json":
                write(self.orders / "active.json", dict(approval=job.name, pid=os.getpid()))
            return result

        with mock.patch.object(fleet, "read", side_effect=changed):
            item = self.run_cli(replan=True, exit_code=2)["items"][0]
            self.assertEqual((item["code"], item["plans"][0]["mode"]), ("CHANGED", "WAIT"))
            self.assertNotIn("orders", item)

    def test_replan_failed_first_item_and_release_are_fail_closed(self):
        self.order()
        first, second = self.run_cli("../" + SECRET, PROJECT, replan=True, exit_code=2)["items"]
        self.assertEqual(first["plans"][0]["mode"], "WAIT")
        self.assertEqual(second["plans"][0]["next"], "--audit-route")
        self.tool.write_bytes(b"old")
        result = self.run_cli(replan=True, exit_code=2)
        self.assertTrue(result["advisoryOnly"])
        self.assertFalse(result["authorized"])
        self.assertEqual(result["code"], "RELEASE")
        self.assertNotIn("items", result)

    def test_release_content_and_record_base(self):
        self.assertEqual(self.run_cli()["items"][0]["orders"], [])
        self.record.write_text(self.record.read_text().replace(RELEASE, "2" * 40))
        self.assertEqual(self.run_cli(exit_code=2)["items"][0]["code"], "BASE")
        self.tool.write_bytes(b"old")
        with mock.patch.object(lab, "binding") as binding:
            self.assertEqual(self.run_cli(exit_code=2)["code"], "RELEASE")
            binding.assert_not_called()

    def test_invalid_input_and_single_item_failure_do_not_echo(self):
        self.assertEqual(self.run_cli(since=SECRET, exit_code=2)["code"], "INPUT")
        self.assertEqual(self.run_cli(release=SECRET, exit_code=2)["code"], "INPUT")
        rows = self.run_cli("../" + SECRET, PROJECT, exit_code=2)["items"]
        self.assertEqual([row["index"] for row in rows], [1, 2])
        self.assertEqual([row["status"] for row in rows], ["blocked", "checked"])

    def test_window_and_unresolved_usage_are_separate(self):
        failed = call("implement", 1, pending=True)
        self.order(8, status="check_usage", phase="implement", steps=[failed], pending=failed)
        self.order(
            9,
            status="failed",
            phase="validate",
            steps=[dict(failed, unconfirmed=True)],
            reservedRetry={"node": failed["node"]},
        )
        self.order()
        old = self.run_cli()["items"][0]
        self.assertEqual(old["previous"], dict(orders=2, frozen=1, incompleteCalls=2))
        self.assertEqual([item["status"] for item in old["orders"]], ["preview"])

    def test_marker_and_pending_are_not_metered(self):
        step = call("test", 1, pending=True)
        job = self.order(status="running", steps=[step], pending=step, pid=os.getpid())
        write(self.orders / "active.json", dict(approval=job.name, pid=os.getpid()))
        row = self.run_cli()["items"][0]
        self.assertEqual(row["marker"], "LIVE")
        run = row["orders"][0]
        self.assertEqual(run["status"], "running")
        self.assertEqual(run["pending"], "test")
        self.assertEqual(run["metered"]["test"], 0)
        self.assertEqual(run["incompleteCalls"], 0)
        with mock.patch.object(os, "kill", side_effect=ProcessLookupError):
            row = self.run_cli()["items"][0]
        self.assertEqual(row["marker"], "STALE")
        self.assertEqual(row["orders"][0]["incompleteCalls"], 1)

    def test_metered_repair_review_and_local_acceptance(self):
        steps = [
            call("test", 1),
            call("implement", 2),
            dict(phase="tests", ok=False),
            call("implement", 4),
            dict(phase="tests", ok=True),
            call("review", 6),
            dict(phase="package", ok=True),
        ]
        baseline = dict(kind="assertion", tests=5, failures=1, testHash="d" * 64)
        self.order(
            status="needs_review", phase="package", steps=steps, repairs=1, baseline=baseline
        )
        self.order(
            11,
            status="accepted",
            phase="package",
            repairs=1,
            steps=[*steps, dict(phase="accept", ok=True)],
        )
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        ready, accepted = self.run_cli()["items"][0]["orders"]
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.home.rglob("*")}, before)
        self.assertEqual(ready["status"], "needs_review")
        self.assertEqual(ready["metered"], dict(test=1, implement=2, review=1))
        self.assertEqual(ready["tests"], dict(passed=1, failed=1))
        self.assertEqual(ready["repairs"], 1)
        self.assertEqual(ready["baseline"], dict(kind="assertion", tests=5, failures=1))
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(accepted["scope"], "patch")

    def test_baseline_failure_is_not_implementation_or_acceptance(self):
        self.order(
            status="failed", phase="implement", code="BASELINE_GREEN", steps=[call("test", 1)]
        )
        run = self.run_cli()["items"][0]["orders"][0]
        self.assertEqual(run["metered"], dict(test=1, implement=0, review=0))
        self.assertEqual(run["baseline"], dict(kind="unproven"))
        self.assertEqual(run["code"], "BASELINE_GREEN")

    def test_review_rejection_and_partial_usage_are_independent(self):
        retry = call("implement", 5, pending=True)
        retry.update(input=2000, output=16384)
        steps = [
            call("test", 1),
            call("implement", 2),
            dict(phase="tests", ok=True),
            dict(call("review", 4), ok=False, report=SECRET),
            retry,
        ]
        self.order(
            status="check_usage",
            phase="implement",
            code="LIMIT",
            steps=steps,
            pending=retry,
            repairs=1,
        )
        row = self.run_cli()["items"][0]["orders"][0]
        self.assertEqual(row["metered"], dict(test=1, implement=1, review=1))
        self.assertEqual(row["reviews"], dict(approved=0, rejected=1))
        self.assertEqual(row["tests"], dict(passed=1, failed=0))
        self.assertEqual(row["incompleteCalls"], 1)

    def test_only_registered_metadata_is_opened(self):
        job = self.order(status="failed", phase="test", steps=[call("test", 1)])
        for filename in ("test-1.task.md", "test-1.txt", "test-1.failure.json", "log.txt"):
            (job / filename).symlink_to(self.record)
        allowed = [
            "preview.json",
            "state.json",
            "test-1.request.json",
            "test-1.receipt.json",
            "active.json",
        ]
        with mock.patch.object(fleet, "read", wraps=fleet.read) as calls:
            result = self.run_cli()
        self.assertEqual(result["items"][0]["orders"][0]["metered"]["test"], 1)
        self.assertTrue(all(entry.args[1] in allowed for entry in calls.call_args_list))
        req = job / "test-1.request.json"
        req.write_text(req.read_text().replace("b" * 64, "c" * 64))
        self.assertEqual(self.run_cli()["items"][0]["orders"][0]["metered"]["test"], 0)

    def test_corrupt_or_foreign_state_is_never_accepted(self):
        job = self.order(status="accepted", steps=[dict(phase="accept", ok=True)])
        self.assertEqual(self.run_cli(exit_code=2)["items"][0]["status"], "blocked")
        (job / "state.json").unlink()
        (job / "state.json").symlink_to(self.record)
        self.assertEqual(self.run_cli(exit_code=2)["items"][0]["code"], "ORDER")
        (job / "state.json").unlink()
        write(job / "state.json", dict(status=SECRET, phase="test", steps=[], repairs=0))
        self.assertEqual(self.run_cli(exit_code=2)["items"][0]["code"], "ORDER")
        (job / "state.json").unlink()
        write(job / "preview.json", dict(approval=job.name, at=10, spec={"project": SECRET}))
        self.assertEqual(self.run_cli(exit_code=2)["items"][0]["code"], "ORDER")

    def test_missing_meter_and_unknown_failure_strings(self):
        job = self.order(status="failed", phase="implement", code=SECRET, steps=[call("test", 1)])
        self.assertEqual(self.run_cli()["items"][0]["orders"][0]["code"], "OTHER")
        (job / "test-1.receipt.json").unlink()
        run = self.run_cli()["items"][0]["orders"][0]
        self.assertEqual(run["metered"]["test"], 0)
        self.assertEqual(run["incompleteCalls"], 1)

    def build_record(
        self,
        side,
        *,
        release=RELEASE,
        tag="",
        public=False,
        fail=None,
        incomplete=False,
        legacy=False,
        **extra,
    ):
        seal = hashlib.sha256((side + tag + release).encode()).hexdigest()
        path = self.orders.parent / "builds" / ("baseline-" + ("Abc123" if legacy else seal))
        intent = dict(
            scope="baseline",
            surface=side,
            accepted=False,
            canAccept=False,
            platform=False,
            device=False,
            interactions=0,
            modelCalls=0,
            release=release,
            base="a" * 64,
            candidate="b" * 64,
            seal=seal,
            files=8,
        )
        if side == "face":
            intent["projection"] = "c" * 64
        if public:
            intent.update(packages="public-locked", packageCount=2)
        intent.update(extra)
        write(path / "intent.json", intent)
        if incomplete:
            return path
        if fail:
            build = dict(ok=False, code=fail, stage="BUILD", reason=SECRET)
        else:
            output = path / (side + "-Aa0bb2") / "dist"
            output.mkdir(parents=True)
            evidence = dict(
                seal=seal, candidate=intent["candidate"], dependencies="d" * 64, dist="e" * 64
            )
            if side == "face":
                evidence.update(surface=side, projection=intent["projection"])
            raw = json.dumps(evidence, separators=(",", ":")).encode()
            build = dict(
                ok=True,
                code="OK",
                directory=str(output),
                dependencies="d" * 64,
                dist="e" * 64,
                files=2,
                bytes=7,
                evidence=hashlib.sha256(raw).hexdigest(),
            )
            if public:
                build["packages"] = dict(
                    ok=True, code="ASSEMBLED", count=2, packages=4, skipped=1, verified=2, bytes=150
                )
        write(
            path / "receipt.json",
            dict(**intent, build=build, built=not fail, status="blocked" if fail else "built"),
        )
        return path

    def baseline(self, *, blocked=False, keys=(PROJECT,)):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = fleet.main(["--release", RELEASE, "--baselines", *keys])
        raw = out.getvalue()
        self.assertEqual(status, 2 if blocked else 0, raw)
        self.assertEqual(err.getvalue(), "")
        for text in (SECRET, PROJECT, str(self.home), "intent.json", "receipt.json", "baseline-"):
            self.assertNotIn(text, raw)
        self.assertNotRegex(raw, "[a-f0-9]{32,}")
        report = json.loads(raw)
        self.assertTrue(report["readOnly"] and report["metadataOnly"])
        for field in (
            "artifactVerified",
            "authorized",
            "accepted",
            "currentProjectVerified",
            "sealRecomputed",
        ):
            self.assertIs(report[field], False)
        return report["items"][0] if len(keys) == 1 else report["items"]

    def test_baselines_only_check_same_release_registered_metadata(self):
        # An unreadable order must not be loaded as a baseline build.
        (self.orders / ("9" * 64)).mkdir()
        self.assertEqual(self.baseline()["pair"], "NO_RECORD")
        self.build_record("face", release="2" * 40, fail="DEPENDENCIES")
        self.build_record("landing", legacy=True, tag="old")
        self.assertEqual(self.baseline()["pair"], "HISTORICAL")
        self.build_record("landing")
        self.assertEqual(self.baseline()["pair"], "ONE_SURFACE")
        self.build_record("face", public=True)
        row = self.baseline()
        self.assertEqual(row["pair"], "MATCHED_METADATA")
        self.assertEqual(row["next"], "VERIFY_BASE_AND_ARTIFACTS")
        self.assertEqual(row["historical"]["face"]["failures"], {"DEPENDENCIES": 1})
        self.assertEqual(row["historical"]["landing"]["recorded"], 1)
        self.assertEqual(row["currentRelease"]["face"]["recorded"], 1)
        rows = self.baseline(blocked=True, keys=("unknown", PROJECT))
        self.assertEqual([x["status"] for x in rows], ["blocked", "checked"])
        self.assertEqual(rows[1], dict(row, index=2))

    def test_prior_input_pairs_are_inventory_only_and_cannot_clear_a_hold(self):
        previous = "2" * 40
        self.build_record("face", release=previous)
        for i, drift in enumerate([{"files": 7}, {"base": "4" * 64}, {"candidate": "5" * 64}]):
            self.build_record("landing", release=previous, tag=str(i), **drift)
        self.assertFalse(any(self.baseline()["recordedInputPairs"].values()))
        self.build_record("landing")
        row = self.baseline()
        self.assertEqual(row["pair"], "ONE_SURFACE")
        self.assertEqual(row["recordedInputPairs"]["differentReleasesOnly"], 1)
        self.build_record("landing", release=previous)
        self.build_record("face", incomplete=True)
        row = self.baseline()
        self.assertEqual(row["pair"], "UNFINISHED")
        self.assertNotIn("pairReview", row)
        self.assertEqual(row["next"], "HOLD_RESERVATION")
        self.assertEqual(
            row["recordedInputPairs"],
            {
                "sameRelease": 1,
                "differentReleasesOnly": 0,
                "projectionConflict": 0,
            },
        )
        self.build_record("face", release=previous, tag="another", projection="6" * 64)
        row = self.baseline()
        self.assertEqual(row["recordedInputPairs"]["projectionConflict"], 1)
        self.assertEqual(row["recordedInputPairs"]["sameRelease"], 0)
        self.assertEqual(row["pair"], "UNFINISHED")

    def test_baselines_preserve_failed_and_unfinished_reservations(self):
        self.build_record("face", fail="PRIVATE_FAILURE")
        blocked = self.baseline()
        self.assertEqual(blocked["pair"], "FAILED")
        self.assertEqual(blocked["currentRelease"]["face"]["failures"], {"OTHER": 1})
        path = self.build_record("landing", incomplete=True)
        (path / ".receipt-pending").write_bytes(b"")
        row = self.baseline()
        self.assertEqual(row["pair"], "UNFINISHED")
        self.assertEqual(row["next"], "HOLD_RESERVATION")
        self.assertEqual(row["currentRelease"]["landing"]["unfinished"], 1)
        self.assertTrue((path / ".receipt-pending").exists())

    def test_baselines_distinguish_package_failure_and_never_override_with_another_seal(self):
        path = self.build_record("face", public=True, fail="DEPENDENCIES")
        receipt = path / "receipt.json"
        obj = json.loads(receipt.read_bytes())
        obj["build"].update(stage="PACKAGES", reason="PRIVATE_FAILURE")
        write(receipt, obj)
        self.assertEqual(self.baseline()["currentRelease"]["face"]["next"], "CHECK_LOCKED_PACKAGES")
        self.build_record("landing")
        self.build_record("face", tag="alternative")
        self.assertEqual(self.baseline()["pair"], "AMBIGUOUS")

    def test_baselines_reject_order_options_and_duplicate_seals(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status = fleet.main(["--release", RELEASE, "--baselines", PROJECT, PROJECT])
        self.assertEqual(status, 2)
        self.assertEqual(json.loads(out.getvalue())["code"], "INPUT")
        for extra in (["--replan"], ["--since", "0"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = fleet.main(["--release", RELEASE, "--baselines", *extra, PROJECT])
            self.assertEqual(status, 2)
            self.assertEqual(json.loads(out.getvalue())["code"], "INPUT")
        self.build_record("landing", legacy=True, fail="BUILD")
        self.build_record("landing", fail="BUILD")
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")

    def test_baselines_never_choose_by_time_or_mix_candidates(self):
        self.build_record("landing")
        self.build_record("face")
        self.build_record("face", tag="other")
        self.assertEqual(self.baseline()["pair"], "AMBIGUOUS")
        self.build_record("face", tag="diff", candidate="f" * 64)
        self.assertEqual(self.baseline()["pair"], "MISMATCH")

    def test_only_unique_complete_input_pairs_recommend_the_owner_audit(self):
        self.assertNotIn("pairReview", self.baseline())
        old = "2" * 40
        self.build_record("face", release=old)
        self.build_record("landing", release=old)
        row = self.baseline()
        self.assertEqual(row["pair"], "HISTORICAL")
        self.assertEqual(row["pairReview"]["command"], "--audit-pair")
        self.assertEqual(row["pairReview"]["mode"], "OWNER_ONLY")
        self.assertFalse(row["pairReview"]["authorized"])
        self.build_record("landing", release="3" * 40, tag="same-input")
        self.assertEqual(self.baseline()["pairReview"]["mode"], "REVIEW_DISTINCT_SEALS")
        self.assertNotIn("command", self.baseline()["pairReview"])
        self.assertEqual(self.baseline()["pairReview"]["sameInputPairs"], 2)
        self.assertEqual(self.baseline()["pairReview"]["sameReleasePairs"], 1)
        self.build_record("face", release=old, tag="another-seal")
        review = self.baseline()["pairReview"]
        self.assertEqual(review["sameInputPairs"], 4)
        self.assertEqual(review["sameReleasePairs"], 2)
        self.assertNotIn("command", review)
        self.build_record("face", release="3" * 40, incomplete=True, tag="pending")
        self.assertNotIn("pairReview", self.baseline())

    def test_baselines_require_exact_receipt_and_evidence(self):
        path = self.build_record("face", public=True)
        file = path / "receipt.json"
        raw = file.read_bytes()
        for change in (
            lambda d: d.update(scope="patch"),
            lambda d: d.update(surface="landing"),
            lambda d: d.update(release="9" * 40),
            lambda d: d.update(accepted=0),
            lambda d: d.update(modelCalls=False),
            lambda d: d.update(canAccept=True),
            lambda d: d.update(candidate="0" * 64),
            lambda d: d.update(seal="8" * 64),
            lambda d: d.update(projection="a" * 64),
            lambda d: d.update(status="blocked"),
            lambda d: d["build"].update(directory=str(self.home)),
            lambda d: d["build"].update(evidence="0" * 64),
            lambda d: d["build"].update(dist="0" * 64),
            lambda d: d["build"].update(dependencies="0" * 64),
            lambda d: d["build"].update(observationOnly=True),
            lambda d: d["build"]["packages"].update(verified=1),
        ):
            obj = json.loads(raw)
            change(obj)
            write(file, obj)
            self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        for corrupt in (raw + b"\n", b'{"scope":"baseline",' + raw[1:], b"{}", b"A" * 65537):
            file.write_bytes(corrupt)
            self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        file.write_bytes(raw)
        (path / "intent.json").unlink()
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")

    def test_baselines_private_directories_and_regular_single_link_files(self):
        path = self.build_record("landing")
        file = path / "receipt.json"
        for target, mode in ((file, 0o644), (path, 0o755), (path.parent, 0o755)):
            old = target.stat().st_mode & 0o777
            target.chmod(mode)
            self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
            target.chmod(old)
        extra = self.home / SECRET
        os.link(file, extra)
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        extra.unlink()
        file.rename(extra)
        file.symlink_to(extra)
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        file.unlink()
        extra.rename(file)
        dist = path / "landing-Aa0bb2/dist"
        dist.rmdir()
        dist.symlink_to(self.home)
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        dist.unlink()
        dist.mkdir()
        path.rename(path.with_name("baseline-" + "0" * 64))
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")

    def test_retained_inputs_never_promote_interrupted_builds_or_reach_coordinator(self):
        path = self.build_record("landing", incomplete=True)
        local = path / "maoe-source-v1.json"
        local.write_text(SECRET)
        with mock.patch.object(fleet, "read", wraps=fleet.read) as reads:
            self.assertEqual(self.baseline()["pair"], "UNFINISHED")
        self.assertTrue(all(call.args[1] != local.name for call in reads.call_args_list))
        local.chmod(0o644)
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")

    def test_baseline_review_sidecars_are_neither_opened_nor_proof(self):
        path = self.build_record("landing")
        aux = path / "review-only"
        aux.mkdir(mode=0o700)
        info = path / "observed.json"
        info.write_text("not proof")
        info.chmod(0o600)
        self.assertEqual(self.baseline()["pair"], "ONE_SURFACE")
        info.chmod(0o644)
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        info.unlink()
        info.symlink_to(path / "receipt.json")
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")
        info.unlink()
        aux.rename(path / "face-AAAAAA")
        self.assertEqual(self.baseline(blocked=True)["code"], "BUILD_UNPROVEN")

    def test_baselines_fail_closed_on_race_or_dirty_tool(self):
        path = self.build_record("landing")
        scan = fleet.baseline_scan

        def race(*args):
            value = scan(*args)
            (path / "receipt.json").touch()
            return value

        with mock.patch.object(fleet, "baseline_scan", race):
            self.assertEqual(self.baseline(blocked=True)["code"], "CHANGED")

        def dirty(repo, *args):
            if args[0] == "status":
                return SECRET
            return self.git(repo, *args)

        with mock.patch.object(lab, "git", dirty):
            self.assertEqual(self.baseline(blocked=True)["code"], "TOOL_VERSION")


if __name__ == "__main__":
    unittest.main()
