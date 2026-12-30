"""Press registration, cancellation and keyboard checks with local fixtures only."""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_browser import _browser  # noqa: E402
from helmet_hold_clock import HOLD_CLOCK  # noqa: E402
from helmet_hold_input import HOLD_INPUT  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402
from helmet_session_test import simulate  # noqa: E402

REGISTER = r"""
function register(node,input,clock,record){
  Object.defineProperty(node,"addEventListener",{configurable:true,
    value:(...args)=>input.listen(node,...args)});
  let token;
  function expect(ok){if(!ok)throw Error("DISPATCH")}
  function begin(event){
    expect(this===node&&arguments.length===1&&event.type==="pointerdown"&&event.isTrusted);
    record.starts++;
    event.preventDefault();
    token=clock.setInterval(()=>record.beats++,260);
  }
  function end(){
    expect(this===node&&arguments.length===0);
    record.ends++;
    clock.clearInterval(token);
  }
  node.addEventListener("pointerdown",begin);
  for(const name of ["pointerup","pointercancel","pointerleave"])node.addEventListener(name,end);
  node.addEventListener("keydown",function(event){
    expect(this===node&&arguments.length===1&&event.type==="keydown"&&event.isTrusted);
    record.keys.push(event.key);
  });
  delete node.addEventListener;
}
"""

FIXTURE = r"""
class Surface {
  listeners=new Map();
  addEventListener(type,handler,{signal}){
    assert(!this.listeners.has(type));
    this.listeners.set(type,handler);
    signal.addEventListener("abort",()=>this.listeners.delete(type),{once:true});
  }
  fire(type,extra={}){
    this.listeners.get(type)?.({type,target:this,isTrusted:true,preventDefault(){},...extra});
  }
}
const window=new Surface(),document=new Surface();
document.getElementById=()=>null;
class HTMLElement extends Surface {
  ownerDocument=document;
  isConnected=true;
  role="button";
  tabIndex=0;
  getAttribute(key){return key==="role"?this.role:String(this.tabIndex)}
  contains(node){return node.parentElement===this}
  focus(){document.activeElement=this}
}
const root=new HTMLElement(),node=new HTMLElement();
node.parentElement=root;
const lease=rounds.begin(),clock=makeHoldClock(lease),input=makeHoldInput(lease,clock);
const record={starts:0,ends:0,beats:0,keys:[]};
const point={isPrimary:true,pointerId:5,pointerType:"mouse",button:0,buttons:1};
function down(more={}){node.fire("pointerdown",{...point,...more})}
function reject(f){assert.throws(f,/HOLD_INPUT/)}
"""


def run_input(test):
    simulate(HOLD_CLOCK + HOLD_INPUT + REGISTER + FIXTURE + test)


class HoldInput(unittest.TestCase):
    def test_decode_gate_only_prevents_new_input(self):
        run_input(r"""
register(node,input,clock,record);
input.mount(root);
node.focus();
const original=node.getAttribute.bind(node);
node.getAttribute=name=>name==="aria-busy"?"true":original(name);
down();
node.fire("keydown",{key:"Enter"});
assert.equal(record.starts,0);
assert.deepEqual(record.keys,[]);
node.getAttribute=original;
down();
assert.equal(record.starts,1);
node.getAttribute=name=>name==="aria-busy"?"true":original(name);
node.fire("pointerup",point);
assert.equal(record.ends,1);
""")

    def test_only_the_original_five_listeners_on_one_connected_control(self):
        self.assertTrue(HOLD_INPUT.isascii())
        run_input(r"""
assert(Object.isFrozen(input));
assert.deepEqual(Object.keys(input).sort(),["listen","mount","stop"]);
assert.equal(globalThis.makeHoldInput,undefined);
reject(()=>makeHoldInput(lease,clock));
reject(()=>input.listen(node,"click",()=>{}));
reject(()=>input.listen(node,"pointerup",()=>{},false));
reject(()=>input.listen(node,"keydown",{}));
reject(()=>input.listen(node,"pointerdown",()=>{}));
reject(()=>input.listen(node,"pointerleave",e=>{}));
reject(()=>input.listen({},"pointerup",()=>{}));
const finish=()=>{},begin=e=>{};
input.listen(node,"pointerdown",begin);
reject(()=>input.listen(node,"pointerdown",begin));
reject(()=>input.listen(root,"pointerup",finish));
input.listen(node,"pointerleave",finish);
reject(()=>input.listen(node,"pointercancel",()=>{}));
input.listen(node,"pointercancel",finish);
input.listen(node,"pointerup",finish);
reject(()=>input.mount(root));
input.listen(node,"keydown",e=>{});
node.isConnected=false;
reject(()=>input.mount(root));
node.isConnected=true;
reject(()=>input.mount(new HTMLElement()));
node.role="link";
reject(()=>input.mount(root));
node.role="button";node.tabIndex=-1;
reject(()=>input.mount(root));
node.tabIndex=0;
assert.equal(node.listeners.size,0);
assert.equal(input.mount(root),node);
assert.equal(node.id,"press");
reject(()=>input.mount(root));
reject(()=>input.listen(node,"keydown",e=>{}));
input.stop();input.stop();
reject(()=>input.mount(root));
assert.equal(node.listeners.size+document.listeners.size+window.listeners.size,0);
""")

    def test_foreign_pointer_and_untrusted_events_never_start_or_end_a_hold(self):
        run_input(r"""
register(node,input,clock,record);input.mount(root);
for(const bad of [{isTrusted:false},{button:2},{buttons:3},{isPrimary:false},
    {pointerType:"touch"},{pointerType:"pen"},{pointerId:null}])down(bad);
assert.equal(jobs.size,0);
for(const type of ["pointercancel","lostpointercapture","pointerleave","pointerup"]){
  down();down();
  const active=job();
  node.fire(type,{...point,pointerId:7});
  node.fire(type,{...point,isTrusted:false});
  assert.equal(job(),active);
  wake(active,time+260);
  node.fire(type,point);
  node.fire("pointerup",point);
  assert.equal(jobs.size,0);
}
assert.deepEqual(record,{starts:4,ends:4,beats:4,keys:[]});
""")

    def test_hidden_page_blur_restart_and_late_callbacks(self):
        run_input(r"""
register(node,input,clock,record);input.mount(root);
down();
document.hidden=true;
document.fire("visibilitychange");
down();
assert.equal(jobs.size,0);
document.hidden=false;
down();
window.fire("blur");
assert.equal(jobs.size,0);
assert.equal(record.ends,2);
down();
const stale=job(),staleStart=node.listeners.get("pointerdown");
rounds.begin();
assert.equal(jobs.size,0);
assert.equal(node.listeners.size+document.listeners.size+window.listeners.size,0);
wake(stale,500);
staleStart({...point,target:node,isTrusted:true,type:"pointerdown",preventDefault(){}});
assert.equal(record.starts,3);
assert.equal(record.beats,0);
assert.equal(jobs.size,0);
""")

    def test_keys_require_focus_and_a_fresh_unmodified_press(self):
        run_input(r"""
register(node,input,clock,record);input.mount(root);
function press(key,more={}){node.fire("keydown",{key,...more})}
press("Enter");
node.focus();
for(const bad of [{repeat:true},{isTrusted:false},{isComposing:true},{shiftKey:true},
    {altKey:true},{metaKey:true},{ctrlKey:true},{target:root}])press("Enter",bad);
press("Tab",{preventDefault(){throw Error("TAB")}});
press("a");
assert.deepEqual(record.keys,[]);
press(" ");
press("Enter");
down();
assert.equal(record.starts,0);
node.fire("keyup",{key:" "});
press("Enter");
node.fire("blur");
node.focus();
press(" ");
assert.deepEqual(record.keys,[" ","Enter"," "]);
node.fire("keyup",{key:" "});
down();
node.fire("pointermove",{...point,buttons:3});
assert.equal(record.ends,1);
down();
input.stop();
assert.equal(record.ends,2);
assert.equal(jobs.size,0);
press("Enter");
down();
assert.equal(record.starts,2);
assert.equal(record.keys.length,3);
""")

    def test_down_and_end_failures_cannot_leave_a_timer_running(self):
        run_input(r"""
for(const fail of ["start","end"]){
  const lease=rounds.begin(),clock=makeHoldClock(lease),input=makeHoldInput(lease,clock);
  const target=new HTMLElement();target.parentElement=root;
  function finish(){if(fail==="end")throw Error("END")}
  for(const name of ["pointerup","pointerleave","pointercancel"])
    input.listen(target,name,finish);
  input.listen(target,"pointerdown",e=>{
    clock.setInterval(()=>{},260);
    if(fail==="start")throw Error("START");
  });
  input.listen(target,"keydown",e=>{});
  input.mount(root);
  if(fail==="start")assert.throws(()=>target.fire("pointerdown",point),/START/);
  else{
    target.fire("pointerdown",point);
    assert.throws(()=>target.fire("pointerup",point),/END/);
  }
  assert.equal(jobs.size,0);
}
""")

    def test_offline_mouse_keyboard_and_restart(self):
        asyncio.run(self.observe())

    async def observe(self):
        html = """<!doctype html><meta charset=utf-8>
        <meta http-equiv="Content-Security-Policy"
              content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
        <style>main div{width:160px;height:100px}</style>
        <main></main><button id=again>Restart</button><script type=module>"""
        html += "\n".join((ROUNDS, HOLD_CLOCK, HOLD_INPUT, REGISTER, r"""
const rounds=makeRounds(),root=document.querySelector("main");
window.records=[];
window.start=()=>{
  const lease=rounds.begin(),clock=makeHoldClock(lease),input=makeHoldInput(lease,clock);
  const node=document.createElement("div"),record={starts:0,ends:0,beats:0,keys:[]};
  records.push(record);
  node.tabIndex=0;node.setAttribute("role","button");
  register(node,input,clock,record);
  root.replaceChildren(node);
  input.mount(root);
};
document.querySelector("#again").onclick=start;
start();
</script>"""))
        errors = []
        async with _browser() as browser:
            ctx = await browser.new_context(
                offline=True, service_workers="block", accept_downloads=False, permissions=[])
            try:
                await ctx.route("**/*", lambda route: route.abort())
                page = await ctx.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)[:80]))
                page.set_default_timeout(6000)
                await page.set_content(html)
                await page.locator("#press").wait_for()
                await page.keyboard.press("Tab")
                self.assertEqual(await page.evaluate("document.activeElement.id"), "press")
                await page.keyboard.down("Space")
                await page.keyboard.down("Space")
                await page.keyboard.press("Enter")
                await page.keyboard.up("Space")
                await page.keyboard.press("Enter")
                await page.keyboard.press("Shift+Enter")
                await page.keyboard.press("Tab")
                self.assertEqual(await page.evaluate("document.activeElement.id"), "again")
                await page.mouse.move(40, 40)
                await page.mouse.down()
                await page.wait_for_function("()=>records[0].beats>=1")
                await page.keyboard.press("Space")
                await page.mouse.move(260, 40)
                await page.mouse.up()
                partial = await page.evaluate("records[0]")
                self.assertEqual(partial["keys"], [" ", "Enter"])
                self.assertEqual((partial["starts"], partial["ends"]), (1, 1))
                await page.mouse.move(40, 40)
                for method in ["escape", "blur", "up"]:
                    await page.mouse.down()
                    if method == "escape":
                        await page.keyboard.press("Escape")
                    elif method == "blur":
                        await page.locator("#again").focus()
                    else:
                        await page.mouse.up()
                    self.assertTrue(await page.evaluate("records[0].starts===records[0].ends"))
                    if method != "up":
                        await page.mouse.up()
                await page.mouse.down()
                await page.evaluate("start()")
                await page.mouse.up()
                before = await page.evaluate("records")
                self.assertEqual(before[0]["starts"], 5)
                self.assertEqual(before[1], dict(starts=0, ends=0, beats=0, keys=[]))
                await page.wait_for_timeout(360)
                self.assertEqual(await page.evaluate("records"), before)
                await page.keyboard.press("Tab")
                await page.keyboard.press("Enter")
                self.assertEqual(await page.evaluate("records[1].keys"), ["Enter"])
                self.assertEqual(errors, [])
            finally:
                await ctx.close()


if __name__ == "__main__":
    unittest.main()
