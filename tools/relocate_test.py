"""Offline relocation tests. Run from the controller with python3 -IB tools/relocate_test.py."""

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


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def identity(path):
    info = path.stat()
    return f"{info.st_dev}-{info.st_ino}"


def put(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def git(root, *args):
    return subprocess.check_output(
        ["/usr/bin/git", "--no-optional-locks", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        text=True,
        stderr=subprocess.PIPE,
        timeout=10,
    ).strip()


def history(root):
    return (
        git(root, "rev-parse", "HEAD"),
        git(root, "symbolic-ref", "HEAD"),
        git(root, "ls-files", "--stage"),
        git(root, "remote", "get-url", "origin"),
        git(root, "for-each-ref", "--format=%(refname) %(objectname)"),
    )


class Relocation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="maoe-relocate-")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.addCleanup(os.umask, os.umask(0o077))
        env = dict(
            HOME=str(home),
            TMPDIR=str(home),
            PATH="/usr/bin:/bin",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ALLOW_PROTOCOL="",
            GIT_TERMINAL_PROMPT="0",
            GIT_AUTHOR_NAME="Fixture",
            GIT_AUTHOR_EMAIL="test@example.invalid",
            GIT_COMMITTER_NAME="Fixture",
            GIT_COMMITTER_EMAIL="test@example.invalid",
        )
        isolated = mock.patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        # lab resolves HOME on import. Never share an already-imported controller.
        modules = mock.patch.dict(sys.modules)
        modules.start()
        self.addCleanup(modules.stop)
        startup = mock.patch.object(sys, "path", list(sys.path))
        startup.start()
        self.addCleanup(startup.stop)
        self.lab = load("lab")
        self.relocate = load("relocate")
        remote = mock.patch.object(self.relocate, "cloud", return_value=None)
        self.cloud = remote.start()
        self.addCleanup(remote.stop)

        self.old, self.new = home / "old", home / "new"
        for root, version in [(self.old, 2), (self.new, 3)]:
            (root / "src").mkdir(parents=True)
            (root / "src/a.js").write_text("export const a = 1\n")
            put(root / "package-lock.json", {"name": KEY, "lockfileVersion": version})
        git(self.old, "init", "--quiet", "--template=", "--initial-branch=main")
        git(self.old, "add", "--", "src/a.js", "package-lock.json")
        git(self.old, "commit", "--quiet", "-m", "Synthetic baseline")
        git(self.old, "remote", "add", "origin", "https://github.com/example/demo.git")
        git(self.old, "update-ref", "refs/remotes/origin/main", "HEAD")
        for root in [self.old, self.new]:
            (root / "src/a.js").write_text("export const a = 2\n")
        self.git_before = history(self.old)
        self.index_before = (self.old / ".git/index").read_bytes()
        self.git_id = identity(self.old / ".git")
        self.old_id = identity(self.old)
        self.new_id = identity(self.new)

        base = home / ".maoe-independent"
        self.folder = self.lab.LABS / KEY
        tool = self.folder / "tool"
        (tool / ".git").mkdir(parents=True)
        (tool / "custom.mjs").write_text("export const local = true\n")
        local_home = self.folder / "home"
        local_home.mkdir(mode=0o700)
        self.master = self.lab.REGISTRY / KEY
        self.local = local_home / ".maoe-independent/intake/projects" / KEY
        self.assertEqual(self.master, base / "intake/projects" / KEY)
        for name in ["issues", "runs", "evidence"]:
            (self.master / name).mkdir(parents=True)
        profile = dict(
            id=KEY,
            root=str(self.old),
            identity=self.old_id,
            include=["src"],
            group="sample",
            name="Example",
            origin="fixture",
            rules="synthetic only",
            focus="review",
            references=[],
            previous=None,
            parked=False,
            checked="2026-01-01T00:00:00.000Z",
        )
        scan = (
            "import {scan} from './web/intake.mjs';"
            "console.log(JSON.stringify(await scan(JSON.parse(process.argv[1]))))"
        )
        snapshot = json.loads(
            subprocess.check_output(
                [
                    self.lab.node(self.lab.ROOT),
                    "--input-type=module",
                    "-e",
                    scan,
                    json.dumps(profile),
                ],
                cwd=self.lab.ROOT,
                text=True,
                timeout=10,
            )
        )
        self.version = profile["version"] = snapshot["version"]
        put(self.master / "versions" / (self.version + ".json"), snapshot)
        put(self.master / "project.json", profile)
        self.lab.seed_registration(local_home, profile)
        for entry in [self.master, self.local]:
            (entry / "接手.md").write_text("existing handoff\n")
        binding = dict(
            id=KEY,
            controller=str(self.lab.ROOT),
            branch="lab/0123456789abcdef",
            base="a" * 40,
            identity=self.old_id,
            version=self.version,
            port=23456,
        )
        self.account = base / "accounts" / (KEY + ".json")
        self.pin = base / "git-remotes" / (KEY + ".json")
        put(self.folder / "binding.json", binding)
        put(self.account, self.lab.account_record(KEY, binding))
        put(
            self.pin,
            dict(
                id=KEY,
                identity=self.old_id,
                git=self.git_id,
                repository=101,
                owner=202,
                full="example/demo",
                private=True,
            ),
        )
        archive = local_home / ".maoe-independent/records/archive.json"
        put(archive, {"history": "keep"})
        self.saved = {
            path: path.read_bytes()
            for path in (self.pin, self.account, self.folder / "binding.json")
            + tuple(
                p / name for p in [self.master, self.local] for name in ["project.json", "接手.md"]
            )
        }
        self.untouched = {
            path: path.read_bytes()
            for path in (archive, tool / "custom.mjs")
            + tuple(
                p / name for p in [self.old, self.new] for name in ["src/a.js", "package-lock.json"]
            )
        }
        self.assertTrue(self.lab.linked(KEY))

    def preview(self):
        result = self.relocate.migrate(KEY, self.new)
        self.assertFalse(result["changed"])
        self.assertEqual(result["keptLocks"], ["package-lock.json"])
        self.assertRegex(result["approval"], r"^[a-f0-9]{64}$")
        self.cloud.assert_not_called()
        self.assert_original()
        return result["approval"]

    def assert_original(self, *, revoked=False, foreign_git=None):
        if foreign_git is None:
            self.assertFalse(os.path.lexists(self.new / ".git"))
        else:
            self.assertEqual(identity(self.new / ".git"), foreign_git)
        self.assertEqual(identity(self.old / ".git"), self.git_id)
        self.assertEqual(history(self.old), self.git_before)
        self.assertEqual((self.old / ".git/index").read_bytes(), self.index_before)
        for file, value in {**self.saved, **self.untouched}.items():
            if revoked and file == self.account:
                self.assertFalse(os.path.lexists(file))
            else:
                self.assertEqual(file.read_bytes(), value, file.name)
        self.assertEqual(self.lab.linked(KEY), not revoked)

    def test_rebind_preserves_git_and_independent_worktrees(self):
        approval = self.preview()
        result = self.relocate.migrate(KEY, self.new, approval)
        self.assertTrue(result["changed"])
        self.assertEqual(result["approval"], approval)
        self.assertEqual(self.cloud.call_count, 2)
        self.assertEqual(history(self.old), self.git_before)
        self.assertEqual(history(self.new), self.git_before)
        for root in (self.old, self.new):
            self.assertEqual((root / ".git/index").read_bytes(), self.index_before)
        self.assertEqual(identity(self.old / ".git"), self.git_id)
        self.assertNotEqual(identity(self.new / ".git"), self.git_id)
        self.assertIn("src/a.js", git(self.new, "diff", "--name-only"))
        self.assertIn("package-lock.json", git(self.new, "diff", "--name-only"))
        for file, value in self.untouched.items():
            self.assertEqual(file.read_bytes(), value, file.name)
        for entry in [self.master, self.local]:
            record = self.lab.read(entry / "project.json")
            self.assertEqual(record["identity"], self.new_id)
            self.assertEqual(record["root"], str(self.new))
            self.assertEqual(record["version"], self.version)
            self.assertFalse(record["parked"])
        self.assertEqual(self.lab.binding(KEY)[3]["identity"], self.new_id)
        self.assertTrue(self.lab.linked(KEY))
        pin = self.lab.read(self.pin)
        self.assertEqual(pin["identity"], self.new_id)
        self.assertEqual(pin["git"], identity(self.new / ".git"))
        self.assertEqual(pin["repository"], 101)

    def test_destination_with_git_is_rejected(self):
        git(self.new, "init", "--quiet", "--template=", "--initial-branch=main")
        config = (self.new / ".git/config").read_bytes()
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new)
        self.assertEqual((self.new / ".git/config").read_bytes(), config)
        self.cloud.assert_not_called()

    def test_source_mismatch_is_rejected(self):
        (self.new / "src/a.js").write_text("export const a = 3\n")
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new)
        self.assertFalse((self.new / ".git").exists())
        self.cloud.assert_not_called()

    def test_staged_change_is_rejected_without_altering_index(self):
        git(self.old, "add", "--", "src/a.js")
        self.index_before = (self.old / ".git/index").read_bytes()
        self.git_before = history(self.old)
        with self.assertRaisesRegex(ValueError, "GIT_STAGED"):
            self.relocate.migrate(KEY, self.new)
        self.assert_original()
        self.cloud.assert_not_called()

    def test_lockfile_change_after_preview_invalidates_approval(self):
        approval = self.preview()
        target = self.new / "package-lock.json"
        put(target, {"name": KEY, "lockfileVersion": 1})
        self.untouched[target] = target.read_bytes()
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new, approval)
        self.assert_original()
        self.cloud.assert_not_called()

    def test_busy_checkout_or_either_project_is_rejected(self):
        approval = self.preview()
        for guard in (
            self.lab.lock(self.folder),
            self.lab.project_lock(self.old_id),
            self.lab.project_lock(self.new_id),
        ):
            with guard, self.assertRaises(ValueError):
                self.relocate.migrate(KEY, self.new, approval)
            self.assert_original()
        self.cloud.assert_not_called()

    def test_second_cloud_check_failure_rolls_back_all_bindings(self):
        approval = self.preview()
        self.cloud.side_effect = [None, ValueError("synthetic verification failure")]
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new, approval)
        self.assertEqual(self.cloud.call_count, 2)
        self.assert_original()

        self.cloud.reset_mock(side_effect=True)
        self.assertEqual(self.preview(), approval)
        retry = self.relocate.migrate(KEY, self.new, approval)
        self.assertTrue(retry["changed"])
        self.assertEqual(self.cloud.call_count, 2)
        self.assertEqual(history(self.new), self.git_before)
        self.assertTrue(self.lab.linked(KEY))

    def test_interruption_after_switch_recovers_once_from_journal(self):
        approval = self.preview()
        self.cloud.side_effect = [None, SystemExit(86)]
        # Simulate loss of the process before its automatic rollback can run.
        with mock.patch.object(self.relocate, "revert") as rollback:
            with self.assertRaises(SystemExit) as stopped:
                self.relocate.migrate(KEY, self.new, approval)
            self.assertEqual(stopped.exception.code, 86)
            rollback.assert_called_once()
        self.assertEqual(self.cloud.call_count, 2)
        with self.assertRaises(ValueError):
            self.lab.profile(KEY)
        self.assertTrue(self.lab.read(self.master / "project.json")["parked"])
        self.assertTrue((self.new / ".git").is_dir())
        self.assertTrue(self.relocate.recover(KEY, approval)["rolledBack"])
        self.assert_original()
        with self.assertRaises(ValueError):
            self.relocate.recover(KEY, approval)
        self.assertEqual(self.cloud.call_count, 2)

    def test_concurrent_account_revocation_survives_rollback(self):
        approval = self.preview()

        def revoke_on_second_check(project):
            if self.cloud.call_count == 2:
                self.assertEqual(project["identity"], self.new_id)
                with self.assertRaises(ValueError):
                    self.lab.profile(KEY)
                self.account.unlink()

        self.cloud.side_effect = revoke_on_second_check
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new, approval)
        self.assertEqual(self.cloud.call_count, 2)
        self.assert_original(revoked=True)

    def test_revocation_during_atomic_install_cannot_be_recreated(self):
        self.check_exchange_race(1)

    def test_revocation_during_atomic_rollback_cannot_be_recreated(self):
        self.cloud.side_effect = [None, ValueError("remote unavailable")]
        self.check_exchange_race(2)

    def check_exchange_race(self, when):
        approval = self.preview()
        exchange = self.relocate.exchange
        calls = 0

        def revoke_at_exchange(src, dst):
            nonlocal calls
            if dst == self.account:
                calls += 1
                if calls == when:
                    self.account.unlink()
            exchange(src, dst)

        with mock.patch.object(self.relocate, "exchange", revoke_at_exchange):
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.relocate.migrate(KEY, self.new, approval)
        self.assertEqual(calls, when)
        self.assert_original(revoked=True)

    def test_recovery_cannot_reactivate_a_replaced_source_git(self):
        approval = self.preview()
        self.cloud.side_effect = [None, SystemExit(86)]
        with mock.patch.object(self.relocate, "revert"), self.assertRaises(SystemExit):
            self.relocate.migrate(KEY, self.new, approval)
        (self.old / ".git").rename(self.old / "detached")
        (self.old / ".git").mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError, "RECOVERY_SOURCE"):
            self.relocate.recover(KEY, approval)
        self.assertTrue(self.lab.read(self.master / "project.json")["parked"])
        self.assertTrue((self.new / ".git").is_dir())
        (self.old / ".git").rmdir()
        (self.old / "detached").rename(self.old / ".git")
        self.relocate.recover(KEY, approval)
        self.assert_original()

    def test_research_binding_blocks_relocation(self):
        path = self.folder / "home/.maoe-independent/research-roots.json"
        put(path, {"fixture": "legacy"})
        with self.assertRaisesRegex(ValueError, "LEGACY_SCOPE"):
            self.relocate.migrate(KEY, self.new)
        self.assert_original()
        self.cloud.assert_not_called()

    def test_competing_git_installation_is_preserved_while_binding_rolls_back(self):
        approval = self.preview()
        dest = self.new / ".git"
        move = self.relocate.exclusive_move
        foreign_git = None

        def competing_move(src, dst):
            nonlocal foreign_git
            if dst == dest:
                dest.mkdir()
                foreign_git = identity(dest)
                (dest / "marker").write_bytes(b"external")
            return move(src, dst)

        with mock.patch.object(self.relocate, "exclusive_move", competing_move):
            with self.assertRaises(ValueError):
                self.relocate.migrate(KEY, self.new, approval)
        self.assertIsNotNone(foreign_git)
        self.assertEqual(list(dest.iterdir()), [dest / "marker"])
        self.assertEqual((dest / "marker").read_bytes(), b"external")
        self.assert_original(foreign_git=foreign_git)

    def test_finished_order_waiting_for_review_is_preserved(self):
        order = self.folder / "home/.maoe-independent/orders" / ("b" * 64)
        put(order / "started.json", {"pid": 1, "deadline": 1})
        put(order / "result.json", {"status": "needs_review", "approval": order.name})
        before = {p.name: p.read_bytes() for p in order.iterdir()}
        approval = self.preview()
        self.assertTrue(self.relocate.migrate(KEY, self.new, approval)["changed"])
        self.assertEqual({p.name: p.read_bytes() for p in order.iterdir()}, before)

    def test_started_order_without_result_blocks_migration(self):
        order = self.folder / "home/.maoe-independent/orders" / ("c" * 64)
        put(order / "started.json", {"pid": 1, "deadline": 1})
        with self.assertRaises(ValueError):
            self.relocate.migrate(KEY, self.new)
        self.cloud.assert_not_called()
        self.assert_original()

    def test_interrupted_journal_setup_does_not_block_retry(self):
        approval = self.preview()
        durable = self.relocate.durable
        attempted = []

        def interrupted_write(path, data):
            attempted.append(path.name)
            if path.name == "plan.json":
                raise OSError("synthetic write failure")
            return durable(path, data)

        with mock.patch.object(self.relocate, "durable", interrupted_write):
            with self.assertRaises((OSError, ValueError)):
                self.relocate.migrate(KEY, self.new, approval)
        self.assertIn("plan.json", attempted)
        self.assert_original()
        self.cloud.reset_mock()
        self.assertEqual(self.preview(), approval)
        self.assertTrue(self.relocate.migrate(KEY, self.new, approval)["changed"])
        self.assertEqual(self.cloud.call_count, 2)
        self.assertTrue(self.lab.linked(KEY))


if __name__ == "__main__":
    unittest.main()
