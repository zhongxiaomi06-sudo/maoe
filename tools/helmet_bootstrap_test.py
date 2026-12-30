"""One explicit, same-entry pre-load history replacement in an offline synthetic page."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_subdirectory_test as nested  # noqa: E402

REPLACE = b"history.replaceState({idx:0},'');"
ENTRY = b"""
const initial=location.href, count=history.length;
history.replaceState({idx:0},'');
if(document.readyState!=='loading'||history.state?.idx!==0||
   location.href!==initial||history.length!==count)throw Error('BOOT');
""" + nested.ENTRY


def plans():
    return [dict(p, bootstrapReplace=True) for p in (nested.plan(), nested.plan(1920, 1080))]


class Bootstrap(unittest.TestCase):
    observe = nested.Subdirectory.observe

    def test_mismatched_guard_or_entry_is_never_adapted(self):
        from engineering_ui import GUARD
        from helmet_bootstrap import guard

        entry = "https://maoe.invalid/desktop/package/index.html"
        for script, destination in (
            (GUARD + " ", entry), (GUARD + GUARD, entry), ("", entry),
            (GUARD, entry + "#changed"), (GUARD, entry + "?q=1"),
        ):
            with self.assertRaisesRegex(ValueError, "^RUNNER$"):
                guard(script, destination)

    def test_bootstrap_does_not_mask_blocked_requests_afterwards(self):
        files = {"index.html": nested.PAGE,
                 "entry.js": REPLACE + b"fetch('https://blocked.invalid/').catch(()=>{});"}
        with self.assertRaisesRegex(ValueError, "^POLICY_CSP_CONNECT$"):
            h.browser.observe_desktop(files, plans()[0], evidence=True, bootstrap_replace=True)

    def test_explicit_consistent_local_only_plan(self):
        req = dict(source="demo", plans=plans())
        h.validate(req)
        h.validate(dict(req, relative=True, licenses={"step.js": h.sha(nested.STEP)},
                        confirm="a" * 64))
        for bad in (False, 1, "true", None, {}, []):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                h.validate(dict(req, plans=[dict(p, bootstrapReplace=bad) for p in plans()]))
        for field in ("subdirectory", "bootstrapReplace"):
            for i in range(2):
                pair = plans()
                del pair[i][field]
                with self.subTest(field=field, index=i), self.assertRaises(ValueError):
                    h.validate(dict(req, plans=pair))
        with self.assertRaises(ValueError):
            h.validate(dict(req, plans=[dict(p, bootstrapReplace=True) for p in (
                nested.plan(nested=False), nested.plan(1920, 1080, nested=False)
            )]))
        for extra in (
            dict(orders=["e" * 64]), dict(hooks={"go": "#go"}),
            dict(modules=dict(source="demo", entry="core.ts", aliases={})),
            dict(previous="b" * 64, issues=["START"]),
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                h.validate(dict(req, **extra))

    def test_native_replace_then_trusted_click_and_dual_mount_audit(self):
        pair = plans()
        result = self.observe(pair, ENTRY)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertFalse(result["accepted"])
        original = (self.folder / "report.json").read_bytes()
        for index, (view, plan) in enumerate(zip(result["views"], pair, strict=True)):
            self.assertIs(view["bootstrapReplace"], True)
            self.assertIs(view["subdirectory"], True)
            self.assertEqual(view["origin"], "offline-https")
            self.assertEqual((view["actions"], view["textTransitions"], view["frames"]), (1, 1, 3))
            self.assertTrue(view["steps"][1]["textMatched"])
            prior = h.browser.mount_digest(view["viewport"], plan["steps"], view["sha256"])
            self.assertNotEqual(view["mountSha256"], prior)
            with self.assertRaises(ValueError):
                h.check_view(view, {k: v for k, v in plan.items() if k != "bootstrapReplace"})
            for change in (None, dict(bootstrapReplace=False), dict(bootstrapReplace=1),
                           dict(mountSha256=prior), dict(subdirectory=False)):
                report = json.loads(original)
                row = report["views"][index]
                if change is None:
                    del row["bootstrapReplace"]
                else:
                    row.update(change)
                raw = h.canonical(report)
                (self.folder / "report.json").write_bytes(raw)
                (self.folder / "receipt.sha256").write_bytes(h.sha(raw).encode())
                with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                    h.audit(self.store, nested.KEY, self.seal)

    def test_missing_startup_and_unchanged_default_denial(self):
        files = {"index.html": nested.PAGE, "entry.js": nested.ENTRY, "step.js": nested.STEP}
        for plan, enabled in ((nested.plan(), True), (plans()[0], False)):
            with self.assertRaisesRegex(ValueError, "^INPUT$"):
                h.browser.observe_desktop(files, plan, evidence=True, bootstrap_replace=enabled)
        with self.assertRaises(ValueError):
            h.check_view(dict(ok=False, code="BOOTSTRAP_MISSING"), nested.plan())
        with self.assertRaisesRegex(ValueError, "^BOOTSTRAP_MISSING$"):
            h.browser.observe_desktop(files, plans()[0], evidence=True, bootstrap_replace=True)
        files["entry.js"] = REPLACE + nested.ENTRY
        with self.assertRaisesRegex(ValueError, "^POLICY_HISTORY$"):
            h.browser.observe_desktop(files, nested.plan(), evidence=True)

    def test_history_denial_codes_are_bound_to_the_bootstrap_plan(self):
        boot = plans()[0]
        for kind in ("PUSH", "REPLACE"):
            for phase in ("EARLY", "LATE", "NEXT", "INPUT", "PRIOR"):
                for address in ("SAME", "HASH", "OTHER"):
                    code = f"POLICY_{kind}_{phase}_{address}"
                    view = dict(ok=False, code=code)
                    with self.subTest(code=code):
                        h.check_view(view, boot)
                        for plain in (nested.plan(), nested.plan(nested=False)):
                            with self.assertRaises(ValueError):
                                h.check_view(view, plain)
        for invalid in (
            "POLICY_WRITE_EARLY_SAME", "POLICY_REPLACE_START_SAME", "POLICY_PUSH_LATE_PATH",
            "POLICY_PUSH_NEXT", "POLICY_REPLACE_INPUT_OTHER_EXTRA", "POLICY_REPLACE__SAME",
        ):
            with self.subTest(code=invalid), self.assertRaises(ValueError):
                h.check_view(dict(ok=False, code=invalid), boot)

    def test_native_history_denials_never_return_even_partial_frames(self):
        # A click is both later than load and after a successful replace. INPUT wins.
        clicked = REPLACE + b"addEventListener('click',e=>{if(e.isTrusted)" + REPLACE + b"});"
        late = b"addEventListener('load',()=>{" + REPLACE + b"},{once:true});"
        for code, operation in (
            ("POLICY_REPLACE_NEXT_SAME", REPLACE + REPLACE),
            ("POLICY_REPLACE_INPUT_SAME", clicked),
            ("POLICY_REPLACE_LATE_SAME", late),
            ("POLICY_PUSH_EARLY_SAME", b"history.pushState({idx:0},'');"),
            ("POLICY_REPLACE_PRIOR_HASH", b"location.hash='part';" + REPLACE),
            ("POLICY_REPLACE_EARLY_OTHER", b"history.replaceState({idx:0},'', './other.html');"),
            ("POLICY_REPLACE_EARLY_OTHER", b"history.replaceState({idx:0},'', '?changed=1');"),
        ):
            files = {"index.html": nested.PAGE, "entry.js": operation + nested.ENTRY,
                     "step.js": nested.STEP, "other.html": b"<!doctype html><title>Other</title>"}
            with self.subTest(operation=operation), self.assertRaisesRegex(ValueError, f"^{code}$"):
                h.browser.observe_desktop(files, plans()[0], evidence=True, bootstrap_replace=True)

    def test_actual_document_navigation_remains_a_separate_denial(self):
        files = {
            "index.html": nested.PAGE, "entry.js": REPLACE + b"location.assign('./other.html');",
            "other.html": b"<!doctype html><title>Other</title>",
        }
        with self.assertRaises(ValueError) as caught:
            h.browser.observe_desktop(files, plans()[0], evidence=True, bootstrap_replace=True)
        self.assertIn(str(caught.exception), {"POLICY_ENTRY", "POLICY_NAVIGATION"})


if __name__ == "__main__":
    unittest.main()
