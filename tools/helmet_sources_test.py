"""Synthetic stores. Real handoff, archive and audit. No browser, models or network."""

import json
import sys
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_fonts as fonts  # noqa: E402
import helmet_sources as sources  # noqa: E402
import helmet_survey as survey  # noqa: E402
from helmet_fit_test import FIT, HTML, JS, plans  # noqa: E402
from helmet_fonts_test import DATA, item, sheet  # noqa: E402
from helmet_print_pixels_test import png  # noqa: E402
from helmet_survey_test import CORE, questionnaire  # noqa: E402

KEY = "synthetic"
RELEASE = "e" * 40
SNAPSHOT = dict(binding="b" * 64, patches=[])


@lru_cache(maxsize=2)
def _images(width, height):
    first, second = (png(width, height, flat=flat, level=1) for flat in (True, False))
    return [first, second, second]


def _observe(files, plan):
    view = dict(width=plan["width"], height=plan["height"])
    frames = _images(**view)
    hashes = list(map(h.sha, frames))
    result = dict(
        ok=True, accepted=False, origin="offline-https", viewport=view, actions=1,
        assertions=1, transitions=0, textTransitions=1, frames=3, sha256=hashes,
        steps=[dict(action="click", changed=True),
               dict(action="assert", changed=False, transition=False,
                    textMatched=True, textTransition=True)],
        subdirectory=True, mountSha256=h.browser.mount_digest(view, plan["steps"], hashes),
    )
    if "readability" in plan:
        rows = [dict(count=n, hidden=0, clipped=0, truncated=0, small=0, blocked=0)
                for _, n, _ in plan["readability"]]
        rows[0]["clipped"] = int(h.fit.FILE not in files)
        result["readability"] = rows
    return result, frames


class Sources(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.store = Path(d.name).resolve()
        self.root = h.lab.private(self.store / "helmet", True)
        self.runs = self.root / "runs"

    def _confirm(self, request):
        def run(req):
            return h.handoff(self.store, KEY, RELEASE, req, lambda _: SNAPSHOT,
                             lambda: None, observe=_observe)

        return run(dict(request, confirm=run(request)["seal"]))["seal"]

    def _grid(self):
        folder = h.lab.private(h.lab.private(self.root / "incoming", True) / "privategrid", True)
        css = sheet("url(https://font.example/plain.woff2)")
        font = "example.woff2"
        sheet_name = "private-text.css"
        note = b"Fictional attribution -- not proof of rights."
        mapping = {h.sha(b"https://font.example/plain.woff2"): item(font, DATA)}
        files = {
            "index.html": HTML.replace(
                b"</head>", b'<link rel="stylesheet" href="https://font.example/a.css"></head>'
            ),
            "a.js": JS, font: DATA, sheet_name: css, "notice.txt": note,
            "maoe-deck.js": b"/*local code, not a host*/",
        }
        for name, raw in files.items():
            h.save(folder / name, raw)
        localized = fonts.localize(css, files, mapping)
        req = dict(
            source="privategrid", plans=[dict(p, subdirectory=True) for p in plans()],
            licenses={font: h.sha(note), "notice.txt": h.sha(note), "a.js": "f"*64},
            fontSheets={sheet_name: dict(sha256=h.sha(css), mapping=mapping)},
            mapping={h.sha(b"https://font.example/a.css"): item(sheet_name, localized)},
        )
        self.control = self._confirm(req)
        return self._confirm(dict(req, previous=self.control, issues=["LAYOUT"], fit=FIT))

    def _survey(self):
        src = h.lab.private(h.lab.private(self.root / "modules", True) / "sample", True)
        data = h.lab.private(self.root / "data", True)
        raw = h.canonical(questionnaire())
        h.save(src / "demo.ts", CORE)
        h.save(data / "sample.json", raw)
        request = dict(
            survey=dict(title="合成选择", coreSha256=h.sha(CORE), init="init",
                        reduce="act", score="count", pair="reviewPair"),
            modules=dict(source="sample", entry="demo.ts", aliases={}),
            data=dict(source="sample", sha256=h.sha(raw),
                      fields=["questions", "results"], images={}),
            plans=[dict(width=p["width"], height=p["height"], steps=p["steps"], subdirectory=True)
                   for p in plans()],
        )
        # No compiler needed to test provenance. Verify the sealed source pin separately.
        compiled = ({"demo.ts": h.sha(CORE)}, b"/* synthetic compiled module */")
        with patch.object(h, "compile_modules", return_value=compiled):
            return self._confirm(request)

    def _read(self, seal):
        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns)
                    for p in self.store.rglob("*") if p.is_file()}

        before = snapshot()
        with patch.object(h, "inputs", side_effect=AssertionError), \
             patch.object(h, "compile_modules", side_effect=AssertionError), \
             patch.object(h, "combine", side_effect=AssertionError), \
             patch.object(survey, "assets", side_effect=AssertionError):
            result = sources.inventory(self.store, KEY, seal)
        self.assertEqual(before, snapshot())
        self.assertEqual(result["release"], RELEASE)
        self.assertEqual(result["status"], "checked")
        self.assertTrue(result["readOnly"] and result["verified"])
        for k in ("accepted", "submitted", "rightsVerified", "executed"):
            self.assertIs(result[k], False)
        blob = (self.runs / seal / "game.zip").read_bytes()
        self.assertEqual((result["sha256"], result["bytes"]), (h.sha(blob), len(blob)))
        members = h.archive.verify_package(blob)
        self.assertEqual(len(members), result["files"])
        output = json.dumps(result, ensure_ascii=False)
        for token in [*members, str(self.root), KEY, "privategrid", "demo.ts", "合成选择",
                      "Fictional", "font.example", "#clear", "追光的窗台"]:
            self.assertNotIn(token, output)
        self.assertEqual(sum(result["counts"].values()), len(members))
        for n, (name, row) in enumerate(zip(sorted(members), result["items"], strict=True), 1):
            self.assertEqual((row["index"], row["sha256"], row["bytes"]),
                             (n, h.sha(members[name]), len(members[name])))
        return result

    def test_grid_exact_pins_and_license_digest_matches_only(self):
        result = self._read(self._grid())
        self.assertEqual(result["counts"], dict(UNCHANGED=4, REWRITTEN=2, GENERATED=1,
                                                PROJECTED=0, UNRESOLVED=0))
        self.assertEqual((result["mapped"], result["unmapped"], result["packagedTextMatches"]),
                         (3, 4, 2))
        rows = result["items"]
        self.assertEqual([r["role"] for r in rows if r["kind"] == "GENERATED"], ["FIT_STYLE"])
        self.assertEqual([r["role"] for r in rows if r["type"] == "WOFF2"], ["MAPPED_RESOURCE"])
        self.assertEqual([r["licenseEvidence"] for r in rows if r["type"] == "JS"],
                         ["HASH_ONLY", "NONE"])
        self.assertEqual([r["role"] for r in rows if r["kind"] == "REWRITTEN"],
                         ["GRID_ENTRY", "FONT_SHEET"])
        for row in rows:
            if row["kind"] == "UNCHANGED":
                self.assertEqual(row["sourceSha256"], row["sha256"])

    def test_survey_retains_pins_without_regenerating_historical_template(self):
        result = self._read(self._survey())
        self.assertEqual(result["mapped"], 0)
        self.assertEqual(result["unmapped"], 4)
        rows = {item["role"]: item for item in result["items"]}
        self.assertEqual(rows["SURVEY_DATA"]["sourceSha256"], h.sha(h.canonical(questionnaire())))
        self.assertEqual(rows["SURVEY_CORE"]["sourceSha256"], h.sha(CORE))
        self.assertEqual(rows["SURVEY_CORE"]["kind"], "PROJECTED")
        for key in ("SURVEY_HOST", "SURVEY_SCRIPT"):
            self.assertIsNone(rows[key]["sourceSha256"])
            self.assertEqual(rows[key]["kind"], "GENERATED")

    def _reject(self, seal, key=KEY):
        with self.assertRaisesRegex(ValueError, "^SOURCE_RECORD$"):
            sources.inventory(self.store, key, seal)

    def test_other_projects_controls_wrong_paths_and_audit_failure(self):
        seal = self._grid()
        self._reject(seal, "another")
        self._reject(self.control)
        self._reject("../privategrid")
        self._reject("0"*64)
        with patch.object(h.fit, "sheet", return_value=b"changed algorithm"):
            self._reject(seal)

    def test_rejects_changed_font_mappings_and_false_generated_license_claims(self):
        seal = self._grid()
        info = json.loads((self.runs / seal / "manifest.json").read_bytes())
        req = info["request"]
        pin = next(iter(req["mapping"].values()))
        for mapping in (dict(mapping={"a"*64: dict(pin, sha256="b"*64)}),
                        dict(mapping={}),
                        dict(licenses={h.fit.FILE: "c"*64})):
            raw = h.canonical(dict(info, request=dict(req, **mapping)))
            fake = h.sha(raw)
            h.save(h.lab.private(self.runs / fake, True) / "manifest.json", raw)
            with patch.object(h, "audit") as audit:
                self._reject(fake)
                audit.assert_not_called()

    def test_blocked_result_never_becomes_inventory(self):
        seal = self._survey()
        result = h.audit(self.store, KEY, seal)
        with patch.object(h, "audit", return_value=dict(result, status="blocked")):
            self._reject(seal)

    def test_tampered_runs_and_noncanonical_receipts(self):
        seal = self._grid()
        for which, name in [(seal, "manifest.json"), (seal, "game.zip"), (seal, "report.json"),
                            (seal, "receipt.sha256"), (seal, "view-1-01.png"),
                            (self.control, "view-0-01.png")]:
            path = self.runs / which / name
            raw = path.read_bytes()
            with self.subTest(name=name):
                path.write_bytes(raw+b" ")
                self._reject(seal)
                path.write_bytes(raw)
        self._read(seal)

    def test_scope_and_pins_rejected_before_audit(self):
        seal = self._survey()
        info = json.loads((self.runs / seal / "manifest.json").read_bytes())
        req = info["request"]
        with patch.object(h, "audit") as audit:
            for change in (dict(schema=True), dict(patches=["a"*64]),
                           dict(request=dict(req, orders=["a"*64])),
                           dict(modules={"demo.ts": "0"*64}), dict(files={}),
                           dict(request=dict(req, licenses={"index.html": "0"*64}))):
                raw = h.canonical(dict(info, **change))
                fake = h.sha(raw)
                h.save(h.lab.private(self.runs / fake, True) / "manifest.json", raw)
                self._reject(fake)
            audit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
