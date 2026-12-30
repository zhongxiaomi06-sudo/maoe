"""Launcher contracts with no external providers, listeners or personal profiles."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

source = Path(__file__).resolve().parents[1] / "native" / "desktop.py"
spec = importlib.util.spec_from_file_location("desktop", source)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class StartupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="maoe-test-")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.home = self.base / ".maoe-independent"
        self.env = {"HOME": str(self.base), "TMPDIR": str(self.base), "PATH": "/usr/bin:/bin"}

    def test_clean_desktop_and_opt_in_flags(self):
        inherited = {
            **self.env, "DSH_HOME": "outside", "MAOE_LOCAL": "1", "MAOE_ARK_PROFILE": "1",
            "MAOE_DELIVERY_DIR": "outside", "MAOE_TEST_HOME": "outside", "NODE_OPTIONS": "test",
        }
        with patch.dict(os.environ, inherited, clear=True), patch.object(launcher, "web") as web:
            launcher.main([])
            defaults = [launcher.NODE, launcher.NATIVE / "launch.mjs"]
            web.assert_called_once_with(
                self.home, 4857, defaults, self.env, background=False, no_open=False, specific=False
            )
            choices = ["--local", "--ark-profile", "--no-open"]
            launcher.main(["--desktop", *choices])
            web.assert_called_with(
                self.home, 4857, defaults + choices, self.env,
                background=True, no_open=True, specific=True,
            )
            for args in (["--status", "--desktop"], ["--port", "9876"], ["--check", "--local"]):
                with self.assertRaises(RuntimeError):
                    launcher.main(args)
            self.assertEqual(web.call_count, 2)

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_verify_rejects_activation(self):
        for flag in ("--local", "--ark-profile", "--desktop"):
            result = subprocess.run(
                [shutil.which("node"), source.with_name("launch.mjs"), "--check", flag],
                env=self.env, cwd=self.base, capture_output=True, timeout=10,
            )
            self.assertEqual(result.returncode, 2)
            self.assertFalse(self.home.exists())

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_lab_requires_private_home_port_and_explicit_model_scope(self):
        home = self.base / ".maoe-labs" / "demo_1" / "home"
        home.mkdir(mode=0o700, parents=True)
        env = {
            **self.env, "HOME": str(home), "MAOE_LAB_ID": "demo_1", "MAOE_LAB_PORT": "23765",
        }
        cases = [
            ({"MAOE_LAB_PORT": ""}, []),
            ({"MAOE_LAB_PORT": "19999"}, []),
            ({"MAOE_LAB_PORT": "30000"}, []),
            ({"MAOE_LAB_ID": "../demo_1"}, []),
            ({"MAOE_LAB_ID": "other"}, []),
            ({"HOME": str(self.base)}, []),
            ({"MAOE_LAB_MODELS": "true"}, []),
            ({}, ["--check"]),
            ({"MAOE_LAB_MODELS": "1"}, ["--ark-profile"]),
            ({"MAOE_LAB_MODELS": "1"}, ["--local"]),
        ]
        for override, flags in cases:
            with self.subTest(override=override, flags=flags):
                result = subprocess.run(
                    [shutil.which("node"), source.with_name("launch.mjs"), "--no-open", *flags],
                    env={**env, **override}, cwd=self.base, capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 2)
                self.assertFalse((home / ".maoe-independent").exists())
                self.assertFalse(self.home.exists())

    def test_only_expected_server_is_reused(self):
        cli = self.base / "a b/dsh/lib/bin.js"
        line = (
            f"{launcher.NODE} {cli} web --patch {launcher.NATIVE / 'discussion.json'} "
            f"--patch {self.base}/maoe.yml --host 127.0.0.1 --port 4857"
        )
        self.assertTrue(launcher.matches(line, cli, 4857))
        self.assertTrue(launcher.matches(line + " --no-open", cli, 4857))
        self.assertFalse(launcher.matches(line, cli, 9876))
        self.assertFalse(launcher.matches(line, Path("/another/bin.js"), 4857))
        for other in (
            line.replace("127.0.0.1", "0.0.0.0"), line.replace(str(launcher.NODE), "/bin/node"),
            line.replace("discussion.json", "other.json"), line + " --host 0.0.0.0",
            line.replace("/maoe.yml", " --patch /other/maoe.yml"),
        ):
            self.assertFalse(launcher.matches(other, cli, 4857))

    def test_status_has_no_side_effects(self):
        with (
            patch.object(launcher, "owner", return_value=0),
            patch.object(subprocess, "Popen") as p,
        ):
            self.assertEqual(launcher.status(self.home, 4857), 1)
            self.assertFalse(self.home.exists())
            p.assert_not_called()

    def test_reuse_never_switches_profiles_or_opens_on_failed_auth(self):
        with (
            patch.object(launcher, "owner", return_value=42),
            patch.object(launcher, "ready", return_value=False),
            patch.object(subprocess, "Popen") as child,
        ):
            for specific in (True, False):
                with self.assertRaises(RuntimeError):
                    launcher.web(self.home, 4857, [], self.env, background=True, specific=specific)
            child.assert_not_called()

    def test_refuse_directory_and_lock_aliases(self):
        other = self.base / "other"
        other.mkdir(mode=0o700)
        self.home.symlink_to(other, target_is_directory=True)
        with self.assertRaises(RuntimeError):
            launcher.web(self.home, 4857, [], self.env, background=False)
        self.home.unlink()
        self.home.mkdir(mode=0o700)
        marker = other / "marker"
        marker.write_text("unchanged")
        (self.home / ".web-start.lock").symlink_to(marker)
        with self.assertRaises(OSError):
            launcher.web(self.home, 4857, [], self.env, background=False)
        self.assertEqual(marker.read_text(), "unchanged")
        self.home.chmod(0o755)
        with self.assertRaises(RuntimeError):
            launcher.check_home(self.home)


if __name__ == "__main__":
    unittest.main()
