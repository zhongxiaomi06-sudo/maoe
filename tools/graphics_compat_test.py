"""Four fresh offline Chrome runs. Software WebGL observations only, never device evidence."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().with_name("composed_ui.py")

# No SDK. Two independent program objects exercise the same expression. The
# fixed macro is only a classifier hint and has no effect on the shader math.
PAGE = r"""<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<canvas width="8" height="8"></canvas>
<script>
const [api, modern, extension] = OPTIONS;
const gl = document.querySelector("canvas").getContext(api);
if (!gl) throw Error("context unavailable");
if (extension && !gl.getExtension("OES_standard_derivatives")) throw Error("no extension");
const version = modern ? "#version 300 es\n" : "";
const enable = extension ? "#extension GL_OES_standard_derivatives : enable\n" : "";
const vertex = version + (modern ? "in" : "attribute") +
    " vec2 p;\nvoid main(){gl_Position=vec4(p,0.0,1.0);}";
const fragment = version + enable + "#define SHADER_TYPE MeshStandardMaterial\n" +
    "precision highp float;\n" + (modern ? "out vec4 shade;\n" : "") +
    "void main(){\n" +
    "float m = min(abs(dFdx(gl_FragCoord.x)), abs(dFdy(gl_FragCoord.y)));\n" +
    (modern ? "shade" : "gl_FragColor") + " = vec4(m,0.0,0.0,1.0);\n}\n";
gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 3,-1, -1,3]), gl.STATIC_DRAW);
gl.enableVertexAttribArray(0);
gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
function render() {
    const program = gl.createProgram();
    function attach(type, text) {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, text);
        gl.compileShader(shader);
        const ok = gl.getShaderParameter(shader, gl.COMPILE_STATUS);
        gl.getShaderInfoLog(shader);
        gl.attachShader(program, shader);
        return ok;
    }
    const v = attach(gl.VERTEX_SHADER, vertex);
    const f = attach(gl.FRAGMENT_SHADER, fragment);
    gl.bindAttribLocation(program,0,"p");
    gl.linkProgram(program);
    const linked = gl.getProgramParameter(program,gl.LINK_STATUS);
    if (!v || !f || !linked) return false;
    gl.useProgram(program);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawArrays(gl.TRIANGLES,0,3);
    const pixel = new Uint8Array(4);
    gl.readPixels(3,3,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
    if (gl.getError() !== gl.NO_ERROR || pixel[0] !== 255 || pixel[1] !== 0 ||
        pixel[2] !== 0 || pixel[3] !== 255) throw Error("readback mismatch");
    return true;
}
const first = render(), second = render();
if (!first || !second) console.error("shader link failure");
</script>"""


class GraphicsCompatibility(unittest.TestCase):
    def observe(self, api, modern=False, extension=False):
        # Fresh profile and real browser process per case, no shared WebGL state.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            dist, shots = home / "dist", home / "shots"
            dist.mkdir(mode=0o700)
            shots.mkdir(mode=0o700)
            options = json.dumps([api, modern, extension])
            (dist / "index.html").write_text(PAGE.replace("OPTIONS", options), encoding="utf-8")

            def run(*args, request=None):
                proc = subprocess.run(
                    [sys.executable, "-IB", str(RUNNER), str(dist), *args],
                    input=json.dumps(request),
                    text=True,
                    capture_output=True,
                    timeout=70,
                    cwd=home,
                    env=dict(HOME=str(home), TMPDIR=str(home), PATH="/usr/bin:/bin"),
                )
                self.assertEqual(proc.stderr, "")
                result = json.loads(proc.stdout)
                self.assertEqual(proc.returncode, 0 if result["ok"] else 2)
                return result

            snap = run()
            self.assertTrue(snap["ok"])
            plan = dict(
                dist=snap["dist"], entry="index.html", steps=[], diagnose=True, materialProbe=True
            )
            result = run(str(shots), request=plan)
            self.assertIs(result["accepted"], False)
            print(
                api,
                "ES300" if modern else "ES100",
                "OES" if extension else "no extension",
                result.get("code", "loaded"),
                flush=True,
            )
            diag = result["diagnostic"]
            state = diag["after" if result["ok"] else "failure"]
            self.assertEqual(state["contexts"][api], ["OK"])
            if result["ok"]:
                self.assertEqual(result["actions"], 0)
                self.assertTrue(result["loaded"] and result["stable"])
                self.assertEqual({p.name for p in shots.iterdir()}, {"before.png", "after.png"})
                print("  both programs linked and passed pixel readback", flush=True)
            else:
                self.assertEqual(result["code"], "SCRIPT")
                self.assertIs(result["startedInput"], False)
                self.assertFalse(os.listdir(shots))
                material = state["material"]
                print("  program", state["program"], "material", material, flush=True)
                self.assertEqual(state["program"]["link"], "FAILED")
                self.assertEqual(material["match"], "MULTIPLE")
                self.assertTrue(material["sameStatement"])
                self.assertEqual(len(material["groups"]), 1)
                group = material["groups"][0]
                self.assertEqual(group["count"], 2)
                self.assertEqual(group["family"], "STANDARD")
                self.assertEqual(group["kind"], "OVERLOAD")
                self.assertEqual(group["statement"], "MATH")
                self.assertEqual(group["symbol"], "DERIVATIVE")
                self.assertIs(group["glsl300"], modern)
                self.assertEqual(group["link"], "FAILED")
            return result["ok"]

    def test_webgl2_implicit_100(self):
        self.assertFalse(self.observe("webgl2"))

    def test_webgl1_implicit_100_without_extension(self):
        self.assertFalse(self.observe("webgl"))

    def test_webgl1_implicit_100_with_extension(self):
        self.assertTrue(self.observe("webgl", extension=True))

    def test_webgl2_explicit_300(self):
        self.assertTrue(self.observe("webgl2", modern=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
