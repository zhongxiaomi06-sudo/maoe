"""Synthetic desktop mouse-to-touch bridge with a scene-owned renderer."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_surface_test as surface  # noqa: E402

TOUCH = dict(
    width=1280, height=720, entry="mount", init="initial", guide="hint",
    ready="ready", pick="pick", drop="drop", forward="forward", dispose="dispose",
)
CORE = b"""
let rounds=0;
export function initial(){return {round:++rounds}}
export function hint(state){return {state}}
"""
SCENE = b"""
import {createViewer} from "@sample/renderer";

export function mount(env, {node,width,height,left,top}, state, guide, hooks){
    const check=ok=>{if(!ok) throw new Error('SCENE_CONTRACT')};
    check(guide.state===state && node instanceof HTMLCanvasElement);
    check(node.matches('main#viewport>canvas#surface'));
    check(env.getWindowInfo().pixelRatio===devicePixelRatio);
    check([width,height,left,top].every(Number.isFinite) && width>0 && height>0);
    const viewer=createViewer(node,{api:env,displaySize:{width,height,left,top}});
    check(viewer.generation===state.round);
    function bounds(){
        const query=env.createSelectorQuery();
        check(query.select('#surface')===query && query.fields({rect:true,size:true})===query);
        let result;
        query.exec(rows=>{check(rows.length===1);result=rows[0]});
        const box=node.getBoundingClientRect();
        const w=Math.min(innerWidth,innerHeight*16/9);
        check(Math.abs(box.width-w)<1 && Math.abs(box.height-w*9/16)<1);
        check(Math.abs(box.left+box.width/2-innerWidth/2)<1);
        check(Math.abs(box.top+box.height/2-innerHeight/2)<1);
        for(const key of ['width','height','left','top'])check(Math.abs(result[key]-box[key])<1);
        return box;
    }
    const initial=bounds();
    check(width===initial.width && height===initial.height &&
          left===initial.left && top===initial.top);
    const ctx=node.getContext('2d');
    function draw(color){
        const mid=Math.floor(node.width/2);
        ctx.fillStyle=color;
        ctx.fillRect(0,0,mid,node.height);
        ctx.fillStyle='#eac769';
        ctx.fillRect(mid,0,node.width-mid,node.height);
        const red=x=>ctx.getImageData(x,1,1,1).data[0];
        check(red(1)!==red(node.width-2));
    }
    let active=true, held=null, probing=false;
    draw('#1a4d82');
    hooks.ready();
    // Probe after mount, once the bridge has installed its input listeners.
    const frame=requestAnimationFrame(()=>{
        check(active);
        probing=true;
        for(const type of ['pointerdown','pointerup']){
            node.dispatchEvent(new PointerEvent(type,{
                bubbles:true, isPrimary:true, pointerType:'mouse', pointerId:9,
                clientX:innerWidth/2, clientY:innerHeight/2,
                button:0, buttons:type==='pointerdown'?1:0
            }));
        }
        probing=false;
    });
    return {
        forward(type,event){
            check(active && !probing && event.changedTouches.length===1);
            const t=event.changedTouches[0], box=bounds();
            check(Number.isInteger(t.identifier));
            const x=(t.clientX-box.left)/box.width, y=(t.clientY-box.top)/box.height;
            check(Number.isFinite(x) && Math.abs(y-.5)<.01);
            const live=type==='touchstart'||type==='touchmove';
            check(event.touches.length===(live?1:0));
            if(live){
                const current=event.touches[0];
                check(current.identifier===t.identifier && current.clientX===t.clientX &&
                      current.clientY===t.clientY);
            }
            if(type==='touchstart'){
                check(!held);
                held={id:t.identifier,x,moved:false};
                return;
            }
            check(held && held.id===t.identifier);
            if(type==='touchmove'){
                if(x>.55)held.moved=true;
                return;
            }
            const start=held;
            held=null;
            if(type==='touchcancel')return;
            check(type==='touchend');
            if(Math.abs(start.x-.5)<.01 && Math.abs(x-.5)<.01){
                draw('#347856');
                hooks.pick('item');
            }else if(Math.abs(start.x-.25)<.01 && start.moved && Math.abs(x-.75)<.01){
                draw('#993749');
                hooks.drop('item','slot');
            }
        },
        dispose(){
            check(active && !held);
            active=false;
            cancelAnimationFrame(frame);
            viewer.dispose();
        }
    };
}
"""


def plan(width, height):
    reading = surface.reading
    return dict(
        width=width, height=height,
        steps=[
            dict(action="wait", selector="#surface"), reading(0),
            dict(action="click", x=width // 2, y=height // 2), reading(1, True),
            dict(action="drag", x=round(width / 4), y=height // 2,
                 toX=round(3 * width / 4), toY=height // 2, ms=200),
            reading(2, True), dict(action="click", selector="#restart"), reading(0, True),
        ],
    )


class Touch(unittest.TestCase):
    handoff = surface.Surface.handoff

    def fixture(self, scene=SCENE):
        surface.Surface.fixture(self, scene)
        (self.modules / "core.ts").write_bytes(CORE)
        del self.req["surface"]
        self.req["touch"] = TOUCH.copy()
        self.req["modules"]["bindFactory"] = True
        self.req["plans"] = [plan(1366, 768), plan(1920, 1080)]

    def test_trusted_pick_drag_and_restart_in_both_viewports(self):
        self.fixture()
        preview = self.handoff()
        self.assertEqual((preview["scope"], preview["status"]), ("touch", "preview"))
        self.assertEqual((preview["sourceModules"], preview["orders"]), (2, 0))
        self.assertFalse(preview["executed"])
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual((result["scope"], result["status"]), ("touch", "observed"),
                         [view.get("code") for view in result["views"]])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["modelCalls"], 0)
        for view, request in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"])
            self.assertFalse(view["accepted"])
            self.assertEqual(view["viewport"], {k: request[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["textTransitions"]), (3, 3))
            self.assertEqual(view["frames"], len(request["steps"]) + 1)
            stats = view["touch"]
            self.assertEqual((stats["picks"], stats["drops"], stats["rounds"]), (1, 1, 2))
            self.assertEqual([stats[k] for k in ("endPicks","endDrops","unattributed")], [1,1,0])
            self.assertTrue(all(
                step["textMatched"] for step in view["steps"] if step["action"] == "assert"
            ))
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"])
        self.assertFalse(audit["accepted"])
        self.assertEqual(audit["views"], result["views"])
        self.assertEqual(h.inputs(self.store, "demo"), self.originals)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)

    def test_late_counts_need_a_forwarded_press_but_not_an_extra_down(self):
        base = dict(pixels=dict(nonUniform=True, sha256="a"*64, colors=2),
                    changed=False, round=1, ready=True, presses=0, hits=0,
                    picks=0, drops=0, endPicks=0, endDrops=0, cancels=0, forwarded=0)
        sent = dict(base, presses=1, forwarded=1)
        picked = dict(sent, picks=1, hits=1, changed=True)
        steps = [dict(action="click", x=200, y=100), dict(action="wait", selector="#reading")]
        stage.check_rows([base, sent, picked], steps, touch=True)
        stage.check_rows([base, sent, dict(sent, cancels=1)], steps, touch=True)
        self.assertEqual(stage.summary([base, sent, picked], True)["unattributed"], 1)
        for fields in (dict(cancels=2), dict(endPicks=1), dict(forwarded=0), dict(drops=1),
                       dict(presses=2),
                       dict(changed=False), dict(hits=0), dict(picks=True), dict(round=2)):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                stage.check_rows([base, sent, dict(picked, **fields)], steps, touch=True)
        two = dict(sent, presses=2, forwarded=2)
        with self.assertRaises(ValueError):
            stage.check_rows([base, sent, two, dict(two, picks=1, drops=1, hits=2, changed=True)],
                             [steps[0], *steps], touch=True)
        with self.assertRaises(ValueError):
            stage.check_rows([base, dict(sent, forwarded=0)], steps[:1], touch=True)

    def test_disposed_scene_cannot_poison_or_credit_the_next_round(self):
        scene = SCENE.replace(b"viewer.dispose();", b"""viewer.dispose();
            setTimeout(()=>{
                env.getWindowInfo();
                env.createSelectorQuery().select('any').fields({}).exec(()=>{throw Error('STALE')});
                hooks.pick('late')
            },30);
        """)
        self.assertNotEqual(scene, SCENE)
        self.fixture(scene)
        for case in self.req["plans"]:
            case["steps"] = [surface.reading(0), dict(action="click", selector="#restart"),
                             surface.reading(0)]
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        for view in result["views"]:
            self.assertEqual(view["touch"]["picks"], 0)
            self.assertEqual(view["touch"]["rounds"], 2)

    def test_lost_capture_cancels_without_drop(self):
        scene = SCENE.replace(
            b"if(x>.55)held.moved=true;",
            b"if(x>.55 && node.hasPointerCapture(t.identifier))"
            b"node.releasePointerCapture(t.identifier);",
        )
        self.assertNotEqual(scene, SCENE)
        self.fixture(scene)
        for case in self.req["plans"]:
            drag = case["steps"][4]
            case["steps"] = [surface.reading(0), drag, surface.reading(0)]
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        for view in result["views"]:
            stats = view["touch"]
            self.assertEqual([stats[k] for k in ("presses","forwarded","cancels","hits")],
                             [1,1,1,0])

    def test_rejects_unsafe_names_mixed_hosts_and_unbound_inputs(self):
        self.fixture()
        for change in (
            {"width": False}, {"height": 0}, {"entry": "mount()"}, {"guide": "obj.hint"},
            {"init": "__proto__"}, {"ready": "constructor"}, {"pick": "drop"},
            {"dispose": "forward"}, {"forward": "bind"}, {"extra": "other"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.handoff(touch=dict(TOUCH, **change))
        modules = self.req["modules"].copy()
        del modules["bindFactory"]
        variants = (dict(modules=modules), dict(surface=surface.SURFACE), dict(orders=["e" * 64]))
        for extra in variants:
            with self.subTest(keys=list(extra)), self.assertRaises(ValueError):
                self.handoff(**extra)
        h.save(self.entry / "index.html", b"<html><body>Other entry</body></html>")
        with self.assertRaises(ValueError):
            self.handoff()
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_missing_controller_method_and_wrong_callback_signature_are_blocked(self):
        for before, after in (
            (b"forward(type,event){", b"other(type,event){"),
            (b"hooks.ready();", b"hooks.ready('extra');"),
        ):
            with self.subTest(before=before):
                scene = SCENE.replace(before, after)
                self.assertNotEqual(scene, SCENE)
                self.fixture(scene)
                preview = self.handoff()
                result = self.handoff(confirm=preview["seal"])
                self.assertEqual(result["status"], "blocked")
                self.assertFalse(result["accepted"])
                self.assertEqual(len(result["views"]), 2)
                self.assertTrue(all(not view["ok"] for view in result["views"]))
                self.assertEqual((self.modules / "scene.ts").read_bytes(), scene)


if __name__ == "__main__":
    unittest.main()
