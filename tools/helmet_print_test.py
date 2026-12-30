"""Private synthetic fit archive, simulated browser, real image and receipt validation."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_print as printer  # noqa: E402
from helmet_accents_test import OPTIONS, page  # noqa: E402
from helmet_fit_test import plans  # noqa: E402
from helmet_print_pixels_test import png  # noqa: E402

KEY, RELEASE = "fixture", "d" * 40
SNAPSHOT = dict(binding="9" * 64, patches=[])


class Print(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve()
        self.root = h.lab.private(self.store / "helmet", True)
        self.prints = self.root / "prints"
        self.source = h.lab.private(h.lab.private(self.root / "incoming", True) / "board", True)
        self.runs = h.lab.private(self.root / "runs", True)
        self.original = page()
        for name, data in self.original.items():
            h.save(self.source / name, data)
        self.plans = [dict(p, subdirectory=True) for p in plans()]
        self.old = dict(source="board", plans=self.plans, fit=copy.deepcopy(OPTIONS),
                        previous="7" * 64, issues=["LAYOUT"])
        self.history = self.enterContext(patch.object(h, "audit"))
        self.enterContext(patch.object(printer, "SCRIPT", h.sha(self.original["a.js"])))
        self.bind = Mock(return_value=SNAPSHOT)
        self.guard = Mock()
        self.runner = Mock(return_value=(png(), 32, 16))
        self.install()

    def install(self, **changes):
        files = h.combine(self.original, [], self.old)
        blob = h.archive.package(files)
        info = dict(schema=1, project=KEY, release="b"*40, request=self.old, zip=h.sha(blob),
                    originals=h.fingerprint(self.original), modules={}, files=h.fingerprint(files),
                    **SNAPSHOT)
        info.update(changes)
        seal = h.sha(h.canonical(info))
        self.folder = h.lab.private(self.runs / seal, True)
        h.save(self.folder / "manifest.json", h.canonical(info))
        h.save(self.folder / "game.zip", blob)
        self.history.return_value = dict(
            status="observed", scope="adaptation", verified=True, accepted=False,
            release=info["release"], seal=seal, sha256=info["zip"],
            views=[dict(subdirectory=True, ok=True, textTransitions=1) for _ in printer.VIEWS],
        )
        self.spec = dict(previous=seal, sha256=info["zip"], save="#undo", cell=1,
                         count="#value", lines=".lines", before=[h.sha(b"0"), h.sha(b"0")],
                         after=[h.sha(b"1"), h.sha(b"0")])

    def go(self, req=None, *, release=RELEASE, project=KEY):
        return printer.handoff(self.store, project, release, {"print": self.spec} if req is None
                               else req, self.bind, self.guard, observe=self.runner)

    def confirm(self):
        seal = self.go()["seal"]
        return self.go(dict(print=self.spec, confirm=seal))

    def test_rebuild_previous_release_two_views_and_reaudit_without_restarting(self):
        preview = self.go()
        self.assertEqual((preview["status"], preview["scope"]), ("preview", "print"))
        self.assertFalse(preview["executed"] or preview["consumed"] or self.prints.exists())
        self.assertFalse(any(c.args[0] for c in self.bind.call_args_list))
        self.runner.assert_not_called()
        seal = preview["seal"]
        result = self.go(dict(print=self.spec, confirm=seal))
        self.assertEqual(result["sourceRelease"], "b"*40)
        self.assertEqual(result["sha256"], self.spec["sha256"])
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["current"] and result["consumed"] and result["verified"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertEqual([c.args[3:] for c in self.runner.call_args_list], list(printer.VIEWS))
        self.assertEqual([v["sha256"] for v in result["views"]], [h.sha(png())]*2)
        self.assertEqual(self.go({"audit": seal}), dict(result, readOnly=True))
        history = self.go({"audit": seal}, release="e"*40)
        self.assertEqual(history["status"], "historical")
        self.assertFalse(history["current"])
        self.assertEqual(self.runner.call_count, 2)
        self.assertEqual(sum(c.args[0] for c in self.bind.call_args_list), 1)
        self.assertEqual({p.name for p in (self.prints / seal).iterdir()},
                         {"manifest.json", "report.json", "receipt.sha256",
                          "print-0.png", "print-1.png"})
        with self.assertRaises(ValueError):
            self.go({"audit": seal}, project="another")

    def test_claim_bound_to_zip_and_release_not_assertions_or_cell(self):
        original = self.confirm()
        self.spec["cell"] = 2
        self.spec["after"][0] = h.sha(b"2")
        self.assertNotEqual(original["seal"], self.go()["seal"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.confirm()
        self.assertEqual(sum(c.args[0] for c in self.bind.call_args_list), 1)
        self.assertEqual(self.runner.call_count, 2)

    def test_reject_input_aliases_patch_or_unbound_selectors(self):
        for changes in (
            {"save": ".share"}, {"save": "#invalid"}, {"save": "#undo,#clear"},
            {"count": "#undo"}, {"count": ".lines"}, {"count": "button"},
            {"lines": ".lines:hover"}, {"cell": True}, {"cell": 0}, {"cell": 10},
            {"before": self.spec["after"]}, {"after": ["7"*64, "2"*64]},
            {"after": ["INVALID"]}, {"sha256": "0"*64}, {"overrides": []},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.go({"print": dict(self.spec, **changes)})
        for req in ({"print": self.spec, "orders": []}, {"print": self.spec, "audit": "1"*64},
                    {"print": self.spec, "confirm": "a"*64}):
            with self.assertRaises(ValueError):
                self.go(req)
        self.bind.return_value = dict(SNAPSHOT, patches=[{}])
        with self.assertRaises(ValueError):
            self.go()
        self.runner.assert_not_called()
        self.assertFalse(self.prints.exists())

    def test_require_verified_mouse_history_and_exact_library(self):
        for key, value in (("status", "blocked"), ("verified", False), ("scope", "baseline")):
            with patch.dict(self.history.return_value, {key: value}), self.assertRaises(ValueError):
                self.go()
        with patch.dict(self.history.return_value["views"][1], textTransitions=0):
            with self.assertRaises(ValueError):
                self.go()
        with (patch.object(printer, "SCRIPT", "a"*64),
              self.assertRaisesRegex(ValueError, "PRINT_LIBRARY")):
            self.go()
        self.original["extra.mjs"] = b"export const extra=1"
        h.save(self.source / "extra.mjs", self.original["extra.mjs"])
        self.install()
        with self.assertRaisesRegex(ValueError, "PRINT_LIBRARY"):
            self.go()
        self.runner.assert_not_called()

    def test_reject_keyboard_only_missing_accents_and_different_project(self):
        self.install(project="other")
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go()
        for plan in self.plans:
            plan["steps"][:1] = [
                dict(action="key", key=k, focus="#clear") for k in ("Tab", "Enter")
            ]
        self.install()
        with self.assertRaisesRegex(ValueError, "PRINT_SOURCE"):
            self.go()
        del self.old["fit"]["accents"]
        self.install()
        with self.assertRaisesRegex(ValueError, "PRINT_SOURCE"):
            self.go()
        self.assertFalse(self.prints.exists())

    def test_stale_approval_source_zip_or_remote_identity_cannot_start(self):
        seal = self.go()["seal"]
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.go(dict(print=dict(self.spec, cell=2), confirm=seal))
        drift = dict(SNAPSHOT, binding="a"*64)
        self.bind.side_effect = lambda online: drift if online else SNAPSHOT
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go(dict(print=self.spec, confirm=seal))
        for path in (self.source / "index.html", self.folder / "game.zip"):
            data = path.read_bytes()
            path.write_bytes(data+b" ")
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.go()
            path.write_bytes(data)
        self.bind.side_effect = None
        self.bind.return_value = dict(SNAPSHOT, binding="a"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go()
        self.assertFalse(self.prints.exists())
        self.runner.assert_not_called()

    def test_drift_after_first_view_does_not_start_second_or_clear_claim(self):
        seal = self.go()["seal"]
        path = self.source / "index.html"
        raw = path.read_bytes()

        def drift(*args):
            path.write_bytes(raw+b" ")
            return png(), 32, 16
        self.runner.side_effect = drift
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go(dict(print=self.spec, confirm=seal))
        path.write_bytes(raw)
        audit = self.go({"audit": seal})
        self.assertEqual((audit["status"], audit["code"]), ("blocked", "INCOMPLETE"))
        self.assertTrue(audit["consumed"])
        self.assertFalse(audit["verified"] or audit["accepted"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.confirm()
        self.runner.assert_called_once()

    def test_anonymous_failure_on_first_view_blocks_second(self):
        self.runner.side_effect = RuntimeError("NEVER_DISCLOSE")
        result = self.confirm()
        self.assertEqual((result["status"], result["code"]), ("blocked", "PRINT_BROWSER"))
        self.assertNotIn("NEVER_DISCLOSE", json.dumps(result))
        self.assertTrue(result["consumed"])
        self.assertEqual(self.go({"audit": result["seal"]}), dict(result, readOnly=True))
        self.runner.assert_called_once()

    def test_second_view_wrong_dimensions_keeps_only_valid_first_image(self):
        self.runner.side_effect = [(png(), 32, 16), (png(), 30, 16)]
        result = self.confirm()
        self.assertEqual((result["status"], result["code"]), ("blocked", "PRINT_IMAGE"))
        directory = self.prints / result["seal"]
        self.assertTrue((directory / "print-0.png").exists())
        self.assertFalse((directory / "print-1.png").exists())
        self.assertTrue(self.go({"audit": result["seal"]})["verified"])

    def test_audit_remeasures_raster_and_rejects_claim_or_report_changes(self):
        seal = self.confirm()["seal"]
        directory = self.prints / seal
        image = directory / "print-0.png"
        image.write_bytes(png(flat=True))
        with self.assertRaisesRegex(ValueError, "PRINT_IMAGE"):
            self.go({"audit": seal})
        image.write_bytes(png())
        report = directory / "report.json"
        fake = h.canonical(dict(json.loads(report.read_bytes()), accepted=True))
        report.write_bytes(fake)
        (directory / "receipt.sha256").write_bytes(h.sha(fake).encode())
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go({"audit": seal})
        claim = next(p for p in (self.prints / "claims").iterdir() if not p.suffix)
        claim.write_bytes(b"f"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go({"audit": seal})


if __name__ == "__main__":
    unittest.main()
