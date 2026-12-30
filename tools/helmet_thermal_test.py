"""Closed synthetic panel and numeric scene contract. Node stubs only, no browser."""

import copy
import json
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helmet as h  # noqa: E402
import helmet_plane_test as plane  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_surface as surface  # noqa: E402
import helmet_surface_test as base  # noqa: E402
from helmet_projection_test import fixture  # noqa: E402

PORTS = dict(actual="actual", state="state", idle="idle")
OPTIONS = dict(base.SURFACE, thermal=PORTS)


def request():
    geometry = fixture()
    geometry["press"]["center"] = [0, 0, 5]
    geometry["sizes"] = [[800, 800], [390, 844]]
    scene = plane.SCENE.replace(b"const hit=", plane.DEPTH + b"\nconst hit=")
    rule = dict(sceneSha256=h.sha(scene), groupSha256=h.sha(plane.GROUP),
                positionSha256=h.sha(plane.POSITION), returnSha256=h.sha(plane.RETURN),
                depthSha256=h.sha(plane.DEPTH), projection=geometry,
                clearance=dict(frontZ=6, halfDepth=0.25))
    return dict(
        source="demo", surface=copy.deepcopy(OPTIONS),
        modules=dict(source="sample", entry="core.ts", scene="scene.ts", aliases={}, plane=rule),
        factory=dict(package="@sample/renderer", version="0.1.1", export="createViewer",
                     sha256=h.sha(base.FACTORY), notices={
                         "LICENSE.txt": h.sha(base.NOTICE), "NOTICE.txt": h.sha(b"fixture"),
                     }),
        plans=[base.plan(1366, 768), base.plan(1920, 1080)],
    )


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.resources = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id":
                self.ids.append(value)
            if key in {"src", "srcset", "href", "poster", "action"} or key.startswith("on"):
                self.resources.append(key)
        if tag in {"base", "iframe", "script", "object", "embed"}:
            self.resources.append(tag)


class Thermal(unittest.TestCase):
    def test_unchanged_legacy_outputs(self):
        for access, digest in [
            ("method", "d83f9c5b389523c079f23d91d1a0bda328ae74f1776c8231bda0758de9fea9cb"),
            ("getter", "9dfc6e632e1c1fb39ec67a8b576835d80aad84b12d5d48bde24533cb4f6be1a7"),
        ]:
            options = dict(base.SURFACE, access=access)
            self.assertEqual(h.sha(surface.script(options)), digest)
            self.assertEqual(h.sha(stage.markup(options)),
                             "9b86d3388141a8b75ce1771910f1934e769743263644a32e4679786ad6b92bb8")
            req = request()
            req["surface"] = options
            del req["modules"]["plane"]
            self.assertIsNone(h.validate(req))

    def test_fixed_markup_no_urls_or_method_interpolation(self):
        original = copy.deepcopy(OPTIONS)
        html = stage.markup(OPTIONS)
        js = surface.script(OPTIONS)
        self.assertEqual(OPTIONS, original)
        self.assertEqual(surface.script(dict(reversed(list(OPTIONS.items())))), js)
        page = Markup()
        page.feed(html.decode())
        page.close()
        for key in ("surface", "restart", "reading", "instrument", "meter", *PORTS):
            self.assertEqual(page.ids.count(key), 1)
        self.assertFalse(page.resources)
        self.assertNotRegex(html.decode(), r"(?i)@import\b|url\(\s*['\"]?(?:https?:)?//")
        self.assertNotRegex(js.decode(), r"https?://|\b(?:fetch|import|eval)\s*\(|\.innerHTML\b")
        renamed = dict(OPTIONS, thermal=dict(actual="getReal", state="readMode", idle="inactive"))
        self.assertEqual(stage.markup(renamed), html)
        self.assertNotEqual(surface.script(renamed), js)

    def test_reject_malformed_names_collisions_and_wrong_access(self):
        surface.validate(OPTIONS)
        surface.validate(dict(OPTIONS, width=780, height=1688))
        for update in (dict(width=391), dict(height=843), dict(access="getter"),
                       dict(thermal=None), dict(thermal=[]), dict(thermal=True),
                       dict(thermal={}), dict(thermal=dict(PORTS, extra="sample"))):
            with self.subTest(update=update), self.assertRaises(ValueError):
                surface.validate(dict(OPTIONS, **update))
        collisions = [OPTIONS[k] for k in ("entry", "down", "move", "up", "cancel",
                                           "dispose", "read")]
        for key in PORTS:
            absent = {k: v for k, v in PORTS.items() if k != key}
            with self.assertRaises(ValueError):
                surface.validate(dict(OPTIONS, thermal=absent))
            for bad in [*collisions, *absent.values(), "constructor", "then", "__proto__",
                        "x.y", "x()", "x\n", "x[0]", "温度", "9port", "x"*65, "", True, 1,
                        [], {}, None, 'x";throw Error("unsafe")//']:
                options = dict(OPTIONS, thermal=dict(PORTS, **{key: bad}))
                with self.subTest(key=key, value=bad), self.assertRaises(ValueError):
                    surface.validate(options)

    def test_requires_real_clearance_proof_in_request(self):
        req = request()
        original = copy.deepcopy(req)
        self.assertEqual(h.validate(req)["forward"], 1.25)
        self.assertEqual(req, original)
        for missing in ("plane", "clearance", "projection", "depthSha256"):
            invalid = copy.deepcopy(req)
            modules = invalid["modules"]
            del (modules if missing == "plane" else modules["plane"])[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                h.validate(invalid)
        # A legacy plane without either clearance field remains valid only for a legacy panel.
        legacy = copy.deepcopy(req)
        del legacy["modules"]["plane"]["clearance"], legacy["modules"]["plane"]["depthSha256"]
        with self.assertRaises(ValueError):
            h.validate(legacy)
        del legacy["surface"]["thermal"]
        h.validate(legacy)
        for change in (dict(frontZ=7), dict(halfDepth=False), dict(forward=0.5)):
            invalid = copy.deepcopy(req)
            invalid["modules"]["plane"]["clearance"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(invalid)

    def exercise(self, body, options=OPTIONS):
        params = json.dumps([surface.script(options).decode(), PRELUDE])
        source = f"const [adapter,mocks]={params};\n" + DRIVER + body
        proc = subprocess.run(
            [h.lab.node(h.lab.ROOT), "--input-type=commonjs", "-"], cwd=HERE,
            input=source.encode(), capture_output=True, timeout=10,
            env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode()[-1600:])

    def test_bound_methods_panel_sampling_restart_and_disposal(self):
        self.exercise(r"""
run("values.reading=null",`tick();hidden();
  values.reading=28;tick();shown();
  assert.equal(nodes.meter.style.get('--level'),'100.000%');
  Object.assign(values,{actual:28,reading:92,state:'冷'.repeat(32),idle:2.8});
  tick();shown();assert.equal(nodes.meter.style.get('--level'),'0.000%');
  Object.assign(values,{actual:63.79,reading:64.123456,state:'升温中…',idle:123});
  tick();shown();assert.equal(nodes.reading.textContent,"64.1");
  nodes.restart.fire("click");hidden();assert.equal(frames.size,1);
  values.reading=67;tick();shown();assert.equal(nodes.reading.textContent,"67");
  assert.equal(nodes.surface.dataset.round,"2");assert.equal(disposed,1);assert.equal(released,1);
  window.fire("pagehide");hidden();assert.equal(frames.size,0);
  assert.equal(disposed,2);assert.equal(released,2);assert.deepEqual(errors,[]);
`);
""")
        renamed = dict(OPTIONS, thermal=dict(actual="getReal", state="readMode", idle="inactive"))
        self.exercise(r"""
run(`change=c=>{
  c.getReal=c.actual;c.readMode=c.state;c.inactive=c.idle;
  delete c.actual;delete c.state;delete c.idle
}`, "tick();shown()");
""", renamed)

    def test_reject_invalid_live_values_and_stop_sampling(self):
        self.exercise(r"""
const bad=["NaN","Infinity","true","null","undefined","'42'","[42]","({then(){}})"];
for(const key of ["reading","actual","state","idle"]){
  const invalid=key==="state"?["''","'  '","'…'","'x'","'热\\n'","'<b>热</b>'","'温'.repeat(33)"]:
    key==="idle"?["-1"]:["27.999","92.01"];
  for(const value of [...bad,...invalid])
    run("", "tick();shown();values."+key+"="+value+";tick();failed('READING')");
}
""")

    def test_no_getter_prototype_or_async_fallback(self):
        self.exercise(r"""
for(const key of ["actual","state","idle"]){
  for(const change of [
    "Object.setPrototypeOf(c,{[key]:c[key]});delete c[key]",
    "Object.defineProperty(c,key,{get(){getterCalls++;return ()=>values[key]}})",
    "c[key]=async()=>values[key]"
  ])run("change=c=>{const key='"+key+"';"+change+"}",
    "failed('HANDLE');assert.equal(getterCalls,0)");
}
""")


DRIVER = r"""
const vm=require("node:vm"),assert=require("node:assert/strict");
function run(before,after){
  vm.runInNewContext([mocks,before,adapter,after].join("\n"),{assert,AbortController},
    {timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
}
"""


PRELUDE = r"""
const errors=[],console={error:message=>errors.push(message)};
class HTMLElement {
  constructor(){
    this.dataset={};this.hidden=false;this.textContent="";this.isConnected=true;
    this.listeners=new Map();
    const classes=new Set();
    this.classList={contains:k=>classes.has(k),toggle:(k,on)=>on?classes.add(k):classes.delete(k)};
    this.style=new Map();this.style.setProperty=this.style.set;
    this.style.removeProperty=this.style.delete
  }
  addEventListener(type,fn,{signal}={}){
    this.listeners.set(type,()=>{if(!signal?.aborted)fn({isTrusted:true})})
  }
  fire(type){this.listeners.get(type)()}
}
class HTMLButtonElement extends HTMLElement {}
class HTMLOutputElement extends HTMLElement {}
class HTMLCanvasElement extends HTMLElement {
  getBoundingClientRect(){return {left:0,top:0,width:390,height:844}}
  replaceWith(next){next.parentElement=this.parentElement;nodes.surface=next;this.parentElement=null}
}
const nodes={surface:new HTMLCanvasElement(),viewport:new HTMLElement(),
  restart:new HTMLButtonElement(),
  reading:new HTMLOutputElement(),actual:new HTMLElement(),state:new HTMLElement(),
  idle:new HTMLElement(),instrument:new HTMLElement(),meter:new HTMLElement()};
nodes.surface.parentElement=nodes.viewport;
const window=new HTMLElement(),document=new HTMLElement();
document.body=new HTMLElement();
document.readyState="complete";document.getElementById=id=>nodes[id];
document.createElement=tag=>new HTMLCanvasElement();window.devicePixelRatio=1;
const frames=new Map();let next=0;
window.requestAnimationFrame=fn=>{frames.set(++next,fn);return next};
window.cancelAnimationFrame=id=>frames.delete(id);
const setTimeout=()=>1,clearTimeout=()=>{};
function tick(){const batch=[...frames.values()];frames.clear();for(const fn of batch)fn(1)}
let released=0,disposed=0,getterCalls=0,change=ctrl=>{};
const values={reading:28,actual:92,state:"热",idle:0};
globalThis.MAOEFactory=()=>({dispose(){released++}});
globalThis.MAOEScene={mount(){
  const ctrl={down(){},move(){},up(){},cancel(){},dispose(){disposed++},
    readValue(){assert.equal(this,ctrl);return values.reading},
    actual(){assert.equal(this,ctrl);return values.actual},
    state(){assert.equal(this,ctrl);return values.state},
    idle(){assert.equal(this,ctrl);return values.idle}};
  change(ctrl);return ctrl
}};
function shown(){
  assert.deepEqual(errors,[]);assert.equal(nodes.instrument.hidden,false);
  assert.equal(nodes.reading.hidden,false);
  assert.equal(nodes.reading.textContent,String(Number(values.reading.toFixed(1))));
  assert.equal(nodes.surface.dataset.setpoint,String(values.reading));
  assert.equal(nodes.surface.dataset.rest,String(values.idle));
  assert.equal(nodes.actual.textContent,values.actual.toFixed(1));
  assert.ok(document.body.style.has("--warm"));
  assert.equal(nodes.state.textContent,values.state);
  assert.equal(nodes.idle.textContent,String(Math.min(10,Math.floor(values.idle))));
}
function hidden(){
  assert.ok(nodes.instrument.hidden&&nodes.reading.hidden);
  assert.equal(nodes.reading.textContent,"");
  assert.equal(document.body.style.has("--warm"),false);
}
function failed(phase){
  assert.deepEqual(errors,["MAOE_STAGE_"+phase]);
  assert.equal(released,1);assert.equal(disposed,1);assert.equal(frames.size,0);hidden()
}
"""


if __name__ == "__main__":
    unittest.main()
