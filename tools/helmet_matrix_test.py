"""Additional grid sizes use independent, paired controls and real offline browser input."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_print as printer  # noqa: E402
from helmet_traces_test import OPTIONS, page, plans  # noqa: E402

SIZES = ((1280, 720), (1440, 900))
FIT = dict(OPTIONS, focusTrace=True, roundPrint=True)
COMPACT = dict(FIT, compactStage=True)
KEY = "synthetic"
RELEASE = "d" * 40
BINDING = "a" * 64


def pair(keyboard=False, sizes=SIZES):
    result = []
    for plan, (w, height) in zip(plans(), sizes, strict=True):
        def assertion(value):
            return dict(action="assert", selector="#clear", textTransition=True,
                        textSha256=h.sha(value))

        if keyboard:
            start = [dict(action="key", key=k, focus="#first") for k in ("Tab", "Space")]
            undo = dict(action="key", key="Enter", focus="#first")
        else:
            start = [dict(action="click", selector="#first")]
            undo = dict(action="key", key="Space")
        result.append(dict(plan, width=w, height=height, subdirectory=True,
                           geometry={s: n for s, n, _ in plan["readability"]},
                           steps=[*start, assertion(b"2"), undo, assertion(b"1")]))
    return result


def fixture():
    files = page()
    files["index.html"] = files["index.html"].replace(
        b"</style>", b"#panel{position:relative}</style>"
    ).replace(b'<button class="cell"', b'<button id="first" class="cell"', 1)
    files["a.js"] += b"""
document.querySelector('#first').onclick=e=>{
    if(!e.isTrusted)return;
    const old=document.querySelector('#strokes');
    target.textContent=old?'1':'2';
    document.querySelector('#toast').style.opacity=old?'0':'1';
    if(old){old.remove();return}
    const grid=document.querySelector('.grid');
    const make=tag=>document.createElementNS('http://www.w3.org/2000/svg',tag);
    const layer=make('svg'), line=make('line');
    layer.id='strokes';
    layer.setAttribute('viewBox','0 0 100 100');
    layer.setAttribute('preserveAspectRatio','none');
    Object.assign(layer.style,{position:'absolute',pointerEvents:'none',
        left:grid.offsetLeft+'px',top:grid.offsetTop+'px',
        width:grid.offsetWidth+'px',height:grid.offsetHeight+'px'});
    line.setAttribute('x2','100');
    line.setAttribute('y2','100');
    line.setAttribute('stroke','red');
    layer.append(line);
    grid.after(layer);
};"""
    return files


class Matrix(unittest.TestCase):
    def test_only_the_extra_pair_is_added_and_only_to_standalone_grids(self):
        request = dict(source="v", plans=pair())
        h.validate(request)
        h.validate(dict(request, plans=pair(True)))
        h.validate(dict(request, plans=plans()))
        h.validate(dict(request, plans=plans()[:1]))
        self.assertEqual(printer.VIEWS, ((1366, 768), (1920, 1080)))
        a, b = pair()
        for rows in ([a], [b], [a, a], [a, plans()[1]], [plans()[0], b],
                     [a, dict(b, width=1280)], [a, dict(b, height=901)],
                     [a, dict(b, geometry={"body": 1})],
                     [a, dict(b, readability=b["readability"][:-1])]):
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                h.validate(dict(request, plans=rows))
        for field, value in (("orders", ["c" * 64]), ("hooks", {}), ("paint", {}),
                             ("factory", {}), ("preload", {}), ("modules", {}),
                             ("survey", {}), ("data", {}), ("surface", {}), ("touch", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                h.validate(dict(request, **{field: value}))

    def test_grid_observation_requires_bound_layout_input_and_text_evidence(self):
        for plan in pair():
            for field in ("subdirectory", "gridLayout", "geometry", "readability"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    h.browser.validate_plan({k: v for k, v in plan.items() if k != field})
            click, change, undo, _ = plan["steps"]
            for steps in (
                [], [click], [click, dict(action="assert", selector="#first")],
                [dict(action="click", x=12, y=12), change],
                [dict(action="key", key="Tab", focus="#first"), change],
                [undo, change], [click] * 60 + [change],
            ):
                with self.subTest(steps=len(steps)), self.assertRaises(ValueError):
                    h.browser.validate_plan(dict(plan, steps=steps))
            for options in (dict(survey=True), dict(numeric_surface=True)):
                with self.assertRaises(ValueError):
                    h.browser.validate_plan(plan, **options)
            with self.assertRaises(ValueError):
                h.browser.validate_plan(dict(plan, maskedOutput="#out"))

    def test_compact_stage_is_explicit_and_preserves_the_previous_sheet(self):
        old = h.fit.sheet(FIT)
        self.assertEqual(h.sha(old),
                         "93429359d46ac605131e8a014011113058715491ac5e4defd8f6d354406bfd58")
        for value in (False, None, 1, "true", {}, []):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "^FIT$"):
                h.fit.validate(dict(FIT, compactStage=value))
        with self.assertRaisesRegex(ValueError, "^FIT$"):
            h.fit.validate(dict(OPTIONS, compactStage=True))
        req = dict(source="v", plans=pair(), fit=COMPACT, previous="f"*64, issues=["LAYOUT"])
        h.validate(req)
        h.validate(dict(req, plans=pair(True, printer.VIEWS)))
        for bad in (plans(), pair()[:1], [pair()[0], pair(sizes=printer.VIEWS)[1]]):
            with self.assertRaisesRegex(ValueError, "^FIT$"):
                h.fit.validate_request(dict(req, plans=bad))
        self.assertEqual(h.fit.sheet(COMPACT), old + (
            b"@media screen and (min-width: 1200px) and (min-height: 700px) "
            b"and (max-height: 767px) {\n"
            b"body:not(.exporting) #root .stage {padding-block:3px 79px!important;}\n}\n"
        ))

    def test_compact_short_stage_keeps_one_archive_across_both_pairs(self):
        files = fixture()
        # At 720px the fixed heading consumes 12px more than the reserved area.
        files["index.html"] = files["index.html"].replace(
            b"</style>", b"@media(max-height:767px){h1{height:192px}}</style>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp).resolve()
            root = store / "helmet"
            folder = root / "incoming" / "v"
            for directory in (root, folder.parent, folder):
                directory.mkdir(mode=0o700)
            for name, data in files.items():
                h.save(folder / name, data)

            def confirm(req):
                def run(request):
                    return h.handoff(store, KEY, RELEASE, request,
                                     lambda _: dict(binding=BINDING, patches=[]), lambda: None)
                seal = run(req)["seal"]
                result = run(dict(req, confirm=seal))
                self.assertTrue(result["current"] and result["verified"])
                self.assertFalse(result["accepted"])
                for view in result["views"]:
                    self.assertTrue(view["ok"], view.get("code"))
                    self.assertEqual(view["textTransitions"], 2)
                return result

            def archive(result):
                return (root / "runs" / result["seal"] / "game.zip").read_bytes()

            compact = []
            for sizes in (SIZES, printer.VIEWS):
                base = dict(source="v", plans=pair(sizes=sizes))
                control = confirm(base)
                self.assertEqual(control.get("code"), "READABILITY")
                req = dict(base, previous=control["seal"], issues=["LAYOUT"])
                prior = confirm(dict(req, fit=FIT))
                if sizes == SIZES:
                    self.assertEqual(prior.get("code"), "READABILITY")
                    rows = prior["views"][0]["readability"]
                    self.assertEqual([r["clipped"] for r in rows], [1, 1] + [0]*7)
                    self.assertFalse(any(v for r in rows for k, v in r.items()
                                         if k not in {"count", "clipped"}))
                else:
                    self.assertEqual(prior["status"], "observed")
                changed = confirm(dict(req, fit=COMPACT))
                self.assertEqual(changed["status"], "observed")
                self.assertNotEqual(prior["sha256"], changed["sha256"])
                compact.append(archive(changed))
                self.assertEqual(h.audit(store, KEY, prior["seal"])["views"], prior["views"])
                for v, old in zip(changed["views"], prior["views"], strict=True):
                    self.assertGreater(v["accents"]["traces"], 0)
                    if v["viewport"]["height"] != 720:
                        self.assertEqual(v["geometrySha256"], old["geometrySha256"])
                expected = h.archive.verify_package(archive(prior))
                expected[h.fit.FILE] = h.fit.sheet(COMPACT)
                self.assertEqual(h.archive.verify_package(compact[-1]), expected)
            self.assertEqual(compact[0], compact[1])

    def test_real_mouse_and_keyboard_controls_adaptations_and_isolated_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp).resolve()
            folder = store / "helmet" / "incoming" / "v"
            for directory in (folder.parent.parent, folder.parent, folder):
                directory.mkdir(mode=0o700)
            originals = fixture()
            for name, data in originals.items():
                h.save(folder / name, data)

            def run(req):
                return h.handoff(store, KEY, RELEASE, req,
                                 lambda _: dict(binding=BINDING, patches=[]), lambda: None)

            def confirm(req):
                preview = run(req)
                self.assertEqual(preview["status"], "preview")
                result = run(dict(req, confirm=preview["seal"]))
                self.assertTrue(result["current"] and result["verified"])
                self.assertFalse(result["accepted"] or result["modelCalls"])
                self.assertEqual(h.audit(store, KEY, result["seal"])["views"], result["views"])
                self.assertNotRegex(json.dumps(result), "#first|#clear|#strokes")
                for v, p in zip(result["views"], req["plans"], strict=True):
                    self.assertTrue(v["ok"], v.get("code"))
                    self.assertEqual(v["viewport"], {"width": p["width"], "height": p["height"]})
                    self.assertEqual(v["frames"], len(p["steps"]) + 1)
                    self.assertEqual(v["textTransitions"], 2)
                    self.assertTrue(v["mountSha256"] and v["geometrySha256"])
                    if "focus" in p["steps"][0]:
                        self.assertEqual(sum(bool(s.get("activated")) for s in v["steps"]), 2)
                return result

            archives = []
            for keyboard in (False, True):
                request = dict(source="v", plans=pair(keyboard))
                base = confirm(request)
                self.assertEqual((base["status"], base["code"]), ("blocked", "READABILITY"))
                self.assertTrue(all(v["readability"][6]["small"] == 9 for v in base["views"]))
                req = dict(request, previous=base["seal"], issues=["LAYOUT"], fit=FIT)
                with self.assertRaisesRegex(ValueError, "^FIT_BASE$"):
                    run(dict(req, plans=pair(keyboard, printer.VIEWS)))
                result = confirm(req)
                self.assertEqual(result["status"], "observed")
                archives.append(result["sha256"])
                for v in result["views"]:
                    self.assertEqual(v["accents"]["samples"], v["frames"])
                    self.assertGreater(v["accents"]["traces"], 0)
                with self.assertRaisesRegex(ValueError, "^ALREADY_STARTED$"):
                    run(dict(req, confirm=result["seal"]))
                if not keyboard:
                    spec = dict(previous=result["seal"], sha256=result["sha256"],
                                save="#clear", cell=1, count="#count", lines="#lines",
                                before=["a"*64, "b"*64], after=["c"*64, "b"*64])
                    printer.validate(spec)
                    with self.assertRaisesRegex(ValueError, "^PRINT_SOURCE$"):
                        printer.source(store, KEY, RELEASE, spec, BINDING)
            self.assertEqual(archives[0], archives[1])
            self.assertEqual(h.inputs(store, "v"), originals)
            path = store / "helmet" / "runs" / result["seal"]
            (path / "view-1-01.png").write_bytes((path / "view-0-01.png").read_bytes())
            with self.assertRaisesRegex(ValueError, "^CHANGED$"):
                h.audit(store, KEY, result["seal"])


if __name__ == "__main__":
    unittest.main()
