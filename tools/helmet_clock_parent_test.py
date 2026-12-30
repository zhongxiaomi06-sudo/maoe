"""Disposable physics records only. Do not compile, search, or drive a page."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_clock_parent as parent  # noqa: E402
import helmet_jump_test as jump  # noqa: E402
import helmet_physics_inputs_test as pins  # noqa: E402
import helmet_track_test as track  # noqa: E402

thread, h = parent.thread, parent.h
KEY, BINDING = "test", "c" * 64


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.spec = pins._inputs(self.store, jump.CORE, [dict(id=i) for i in range(1, 9)])
        self.original = deepcopy(track.request(self.spec, jump.plan()))
        self.original["runner"]["holdMs"] = 220
        self.original["drawing"] = {}  # Verified separately by the trial verifier.
        self.original["modules"]["source"] = "new-modules"
        self.original["source"] = "new-media"
        self.root = self.store / "helmet" / "computations"
        self.claims = self.root / "claims"
        self.root.mkdir(mode=0o700)
        self.claims.mkdir(mode=0o700)
        self.plan = dict(jump.plan(), rejump=True)
        self.seed = self.record(self.plan, dict(
            levels=8, hz=120, limit=240, replays=2, completed=8, consistent=True,
            series=[dict(level=i, settle=0, short=2, long=2, phase="LONG", end="LAND")
                    for i in range(1, 9)]))

    def record(self, plan, result, **edits):
        spec = dict(self.spec, plan=plan)
        info = dict(schema=1, project=KEY, release="e"*40, bytes=1234, spec=spec, binding=BINDING)
        if "courseLevel" in plan:
            info["parent"] = thread._parent(self.root, info)
        info.update(edits)
        seal = h.sha(h.canonical(info))
        folder = self.root / seal
        folder.mkdir(mode=0o700)
        claim = self.claims / thread.claim_key(info)
        h.save(claim, seal.encode())
        h.save(folder / "manifest.json", h.canonical(info))
        report = thread.finish(info, result)
        raw = h.canonical(report)
        h.save(folder / "outcome.json", h.canonical(result))
        h.save(folder / "report.json", raw)
        h.save(folder / "receipt.sha256", h.sha(raw).encode())
        h.save(claim.with_suffix(".done"), h.sha(h.canonical([seal, result, report])).encode())
        return folder

    def level(self, i, *, unresolved=False, diversify=False, **edits):
        plan = dict(self.plan, courseLevel=i)
        row = dict(level=i, hz=120, settle=0, short=2, attempts=2, steps=450,
                   completed=1, end="WON", replays=2, frames=400, landings=1,
                   springs=0, walls=0, releases=[-40, i+200])
        if unresolved:
            row.update(completed=0, end="UNRESOLVED", replays=0, frames=0,
                       landings=0, releases=[])
        if diversify:
            plan.update(diversify=True)
            row.update(platforms=2, depth=2, frontier=1)
        return self.record(plan, row, **edits)

    def routes(self, *, original=None, binding=BINDING, key=KEY):
        return parent.routes(self.store, key, binding, original or self.original)

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def test_read_only_all_levels_with_directory_aliases_and_continuation(self):
        expected = []
        for i in range(1, 9):
            if i == 7:
                self.level(i, unresolved=True)
            folder = self.level(i, diversify=i == 7)
            expected.append(dict(level=i, frames=400, seal=folder.name, releases=[-40, i+200],
                                 receipt=h.sha((folder / "report.json").read_bytes())))
        saved, original = self.snapshot(), deepcopy(self.original)
        with patch.object(thread, "sources", side_effect=AssertionError), \
                patch.object(thread, "handoff", side_effect=AssertionError):
            self.assertEqual(self.routes(), expected)
        self.assertEqual(saved, self.snapshot())
        self.assertEqual(self.original, original)

    def test_claim_key_alone_cannot_authorize_another_input(self):
        self.level(1)
        for kind in ("enum", "image", "file"):
            original = deepcopy(self.original)
            if kind == "enum":
                original["runner"]["plan"].update(short="L", long="S")
            elif kind == "image":
                images = original["modules"]["json"]["config/part6.json"]["images"]
                images[h.sha(b"art/piece-3.png")]["sha256"] = "f"*64
            else:
                original["runner"]["sha256"][pins.ENTRY] = "b"*64
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "^CLOCK_SOURCE$"):
                self.routes(original=original)
        with self.assertRaisesRegex(ValueError, "^CLOCK_SOURCE$"):
            self.routes(binding="a"*64)
        with self.assertRaisesRegex(ValueError, "^CLOCK_HISTORY$"):
            self.routes(key="other")
        with self.assertRaisesRegex(ValueError, "^CLOCK_INPUT$"):
            self.routes(original=dict(self.original, releases=[20]))

    def test_claim_marker_and_parent_receipt_are_required(self):
        course = self.level(1)
        plan = dict(self.plan, courseLevel=1)
        marker = (self.claims / thread.claim_key(dict(project=KEY, spec=dict(
            self.spec, plan=plan)))).with_suffix(".done")
        for path in (marker, course / "outcome.json", self.seed / "receipt.sha256"):
            saved = path.read_bytes()
            path.write_bytes(b"0"*64)
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, "^CLOCK_HISTORY$"):
                self.routes()
            path.write_bytes(saved)
        marker.unlink()
        with self.assertRaisesRegex(ValueError, "^CLOCK_UNRESOLVED$"):
            self.routes()

    def test_self_consistent_unknown_manifest_field(self):
        self.level(1, keys=[-50, 300])
        with self.assertRaisesRegex(ValueError, "^CLOCK_SOURCE$"):
            self.routes()

    def test_self_consistent_boolean_schema(self):
        self.level(1, schema=True)
        with self.assertRaisesRegex(ValueError, "^CLOCK_SOURCE$"):
            self.routes()

    def test_no_fallback_on_browser_error(self):
        self.record(dict(self.plan, courseLevel=1), dict(code="BROWSER"))
        with self.assertRaisesRegex(ValueError, "^CLOCK_UNRESOLVED$"):
            self.routes()

    def test_unresolved_must_have_its_own_successful_continuation(self):
        self.level(1, unresolved=True)
        with self.assertRaisesRegex(ValueError, "^CLOCK_HISTORY$"):
            self.routes()
        self.level(1, diversify=True, unresolved=True)
        with self.assertRaisesRegex(ValueError, "^CLOCK_UNRESOLVED$"):
            self.routes()


if __name__ == "__main__":
    unittest.main()
