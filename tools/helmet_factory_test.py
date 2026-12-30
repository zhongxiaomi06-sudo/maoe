"""No third-party bytes and no SDK execution. All examples are synthetic."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402


class Factory(unittest.TestCase):
    def setUp(self):
        self.orig = {
            "index.html": b'<body><script src="game.js"></script></body>',
            "game.js": b"void globalThis.MAOEFactory;",
            "maoe-factory.js": (
                b"'use strict';Object.defineProperty(exports,'__esModule',{value:true});"
                b"const globalThis={};function create(){return globalThis}"
                b"exports.createViewer=create;exports.default=create;"
            ),
            "LICENSE.txt": b"Copyright Sample. Synthetic license text for the factory unit test.",
        }
        self.spec = dict(
            package="@sample/renderer",
            version="0.1.1",
            export="createViewer",
            sha256=h.sha(self.orig["maoe-factory.js"]),
            notices={"LICENSE.txt": h.sha(self.orig["LICENSE.txt"])},
        )
        self.req = dict(
            source="demo",
            factory=self.spec,
            early=True,
            plans=[dict(width=1366, height=768, steps=[])],
        )

    def test_sealed_bundle_orders_prelude_before_game_and_keeps_exact_sdk(self):
        h.validate(self.req)
        parts = [{"files": {"game.js": "void 0;"}} for _ in range(6)]
        files = h.combine(self.orig, parts, self.req, b"void 1;", b"void 2;")
        js = files["maoe-factory.js"]
        self.assertEqual(js.count(self.orig["maoe-factory.js"]), 1)
        self.assertLess(
            js.index(b".call(undefined,exports)"), js.index(b"Object.defineProperty(globalThis")
        )
        html = files["index.html"]
        offsets = [
            html.index(key)
            for key in (b"maoe-data", b"maoe-factory", b"maoe-core", b"game.js", b"maoe-step-1")
        ]
        self.assertEqual(offsets, sorted(offsets))
        self.assertEqual(h.archive.verify_package(h.archive.package(files)), files)

    def test_static_module_metadata_is_limited_to_two_descriptors(self):
        header = (
            b"Object.defineProperties(exports,{__esModule:{value:!0},"
            b"[Symbol.toStringTag]:{value:`Module`}}),"
        )
        body = b"exports.default=create,exports.createViewer=create;function create(){}"

        def wrap(data):
            return h.wrap_factory(
                {**self.orig, "maoe-factory.js": data}, dict(self.spec, sha256=h.sha(data))
            )

        self.assertIn(header + body, wrap(header + body))
        for key, subst in [
            (b"!0", b"!1"),
            (b"!0", b"true,writable:true"),
            (b"!0", b"sideEffect()"),
            (b"toStringTag", b"iterator"),
            (b"`Module`", b"`Other`"),
            (b"`Module`", b"`${'Module'}`"),
            (b"value:!0", b"get(){return true}"),
        ]:
            with self.subTest(key=key, subst=subst), self.assertRaisesRegex(ValueError, "SCOPE"):
                wrap(header.replace(key, subst) + body)

    def test_scene_and_core_use_one_pinned_factory_in_the_offline_package(self):
        # Two untouched source roots and one SDK. No access to node_modules
        # from the sources, runtime require or hand-written import rewrites.
        with tempfile.TemporaryDirectory() as raw:
            store = Path(raw).resolve()
            home = store / "helmet"
            src = home / "modules" / "sample"
            entry = home / "incoming" / "demo"
            for node in (home, src.parent, src, entry.parent, entry):
                node.mkdir(mode=0o700)
            core = b"export const enabled = 1"
            scene = (
                b'import {createViewer as make} from "@sample/renderer";'
                b'import {enabled} from "./core";'
                b"export function init(element:object){return make(element)+enabled}"
            )
            h.save(src / "core.ts", core)
            h.save(src / "scene.ts", scene)
            sdk = b"exports.createViewer=(el)=>el.width"
            originals = {
                **self.orig,
                "maoe-factory.js": sdk,
                "index.html": b'<body><canvas width="20"></canvas><button>0</button>'
                b'<script src="game.js"></script></body>',
                "game.js": (
                    b'const btn=document.querySelector("button");'
                    b"btn.onclick=()=>btn.textContent=String(globalThis.MAOECore.enabled+"
                    b'globalThis.MAOEScene.init(document.querySelector("canvas")))'
                ),
            }
            for key, data in originals.items():
                h.save(entry / key, data)
            plan = dict(
                width=1366,
                height=768,
                steps=[
                    dict(action="click", selector="button"),
                    dict(
                        action="assert",
                        selector="button",
                        textSha256=h.sha(b"22"),
                        textTransition=True,
                    ),
                ],
            )
            modules = dict(
                source="sample", entry="core.ts", scene="scene.ts", aliases={}, bindFactory=True
            )
            req = dict(
                self.req, factory=dict(self.spec, sha256=h.sha(sdk)), modules=modules, plans=[plan]
            )
            for bad in (dict(scene="core.ts"), dict(bindFactory="yes"), dict(unbound=True)):
                with self.assertRaisesRegex(ValueError, "MODULE_INPUT"):
                    h.validate(dict(req, modules={**modules, **bad}))
            with self.assertRaisesRegex(ValueError, "MODULE_INPUT"):
                h.validate(dict(source="demo", plans=[plan], modules=modules))

            def run(**extra):
                return h.handoff(
                    store,
                    "fixture",
                    "d" * 40,
                    dict(req, **extra),
                    lambda online: dict(binding="f" * 64, patches=[]),
                    lambda: None,
                )

            preview = run()
            self.assertEqual(preview["sourceModules"], 2)
            sealed = run(confirm=preview["seal"])
            self.assertEqual(sealed["status"], "observed", sealed["views"])
            self.assertEqual(sealed["views"][0]["textTransitions"], 1)
            self.assertFalse(sealed["accepted"])
            self.assertEqual(
                h.audit(store, "fixture", preview["seal"])["sha256"], preview["sha256"]
            )
            self.assertEqual((src / "scene.ts").read_bytes(), scene)
            self.assertEqual((entry / "maoe-factory.js").read_bytes(), sdk)

    def test_requires_pins_and_local_notices(self):
        for change in [
            dict(package="../x"),
            dict(version="latest"),
            dict(notices={}),
            dict(notices={"../notice.txt": "a" * 64}),
            {"export": "a.b"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(dict(self.req, factory={**self.spec, **change}))
        for field, issue in [
            ("maoe-factory.js", "FACTORY_HASH"),
            ("LICENSE.txt", "FACTORY_NOTICE"),
        ]:
            with self.assertRaisesRegex(ValueError, issue):
                h.wrap_factory({**self.orig, field: self.orig[field] + b" "}, self.spec)
        with self.assertRaisesRegex(ValueError, "FACTORY_NOTICE"):
            h.wrap_factory(self.orig, dict(self.spec, notices={"missing.txt": "a" * 64}))

    def test_static_only_rejects_unbound_exports_and_runtime_loading(self):
        for payload in [
            b"exports.createViewer=3;",
            b"exports.other=function(){};",
            b"function dormant(){exports.createViewer=()=>true}",
            b"exports.createViewer=()=>require('elsewhere')",
            b"exports.createViewer=()=>import('elsewhere')",
            b"exports.createViewer=()=>new Worker('worker.js')",
            b"exports.createViewer=()=>eval('0')",
            b"exports.createViewer=()=>{};exports.createViewer=null",
            b"exports.createViewer=()=>{};const apiKey='Bearer " + b"X" * 28 + b"';",
        ]:
            changed = {**self.orig, "maoe-factory.js": payload}
            with (
                self.subTest(payload=payload),
                self.assertRaisesRegex(ValueError, "FACTORY_|CREDENTIALS"),
            ):
                h.wrap_factory(changed, dict(self.spec, sha256=h.sha(payload)))


if __name__ == "__main__":
    unittest.main()
