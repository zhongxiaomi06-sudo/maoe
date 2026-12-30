"""Synthetic offline entry, lazy script and sealed evidence under a two-level prefix."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet_test import KEY, REL  # noqa: E402

PAGE = b"""<!doctype html><html><body><button id="go">Start</button>
<script src="./entry.js"></script></body></html>"""
ENTRY = b"""
document.querySelector('#go').onclick = event=>{
    if(!event.isTrusted)return;
    const child=document.createElement('script');
    child.src='./'+'step.js';
    document.head.append(child);
};
"""
STEP = b"""
const base=new URL('.',location.href);
if(document.currentScript.src===new URL('step.js',base).href){
    const depth=base.pathname==='/'?0:base.pathname==='/desktop/package/'?2:-1;
    document.querySelector('#go').textContent=String(depth);
}
"""


def plan(width=1366, height=768, nested=True):
    steps = [
        dict(action="click", selector="#go"),
        dict(action="assert", selector="#go", textTransition=True,
             textSha256=h.sha(b"2" if nested else b"0")),
    ]
    item = dict(width=width, height=height, steps=steps)
    if nested:
        item["subdirectory"] = True
    return item


class Subdirectory(unittest.TestCase):
    def observe(self, plans, entry=ENTRY):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        root = self.store / "helmet" / "incoming" / "demo"
        for directory in (root.parent.parent, root.parent, root):
            directory.mkdir(mode=0o700)
        for name, data in (("index.html", PAGE), ("entry.js", entry), ("step.js", STEP)):
            h.save(root / name, data)

        def run(**extra):
            req = dict(source="demo", plans=plans, **extra)
            return h.handoff(
                self.store, KEY, REL, req,
                lambda _: dict(binding="c" * 64, patches=[]), lambda: None
            )

        self.seal = run()["seal"]
        self.folder = self.store / "helmet" / "runs" / self.seal
        report = run(confirm=self.seal)
        audit = h.audit(self.store, KEY, self.seal)
        self.assertTrue(audit["verified"])
        self.assertEqual(audit["views"], report["views"])
        return report

    def test_nested_entry_and_dynamic_script_are_bound_to_both_views(self):
        result = self.observe([plan(), plan(1920, 1080)])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(len(result["views"]), 2)
        original = (self.folder / "report.json").read_bytes()
        for index, view in enumerate(result["views"]):
            self.assertIs(view["subdirectory"], True)
            self.assertEqual(view["origin"], "offline-https")
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.check_view(dict(view, mountSha256="0"*64), [plan(), plan(1920, 1080)][index])
            self.assertEqual((view["actions"], view["textTransitions"], view["frames"]), (1, 1, 3))
            for marker in (None, False, 1):
                report = json.loads(original)
                row = report["views"][index]
                if marker is None:
                    del row["subdirectory"]
                else:
                    row["subdirectory"] = marker
                raw = h.canonical(report)
                (self.folder / "report.json").write_bytes(raw)
                (self.folder / "receipt.sha256").write_bytes(h.sha(raw).encode())
                with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                    h.audit(self.store, KEY, self.seal)

    def test_default_stays_at_root_and_cannot_claim_nested_evidence(self):
        original = plan(nested=False)
        result = self.observe([original])
        self.assertEqual(result["status"], "observed")
        view = result["views"][0]
        self.assertNotIn("subdirectory", view)
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(dict(view, subdirectory=True), original)
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(dict(view, subdirectory=True), plan())
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(dict(ok=False, code="SUBDIRECTORY_ESCAPE"), original)

    def test_subdirectory_keeps_only_completed_steps_on_an_assertion_failure(self):
        nested = plan()
        nested["steps"][1]["textSha256"] = h.sha(b"0")
        root = plan(nested=False)
        self.assertEqual(root, {k: v for k, v in nested.items() if k != "subdirectory"})
        self.assertNotEqual(
            h.observation_key(KEY, REL, "a"*64, [nested]),
            h.observation_key(KEY, REL, "a"*64, [root]),
        )
        result = self.observe([nested])
        self.assertEqual(result["status"], "blocked")
        view = result["views"][0]
        self.assertIs(view["subdirectory"], True)
        self.assertIs(view["partial"], True)
        self.assertEqual((view["actions"], view["frames"], view["failedStep"]), (1, 2, 2))
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(view, root)

    def test_dynamic_root_escape_after_initial_frame_discards_all_evidence(self):
        result = self.observe([plan()], ENTRY.replace(b"'./'+", b"'/'+"))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["views"], [dict(ok=False, code="SUBDIRECTORY_ESCAPE")])
        self.assertFalse(list(self.folder.glob("view-*.png")))

    def test_parent_path_cannot_fall_back_to_packaged_script(self):
        result = self.observe([plan()], ENTRY.replace(b"'./'+", b"'../'+"))
        self.assertEqual(result["views"], [dict(ok=False, code="SUBDIRECTORY_ESCAPE")])
        self.assertFalse(list(self.folder.glob("view-*.png")))

    def test_classify_actual_browser_denials_without_retaining_private_content(self):
        for js, expected in (
            (b"history.replaceState({private:1},'',location.pathname);", "POLICY_HISTORY"),
            (b"try {window.open('./hidden');} catch {}", "POLICY_GUARD"),
        ):
            with self.subTest(code=expected):
                result = self.observe([plan()], js)
                self.assertEqual(result["views"], [dict(ok=False, code=expected)])
                self.assertFalse(list(self.folder.glob("view-*.png")))
                with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                    h.check_view(dict(ok=False, code=expected), plan(nested=False))
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(dict(ok=False, code="POLICY_PAGE_TEXT"), plan())

    def test_package_and_browser_independently_block_unavailable_resources(self):
        for js, blocked, expected in (
            (b"fetch('./never-send').catch(()=>{});", "MISSING_ASSET", "POLICY_RESOURCE"),
            (b"fetch('https://blocked.invalid/hidden').catch(()=>{});",
             "EXTERNAL", "POLICY_CSP_CONNECT"),
        ):
            with self.subTest(code=expected):
                files = {"index.html": PAGE, "entry.js": js}
                with self.assertRaisesRegex(ValueError, "^" + blocked + "$"):
                    h.archive.package(files)
                with self.assertRaisesRegex(ValueError, "^" + expected + "$"):
                    h.browser.observe_desktop(files, plan(), evidence=True)

    def test_explicit_opt_in_must_be_boolean_and_consistent(self):
        for invalid in (False, None, 1, "true", [], {}):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                h.validate(dict(source="demo", plans=[dict(plan(), subdirectory=invalid)]))
        for first in (False, True):
            with self.assertRaises(ValueError):
                pair = [plan(nested=first), plan(1920, 1080, not first)]
                h.validate(dict(source="demo", plans=pair))


if __name__ == "__main__":
    unittest.main()
