"""Synthetic account links. No existing registrations, logins, providers or remote Git."""

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "tools/lab.py"
SHA = "c" * 64
NODE = shutil.which("node")


def write(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)


@unittest.skipUnless(NODE, "requires Node")
class ModelLinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="maoe-link-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.addCleanup(os.umask, os.umask(0o077))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HOME": str(self.home),
                    "PATH": str(Path(NODE).parent) + ":/usr/bin:/bin",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_ALLOW_PROTOCOL": "file",
                    "NODE_OPTIONS": "must-not-inherit",
                    "MAOE_LAB_ID": "unrelated",
                },
                clear=True,
            )
        )
        spec = importlib.util.spec_from_file_location("isolated_lab", SOURCE)
        self.lab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.lab)
        self.root = self.home / "controller"
        self.root.mkdir()
        self.lab.ROOT = self.root
        self.accounts = self.home / ".maoe-independent/accounts"
        self.lab.REGISTRY.mkdir(parents=True)
        # Use the real local policy with a synthetic CLI. No registry scan, cloud
        # adapter or provider is imported, even for a registered controller.
        (self.root / "tools").mkdir()
        policy = SOURCE.parents[1] / "web/git-policy.mjs"
        (self.root / "tools/intake.mjs").write_text(
            "import {readFileSync} from 'node:fs';\n"
            f"import {{ensureProjectGit}} from {json.dumps(policy.as_uri())};\n"
            "const [op,id]=process.argv.slice(2);\n"
            "if(op!=='git-init'||process.env.MAOE_LAB_ID)process.exit(2);\n"
            "const path=process.env.HOME+'/.maoe-independent/intake/projects/'"
            "+id+'/project.json';\n"
            "const {root}=JSON.parse(readFileSync(path,'utf8'));\n"
            "try {const result=await ensureProjectGit(root,{initialize:true});\n"
            "console.log(JSON.stringify({...result,cloud:{verified:true}}))}\n"
            "catch(e){console.error(e.code);process.exitCode=1}\n"
        )
        # Git needs an initial local revision. The fixture remote is never contacted.
        git = self.lab.git
        git(self.root, "init", "-q")
        git(
            self.root,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=fake@example.com",
            "commit",
            "-qm",
            "synthetic",
            "--allow-empty",
        )
        git(self.root, "remote", "add", "origin", "https://github.com/example/fixture.git")

    def register(self, key, *, root=None, parked=False):
        if root is None:
            root = self.home / key
            root.mkdir()
        st = root.stat()
        entry = self.lab.REGISTRY / key
        (entry / "versions").mkdir(parents=True)
        index = dict(id=key, include=["src"], files=[dict(path="src/例子.js", hash=SHA)])
        data = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
        version = hashlib.sha256(data).hexdigest()
        # There is no real src/ directory to import. The refs and feedback must not transfer.
        info = dict(
            id=key,
            root=str(root),
            identity=f"{st.st_dev}-{st.st_ino}",
            name=key,
            group="test",
            include=index["include"],
            rules="ok",
            focus="ok",
            origin="test",
            version=version,
            references=["unrelated"],
            parked=parked,
        )
        write(entry / "project.json", info)
        write(entry / "versions" / (version + ".json"), dict(version=version, files=index["files"]))
        write(entry / "versions" / (SHA + ".json"), {})
        (entry / "issues").mkdir()
        write(entry / "issues/private.json", {})
        return info

    def cli(self, *args):
        out = io.StringIO()
        with patch.object(sys, "argv", ["lab.py", *args]), redirect_stdout(out):
            code = self.lab.main()
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    @contextmanager
    def mock_host(self):
        spawn = Mock()
        real = subprocess.Popen

        def run(args, **kwargs):
            if args[1:3] == ["tools/intake.mjs", "git-init"]:
                return real(args, **kwargs)
            return spawn(args, **kwargs)

        with patch.object(subprocess, "Popen", run):
            yield spawn

    def test_bulk_isolates_parked_projects_and_copies_only_current_metadata(self):
        self.register("maoe", root=self.root)
        info = self.register("alpha")
        self.register("paused", parked=True)
        code, rows = self.cli("connect-all")
        self.assertEqual(code, 1)
        self.assertEqual(
            {row["id"]: row["connected"] for row in rows},
            {"alpha": True, "maoe": True, "paused": False},
        )
        self.assertEqual(self.accounts.stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.accounts / "paused.json").exists())
        self.assertEqual(self.lab.read(self.accounts / "maoe.json")["port"], 0)
        _, tool, home, record = self.lab.binding("alpha")
        account = self.accounts / "alpha.json"
        self.assertEqual(account.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            self.lab.read(account),
            dict(
                id="alpha",
                controller=str(self.root),
                identity=info["identity"],
                port=record["port"],
            ),
        )
        self.assertFalse((tool / "web/node_modules").exists())
        entry = home / ".maoe-independent/intake/projects/alpha"
        self.assertEqual(self.lab.read(entry / "project.json")["references"], [])
        self.assertEqual(
            [f.name for f in (entry / "versions").iterdir()], [info["version"] + ".json"]
        )
        self.assertEqual(list((entry / "issues").iterdir()), [])
        (tool / "untouched").write_text("local")
        before = account.stat().st_ino
        self.assertEqual(self.cli("connect", "alpha")[0], 0)
        self.assertEqual(account.stat().st_ino, before)
        self.assertEqual((tool / "untouched").read_text(), "local")
        self.cli("disconnect", "alpha")
        self.assertFalse(self.cli("connections", "alpha")[1][0]["connected"])
        self.assertTrue(self.lab.linked("maoe"))

    def test_wrong_controller_invalid_metadata_and_broken_links_are_blocked(self):
        self.register("maoe")
        self.assertEqual(self.cli("connect", "maoe")[0], 1)
        self.assertFalse((self.accounts / "maoe.json").exists())
        self.register("alpha")
        entry = self.lab.REGISTRY / "alpha"
        snapshot = entry / "versions" / (self.lab.read(entry / "project.json")["version"] + ".json")
        write(snapshot, {"version": SHA, "files": []})
        self.assertEqual(self.cli("connect-all", "alpha")[0], 1)
        self.assertFalse((self.lab.LABS / "alpha").exists())
        self.register("beta")
        self.lab.connect("beta")
        marker = self.accounts / "beta.json"
        data = self.lab.read(marker)
        write(marker, {**data, "port": data["port"] + 1})
        self.assertEqual(self.cli("connect", "beta")[0], 1)
        marker.unlink()
        marker.symlink_to(self.home / "absent")
        self.assertEqual(self.cli("connections", "beta")[0], 1)
        with self.assertRaises(ValueError):
            self.lab.disconnect("beta")
        self.assertTrue(marker.is_symlink())
        with self.assertRaises(ValueError):
            self.cli("connect", "../test")

    def test_linked_runtime_uses_controller_and_stops_when_revoked(self):
        self.register("alpha")
        self.lab.connect("alpha")
        _, tool, home, _ = self.lab.binding("alpha")
        with self.mock_host() as spawn:
            child = spawn.return_value
            child.poll.return_value = None

            def revoke(timeout):
                if timeout == 3:
                    self.lab.disconnect("alpha")
                    raise subprocess.TimeoutExpired("fixture", timeout)
                return 0

            child.wait.side_effect = revoke
            with self.assertRaisesRegex(ValueError, "撤销"):
                self.cli("run", "alpha")
            child.terminate.assert_called_once()
            kwargs = spawn.call_args.kwargs
            self.assertEqual(kwargs["cwd"], self.root)
            self.assertEqual(kwargs["env"]["HOME"], str(home))
            self.assertEqual(kwargs["env"]["MAOE_LINKED"], "1")
            self.assertNotIn("NODE_OPTIONS", kwargs["env"])
            child.wait.side_effect = None
            child.wait.return_value = child.poll.return_value = 0
            with self.assertRaisesRegex(ValueError, "轻量副本"):
                self.cli("run", "alpha", "--models")
            self.cli("run", "alpha", "--offline")
            self.assertEqual(spawn.call_args.kwargs["cwd"], self.root)
            self.assertEqual(spawn.call_args.kwargs["env"]["MAOE_LAB_MODELS"], "0")
            self.assertNotIn("MAOE_LINKED", spawn.call_args.kwargs["env"])
            executable = tool / "native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
            executable.parent.mkdir(parents=True)
            executable.touch()
            self.lab.connect("alpha")
            self.cli("run", "alpha", "--models")
            self.assertEqual(spawn.call_args.kwargs["cwd"], tool)
            self.assertNotIn("MAOE_LINKED", spawn.call_args.kwargs["env"])
            self.cli("run", "alpha")
            self.assertEqual(spawn.call_args.kwargs["cwd"], self.root)

    def test_order_uses_trusted_entry_and_inherits_only_stdin(self):
        self.register("maoe", root=self.root)
        self.register("alpha")
        self.assertEqual(self.cli("connect-all")[0], 0)
        with self.mock_host() as spawn:
            spawn.return_value.wait.return_value = spawn.return_value.poll.return_value = 0
            for flags, command in [
                ([], ["preview"]),
                (["--approve", SHA], ["run", SHA]),
                (["--stop", SHA], ["stop", SHA]),
                (["--status", SHA], ["status", SHA]),
            ]:
                self.cli("order", "alpha", *flags)
                self.assertEqual(spawn.call_args.args[0], ["node", "tools/order.mjs", *command])
                kwargs = spawn.call_args.kwargs
                self.assertEqual(kwargs["cwd"], self.root)
                self.assertNotIn("stdin", kwargs)
                self.assertEqual(kwargs["env"]["MAOE_LAB_ID"], "alpha")
                self.assertEqual(kwargs["env"]["MAOE_LINKED"], "1")
            self.cli("order", "maoe")
            env = spawn.call_args.kwargs["env"]
            self.assertEqual(env["HOME"], str(self.home))
            self.assertFalse(any(k.startswith("MAOE_LAB") for k in env))
            self.assertNotIn("NODE_OPTIONS", env)
            self.lab.disconnect("maoe")
            with self.assertRaises(ValueError):
                self.cli("order", "maoe")
            with self.assertRaises(ValueError):
                self.cli("order", "alpha", "--approve", "short")
            self.assertEqual(spawn.call_count, 5)

    def test_media_requires_a_link_and_only_accepts_preview_or_explicit_approval(self):
        self.register("alpha")
        self.lab.connect("alpha")
        with self.mock_host() as spawn:
            spawn.return_value.wait.return_value = spawn.return_value.poll.return_value = 0
            for flags in ([], ["--approve", SHA]):
                self.cli("media", "alpha", *flags)
                self.assertEqual(
                    spawn.call_args.args[0], ["node", "tools/ark_generate.mjs", *flags]
                )
                kwargs = spawn.call_args.kwargs
                self.assertEqual(kwargs["cwd"], self.root)
                self.assertNotIn("stdin", kwargs)
                self.assertEqual(kwargs["env"]["MAOE_LINKED"], "1")
                self.assertEqual(kwargs["env"]["MAOE_LAB_ID"], "alpha")
                self.assertNotIn("NODE_OPTIONS", kwargs["env"])
            for flags in (["--approve", "short"], ["--stop", SHA], ["--status", SHA]):
                with self.assertRaises(ValueError):
                    self.cli("media", "alpha", *flags)
            self.lab.disconnect("alpha")
            with self.assertRaises(ValueError):
                self.cli("media", "alpha")
            self.assertEqual(spawn.call_count, 2)

    def test_engineering_routes_and_read_only_actions_do_not_initialize_git(self):
        self.register("alpha")
        self.lab.connect("alpha")
        repo = self.home / "alpha/.git"
        self.assertTrue(repo.is_dir())
        self.assertFalse((repo / "index").exists())
        repo.rename(self.home / "retired-git")
        with self.mock_host() as spawn:
            spawn.return_value.wait.return_value = spawn.return_value.poll.return_value = 0
            for flags, expected in (
                (["--history"], ["history"]),
                (["--status", SHA], ["status", SHA]),
                (["--stop", SHA], ["stop", SHA]),
                ([], ["preview"]),
                (["--approve", SHA], ["run", SHA]),
                (["--resume", SHA], ["resume", SHA]),
                (["--accept", SHA], ["accept", SHA]),
            ):
                self.cli("engineer", "alpha", *flags)
                self.assertEqual(spawn.call_args.args[0], ["node", "tools/engineer.mjs", *expected])
                self.assertEqual(spawn.call_args.kwargs["cwd"], self.root)
                self.assertEqual(spawn.call_args.kwargs["env"]["MAOE_LINKED"], "1")
                self.assertEqual(repo.exists(), expected[0] not in ("status", "stop", "history"))
            for command in ("order", "media", "run"):
                repo.rename(self.home / ("retired-" + command))
                self.cli(command, "alpha")
                self.assertTrue(repo.is_dir())
            repo.rename(self.home / "last-good")
            repo.symlink_to(self.home / "last-good")
            before = spawn.call_count
            for command in ("engineer", "order", "media", "run"):
                with self.assertRaisesRegex(ValueError, "Git"):
                    self.cli(command, "alpha")
            self.assertEqual(spawn.call_count, before)
            self.assertEqual(self.cli("connect", "alpha")[0], 1)
            self.assertTrue(repo.is_symlink())
            self.cli("disconnect", "alpha")

    def test_local_git_without_explicit_cloud_verification_cannot_start_work(self):
        self.register("alpha")
        self.lab.connect("alpha")
        data = dict(head=None, created=False, identity="1-2")
        replies = [data, *(dict(data, cloud=value) for value in (None, {}, "ok", {"verified": 1}))]
        with self.mock_host() as spawn:
            for reply in replies:
                result = subprocess.CompletedProcess([], 0, json.dumps(reply))
                with patch.object(subprocess, "run", return_value=result):
                    with self.assertRaisesRegex(ValueError, "GitHub 远端未验证"):
                        self.cli("engineer", "alpha")
            spawn.assert_not_called()

    def test_no_parent_inheritance_or_creation_during_listing(self):
        parent = self.home / "synthetic-parent"
        parent.mkdir()
        (parent / ".git").mkdir()
        nested = parent / "nested"
        nested.mkdir()
        self.register("nested", root=nested)
        self.assertEqual(self.cli("connections")[0], 0)
        self.assertFalse((nested / ".git").exists())
        self.assertEqual(self.cli("connect", "nested")[0], 1)
        self.assertFalse((nested / ".git").exists())
        self.assertFalse((self.accounts / "nested.json").exists())

    def test_order_pipe_and_native_identity_check_share_the_same_contract(self):
        self.register("maoe", root=self.root)
        self.register("alpha")
        self.assertEqual(self.cli("connect-all")[0], 0)
        tools = self.root / "tools"
        shutil.copyfile(SOURCE, tools / "lab.py")
        # A synthetic receiver exercises the real marker verifier without ever
        # loading the order executor, a credential provider or an actual account.
        module = SOURCE.parents[1] / "web/account-link.mjs"
        (tools / "order.mjs").write_text(
            "import {readFileSync} from 'node:fs';\n"
            f"import {{verifyAccount}} from {json.dumps(module.as_uri())};\n"
            "const auth = await verifyAccount(process.env, process.cwd());\n"
            "console.log(JSON.stringify({id:auth.id, linked:auth.linked, "
            "input:readFileSync(0,'utf8'), args:process.argv.slice(2)}))\n"
        )
        shutil.copyfile(tools / "order.mjs", tools / "ark_generate.mjs")
        shutil.copyfile(tools / "order.mjs", tools / "engineer.mjs")
        env = dict(os.environ, PATH=str(Path(NODE).parent) + ":/usr/bin:/bin")
        for key, command, flags in (
            ("maoe", "order", []),
            ("alpha", "order", []),
            ("maoe", "media", []),
            ("alpha", "media", ["--approve", SHA]),
            ("alpha", "engineer", []),
        ):
            result = subprocess.run(
                [sys.executable, "-IB", "tools/lab.py", command, key, *flags],
                cwd=self.root,
                env=env,
                input="合成测试\n",
                text=True,
                capture_output=True,
                check=True,
                timeout=10,
            )
            self.assertEqual(
                json.loads(result.stdout),
                dict(
                    id=key,
                    linked=True,
                    input="合成测试\n",
                    args=["preview"] if command in ("order", "engineer") else flags,
                ),
            )
