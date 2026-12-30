"""Offline desktop surface integration using an in-memory synthetic renderer."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_stage as stage  # noqa: E402

SURFACE = dict(
    width=390, height=844, entry="mount", down="down", move="move", up="up",
    cancel="cancel", dispose="dispose", read="readValue", access="method",
)
NOTICE = b"Copyright Example Authors. Synthetic license text for the local surface integration."
FACTORY = b"""
let active=false, serial=0;
exports.createViewer=function(){
    if(active) throw new Error('DUPLICATE_VIEWER');
    active=true;
    const generation=++serial;
    return {generation,dispose(){
        if(!active || generation!==serial) throw new Error('STALE_VIEWER');
        active=false;
    }};
};
"""
CORE = b"export const advance=(score:number, generation:number)=>score+generation;"
SCENE = b"""
import {advance} from "./core";
let active=false, serial=0;
export function mount(namespace, {node,width,height,left,top,pixelRatio}){
    if(active || namespace.generation!==++serial) throw new Error('DUPLICATE_MOUNT');
    active=true;
    const generation=serial;
    const rect=node.getBoundingClientRect();
    if(!(node instanceof HTMLCanvasElement) || !node.matches('main#viewport>canvas#surface') ||
       width!==390 || height!==844 || ![left,top,pixelRatio].every(Number.isFinite) ||
       pixelRatio<=0 || Math.abs(rect.top)>1 || Math.abs(rect.height-innerHeight)>1 ||
       Math.abs(rect.width-innerHeight*390/844)>1 ||
       Math.abs(rect.left+rect.width/2-innerWidth/2)>1) throw new Error('VIEWPORT');
    if(!(node.createImage() instanceof HTMLImageElement)) throw new Error('IMAGE');
    const ctx=node.getContext('2d');
    let score=0, ready=false, held=false, crossed=false;
    function check(){
        if(!active || serial!==generation) throw new Error('STALE_SCENE');
    }
    function draw(){
        const mid=Math.floor(node.width/2);
        ctx.fillStyle=score?'#ad611a':'#24457c';
        ctx.fillRect(0,0,mid,node.height);
        ctx.fillStyle=score?'#24457c':'#ad611a';
        ctx.fillRect(mid,0,node.width-mid,node.height);
        const red=x=>ctx.getImageData(x,1,1,1).data[0];
        if(red(1)===red(node.width-2)) throw new Error('EMPTY_SURFACE');
    }
    draw();
    node.cancelAnimationFrame(node.requestAnimationFrame(()=>{throw new Error('CANCEL_FRAME')}));
    const frame=node.requestAnimationFrame(()=>{check();ready=true});
    return {
        down(x,y){
            check();
            if(held) throw new Error('DUPLICATE_DOWN');
            crossed=false;
            held=ready && Math.abs(x-width/4)<3 && Math.abs(y-height/2)<3;
            return held;
        },
        move(x,y){
            check();
            if(held && Math.abs(x-3*width/4)<3 && Math.abs(y-height/2)<3) crossed=true;
        },
        up(){
            check();
            if(held && crossed){score=advance(score,generation);draw()}
            held=crossed=false;
        },
        cancel(){check();held=crossed=false},
        dispose(){check();node.cancelAnimationFrame(frame);active=false},
        readValue(){check();return score}
    };
}
"""


def reading(value, changed=False):
    step = dict(action="assert", selector="#reading", textSha256=h.sha(str(value).encode()))
    if changed:
        step["textTransition"] = True
    return step


def plan(width, height):
    # From 25% to 75% across a centered portrait canvas, halfway down its height.
    offset = height * 390 / 844 / 4
    drag = dict(
        action="drag", x=round(width / 2 - offset), y=height // 2,
        toX=round(width / 2 + offset), toY=height // 2, ms=200,
    )
    return dict(
        width=width, height=height,
        steps=[
            dict(action="wait", selector="#surface"), reading(0),
            drag, reading(1, True), reading(1),
            dict(action="click", selector="#restart"), reading(0, True),
            drag.copy(), reading(2, True), reading(2),
        ],
    )


class Surface(unittest.TestCase):
    def fixture(self, scene=SCENE):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve()
        root = self.store / "helmet"
        self.modules = root / "modules" / "sample"
        self.entry = root / "incoming" / "demo"
        for path in (root, self.modules.parent, self.modules, self.entry.parent, self.entry):
            path.mkdir(mode=0o700)
        self.originals = {"maoe-factory.js": FACTORY, "LICENSE.txt": NOTICE}
        for name, data in self.originals.items():
            h.save(self.entry / name, data)
        h.save(self.modules / "core.ts", CORE)
        h.save(self.modules / "scene.ts", scene)
        self.req = dict(
            source="demo",
            factory=dict(
                package="@sample/renderer", version="0.1.1", export="createViewer",
                sha256=h.sha(FACTORY), notices={"LICENSE.txt": h.sha(NOTICE)},
            ),
            modules=dict(source="sample", entry="core.ts", scene="scene.ts", aliases={}),
            plans=[plan(1366, 768), plan(1920, 1080)],
            surface=SURFACE.copy(),
        )

    def handoff(self, **extra):
        return h.handoff(
            self.store, "fixture", "d" * 40, dict(self.req, **extra),
            lambda online: dict(binding="f" * 64, patches=[]), lambda: None,
        )

    def test_real_dual_viewport_drag_dispose_restart_and_sealed_files(self):
        self.fixture()
        preview = self.handoff()
        self.assertEqual((preview["status"], preview["scope"]), ("preview", "surface"))
        self.assertFalse(preview["executed"])
        self.assertEqual((preview["sourceModules"], preview["orders"]), (2, 0))
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual((result["scope"], result["status"]), ("surface", "observed"))
        self.assertFalse(result["accepted"])
        self.assertEqual(result["modelCalls"], 0)
        self.assertEqual(result["seal"], preview["seal"])
        self.assertEqual(len(result["views"]), 2)
        for view, request in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertFalse(view["accepted"])
            self.assertEqual(view["viewport"], {k: request[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["textTransitions"]), (3, 3))
            stats = view["surface"]
            self.assertEqual([stats[k] for k in ("rounds", "hits", "presses", "readingChanges")],
                             [2, 2, 2, 2])
            self.assertEqual(stats["nonUniform"], view["frames"])
            self.assertEqual(view["frames"], len(request["steps"]) + 1)
            self.assertTrue(all(
                item["textMatched"] for item in view["steps"] if item["action"] == "assert"
            ))
            self.assertTrue(all(
                item["changed"] for item in view["steps"] if item["action"] == "drag"
            ))

        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])
        self.assertEqual(audit["views"], result["views"])
        archive = self.store / "helmet" / "runs" / preview["seal"] / "game.zip"
        blob = archive.read_bytes()
        self.assertEqual(h.sha(blob), preview["sha256"])
        files = h.archive.verify_package(blob)
        self.assertIn("index.html", files)
        self.assertIn("maoe-core.js", files)
        self.assertIn(FACTORY, files["maoe-factory.js"])
        self.assertEqual(files["LICENSE.txt"], NOTICE)
        self.assertFalse(any(
            name.startswith("maoe-step-") or name.endswith((".ts", ".test.mjs", "game.js"))
            for name in files
        ))
        self.assertEqual(h.inputs(self.store, "demo"), self.originals)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)

    def test_each_round_needs_a_nonflat_final_frame_and_its_own_reading(self):
        base = dict(ready=True, changed=False, round=1, presses=0, hits=0,
                    pixels=dict(nonUniform=True, sha256="a"*64, colors=2))
        rows = [base, dict(base, round=2)]
        stage.check_rows(rows, [{"action":"click", "selector":"#restart"}])
        for action in ({"action":"click","selector":"#surface"}, {"action":"wait"},
                       {"action":"key","key":"Tab"}):
            with self.assertRaises(ValueError):
                stage.check_rows(rows, [action])
        with self.assertRaises(ValueError):
            stage.check_rows([base, dict(base, presses=1, hits=1)],
                             [{"action":"click","selector":"#reading"}])
        for i in range(2):
            for field, reason in ((dict(pixels=dict(base["pixels"], nonUniform=False, colors=1)),
                                   "SURFACE_FLAT"), (dict(ready=False), "SURFACE_NOT_READY")):
                sample = rows.copy()
                sample[i] = dict(sample[i], **field)
                view = dict(ok=True, surfaceFrames=sample, surface=stage.summary(sample))
                result = h.observation_report({"scope":"surface"}, [view, view], None)
                self.assertEqual((result["status"], result["code"]), ("blocked", reason))

    def test_browser_keyboard_restart_and_real_webgl2_pixels(self):
        begin = SCENE.index(b"    const ctx=")
        end = SCENE.index(b"    draw();", begin)
        scene = SCENE[:begin]+b"""
    let score=0, ready=false, held=false, crossed=false;
    function check(){if(!active)throw new Error("STALE")}
    const gl=node.getContext('webgl2',{preserveDrawingBuffer:true});
    function draw(){
      if(!gl || gl.isContextLost())throw new Error('WEBGL');
      gl.clearColor(.25,.25,.8,1);gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.SCISSOR_TEST);
      gl.scissor(0,0,195,844);
      gl.clearColor(.9,.9,.5,1);gl.clear(gl.COLOR_BUFFER_BIT);
      if(gl.getError()!==gl.NO_ERROR)throw new Error('GL_DRAW');
    }
""" + SCENE[end:]
        self.fixture(scene)
        for plan_ in self.req["plans"]:
            plan_["steps"] = [reading(0), dict(action="click",selector="#restart"),
                              reading(0), dict(action="key",key="Enter"), reading(0)]
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "observed",
                         [v.get("code") for v in result["views"]])
        for view in result["views"]:
            self.assertEqual(view["surface"]["rounds"], 3)
            self.assertEqual(view["surface"]["presses"], 0)
            self.assertEqual(view["surface"]["nonUniform"], 6)

    def test_hidden_canvas_cannot_use_page_pixels_as_its_own(self):
        self.fixture(SCENE.replace(b"    draw();", b"    draw();node.style.visibility='hidden';"))
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(all(v.get("code")=="SURFACE_UNSTABLE" for v in result["views"]))

    def test_rejects_unapproved_sources_orders_and_unsafe_fields_before_execution(self):
        self.fixture()
        for change in (
            {"width": False}, {"height": 0}, {"entry": "mount()"}, {"access": "eval"},
            {"read": "__proto__"}, {"cancel": "constructor"}, {"move": "other.move"},
            {"extra": "unbound"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.handoff(surface=dict(SURFACE, **change))
        with self.assertRaises(ValueError):
            self.handoff(orders=["e" * 64])
        with self.assertRaises(ValueError):
            self.handoff(modules=dict(self.req["modules"], bindFactory=True))
        h.save(self.entry / "index.html", b"<html><body>Unbound entry</body></html>")
        with self.assertRaises(ValueError):
            self.handoff()
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_accessors_cannot_supply_a_read_method_even_if_the_getter_returns_one(self):
        scene = SCENE.replace(
            b"readValue(){check();return score}", b"get readValue(){return ()=>score}"
        )
        self.assertNotEqual(scene, SCENE)
        self.fixture(scene)
        preview = self.handoff()
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["accepted"])
        self.assertTrue(all(not view["ok"] for view in result["views"]))
        self.assertEqual([v["code"] for v in result["views"]], ["SCENE_HANDLE"] * 2)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), scene)

    def test_console_diagnostics_only_emit_fixed_categories(self):
        samples = (
            ("THREE.WebGLProgram: Shader Error: cannot convert", "GL_SHADER_TYPE"),
            ("VALIDATE_STATUS false shader error", "GL_PROGRAM"),
            ("GL shader fragment", "GL_FRAGMENT"), ("shader vertex", "GL_VERTEX"),
            ("no webgl context", "GL_CONTEXT"), ("webgl extension", "GL_EXTENSION"),
            ("x is not a function", "SCENE_METHOD"), ("n is not defined", "SCENE_REFERENCE"),
            ("MAOE_STAGE_ENTRY extra", "SCENE_CONSOLE"),
        )
        for text, code in samples:
            self.assertEqual(stage.script_issue(text + " local string", console=True), code)
        self.assertEqual(stage.script_issue("MAOE_STAGE_ENTRY", console=True), "SCENE_ENTRY")
        self.assertEqual(stage.script_issue("MAOE_STAGE_ENTRY", console=False), "SCENE_EXCEPTION")
        self.fixture(SCENE.replace(b"    draw();", b"""    draw();
            console.error("THREE.WebGLProgram: Shader Error: cannot convert local string");
        """))
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual([v["code"] for v in result["views"]], ["GL_SHADER_TYPE"] * 2)
        self.assertNotIn("local string", str(result))

    def test_canvas_deadline_failure_is_not_a_gameplay_rework(self):
        for code in ("CANVAS_START_TIMEOUT", "CANVAS_INPUT_TIMEOUT", "CANVAS_CAPTURE_TIMEOUT",
                     "CANVAS_TEARDOWN_TIMEOUT", "CONTEXT_CLOSE_TIMEOUT"):
            view = dict(ok=False, code=code)
            h.check_view(view, {}, surface=True)
            result = h.observation_report({"scope":"surface"}, [view, view], None)
            self.assertEqual((result["status"], result["next"]), ("blocked", "CHECK_HOST"))
        view = dict(ok=False, code="GL_SHADER_TYPE")
        result = h.observation_report({"scope":"surface"}, [view, view], None)
        self.assertEqual((result["status"], result["next"]), ("blocked", "REWORK"))

    def test_decimal_and_exponent_keep_full_text_on_one_line(self):
        first, second = "29.999712345678912", "-1.7976931348623157e+308"
        scene = SCENE.replace(b"return score}", f"return score?{second}:{first}}}".encode())
        self.fixture(scene)
        for item in self.req["plans"]:
            drag = item["steps"][2]
            item["steps"] = [reading(first), drag, reading(second, True)]
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual([v["textTransitions"] for v in result["views"]], [1,1])

    def test_a_clipped_number_cannot_be_verified_from_text_alone(self):
        self.fixture(SCENE.replace(
            b"return score}",
            b"document.getElementById('reading').style.width='2px';return 123456789.25}",
        ))
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([v["code"] for v in result["views"]], ["READOUT_LAYOUT"] * 2)

    def test_partial_clip_and_ancestor_mask_are_not_readable(self):
        self.fixture(SCENE.replace(
            b"return score}",
            b"""const out=document.getElementById('reading');
            if(innerWidth < 1500)out.style.clipPath='inset(0 0 0 10%)';
            else out.parentElement.style.maskImage='linear-gradient(90deg, transparent, black)';
            return score}""",
        ))
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual([v.get("code") for v in result["views"]], ["READOUT_LAYOUT"] * 2)

    def test_ancestor_overflow_cannot_hide_the_first_digit(self):
        self.fixture(SCENE.replace(
            b"return score}",
            b"""const out=document.getElementById('reading');
            out.parentElement.style.overflow='hidden';
            out.style.transform='translateX(-20px)';
            return score}""",
        ))
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual([v.get("code") for v in result["views"]], ["READOUT_LAYOUT"] * 2)

    def test_number_mutation_during_capture_is_never_stable(self):
        from unittest.mock import patch

        from playwright.async_api import Page

        self.fixture()
        original = Page.screenshot

        async def race(page, **kwargs):
            await page.evaluate("""()=>{
              const el=document.getElementById('reading'), prev=el.textContent;
              el.firstChild.data='987654321';
              if(innerWidth>1500)el.firstChild.data=prev
            }""")
            return await original(page, **kwargs)

        with patch.object(Page, "screenshot", race):
            result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["next"], "CHECK_HOST")
        self.assertEqual(result["views"], [dict(ok=False, code="READOUT_CHANGED")] * 2)
        with self.assertRaisesRegex(ValueError, "^CHANGED$"):
            h.check_view(result["views"][0], self.req["plans"][0], touch=True)
        self.assertNotIn("987654321", str(result))

    def test_readout_change_keeps_only_verified_steps_before_this_input(self):
        from unittest.mock import patch

        from playwright.async_api import Page

        self.fixture()
        original = Page.screenshot
        seen = []

        async def race(page, **kwargs):
            seen.append(page.viewport_size["width"])
            await page.evaluate("""()=>{
              if(document.querySelector('#surface').dataset.hits==='1'){
                const el=document.getElementById('reading'), prev=el.textContent;
                el.textContent='987654321';
                el.textContent=prev
              }
            }""")
            return await original(page, **kwargs)

        with patch.object(Page, "screenshot", race):
            result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual((result["status"], result["next"]), ("blocked", "CHECK_HOST"))
        self.assertEqual(seen, [1366]*4+[1920]*4)
        self.assertNotIn("987654321", str(result))
        proof = h.audit(self.store, "fixture", result["seal"])
        self.assertFalse(proof["accepted"])
        for view, plan_ in zip(proof["views"], self.req["plans"], strict=True):
            self.assertFalse(view["ok"])
            self.assertEqual((view["failedStep"], view["failedAction"], view["failedPhase"]),
                             (3, "drag", "CAPTURE"))
            self.assertEqual(view["code"], "READOUT_CHANGED")
            self.assertEqual((view["frames"], view["actions"], view["surface"]["hits"]), (3, 0, 0))
            for change in (dict(failedStep=4), dict(failedPhase="CHECK"), dict(code="TARGET")):
                with self.assertRaises(ValueError):
                    h.check_view({**view, **change}, plan_, surface=True)
            with self.assertRaises(ValueError):
                h.evidence_length(view, plan_)
            with self.assertRaises(ValueError):
                h.check_view(view, plan_, touch=True)


if __name__ == "__main__":
    unittest.main()
