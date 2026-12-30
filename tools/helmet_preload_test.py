"""Synthetic module preload relocation and offline proof reconstruction."""

import json
import re
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_bootstrap_test as boot  # noqa: E402
import helmet_fragment_test as fragment  # noqa: E402
from helmet_test import KEY, REL  # noqa: E402

HTML, APP = "index.html", "assets/app.js"
PANEL, HELPER, STYLE = "assets/panel.js", "assets/preload.js", "assets/panel.css"
TARGETS = [PANEL, HELPER, STYLE]
ORIGINAL = {
    HTML: """<!doctype html><html><head><meta charset="utf-8"><title>离线测试</title>
<script type="module" src="/assets/app.js"></script>
<link rel="modulepreload" href="/assets/preload.js">
<link rel="stylesheet" href="/assets/panel.css">
<link rel="stylesheet" href="/assets/app.css">
</head><body><button id="go">Start</button></body></html>""".encode(),
    APP: (
        b"import {q as Q} from './preload.js';\n" + boot.REPLACE + fragment.SECOND
        + b"Q(()=>import('./panel.js'),['assets/panel.js','assets/preload.js','assets/panel.css'])"
          b".then(m=>m.install());"
    ),
    HELPER: """/* 合成预载器 */ const seen={};
const F=function(x){return '/'+x},P=function(a,b,c){
    b.map(x=>{
        if(x=F(x),x in seen)return;
        seen[x]=true;
        const link=document.createElement('link');
        link.rel=x.endsWith('.css')?'stylesheet':'modulepreload';
        link.href=x;
        document.head.appendChild(link);
    });
    return a()
};
export {P as q};""".encode(),
    PANEL: b"""export function install(){
    const button=document.querySelector('#go');
    button.onclick=e=>{
        if(e.isTrusted && document.querySelectorAll('link').length===6 &&
           getComputedStyle(button).getPropertyValue('--loaded').trim()==='yes')
            button.textContent='2';
    };
}""",
    STYLE: b"#go{--loaded:yes;color:#325473}",
    "assets/app.css": b"body{background:white}",
}


def request(files=ORIGINAL):
    return dict(
        source="demo", relative=True, orders=[], plans=fragment.plans(),
        preload=dict(caller=APP, targets=TARGETS.copy(), hashes=h.fingerprint(files)),
    )


class Preload(unittest.TestCase):
    def test_bounded_column_keeps_the_same_target_in_both_desktop_views(self):
        import helmet_preload

        name = "assets/app.css"
        files = {**ORIGINAL, name: b"html{font-size:4vw!important}body{margin:0}"
                 b"#go{display:block;position:relative;top:24rem;width:100%;height:3rem}"}
        files[PANEL] = files[PANEL].replace(
            b"if(e.isTrusted", b"if(button.offsetWidth===(innerWidth===1366?400:500)&&"
            b"button.getBoundingClientRect().x===(innerWidth-button.offsetWidth)/2&&e.isTrusted")
        req = request(files)
        for plan in req["plans"]:
            plan["steps"].insert(0, dict(action="wait", selector="#go", ms=250))
        untouched = h.combine(files, [], req)
        for plan in req["plans"]:
            result, _ = h.browser.observe_desktop(untouched, plan, evidence=True,
                                                   bootstrap_replace=True)
            self.assertEqual((result["code"], result["actions"]), ("WAIT_TIMEOUT", 0))
        req["preload"]["desktopColumn"] = True
        proof = {}
        updated = h.combine(files, [], req, relocation=proof)
        self.assertEqual([k for k in updated if updated[k] != untouched[k]], [name])
        self.assertTrue(updated[name].startswith(untouched[name]))
        self.assertEqual(helmet_preload.reverse(updated, req["preload"], proof), files)
        for plan in req["plans"]:
            result, _ = h.browser.observe_desktop(updated, plan, evidence=True,
                                                   bootstrap_replace=True)
            self.assertTrue(result["ok"], result.get("code"))
            self.assertEqual((result["actions"], result["textTransitions"]), (1, 1))
        for wrong in (untouched, {**updated, name: updated[name] + b" "}):
            with self.assertRaisesRegex(ValueError, "^PRELOAD_PROOF$"):
                helmet_preload.reverse(wrong, req["preload"], proof)
        for value in (False, None, 1, {}, "body"):
            req["preload"]["desktopColumn"] = value
            with self.assertRaisesRegex(ValueError, "^PRELOAD_INPUT$"):
                h.validate(req)

    def test_preload_proof_checks_each_role_and_rejects_overwritten_links(self):
        import helmet_preload

        extra = b'<script>const demo="/assets/panel.css"</script>'
        files = {**ORIGINAL, HTML: ORIGINAL[HTML].replace(b"<head>", b"<head>" + extra)}
        # Four inserted dots include a non-resource and omit the last stylesheet.
        wrong = files[HTML].replace(b'"/assets/', b'"./assets/', 4)
        with self.subTest(key="html"), self.assertRaisesRegex(ValueError, "^PRELOAD_HTML$"):
            helmet_preload.relocate(files, request(files)["preload"], wrong)
        for edit in (b"link.href=c", b"link['href']=c", b"link.setAttribute('href',c)"):
            helper = ORIGINAL[HELPER].replace(b"link.href=x;", b"link.href=x;" + edit + b";")
            files = {**ORIGINAL, HELPER: helper}
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "^PRELOAD_LINK$"):
                h.combine(files, [], request(files))

    def test_early_return_must_only_guard_missing_or_empty_array(self):
        original = ORIGINAL[HELPER]
        check = b"if(!b||b.length===0)return a();"

        def material(guard):
            return {**ORIGINAL, HELPER: original.replace(b"b.map(", guard + b"b.map(")}

        for pattern in (check, b"if(!b||0===b.length){return a()}"):
            files = material(pattern)
            out = h.combine(files, [], request(files))
            self.assertEqual(out[HELPER], files[HELPER].replace(b"'/'+x", b"'./'+x"))
        for bad in (b"if(!b||b.length!==0)return a();", b"if(!b||c.length===0)return a();",
                    b"if(!b||b.length===0)return c();", b"if(!b||b.length===0)return a(b);",
                    b"if(!b||b.length===0){b.push(c);return a()}", b"const flag=!b;"):
            files = material(bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "^PRELOAD_ARRAY_USE$"):
                h.combine(files, [], request(files))

    def test_minified_module_imports_and_reused_local_names(self):
        files = ORIGINAL.copy()
        files[HELPER] = (
            b'const F=function(e){return "/"+e},s={},P=function(a,b,c){'
            b'if(!b||b.length===0)return a();if(b&&b.length>0){Promise.allSettled(b.map(t=>{'
            b'if(t=F(t),t in s)return;s[t]=!0;const z=t.endsWith(".css");'
            b'if(document.querySelector("link[href="+JSON.stringify(t)+"]"))return;'
            b'const n=document.createElement("link");if(n.rel=z?"stylesheet":"modulepreload",'
            b'n.href=t,document.head.appendChild(n),z)return 0}))}return a()};'
            b'function other(F,P){return F(P)} export {P as q,other};'
        )
        files[PANEL] = b"import {other as q} from './preload.js';" + files[PANEL]
        out = h.combine(files, [], request(files))
        self.assertEqual(out[HELPER], files[HELPER].replace(b'"/"+e', b'"./"+e'))
        self.assertEqual(out[PANEL], files[PANEL])

    def test_inline_metadata_and_existing_relative_text_remain_byte_exact(self):
        extra = (b'<script>const text="./not-an-inserted-dot"</script>'
                 b'<link rel="icon" href="data:image/png;base64,AA==">')
        files = {**ORIGINAL, HTML: ORIGINAL[HTML].replace(b"<head>", b"<head>" + extra)}
        req = request(files)
        proof = {}
        result = h.combine(files, [], req, relocation=proof)
        self.assertIn(extra, result[HTML])
        import helmet_preload

        self.assertEqual(helmet_preload.reverse(result, req["preload"], proof), files)
        for forbidden in (b'<base href="/">', b'<script>void 0</script>', b'<template/>',
                          b'<script src="./assets/app.js"></script>'):
            bad = {**files, HTML: files[HTML].replace(extra, extra + forbidden)}
            with self.subTest(tag=forbidden), self.assertRaises(ValueError):
                h.combine(bad, [], request(bad))

    def test_relative_html_alone_still_escapes_the_mount(self):
        req = request()
        del req["preload"]
        files = h.combine(ORIGINAL, [], req)
        self.assertEqual(files[HELPER], ORIGINAL[HELPER])
        with self.assertRaisesRegex(ValueError, "^SUBDIRECTORY_ESCAPE$"):
            h.browser.observe_desktop(files, req["plans"][0], evidence=True, bootstrap_replace=True)

    def test_dual_offline_entry_click_byte_positions_and_resealed_tampering(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Path(tmp.name).resolve()
        root = store / "helmet"
        source = root / "incoming" / "demo"
        for directory in (root, source.parent, source, source / "assets"):
            directory.mkdir(mode=0o700)
        for name, data in ORIGINAL.items():
            h.save(source / name, data)
        req = request()

        def run(**extra):
            return h.handoff(store, KEY, REL, dict(req, **extra),
                             lambda _: dict(binding="a" * 64, patches=[]), lambda: None)

        preview = run()
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        seal = preview["seal"]
        result = run(confirm=seal)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertFalse(result["accepted"] or result["modelCalls"])
        with patch.object(h, "inputs", side_effect=AssertionError("mutable source")):
            proof = h.audit(store, KEY, seal)
        self.assertTrue(proof["verified"])
        self.assertEqual(proof["views"], result["views"])
        for view, plan in zip(proof["views"], req["plans"], strict=True):
            self.assertTrue(view["ok"] and view["bootstrapReplace"] and view["bootstrapFragment"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["textTransitions"], view["frames"]), (1, 1, 3))
            self.assertTrue(view["steps"][1]["textMatched"])

        folder = root / "runs" / seal
        original = json.loads((folder / "manifest.json").read_bytes())
        report = json.loads((folder / "report.json").read_bytes())
        files = h.archive.verify_package((folder / "game.zip").read_bytes())
        expected = ORIGINAL.copy()
        expected[HTML] = ORIGINAL[HTML].replace(b'"/assets/', b'"./assets/')
        expected[HELPER] = ORIGINAL[HELPER].replace(b"'/'+x", b"'./'+x")
        self.assertEqual(files, expected)
        self.assertEqual(h.inputs(store, "demo"), ORIGINAL)
        offsets = [match.start() for match in re.finditer(rb"\./assets/", files[HTML])]
        self.assertEqual(len(offsets), 4)
        script = files[HELPER].index(b"./'+x")
        self.assertEqual(original["relocation"], dict(html=offsets, script=script))

        # Recompute both outer digests and the matching local observation claim.
        # A refusal must still follow from the reconstructed input bytes.
        marker = root / "observations" / h.observation_key(KEY, REL, original["zip"], req["plans"])
        for fault in ("missing", "html", "script", "pin"):
            forged = deepcopy(original)
            if fault == "missing":
                del forged["relocation"]
            elif fault == "html":
                forged["relocation"]["html"][1] += 1
            elif fault == "script":
                forged["relocation"]["script"] += 1
            else:
                forged["originals"][HELPER] = "f" * 64
                forged["request"]["preload"]["hashes"][HELPER] = "f" * 64
            fake = h.sha(h.canonical(forged))
            path = shutil.copytree(folder, folder.parent / fake)
            (path / "manifest.json").write_bytes(h.canonical(forged))
            raw = h.canonical(dict(report, seal=fake))
            (path / "report.json").write_bytes(raw)
            (path / "receipt.sha256").write_bytes(h.sha(raw).encode())
            marker.write_bytes(fake.encode())
            try:
                with self.subTest(fault=fault), self.assertRaises(ValueError):
                    h.audit(store, KEY, fake)
            finally:
                marker.write_bytes(seal.encode())
        self.assertTrue(h.audit(store, KEY, seal)["verified"])

    def test_rejects_unbound_or_mixed_requests(self):
        req = request()
        h.validate(req)
        for change in (
            dict(relative=False), dict(orders=["b" * 64]), dict(plans=boot.plans()),
            dict(plans=fragment.plans()[:1]), dict(hooks={"go": "#go"}),
            dict(modules=dict(source="demo", entry="core.ts", aliases={})),
        ):
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                h.validate(dict(req, **change))
        for key in ("caller", "targets", "hashes"):
            altered = request()
            del altered["preload"][key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                h.validate(altered)
        for change in (
            dict(caller="assets/appx.js"), dict(targets=[PANEL, HELPER, "assets/panels.css"]),
            dict(targets=[PANEL, PANEL, STYLE]), dict(targets=[PANEL, HELPER, "../panel.css"]),
            dict(hashes={HTML: h.sha(ORIGINAL[HTML])}),
            dict(hashes={**h.fingerprint(ORIGINAL), STYLE: "e" * 64}),
        ):
            altered = request()
            altered["preload"].update(change)
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                h.validate(altered)
                h.combine(ORIGINAL, [], altered)

    def test_rejects_changed_references_even_with_fresh_file_hashes(self):
        for name, before, after in (
            (APP, b"./panel.js", b"./panels.js"),
            (APP, b"'assets/panel.js'", b"'assets/panel.'+'js'"),
            (APP, b"import('./panel.js')", b"import('./'+location.hash)"),
            (APP, b"./preload.js", b"./panel.js"),
            (APP, b"assets/panel.css", b"assets/app.css"),
            (APP, b",'assets/preload.js'", b""),
            (APP, b"import {q as Q}", b"import {other as Q}"),
            (APP, b"import {q as Q}", b"import '././preload.js'; import {q as Q}"),
            (PANEL, b"export function", b"import {q} from './preload.js';export function"),
            (PANEL, b"export function", b"import * as a from './preload.js';export function"),
            (PANEL, b"export function", b"import('./preload.js');export function"),
            (PANEL, b"export function", b"export * from './preload.js';export function"),
            (HELPER, b"b.map", b"b.push('another.js');b.map"),
            (HELPER, b"x=F(x)", b"x=F(c)"),
            (HELPER, b"link.href=x", b"link.href=c"),
            (HELPER, b"return '/'+x", b"return '/other/'+x"),
            (HELPER, b"export {P as q}", b"export {F as q}"),
            (HTML, b'<link rel="modulepreload" href="/assets/preload.js">', b""),
            (HTML, b'rel="modulepreload"', b'rel="modulepreload" integrity="sha256-AAAA"'),
            (HTML, b'src="/assets/app.js"', b'src="/assets/panel.js"'),
        ):
            files = ORIGINAL.copy()
            files[name] = files[name].replace(before, after)
            self.assertNotEqual(files[name], ORIGINAL[name])
            with self.subTest(name=name, before=before), self.assertRaises(ValueError):
                req = request(files)
                h.validate(req)
                h.combine(files, [], req)
        extra = {**ORIGINAL, "assets/extra.js": b"export const extra=1"}
        with self.assertRaises(ValueError):
            h.combine(extra, [], request())


if __name__ == "__main__":
    unittest.main()
