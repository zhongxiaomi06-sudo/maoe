"""Private synthetic records. No project, live GitHub request, or model call."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_thread as worker  # noqa: E402
from helmet_mesh_test import plan, receipt  # noqa: E402
from helmet_probe_test import SCRIPT  # noqa: E402

KEY, REL = "sample", "3" * 40
SNAP = dict(binding="d" * 64, patches=[])


class WorkerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.dir = self.root / "helmet" / "modules" / "specimen"
        for folder in [self.dir.parent.parent, self.dir.parent, self.dir]:
            folder.mkdir(mode=0o700)
        files = {
            "entry.ts": 'import {zero} from "./lib";\n'+SCRIPT.replace("count=0", "count=zero"),
            "lib.ts": "export const zero:number=0;",
        }
        pins = {}
        for name, text in files.items():
            h.save(self.dir / name, text.encode())
            pins[name] = h.sha(text.encode())
        graph = dict(entry="entry.ts", files=files, sha256=pins, workerProof=True)
        proc = subprocess.run(
            [h.lab.node(h.lab.ROOT), "tools/helmet-modules.mjs"],
            input=h.canonical(graph), cwd=h.lab.ROOT, stdout=subprocess.PIPE,
            env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
            check=True, timeout=30,
        )
        proof = json.loads(proc.stdout)
        self.spec = dict(source="specimen", entry="entry.ts", plan=plan(),
                         sha256=pins, expected=proof["sha256"])
        self.request = {"worker": self.spec}
        self.bind = Mock(return_value=SNAP)
        self.guard = Mock()
        self.runner = Mock(return_value=receipt())

    def go(self, req=None, *, real=False, release=REL, key=KEY):
        opt = {} if real else {"observe": self.runner}
        return worker.handoff(self.root, key, release, self.request if req is None else req,
                              self.bind, self.guard, **opt)

    def test_pinned_compiler_real_chrome_and_read_only_audit(self):
        orig = self.go(real=True)
        self.assertEqual(orig["status"], "preview")
        self.assertFalse(orig["executed"])
        self.assertFalse((self.root / "helmet" / "computations").exists())
        confirm = dict(self.request, confirm=orig["seal"])
        result = self.go(confirm, real=True)
        self.assertEqual(result["status"], "observed", result.get("code"))
        self.assertEqual(result["result"], receipt())
        self.assertTrue(result["consumed"] and result["current"] and result["verified"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertNotIn("tile-result", json.dumps(result))
        self.assertEqual(self.go({"audit":orig["seal"]}), dict(result, readOnly=True))
        old = self.go({"audit":orig["seal"]}, release="b"*40)
        self.assertEqual(old["status"], "historical")
        self.assertFalse(old["current"])
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go({"audit":orig["seal"]}, key="other")
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(confirm)
        next_seal = self.go(release="b"*40)["seal"]
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.request, confirm=next_seal), release="b"*40)
        self.runner.assert_not_called()
        self.assertEqual(sum(c.args[0] for c in self.bind.call_args_list), 1)
        run = self.root / "helmet" / "computations" / orig["seal"]
        self.assertEqual({f.name for f in run.iterdir()},
                         {"outcome.json","manifest.json","receipt.sha256","report.json"})
        self.assertFalse(any(b"self.onmessage" in f.read_bytes() for f in run.iterdir()))

    def test_recheck_on_confirmation(self):
        seal = self.go()["seal"]
        self.spec["plan"]["messages"][2]["id"] = 99
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.go(dict(self.request, confirm=seal))
        self.spec["plan"] = plan()
        self.bind.side_effect = lambda online: dict(SNAP, binding="9"*64) if online else SNAP
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go(dict(self.request, confirm=seal))
        self.assertFalse((self.root / "helmet" / "computations").exists())
        self.runner.assert_not_called()

    def test_failures_are_consumed_and_anonymous(self):
        seal = self.go()["seal"]
        self.runner.side_effect = RuntimeError("NEVER_DISCLOSE")
        result = self.go(dict(self.request, confirm=seal))
        self.assertEqual(result["code"], "BROWSER")
        self.assertEqual(result["status"], "blocked")
        self.assertIsNone(result["executed"])
        self.assertNotIn("NEVER_DISCLOSE", json.dumps(result))
        self.assertEqual(self.go({"audit":seal}), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.request, confirm=seal))
        self.runner.assert_called_once()

    def test_no_scope_escalation_via_recomputed_receipt(self):
        seal = self.go()["seal"]
        self.go(dict(self.request, confirm=seal))
        run = self.root / "helmet" / "computations" / seal
        report = run / "report.json"
        raw = h.canonical(dict(json.loads(report.read_bytes()), accepted=True))
        report.write_bytes(raw)
        (run / "receipt.sha256").write_bytes(h.sha(raw).encode())
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go({"audit":seal})
        self.runner.assert_called_once()

    def test_reject_unbound_or_drifted_files(self):
        with self.assertRaises(ValueError):
            self.go(dict(self.request, orders=[]))
        with self.assertRaises(ValueError):
            self.go({"worker":dict(self.spec, source="../other")})
        for name in ("node_modules/a.ts", "../lib.ts", "dir/.hidden/a.ts", "Node_Modules/a.ts"):
            pins = {name: "a"*64}
            with self.assertRaisesRegex(ValueError, "WORKER_INPUT"):
                self.go({"worker":dict(self.spec, entry=name, sha256=pins)})
        with self.assertRaisesRegex(ValueError, "WORKER_HASH"):
            self.go({"worker":dict(self.spec, expected="f"*64)})
        extra = self.dir / "extra.ts"
        h.save(extra, b"const x=1;")
        with self.assertRaisesRegex(ValueError, "WORKER_INPUT"):
            self.go()
        extra.unlink()
        helper = self.dir / "lib.ts"
        original = helper.read_bytes()
        helper.write_bytes(original+b" ")
        with self.assertRaisesRegex(ValueError, "WORKER_HASH"):
            self.go()
        parent = self.dir.parent / "outside.ts"
        os.rename(helper, parent)
        helper.symlink_to(parent)
        with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
            self.go()
        self.runner.assert_not_called()

    def test_claim_bound_to_messages_not_assertions(self):
        info = dict(project=KEY, spec=self.spec)
        claim = worker.claim_key(info)
        self.spec["plan"]["growth"]["vertices"] += 1
        self.spec["plan"]["messages"][1]["brush"]["z"] = 3.0
        self.spec["plan"]["vectors"].reverse()
        self.assertEqual(worker.claim_key(info), claim)
        self.spec["plan"]["messages"][1]["brush"]["z"] = 4
        self.assertNotEqual(worker.claim_key(info), claim)

    def test_unfinished_observation_is_not_a_new_authorization(self):
        seal = self.go()["seal"]
        self.runner.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.go(dict(self.request, confirm=seal))
        audit = self.go({"audit":seal})
        self.assertEqual(audit["code"], "INCOMPLETE")
        self.assertTrue(audit["consumed"] and audit["readOnly"])
        self.assertFalse(audit["accepted"] or audit["verified"] or audit["current"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.request, confirm=seal))
        self.runner.assert_called_once()

    def test_editing_both_samples_breaks_completion_record(self):
        seal = self.go()["seal"]
        self.go(dict(self.request, confirm=seal))
        run = self.root / "helmet" / "computations" / seal
        changed = receipt()
        for item in changed["samples"]:
            item["vertices"] += 1
        (run / "outcome.json").write_bytes(h.canonical(changed))
        report = run / "report.json"
        raw = h.canonical(dict(json.loads(report.read_bytes()), result=changed))
        report.write_bytes(raw)
        (run / "receipt.sha256").write_bytes(h.sha(raw).encode())
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.go({"audit":seal})
        self.runner.assert_called_once()


if __name__ == "__main__":
    unittest.main()
