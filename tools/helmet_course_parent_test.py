"""Exercise the prior-claim chain using only synthetic material."""

import copy
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_course_test as course  # noqa: E402
import helmet_jump as jump  # noqa: E402
import helmet_physics_test as setup  # noqa: E402
import helmet_thread as worker  # noqa: E402


class Diversity(unittest.TestCase):
    setup_probe = setup.Physics.setup_probe
    go = setup.Physics.go

    def seed(self, success=False, **opts):
        core = course.CORE
        if not success:
            core = core.replace(b'["goal"]', b'["fall"]').replace(b'"won"', b'"failed"')
        self.setup_probe(core=core)
        p = self.spec["plan"] = copy.deepcopy(course.PLAN)
        del p["courseLevel"]
        base = self.go(dict(self.req, confirm=self.go()["seal"]))
        p["courseLevel"] = 1
        original = self.go(dict(self.req, confirm=self.go()["seal"]), **opts)
        p["diversify"] = True
        return base, original

    def test_chain_and_binding(self):
        base, original = self.seed()
        self.assertEqual(original["result"]["end"], "UNRESOLVED")
        for folder, part in (("modules", self.spec["modules"]), ("incoming", self.spec)):
            path = self.store / "helmet" / folder / part["source"]
            part["source"] += "-renewed"
            shutil.copytree(path, path.with_name(part["source"]))
        version = "b"*40
        preview = self.go(release=version)
        self.assertEqual(preview["parent"]["seal"], original["seal"])
        self.assertEqual(original["parent"]["seal"], base["seal"])
        cmd = dict(self.req, confirm=preview["seal"])
        report = self.go(cmd, release=version)
        self.assertTrue(report["executed"] and report["verified"])
        self.assertEqual(report["result"]["end"], "UNRESOLVED")
        self.assertGreaterEqual(report["result"]["platforms"], 1)
        self.assertEqual(self.go({"audit": report["seal"]}, version), dict(report, readOnly=True))
        self.assertEqual(self.go({"audit": original["seal"]}), dict(original, readOnly=True))
        new = self.go(release="c"*40)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.req, confirm=new["seal"]), release="c"*40)
        p = self.spec["plan"]
        p["courseLevel"] = 2
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        p["courseLevel"] = 1
        p["short"] = "X"
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        p["short"] = course.PLAN["short"]
        self.bind.return_value["binding"] = "e"*64
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        self.bind.return_value["binding"] = "d"*64
        root = self.store / "helmet" / "computations"
        for prior in [original, base]:
            receipt = root / prior["seal"] / "receipt.sha256"
            data = receipt.read_bytes()
            receipt.write_bytes(b"f"*64)
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.go({"audit": report["seal"]}, version)
            receipt.write_bytes(data)

    def test_no_second_chance_for_winner(self):
        _, original = self.seed(success=True)
        self.assertEqual(original["result"]["end"], "WON")
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()

    def test_no_second_chance_for_runtime_exception(self):
        def fail(*args, **kwargs):
            raise ValueError("BROWSER")
        _, report = self.seed(observe=fail)
        self.assertIsNone(report["executed"])
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()

    def test_distinct_input(self):
        plan = dict(course.PLAN, diversify=True)
        jump.validate(plan)
        for value in [1, None, 0, False, "true"]:
            with self.assertRaisesRegex(ValueError, "JUMP_PLAN"):
                jump.validate(dict(plan, diversify=value))
        for key in ("courseLevel", "rejump"):
            with self.assertRaisesRegex(ValueError, "JUMP_PLAN"):
                jump.validate({k: v for k, v in plan.items() if k != key})
        before = dict(project="test", spec=dict(modules={}, expected="a"*64, plan=course.PLAN))
        after = dict(before, spec=dict(before["spec"], plan=plan))
        self.assertNotEqual(worker.claim_key(before), worker.claim_key(after))
        self.assertEqual(worker.claim_key(after), worker.claim_key(dict(after, release="z")))


if __name__ == "__main__":
    unittest.main()
