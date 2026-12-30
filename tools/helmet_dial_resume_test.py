"""Synthetic parent runs and private resize observations, without a browser."""

from contextlib import nullcontext
from functools import lru_cache
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_dial_resume as app  # noqa: E402
import helmet_panel_test as panel  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_thermal_turn_test as turn  # noqa: E402
from helmet_print_pixels_test import png  # noqa: E402

image = lru_cache(maxsize=4)(png)

h = app.h
KEY, PREVIOUS, RELEASE = "fixture", "d"*40, "e"*40
BINDING = dict(binding="9"*64, patches=[])
FOOTPRINT = dict(sha256="a"*64, colors=2, nonUniform=True)


def old_view(files, plan):
    # h.handoff, h.audit and h.check_view still run unchanged.
    viewport = {k: plan[k] for k in ("width", "height")}
    images = [image(*viewport.values())] * 9
    hashes = [h.sha(b) for b in images]
    rows = [dict(round=1, ready=True, changed=i in (3, 4), presses=int(i >= 2),
                 hits=int(i >= 2), pixels=FOOTPRINT) for i in range(9)]
    steps = [dict(action=step["action"], changed=False) for step in plan["steps"]]
    steps[0].update(transition=False, textMatched=True)
    steps[6]["readoutWait"] = dict(snapped=True, thermalMatched=True, elapsedMs=2600,
                                    quietMs=160, frames=8)
    steps[7].update(transition=False)
    mount = h.browser.mount_digest(viewport, plan["steps"], hashes)
    return dict(ok=True, accepted=False, origin="offline-https", viewport=viewport,
                actions=6, assertions=2, transitions=0, steps=steps, frames=9, sha256=hashes,
                surfaceFrames=rows, surface=stage.summary(rows), subdirectory=True,
                mountSha256=mount), images


def observation(size):
    rows, pictures = [], []
    for i, (target, events) in enumerate(zip(app.driver.TARGETS, app.driver._EVENTS, strict=True)):
        viewport = app.driver.frame_size(size, i)
        held = 2 <= i <= 4
        presses = 0 if i < 2 or i == 9 else 2 if i == 8 else 1
        turns = 0 if i < 6 or i == 9 else 1 if i == 6 else 2
        label = app.driver.COMFORT if 5 <= i <= 7 else "b"*64
        rows.append(dict(viewport=list(viewport), events=events, round=2 if i == 9 else 1,
                         press=presses, hit=presses, keys=turns, keyHit=turns,
                         capture=i == 2, focus=1 <= i <= 8, target=target, actual=target,
                         rest=1, label=label, quiet=0 if held else 300, ticks=0 if held else 6))
        pictures.append(image(*viewport))
    return dict(stage="CLOSE", samples=rows, pictures=pictures)


def notification(state, at_resize, final):
    """Inject only synthetic observation data, leaving the real driver intact."""
    rows = state["samples"]
    rows[3]["events"] = "KDgmmmm<>" + at_resize
    for i, row in enumerate(rows[4:], 4):
        row["events"] = app.driver._EVENTS[i].replace("<>l", "<>" + final, 1)


class Samples(unittest.TestCase):
    def test_resize_report_can_precede_or_follow_loss(self):
        for size in app.driver.SIZES:
            for final in ("l", "lr", "lrr"):
                for n in range(len(final)+1):
                    with self.subTest(size=size, final=final, n=n):
                        state = observation(size)
                        notification(state, final[:n], final)
                        app.driver.check_state(size, state)

    def test_reject_misordered_or_replayed_resize_events(self):
        size = app.driver.SIZES[0]
        for at_resize, final in (
            ("", ""), ("r", "rl"), ("", "ll"), ("l", "ll"), ("lx", "l"),
            ("lr", "l"), ("lrr", "lr"), ("", "lrrr"), ("", "lx"),
            ("", "Ul"), ("", "lK"), ("", "lrg"), ("", "l<>l"),
        ):
            with self.subTest(at_resize=at_resize, final=final):
                state = observation(size)
                notification(state, at_resize, final)
                with self.assertRaisesRegex(ValueError, "RESUME_ORDER"):
                    app.driver.check_state(size, state)
        for i, changed in (
            (3, "KDgmmmml<>"), (3, "KDgmmmm<l>"), (4, "KDgmmmm<>lKx"),
            (4, "KDgmmmm<>lxrK"), (5, "KDgmmmm<>lrxKU"),
            (6, "KDgmmmm<>lxKUKK"), (8, "KDgmmmm<>lxKUKKDgmmmmlU"),
            (9, "KDgmmmm<>lxKUKKDgmmmmUlBB"),
        ):
            with self.subTest(i=i, changed=changed):
                state = observation(size)
                state["samples"][i]["events"] = changed
                with self.assertRaisesRegex(ValueError, "RESUME_ORDER"):
                    app.driver.check_state(size, state)

    def test_cancellation_is_not_an_ordinary_release(self):
        for index, field, value in (
            (2, "capture", False), (3, "capture", True), (3, "events", "KDgmmmmUl"),
            (4, "events", "KDgmmmm<>lK"), (4, "keys", 1), (4, "focus", False),
            (5, "actual", 67.39), (5, "target", 68.01), (5, "ticks", 2),
            (6, "label", "0"*64), (6, "quiet", 149), (6, "actual", True),
            (7, "rest", 9.1), (7, "keyHit", 1), (8, "hit", 1), (9, "round", 1),
        ):
            with self.subTest(index=index, field=field):
                size = app.driver.SIZES[0]
                state = observation(size)
                state["samples"][index][field] = value
                with self.assertRaisesRegex(ValueError, "RESUME_"):
                    app.driver.check_state(size, state)

    def test_allow_rounding_but_not_a_different_pull(self):
        plans = app.driver.plans()
        step = plans[0]["steps"][4]
        step["x"] -= 1
        app.driver.validate(plans)
        step["x"] -= 1
        with self.assertRaisesRegex(ValueError, "RESUME_POINTS"):
            app.driver.validate(plans)


class Ledger(unittest.TestCase):
    def setUp(self):
        panel.setup(self)
        self.req["surface"]["nudge"] = turn.NUDGE.copy()
        self.req["plans"] = app.driver.plans()
        self.base = self.store / "helmet"
        self.root = self.base / "dial-resumes"
        self.pipe = Mock(return_value=BINDING)
        self.guard = Mock()
        self.ancestry = self.enterContext(patch.object(app.trial, "_history"))
        self.enterContext(patch.object(h, "compile_modules", side_effect=self.compile))
        self.enterContext(patch("helmet_pixels.sample", return_value=FOOTPRINT))
        self.install()
        self.states = [observation(size) for size in app.driver.SIZES]
        self.run = self.enterContext(patch.object(app.driver, "run",
                                                 AsyncMock(return_value=self.states)))

    def compile(self, store, req, original):
        data = {p.name: p.read_bytes() for p in self.modules.iterdir()}
        return h.fingerprint(data), b"/* Synthetic static projection. */"

    def install(self):
        def parent(**fields):
            return h.handoff(self.store, KEY, PREVIOUS, dict(self.req, **fields),
                             lambda online: BINDING, self.guard, observe=old_view)

        seal = parent()["seal"]
        report = parent(confirm=seal)
        self.assertEqual(report["status"], "observed")
        self.folder = self.base / "runs" / seal
        self.spec = dict(previous=seal, sha256=report["sha256"])

    def send(self, req=None, release=RELEASE):
        return app.handoff(self.store, KEY, release, self.spec if req is None else req,
                           self.guard, self.pipe)

    def confirm(self):
        seal = self.send()["seal"]
        return self.send(dict(self.spec, confirm=seal))

    def test_exact_old_archive_new_pair_and_read_only_audit(self):
        before = {f: h.sha(f.read_bytes()) for f in self.folder.iterdir()}
        preview = self.send()
        self.assertEqual(preview["scope"], "dial-resume")
        self.assertEqual(preview["files"], 6)
        self.assertFalse(preview["executed"] or self.root.exists())
        self.run.assert_not_awaited()
        seal = preview["seal"]
        result = self.send(dict(self.spec, confirm=seal))
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["consumed"] and result["verified"] and result["current"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["rightsVerified"])
        self.assertEqual([r["frames"] for r in result["views"]], [10, 10])
        self.assertEqual([r["samples"] for r in result["views"]], [10, 10])
        self.assertEqual(self.ancestry.call_args.args, (PREVIOUS, RELEASE))
        files, plans = self.run.call_args.args
        self.assertEqual(plans, self.req["plans"])
        self.assertEqual(h.archive.package(files), (self.folder/"game.zip").read_bytes())
        path = self.root / seal
        report = json.loads((path / "report.json").read_bytes())
        for size, state, row in zip(app.driver.SIZES, self.states, report["views"], strict=True):
            self.assertEqual(row["samples"], state["samples"])
            self.assertEqual(row["frames"], [h.sha(b) for b in state["pictures"]])
            for i, data in enumerate(state["pictures"]):
                self.assertEqual(h.regular(path / f"{size[0]}-{i}.png", 9_000_000), data)
        stored = {f: f.stat().st_mtime_ns for f in self.root.rglob("*")}
        audit = self.send(dict(audit=seal))
        self.assertEqual(audit, dict(result, readOnly=True, executed=False))
        self.assertEqual(self.send(dict(audit=seal), "f"*40)["status"], "historical")
        self.assertEqual(stored, {f: f.stat().st_mtime_ns for f in self.root.rglob("*")})
        self.assertEqual(before, {f: h.sha(f.read_bytes()) for f in self.folder.iterdir()})
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(dict(self.spec, confirm=seal))
        self.run.assert_awaited_once()
        self.assertEqual(sum(c.args[1] for c in self.pipe.call_args_list), 1)

    def test_same_audit_retains_both_loss_orders_and_rejects_rewritten_prefix(self):
        notification(self.states[0], "lr", "lrr")
        notification(self.states[1], "", "l")
        result = self.confirm()
        self.assertEqual(result["status"], "observed")
        request = dict(audit=result["seal"])
        self.assertEqual(self.send(request), dict(result, readOnly=True, executed=False))
        folder = self.root / result["seal"]
        report = json.loads((folder / "report.json").read_bytes())
        for state, row in zip(self.states, report["views"], strict=True):
            self.assertEqual(row["samples"], state["samples"])
        # Each row alone looks valid, but the held sample erased an earlier move.
        report["views"][0]["samples"][4]["events"] = "KDgmmmm<>lxK"
        raw = h.canonical(report)
        (folder / "report.json").write_bytes(raw)
        (folder / "receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "RESUME_ORDER"):
            self.send(request)
        self.run.assert_awaited_once()

    def test_cli_reads_only_the_seal_for_audit(self):
        def call(raw, expected):
            with patch.object(sys, "argv", ["resume", KEY, "--release", RELEASE]), \
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw))), \
                    patch.object(sys, "stdout", io.StringIO()) as output, \
                    patch.object(h, "controller_session",
                                 return_value=nullcontext((self.store, self.guard, self.pipe))):
                self.assertEqual(h.main(app.execute), expected)
                return json.loads(output.getvalue())

        self.assertEqual(call(b'{"audit":1,"audit":2}', 2)["status"], "blocked")
        result = self.confirm()
        audit = call(h.canonical(dict(audit=result["seal"])), 0)
        self.assertEqual(audit, dict(result, readOnly=True, executed=False))
        self.run.assert_awaited_once()

    def test_same_zip_another_parent_cannot_buy_another_visit(self):
        first = self.confirm()
        self.req["plans"][0]["steps"][2]["x"] += 1
        self.install()
        self.assertEqual(first["sha256"], self.spec["sha256"])
        preview = self.send()
        self.assertNotEqual(preview["seal"], first["seal"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(dict(self.spec, confirm=preview["seal"]))
        self.run.assert_awaited_once()
        self.assertEqual(sum(c.args[1] for c in self.pipe.call_args_list), 1)

    def test_otherwise_valid_parent_with_another_thermal_route_is_rejected(self):
        self.req["plans"][1]["steps"][6]["thermalTarget"] = 69
        self.install()
        with self.assertRaisesRegex(ValueError, "RESUME_ROUTE"):
            self.send()
        self.assertFalse(self.root.exists())
        self.run.assert_not_awaited()

    def test_strict_request_and_binding(self):
        for req in (dict(audit="BAD"), dict(self.spec, audit="0"*64), dict(self.spec, plans=[]),
                    dict(previous=self.spec["previous"]), dict(self.spec, sha256="a"*64),
                    dict(self.spec, confirm="a"*64), dict(self.spec, source="override")):
            with self.subTest(fields=list(req)), self.assertRaises(ValueError):
                self.send(req)
        seal = self.send()["seal"]
        for snapshot in (dict(BINDING, patches=[{}]), dict(BINDING, binding="1"*64)):
            self.pipe.return_value = snapshot
            with self.assertRaises(ValueError):
                self.send()
        self.pipe.side_effect = lambda orders, online: snapshot if online else BINDING
        with self.assertRaisesRegex(ValueError, "RESUME_BINDING"):
            self.send(dict(self.spec, confirm=seal))
        self.run.assert_not_awaited()

    def test_unverified_or_altered_parent(self):
        audited = h.audit(self.store, KEY, self.spec["previous"])
        for change in (dict(verified=False), dict(status="blocked"), dict(scope="dial"),
                       dict(readOnly=False), dict(seal="b"*64)):
            with patch.object(h, "audit", return_value=dict(audited, **change)), \
                    self.assertRaises(ValueError):
                self.send()
        for file in (self.folder / "receipt.sha256", self.folder / "game.zip",
                     self.entry / "NOTICE.txt", self.modules / "core.ts"):
            raw = file.read_bytes()
            file.write_bytes(raw+b"x")
            with self.subTest(name=file.name), self.assertRaises(ValueError):
                self.send()
            file.write_bytes(raw)
        with patch.object(stage, "surface_script", return_value=b"changed"), \
                self.assertRaises(ValueError):
            self.send()
        self.assertFalse(self.root.exists())
        self.run.assert_not_awaited()

    def test_audit_rechecks_source_images_and_claim(self):
        result = self.confirm()
        path = self.root / result["seal"]
        request = dict(audit=result["seal"])
        for file in (self.folder / "game.zip", self.modules / "core.ts", path / "manifest.json",
                     path / "1366-0.png", path / "receipt.sha256", next(self.root.glob("*.done")),
                     next(self.root.glob("*.claim"))):
            raw = file.read_bytes()
            file.write_bytes(raw+b"x")
            with self.subTest(name=file.name), self.assertRaises(ValueError):
                self.send(request)
            file.write_bytes(raw)
        report = json.loads((path / "report.json").read_bytes())
        report["views"][1]["samples"][1]["press"] = 1
        raw = h.canonical(report)
        (path / "report.json").write_bytes(raw)
        (path / "receipt.sha256").write_text(h.sha(raw))
        with self.assertRaisesRegex(ValueError, "RESUME_HIT"):
            self.send(request)
        self.run.assert_awaited_once()

    def test_failure_keeps_both_views_and_bound_prefix(self):
        state = self.states[0]
        state.update(stage="RESIZE", pictures=state["pictures"][:1], samples=state["samples"][:1],
                     code="RESUME_RELEASE")
        result = self.confirm()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["views"][0]["code"], "RESUME_RELEASE")
        self.assertEqual([r["frames"] for r in result["views"]], [1, 10])
        self.assertEqual(self.send(dict(audit=result["seal"]))["views"], result["views"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.confirm()
        self.run.assert_awaited_once()

    def test_invalid_pair_and_wrong_frame_size(self):
        self.states[0]["pictures"][3] = self.states[0]["pictures"][0]
        self.states[1]["private"] = "do not store"
        result = self.confirm()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([r["code"] for r in result["views"]], ["RESUME_PNG", "RESUME_RECORD"])
        self.assertFalse(list((self.root / result["seal"]).glob("*.png")))

    def test_browser_error_is_anonymous(self):
        self.run.side_effect = RuntimeError("secret")
        result = self.confirm()
        self.assertEqual([r["code"] for r in result["views"]], ["RESUME_BROWSER"]*2)
        self.assertNotIn("secret", str(result))

    def test_source_change_preserves_claim_without_done(self):
        seal = self.send()["seal"]

        async def mutate(files, plans):
            (self.modules / "core.ts").write_bytes(b"changed")
            return self.states

        self.run.side_effect = mutate
        with self.assertRaises(ValueError):
            self.send(dict(self.spec, confirm=seal))
        self.assertEqual(len(list(self.root.glob("*.claim"))), 1)
        self.assertFalse(list(self.root.glob("*.done")))
        (self.modules / "core.ts").write_bytes(panel.base.CORE)
        damaged = self.send(dict(audit=seal))
        self.assertEqual(damaged["code"], "INCOMPLETE")
        self.assertFalse(damaged["verified"])
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(dict(self.spec, confirm=seal))
        self.run.assert_awaited_once()

    def test_space_before_claim(self):
        seal = self.send()["seal"]
        with patch.object(app.os, "statvfs", return_value=Mock(f_bavail=1, f_frsize=1)):
            with self.assertRaisesRegex(ValueError, "RESUME_SPACE"):
                self.send(dict(self.spec, confirm=seal))
        self.run.assert_not_awaited()
        self.assertFalse(list(self.root.glob("*.claim")))


if __name__ == "__main__":
    unittest.main()
