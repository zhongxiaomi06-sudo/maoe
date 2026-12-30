"""Offline browser regression for the bundled synthetic collection only."""

import asyncio
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from helmet_browser import _browser  # noqa: E402
from helmet_session import ROUNDS  # noqa: E402

NODE = HERE.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
START = """<!doctype html><meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy"
content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<style>
body{margin:0}
#stage{position:relative;width:650px;height:440px;touch-action:none}
#stage div{position:absolute;inset:0;pointer-events:none}
#stage .item{width:100px;height:100px;pointer-events:auto;touch-action:none;background:blue}
#stage .goal{width:160px;height:120px;background:navy}
#stage .moving{z-index:3}
#stage .item[data-locked=yes]{background:green}
button{display:block;width:120px;height:50px}
</style><main id="stage"></main><button id="restart">Restart</button><script type="module">
"""
BRIDGE = """
const owner=makeRounds(),root=document.getElementById('stage')
let round=0,total=0
function element(tag,parent){
  const el=document.createElement(tag)
  parent?.append(el)
  return el
}
function mount(){
  const lease=owner.begin()
  round++
  root.replaceChildren()
  const context={stage:root,plan:{background:'sky'}}
  let misses=0,hits=0,pulses=0,done=0,elapsed=0,start=null
  const sound={miss(){misses++},hit(){hits++}}
  function picture(el,key,variant){el.className=key}
  function makePulse(parent){
    if(parent!==root)throw Error('ROOT')
    return {flash(el,n,distance){
      if(!lease.active()||el.dataset.locked!=='yes'||n!==++pulses||
          el.classList.contains('moving')||el.style.transform||
          !Number.isFinite(distance)||distance<=0)throw Error('HANDOFF')
    }}
  }
  function schedule(fn,delay){
    if(delay!==620||start!==null||hits!==3)throw Error('DELAY')
    start=performance.now()
    lease.after(delay,fn)
  }
  function complete(ctx){
    if(ctx!==context||!lease.active()||start===null||done)throw Error('COMPLETION')
    elapsed=performance.now()-start
    done++
    total++
  }
  const register=__maoeMount(element,picture,makePulse,sound,complete,schedule,
    pointerSession,lease.own)
  register(context)
  window.probe=()=>({
    round,hits,misses,pulses,done,total,elapsed,pending:lease.pending(),
    marks:root.querySelectorAll('.item[data-locked=yes]').length,
    moving:root.querySelectorAll('.moving').length,
    shifted:Array.from(root.querySelectorAll('.item')).filter(el=>el.style.transform).length,
    meter:root.querySelector('i').textContent===hits+'/3'
  })
}
document.getElementById('restart').addEventListener('click',mount)
mount()
</script>"""


def markup():
    script = subprocess.run(
        [NODE, "--input-type=module", "-"],
        cwd=HERE,
        input=(b"import {syntheticMount} from './helmet-gesture.mjs';"
               b"process.stdout.write((await syntheticMount()).script);"),
        capture_output=True,
        check=True,
        timeout=15,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
    ).stdout.decode("utf-8")
    pointer = (HERE / "helmet-pointer-session.mjs").read_text(encoding="utf-8")
    return "\n".join((START, pointer, ROUNDS, script, BRIDGE))


class GestureMount(unittest.TestCase):
    def test_offline_collection(self):
        asyncio.run(self.observe())

    async def observe(self):
        html = markup()
        async with _browser() as browser:
            ctx = await browser.new_context(
                offline=True, service_workers="block", has_touch=True,
                accept_downloads=False, permissions=[], viewport=dict(width=800, height=560),
            )
            errors = []
            try:
                await ctx.route("**/*", lambda route: route.abort())
                page = await ctx.new_page()
                page.on("pageerror", lambda _: errors.append("SCRIPT"))
                page.on("request", lambda _: errors.append("EXTERNAL"))
                page.set_default_timeout(5000)
                await page.set_content(html)
                await page.wait_for_function("()=>!!window.probe")

                async def check(turn, hits=0, misses=0, done=0, total=0):
                    row = await page.evaluate("probe()")
                    elapsed = row.pop("elapsed")
                    self.assertEqual(row, dict(
                        round=turn, hits=hits, misses=misses, pulses=hits, done=done, total=total,
                        pending=hits == 3 and not done, marks=hits, moving=0, shifted=0, meter=True,
                    ))
                    if done:
                        self.assertGreaterEqual(elapsed, 620)
                    else:
                        self.assertEqual(elapsed, 0)
                    self.assertFalse(errors)

                async def drag(index, x=480, release=True):
                    await page.mouse.move(70, 70 + index * 140)
                    await page.mouse.down()
                    await page.mouse.move(x, 210, steps=4)
                    if release:
                        await page.mouse.up()

                await check(1)
                # Move into the goal before an actual browser cancellation.
                session = await ctx.new_cdp_session(page)
                try:
                    for kind, points in (
                        ("touchStart", [dict(x=70, y=70, id=1)]),
                        ("touchMove", [dict(x=480, y=210, id=1)]),
                        ("touchCancel", []),
                    ):
                        await session.send("Input.dispatchTouchEvent",
                                           {"type": kind, "touchPoints": points})
                        if kind == "touchMove":
                            await page.wait_for_function("""()=>{
                              const box=document.querySelector('.moving')?.getBoundingClientRect()
                              return probe().shifted===1&&box?.left>=400&&box?.right<=560
                            }""")
                finally:
                    await session.detach()
                await check(1)
                # The 100px square at x=366 overlaps by exactly 16px of its width.
                await drag(0, 366)
                await check(1, 0, 1)
                await drag(0, 367)
                await check(1, 1, 1)
                await drag(0)
                await check(1, 1, 1)
                await drag(1)
                await check(1, 2, 1)
                await drag(2)
                await check(1, 3, 1)
                await page.mouse.click(60, 465)
                await check(2)
                await page.wait_for_timeout(700)
                await check(2)
                # Keyboard restart disposes an active, captured mouse drag.
                await drag(1, release=False)
                self.assertEqual((await page.evaluate("probe()"))["moving"], 1)
                await page.locator("#restart").focus()
                await page.keyboard.press("Enter")
                await page.mouse.up()
                await check(3)
                for index in (2, 0, 1):
                    await drag(index)
                await check(3, 3)
                await page.wait_for_function("()=>probe().done===1")
                await check(3, 3, done=1, total=1)
                await page.mouse.click(60, 465)
                await check(4, total=1)
            finally:
                await ctx.close()


if __name__ == "__main__":
    unittest.main()
