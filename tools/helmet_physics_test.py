"""End-to-end checks with a disposable two-entry project and no external services."""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_jump_test as jump  # noqa: E402
import helmet_spring_test as spring  # noqa: E402
import helmet_thread as worker  # noqa: E402
from helmet_physics_inputs_test import fixture  # noqa: E402


class Physics(unittest.TestCase):
    def setup_probe(self, levels=None, *, core=jump.CORE):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.spec = fixture(self.store, core, levels)
        self.spec["plan"] = jump.plan()
        self.req = {"physics": self.spec}
        self.bind = Mock(return_value=dict(binding="d"*64, patches=[]))

    def go(self, req=None, release="a"*40, **opts):
        return worker.handoff(self.store, "test", release, self.req if req is None else req,
                              self.bind, Mock(), **opts)

    def test_real_offline_calculation_and_audit(self):
        self.setup_probe()
        preview = self.go()
        self.assertEqual((preview["scope"], preview["count"]), ("physics", 9))
        self.assertFalse(preview["consumed"] or preview["executed"])
        seal = preview["seal"]
        cmd = dict(self.req, confirm=seal)
        result = self.go(cmd)
        self.assertEqual(result["status"], "observed", result.get("code"))
        self.assertTrue(result["consumed"] and result["verified"] and result["current"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertEqual(result["result"]["levels"], 8)
        self.assertEqual([s["end"] for s in result["result"]["series"]], ["LIMIT", "LAND", "LAND"])
        self.assertEqual(self.go({"audit": seal}), dict(result, readOnly=True))
        self.assertEqual(self.go({"audit": seal}, "b"*40)["status"], "historical")
        self.assertNotIn(b"config/", h.canonical(result))
        self.assertNotIn(b"switches", h.canonical(result))
        folder = self.store / "helmet" / "computations" / seal
        self.assertEqual({x.name for x in folder.iterdir()},
                         {"manifest.json", "report.json", "receipt.sha256", "outcome.json"})
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(cmd)
        # Swapping a mapping or changing the engine does not replenish a claim.
        self.spec["plan"].update(short="L", long="S")
        revised = self.go(release="b"*40)
        self.assertNotEqual(seal, revised["seal"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.req, confirm=revised["seal"]), release="b"*40)
        self.assertEqual(sum(bool(c.args[0]) for c in self.bind.call_args_list), 1)
        (folder / "outcome.json").write_bytes(h.canonical(dict(result["result"], levels=7)))
        with self.assertRaises(ValueError):
            self.go({"audit": seal})

    def test_rejump_is_one_distinct_fixed_sequence(self):
        self.setup_probe()
        old = self.go()
        first = self.go(dict(self.req, confirm=old["seal"]))
        self.assertEqual(first["status"], "observed")
        self.spec["plan"]["rejump"] = True
        preview = self.go()
        self.assertNotEqual(preview["seal"], old["seal"])
        self.assertEqual(preview["sha256"], old["sha256"])
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.go(dict(self.req, confirm=old["seal"]))
        report = self.go(dict(self.req, confirm=preview["seal"]))
        self.assertEqual(report["status"], "observed", report.get("code"))
        self.assertTrue(report["verified"] and report["current"] and report["executed"])
        self.assertFalse(report["accepted"] or report["submitted"] or report["modelCalls"])
        self.assertEqual(report["result"]["completed"], 8)
        self.assertEqual(report["result"]["series"], [
            dict(level=i, settle=0, short=2, long=2, phase="LONG", end="LAND")
            for i in range(1, 9)
        ])
        for row in (first, report):
            self.assertEqual(self.go({"audit": row["seal"]}), dict(row, readOnly=True))
        record = self.store / "helmet" / "computations" / preview["seal"]
        self.assertNotIn(b"switches", (record / "outcome.json").read_bytes())
        for enabled in (False, True):
            plan = self.spec["plan"] = jump.plan()
            if enabled:
                plan["rejump"] = True
            plan.update(short="L", long="S")
            seal = self.go(release="b"*40)["seal"]
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.go(dict(self.req, confirm=seal), release="b"*40)
        self.assertEqual(sum(bool(c.args[0]) for c in self.bind.call_args_list), 2)

    def test_rejump_cannot_claim_all_levels_after_a_missed_second_launch(self):
        core = jump.CORE.replace(b'if(action!==null){', b'''
        if(s.level.id===4 && action==="L" && s.time>dt)return [];
        if(action!==null){''')
        self.setup_probe(core=core)
        self.spec["plan"]["rejump"] = True
        preview = self.go()
        report = self.go(dict(self.req, confirm=preview["seal"]))
        self.assertEqual((report["status"], report["code"]), ("blocked", "JUMP_INCOMPLETE"))
        self.assertTrue(report["executed"] and report["verified"] and report["consumed"])
        self.assertEqual(report["result"]["completed"], 7)
        self.assertEqual(report["result"]["series"][3]["end"], "NO_LAUNCH")
        self.assertEqual(self.go({"audit": preview["seal"]}), dict(report, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.req, confirm=preview["seal"]))

    def test_bound_spring_is_independent_and_requires_the_recorded_contact(self):
        self.setup_probe(core=spring.CORE)
        plan = self.spec["plan"] = spring.plan()
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        del plan["springLevel"]
        prior = self.go(dict(self.req, confirm=self.go()["seal"]))
        self.assertEqual(prior.get("code"), "JUMP_INCOMPLETE")
        self.assertEqual(prior["result"]["completed"], 7)
        parent = self.store / "helmet" / "computations" / prior["seal"]
        originals = {p.name: p.read_bytes() for p in parent.iterdir()}
        for folder, data in (("modules", self.spec["modules"]), ("incoming", self.spec)):
            anchor = self.store / "helmet" / folder
            (anchor / data["source"]).rename(anchor / "next")
            data["source"] = "next"
        plan["springLevel"] = 5
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        plan.update(springLevel=6, short="L", long="S")
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        plan.update(short="S", long="L")
        self.bind.return_value["binding"] = "c"*64
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go()
        self.bind.return_value["binding"] = "d"*64
        self.assertEqual(sum(bool(c.args[0]) for c in self.bind.call_args_list), 1)
        release = "b"*40
        preview = self.go(release=release)
        self.assertEqual(preview["parent"], dict(seal=prior["seal"], settle=0, short=2,
                                                receipt=h.sha(originals["report.json"])))
        self.assertEqual(self.go({"audit": prior["seal"]}, release)["status"], "historical")
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.go(dict(self.req, confirm=prior["seal"]), release)
        command = dict(self.req, confirm=preview["seal"])
        report = self.go(command, release)
        self.assertEqual(report["status"], "observed", report.get("code"))
        self.assertEqual(report["result"]["completed"], 1)
        self.assertEqual(report["result"]["series"], [
            dict(level=6, settle=0, short=2, bounce=2, long=2, springs=1, phase="LONG",
                 end="LAND", shortHeight="SAME", longHeight="SAME")
        ])
        self.assertEqual(report["parent"], preview["parent"])
        self.assertEqual(self.go({"audit": report["seal"]}, release), dict(report, readOnly=True))
        self.assertFalse(report["accepted"] or report["submitted"] or report["modelCalls"])
        again = self.go(release="c"*40)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.go(dict(self.req, confirm=again["seal"]), "c"*40)
        self.assertEqual(sum(bool(c.args[0]) for c in self.bind.call_args_list), 2)
        self.assertEqual(originals, {p.name: p.read_bytes() for p in parent.iterdir()})
        key = worker.claim_key(h.lab.read(parent / "manifest.json", 131072))
        marker = parent.parent / "claims" / (key + ".done")
        for file in (marker, parent / "report.json", parent / "receipt.sha256"):
            saved = file.read_bytes()
            file.write_bytes(b"0"*64)
            with self.assertRaises(ValueError):
                self.go({"audit": report["seal"]}, release)
            file.write_bytes(saved)
        marker.unlink()
        with self.assertRaisesRegex(ValueError, "JUMP_PARENT"):
            self.go({"audit": report["seal"]}, release)

    def test_spring_binds_response_and_reports_interruption(self):
        self.setup_probe(core=spring.CORE)
        self.spec["plan"].update(rejump=True)
        self.go(dict(self.req, confirm=self.go()["seal"]))
        self.spec["plan"].update(springLevel=6)
        seal = self.go()["seal"]
        info = dict(schema=1, project="test", release="a"*40, spec=self.spec,
                    binding="d"*64, bytes=self.go()["bytes"], parent=self.go()["parent"])
        incomplete = spring.run()
        incomplete["completed"] = 0
        incomplete["series"][0].update(end="FAILED", longHeight=None)
        report = worker.finish(info, incomplete)
        self.assertEqual((report["code"], report["executed"]), ("JUMP_INCOMPLETE", True))
        incomplete["series"][0].update(short=3)
        with self.assertRaisesRegex(ValueError, "JUMP_REPLAY"):
            worker.finish(info, incomplete)
        observe = Mock(return_value=incomplete)
        result = self.go(dict(self.req, confirm=seal), observe=observe)
        self.assertEqual(observe.call_args.kwargs, {"contact": (0, 2)})
        self.assertEqual(result["code"], "JUMP_REPLAY")
        self.assertIsNone(result["executed"])
        self.assertEqual(self.go({"audit": seal}), dict(result, readOnly=True))

    def test_wrong_order_is_a_blocked_observation(self):
        self.setup_probe([dict(id=i) for i in range(8, 0, -1)])
        seal = self.go()["seal"]
        result = self.go(dict(self.req, confirm=seal))
        self.assertEqual((result["status"], result["code"]), ("blocked", "JUMP_LEVEL"))
        self.assertTrue(result["consumed"] and result["verified"])
        self.assertEqual(self.go({"audit": seal}), dict(result, readOnly=True))

    def test_preview_and_commit_scope(self):
        self.setup_probe()
        observe = Mock()
        for req in (dict(worker=self.spec), dict(self.req, orders=[]),
                    dict(self.req, worker=self.spec), dict(self.req, audit="0"*64)):
            with self.assertRaises(ValueError):
                self.go(req, observe=observe)
        bad = copy.deepcopy(self.req)
        bad["physics"]["plan"]["step"] = "state.step"
        with self.assertRaises(ValueError):
            self.go(bad, observe=observe)
        preview = self.go(observe=observe)
        self.spec["plan"]["action"] = "other"
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.go(dict(self.req, confirm=preview["seal"]), observe=observe)
        self.assertFalse((self.store / "helmet" / "computations").exists())
        self.assertFalse(any(c.args[0] for c in self.bind.call_args_list))
        observe.assert_not_called()

    def test_uncorrelated_worker_messages_are_rejected(self):
        script = b"self.postMessage({levels:8});\n" + jump.CORE.replace(
            b"export function", b"function") + b"\nself.MAOECore={init,step};\n" + (
                jump.SCENE.replace(b"export const levels=", b"self.MAOEScene={levels:")
                .rstrip().removesuffix(b";") + b"};")
        with self.assertRaisesRegex(ValueError, "WORKER_POLICY"):
            worker.probe.observe(script, h.sha(script), jump.plan())


if __name__ == "__main__":
    unittest.main()
