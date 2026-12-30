import importlib.util
import unittest
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "native" / "desktop.py"
spec = importlib.util.spec_from_file_location("desktop", source)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class StartupTests(unittest.TestCase):
    def test_proxy_scope(self):
        original = {
            "no_proxy": "local.test",
            "NO_PROXY": ".kimi.com",
            "HTTPS_PROXY": "http://127.0.0.1:7890",
        }
        child = launcher.daily_environment(original, Path("/bin/node"))
        self.assertEqual(original["no_proxy"], "local.test")
        self.assertEqual(child["HTTPS_PROXY"], original["HTTPS_PROXY"])
        self.assertEqual(child["NO_PROXY"], child["no_proxy"])
        for name in (
            "local.test",
            ".kimi.com",
            "api.deepseek.com",
            "ark.cn-beijing.volces.com",
            "127.0.0.1",
        ):
            self.assertIn(name, child["no_proxy"].split(","))

    def test_no_proxy_configured(self):
        env = launcher.daily_environment({}, Path("/bin/node"))
        self.assertNotIn("HTTPS_PROXY", env)
        self.assertIn("ark.cn-beijing.volces.com", env["NO_PROXY"].split(","))

    def test_only_expected_server_is_reused(self):
        cli = Path("/a b/dsh/lib/bin.js")
        line = f"/bin/node {cli} web --host 127.0.0.1 --port 3080"
        self.assertTrue(launcher.matches(line, cli, 3080))
        self.assertFalse(launcher.matches(line, cli, 4827))
        self.assertFalse(launcher.matches(line, Path("/another/bin.js"), 3080))
        self.assertFalse(launcher.matches(line.replace("127.0.0.1", "0.0.0.0"), cli, 3080))
        self.assertFalse(launcher.matches(line.replace("node ", "echo "), cli, 3080))


if __name__ == "__main__":
    unittest.main()
