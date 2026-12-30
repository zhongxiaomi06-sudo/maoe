"""Synthetic orbit listeners, plus native mouse input on a local offline page."""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_browser import _browser  # noqa: E402
from helmet_orbit_input import ORBIT_INPUT  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402
from helmet_session_test import simulate  # noqa: E402


REGISTER = r"""
function register(node,input,events){
  function verify(self,event){
    if(self!==node||!event.isTrusted)throw Error("DISPATCH");
  }
  function down(){verify(this,arguments[0]);events.push("down")}
  function move(e){verify(this,e);events.push("move-handler")}
  function end(){if(this!==node)throw Error("TARGET");events.push("end")}
  Object.defineProperty(node,"addEventListener",{
    configurable:true,value:(...args)=>input.listen(node,...args)
  });
  try{
    node.addEventListener("pointerdown",down);
    node.addEventListener("pointermove",move);
    for(const name of ["pointerleave","pointerup","pointercancel"])node.addEventListener(name,end);
  }finally{delete node.addEventListener}
}
"""

SURFACES = r"""
class Surface {
  listeners=new Map();
  addEventListener(type,handler,{signal,capture}){
    assert(!capture&&!this.listeners.has(type));
    this.listeners.set(type,handler);
    signal.addEventListener("abort",()=>this.listeners.delete(type),{once:true});
  }
  fire(type,extra={}){this.listeners.get(type)?.({type,target:this,isTrusted:true,...extra})}
}
const window=new Surface(),document=new Surface();
class HTMLElement extends Surface {
  ownerDocument=document;
  isConnected=true;
  contains(el){return el===this||el.parentElement===this}
}
class HTMLDivElement extends HTMLElement {}
const stage=new HTMLDivElement(),node=new HTMLDivElement();
node.parentElement=stage;
const lease=rounds.begin(),input=makeOrbitInput(lease,stage,e=>log.push(e));
const point={pointerId:2,isPrimary:true,pointerType:"mouse",button:0,buttons:1};
function send(type,more={}){node.fire("pointer"+type,{...point,...more})}
function reject(fn){assert.throws(fn,/ORBIT_INPUT/)}
function clean(){
  for(const obj of [stage,node,window,document])assert.equal(obj.listeners.size,0);
}
"""


def exercise(test):
    simulate(ORBIT_INPUT + REGISTER + SURFACES + test)


class OrbitInput(unittest.TestCase):
    def test_only_one_native_target_and_the_original_signatures(self):
        self.assertTrue(ORBIT_INPUT.isascii())
        exercise(r"""
assert(Object.isFrozen(input));
assert.deepEqual(Object.keys(input).sort(),["listen","mount","stop"]);
reject(()=>makeOrbitInput(lease,stage,()=>{}));
reject(()=>input.mount());
const down=()=>{},move=e=>{},end=()=>{};
const span=new HTMLElement();span.parentElement=stage;
reject(()=>input.listen(span,"pointerdown",down));
reject(()=>input.listen({},"pointerdown",down));
reject(()=>input.listen(node,"pointerdown",down,true));
reject(()=>input.listen(node,"pointerdown",move));
reject(()=>input.listen(node,"pointermove",down));
reject(()=>input.listen(node,"pointercancel",move));
reject(()=>input.listen(node,"click",move));
input.listen(node,"pointerup",end);
reject(()=>input.listen(node,"pointerdown",end));
reject(()=>input.listen(node,"pointerup",end));
reject(()=>input.listen(stage,"pointerdown",down));
reject(()=>input.listen(node,"pointerleave",()=>{}));
input.listen(node,"pointerdown",down);
input.listen(node,"pointerleave",end);
input.listen(node,"pointermove",move);
reject(()=>input.mount());
input.listen(node,"pointercancel",end);
node.parentElement=null;
reject(()=>input.mount());
node.parentElement=stage;
node.isConnected=false;
reject(()=>input.mount());
node.isConnected=true;
node.addEventListener=()=>{};
reject(()=>input.mount());
delete node.addEventListener;
stage.addEventListener=()=>{};
reject(()=>input.mount());
delete stage.addEventListener;
reject(()=>input.mount(node));
clean();
assert.equal(input.mount(),node);
reject(()=>input.mount());
reject(()=>input.listen(node,"pointermove",move));
input.stop();input.stop();
reject(()=>input.mount());
clean();
""")

    def test_trust_identity_and_action_order(self):
        exercise(r"""
register(node,input,log);input.mount();
for(const bad of [{isTrusted:false},{pointerId:null},{pointerId:-1},{isPrimary:false},
    {buttons:0},{buttons:3},{button:2},{pointerType:"touch"},{pointerType:"pen"}])send("down",bad);
stage.inert=true;send("down");stage.inert=false;
document.hidden=true;send("down");document.hidden=false;
send("move");send("up");
assert.deepEqual(log,[]);
send("down");send("down");
for(const bad of [{pointerId:3},{isPrimary:false},{pointerType:"touch"},{isTrusted:false}]){
  for(const k of ["down","move","leave","cancel","up"])send(k,bad);
}
window.fire("keydown",{key:"Escape",isTrusted:false});
window.fire("blur",{isTrusted:false});
send("move");send("move");send("up");send("move");send("cancel");
assert.deepEqual(log,["down","start","move-handler","move","move-handler","move","end","pause"]);
""")

    def test_interruptions_never_resume_an_old_stroke(self):
        exercise(r"""
register(node,input,log);input.mount();
for(const interrupt of [
    ()=>send("leave"),()=>send("cancel"),()=>send("move",{buttons:0}),
    ()=>send("move",{buttons:3}),()=>node.fire("lostpointercapture",point),
    ()=>node.fire("blur"),()=>window.fire("blur"),()=>window.fire("keydown",{key:"Escape"}),
    ()=>{document.hidden=true;document.fire("visibilitychange");document.hidden=false}
]){
  log.length=0;
  send("down");interrupt();send("move");send("up");
  assert.deepEqual(log,["down","start","end","pause"]);
}
log.length=0;
send("down");
const stale=node.listeners.get("pointermove");
rounds.begin();
clean();
stale({...point,isTrusted:true,type:"pointermove"});
assert.deepEqual(log,["down","start"]);
reject(()=>input.mount());
const next=makeOrbitInput(rounds.begin(),stage,e=>log.push(e));
register(node,next,log);
next.mount();
send("down");
window.fire("pagehide");
send("move");send("up");
assert.deepEqual(log,["down","start","down","start","end"]);
clean();
""")

    def test_only_one_live_owner_and_handler_failure_cleanup(self):
        exercise(r"""
register(stage,input,log);
assert.equal(input.mount(),stage);
const other=makeOrbitInput(makeRounds().begin(),stage,e=>{throw Error("ACTIVITY")});
register(stage,other,log);
reject(()=>other.mount());
input.stop();clean();
other.mount();
assert.throws(()=>stage.fire("pointerdown",point),/ACTIVITY/);
assert.deepEqual(log,["down","end"]);
clean();
""")

    def test_offline_native_dispatch(self):
        asyncio.run(self.observe())

    async def observe(self):
        html = """<!doctype html>
        <meta http-equiv="Content-Security-Policy"
          content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
        <style>
        body{margin:0;user-select:none}#stage{width:300px;height:160px}
        #disc{width:180px;height:120px}
        </style>
        <div id=stage><div id=disc tabindex=0></div></div>
        <button id=outside>Outside</button><script type=module>"""
        html += "\n".join((ROUNDS, ORBIT_INPUT, REGISTER, r"""
const rounds=makeRounds(),root=document.querySelector("#stage"),node=document.querySelector("#disc");
window.historyLog=[];
window.launch=onStage=>{
  const events=[],lease=rounds.begin(),target=onStage?root:node;
  const input=makeOrbitInput(lease,root,e=>events.push(e));
  historyLog.push(events);
  register(target,input,events);
  if(input.mount()!==target)throw Error("MOUNT");
};
window.finish=()=>rounds.close();
launch(false);
</script>"""))
        errors = []
        async with _browser() as browser:
            context = await browser.new_context(
                offline=True, service_workers="block", accept_downloads=False, permissions=[])
            try:
                await context.route("**/*", lambda route: route.abort())
                page = await context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_default_timeout(6000)
                await page.set_content(html)
                await page.wait_for_function("()=>window.historyLog?.length===1")
                await page.locator("#disc").dispatch_event("pointerdown", dict(
                    button=0, buttons=1, pointerId=1, isPrimary=True, pointerType="mouse"))
                await page.mouse.click(40, 40, button="right")
                self.assertEqual(await page.evaluate("historyLog[0]"), [])
                mouse = page.mouse
                stroke = ["down", "start", "move-handler", "move", "end", "pause"]
                for i, method in enumerate(("escape", "leave", "blur", "up"), 1):
                    await mouse.move(40, 40)
                    await mouse.down()
                    await mouse.move(60, 50)
                    self.assertFalse(await page.locator("#disc").evaluate("el=>el.hasPointerCapture(1)"))
                    if method == "escape":
                        await page.keyboard.press("Escape")
                    elif method == "leave":
                        await mouse.move(240, 80)
                    elif method == "blur":
                        await page.locator("#outside").focus()
                    else:
                        await mouse.up()
                    await mouse.move(80, 40)
                    if method != "up":
                        await mouse.up()
                    self.assertEqual(await page.evaluate("historyLog[0]"), stroke * i)
                # Reuse the exact same DOM. No old node or window listener may survive.
                await mouse.down()
                await page.evaluate("launch(true)")
                await mouse.move(100, 50)
                await mouse.up()
                await mouse.move(250, 80)
                await mouse.down()
                await mouse.move(260, 90)
                await mouse.up()
                await page.evaluate("finish()")
                await mouse.click(40, 40)
                self.assertEqual(await page.evaluate("historyLog"),
                                 [stroke * 4 + ["down", "start"], stroke])
                self.assertEqual(errors, [])
            finally:
                await context.close()


if __name__ == "__main__":
    unittest.main()
