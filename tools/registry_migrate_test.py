"""No external transport, credentials, commits, or product fixtures are used."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent
KEY = "demo"
ORIGIN = "https://github.com/example/demo.git"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(obj) + "\n", encoding="utf-8")


def tree(path):
    return {
        str(p.relative_to(path)): p.read_bytes() if p.is_file() else None for p in path.rglob("*")
    }


def git(path, *args):
    subprocess.run(
        ["/usr/bin/git", "--no-optional-locks", "-c", "core.hooksPath=/dev/null", *args],
        cwd=path,
        check=True,
        capture_output=True,
        timeout=10,
    )


def source(path):
    (path / "src").mkdir(parents=True)
    (path / "src/a.js").write_text("export const answer = 42\n")
    (path / "docs").mkdir()
    (path / "docs/HANDOFF.md").write_text("handoff")
    (path / "references").mkdir()
    (path / "references/guide.md").write_text("guide")
    (path / "references/unlisted.md").write_text("unlisted")
    git(path, "init", "--quiet", "--template=", "--initial-branch=main")
    git(path, "remote", "add", "origin", ORIGIN)


class Migration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="maoe-registry-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.addCleanup(os.umask, os.umask(0o077))
        env = dict(
            HOME=str(self.home),
            TMPDIR=str(self.home),
            PATH="/opt/homebrew/bin:/usr/bin:/bin",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ALLOW_PROTOCOL="",
            GIT_TERMINAL_PROMPT="0",
        )
        for patch in (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.dict(sys.modules),
            mock.patch.object(sys, "path", list(sys.path)),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.lab = load("lab")
        self.base = load("relocate")
        self.m = load("registry_migrate")
        cloud = mock.patch.object(self.m, "cloud", return_value=None)
        self.cloud = cloud.start()
        self.addCleanup(cloud.stop)
        self.old = self.home / "old"
        self.new = self.home / "new"
        source(self.old)
        self.master = self.lab.REGISTRY / KEY
        self.folder = self.lab.LABS / KEY
        self.data = self.folder / "home/.maoe-independent"
        self.local = self.data / "intake/projects" / KEY
        self.binding = self.folder / "binding.json"
        self.marker = self.m.STORE / "accounts" / (KEY + ".json")
        self.pin = self.m.STORE / "git-remotes" / (KEY + ".json")
        self.profile = dict(
            id=KEY,
            name="Example",
            group="test",
            origin="fixture",
            focus="local",
            rules="local",
            root=str(self.old),
            identity=self.base.identity(self.old),
            include=["src"],
            references=[],
            previous=None,
            parked=False,
            checked="2026-01-01T00:00:00.000Z",
        )
        self.owner = self.lab.REGISTRY / "maoe/project.json"
        put(
            self.owner,
            dict(
                id="maoe",
                root=str(self.lab.ROOT),
                parked=False,
                identity=self.base.identity(self.lab.ROOT),
            ),
        )
        self.current = self.snapshot()
        self.profile["version"] = self.current["version"]
        self.save(self.master, self.profile, self.current)
        put(
            self.pin,
            dict(
                id=KEY,
                identity=self.profile["identity"],
                git=self.base.identity(self.old / ".git"),
                repository=101,
                owner=202,
                full="example/demo",
                private=True,
            ),
        )
        self.options = dict(
            include=["src", "docs", "references"],
            documents=True,
            references=["references/guide.md"],
        )

    def snapshot(self):
        return self.base.node(
            "import {scan} from './web/intake.mjs'; import {readFileSync} from 'node:fs';"
            "console.log(JSON.stringify(await scan(JSON.parse(readFileSync(0)))))",
            self.profile,
        )

    def save(self, entry, profile, snapshot):
        put(entry / "project.json", profile)
        put(entry / "versions" / (snapshot["version"] + ".json"), snapshot)

    def add_lab(self, linked=False):
        (self.folder / "tool/.git").mkdir(parents=True)
        (self.folder / "home").mkdir()
        self.lab.seed_registration(self.folder / "home", self.profile)
        binding = dict(
            id=KEY,
            controller=str(self.lab.ROOT),
            branch="lab/0123456789abcdef",
            base="a" * 40,
            port=23456,
            identity=self.profile["identity"],
            version=self.profile["version"],
        )
        put(self.binding, binding)
        if linked:
            put(self.marker, self.lab.account_record(KEY, binding))
        put(self.data / "records/history.json", {"history": "unchanged"})
        (self.local / "接手.md").write_text("custom")

    def parked(self):
        put(self.master / "project.json", dict(self.profile, parked=True))
        source(self.new)
        (self.new / "src/a.js").write_text("export const answer = 17\n")

    def preview(self, **kw):
        before = tree(self.home)
        count = self.cloud.call_count
        result = self.m.migrate(KEY, **kw)
        self.assertFalse(result["changed"])
        self.assertRegex(result["approval"], r"^[a-f0-9]{64}$")
        self.assertEqual(tree(self.home), before)
        self.assertEqual(self.cloud.call_count, count)
        return result["approval"]

    def test_preview_cli_and_stale_approval(self):
        cmd = [
            sys.executable,
            "-IB",
            str(TOOLS / "registry_migrate.py"),
            KEY,
            "--include",
            "src",
            "docs",
            "references",
            "--documents",
            "--reference",
            "references/guide.md",
        ]
        before = tree(self.home)
        output = subprocess.check_output(cmd, text=True, timeout=20)
        self.assertNotIn(str(self.home), output)
        self.assertNotIn("guide.md", output)
        self.assertNotIn("example/demo", output)
        self.assertEqual(tree(self.home), before)
        approval = json.loads(output)["approval"]
        self.assertEqual(approval, self.preview(**self.options))
        (self.old / "docs/HANDOFF.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, **self.options, approval=approval)
        self.assertEqual(self.lab.profile(KEY), self.profile)
        self.cloud.assert_not_called()

    def test_lab_history_and_scope_per_version(self):
        self.add_lab(linked=True)
        (self.old / "src/a.js").write_text("export const answer = 21\n")
        snap = self.snapshot()
        self.save(self.local, dict(self.profile, version=snap["version"]), snap)
        before = {
            file: file.read_bytes()
            for file in (
                self.local / "接手.md",
                self.data / "records/history.json",
                self.marker,
                self.pin,
                self.master / "versions" / (self.current["version"] + ".json"),
                self.local / "versions" / (snap["version"] + ".json"),
            )
        }
        original = tree(self.old)
        approval = self.preview(**self.options)
        result = self.m.migrate(KEY, **self.options, approval=approval)
        self.assertTrue(result["changed"])
        self.assertEqual(self.cloud.call_count, 2)
        self.assertEqual(tree(self.old), original)
        self.assertEqual(self.lab.binding(KEY)[3]["version"], result["version"])
        self.assertTrue(self.lab.linked(KEY))
        for path, contents in before.items():
            self.assertEqual(path.read_bytes(), contents)
        for entry, old in [(self.master, self.current), (self.local, snap)]:
            profile = self.lab.read(entry / "project.json")
            self.assertNotIn("activationRequired", profile)
            self.assertEqual(profile["include"], ["docs", "references", "src"])
            self.assertEqual(
                profile["documentIndex"], dict(version=1, references=["references/guide.md"])
            )
            self.assertEqual(profile["previous"], old["version"])
            self.assertEqual(profile["version"], result["version"])
            scope = self.lab.read(entry / "versions" / (old["version"] + ".scope.json"))
            self.assertEqual(scope, dict(id=KEY, include=["src"]))
            latest = self.lab.read(entry / "versions" / (profile["version"] + ".json"))
            self.assertEqual(
                [s["path"] for s in latest["files"]],
                ["docs/HANDOFF.md", "references/guide.md", "src/a.js"],
            )

    def frozen(self):
        self.add_lab(linked=True)
        job = self.data / "engineering" / ("a" * 64)
        put(job / "preview.json", {"id": KEY})
        last = dict(
            node="implement-2",
            phase="implement",
            id="kimi",
            ok=False,
            failureStage="RECEIPT",
            output=16384,
        )
        put(
            job / "state.json",
            dict(
                status="check_usage",
                phase="implement",
                deadline=1,
                code="LIMIT",
                steps=[{"node": "test-1"}, last],
                pending=last,
            ),
        )
        put(job / "implement-2.failure.json", dict(code="LIMIT", stage="RECEIPT", output=16384))
        put(
            job / "implement-2.request.json",
            dict(provider="kimi-code-cli", node="implement-2", key="b" * 64),
        )
        return job

    def test_upgrade_index_keeps_frozen_and_rejects_drift(self):
        job = self.frozen()
        (self.old / "config").mkdir()
        (self.old / "config/card-routing.json").write_text("{}")
        (self.old / "config/secrets.json").write_text("ignored")
        (self.old / "pnpm-lock.yaml").write_text("version")
        (self.old / "public").mkdir()
        (self.old / "public/image.png").write_bytes(b"fixture")
        source_tree = tree(self.old)
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            self.preview(**self.options)
        ticket = self.preview(upgrade_index=True)
        with self.assertRaises(ValueError):
            self.m.migrate(KEY, upgrade_index=True, activate=True)
        with self.assertRaises(ValueError):
            self.m.migrate(KEY, upgrade_index=True, include=["src"])
        original = tree(job)
        put(job / "preview.json", {"id": KEY, "changed": True})
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, upgrade_index=True, approval=ticket)
        put(job / "preview.json", {"id": KEY})
        result = self.m.migrate(KEY, upgrade_index=True, approval=ticket)
        for entry in (self.master, self.local):
            snap = self.lab.read(entry / "versions" / (result["version"] + ".json"))
            self.assertEqual(
                {f["path"] for f in snap["files"]},
                {
                    "docs/HANDOFF.md",
                    "src/a.js",
                    "config/card-routing.json",
                    "pnpm-lock.yaml",
                    "public/image.png",
                },
            )
            self.assertEqual(self.lab.read(entry / "project.json")["version"], result["version"])
        self.assertEqual(tree(job), original)
        self.assertEqual(tree(self.old), source_tree)
        self.assertTrue(self.lab.linked(KEY))

    def test_upgrade_omits_private_only_config_without_granting_access(self):
        self.frozen()
        (self.old / "config").mkdir()
        (self.old / "config/private.json").write_bytes(b"not a public manifest")
        ticket = self.preview(upgrade_index=True)
        (self.old / "config/index.ts").write_text("export default {}")
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, upgrade_index=True, approval=ticket)
        (self.old / "config/index.ts").unlink()
        self.m.migrate(KEY, upgrade_index=True, approval=ticket)
        for entry in (self.master, self.local):
            self.assertNotIn("config", self.lab.read(entry / "project.json")["include"])

    def test_upgrade_index_stops_on_inflight_or_receipt(self):
        job = self.frozen()
        for suffix in ("receipt.json", "txt"):
            path = job / ("implement-2." + suffix)
            put(path, {})
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate(KEY, upgrade_index=True)
            path.unlink()
        state = self.lab.read(job / "state.json")
        for override in (
            dict(deadline=2**48),
            dict(status="running"),
            dict(pending={}),
            dict(phase="test"),
        ):
            put(job / "state.json", {**state, **override})
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate(KEY, upgrade_index=True)
        put(job / "state.json", state)
        put(job.parent / "active.json", {})
        with self.assertRaisesRegex(ValueError, "BUSY"):
            self.m.migrate(KEY, upgrade_index=True)

    def test_main_only_and_policy_only(self):
        approval = self.preview(include=["src", "docs"])
        first = self.m.migrate(KEY, include=["src", "docs"], approval=approval)
        approval = self.preview(documents=True)
        second = self.m.migrate(KEY, documents=True, approval=approval)
        self.assertNotEqual(second["version"], first["version"])
        self.assertFalse(self.folder.exists())
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.lab.profile(KEY)["parked"])

    def assert_protected(self, entry, *, pending=False):
        profile = self.lab.read(entry / "project.json")
        self.assertIs(profile["parked"], True)
        self.assertIs(profile["activationRequired"], True)
        code = self.base.node(
            """
            import {createIntake} from './web/intake.mjs'
            import {readFileSync} from 'node:fs'
            const {base,id}=JSON.parse(readFileSync(0))
            let called=false
            const intake=createIntake(base,undefined,async()=>{called=true})
            let status='RESTORED'
            try{await intake.update(id,'restore')}catch(e){status=e.code||'ERROR'}
            console.log(JSON.stringify(called?'CLOUD':status))
            """,
            dict(base=str(entry.parent.parent), id=KEY),
        )
        self.assertIn(
            code,
            {"MIGRATION_PENDING", "ACTIVATION_REQUIRED"} if pending else {"ACTIVATION_REQUIRED"},
        )
        self.assertEqual(profile, self.lab.read(entry / "project.json"))

    def test_parked_move_and_separate_activation(self):
        self.add_lab()
        self.parked()
        original = (tree(self.old), tree(self.new))
        approval = self.preview(target=self.new)
        result = self.m.migrate(KEY, target=self.new, approval=approval)
        self.assertTrue(result["parked"])
        self.assertTrue(result["activationRequired"])
        self.assertEqual(self.lab.read(self.pin)["git"], self.base.identity(self.new / ".git"))
        for entry in [self.master, self.local]:
            record = self.lab.read(entry / "project.json")
            self.assert_protected(entry)
            self.assertEqual(record["root"], str(self.new))
        with self.assertRaises(ValueError):
            self.lab.binding(KEY)
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, activate=True, approval=approval)
        activate = self.preview(activate=True)
        active = self.m.migrate(KEY, activate=True, approval=activate)
        self.assertFalse(active["parked"])
        self.assertFalse(active["activationRequired"])
        for entry in [self.master, self.local]:
            self.assertNotIn("activationRequired", self.lab.read(entry / "project.json"))
        self.assertEqual(self.lab.binding(KEY)[3]["identity"], self.base.identity(self.new))
        self.assertFalse(self.marker.exists())
        self.assertEqual((tree(self.old), tree(self.new)), original)

    def test_paused_restore_and_failed_activation_stay_protected(self):
        self.add_lab()
        self.parked()
        approval = self.preview(target=self.new)
        self.m.migrate(KEY, target=self.new, approval=approval)
        activation = self.preview(activate=True)
        self.cloud.side_effect = [None, SystemExit(86)]
        with mock.patch.object(self.m, "revert"), self.assertRaises(SystemExit):
            self.m.migrate(KEY, activate=True, approval=activation)
        for entry in (self.master, self.local):
            self.assert_protected(entry, pending=True)
        self.assertTrue(self.m.recover(KEY, activation)["rolledBack"])
        for entry in (self.master, self.local):
            self.assert_protected(entry)

    def test_missing_old_root_requires_existing_pin_and_origin(self):
        self.parked()
        self.old.rename(self.home / "former")
        git(self.new, "remote", "remove", "origin")
        with self.assertRaises(ValueError):
            self.m.migrate(KEY, target=self.new)
        git(self.new, "remote", "add", "origin", ORIGIN)
        approval = self.preview(target=self.new)
        self.pin.rename(self.pin.with_suffix(".disabled"))
        with self.assertRaises((OSError, ValueError)):
            self.m.migrate(KEY, target=self.new, approval=approval)
        self.cloud.assert_not_called()
        self.pin.with_suffix(".disabled").rename(self.pin)
        self.assertTrue(self.m.migrate(KEY, target=self.new, approval=approval)["parked"])

    def test_no_rebinding_live_linked_or_unrelated_project(self):
        self.add_lab(linked=True)
        self.parked()
        put(self.master / "project.json", self.profile)
        with self.assertRaises(ValueError):
            self.m.migrate(KEY, target=self.new)
        put(self.master / "project.json", dict(self.profile, parked=True))
        with self.assertRaisesRegex(ValueError, "LINKED"):
            self.m.migrate(KEY, target=self.new)
        self.marker.unlink()
        git(self.new, "remote", "set-url", "origin", "https://github.com/example/other.git")
        with self.assertRaises(ValueError):
            self.m.migrate(KEY, target=self.new)
        git(self.new, "remote", "set-url", "origin", ORIGIN)
        put(self.pin.with_name("other.json"), dict(self.lab.read(self.pin), id="other"))
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            self.m.migrate(KEY, target=self.new)
        self.cloud.assert_not_called()

    def test_unsupported_inputs_and_open_orders(self):
        self.add_lab()
        link = self.data / "engineering" / ("linked-" + "a" * 64 + ".json")
        put(link, {"status": "historical"})
        self.preview(**self.options)
        for kw in (
            dict(include=[".env"]),
            dict(references=["other.md"]),
            dict(include=["config"]),
            dict(include=["src", "SRC"]),
            dict(
                include=["src", "references"], documents=True, references=["references/secret.md"]
            ),
        ):
            with self.assertRaises(ValueError):
                self.m.migrate(KEY, **kw)
        state = self.data / "engineering" / ("a" * 64) / "state.json"
        for value in [
            dict(status="running"),
            dict(status="check_usage"),
            dict(status="failed", pending={"node": "implement-1"}),
            dict(status="interrupted"),
            dict(status="needs_review"),
        ]:
            put(state, value)
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate(KEY, **self.options)
        put(state, dict(status="accepted"))
        put(self.data / "engineering/active.json", {"pid": 1})
        with self.assertRaisesRegex(ValueError, "BUSY"):
            self.m.migrate(KEY, **self.options)
        self.cloud.assert_not_called()

    def test_timeout_or_stop_after_dispatch_does_not_clear_usage(self):
        self.add_lab()
        for outcome in ("timeout", "stopped"):
            result = self.base.node(
                """
                import {taskOrder} from './web/task-order.mjs'
                import {readFileSync} from 'node:fs'
                const {id,home,outcome}=JSON.parse(readFileSync(0))
                const controller=new AbortController()
                let attempts=0
                const fixture={context:async()=>({id,home,linked:true}),driver:({signal})=>
                  new Promise((_,reject)=>{
                    attempts++
                    signal.addEventListener('abort',()=>reject(signal.reason),{once:true})
                    if(outcome==='stopped')controller.abort()
                  })}
                const input={contract:'Return the input '+outcome,project:id,synthetic:true,
                  timeoutMs:outcome==='timeout'?1500:15000,subscriptions:{kimi:1},
                  cases:[{input:1,expected:1},{input:2,expected:2}]}
                const {approval}=await taskOrder({action:'preview',input},fixture)
                const args={action:'run',input,approval,signal:controller.signal}
                const row=await taskOrder(args,fixture)
                console.log(JSON.stringify({attempts,approval,status:row.status}))
                """,
                dict(id=KEY, home=str(self.data.parent), outcome=outcome),
            )
            self.assertEqual(result["attempts"], 1)
            self.assertEqual(result["status"], outcome)
            job = self.data / "orders" / result["approval"]
            row = self.lab.read(job / "result.json")
            self.assertNotIn("pending", row)
            self.assertNotIn("ms", row["steps"][0])
            self.assertTrue((job / "implement-1.request.json").exists())
            before = tree(job)
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate(KEY, **self.options)
            self.assertEqual(tree(job), before)
            # Separate the two fixtures so neither can mask the other.
            job.rename(self.home / outcome)
        self.cloud.assert_not_called()

    def test_completed_or_never_dispatched_order_and_conflicting_usage_metadata(self):
        self.add_lab()
        job = self.data / "orders" / ("b" * 64)
        put(job / "result.json", dict(status="stopped", steps=[]))
        self.preview(**self.options)
        step = dict(node="implement-1", phase="implement", id="kimi", ms=4, input=20, output=3)
        req = dict(node="implement-1", key="f" * 64, model="example")
        meter = dict(req, ms=1, input=20, output=3, hash="d" * 64)
        put(job / "implement-1.request.json", req)
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            self.m.migrate(KEY, **self.options)
        put(job / "result.json", dict(status="timeout", steps=[step]))
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            self.m.migrate(KEY, **self.options)
        for change in (dict(output=0), dict(input=True), dict(input=21), dict(key="e" * 64)):
            put(job / "implement-1.receipt.json", dict(meter, **change))
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate(KEY, **self.options)
        put(job / "implement-1.receipt.json", meter)
        self.preview(**self.options)
        put(job / "implement-1.failure.json", {"code": "CANCELLED"})
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            self.m.migrate(KEY, **self.options)
        self.cloud.assert_not_called()

    def test_locks_and_interrupted_operation(self):
        self.add_lab()
        self.parked()
        approval = self.preview(target=self.new)
        for guard in [
            self.lab.lock(self.folder),
            self.lab.project_lock(self.base.identity(self.old)),
            self.lab.project_lock(self.base.identity(self.new)),
            self.base.hold(self.master.parent.parent / ".lock-registry"),
            self.base.hold(self.pin.parent / ".lock-claim"),
        ]:
            with guard, self.assertRaises(ValueError):
                self.m.migrate(KEY, target=self.new, approval=approval)
        self.cloud.assert_not_called()
        before = {
            p: p.read_bytes()
            for p in (
                self.master / "project.json",
                self.local / "project.json",
                self.binding,
                self.pin,
            )
        }
        self.cloud.side_effect = [None, ValueError("CLOUD")]
        with self.assertRaisesRegex(ValueError, "CLOUD"):
            self.m.migrate(KEY, target=self.new, approval=approval)
        self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))
        self.cloud.side_effect = [None, SystemExit(86)]
        with mock.patch.object(self.m, "revert"), self.assertRaises(SystemExit):
            self.m.migrate(KEY, target=self.new, approval=approval)
        with self.assertRaisesRegex(ValueError, "RECOVERY_REQUIRED"):
            self.m.migrate(KEY, target=self.new)
        with self.assertRaises(ValueError):
            self.m.recover(KEY, "0" * 64)
        self.assertTrue(self.m.recover(KEY, approval)["rolledBack"])
        self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))
        with self.assertRaises((ValueError, OSError)):
            self.m.recover(KEY, approval)

    def test_registered_engine_and_unconfirmed_usage(self):
        # Stand in for the installed controller with an isolated, empty Git root.
        self.profile["id"] = "maoe"
        snap = self.snapshot()
        self.profile["version"] = snap["version"]
        engine = self.lab.REGISTRY / "maoe"
        self.save(engine, self.profile, snap)
        self.master.rename(self.master.parent / ".fixture")
        put(self.pin.parent / "maoe.json", dict(self.lab.read(self.pin), id="maoe"))
        self.pin.unlink()
        with mock.patch.object(self.m, "ROOT", self.old):
            state = self.m.STORE / "orders" / ("c" * 64) / "result.json"
            put(state, {"status": "check_usage"})
            with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
                self.m.migrate("maoe", documents=True)
            put(state, {"status": "needs_review"})
            result = self.m.migrate("maoe", documents=True)
            self.m.migrate("maoe", documents=True, approval=result["approval"])
            self.assertEqual(self.lab.read(engine / "project.json")["version"], result["version"])

    def test_live_verifier_with_only_stubbed_github_transport(self):
        self.parked()

        def verify(plan):
            return self.base.node(
                """
              import {verifyMigration} from './web/registry-migrate.mjs'
              import {readFileSync} from 'node:fs'
              const data=JSON.parse(readFileSync(0))
              let seen=false
              const transport={
                who:async()=>({login:'example',id:202}),
                read:async full=>({id:101,owner:{id:202},full_name:full,private:true,
                    permissions:{push:true},archived:false,disabled:false}),
                probe:async full=>{seen=full==='example/demo'}
              }
              try{
                if(!await verifyMigration(data,{transport})||!seen)throw Error()
                console.log("true")
              }catch(e){console.error(e.code||'VERIFY');process.exitCode=1}
            """,
                plan,
            )

        self.cloud.side_effect = verify
        pin = self.lab.read(self.pin)
        for error in ({"repository": 303}, {"private": False}, {"owner": 404}):
            put(self.pin, dict(pin, **error))
            approval = self.preview(target=self.new)
            with self.assertRaisesRegex(ValueError, "CLOUD"):
                self.m.migrate(KEY, target=self.new, approval=approval)
            self.assertEqual(self.lab.read(self.master / "project.json")["root"], str(self.old))
        put(self.pin, pin)
        approval = self.preview(target=self.new)
        self.assertTrue(self.m.migrate(KEY, target=self.new, approval=approval)["parked"])

    def test_history_and_existing_scope_mapping_are_verified(self):
        (self.old / "src/a.js").write_text("export const answer = 99")
        older = self.snapshot()
        name = self.master / "versions" / (older["version"] + ".json")
        put(name, older)
        approval = self.preview(**self.options)
        self.m.migrate(KEY, **self.options, approval=approval)
        rows = self.base.node(
            "import {createIntake} from './web/intake.mjs';"
            "import {readFileSync} from 'node:fs'; const {key,version}=JSON.parse(readFileSync(0));"
            "console.log(JSON.stringify(await createIntake().historicalIndex(key,version)))",
            dict(key=KEY, version=older["version"]),
        )
        self.assertEqual(rows, older["files"])
        scope = name.with_suffix(".scope.json")
        put(scope, dict(id=KEY, include=["docs"]))
        with self.assertRaisesRegex(ValueError, "HISTORY"):
            self.m.migrate(KEY, documents=True)
        put(scope, dict(id=KEY, include=["src"]))
        put(name, dict(older, files=[]))
        with self.assertRaisesRegex(ValueError, "HISTORY"):
            self.m.migrate(KEY, documents=True)

    def test_change_or_revocation_on_last_check_wins(self):
        self.add_lab(linked=True)
        approval = self.preview(**self.options)
        original = {
            p: p.read_bytes()
            for p in (
                self.binding,
                self.local / "project.json",
                self.master / "project.json",
                self.pin,
            )
        }

        def revoke(plan):
            if self.cloud.call_count == 2:
                self.assertTrue(self.lab.read(self.master / "project.json")["parked"])
                self.assertTrue(self.lab.read(self.local / "project.json")["parked"])
                for entry in (self.master, self.local):
                    self.assertIs(self.lab.read(entry / "project.json")["activationRequired"], True)
                self.marker.unlink()

        self.cloud.side_effect = revoke
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, **self.options, approval=approval)
        self.assertTrue(all(p.read_bytes() == value for p, value in original.items()))
        self.assertFalse(self.marker.exists())

    def test_recovery_finalizes_already_installed_metadata(self):
        self.add_lab()
        approval = self.preview(**self.options)
        with mock.patch.object(self.m, "finish", side_effect=SystemExit(86)):
            with self.assertRaises(SystemExit):
                self.m.migrate(KEY, **self.options, approval=approval)
        with self.assertRaises(ValueError):
            self.lab.binding(KEY)
        installed = self.lab.read(self.binding)
        self.assertNotEqual(installed["version"], self.current["version"])
        with mock.patch.object(self.m, "ROOT", self.old):
            with self.assertRaisesRegex(ValueError, "CONTROLLER"):
                self.m.recover(KEY, approval)
        result = self.m.recover(KEY, approval)
        self.assertTrue(result["committed"])
        self.assertFalse(result["rolledBack"])
        self.assertEqual(self.lab.binding(KEY)[3], installed)

    def test_owner_history_size_and_incomplete_inputs(self):
        with mock.patch.object(self.m, "ROOT", self.old):
            with self.assertRaisesRegex(ValueError, "CONTROLLER"):
                self.m.migrate(KEY, **self.options)
        path = self.master / "project.json"
        put(path, dict(self.profile, previous="f" * 64))
        with self.assertRaisesRegex(ValueError, "HISTORY"):
            self.m.migrate(KEY, **self.options)
        put(path, self.profile)
        fixture = dict(self.profile, text="")
        n = 65536 - len(json.dumps(fixture).encode()) - 1
        put(path, dict(fixture, text="x" * n))
        with self.assertRaisesRegex(ValueError, "LIMIT"):
            self.m.migrate(KEY, **self.options)
        put(path, self.profile)
        version = self.master / "versions" / (self.current["version"] + ".json")
        approval = self.preview(**self.options)
        put(version, dict(self.current, skipped={"linked": 1, "large": 0}))
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.m.migrate(KEY, **self.options, approval=approval)
        put(version, dict(self.current, documentIndex=dict(version=1, references=[])))
        with self.assertRaisesRegex(ValueError, "HISTORY"):
            self.m.migrate(KEY, **self.options)
        self.cloud.assert_not_called()

    def test_existing_old_origin_cannot_change(self):
        self.parked()
        approval = self.preview(target=self.new)
        git(self.old, "remote", "set-url", "origin", "https://github.com/example/other.git")
        with self.assertRaisesRegex(ValueError, "CLOUD_ORIGIN"):
            self.m.migrate(KEY, target=self.new, approval=approval)
        self.cloud.assert_not_called()

    def test_recovery_refuses_third_party_state(self):
        self.add_lab()
        approval = self.preview(**self.options)
        self.cloud.side_effect = [None, SystemExit(86)]
        with mock.patch.object(self.m, "revert"), self.assertRaises(SystemExit):
            self.m.migrate(KEY, **self.options, approval=approval)
        external = dict(self.lab.read(self.binding), port=24111)
        put(self.binding, external)
        with self.assertRaisesRegex(ValueError, "RECOVERY_CONFLICT"):
            self.m.recover(KEY, approval)
        self.assertEqual(self.lab.read(self.binding), external)
        self.assertTrue(self.lab.read(self.master / "project.json")["parked"])


if __name__ == "__main__":
    unittest.main()
