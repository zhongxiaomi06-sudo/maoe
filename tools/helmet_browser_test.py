"""Synthetic, offline Chrome tests for the in-memory desktop observer."""

import asyncio
import hashlib
import json
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as desktop  # noqa: E402
from helmet_browser import observe_desktop  # noqa: E402


def plan(steps, size=(1366, 768)):
    return dict(width=size[0], height=size[1], steps=steps)


def check(selector, visible=True):
    return dict(action="assert", selector=selector, visible=visible)


def text_check(selector, text):
    return dict(
        action="assert", selector=selector, textSha256=hashlib.sha256(text.encode()).hexdigest()
    )


PRESS = dict(action="keydown", key="Space")
RELEASE = dict(action="keyup", key="Space")


def game():
    return {
        "index.html": b"""<!doctype html><meta charset="UTF-8">
        <link rel="stylesheet" href="./static/style.css">
        <button id="play">Play</button><output id="state">Idle</output>
        <canvas width="640" height="320"></canvas><img src="static/art/icon+1.svg">
        <script src="static/game.js"></script>""",
        "static/style.css": b"canvas{display:block;background:#a1ddfe} button{padding:10px}",
        "static/art/icon+1.svg": (
            b'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"/>'
        ),
        "static/game.js": b"""
        const stage=document.querySelector('canvas'), out=document.querySelector('output');
        const show=s=>{out.textContent=s;out.id=s};
        let start, first, held=false;
        document.querySelector('#play').onclick=e=>{
          if(e.isTrusted && e.pointerType==='mouse')show('started')
        };
        stage.onmousedown=e=>{if(e.isTrusted){start=e.timeStamp;first=e.x;held=true}};
        stage.onmouseup=e=>{
          if(held&&e.isTrusted&&e.x>first && e.timeStamp-start>=100)show('moved');
          held=false
        };
        stage.onwheel=e=>{if(e.isTrusted&&e.deltaY>0)show('scrolled')};
        onkeydown=e=>{if(e.isTrusted&&e.key==='ArrowRight')start=e.timeStamp};
        onkeyup=e=>{
          if(e.isTrusted&&e.key==='ArrowRight'&&e.timeStamp-start>=80)show('done');
          if(e.isTrusted&&e.key==='r')show('replayed')
        };
        addEventListener('load',()=>{
          if(document.querySelector('img').naturalWidth===12)setTimeout(()=>show('ready'),50)
        })""",
    }


class Desktop(unittest.TestCase):
    def test_capture_timeout_tracks_only_the_cancelled_screenshot(self):
        from playwright.async_api import TimeoutError as FrameTimeout

        original = asyncio.wait_for

        async def shorten(task, timeout):
            self.assertEqual(timeout, 180)
            return await original(task, timeout=.05)

        async def simulate(source, *, final=None, driver=False, evidence=True):
            calls = []

            class Page:
                async def screenshot(self, **args):
                    calls.append(args["timeout"])
                    if driver:
                        asyncio.get_running_loop().call_exception_handler({"message": "hidden"})
                    if source == "VIEW":
                        await asyncio.sleep(1)
                    if source == "other":
                        raise TimeoutError("unrelated")
                    raise FrameTimeout("hidden")

            @asynccontextmanager
            async def session():
                try:
                    yield object()
                finally:
                    if final:
                        raise final

            async def observe(*args, **kwargs):
                kwargs["timing"][0] = "CAPTURE"
                await desktop._capture_png(Page(), [], kwargs["surface"], kwargs["location"], 1)

            with patch.object(desktop, "_browser", session), patch.object(
                desktop, "_observe", observe
            ), patch.object(asyncio, "wait_for", shorten):
                try:
                    return await desktop._run(
                        {}, {}, [{"action": "assert"}], evidence=evidence,
                        surface={"forward": "f", "transition": {"next": {}}},
                    )
                finally:
                    self.assertEqual(calls, [20000])

        for source in ("FRAME", "VIEW"):
            self.assertEqual(asyncio.run(simulate(source)), (dict(
                ok=False, code="CANVAS_CAPTURE_TIMEOUT", failedAction="assert",
                failedStep=1, failedPhase="CAPTURE", timeoutSource=source,
            ), []))
            for final in ("SCENE_TRANSITION", "POLICY_EXTERNAL", "CLOSE_TIMEOUT"):
                with self.assertRaisesRegex(desktop._RefusalError, "^"+final+"$"):
                    asyncio.run(simulate(source, final=desktop._RefusalError(final)))
            with self.assertRaisesRegex(desktop._RefusalError, "^BROWSER$"):
                asyncio.run(simulate(source, driver=True))
            with self.assertRaisesRegex(desktop._RefusalError, "^CANVAS_CAPTURE_TIMEOUT$"):
                asyncio.run(simulate(source, evidence=False))
        with self.assertRaisesRegex(desktop._RefusalError, "^CANVAS_CAPTURE_TIMEOUT$"):
            asyncio.run(simulate("other"))
        for source, final in (("FRAME", FrameTimeout("late")), ("VIEW", TimeoutError("late"))):
            with self.assertRaisesRegex(desktop._RefusalError, "^BROWSER$"):
                asyncio.run(simulate(source, final=final))

    def test_driver_failure_supersedes_the_scene_location(self):
        @asynccontextmanager
        async def session():
            yield object()

        async def observe(*args, **kwargs):
            kwargs["location"].update(failedStep=5, failedAction="click", failedPhase="CHECK")
            asyncio.get_running_loop().call_exception_handler({"message": "hidden"})
            raise desktop._RefusalError("SCENE_TRANSITION")

        with (
            patch.object(desktop, "_browser", session),
            patch.object(desktop, "_observe", observe),
            self.assertRaisesRegex(desktop._RefusalError, "^BROWSER$"),
        ):
            asyncio.run(desktop._run({}, {}, [], evidence=True, surface={"forward": "f"}))

    def test_scene_location_never_survives_a_different_final_refusal(self):
        for final in ("POLICY_EXTERNAL", "CLOSE_TIMEOUT", "SCENE_HANDLE"):
            @asynccontextmanager
            async def session():
                try:
                    yield object()
                finally:
                    raise desktop._RefusalError(final)

            async def observe(*args, **kwargs):
                kwargs["location"].update(failedStep=1, failedAction="click", failedPhase="CHECK")
                raise desktop._RefusalError("SCENE_TRANSITION")

            with self.subTest(final=final), patch.object(desktop, "_browser", session), \
                    patch.object(desktop, "_observe", observe), \
                    self.assertRaisesRegex(desktop._RefusalError, "^" + final + "$"):
                asyncio.run(desktop._run({}, {}, [], evidence=True, surface={"forward": "f"}))

    def test_canvas_timeout_is_bounded_and_never_retries_or_returns_page_details(self):
        for phase in ("START", "CONTEXT", "READY", "INPUT", "CLAIM", "CAPTURE",
                      "AFTER_CAPTURE", "TEARDOWN", "BROWSER_CLOSE"):
            calls = []

            @asynccontextmanager
            async def session():
                if phase == "START":
                    raise TimeoutError("local-only")
                yield object()
                if phase == "BROWSER_CLOSE":
                    raise TimeoutError("local-only")

            async def observe(*args, **kwargs):
                calls.append(1)
                if phase != "BROWSER_CLOSE":
                    kwargs["timing"][0] = phase
                    raise TimeoutError("local-only")
                return {}, []

            with self.subTest(phase=phase), patch.object(desktop, "_browser", session), \
                    patch.object(desktop, "_observe", observe), \
                    self.assertRaises(desktop._RefusalError) as caught:
                asyncio.run(desktop._run({}, {}, [], surface={"width": 400}))
            self.assertEqual(str(caught.exception), "CANVAS_"+phase+"_TIMEOUT")
            self.assertEqual(len(calls), int(phase != "START"))

    def test_canvas_allowance_does_not_expand_general_browser_runs(self):
        limits = []

        @asynccontextmanager
        async def session():
            yield object()

        async def observe(*args, **kwargs):
            self.assertEqual(bool(kwargs["surface"]), bool(kwargs["timing"]))
            return {}, []

        async def record_limit(task, timeout):
            limits.append(timeout)
            return await task

        with patch.object(desktop, "_browser", session), \
                patch.object(desktop, "_observe", observe), \
                patch.object(asyncio, "wait_for", record_limit):
            for options in (None, {"width": 390}, {"forward": "gesture"}):
                asyncio.run(desktop._run({}, {}, [], surface=options))
        self.assertEqual(limits, [90, 180, 180])

    def test_geometry_plan_has_bounded_exact_selectors_and_counts(self):
        desktop.validate_plan(dict(plan([]), geometry={"body": 1, "#wrap": 1, ".cell": 25}))
        desktop.validate_plan(dict(plan([]), geometry={".cell" + str(i): 8 for i in range(16)}))
        for value in (
            None, [], {}, False, "body", {"body": False}, {".cell": 1.5}, {"#wrap": 0},
            {".cell": -1}, {".cell": 128, "#wrap": 1}, {".c" + str(i): 1 for i in range(17)},
            {2: 1}, {"div": 1}, {"body ": 1}, {"#n,.cell": 2}, {"#go:focus": 1},
            {"#9": 1}, {".": 1}, {"#a b": 1}, {"[data-id=x]": 1}, {"." + "g" * 96: 1},
        ):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(dict(plan([]), geometry=value))

    def test_geometry_is_one_first_frame_digest_of_layout_not_paint_in_real_chrome(self):
        selectors = {"body": 1, "#wrap": 1, ".cell": 25}
        page = (
            "<!doctype html><style>body{margin:0}#wrap{width:200px;height:195px;"
            "display:grid;grid-template-columns:repeat(5,40px)}"
            ".cell{width:40px;height:40px;padding:0;border:none}"
            "EXTRA</style><div id=wrap>" + "<button class=cell><i>Item</i></button>" * 25 +
            "</div><script>"
            "const wrap=document.querySelector('#wrap');"
            "wrap.getBoundingClientRect=()=>({width:1});document.elementFromPoint=()=>wrap;"
            "wrap.onclick=()=>wrap.remove();INIT</script>"
        )

        async def run():
            async with desktop._browser() as browser:
                async def sample(css="", init="", *, reversed_order=False):
                    html = page.replace("EXTRA", css).replace("INIT", init).encode()
                    items = dict(reversed(list(selectors.items()))) if reversed_order else selectors
                    spec = dict(plan([]), geometry=items)
                    report, frames = await desktop._observe(
                        browser, desktop._resources({"index.html": html}),
                        *desktop._validate(spec), geometry=items,
                    )
                    self.assertRegex(report["geometrySha256"], "^[0-9a-f]{64}$")
                    self.assertNotRegex(
                        json.dumps(report), r"wrap|cell|Item|maoe.invalid|rect|focus"
                    )
                    return report["geometrySha256"], frames[0]

                baseline, initial = await sample()
                recolored, painted = await sample("body{background:blue}", reversed_order=True)
                self.assertNotEqual(initial, painted)
                self.assertEqual(baseline, recolored)
                for css, init in [
                    (".cell{transform:translateX(0.5px)}", ""),
                    ("#wrap{overflow:hidden}", ""),
                    ("body::after{content:'';display:block;height:1200px}", ""),
                    (".cell{pointer-events:none}", ""),
                    ("", "wrap.firstElementChild.focus()"),
                ]:
                    with self.subTest(css=css, init=init):
                        self.assertNotEqual(baseline, (await sample(css, init))[0])
                return baseline

        baseline = asyncio.run(run())
        # The target is allowed to disappear after the first screenshot.
        html = page.replace("EXTRA", "").replace("INIT", "").encode()
        report, frames = observe_desktop(
            {"index.html": html}, dict(plan([dict(action="click", x=20, y=20)]), geometry=selectors)
        )
        self.assertEqual((report["geometrySha256"], len(frames)), (baseline, 2))

    def test_geometry_refuses_count_and_private_nodes_without_partial_evidence(self):
        async def run():
            async with desktop._browser() as browser:
                for body, geometry, code in (
                    ("<button></button>", {"#missing": 1}, "GEOMETRY_COUNT"),
                    ("<i id=x></i><i id=x hidden></i>", {"#x": 1}, "GEOMETRY_COUNT"),
                    ("<i class=x></i>", {".x": 2}, "GEOMETRY_COUNT"),
                    ("<input type=password>", {"body": 1}, "PRIVACY"),
                    ("<div data-private><i id=x></i></div>", {"#x": 1}, "PRIVACY"),
                    ("<button data-private></button>", {"body": 1}, "PRIVACY"),
                    ("<input type=range id=x>", {"#x": 1}, "PRIVACY"),
                    ("<span role=searchbox></span>", {"body": 1}, "PRIVACY"),
                    ("<div id=x></div><script>let n=0;function move(){"
                     "document.querySelector('#x').style.transform='translateX('+(++n)+'px)';"
                     "requestAnimationFrame(move)}move()</script>", {"#x": 1},
                     "GEOMETRY_UNSTABLE"),
                ):
                    with self.subTest(body=body), self.assertRaisesRegex(ValueError, "^"+code+"$"):
                        await desktop._observe(
                            browser, desktop._resources({"index.html": body.encode()}),
                            *desktop._validate(dict(plan([]), geometry=geometry)),
                            geometry=geometry, evidence=True,
                        )

        asyncio.run(run())

    def test_masked_output_requires_a_single_id(self):
        for name in ("", None, "textarea", ".debug", "#a,#b", "#a b", "#a[readonly]", "#9"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(dict(plan([]), maskedOutput=name))

    def test_masked_output_never_captures_dynamic_values(self):
        async def run():
            async with desktop._browser() as browser:
                async def capture(html, selector="#out"):
                    spec = plan([])
                    if selector:
                        spec["maskedOutput"] = selector
                    return await desktop._observe(
                        browser, desktop._resources({"index.html": html}),
                        *desktop._validate(spec), selector,
                    )

                field = b'<textarea id="out" readonly></textarea>'
                images = []
                for value in (b"sampleAlpha", b"sampleBeta"):
                    setter = b"<script>document.querySelector('textarea').value='"
                    html = field + setter + value + b"'</script>"
                    report, frames = await capture(html)
                    self.assertIs(report["outputMasked"], True)
                    self.assertNotIn(value.decode(), json.dumps(report))
                    self.assertEqual(len(frames), 1)
                    images.append(frames[0])
                self.assertEqual(images[0], images[1])
                hint = field.replace(b"readonly", b'readonly placeholder="Press export"')
                report, hinted = await capture(hint)
                self.assertEqual(hinted[0], images[0])
                self.assertNotIn("Press export", json.dumps(report))
                for html, selector in [
                    (field.replace(b"readonly", b'readonly placeholder="' + 201*b"x"+b'"'), "#out"),
                    (hint + b"<script>document.querySelector('textarea').placeholder='x'"
                     b"</script>", "#out"),
                    (field, None), (field, "#different"), (field + field, "#out"),
                    (b"<form>" + field + b"</form>", "#out"),
                    (b'<textarea id="out"></textarea>', "#out"),
                    (b'<textarea id="out" readonly>preset</textarea>', "#out"),
                    (field + b"<script>document.querySelector('textarea').focus()</script>",
                     "#out"),
                    (field + b"<script>let t=document.querySelector('textarea');"
                     b"t.readOnly=false;t.readOnly=true</script>", "#out"),
                ]:
                    with self.subTest(html=html, selector=selector), self.assertRaisesRegex(
                        ValueError, "^PRIVACY$"
                    ):
                        await capture(html, selector)

        asyncio.run(run())

    def test_text_requires_visible_assert_and_lowercase_digest(self):
        valid = text_check("#status", "ok")
        desktop.validate_plan(plan([valid, dict(valid, visible=True)]))
        for value in (None, False, 7, [], {}, b"a" * 64, "A" * 64, "a" * 63, "a" * 64 + "\n"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(plan([dict(valid, textSha256=value)]))
        for invalid in (
            dict(valid, action="wait"), dict(valid, action="click"),
            dict(valid, visible=False), dict(valid, transition=True),
        ):
            with self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(plan([invalid]))

    def test_visible_text_changes_without_visibility_transition_in_real_chrome(self):
        html = """<!doctype html><meta charset="utf-8"><button>Go</button>
        <output id="counter">第   一行<br>初始<span hidden>ignore</span></output>
        <b hidden>完成</b><script>
        const counter=document.querySelector('output');
        Object.defineProperty(counter,'innerText',{get(){return 'forged'}});
        document.querySelector('button').onclick=e=>{
          if(e.isTrusted){
            counter.textContent='第二行 · e\\u0301';
            document.querySelector('b').hidden=false
          }
        }
        </script>""".encode()
        steps = [
            text_check("#counter", "第 一行\n初始"),
            dict(action="click", selector="button"),
            dict(text_check("#counter", "第二行 · e\u0301"), textTransition=True),
            dict(text_check("b", "完成"), visible=True, transition=True),
        ]
        report, frames = observe_desktop({"index.html": html}, plan(steps))
        self.assertEqual(report["textTransitions"], 1)
        self.assertTrue(report["steps"][2]["textTransition"])
        self.assertFalse(report["accepted"])
        self.assertEqual(
            (report["actions"], report["assertions"], report["transitions"]), (1, 3, 1)
        )
        self.assertEqual(len(frames), len(steps) + 1)
        self.assertEqual([s.get("transition") for s in report["steps"]], [False, None, False, True])
        self.assertEqual([s.get("textMatched") for s in report["steps"]], [True, None, True, True])
        public = json.dumps(report, ensure_ascii=False)
        for value in ("#counter", "初始", "第二行", "完成", "ignore", "forged"):
            self.assertNotIn(value, public)
        for step in steps:
            if "textSha256" in step:
                self.assertNotIn(step["textSha256"], public)

    def test_split_key_and_mouse_overlap_in_real_chrome(self):
        html = b"""<!doctype html><body><canvas width="320" height="240"></canvas>
        <output id="ready">ready</output><script>
        const out=document.querySelector("output"),stage=document.querySelector("canvas");
        const update=(from,to)=>{out.textContent=out.id=out.id===from?to:"wrong"};
        addEventListener("keydown",e=>{
          if(e.isTrusted && e.code==="Space" && !e.repeat)update("ready","held")
        });
        stage.onmousedown=e=>{
          if(e.isTrusted && e.button===0)update("held","both")
        };
        addEventListener("keyup",e=>{
          if(e.isTrusted && e.code==="Space")update("both","mouse")
        });
        stage.onmouseup=e=>{
          if(e.isTrusted && e.button===0)update("mouse","released")
        };
        </script></body>"""
        steps = [
            PRESS, {**check("#held"), "transition": True},
            dict(action="down", x=50, y=50), dict(action="wait", selector="#both", ms=500),
            RELEASE, {**check("#mouse"), "transition": True},
            dict(action="up"), {**check("#released"), "transition": True},
        ]
        report, frames = observe_desktop({"index.html": html}, plan(steps))
        self.assertFalse(report["accepted"])
        self.assertEqual((report["actions"], report["transitions"]), (4, 3))
        self.assertEqual([s["action"] for s in report["steps"]], [s["action"] for s in steps])
        self.assertTrue(all(report["steps"][i]["trusted"] for i in (0, 4)))
        self.assertTrue(0 < report["steps"][4]["heldMs"] <= 3000)
        self.assertEqual(len(frames), len(steps) + 1)
        self.assertEqual(report["sha256"], [hashlib.sha256(f).hexdigest() for f in frames])
        self.assertNotRegex(json.dumps(report), r"Space|#held|#mouse|#released")

    def test_split_key_validation_is_independent_of_mouse_balance(self):
        down, up = dict(action="down", x=10, y=10), dict(action="up")
        for steps in ([PRESS, down, RELEASE, up], [down, PRESS, up, RELEASE],
                      [PRESS, down, up, RELEASE], [down, PRESS, RELEASE, up]):
            desktop.validate_plan(plan(steps))
        for steps in (
            [PRESS], [RELEASE], [RELEASE, PRESS], [PRESS, PRESS, RELEASE, RELEASE],
            [PRESS, dict(action="keydown", key="w"), RELEASE, dict(action="keyup", key="w")],
            [PRESS, dict(action="key", key="Space"), RELEASE],
            [PRESS, dict(action="keyup", key="ArrowLeft")],
            [dict(action="keydown", key="w"), dict(action="keyup", key="KeyW")],
            [{**PRESS, "ms": 50}, RELEASE], [PRESS, {**RELEASE, "selector": "#go"}],
            [PRESS, down, RELEASE], [PRESS, up, RELEASE],
            [PRESS, dict(action="wait", selector="#ready", ms=3001), RELEASE],
            [PRESS, dict(action="wait", selector="#ready", ms=1600),
             dict(action="wait", selector="#ready", ms=1600), RELEASE],
            [PRESS, dict(action="drag", x=10, y=10, toX=60, toY=20, ms=3500), RELEASE],
            [PRESS, RELEASE] * 16,
        ):
            with self.subTest(steps=steps), self.assertRaisesRegex(ValueError, "^(INPUT|LIMIT)$"):
                desktop.validate_plan(plan(steps))
        for key in (None, True, 1, "Meta", "A+B", "Control", "Alt+Tab", " ", "Enter\n"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(plan([{**PRESS, "key": key}, {**RELEASE, "key": key}]))

    def test_real_mouse_keyboard_replay_and_resource_tree(self):
        steps = [
            dict(action="wait", selector="#ready"),
            dict(action="hover", selector="#play"),
            dict(action="click", selector="#play"),
            {**check("#started"), "transition": True},
            check("#ready", False),
            dict(action="drag", x=20, y=110, toX=250, toY=160, ms=200),
            check("#moved"),
            dict(action="wheel", x=50, y=140, deltaY=90),
            check("#scrolled"),
            dict(action="key", key="ArrowRight", ms=150),
            check("#done"),
            dict(action="key", key="r"),
            check("#replayed"),
        ]
        report, frames = observe_desktop(game(), plan(steps))
        self.assertNotIn("geometrySha256", report)
        self.assertEqual((report["ok"], report["accepted"]), (True, False))
        self.assertEqual((report["actions"], report["assertions"]), (6, 6))
        self.assertEqual(report["transitions"], 6)
        self.assertEqual(len(frames), len(steps) + 1)
        self.assertEqual(report["frames"], len(frames))
        self.assertEqual(report["sha256"], [hashlib.sha256(f).hexdigest() for f in frames])
        self.assertTrue(all(f.startswith(b"\x89PNG") for f in frames))
        self.assertGreater(len(set(frames)), 4)
        self.assertNotRegex(json.dumps(report), r"play|ready|static|\.js|maoe.invalid")

    def test_full_hd_and_discrete_pressed_motion(self):
        steps = [
            dict(action="click", x=20, y=20),
            check("#started"),
            dict(action="down", x=20, y=100),
            dict(action="move", x=220, y=150),
            dict(action="move", x=250, y=150),
            dict(action="up"),
            check("#moved"),
        ]
        steps.extend(
            dict(action="key", key=k)
            for k in ("+", "-", "Tab", "Enter", "Escape", "Space", "KeyW", "W", "f", "NumpadAdd")
        )
        report, frames = observe_desktop(game(), plan(steps, (1920, 1080)))
        self.assertEqual(report["actions"], len(steps) - 2)
        self.assertTrue(all(f[16:24] == b"\x00\x00\x07\x80\x00\x00\x04\x38" for f in frames))

    def test_controls_are_bound_before_launch(self):
        for step in (
            {"action": "click", "selector": "button, #other"},
            {"action": "drag", "x": 3, "y": 2, "toX": 10, "toY": 8, "ms": 6001},
            {"action": "click", "x": True, "y": 0},
            {"action": "move", "x": 1366, "y": 20},
            {"action": "down", "x": 2, "y": 3},
            {"action": "up"},
            {"action": "key", "key": "Meta+v"},
            {"action": "key", "key": "hello"},
            {"action": "wait", "selector": "#done", "ms": -1},
            {"action": "assert", "selector": "#x", "visible": 1},
            {"action": "assert", "selector": "#done", "transition": True},
            {"action": "fill", "value": "no"},
        ):
            with self.subTest(step=step), self.assertRaisesRegex(ValueError, "^INPUT$"):
                observe_desktop(game(), plan([step]))
        for path in ("../a.js", "/dir/a", "a\\b.js", "a//b", "a%2fb", "INDEX.HTML"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "^PACKAGE$"):
                observe_desktop({**game(), path: b"no"}, plan([]))

    def test_prefix_opt_in_does_not_expose_frames_after_a_policy_violation(self):
        async def run():
            async with desktop._browser() as browser:
                for body, code in [
                    (b"<textarea></textarea>", "PRIVACY"),
                    (b"<script>throw Error('hidden')</script>", "SCRIPT"),
                ]:
                    with self.subTest(code=code), self.assertRaisesRegex(ValueError, "^"+code+"$"):
                        await desktop._observe(
                            browser, desktop._resources({"index.html": body}),
                            *desktop._validate(plan([check("b")])), evidence=True,
                        )
                report, images = await desktop._observe(
                    browser, desktop._resources({"index.html": b"<b>old</b>"}),
                    *desktop._validate(plan([text_check("b", "next")])), evidence=True,
                )
                self.assertFalse(report["ok"])
                self.assertEqual(report["failedStep"], 1)
                self.assertEqual(report["code"], "TEXT_MISMATCH")
                self.assertEqual(len(images), 1)
                self.assertNotIn("next", json.dumps(report))

        asyncio.run(run())

    def test_text_change_requires_preexisting_visible_node_and_an_input(self):
        click = dict(action="click", selector="button")
        claim = dict(text_check("b", "two"), textTransition=True)
        for bad in [[claim], [click, dict(claim, transition=True)],
                    [click, dict(claim, textTransition=False)],
                    [click, dict(check("b"), textTransition=True)]]:
            with self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(plan(bad))

        async def run():
            async with desktop._browser() as browser:
                for text, event in [
                    ("two", ""), ("one", "b.outerHTML='<b>two</b>'"),
                    ("one", "button.onmouseenter=()=>b.innerText='two'"),
                ]:
                    html = (
                        "<button>go</button><b>"+text+"</b><script>"
                        "const b=document.querySelector('b'),"
                        "button=document.querySelector('button');"
                        "button.onclick=()=>{"+event+"};"
                        + (event if "mouseenter" in event else "") + "</script>"
                    ).encode()
                    report, frames = await desktop._observe(
                        browser, desktop._resources({"index.html": html}),
                        *desktop._validate(plan([click, claim])), evidence=True,
                    )
                    self.assertEqual(report["code"], "TEXT_UNCHANGED")
                    self.assertEqual(report["failedPhase"], "POST_CAPTURE")
                    self.assertEqual((report["textTransitions"], len(frames)), (0, 2))

        asyncio.run(run())

    def test_replacement_is_distinct_from_mutation_and_binds_both_text_values(self):
        click = dict(action="click", selector="button")
        old = hashlib.sha256(b"one").hexdigest()
        claim = dict(text_check("#slot", "two"), replacedFromSha256=old)
        for bad in [[claim], [click, dict(claim, transition=True)],
                    [click, dict(claim, textTransition=True)], [click, dict(claim, selector="b")],
                    [click, dict(claim, replacedFromSha256=claim["textSha256"])],
                    [click, dict(claim, replacedFromSha256=True)],
                    [click, dict(check("#slot"), replacedFromSha256=old)]]:
            with self.assertRaisesRegex(ValueError, "^INPUT$"):
                desktop.validate_plan(plan(bad))

        async def run():
            async with desktop._browser() as browser:
                for event, before in [
                    ("b.textContent='two'", "one"),
                    ("b.outerHTML='<i id=slot>two</i>'", "one"),
                    ("b.outerHTML='<b id=slot class=new>two</b>'", "one"),
                    ("b.parentElement.outerHTML='<div><b id=slot>two</b></div>'", "one"),
                    ("b.outerHTML='<b id=slot>two</b>'", "wrong"),
                    ("b.id='old';b.insertAdjacentHTML('afterend','<b id=slot>two</b>')", "one"),
                ]:
                    html = (
                        "<button>go</button><div><b id=slot>"+before+"</b></div><script>"
                        "const b=document.querySelector('b');"
                        "document.querySelector('button').onclick=()=>{"+event+"}</script>"
                    ).encode()
                    report, frames = await desktop._observe(
                        browser, desktop._resources({"index.html": html}),
                        *desktop._validate(plan([click, claim])), evidence=True,
                    )
                    self.assertEqual(report["code"], "TEXT_UNCHANGED")
                    self.assertEqual((report["textReplacements"], len(frames)), (0, 2))
                    self.assertNotIn(old, json.dumps(report))

        asyncio.run(run())

    def test_violations_never_yield_frames_or_raw_diagnostics(self):
        # Use a fresh offline BrowserContext for each synthetic page. Avoid nine
        # extra cold starts while other suites use Chrome on the same host.
        async def run():
            async with desktop._browser() as browser:
                await asyncio.wait_for(self._rejections(browser), 75)

        asyncio.run(run())

    async def _rejections(self, browser):
        for html, steps, expected in (
            (b"<b>actual</b>", [text_check("b", "wrong")], "TEXT_MISMATCH"),
            (b"<b hidden>same</b>", [text_check("b", "same")], "ASSERTION"),
            (b'<b style="opacity:0">same</b>', [text_check("b", "same")], "ASSERTION"),
            (b"<b>same</b><b hidden>same</b>", [text_check("b", "same")], "AMBIGUOUS"),
            (b'<input type="password">', [text_check("input", "")], "PRIVACY"),
            (b'<input type="button" value="ok">', [text_check("input", "")], "PRIVACY"),
            (
                b'<button>before</button><script>document.querySelector("button").onclick='
                b'e=>{if(e.isTrusted)e.target.textContent="after"}</script>',
                [dict(action="click", selector="button"),
                 dict(text_check("button", "after"), transition=True)],
                "TRANSITION",
            ),
            (
                b'<body><script>onkeydown=()=>{const el=document.createElement("input");'
                b'el.type="password";document.body.append(el);el.remove()}</script></body>',
                [PRESS, RELEASE], "PRIVACY",
            ),
            (
                b'<body><b hidden>earlier change</b><script>onkeydown=()=>{'
                b'document.querySelector("b").hidden=false;'
                b'dispatchEvent(new KeyboardEvent("keyup",{code:"Space"}))}</script></body>',
                [PRESS, RELEASE, {**check("b"), "transition": True}], "TRANSITION",
            ),
            (
                b"<main>no target</main>",
                [PRESS, dict(action="wait", selector="b", ms=3000), RELEASE], "KEY_TIMEOUT",
            ),
            (b'<img src="https://missing.invalid/image.png">', [], "POLICY|SCRIPT"),
            (b'<script>throw new Error("private-data")</script>', [], "SCRIPT"),
            (b'<script>try{open("about:blank")}catch{}</script>', [], "POLICY"),
            (b'<input type="password" value="private-data">', [], "PRIVACY"),
            (b"<b>one</b><b>two</b>", [check("b")], "AMBIGUOUS"),
            (b'<b id="private-data" hidden>test</b>', [check("#private-data")], "ASSERTION"),
            (b"<main>none</main>", [dict(action="wait", selector="b", ms=100)], "WAIT_TIMEOUT"),
            (
                b"<button>already visible</button>",
                [dict(action="click", selector="button"), {**check("button"), "transition": True}],
                "TRANSITION",
            ),
            (
                b'<button>go</button><b hidden>hover only</b><script>'
                b'document.querySelector("button").onmouseenter=()=>'
                b'document.querySelector("b").hidden=false</script>',
                [dict(action="click", selector="button"), {**check("b"), "transition": True}],
                "TRANSITION",
            ),
        ):
            with self.subTest(expected=expected), self.assertRaisesRegex(
                ValueError, "^(" + expected + ")$"
            ):
                await desktop._observe(
                    browser,
                    desktop._resources({"index.html": html}),
                    *desktop._validate(plan(steps)),
                )


if __name__ == "__main__":
    unittest.main()
