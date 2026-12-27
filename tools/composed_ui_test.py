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
            keys = {"ok", "accepted", "code"}
            if "startedInput" in result:
                self.assertIs(type(result["startedInput"]), bool)
                keys.add("startedInput")
            if isinstance(request, dict) and request.get("diagnose") and result["code"] == "SCRIPT":
                keys.add("diagnostic")
            if (
                isinstance(request, dict)
                and request.get("diagnose") is True
                and not request.get("steps")
                and result["code"] == "POLICY"
            ):
                keys.add("diagnostic")
                self.assertEqual(result["diagnostic"].keys(), {"policy"})
                self.assertEqual(
                    result["diagnostic"]["policy"].keys(), {"phase", "reason", "resource", "scope"}
                )
                self.assertIs(result["startedInput"], False)
                self.assertFalse(os.listdir(output or self.output))
            self.assertEqual(result.keys(), keys)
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

    def test_029_validate_claim_before_loading_files_or_browser(self):
        gesture = dict(action="drag", x=90, y=60, midX=150, midY=120, toX=90, toY=180, ms=350)
        claim = dict(
            ready="#ready", metric="#metric", ms=8000, settleMs=15000, trend=["up", "down"]
        )
        plan = dict(dist="0" * 64, entry="index.html", steps=[gesture], claim=claim)

        def validate(payload, ok=False):
            result = subprocess.run(
                [sys.executable, "-IB", str(RUNNER), "--validate-plan"],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                cwd=self.home,
                env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"},
                timeout=5,
            )
            self.assertEqual(result.returncode, 0 if ok else 2)
            self.assertEqual(
                json.loads(result.stdout),
                {"ok": True} if ok else {"ok": False, "code": "INPUT", "accepted": False},
            )

        validate(plan, True)
        validate({**plan, "claim": {**claim, "metricIndex": 0, "gone": [".busy", "#flag"]}}, True)
        for extra in (
            {"diagnose": True},
            {"wait": {"when": "after", "ms": 100}},
            {"statsKey": "__ui_marker"},
            {"steps": []},
            {"steps": [gesture, gesture]},
        ):
            validate({**plan, **extra})
        for extra in (
            {"metric": "#x >> body"},
            {"ready": "ui_marker()"},
            {"ms": 8001},
            {"ms": True},
            {"settleMs": 15001},
            {"trend": ["up"]},
            {"effect": "#y"},
            {"metricIndex": True},
            {"metricIndex": 2},
            {"gone": []},
            {"gone": ["#busy", "#busy"]},
            {"gone": ["a", "b", "c"]},
            {"gone": [".a b"]},
        ):
            validate({**plan, "claim": {**claim, **extra}})
        for extra in ({"midX": 375}, {"midY": False}, {"midX": 90, "midY": 60}):
            validate({**plan, "steps": [{**gesture, **extra}]})
        self.assertEqual(os.listdir(self.output), [])

    def test_029_native_webgl1_fallback_is_explicit_and_observation_only(self):
        self.index.write_text(
            PHONE
            + """<button>check</button><p hidden>result</p><canvas></canvas><script>
            const canvas=document.querySelector('canvas')
            const version=canvas.getContext('webgl2')?2:canvas.getContext('webgl')?1:0
            document.querySelector('button').onclick=e=>{
              if(version===1&&e.isTrusted)document.querySelector('p').hidden=false
            }
            </script>"""
        )
        plan = self.approval({"action": "tap", "selector": "button"})
        claim = dict(ready="button", effect="p", ms=1100)
        self.assertEqual(self.use({**plan, "graphics": "webgl1"}, ok=False)["code"], "INPUT")
        bad = {**plan, "graphics": "unknown", "claim": claim}
        self.assertEqual(self.use(bad, ok=False)["code"], "INPUT")
        real = self.use({**plan, "graphics": "webgl1", "claim": claim})
        self.verify(real, 1)
        self.assertEqual(real["graphics"], "webgl1")
        self.assertIs(real["observationOnly"], True)
        self.assertTrue(real["claim"]["visibleAfter"])

    def test_029_two_real_drags_measure_up_down_up_without_values(self):
        self.index.write_text(
            PHONE
            + """<body style="touch-action:none">
            <b id="reading">938472°C</b>
            <script>
            let rounds=0,corner=false
            addEventListener('touchstart',()=>corner=false)
            addEventListener('touchmove',e=>{
              if(e.isTrusted&&e.touches[0].clientX>135)corner=true
            })
            addEventListener('touchend',e=>{
              if(!e.isTrusted||!corner)return
              reading.textContent='938476°C'
              if(++rounds===1)setTimeout(()=>reading.textContent='938473°C',1100)
            })
            window.readClaim=()=>"OK"
            </script>"""
        )
        step = dict(action="drag", x=80, y=90, midX=160, midY=170, toX=80, toY=250, ms=500)
        request = self.approval(step, step)
        trend = ["up", "down", "up"]
        claim = dict(ready="#reading", metric="#reading", ms=2000, trend=trend, settleMs=3000)
        result = self.use({**request, "claim": claim, "pacedDrag": True})
        self.verify(result, 2)
        self.assertEqual(result["claim"], {"ready": True, "trend": trend})
        self.assertTrue(result["changed"])
        self.assertNotIn("93847", json.dumps(result))
        self.assertNotIn("diagnostic", result)

    def test_029_canvas_gate_two_readings_and_long_idle(self):
        self.index.write_text(
            PHONE
            + """<canvas></canvas><div id="loading">wait</div>
            <div id="failed" hidden>blocked</div>
            <div id="readings"><span>70683</span><span id="value">82715</span></div>
            <script>
            const output=document.querySelector('#value')
            setTimeout(()=>document.querySelector('#loading').remove(),900)
            addEventListener('touchend',e=>{
              if(!e.isTrusted||document.querySelector('#loading'))throw Error('ui_marker')
              output.textContent='82726'
              setTimeout(()=>output.textContent='82717',11600)
            })
            </script>"""
        )
        step = dict(action="drag", x=120, y=20, midX=200, midY=55, toX=120, toY=90, ms=300)
        claim = dict(
            ready="canvas",
            gone=["#loading", "#failed"],
            metric="#readings",
            metricIndex=1,
            ms=3000,
            trend=["up", "down"],
            settleMs=15000,
        )
        result = self.use({**self.approval(step), "claim": claim})
        self.verify(result, 1)
        self.assertEqual(result["claim"], dict(ready=True, trend=["up", "down"]))
        self.assertNotRegex(json.dumps(result["claim"]), r"70683|827|readings|loading|failed")

    def test_029_failed_claim_distinguishes_no_input_from_attempted_input(self):
        step = dict(action="tap", selector="button")
        claim = dict(
            ready="canvas",
            gone=["#waiting"],
            metric="b",
            metricIndex=0,
            ms=750,
            trend=["up", "down"],
            settleMs=900,
        )
        for content, expected, attempted in (
            ('<canvas width="0" style="width:100px"></canvas><b>20/30</b>', "CLAIM_READY", False),
            ('<canvas></canvas><div id="waiting">busy</div><b>20/30</b>', "CLAIM_READY", False),
            ("<canvas></canvas><b>20 <span hidden>30</span></b>", "CLAIM_METRIC", False),
            ("<canvas></canvas><b>20 30 40</b>", "CLAIM_METRIC", False),
            ("<canvas></canvas><b>20 30</b><b>20 30</b>", "CLAIM_AMBIGUOUS", False),
            ("<canvas></canvas><b>20 30</b>", "CLAIM_UP", True),
        ):
            self.index.write_text(PHONE + content + "<button>start</button>")
            result = self.use({**self.approval(step), "claim": claim}, ok=False)
            self.assertEqual(result["code"], expected)
            self.assertIs(result["startedInput"], attempted)
            self.assertEqual(os.listdir(self.output), [])

    def test_029_metric_refuses_mixed_values_spikes_and_no_cooldown(self):
        step = {"action": "tap", "selector": "button"}
        claim = dict(ready="button", metric="b", ms=1100, trend=["up", "down"], settleMs=500)
        for initial, code, expected in (
            ("10 / 11", "", "CLAIM_METRIC"),
            ("10", "b.textContent='12';setTimeout(()=>b.textContent='10',45)", "CLAIM_UP"),
            ("10", "b.textContent='12'", "CLAIM_DOWN"),
        ):
            self.index.write_text(
                PHONE
                + f"""<b id="b">{initial}</b><button>press</button>
            <script>window.readClaim=()=>"OK"
            document.querySelector('button').onclick=()=>{{{code}}}</script>"""
            )
            response = self.use({**self.approval(step), "claim": claim}, ok=False)
            self.assertEqual(response["code"], expected)
            self.assertFalse(os.listdir(self.output))

    def test_029_visible_effect_rejects_preexisting_and_requires_trusted_input(self):
        step = {"action": "tap", "selector": "button"}
        claim = dict(ready="button", effect="#result", ms=450)
        for attr, handler, expected in (
            ("", "", "CLAIM_PRESENT"),
            ("hidden", "", "CLAIM_EFFECT"),
            ("hidden", "result.hidden=false", None),
        ):
            self.index.write_text(
                PHONE
                + f"""<button>press</button><div id="result" {attr}>new</div>
                <script>document.querySelector("button").onclick=()=>{{{handler}}}</script>"""
            )
            response = self.use({**self.approval(step), "claim": claim}, ok=not expected)
            if expected:
                self.assertEqual(response["code"], expected)
                self.assertFalse(os.listdir(self.output))
            else:
                self.verify(response, 1)
                self.assertEqual(
                    response["claim"], dict(ready=True, absentBefore=True, visibleAfter=True)
                )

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
        self.assertTrue(diag["before"]["selector"]["untrusted"])
        for field in ("query", "callback", "node", "width", "height"):
            self.assertEqual(diag["before"]["selector"][field], "UNKNOWN")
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

    def test_029_callback_is_opt_in_and_never_marks_application_success(self):
        self.index.write_text(
            PHONE
            + """<canvas></canvas><button>reload</button><script>
            const probe=window.__maoeCanvasProbe
            probe?.('QUERY',0,0,0)
            probe?.('CALLBACK',2,2,1)
            document.querySelector('button').onclick=()=>{
              probe?.('QUERY',0,0,0);probe?.('CALLBACK',1,1,1)
            }
            </script>"""
        )
        result = self.use(
            {**self.approval({"action": "tap", "selector": "button"}), "diagnose": True}
        )
        self.verify(result, 1)
        self.assertFalse(result["changed"])
        diag = result["diagnostic"]
        self.assertEqual(diag["before"]["canvas"], "SIZED")
        self.assertEqual(
            diag["before"]["selector"],
            dict(
                untrusted=True,
                query="OBSERVED",
                callback="OBSERVED",
                node="ABSENT",
                width="NONPOSITIVE",
                height="POSITIVE",
            ),
        )
        self.assertEqual(diag["after"]["selector"]["node"], "PRESENT")
        self.assertEqual(diag["after"]["contexts"]["webgl2"], [])

    def test_029_script_captures_current_fault_class_without_retry_or_input(self):
        self.index.write_text(
            PHONE
            + """<canvas></canvas><script>
            const canvas=document.querySelector('canvas')
            canvas.getContext('2d')
            canvas.requestAnimationFrame=window.requestAnimationFrame.bind(window)
            Object.defineProperty(canvas,'cancelAnimationFrame',{get(){throw new Error('bad')}})
            __maoeCanvasProbe('QUERY',0,0,0)
            __maoeCanvasProbe('CALLBACK',1,1,1)
            try {canvas.createImage()} catch(e) {console.error('ui_marker: scene init', e)}
            </script>"""
        )
        out = self.use({**self.approval(), "diagnose": True}, ok=False)
        self.assertFalse(out["startedInput"])
        self.assertEqual(out["code"], "SCRIPT")
        diag = out["diagnostic"]
        self.assertEqual(diag["firstScript"]["type"], "CONSOLE_ERROR")
        self.assertEqual(diag["failure"]["contexts"]["2d"], ["OK"])
        self.assertIn("IMAGE_FACTORY", diag["failure"]["faults"])
        self.assertEqual(
            diag["failure"]["methods"],
            {"context": "PRESENT", "animation": "PRESENT", "cancel": "UNKNOWN", "image": "ABSENT"},
        )
        self.assertIn("INIT_LOG", diag["failure"]["appHints"])
        self.assertNotIn("ui_marker", json.dumps(diag))
        self.assertFalse(os.listdir(self.output))

    # Keep the template, request and module in separate byte domains. The non-ASCII
    # prefix makes a character offset wrong even when the shader itself is ASCII.
    FRAGMENT = """// ui_marker
precision highp float;
out vec4 shade;
void main() {
    vec3 tone = vec2(1.0);
    shade = vec4(tone, 1.0);
}
"""

    def fragment_plan(self, body, *, runtime="source", prefix="#version 300 es\n// header\n"):
        self.index.write_text(PHONE + '<canvas></canvas><script src="chunk.js"></script>')
        before = "// 合成字节偏移\nconst source = `".encode()
        raw = body.encode()
        after = r"""`;
        const gl = document.querySelector("canvas").getContext("webgl2")
        const program = gl.createProgram()
        function compile(kind, text) {
            const shader = gl.createShader(kind)
            gl.shaderSource(shader, text)
            gl.compileShader(shader)
            const ok = gl.getShaderParameter(shader, gl.COMPILE_STATUS)
            const log = gl.getShaderInfoLog(shader)
            gl.attachShader(program, shader)
            return {ok, log}
        }
        const stage = compile(gl.VERTEX_SHADER,
          "#version 300 es\nvoid main(){gl_Position=vec4(0.0,0.0,0.0,1.0);}")
        const pixel = compile(gl.FRAGMENT_SHADER, PREFIX + RUNTIME)
        gl.linkProgram(program)
        const linked = gl.getProgramParameter(program, gl.LINK_STATUS)
        if (!stage.ok || !pixel.ok || !linked)
          console.error("ui_marker: ERROR: 0:1: not a driver location", pixel.log)
        """
        module = (
            before
            + raw
            + after.replace("PREFIX", json.dumps(prefix)).replace("RUNTIME", runtime).encode()
        )
        (self.dist / "chunk.js").write_bytes(module)
        return {
            **self.approval(),
            "diagnose": True,
            "fragmentProbe": {
                "module": hashlib.sha256(module).hexdigest(),
                "start": len(before),
                "end": len(before) + len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            },
        }

    def fragment_result(self, request, *, ok=False):
        result = self.use(request, ok=ok)
        if ok:
            self.verify(result, 0)
        else:
            self.assertEqual(result["code"], "SCRIPT")
            self.assertIs(result["startedInput"], False)
            self.assertEqual(os.listdir(self.output), [])
        encoded = json.dumps(result)
        for private in (
            "chunk.js",
            "precision highp",
            "vec3",
            "tone",
            "driver location",
            "ERROR: 0:",
            request["fragmentProbe"]["module"],
            request["fragmentProbe"]["sha256"],
        ):
            self.assertNotIn(private, encoded)
        item = result["diagnostic"]["fragment"]
        self.assertEqual(set(item), {"match", "line", "kind", "link"})
        self.assertIs(type(item["line"]), int)
        return item

    def test_029_material_failed_program_only(self):
        request = self.fragment_plan(
            self.FRAGMENT,
            prefix="#version 300 es\n#define SHADER_TYPE PointsMaterial\n"
            "#define USE_MAP\n#define USE_FOG\n#define SHADER_NAME ui_marker\n",
        )
        del request["fragmentProbe"]
        request["materialProbe"] = True
        result = self.use(request, ok=False)
        self.assertEqual(result["code"], "SCRIPT")
        self.assertFalse(result["startedInput"])
        item = result["diagnostic"]["failure"]["material"]
        self.assertEqual(item["match"], "ONE")
        self.assertIn(item["kind"], ("CONVERSION", "DIMENSION"))
        self.assertEqual(item["family"], "POINTS")
        self.assertTrue(item["glsl300"])
        self.assertEqual(item["features"], ["MAP", "FOG"])
        self.assertEqual(item["statement"], "CONSTRUCTOR")
        self.assertEqual(item["link"], "FAILED")
        for private in ("ui_marker", "PointsMaterial", "tone", "ERROR: 0:", "shaderSource"):
            self.assertNotIn(private, json.dumps(result))
        for patch in (
            {"steps": [{"action": "tap", "x": 1, "y": 1}]},
            {"graphics": "webgl1"},
            {"materialProbe": 1},
            {"fragmentProbe": {}},
            {"diagnose": False},
        ):
            self.assertEqual(self.use({**request, **patch}, ok=False)["code"], "INPUT")

    def test_029_material_multiple_objects_deduplicated_without_source(self):
        request = self.fragment_plan(
            self.FRAGMENT.replace("vec2(1.0)", "mix(vec3(1.),vec2(2.),0.5)"),
            prefix="#version 300 es\n#define SHADER_TYPE MeshBasicMaterial\n",
        )
        script = self.dist / "chunk.js"
        script.write_text(
            script.read_text().replace(
                "gl.linkProgram(program)",
                """
            const other = gl.createShader(gl.FRAGMENT_SHADER)
            gl.shaderSource(other,
             '#version 300 es\\n#define SHADER_TYPE MeshBasicMaterial\\n'+source)
            gl.compileShader(other)
            gl.getShaderInfoLog(other)
            gl.getShaderInfoLog(other)
            gl.linkProgram(program)""",
            )
        )
        request.update(self.approval())
        del request["fragmentProbe"]
        request["materialProbe"] = True
        item = self.use(request, ok=False)["diagnostic"]["failure"]["material"]
        self.assertEqual(item["match"], "MULTIPLE")
        self.assertTrue(item["sameStatement"])
        self.assertEqual([row["builtin"] for row in item["groups"]], ["MIX", "MIX"])
        self.assertEqual([row["count"] for row in item["groups"]], [1, 1])
        self.assertEqual([row["link"] for row in item["groups"]], ["FAILED", "UNKNOWN"])
        decode = runpy.run_path(str(RUNNER))["material_groups"]
        self.assertEqual(decode([1, 65, 0, 65, 0])["groups"][0]["count"], 2)
        for invalid in ([1, 65], [0, 65, 2048], [2, 65, 0], [1, 65, True], [1] + [65, 0] * 17):
            self.assertEqual(decode(invalid), {"match": "UNKNOWN"})

    def test_029_material_overload_and_untrusted_marker(self):
        request = self.fragment_plan(
            self.FRAGMENT.replace("vec2(1.0)", "mix(vec3(1.),vec2(2.),0.5)"),
            prefix="#version 300 es\n#define SHADER_NAME ui_marker\n",
        )
        del request["fragmentProbe"]
        request["materialProbe"] = True
        item = self.use(request, ok=False)["diagnostic"]["failure"]["material"]
        self.assertEqual(item["family"], "UNKNOWN")
        self.assertEqual(item["kind"], "OVERLOAD")
        self.assertEqual(item["symbol"], "BLEND")
        self.assertEqual(item["link"], "FAILED")
        decode = runpy.run_path(str(RUNNER))["material_groups"]
        for bad in (None, {}, "ui_marker", 1, 1 << 25, -1, True, 1 + 4 * 15):
            self.assertEqual(decode(bad), {"match": "UNKNOWN"})
        self.assertEqual(decode(2), {"match": "MULTIPLE"})

    def test_029_fragment_real_driver_reports_template_line_only(self):
        request = self.fragment_plan(self.FRAGMENT)
        item = self.fragment_result(request)
        self.assertEqual(item["match"], "ONE")
        self.assertEqual(item["line"], 5)
        # ANGLE may report the unequal dimensions before the conversion.
        self.assertIn(item["kind"], ("DIMENSION", "CONVERSION", "TYPES"))
        self.assertEqual(item["link"], "FAILED")

    def test_029_fragment_valid_program_remains_observation_only(self):
        request = self.fragment_plan(self.FRAGMENT.replace("vec2", "vec3"))
        request["wait"] = {"when": "before", "ms": 100}
        self.assertEqual(
            self.fragment_result(request, ok=True),
            dict(match="ONE", line=0, kind="UNKNOWN", link="OK"),
        )

    def test_029_fragment_changed_runtime_source_is_not_the_bound_template(self):
        request = self.fragment_plan(
            self.FRAGMENT, runtime="source.replace('ui_marker','different')"
        )
        self.assertEqual(
            self.fragment_result(request),
            dict(match="NONE", line=0, kind="UNKNOWN", link="UNKNOWN"),
        )

    def test_029_fragment_repeated_runtime_source_has_no_trusted_line(self):
        request = self.fragment_plan(self.FRAGMENT, runtime="source + source")
        self.assertEqual(
            self.fragment_result(request),
            dict(match="MULTIPLE", line=0, kind="UNKNOWN", link="UNKNOWN"),
        )

    def test_029_fragment_prefix_fault_does_not_point_into_template(self):
        request = self.fragment_plan(
            self.FRAGMENT.replace("vec2", "vec3"),
            prefix="#version 300 es\nprecision highp float;\nvec3 other = vec2(1.0);\n",
        )
        self.assertEqual(
            self.fragment_result(request), dict(match="ONE", line=0, kind="OUTSIDE", link="FAILED")
        )

    def test_029_fragment_rejects_unbound_bytes_and_duplicate_modules(self):
        request = self.fragment_plan(self.FRAGMENT)
        spec = request["fragmentProbe"]
        for change, code in (
            (dict(module="0" * 64), "FRAGMENT_MODULE"),
            (dict(sha256="0" * 64), "FRAGMENT_BINDING"),
            (dict(start=spec["start"] - 1), "FRAGMENT_BINDING"),
            (dict(end=spec["end"] + 1), "FRAGMENT_BINDING"),
            # Matching substring hash without the surrounding backticks.
            (
                dict(
                    start=spec["start"] + 1,
                    sha256=hashlib.sha256(self.FRAGMENT[1:].encode()).hexdigest(),
                ),
                "FRAGMENT_BINDING",
            ),
        ):
            payload = {**request, "fragmentProbe": {**spec, **change}}
            self.assertEqual(self.use(payload, ok=False)["code"], code)
        module = (self.dist / "chunk.js").read_bytes()
        other = self.dist / "copy.js"
        for duplicate, code in (
            (module, "FRAGMENT_MODULE"),
            (b"// another bundle\n" + module, "FRAGMENT_AMBIGUOUS"),
        ):
            other.write_bytes(duplicate)
            payload = {**request, **self.approval()}
            self.assertEqual(self.use(payload, ok=False)["code"], code)
        other.unlink()
        duplicate = module + b"\nconst another=`" + self.FRAGMENT.encode() + b"`;"
        (self.dist / "chunk.js").write_bytes(duplicate)
        spec["module"] = hashlib.sha256(duplicate).hexdigest()
        self.assertEqual(
            self.use({**request, **self.approval()}, ok=False)["code"], "FRAGMENT_AMBIGUOUS"
        )
        (self.dist / "chunk.js").rename(self.dist / "chunk.json")
        self.assertEqual(
            self.use({**request, **self.approval()}, ok=False)["code"], "FRAGMENT_MODULE"
        )
        self.assertEqual(os.listdir(self.output), [])

    def test_029_fragment_requires_literal_multiline_source(self):
        for body in (
            self.FRAGMENT.replace("\n", "\r\n"),
            self.FRAGMENT.replace("\n", " "),
            self.FRAGMENT.replace("void main", "void other"),
            "#line 42\n" + self.FRAGMENT,
            "// ${1}\n" + self.FRAGMENT,
            "// \\n\n" + self.FRAGMENT,
            "// `\n" + self.FRAGMENT,
            "// \u2028\n" + self.FRAGMENT,
        ):
            request = self.fragment_plan(body)
            self.assertEqual(self.use(request, ok=False)["code"], "FRAGMENT_BINDING")
        self.assertEqual(os.listdir(self.output), [])

    def test_029_fragment_plan_cannot_mix_input_or_arbitrary_sources(self):
        request = self.fragment_plan(self.FRAGMENT)
        spec = request["fragmentProbe"]
        for extra in (
            {"diagnose": False},
            {"steps": [dict(action="tap", x=1, y=2)]},
            {"graphics": "webgl1"},
            {"pacedDrag": True},
            {"extendedTouch": True},
            {"statsKey": "__ui_marker"},
            {"wait": {"when": "after", "ms": 10}},
            {"wait": {"when": "before", "ms": 10, "selector": "canvas"}},
            {"claim": {"ready": "canvas", "effect": "button", "ms": 50}},
            {"fragmentProbe": None},
        ):
            self.assertEqual(self.use({**request, **extra}, ok=False)["code"], "INPUT")
        for change in (
            dict(module="chunk.js"),
            dict(sha256="F" * 64),
            dict(start=True),
            dict(end=1.5),
            dict(start=0),
            dict(end=spec["start"] + 63),
            dict(end=spec["start"] + 65537),
            dict(source="ui_marker"),
            dict(path="../chunk.js"),
        ):
            payload = {**request, "fragmentProbe": {**spec, **change}}
            self.assertEqual(self.use(payload, ok=False)["code"], "INPUT")
        del request["diagnose"]
        self.assertEqual(self.use(request, ok=False)["code"], "INPUT")
        self.assertEqual(os.listdir(self.output), [])

    def test_029_driver_separates_macro_conflicts_from_source_excerpt(self):
        tool = runpy.run_path(str(RUNNER))
        classify = tool["error_group"]
        self.assertEqual(
            classify("shader: macro redefined\n#version 300 es\nprecision highp float;"),
            "SHADER_MACRO",
        )
        self.assertEqual(classify("shader: #version 300 es\ntexture2D"), "SHADER")
        self.assertEqual(classify("shader: invalid version"), "SHADER_VERSION")
        for value in (-1, True, None, 65535, 65536, "ui_marker"):
            self.assertEqual(set(tool["driver_groups"](value).values()), {"UNKNOWN"})
        self.index.write_text(
            PHONE
            + r"""<canvas></canvas><script>
            const gl=document.querySelector('canvas').getContext('webgl2')
            const shader=gl.createShader(gl.FRAGMENT_SHADER)
            gl.shaderSource(shader, "#version 300 es\n#define ui_marker 1.0\n"+
               "#define ui_marker 1.0001\nprecision highp float;\n"+
               "out vec4 color;\nvoid main(){color=vec4(ui_marker);}")
            gl.compileShader(shader)
            if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS) && gl.getShaderInfoLog(shader))
              console.error("shader error #version 300 es")
            </script>"""
        )
        result = self.use({**self.approval(), "diagnose": True}, ok=False)
        self.assertEqual(result["code"], "SCRIPT")
        self.assertFalse(result["startedInput"])
        sample = result["diagnostic"]["failure"]
        self.assertEqual(sample["program"]["compile"], "FAILED")
        self.assertEqual(sample["consoleGroup"], "SHADER")
        self.assertEqual(
            sample["driver"],
            dict(
                vertex="UNKNOWN",
                fragment="MACRO_REDEFINITION",
                program="UNKNOWN",
                unknown="UNKNOWN",
            ),
        )
        self.assertNotIn("ui_marker", json.dumps(result))
        self.assertEqual(os.listdir(self.output), [])

    def test_029_failed_graphics_program_reports_only_bounded_categories(self):
        classify = runpy.run_path(str(RUNNER))["error_group"]
        for text, group in (
            ("WebGLProgram shader error: undeclared identifier", "SHADER_IDENTIFIER"),
            ("Three.WebGLTextures: texture load failed", "TEXTURE"),
            ("WebGL context lost", "GPU_CONTEXT"),
            ("BufferGeometry bad data", "GPU_BUFFER"),
            ("Failed to load resource", "ASSET"),
            ("ui_marker", "OTHER"),
        ):
            self.assertEqual(classify(text), group)
        self.index.write_text(
            PHONE
            + """<canvas></canvas><script>
            const gl=document.querySelector("canvas").getContext("webgl2")
            const shader=gl.createShader(gl.VERTEX_SHADER)
            gl.shaderSource(shader,"ui_marker")
            gl.compileShader(shader)
            const program=gl.createProgram()
            gl.attachShader(program,shader)
            gl.linkProgram(program)
            if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS) &&
               !gl.getProgramParameter(program,gl.LINK_STATUS))
              console.error('WebGLProgram shader syntax error: ui_marker')
            </script>"""
        )
        out = self.use({**self.approval(), "diagnose": True}, ok=False)
        self.assertEqual(out["code"], "SCRIPT")
        self.assertFalse(out["startedInput"])
        sample = out["diagnostic"]["failure"]
        self.assertEqual(set(sample["driver"].values()), {"UNKNOWN"})
        self.assertEqual(sample["consoleGroup"], "SHADER_SYNTAX")
        self.assertEqual(
            sample["program"], {"compile": "FAILED", "link": "FAILED", "validate": "UNKNOWN"}
        )
        self.assertNotIn("ui_marker", json.dumps(sample))
        self.assertFalse(os.listdir(self.output))

    def test_029_csp_categories_are_closed_and_bounded(self):
        tool = runpy.run_path(str(RUNNER))
        classify = tool["csp_group"]
        for message, expected in (
            ("Connecting to 'https://hidden.invalid/img-src' violates connect-src", "CONNECT"),
            ("Refused to connect to ui_marker", "CONNECT"),
            ("Loading the image 'blob:ui_marker' violates img-src", "IMAGE"),
            ("Refused to load the font 'ui_marker'", "FONT"),
            ("Creating a worker from 'blob:ui_marker' violates worker-src", "WORKER"),
            ("Refused to execute inline script because of script-src", "SCRIPT_INLINE"),
            ("Executing inline event handler violates script-src-attr", "SCRIPT_INLINE"),
            ("Evaluating a string as JavaScript violates script-src", "SCRIPT_EVAL"),
            ("'unsafe-eval' is not an allowed source of script", "SCRIPT_EVAL"),
            ("Refused to load the script 'ui_marker' because of script-src-elem", "SCRIPT"),
            ("Applying inline style violates style-src", "OTHER"),
            ("https://hidden.invalid/worker-src/ui_marker", "OTHER"),
            ("x" * 4096 + "img-src", "OTHER"),
            (None, "OTHER"),
        ):
            self.assertEqual(classify(message), expected)
            self.assertIn(expected, tool["CSP_GROUPS"])

    def test_029_first_csp_console_failure_preserves_stop_and_redaction(self):
        # These are strings only. No actual request or script evaluation.
        self.index.write_text(
            PHONE
            + """<script>
            console.error("Refused to evaluate a string as JavaScript because 'unsafe-eval'"
                + " is not an allowed source in the Content Security Policy ui_marker")
            console.error("Refused to load the image https://hidden.invalid/ui_marker")
            </script>"""
        )
        result = self.use({**self.approval(), "diagnose": True}, ok=False)
        self.assertEqual(result["code"], "SCRIPT")
        self.assertIs(result["startedInput"], False)
        diagnostic = result["diagnostic"]
        self.assertEqual(diagnostic["firstScript"]["type"], "CONSOLE_ERROR")
        self.assertIn(diagnostic["firstScript"]["phase"], ("NAVIGATE", "READY"))
        self.assertEqual(diagnostic["failure"]["consoleGroup"], "CSP")
        self.assertEqual(diagnostic["failure"]["cspGroup"], "SCRIPT_EVAL")
        for marker in ("ui_marker", "hidden.invalid", "unsafe-eval", "Refused to"):
            self.assertNotIn(marker, json.dumps(result))
        self.assertEqual(os.listdir(self.output), [])

    def test_029_script_failure_remains_closed_and_never_reads_console_text(self):
        self.index.write_text(
            PHONE
            + """<button>press</button><script>
            document.querySelector('button').onclick=()=>{
              __maoeCanvasProbe('QUERY',0,0,0)
              __maoeCanvasProbe('CALLBACK',1,0,2)
              console.error('ui_marker')
              throw new TypeError('ui_marker')
            }
            </script>"""
        )
        request = {**self.approval({"action": "tap", "selector": "button"}), "diagnose": True}
        result = self.use(request, ok=False)
        self.assertEqual(result["code"], "SCRIPT")
        self.assertIs(result["startedInput"], True)
        diag = result["diagnostic"]
        self.assertEqual(diag["firstScript"], {"phase": "INPUT_ACTION", "type": "CONSOLE_ERROR"})
        self.assertEqual(diag["selector"]["width"], "UNKNOWN")
        self.assertEqual(diag["selector"]["height"], "NONPOSITIVE")
        self.assertEqual(os.listdir(self.output), [])
        self.index.write_text(
            PHONE
            + """<script>
            __maoeCanvasProbe('QUERY',0,0,0)
            __maoeCanvasProbe('CALLBACK',true,42,'ui_marker')
            throw new ReferenceError('ui_marker')
            </script>"""
        )
        response = self.use({**self.approval(), "diagnose": True}, ok=False)
        self.assertIs(response["startedInput"], False)
        failure = response["diagnostic"]
        self.assertEqual(failure["firstScript"]["type"], "REFERENCE_ERROR")
        self.assertIn(failure["firstScript"]["phase"], ("NAVIGATE", "READY"))
        self.assertEqual(failure["selector"]["node"], "UNKNOWN")
        self.assertEqual(os.listdir(self.output), [])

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

    def test_policy_report_has_only_the_first_closed_request_category(self):
        for html, reason, resource, scope in (
            ('<script src="ui_marker.js?hidden"></script>', "MISSING", "SCRIPT", "LOCAL"),
            ('<img src="ui_marker.png">', "MISSING", "IMAGE", "LOCAL"),
            ('<script>fetch("index.html").catch(()=>{})</script>', "HTML", "FETCH", "LOCAL"),
            (
                '<script>fetch("index.html",{method:"POST"}).catch(()=>{})</script>',
                "METHOD",
                "FETCH",
                "LOCAL",
            ),
        ):
            with self.subTest(reason=reason, resource=resource):
                self.index.write_text(PHONE + html)
                response = self.use({**self.approval(), "diagnose": True}, ok=False)
                self.assertEqual(response["code"], "POLICY", response)
                report = response["diagnostic"]["policy"]
                self.assertEqual(
                    (report["reason"], report["resource"], report["scope"]),
                    (reason, resource, scope),
                )
                self.assertIn(report["phase"], ("NAVIGATE", "READY"))
                for marker in ("hidden", "://", "index.html", "__maoe", "ui_marker"):
                    self.assertNotIn(marker, json.dumps(response))

    def test_policy_report_guarded_actions_are_refused_without_input_or_frames(self):
        for script, reason in (
            ('open("ui_marker")', "POPUP"),
            ('new Worker("ui_marker.js")', "WORKER"),
            ('new WebSocket("wss://hidden.invalid/ui_marker")', "SOCKET"),
            ('alert("ui_marker")', "DIALOG"),
            ('location.href="/ui_marker"', "NAVIGATION"),
            (
                'const a=document.createElement("a");a.download="ui_marker";a.href="index.html";'
                "document.body.append(a);a.click()",
                "DOWNLOAD",
            ),
            ('dispatchEvent(new Event("securitypolicyviolation"))', "GUARD"),
        ):
            with self.subTest(reason=reason):
                self.index.write_text(PHONE + "<body><script>try{" + script + "}catch{}</script>")
                response = self.use({**self.approval(), "diagnose": True}, ok=False)
                self.assertEqual(response["code"], "POLICY", response)
                report = response["diagnostic"]["policy"]
                self.assertEqual(report["reason"], reason)
                self.assertNotIn("hidden", json.dumps(response))

    def test_policy_report_only_when_explicit_with_zero_steps(self):
        self.index.write_text(PHONE + '<script src="ui_marker.js"></script>')
        for request in (
            self.approval(),
            {**self.approval({"action": "tap", "selector": "#ui_marker"}), "diagnose": True},
        ):
            response = self.use(request, ok=False)
            self.assertEqual(response["code"], "POLICY", response)
            self.assertFalse(response["startedInput"])
            self.assertNotIn("diagnostic", response)
            self.assertFalse(os.listdir(self.output))

    def test_diagnostic_does_not_overrule_browser_policy(self):
        self.index.write_text(PHONE + '<script>fetch("https://blocked.invalid/ui_marker")</script>')
        request = self.approval()
        self.use({**request, "diagnose": "true"}, ok=False)
        out = self.use({**request, "diagnose": True}, ok=False)
        self.assertEqual(out["code"], "POLICY", out)
        report = out["diagnostic"]["policy"]
        self.assertEqual(report["scope"], "EXTERNAL")
        self.assertIn(report["reason"], ("EXTERNAL", "CSP"))
        self.assertIn(report["resource"], ("FETCH", "CONNECT"))
        self.assertNotIn("blocked.invalid", json.dumps(out))
        self.assertEqual(os.listdir(self.output), [])

    def test_same_document_history_and_ineffective_input(self):
        self.index.write_text(
            PHONE
            + """<p id="inert">display only</p>
          <script>
          if("__maoeCanvasProbe" in window || "__maoeSelectorMask" in window)
            throw Error("ui_marker")
          history.replaceState({}, "", "/pages/current")
          </script>"""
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

    def trace_steps_plan(self):
        # The middle frame stays green across the second touch. On the last
        # real touch the newly visible badge replaces a visually identical
        # one. This separates adjacent-frame change from end-to-end change.
        self.index.write_text(
            PHONE
            + """<style>
            body {margin:0; background:white}
            #tap {width:200px; height:120px; background:navy; touch-action:manipulation;
                  user-select:none; -webkit-tap-highlight-color:transparent}
            .badge {width:100px; height:32px; background:orange}
            </style>
            <div id="tap"></div><div class="badge" id="initial"></div>
            <div class="badge" id="effect" hidden></div>
            <script>
            const target=document.querySelector('#tap')
            let count=0
            target.addEventListener('pointerdown',event=>{
              if(!event.isTrusted||event.pointerType!=='touch')return
              count++
              if(count===1)target.style.background='green'
              if(count===3){
                target.style.background='navy'
                document.querySelector('#initial').hidden=true
                document.querySelector('#effect').hidden=false
              }
            })
            </script>"""
        )
        tap = {"action": "tap", "selector": "#tap"}
        return {
            **self.approval(tap, tap, tap),
            "claim": {"ready": "#tap", "effect": "#effect", "ms": 1200, "gone": ["#busy"]},
            "traceSteps": True,
        }

    def test_029_trace_steps_three_real_taps_bind_each_frame_and_compare_neighbors(self):
        result = self.use(self.trace_steps_plan())
        self.assertIs(result["accepted"], False)
        self.assertTrue(result["loaded"] and result["stable"])
        self.assertEqual(result["actions"], 3)
        self.assertEqual(
            result["claim"], {"ready": True, "absentBefore": True, "visibleAfter": True}
        )
        names = ["before.png", "step-1.png", "step-2.png", "after.png"]
        self.assertEqual(result["screenshots"], [str(self.output / name) for name in names])
        self.assertCountEqual(os.listdir(self.output), names)
        hashes = []
        for name in names:
            path = self.output / name
            self.assertFalse(path.is_symlink())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (375, 812))
            hashes.append(hashlib.sha256(data).hexdigest())
        self.assertNotEqual(hashes[0], hashes[1])
        self.assertEqual(hashes[1], hashes[2])
        self.assertEqual(hashes[0], hashes[3])
        self.assertIs(result["changed"], False)
        self.assertEqual(result["beforeSha256"], hashes[0])
        self.assertEqual(len(result["trace"]), 3)
        for step, row in enumerate(result["trace"], 1):
            self.assertEqual(row.keys(), {"step", "trusted", "changed", "sha256"})
            self.assertIs(type(row["step"]), int)
            self.assertEqual(row["step"], step)
            self.assertIs(row["trusted"], True)
            self.assertIs(row["changed"], hashes[step] != hashes[step - 1])
            self.assertEqual(row["sha256"], hashes[step])

    def test_029_trace_steps_failure_midway_or_after_last_tap_discards_all_frames(self):
        plan = self.trace_steps_plan()
        tap = plan["steps"][0]
        missing = {"action": "tap", "selector": "#ui_marker"}
        for change, code in (
            ({"steps": [tap, missing, tap]}, "INPUT_ACTION_TIMEOUT"),
            ({"claim": {**plan["claim"], "effect": "#ui_marker"}}, "CLAIM_EFFECT"),
        ):
            with self.subTest(code=code):
                result = self.use({**plan, **change}, ok=False)
                self.assertEqual(result["code"], code)
                self.assertIs(result["startedInput"], True)
                for key in ("screenshots", "trace", "beforeSha256"):
                    self.assertNotIn(key, result)
                self.assertEqual(os.listdir(self.output), [])

    def test_029_trace_steps_off_preserves_two_frame_receipt(self):
        plan = self.trace_steps_plan()
        del plan["traceSteps"]
        result = self.use(plan)
        self.verify(result, 3)
        self.assertCountEqual(os.listdir(self.output), ["before.png", "after.png"])
        self.assertNotIn("trace", result)
        self.assertNotIn("beforeSha256", result)

    def test_029_trace_steps_plan_is_closed_to_two_to_six_taps_and_plain_effect(self):
        tool = runpy.run_path(str(RUNNER))
        tap = {"action": "tap", "x": 40, "y": 50}
        claim = {"ready": "#tap", "effect": "#effect", "ms": 1000}
        plan = {
            "dist": "0" * 64,
            "entry": "index.html",
            "steps": [tap, tap],
            "claim": claim,
            "traceSteps": True,
        }

        def validate(request):
            return tool["plan"](json.dumps(request).encode())

        validate(plan)
        validate({**plan, "steps": [tap] * 6, "claim": {**claim, "gone": ["#busy", "#error"]}})
        metric = {
            "ready": "#tap",
            "metric": "#value",
            "trend": ["up", "down", "up"],
            "ms": 1000,
            "settleMs": 1200,
        }
        for change in (
            {"traceSteps": False},
            {"traceSteps": 1},
            {"traceSteps": "true"},
            {"steps": []},
            {"steps": [tap]},
            {"steps": [tap] * 7},
            {"steps": [tap, {"action": "click", "selector": "button"}]},
            {"steps": [tap, {"action": "hold", "x": 20, "y": 50, "ms": 400}]},
            {"steps": [tap, {"action": "drag", "x": 20, "y": 50, "toX": 80, "toY": 70, "ms": 400}]},
            {"claim": metric},
            {"claim": {**claim, "metric": "#value"}},
            {"diagnose": True},
            {"wait": {"when": "before", "ms": 20}},
            {"graphics": "webgl1"},
            {"statsKey": "__ui_marker"},
            {"pacedDrag": True},
            {"extendedTouch": True},
            {"trace": []},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(tool["RefusedError"], "^INPUT$"),
            ):
                validate({**plan, **change})
        with self.assertRaisesRegex(tool["RefusedError"], "^INPUT$"):
            validate({key: value for key, value in plan.items() if key != "claim"})


if __name__ == "__main__":
    unittest.main()
