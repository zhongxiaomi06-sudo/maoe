"""Exercise the migration transaction with a synthetic, offline lab."""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock


class ImportedImages(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[2] / "tools/registry_migrate_test.py"
        spec = importlib.util.spec_from_file_location("migration_fixture", path)
        suite = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(suite)
        self.key = "card_1234_ext"
        patch = mock.patch.object(suite, "KEY", self.key)
        patch.start()
        self.addCleanup(patch.stop)
        self.case = case = suite.Migration()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.add_lab()
        self.image = "upload-assets/cover.png"
        (case.old / "src/a.js").write_text(f"import cover from '../{self.image}'\n")
        (case.old / "upload-assets").mkdir()
        (case.old / self.image).write_bytes(b"one")
        (case.old / "upload-assets/neighbor.png").write_bytes(b"not granted")

    def test_only_upgrade_can_add_images_and_bytes_are_sealed(self):
        case = self.case
        with self.assertRaisesRegex(ValueError, "SCOPE"):
            case.preview(include=["src", self.image], documents=True)
        pending = case.m.migrate(self.key, upgrade_index=True)
        self.assertEqual(pending["importedImages"], 1)
        self.assertNotIn(self.image, repr(pending))
        ticket = case.preview(upgrade_index=True)
        (case.old / self.image).write_bytes(b"two")
        with self.assertRaisesRegex(ValueError, "STALE"):
            case.m.migrate(self.key, upgrade_index=True, approval=ticket)
        self.assertIn("src", case.lab.read(case.master / "project.json")["include"])
        ticket = case.preview(upgrade_index=True)
        result = case.m.migrate(self.key, upgrade_index=True, approval=ticket)
        for entry in (case.master, case.local):
            profile = case.lab.read(entry / "project.json")
            self.assertIn(self.image, profile["include"])
            self.assertNotIn("upload-assets", profile["include"])
            self.assertEqual(case.base.version(profile), result["version"])
            with self.assertRaisesRegex(ValueError, "SCOPE"):
                case.base.version(dict(profile, include=["src", "upload-assets/code.js"]))
            snapshot = case.lab.read(entry / "versions" / (result["version"] + ".json"))
            images = {f["path"] for f in snapshot["files"] if f["path"].endswith(".png")}
            self.assertEqual(images, {self.image})
        self.assertEqual(case.m.migrate(self.key, upgrade_index=True)["importedImages"], 0)


if __name__ == "__main__":
    unittest.main()
