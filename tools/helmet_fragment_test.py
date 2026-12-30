"""Private, exact second-stage fragment binding in the offline desktop harness."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_bootstrap_test as boot  # noqa: E402
import helmet_subdirectory_test as nested  # noqa: E402

FRAGMENT = "#/sample/first/panel"
OTHER = FRAGMENT + "s"
SECOND = f"history.replaceState({{idx:1}},'', '{FRAGMENT}');".encode()
ENTRY = boot.ENTRY + SECOND + f"""
if(location.href!==initial+'{FRAGMENT}' || history.state?.idx!==1 ||
   history.length!==count || document.readyState!=='loading')throw Error('BOOT');
""".encode()


def plans(fragment=FRAGMENT):
    return [dict(item, bootstrapFragment=fragment) for item in boot.plans()]


class Fragment(unittest.TestCase):
    observe = nested.Subdirectory.observe

    def test_exact_grammar_and_consistent_private_source_plans(self):
        for valid in ("#/a/b/c", "#/" + "/".join(["z" * 32] * 3), FRAGMENT):
            h.validate(dict(source="demo", plans=plans(valid)))
        for invalid in (
            None, True, 1, [], {}, "", "#/one/two", "#/a/b/c/d", "a/b/c", "#/a//c",
            "#/A/b/c", "#/a/b/3", "#/a/b/a-b", "#/a/b/%63", "#/a/b/é", "#/a/b/..",
            "#/a/b/" + "x" * 33, FRAGMENT + "/", FRAGMENT + "?x", FRAGMENT + "\n",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                h.validate(dict(source="demo", plans=plans(invalid)))
        for field in ("subdirectory", "bootstrapReplace", "bootstrapFragment"):
            for index in (0, 1):
                pair = plans()
                del pair[index][field]
                with self.subTest(field=field, index=index), self.assertRaises(ValueError):
                    h.validate(dict(source="demo", plans=pair))
        with self.assertRaises(ValueError):
            h.validate(dict(source="demo", plans=[plans()[0], plans(OTHER)[1]]))
        with self.assertRaises(ValueError):
            h.validate(dict(source="demo", plans=[dict(p, bootstrapFragment=FRAGMENT) for p in (
                nested.plan(), nested.plan(1920, 1080)
            )]))
        with self.assertRaises(ValueError):
            h.validate(dict(source="demo", plans=plans(), orders=["d" * 64]))

    def test_both_views_bind_the_exact_fragment_without_reporting_it(self):
        pair = plans()
        result = self.observe(pair, ENTRY)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertFalse(result["accepted"])
        original = (self.folder / "report.json").read_bytes()
        for private in (FRAGMENT, "desktop/package/", "maoe.invalid"):
            self.assertNotIn(private.encode(), original)
            self.assertNotIn(private, str(result))
        for index, (view, plan) in enumerate(zip(result["views"], pair, strict=True)):
            for key in ("bootstrapReplace", "bootstrapFragment", "subdirectory"):
                self.assertIs(view[key], True)
            self.assertEqual((view["actions"], view["textTransitions"], view["frames"]), (1, 1, 3))
            self.assertTrue(view["steps"][1]["textMatched"])
            prior = h.browser.mount_digest(
                view["viewport"], plan["steps"], view["sha256"], bootstrap=True
            )
            alternate = h.browser.mount_digest(
                view["viewport"], plan["steps"], view["sha256"], bootstrap=True, fragment=OTHER
            )
            self.assertNotEqual(view["mountSha256"], prior)
            self.assertNotEqual(view["mountSha256"], alternate)
            for other in (plans(OTHER)[index], boot.plans()[index]):
                with self.assertRaises(ValueError):
                    h.check_view(view, other)
            for change in (None, dict(bootstrapFragment=FRAGMENT), dict(bootstrapFragment=1),
                           dict(bootstrapReplace=False), dict(mountSha256=prior),
                           dict(mountSha256=alternate)):
                report = json.loads(original)
                row = report["views"][index]
                if change is None:
                    del row["bootstrapFragment"]
                else:
                    row.update(change)
                raw = h.canonical(report)
                (self.folder / "report.json").write_bytes(raw)
                (self.folder / "receipt.sha256").write_bytes(h.sha(raw).encode())
                with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                    h.audit(self.store, nested.KEY, self.seal)

    def test_second_replace_is_required_and_no_denial_keeps_a_frame_prefix(self):
        def attempt(script):
            files = {"index.html": nested.PAGE, "entry.js": script + nested.ENTRY,
                     "step.js": nested.STEP, "other.html": b"<!doctype html><title>Other</title>"}
            h.browser.observe_desktop(files, plans()[0], evidence=True, bootstrap_replace=True)

        first = boot.REPLACE
        both = first + SECOND
        with self.assertRaisesRegex(ValueError, "^BOOTSTRAP_MISSING$"):
            attempt(first)
        for name, script in (
            ("fragment first", SECOND),
            ("page cancels second event",
             first + b"navigation.addEventListener('navigate',e=>e.preventDefault());" + SECOND),
            ("third write", both + SECOND),
            ("hash assignment", first + f"location.hash='{FRAGMENT}';".encode()),
            ("near match", first + SECOND.replace(FRAGMENT.encode(), OTHER.encode())),
            ("other path", first + SECOND.replace(b"#/", b"./other.html#/")),
            ("other query", first + SECOND.replace(b"#/", b"?x=1#/")),
            ("push", first + SECOND.replace(b"replaceState", b"pushState")),
            ("late", first + b"addEventListener('load',()=>{" + SECOND + b"});"),
            ("trusted click", both + b"addEventListener('click',e=>{if(e.isTrusted)" +
             SECOND + b"});"),
        ):
            with self.subTest(case=name), self.assertRaisesRegex(ValueError, "^POLICY"):
                attempt(script)


if __name__ == "__main__":
    unittest.main()
