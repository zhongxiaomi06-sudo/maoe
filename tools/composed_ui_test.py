"""Offline synthetic regression. Run with /opt/homebrew/bin/python3 -IB."""

import hashlib
import json
import os
import runpy
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().with_name("composed_ui.py")
PHONE = '<meta name="viewport" content="width=device-width,initial-scale=1">'


class OfflineUI(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name).resolve()
        self.dist = self.home / "dist"
        self.output = self.home / "shots"
        self.dist.mkdir(mode=0o700)
        self.output.mkdir(mode=0o700)
        self.index = self.dist / "index.html"
        self.index.write_text(PHONE + "<p>ui_marker</p>")

    def use(self, request=None, *, ok=True, root=None, output=None):
        command = [sys.executable, "-IB", str(RUNNER), str(root or self.dist)]
        if request is not None:
            command.append(str(output or self.output))
        data = request if isinstance(request, str) else json.dumps(request)
        completed = subprocess.run(
            command,
            cwd=self.home,
            text=True,
            input=data,
            capture_output=True,
            env={"HOME": str(self.home), "TMPDIR": str(self.home), "PATH": "/usr/bin:/bin"},
            timeout=65,
        )
        self.assertEqual(completed.stderr, "")
        self.assertNotIn("ui_marker", completed.stdout)
        result = json.loads(completed.stdout)
        self.assertEqual(result["ok"], ok, result)
        self.assertEqual(completed.returncode, 0 if ok else 2)
        if not ok:
            self.assertEqual(result.keys(), {"ok", "accepted", "code"})
            self.assertFalse(result["accepted"])
        return result

    def approval(self, *steps):
        return {"dist": self.use()["dist"], "entry": "index.html", "steps": steps}

    def verify(self, result, actions):
        self.assertFalse(result["accepted"])
        self.assertTrue(result["loaded"])
        self.assertTrue(result["stable"])
        self.assertEqual(result["actions"], actions)
        self.assertEqual(len(result["screenshots"]), 2)
        for name, raw in zip(("before.png", "after.png"), result["screenshots"], strict=True):
            path = Path(raw)
            self.assertEqual(path, self.output / name)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (375, 812))

    def test_manifest_and_drift(self):
        snapshot = self.use()
        hash_ = hashlib.sha256(self.index.read_bytes()).hexdigest()
        manifest = '[{"path":"index.html","hash":"' + hash_ + '"}]'
        self.assertEqual(snapshot["dist"], hashlib.sha256(manifest.encode()).hexdigest())
        request = self.approval()
        (self.dist / "chunk.js").write_text("console.log('unused')")
        self.assertEqual(self.use(request, ok=False)["code"], "STALE")
        self.assertEqual(list(self.output.iterdir()), [])

    def test_reject_links_and_non_private_paths_without_following(self):
        outside = self.home / "outside.js"
        outside.write_text("ui_marker")
        linked = self.dist / "linked.js"
        linked.symlink_to(outside)
        self.use(ok=False)
        linked.unlink()
        linked.hardlink_to(outside)
        self.use(ok=False)
        linked.unlink()
        indirect = self.home / "alias"
        indirect.symlink_to(self.dist)
        self.use(root=indirect, ok=False)
        request = self.approval()
        self.use(request, output=indirect, ok=False)
        self.use(request, output=self.dist, ok=False)
        self.output.chmod(0o755)
        self.use(request, ok=False)
        self.output.chmod(0o700)
        (self.output / "before.png").hardlink_to(outside)
        self.use(request, ok=False)
        self.assertEqual(outside.read_text(), "ui_marker")
        self.dist.chmod(0o755)
        self.use(ok=False)

    def test_closed_plan(self):
        request = self.approval()
        for invalid in [
            '{"dist":"a","dist":"b","entry":"index.html","steps":[]}',
            {**request, "accepted": True},
            {**request, "entry": "../index.html"},
            {**request, "entry": "index.html#javascript:alert()"},
            {**request, "steps": [{"action": "eval", "selector": "#ui_marker"}]},
            {**request, "steps": [{"action": "tap", "x": True, "y": 11}]},
            {**request, "steps": [{"action": "tap", "x": 375, "y": 18}]},
            {**request, "steps": [{"action": "click", "selector": "a >> text=foo"}]},
            {**request, "steps": [{"action": "click", "selector": ".x", "ok": True}]},
        ]:
            self.use(invalid, ok=False)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_real_inputs_with_relative_resources(self):
        (self.dist / "static").mkdir(mode=0o700)
        (self.dist / "static" / "theme.css").write_text(
            "button { position:absolute;left:0;top:0;width:160px;height:80px }"
        )
        (self.dist / "static" / "app.mjs").write_text("""
            const button=document.querySelector("button")
            const config=await (await fetch("./config.json?v=1")).json()
            if(location.hash!=="#/pages/home")throw Error("ui_marker")
            button.onclick=()=>button.textContent+=config.next
        """)
        (self.dist / "config.json").write_text('{"next":"yes"}')
        self.index.write_text(
            PHONE + '<link rel="stylesheet" href="./static/theme.css">'
            '<button id="start">Start</button>'
            '<script type="module" src="./static/app.mjs"></script>'
        )
        request = self.approval(
            {"action": "tap", "x": 70, "y": 40},
            {"action": "click", "selector": "#start"},
        )
        request["entry"] += "#/pages/home"
        result = self.use(request)
        self.verify(result, 2)
        self.assertTrue(result["changed"])
        self.assertNotIn("stats", result)
        self.assertNotIn("stepTimings", result)
        self.use(request, ok=False)

    def test_webgl_animating_page_cannot_self_accept(self):
        self.index.write_text(
            PHONE
            + """<canvas id="stage"></canvas><script>
            const gl=stage.getContext("webgl")
            if(!gl)throw Error("ui_marker")
            function paint(time){
              gl.clearColor((time%10000)/10000,.2,.6,1)
              gl.clear(gl.COLOR_BUFFER_BIT)
              requestAnimationFrame(paint)
            }
            requestAnimationFrame(paint)
            window.accepted=true; window.actions=99
            window.readObservation=()=>({taps:100,clicks:100})
        </script>"""
        )
        self.verify(self.use(self.approval()), 0)

    def test_diagnostics_distinguish_webgl_from_caught_startup_errors(self):
        self.index.write_text(
            PHONE
            + """<canvas id="stage"></canvas><button>again</button><script>
            try { throw new TypeError("getContext is not a function ui_marker") } catch {}
            try { stage.createImage() } catch {}
            try { stage.requestAnimationFrame(()=>{}) } catch {}
            console.warn("scene initialization ui_marker",{node:false,width:0,height:42})
            document.querySelector("button").onclick=()=>stage.getContext("webgl2")
            </script>"""
        )
        request = self.approval({"action": "tap", "selector": "button"})
        result = self.use({**request, "diagnose": True})
        self.verify(result, 1)
        diag = result["diagnostic"]
        self.assertTrue(diag["webgl"] and diag["webgl2"])
        self.assertFalse(diag["limited"])
        self.assertEqual(diag["before"]["canvas"], "SIZED")
        self.assertIn("CANVAS_METHOD", diag["before"]["faults"])
        self.assertIn("IMAGE_FACTORY", diag["before"]["faults"])
        self.assertIn("ANIMATION_FRAME", diag["before"]["faults"])
        self.assertEqual(diag["before"]["contexts"]["webgl2"], [])
        self.assertEqual(diag["after"]["contexts"]["webgl2"], ["OK"])
        for hint in (
            "GRAPHICS_LOG",
            "INIT_LOG",
            "NODE_FALSE",
            "WIDTH_NONPOSITIVE",
            "HEIGHT_POSITIVE",
        ):
            self.assertIn(hint, diag["before"]["appHints"])

    def test_trusted_touch_and_hold_with_midway_visibility(self):
        self.index.write_text(
            PHONE
            + """<body style="touch-action:none"><button>start</button><script>
            const b=document.querySelector('button')
            let motion=false,start=0
            b.onclick=()=>setTimeout(()=>b.id='ready',1200)
            addEventListener('touchstart',e=>{start=e.timeStamp})
            addEventListener('touchmove',e=>{if(e.isTrusted)motion=true})
            addEventListener('touchend',e=>{
              if(!e.isTrusted)return
              if(b.id==='ready' && motion)b.id='dragged'
              else if(b.id==='dragged' && e.timeStamp-start>=350)b.id='held'
            })
            </script>"""
        )
        request = self.approval(
            {"action": "tap", "selector": "button"},
            {"action": "drag", "x": 100, "y": 210, "toX": 250, "toY": 190, "ms": 390},
            {"action": "hold", "x": 220, "y": 180, "ms": 510},
            {"action": "tap", "selector": "#held"},
        )
        request["wait"] = {"when": "afterStep", "step": 1, "ms": 4500, "selector": "#ready"}
        result = self.use(request)
        self.verify(result, 4)
        self.assertEqual(result["wait"]["step"], 1)
        self.assertEqual(result["wait"]["state"], "VISIBLE")

    def test_out_of_bounds_and_unbounded_touch_never_run(self):
        drag = dict(action="drag", x=120, y=140, toX=200, toY=310, ms=2100)
        request = self.approval(drag)
        for change in ({"toX": 375}, {"x": -1}, {"toY": True}, {"ms": 3001}, {"ms": 0}):
            self.use({**request, "steps": [{**drag, **change}]}, ok=False)
        self.use({**request, "steps": [drag] * 3}, ok=False)
        self.use({**request, "wait": {"when": "afterStep", "step": 1, "ms": 120}}, ok=False)
        self.assertFalse(os.listdir(self.output))

    def test_stats_and_extended_touch_have_separate_closed_inputs(self):
        runner = runpy.run_path(str(RUNNER))
        request = self.approval()
        hold = {"action": "hold", "x": 20, "y": 30, "ms": 6000}

        def parse(**values):
            return runner["plan"](json.dumps({**request, **values}).encode())

        for bad in (
            False,
            1,
            None,
            {},
            [],
            "",
            "window",
            "_state",
            "__",
            "__9",
            "__foo.bar",
            "__ui_marker()",
            "__ui_marker['stats']",
            "__foo/other",
            "__foo\n",
            "__树",
            "__proto__",
            "__constructor",
            "__defineGetter__",
            "__lookupSetter__",
            "__maoeDenied",
            "__maoeReadAppStats",
            "__PLAYWRIGHT__binding__",
            "__localStorage",
            "__token",
            "__" + "a" * 63,
        ):
            with self.subTest(name=bad), self.assertRaises(runner["RefusedError"]):
                parse(statsKey=bad)
        for bad in (False, 1, None, {}, "true"):
            with self.assertRaises(runner["RefusedError"]):
                parse(extendedTouch=bad)
        for params in (
            {"statsKey": "__ui_marker", "steps": [hold]},
            {"extendedTouch": True, "steps": [{**hold, "ms": 6001}]},
            {"extendedTouch": True, "steps": [hold, hold, {**hold, "ms": 100}]},
            {"extendedTouch": True, "steps": [{**hold, "ms": 99}]},
            {"extendedTouch": True, "steps": [{**hold, "ms": 500.0}]},
            {"extendedTouch": True, "steps": [{**hold, "x": 900}]},
            {"extendedTouch": True, "steps": [{**hold, "ms": 100}] * 9},
            {"statsKey": "__ui_marker", "stats": True},
        ):
            with self.assertRaises(runner["RefusedError"]):
                parse(**params)
        parse(extendedTouch=True, steps=[hold, hold])
        parse(statsKey="__" + "a" * 62, steps=[{**hold, "ms": 3000}] * 2)

    def test_paced_drag_skips_late_samples_but_never_rewrites_touch_timestamps(self):
        import asyncio
        import runpy
        from types import SimpleNamespace

        runner = runpy.run_path(str(RUNNER))
        gesture = dict(action="drag", x=30, y=20, toX=150, toY=260, ms=2900)

        class SlowSession:
            def __init__(self):
                self.clock = 0.0
                self.events = []

            async def send(self, method, payload):
                self.events.append(payload)
                self.clock += 0.09

            async def sleep(self, seconds):
                self.clock += seconds

        def trace(paced):
            session = SlowSession()
            loop = SimpleNamespace(time=lambda: session.clock)
            touch = runner["touch"]
            touch.__globals__["asyncio"] = SimpleNamespace(
                sleep=session.sleep, get_running_loop=lambda: loop
            )
            sent = asyncio.run(touch(session, gesture, paced=paced))
            self.assertEqual(session.events[0]["type"], "touchStart")
            self.assertEqual(session.events[-1]["type"], "touchEnd")
            moves = [row["touchPoints"][0] for row in session.events[1:-1]]
            self.assertEqual(moves[-1], {"x": 150, "y": 260, "id": 0})
            self.assertTrue(all(a["x"] < b["x"] for a, b in zip(moves, moves[1:])))
            self.assertTrue(all(set(e) == {"touchPoints", "type"} for e in session.events))
            self.assertEqual(sent, len(moves))
            return session.clock, sent

        fixed, full = trace(False)
        paced, count = trace(True)
        self.assertEqual(full, 60)
        self.assertLess(count, full)
        self.assertGreater(fixed, 5.5)
        self.assertGreaterEqual(paced, 2.9)
        self.assertLess(paced, 3.2)

    def test_real_paced_drag_uses_trusted_browser_duration_and_stays_bounded(self):
        self.index.write_text(PHONE + '<body style="touch-action:none"></body>')
        step = dict(action="drag", x=110, y=210, toX=270, toY=410, ms=800)
        request = self.approval(step)
        self.use({**request, "pacedDrag": 1}, ok=False)
        self.use({**request, "pacedDrag": True, "steps": [{**step, "ms": 3001}]}, ok=False)
        result = self.use({**request, "pacedDrag": True})
        self.verify(result, 1)
        row = result["stepTimings"][0]
        self.assertEqual(row["requestedMs"], 800)
        self.assertGreater(row["touchMs"], 0)
        self.assertGreater(row["trustedMoves"], 0)
        self.assertEqual(row["sentMoves"] + row["skippedMoves"], 24)
        self.assertNotIn("stats", result)

    def test_real_extended_touch_with_per_step_stats_and_timing(self):
        self.index.write_text(
            PHONE
            + """<body style="touch-action:none"><button>step</button><script>
            let count=0, began=0
            addEventListener('touchstart',e=>{began=e.timeStamp})
            addEventListener('touchend',e=>{
              if(e.isTrusted && e.timeStamp-began>5500)count++
            })
            window.__ui_marker={scale:2,stats(){
              return {depth:count*this.scale,edits:count,queue:0,meshes:14,
                fps:45.5,broke:false,extra:'ui_marker',accepted:true,actions:100}
            }}
            </script>"""
        )
        request = self.approval(
            {"action": "hold", "x": 190, "y": 200, "ms": 6000},
            {"action": "drag", "x": 50, "y": 230, "toX": 210, "toY": 340, "ms": 6000},
            {"action": "tap", "selector": "button"},
        )
        result = self.use({**request, "extendedTouch": True, "statsKey": "__ui_marker"})
        self.verify(result, 3)

        def sample(n):
            return dict(depth=2 * n, edits=n, queue=0, meshes=14, fps=45.5, broke=False)

        self.assertEqual(
            result["stats"],
            dict(
                untrusted=True,
                before=sample(0),
                steps=[sample(1), sample(2), sample(2)],
                after=sample(2),
            ),
        )
        for number, row in enumerate(result["stepTimings"], 1):
            self.assertEqual(row["step"], number)
            self.assertEqual(row["action"], ("hold", "drag", "tap")[number - 1])
            self.assertIs(type(row["elapsedMs"]), int)
            if number < 3:
                self.assertEqual(row["requestedMs"], 6000)
                self.assertGreaterEqual(row["elapsedMs"], 5900)
            else:
                self.assertNotIn("requestedMs", row)
        self.assertEqual(len(result["stepTimings"]), 3)

    def test_extended_touch_alone_never_arms_stats(self):
        self.index.write_text(
            PHONE
            + """<button>step</button><script>
            if(typeof __maoeReadAppStats!=='undefined')throw Error('ui_marker')
            window.__ui_marker={stats(){for(;;){}}}
            </script>"""
        )
        request = self.approval({"action": "click", "selector": "button"})
        result = self.use({**request, "extendedTouch": True})
        self.verify(result, 1)
        self.assertNotIn("stats", result)
        self.assertEqual(result["stepTimings"][0]["action"], "click")

    def test_missing_accessors_inherited_properties_and_hostile_values(self):
        self.index.write_text(
            PHONE
            + """<button>next</button><script>
            let step=0
            const valid={stats(){return {depth:42}}}
            // Construct the hostile values outside the read. Chrome can reject
            // creating accessors outright before the field filter runs.
            const mixed={
              __proto__:{edits:1},get depth(){return 10},queue:'3',meshes:Infinity,
              fps:1e200,broke:false,toJSON(){return {edits:55}}
            }
            const invalid={
              depth:-0.01,edits:{valueOf(){return 1}},queue:NaN,meshes:2**53,
              fps:3n,broke:'ui_marker'
            }
            const expose=value=>Object.defineProperty(window,'__ui_marker',{
              configurable:true,value
            })
            document.querySelector('button').onclick=()=>{
              switch(++step){
                case 1: Object.defineProperty(window,'__ui_marker',{
                  configurable:true,get(){return valid}
                });break
                case 2: expose(Object.create(valid));break
                case 3: expose({get stats(){return valid.stats}});break
                case 4: expose({stats(){return mixed}});break
                case 5: expose({stats(){return invalid}});break
                case 6: expose({stats(){throw Error("ui_marker")}});break
                case 7: expose({stats(){return Promise.resolve({depth:1})}});break
                case 8: expose({stats(){return {depth:4,queue:true,broke:2}}});break
              }
            }
            </script>"""
        )
        request = self.approval(*[{"action": "tap", "selector": "button"}] * 8)
        result = self.use({**request, "statsKey": "__ui_marker"})
        self.verify(result, 8)
        self.assertIsNone(result["stats"]["before"])
        last = {"depth": 4, "queue": True, "broke": 2}
        self.assertEqual(
            result["stats"]["steps"], [None] * 3 + [{"broke": False}] + [None] * 3 + [last]
        )
        self.assertEqual(result["stats"]["after"], last)

    def test_stats_cannot_write_app_state_and_do_not_replace_browser_diagnostics(self):
        self.index.write_text(
            PHONE
            + """<p>same</p><script>
            let n=0
            window.__ui_marker={stats(){
              n++
              document.querySelector('p').textContent='different'
              return {edits:n}
            }}
            </script>"""
        )
        result = self.use({**self.approval(), "statsKey": "__ui_marker", "diagnose": True})
        self.verify(result, 0)
        self.assertFalse(result["changed"])
        self.assertEqual(result["stats"], dict(untrusted=True, before=None, after=None, steps=[]))
        self.assertEqual(result["stepTimings"], [])
        self.assertEqual(result["diagnostic"]["before"]["canvas"], "NONE")

    def test_stats_probe_remains_under_policy_and_has_a_deadline(self):
        self.index.write_text(
            PHONE
            + """<button>act</button><script>
            window.__ui_marker={stats(){return {edits:1}}}
            document.querySelector('button').onclick=()=>setTimeout(()=>{
              try{open("about:blank")}catch{}
            },550)
            </script>"""
        )
        request = self.approval({"action": "tap", "selector": "button"})
        self.assertEqual(
            self.use({**request, "statsKey": "__ui_marker"}, ok=False)["code"], "POLICY"
        )
        self.assertFalse(os.listdir(self.output))
        self.index.write_text(PHONE + "<script>window.__ui_marker={stats(){for(;;){}}}</script>")
        result = self.use({**self.approval(), "statsKey": "__ui_marker"}, ok=False)
        self.assertEqual(result["code"], "STATS_TIMEOUT")
        self.assertFalse(os.listdir(self.output))

    def test_action_failure_and_close_timeouts_are_distinct(self):
        import asyncio

        runner = runpy.run_path(str(RUNNER))

        class Slow:
            async def close(self):
                raise TimeoutError("ui_marker")

        async def close_only():
            await runner["shutdown"](Slow(), "BROWSER_CLOSE")

        async def policy_first():
            try:
                raise runner["RefusedError"]("POLICY")
            finally:
                await runner["shutdown"](Slow(), "CONTEXT_CLOSE")

        with self.assertRaisesRegex(runner["RefusedError"], "^BROWSER_CLOSE_TIMEOUT$"):
            asyncio.run(close_only())
        with self.assertRaisesRegex(runner["RefusedError"], "^BROWSER_CLOSE_TIMEOUT$"):
            asyncio.run(runner["shutdown"](Slow(), "BROWSER_CLOSE", budget=0))
        with self.assertRaisesRegex(runner["RefusedError"], "^POLICY$"):
            asyncio.run(policy_first())
        request = self.approval({"action": "tap", "selector": "#absent"})
        self.assertEqual(self.use(request, ok=False)["code"], "INPUT_ACTION_TIMEOUT")

    def test_bounded_wait_records_real_visibility_without_exposing_selector(self):
        self.index.write_text(
            PHONE
            + """<button>start</button><div id="finished" hidden>done</div><script>
            document.querySelector('button').onclick=()=>setTimeout(()=>{
              document.querySelector('div').hidden=false
            },1100)
            </script>"""
        )
        request = self.approval({"action": "tap", "selector": "button"})
        wait = {"when": "after", "ms": 5000, "selector": "#finished"}
        result = self.use({**request, "wait": wait})
        self.verify(result, 1)
        self.assertEqual(result["wait"]["state"], "VISIBLE")
        self.assertNotIn("selector", result["wait"])
        self.assertTrue(result["changed"])

    def test_wait_limit_rejects_overrides_and_preserves_timeout_evidence(self):
        request = self.approval()
        wait = {"when": "after", "ms": 110, "selector": "#notPresent"}
        for change in ({"ms": 15001}, {"ms": True}, {"selector": "a >> b"}, {"until": "js"}):
            self.use({**request, "wait": {**wait, **change}}, ok=False)
        result = self.use({**request, "wait": wait})
        self.verify(result, 0)
        self.assertEqual(result["wait"]["state"], "TIMEOUT")
        self.assertGreaterEqual(result["wait"]["elapsedMs"], 100)

    def test_missing_readiness_stops_before_any_dependent_input(self):
        self.index.write_text(PHONE + '<button id="start">start</button>')
        step = {"action": "tap", "selector": "#start"}
        # The absent second target would time out as INPUT_ACTION_TIMEOUT
        # if the readiness gate were ever skipped.
        absent = {"action": "tap", "selector": "#absent"}
        for steps, phase in [
            ([absent], {"when": "before"}),
            ([step, absent], {"when": "afterStep", "step": 1}),
        ]:
            request = self.approval(*steps)
            request["wait"] = {**phase, "ms": 150, "selector": "#notReady"}
            self.assertEqual(self.use(request, ok=False)["code"], "WAIT_TIMEOUT")
            self.assertEqual(os.listdir(self.output), [])

    def test_diagnostic_does_not_overrule_browser_policy(self):
        self.index.write_text(PHONE + '<script>fetch("https://blocked.invalid/ui_marker")</script>')
        request = self.approval()
        self.use({**request, "diagnose": "true"}, ok=False)
        self.use({**request, "diagnose": True}, ok=False)
        self.assertEqual(os.listdir(self.output), [])

    def test_same_document_history_and_ineffective_input(self):
        self.index.write_text(
            PHONE
            + """<p id="inert">display only</p>
          <script>history.replaceState({}, "", "/pages/current")</script>"""
        )
        request = self.approval({"action": "tap", "selector": "#inert"})
        result = self.use({**request, "wait": {"when": "before", "ms": 250}})
        self.assertEqual(result["wait"]["state"], "ELAPSED")
        self.assertGreaterEqual(result["wait"]["elapsedMs"], 240)
        self.verify(result, 1)
        self.assertNotIn("diagnostic", result)

    def test_failed_resources_and_external_operations_are_not_saved(self):
        for content in [
            '<script src="./missing.js"></script>',
            '<script>fetch("https://blocked.invalid/ui_marker").catch(()=>{})</script>',
            '<script>fetch("file:///ui_marker").catch(()=>{})</script>',
            '<script>try{new WebSocket("wss://blocked.invalid")}catch{}</script>',
            '<script>throw Error("ui_marker")</script>',
            '<script>open("about:blank")</script>',
            '<script>location.href="https://blocked.invalid/ui_marker"</script>',
            '<a download="ui_marker" href="./index.html" id="dl">x</a><script>dl.click()</script>',
        ]:
            with self.subTest(case=content[:10]):
                self.index.write_text(PHONE + content)
                self.use(self.approval(), ok=False)
                self.assertEqual(os.listdir(self.output), [])


if __name__ == "__main__":
    unittest.main()
