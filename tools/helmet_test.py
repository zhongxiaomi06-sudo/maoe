"""No service, credentials, project, model or application content in these tests."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402

KEY, REL = "sample", "1" * 40
PATCH = {"frame": "b" * 64, "files": {"game.js": "console.info('loaded')"}}
PAGE = b"""<html><body><button id="go">1</button><span hidden id="done">2</span>
<script src="/core.js"></script></body></html>"""
CORE = b"""const b=document.querySelector('#go'),d=document.querySelector('#done');
b.addEventListener('click',()=>{ d.hidden=false })
document.addEventListener('keydown',e=>{if(e.key==='r')d.hidden=true})"""


def exercise(width, height):
    return {
        "width": width,
        "height": height,
        "steps": [
            {"action": "click", "selector": "#go"},
            {"action": "assert", "selector": "#done", "transition": True},
            {"action": "key", "key": "r"},
            {"action": "assert", "selector": "#done", "visible": False},
        ],
    }


class Desktop(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.store = Path(d.name).resolve()
        self.original = self.store / "helmet" / "incoming" / "demo"
        for directory in [self.original.parent.parent, self.original.parent, self.original]:
            directory.mkdir(mode=0o700)
        h.save(self.original / "index.html", PAGE)
        h.save(self.original / "core.js", CORE)
        self.req = {
            "source": "demo",
            "orders": ["a" * 64],
            "relative": True,
            "plans": [exercise(1366, 768), exercise(1920, 1080)],
            "hooks": {"go": "#go"},
        }
        self.calls = []
        self.patch = PATCH

    def snapshot(self, online):
        self.calls.append(online)
        return {"binding": "c" * 64, "patches": [self.patch]}

    def preview(self, req=None):
        req = self.req if req is None else req
        return h.handoff(self.store, KEY, REL, req, self.snapshot, lambda: None)

    def test_browser_pair(self):
        preview = self.preview()
        self.assertEqual(self.calls, [False])
        self.assertFalse(preview["executed"])
        seal = preview["seal"]
        confirm = dict(self.req, confirm=seal)
        result = self.preview(confirm)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(self.calls.count(True), 1)
        self.assertEqual(result["next"], "REVIEW_GAMEPLAY_ART_RIGHTS")
        other = dict(self.req, licenses={"index.html": "9" * 64})
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.preview(dict(other, confirm=self.preview(other)["seal"]))
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        self.assertFalse(result["readOnly"])
        self.assertTrue(result["current"])
        self.assertEqual(
            {**h.audit(self.store, KEY, seal), "current": True}, dict(result, readOnly=True)
        )
        for view in result["views"]:
            self.assertEqual(view["actions"], 2)
            self.assertEqual(view["frames"], 5)
            self.assertEqual(view["transitions"], 2)
        for invalid in [
            dict(confirm, orders=["8" * 64]),
            dict(confirm, plans=self.req["plans"][:1]),
        ]:
            with self.assertRaisesRegex(ValueError, "APPROVAL"):
                self.preview(invalid)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.preview(confirm)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            h.audit(self.store, "unrelated", seal)
        self.assertEqual(self.calls.count(True), 1)
        parent = self.store / "helmet" / "runs" / seal
        blob = (parent / "game.zip").read_bytes()
        game = h.archive.verify_package(blob)
        self.assertIn(b"./core.js", game["index.html"])
        self.assertEqual(game["maoe-step-1.js"], PATCH["files"]["game.js"].encode())
        self.assertEqual((self.original / "index.html").read_bytes(), PAGE)
        for name in ["game.zip", "view-0-00.png", "receipt.sha256", "report.json", "manifest.json"]:
            p = parent / name
            raw = p.read_bytes()
            p.write_bytes(b"{}")
            with self.assertRaises((ValueError, KeyError)):
                h.audit(self.store, KEY, seal)
            p.write_bytes(raw)

    def test_two_persistent_counters_do_not_count_as_visibility_changes(self):
        (self.original / "core.js").write_bytes(
            b"localStorage.setItem('n','0');const b=document.querySelector('button');"
            b"b.onclick=()=>{localStorage.setItem('n','2');b.textContent=localStorage.getItem('n')}"
        )
        req = dict(self.req, plans=[exercise(1366, 768), exercise(1920, 1080)])
        for plan in req["plans"]:
            plan["steps"][1:] = [dict(action="assert", selector="#go", textSha256=h.sha(b"2"),
                                     textTransition=True)]
        seal = self.preview(req)["seal"]
        result = self.preview(dict(req, confirm=seal))
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(result["next"], "REVIEW_GAMEPLAY_ART_RIGHTS")
        self.assertFalse(result["accepted"])
        for view in h.audit(self.store, KEY, seal)["views"]:
            self.assertEqual((view["textTransitions"], view["transitions"]), (1, 0))

    def test_rebuilt_counter_binds_old_new_and_frame_on_both_viewports(self):
        (self.original / "core.js").write_bytes(
            b"const b=document.querySelector('button');"
            b"b.onclick=()=>{b.outerHTML='<button id=go>2</button>'}"
        )
        for plan in self.req["plans"]:
            plan["steps"][1:] = [dict(action="assert", selector="#go", textSha256=h.sha(b"2"),
                                     replacedFromSha256=h.sha(b"1"))]
        seal = self.preview()["seal"]
        result = self.preview(dict(self.req, confirm=seal))
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(result["next"], "REVIEW_GAMEPLAY_ART_RIGHTS")
        for view in h.audit(self.store, KEY, seal)["views"]:
            self.assertEqual((view["textReplacements"], view["transitions"]), (1, 0))
            self.assertTrue(view["steps"][1]["textReplaced"])
            self.assertNotIn("textTransitions", view)
            self.assertNotIn(h.sha(b"1"), json.dumps(view))
            self.assertFalse(view["accepted"])

    def test_failed_claim_retains_only_the_completed_prefix_and_stays_blocked(self):
        req = dict(self.req, plans=[exercise(1366, 768)])
        steps = req["plans"][0]["steps"]
        steps[1]["selector"] = "#absent"
        seal = self.preview(req)["seal"]
        record = self.preview(dict(req, confirm=seal))
        self.assertEqual(record["status"], "blocked")
        self.assertEqual(record["next"], "REWORK")
        view = record["views"][0]
        self.assertFalse(view["ok"] or view["accepted"] or record["accepted"])
        self.assertEqual(
            (view["code"], view["partial"], view["failedStep"], view["failedAction"],
             view["failedPhase"], view["actions"], view["frames"]),
            ("ASSERTION", True, 2, "assert", "CHECK", 1, 2),
        )
        self.assertNotIn("absent", json.dumps(view))
        self.assertEqual(h.audit(self.store, KEY, seal)["views"], [view])
        for extra in [dict(failedStep=0), dict(failedAction="click"), dict(code="PRIVACY")]:
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.evidence_length({**view, **extra}, req["plans"][0])
        folder = self.store / "helmet" / "runs" / seal
        self.assertFalse((folder / "view-0-02.png").exists())
        orphan = folder / "view-0-02.png"
        h.save(orphan, (folder / "view-0-01.png").read_bytes())
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.audit(self.store, KEY, seal)
        orphan.unlink()
        (folder / "view-0-01.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.audit(self.store, KEY, seal)

    def test_failure_belongs_to_the_planned_operation(self):
        cases = [
            (dict(action="wait", selector="#item"), "WAIT_TIMEOUT", "TARGET"),
            (dict(action="click", selector="#item"), "TARGET", "WAIT_TIMEOUT"),
            (dict(action="hover", selector="#item"), "AMBIGUOUS", "ASSERTION"),
            (dict(action="assert", selector="#item"), "ASSERTION", "TRANSITION"),
            (dict(action="assert", selector="#item", textSha256="f"*64),
             "TEXT_MISMATCH", "TEXT_UNCHANGED"),
            (dict(action="assert", selector="#item", transition=True),
             "TRANSITION", "TEXT_MISMATCH"),
        ]
        for step, good, bad in cases:
            plan = dict(steps=[dict(action="click", x=50, y=50), step])
            def failure(code, index=2):
                return dict(ok=False, partial=True, failedStep=index, code=code,
                            failedAction=plan["steps"][index - 1]["action"],
                            failedPhase="TRANSITION" if code == "TRANSITION" else "CHECK")
            self.assertEqual(h.evidence_length(failure(good), plan), 1)
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.evidence_length(failure(bad), plan)
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.evidence_length(failure("TARGET", 1), plan)

    def test_rehashed_summary_cannot_promote_an_observation(self):
        req = dict(self.req, plans=[dict(width=1366, height=768, steps=[
            dict(action="assert", selector="#go", textSha256=h.sha(b"1")),
            dict(action="click", selector="#go"),
            dict(action="assert", selector="#done", transition=True),
            dict(action="keydown", key="r"),
            dict(action="keyup", key="r"),
        ])])
        seal = self.preview(req)["seal"]
        result = self.preview(dict(req, confirm=seal))
        self.assertEqual(result["status"], "observed", result["views"])
        self.assertEqual(result["next"], "VERIFY_DESKTOP")
        folder = self.store / "helmet" / "runs" / seal
        original = (folder / "report.json").read_bytes()
        premature = json.loads(original)["views"][0]
        premature["steps"][0]["transition"] = True
        premature["transitions"] += 1
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(premature, req["plans"][0])
        lowered = json.loads(original)
        lowered.update(views=[dict(ok=False, code="TIMEOUT")], status="blocked", next="CHECK_HOST")
        (folder / "report.json").write_bytes(h.canonical(lowered))
        (folder / "receipt.sha256").write_bytes(h.sha(h.canonical(lowered)).encode())
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.audit(self.store, KEY, seal)
        cases = [
            ("", "next", "REVIEW_GAMEPLAY_ART_RIGHTS"), ("", "status", "blocked"),
            ("", "submitted", True), ("", "device", True), ("", "rightsVerified", True),
            ("", "scope", "baseline"), ("", "modelCalls", False), ("", "orders", True),
            ("", "files", 9), ("", "sourceModules", 8), ("", "localFiles", 9),
            ("", "unreviewedRights", 0), ("", "executed", False),
            ("view", "actions", 8), ("view", "assertions", 5), ("view", "transitions", True),
            ("view", "origin", "online"), ("view", "failedAction", "click"),
            (0, "changed", not result["views"][0]["steps"][0]["changed"]),
            (0, "textMatched", False), (1, "transition", True), (2, "transition", False),
            (3, "trusted", False), (4, "heldMs", 0), (4, "heldMs", True),
        ]
        for where, name, value in cases:
            with self.subTest(where=where, name=name, value=value):
                row = json.loads(original)
                view = row["views"][0]
                target = row if where == "" else view if where == "view" else view["steps"][where]
                target[name] = value
                encoded = h.canonical(row)
                self.assertNotEqual(encoded, original)
                (folder / "report.json").write_bytes(encoded)
                (folder / "receipt.sha256").write_bytes(h.sha(encoded).encode())
                with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                    h.audit(self.store, KEY, seal)

    def test_unknown_or_drift(self):
        preview = self.preview()
        confirm = dict(self.req, confirm=preview["seal"])
        self.patch = dict(PATCH, frame="2" * 64)
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.preview(confirm)
        self.patch = PATCH
        (self.original / "core.js").write_bytes(CORE + b"\n")
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.preview(confirm)
        self.assertNotIn(True, self.calls)
        self.assertFalse((self.store / "helmet" / "runs").exists())
        (self.original / "core.js").write_bytes(CORE)

        def denied(online):
            if online:
                raise ValueError("CLOUD_UNAVAILABLE")
            return self.snapshot(False)

        with self.assertRaisesRegex(ValueError, "CLOUD_UNAVAILABLE"):
            h.handoff(self.store, KEY, REL, confirm, denied, lambda: None)
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_baseline_failure_preserved(self):
        req = {"source": "demo", "relative": True, "plans": [exercise(1366, 768)]}

        def deny(*_):
            raise ValueError("sensitive info")

        def call(spec):
            return h.handoff(
                self.store,
                KEY,
                REL,
                spec,
                lambda _: {"patches": [], "binding": "b" * 64},
                lambda: None,
                deny,
            )

        run = call(dict(req, confirm=call(req)["seal"]))
        self.assertEqual(run["status"], "blocked")
        self.assertEqual(run["scope"], "baseline")
        self.assertEqual(run["next"], "REWORK")
        self.assertNotIn("sensitive", json.dumps(run))
        self.assertNotEqual(
            run["seal"], call(dict(req, previous=run["seal"], issues=["INPUT"]))["seal"]
        )

    def test_no_implicit_trust(self):
        for pair in [
            {"root": "/tmp"},
            {"source": "../x"},
            {"source": "a/b"},
            {"source": None},
            {"services": ["https://example.org"]},
            {"orders": ["a" * 64] * 2},
            {"hooks": {"x": "#y;evil"}},
            {"licenses": {"index.html": True}},
            {"issues": ["INPUT"]},
            {"plans": []},
            {"plans": self.req["plans"] * 2},
        ]:
            with self.assertRaises(ValueError):
                self.preview(dict(self.req, **pair))
        with self.assertRaisesRegex(ValueError, "LICENSE_SCOPE"):
            self.preview(dict(self.req, licenses={"extra.js": "a" * 64}))
        with self.assertRaises(ValueError):
            json.loads('{"source":"a","source":"b"}', object_pairs_hook=h.unique)
        h.save(self.original / "maoe-step-1.js", b"shadow")
        with self.assertRaisesRegex(ValueError, "COLLISION"):
            self.preview()

    def test_only_private_copies(self):
        copy = self.original / "second.js"
        other = self.store / "unrelated.js"
        h.save(other, CORE)
        for how in ("symlink", "hardlink", "readable", "fifo"):
            if how == "symlink":
                copy.symlink_to(other)
            elif how == "hardlink":
                os.link(other, copy)
            elif how == "readable":
                h.save(copy, CORE)
                copy.chmod(0o644)
            else:
                os.mkfifo(copy, 0o600)
            with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
                self.preview()
            copy.unlink()
        (self.original / "more").symlink_to(self.store)
        with self.assertRaisesRegex(ValueError, "FILE_TYPE|PRIVATE_FILE"):
            self.preview()

    def test_projected_data_and_authorized_local_resource(self):
        directory = self.store / "helmet" / "data"
        directory.mkdir(mode=0o700)
        raw = b'{"quiz":[1,2],"omit":"value outside projection"}'
        h.save(directory / "items.json", raw)
        url = b"https://static.example/lib.js"
        page = PAGE.replace(b"/core.js", url)
        (self.original / "index.html").write_bytes(page)
        mapping = {h.sha(url): {"path": "core.js", "sha256": h.sha(CORE)}}
        spec = dict(source="items", sha256=h.sha(raw), fields=["quiz"], images={})
        req = dict(self.req, mapping=mapping, data=spec, early=True)
        preview = self.preview(req)
        self.assertFalse(preview["executed"])
        self.assertEqual(preview["files"], 5)
        original = h.inputs(self.store, "demo")
        packed = h.combine(
            original,
            [PATCH],
            req,
            b"const originalCore=1",
            h.project_data(self.store, req, original),
        )
        result = h.archive.verify_package(h.archive.package(packed))
        self.assertNotIn(b"outside", result["maoe-data.js"])
        self.assertIn(b"quiz", result["maoe-data.js"])
        html = result["index.html"]
        self.assertNotIn(url, html)
        positions = [
            html.index(b"./" + s)
            for s in (b"maoe-data.js", b"maoe-core.js", b"core.js", b"maoe-step-1.js")
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual((self.original / "index.html").read_bytes(), page)
        with self.assertRaisesRegex(ValueError, "RESOURCE_HASH"):
            self.preview(dict(req, mapping={h.sha(url): {"path": "core.js", "sha256": "0" * 64}}))
        (directory / "items.json").write_bytes(raw + b" ")
        with self.assertRaisesRegex(ValueError, "DATA_CHANGED"):
            self.preview(dict(req, confirm=preview["seal"]))
        self.assertNotIn(True, self.calls)

    def test_bound_font_sheet_is_pinned_before_and_after_relocation(self):
        from helmet_fonts_test import synthetic

        url = b"https://assets.example/f.woff2"
        sheet = b"https://cdn.example/fonts.css"
        css = b'@font-face{font-family:Demo;src:url("' + url + b'") format("woff2")}'
        adapted = css.replace(url, b"./f.woff2")
        font = synthetic("woff2")
        page = PAGE.replace(
            b"<body>", b'<head><link rel="stylesheet" href="' + sheet + b'"></head><body>'
        )
        (self.original / "index.html").write_bytes(page)
        h.save(self.original / "fonts.css", css)
        h.save(self.original / "f.woff2", font)
        binding = {
            "sha256": h.sha(css),
            "mapping": {h.sha(url): {"path": "f.woff2", "sha256": h.sha(font)}},
        }
        mapping = {h.sha(sheet): {"path": "fonts.css", "sha256": h.sha(adapted)}}
        req = dict(self.req, mapping=mapping, fontSheets={"fonts.css": binding})
        self.assertFalse(self.preview(req)["executed"])
        files = h.combine(h.inputs(self.store, "demo"), [PATCH], req)
        package = h.archive.verify_package(h.archive.package(files))
        self.assertEqual(package["fonts.css"], adapted)
        self.assertIn(b"./fonts.css", package["index.html"])
        self.assertEqual(package["f.woff2"], font)
        self.assertEqual((self.original / "fonts.css").read_bytes(), css)
        with self.assertRaisesRegex(ValueError, "FONT_CHANGED"):
            self.preview(dict(req, fontSheets={"fonts.css": dict(binding, sha256="0" * 64)}))
        with self.assertRaisesRegex(ValueError, "FONT_UNBOUND"):
            self.preview(
                dict(req, mapping={h.sha(sheet): {"path": "fonts.css", "sha256": h.sha(css)}})
            )
        self.assertNotIn(True, self.calls)

    def test_full_and_incremental(self):
        entry = {
            "files": {
                "index.html": '<body><script src="game.js"></script></body>',
                "game.js": "const status=1",
            }
        }
        output = h.combine({}, [entry, PATCH], {})
        self.assertEqual(sorted(output), ["game.js", "index.html", "maoe-step-2.js"])
        for original, patches in [
            ({}, [PATCH]),
            ({}, [PATCH, entry]),
            ({"game.js": b"x"}, [entry]),
            ({"index.html": b"bad"}, [PATCH]),
        ]:
            with self.assertRaises(ValueError):
                h.combine(original, patches, {})

    def test_view_memory_released_before_next_observation(self):
        import weakref

        class Frames(list):
            pass

        refs = []

        def observe(files, plan):
            self.assertTrue(all(ref() is None for ref in refs))
            report, batch = h.browser.observe_desktop(files, plan, evidence=True)
            frames = Frames(batch)
            refs.append(weakref.ref(frames))
            return report, frames

        req = dict(self.req, confirm=self.preview()["seal"])
        result = h.handoff(self.store, KEY, REL, req, self.snapshot, lambda: None, observe)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(len(refs), 2)
        self.assertTrue(all(ref() is None for ref in refs))
        self.assertEqual(sum(r["frames"] for r in result["views"]), 10)
        self.assertTrue(h.audit(self.store, KEY, req["confirm"])["verified"])

    def test_guard_between_viewports(self):
        views = []

        def revoke(files, plan):
            views.append(plan["width"])
            (self.original / "core.js").write_bytes(CORE + b" ")
            raise ValueError("TIMEOUT")

        req = dict(self.req, confirm=self.preview()["seal"])
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            h.handoff(self.store, KEY, REL, req, self.snapshot, lambda: None, revoke)
        self.assertEqual(views, [1366])
        with self.assertRaises((ValueError, FileNotFoundError)):
            h.audit(self.store, KEY, req["confirm"])

    def test_teardown_failure_is_not_a_game_rework(self):
        def problem(*_):
            raise ValueError("CLOSE_TIMEOUT")

        req = dict(self.req, confirm=self.preview()["seal"])
        result = h.handoff(self.store, KEY, REL, req, self.snapshot, lambda: None, problem)
        self.assertEqual(result["next"], "CHECK_HOST")
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["accepted"])
        self.assertEqual(result["modelCalls"], 0)

    def test_original_module_closure(self):
        root = self.store / "helmet" / "modules"
        root.mkdir(mode=0o700)
        source = root / "core"
        source.mkdir(mode=0o700)
        h.save(source / "core.ts", b"export function step(n:number){return n+1}")
        spec = dict(source="core", entry="core.ts", aliases={})
        req = dict(self.req, modules=spec)
        h.validate(req)
        proof, body = h.compile_modules(self.store, req)
        self.assertEqual(list(proof), ["core.ts"])
        self.assertIn(b"MAOECore", body)
        files = h.combine(h.inputs(self.store, "demo"), [PATCH], req, body)
        zipdata = h.archive.package(files)
        self.assertEqual(h.archive.verify_package(zipdata), files)
        self.assertLess(
            files["index.html"].index(b"maoe-core.js"), files["index.html"].index(b"maoe-step-1.js")
        )
        (source / "core.ts").write_bytes(b"import fs from 'node:fs';export default fs")
        with self.assertRaises(ValueError):
            h.compile_modules(self.store, req)


if __name__ == "__main__":
    unittest.main()
