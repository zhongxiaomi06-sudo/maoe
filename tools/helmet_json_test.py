"""Pinned local JSON modules. Fixtures are disposable, with no provider or business inputs."""
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_data as data  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
DEMO = ".draft/archive/example/mock.html"
REFERENCE = "media/point.png"
TARGET = "tiles/dot.png"
SOURCE = "levels/table.json"
TABLE = dict(
    demo=DEMO, sample=0.1234567890123456, notes="one\ttwo\r\nthree",
    rows=[dict(title="TEST LEVEL / 8", image=REFERENCE)],
)
RAW = json.dumps(TABLE).encode()
PIN = {
    "sha256": h.sha(RAW),
    "omitDemo": h.sha(b"demo\0" + DEMO.encode()),
    "images": {h.sha(REFERENCE.encode()): dict(path=TARGET, sha256=h.sha(PNG))},
}


class JsonBinding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.src = self.base / "helmet" / "modules" / "sample"
        self.entry = self.base / "helmet" / "incoming" / "page"
        for folder in (
            self.base / "helmet", self.src.parent, self.src, self.src / "levels",
            self.entry.parent, self.entry, self.entry / "tiles",
        ):
            folder.mkdir(mode=0o700)
        self.script = b'import x from "./levels/table.json";export const view=x.rows[0]'
        h.save(self.src / "main.ts", self.script)
        h.save(self.src / SOURCE, RAW)
        h.save(self.entry / TARGET, PNG)
        self.spec = dict(source="sample", entry="main.ts", aliases={}, json={SOURCE: PIN})
        self.req = dict(
            source="page", modules=self.spec, early=True,
            plans=[dict(width=1366, height=768, steps=[])],
        )

    def test_all_fields_checked_and_only_one_exact_metadata_field_omitted(self):
        value = json.loads(data.module(RAW, PIN, {TARGET: PNG}))
        self.assertEqual(value, dict(
            sample=TABLE["sample"], notes=TABLE["notes"],
            rows=[dict(title="TEST LEVEL / 8", image="./" + TARGET)]
        ))
        for name in ("demo", "sample", "rows"):
            with self.assertRaises(ValueError):
                data.project(RAW, [name], {}, {})
        for attempt in (dict(PIN, omitDemo="b" * 64), dict(PIN, omitDemo=h.sha(DEMO.encode()))):
            with self.assertRaisesRegex(ValueError, "DATA_OMISSION"):
                data.module(RAW, attempt, {TARGET: PNG})
        with self.assertRaisesRegex(ValueError, "DATA_REFERENCE"):
            data.module(RAW, {k: v for k, v in PIN.items() if k != "omitDemo"}, {TARGET: PNG})

    def test_only_pinned_raster_in_incoming(self):
        for files, code in (
            ({}, "DATA_MAP"), ({TARGET: b"fake"}, "DATA_IMAGE"), ({TARGET: PNG+b"x"}, "DATA_HASH")
        ):
            with self.assertRaisesRegex(ValueError, code):
                data.module(RAW, PIN, files)
        with self.assertRaisesRegex(ValueError, "DATA_UNBOUND"):
            data.module(RAW, dict(PIN, images={}), {TARGET: PNG})
        extra = {**PIN["images"], h.sha(b"unseen"): dict(path=TARGET, sha256=h.sha(PNG))}
        with self.assertRaisesRegex(ValueError, "DATA_UNUSED"):
            data.module(RAW, dict(PIN, images=extra), {TARGET: PNG})

    def test_cannot_omit_paths_at_other_levels_or_change_field_type(self):
        for val in ("../a.html", "https://a.invalid/x.html", "/x/a.html", "x/a.html?b",
                    "a/b.png", "a.html", "<script>", "b/data.json", "a//b.html"):
            raw = json.dumps(dict(other=0, demo=val)).encode()
            pin = dict(sha256=h.sha(raw), omitDemo=h.sha(b"demo\0" + val.encode()))
            with self.assertRaisesRegex(ValueError, "DATA_OMISSION"):
                data.module(raw, pin, {})
        for v in (dict(child=dict(demo=DEMO)), dict(demo=[DEMO]), dict(demo=DEMO)):
            raw = json.dumps(v).encode()
            with self.assertRaises(ValueError):
                data.module(raw, dict(sha256=h.sha(raw), omitDemo=PIN["omitDemo"]), {})

    def test_no_private_numbers_markup_or_local_paths(self):
        for value in (
            13800000000, 123456789012345, 13800000000.25, "1234567890123456",
            "0.1234567890123456", "https://example.org/x.png", "//other.example",
            "TEST NAME / 0?x", "../x.png", "javascript:1", "<script>", "url(a)",
            dict(child=dict(credential="a")), dict(__proto__={}), dict(onerror="x"),
        ):
            raw = json.dumps(dict(a=[value])).encode()
            with self.subTest(value=value), self.assertRaises(ValueError):
                data.module(raw, dict(sha256=h.sha(raw)), {})
        for raw in (b'{"X":0,"x":1}', b'{"a":1e800}', b"[1]", b"null", b"{}", b'{"a":1,"a":1}'):
            with self.assertRaises(ValueError):
                data.module(raw, dict(sha256=h.sha(raw)), {})

    def test_precompiler_pins_drift_and_nonregular_files(self):
        with patch.object(h.subprocess, "run", side_effect=AssertionError("compiler reached")):
            for pins in (
                {}, {"package.json": PIN}, {"settings.json": PIN}, {"../x.json": PIN},
                {"z.ts": PIN}, {SOURCE: dict(PIN, extra=True)}, {"config/file.json": PIN},
                {"ｐackage.json": PIN}, {"ｓession.json": PIN}, {"ｃonfig.json": PIN},
            ):
                with self.assertRaises(ValueError):
                    h.validate(dict(self.req, modules=dict(self.spec, json=pins)))
            for pins, code in (
                ({}, "MODULE_INPUT"), ({SOURCE: dict(PIN, sha256="e"*64)}, "DATA_CHANGED"),
                ({SOURCE: PIN, "absent.json": PIN}, "JSON_MISSING"),
            ):
                spec = dict(self.spec, json=pins) if pins else {
                    k: v for k, v in self.spec.items() if k != "json"
                }
                with self.assertRaisesRegex(ValueError, code):
                    h.compile_modules(self.base, dict(self.req, modules=spec))
            (self.src / SOURCE).unlink()
            (self.src / SOURCE).symlink_to(self.entry / TARGET)
            with self.assertRaisesRegex(ValueError, "PRIVATE_FILE"):
                h.compile_modules(self.base, self.req)

    def test_content_directory_is_opt_in_pin_scoped_and_source_bound(self):
        key = "public/config/levels/table.json"
        pin = dict(PIN, kind="content", constant=dict(owner="main.ts", name="DATA"))
        for bad in (
            {key: PIN}, {key: dict(pin, kind=True)}, {SOURCE: pin},
            {"Config/levels/a.json": pin}, {"config/config/levels/a.json": pin},
            {"config/settings.json": pin}, {"config/other.config.json": pin},
            {"config/.secret.json": pin}, {"config/local/service.json": pin},
            {"config/level-credentials.json": pin}, {"release/config/private/a.json": pin},
            {"config/production.json": pin}, {"config/ENV.json": pin},
            {"config/account/area.json": pin}, {"config/a/../item.json": pin},
        ):
            with self.assertRaisesRegex(ValueError, "JSON_PINS"):
                h.validate_json_pins(bad)
        for folder in ("public", "public/config", "public/config/levels"):
            (self.src / folder).mkdir(mode=0o700)
        (self.src / SOURCE).rename(self.src / key)
        program = self.script.replace(SOURCE.encode(), key.encode()) + b";export const DATA=x"
        (self.src / "main.ts").write_bytes(program)
        req = dict(self.req, modules=dict(self.spec, json={key: pin}))
        h.validate(req)
        proof, body = h.compile_modules(self.base, req)
        self.assertEqual(proof, {key: h.sha(RAW), "main.ts": h.sha(program)})
        self.assertIn(TARGET.encode(), body)
        self.assertNotIn(DEMO.encode(), body)
        for rule in (dict(owner="unknown.ts", name="DATA"), dict(owner="main.ts", name="default")):
            altered = {key: dict(pin, constant=rule)}
            with self.assertRaisesRegex(ValueError, "JSON_BINDING"):
                h.compile_modules(self.base, dict(self.req, modules=dict(self.spec, json=altered)))
        with self.assertRaisesRegex(ValueError, "JSON_IMPORT"):
            plain = {key: dict(PIN, kind="content")}
            h.compile_modules(self.base, dict(self.req, modules=dict(self.spec, json=plain)))
        h.save(self.src / "public/config/levels/other.json", b"{}")
        with self.assertRaisesRegex(ValueError, "MODULE_INPUT"):
            h.compile_modules(self.base, req)

    def test_content_declaration_never_admits_service_settings_or_private_data(self):
        for key in ("baseURL", "end_point", "port", "tenant", "clientId", "app-id", "accessKey",
                    "token", "phone", "cookie", "server", "host", "database", "api-key"):
            raw = json.dumps({"nested": [{key: 1}]}).encode()
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "DATA_PRIVATE"):
                data.module(raw, dict(sha256=h.sha(raw), kind="content"), {})

    def test_verified_bundle_uses_projected_json_and_original_file_hashes(self):
        h.validate(self.req)
        proof, body = h.compile_modules(self.base, self.req)
        self.assertEqual(proof, {SOURCE: h.sha(RAW), "main.ts": h.sha(self.script)})
        self.assertIn(TARGET.encode(), body)
        self.assertNotIn(REFERENCE.encode(), body)
        self.assertNotIn(DEMO.encode(), body)
        self.assertEqual((self.src / SOURCE).read_bytes(), RAW)

    def test_browser_receives_bound_data_and_image_without_raw_json(self):
        h.save(self.entry / "index.html",
               b'<body><button>Init</button><img><script src="./play.js"></script></body>')
        h.save(self.entry / "play.js", (
            b'const x=globalThis.MAOECore.view,b=document.querySelector("button"),'
            b'i=document.querySelector("img");i.src=x.image;'
            b'b.onclick=()=>b.textContent=x.title+" "+i.naturalWidth;'
        ))
        self.req["plans"][0]["steps"] = [
            dict(action="click", selector="button"),
            dict(action="assert", selector="button", textSha256=h.sha(b"TEST LEVEL / 8 1"),
                 textTransition=True),
        ]

        def run(**extra):
            return h.handoff(
                self.base, "fixture", "f"*40, dict(self.req, **extra),
                lambda _: dict(binding="d"*64, patches=[]), lambda: None,
            )

        preview = run()
        self.assertEqual(preview["sourceModules"], 2)
        self.assertEqual(preview["files"], 4)
        result = run(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", result["views"])
        self.assertFalse(result["accepted"])
        audit = h.audit(self.base, "fixture", preview["seal"])
        self.assertEqual(audit["sha256"], preview["sha256"])
        (self.src / SOURCE).write_bytes(RAW + b"\n")
        with self.assertRaisesRegex(ValueError, "DATA_CHANGED"):
            run(confirm=preview["seal"])


if __name__ == "__main__":
    unittest.main()
