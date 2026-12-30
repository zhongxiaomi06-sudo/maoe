"""Synthetic release/cancel discrimination. No project scripts or saved state."""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_browser import _browser  # noqa: E402

MODULE = Path(__file__).with_name("helmet-pointer-session.mjs")
FIXTURE = """
<!doctype html><meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy"
content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<style>body{margin:0}#item{width:110px;height:90px;background:navy;touch-action:none}</style>
<div id="item"></div><script type="module">
__MODULE__
const el=document.getElementById('item')
let id=null, commits=0, cleans=0, presses=0, moves=0, mode='ok', retained
let lastPointer=null, lastEnd=null, lastEscape=null
window.addEventListener('keydown',e=>{if(e.key==='Escape')lastEscape=e},true)
function attach(listen,transfer){
  retained=transfer
  function finish(e){
    if(e.pointerId!==id)return
    lastEnd=e.type
    id=null
    cleans++
    el.removeAttribute('data-active')
    transfer(e.clientX,e.clientY)
    if(mode==='duplicate')transfer(e.clientX,e.clientY)
    if(mode==='late')Promise.resolve().then(()=>transfer(e.clientX,e.clientY))
    if(mode==='blur')window.dispatchEvent(new Event('blur'))
  }
  listen('pointerdown',function(e){
    lastPointer=e.pointerId
    if(el.dataset.locked==='yes')return
    if(this!==el||id!==null)throw Error('LEAK')
    id=e.pointerId
    presses++
    el.dataset.active='yes'
    el.setPointerCapture(id)
    transfer(0,0)
  })
  listen('pointermove',function(e){moves++; transfer(e.clientX,e.clientY)})
  listen('pointerup',finish)
  listen('pointercancel',finish)
  return el
}
function accept(x,y){
  if(id!==null||el.hasAttribute('data-active')||x!==290||y!==120)throw Error('ORDER')
  commits++
}
const mount=()=>pointerSession(el,attach,accept,__OWN_CAPTURE__)
let release=mount()
window.probe={
  state:()=>[presses,cleans,commits,id!==null,moves],
  drag:()=>[el.hasAttribute('data-active'),lastPointer!==null&&el.hasPointerCapture(lastPointer),lastEnd],
  key:()=>[lastEscape.isTrusted,lastEscape.defaultPrevented],
  forgedEscape:()=>window.dispatchEvent(new KeyboardEvent('keydown',{
    key:'Escape',bubbles:true,cancelable:true})),
  late:()=>retained(290,120),
  blur:()=>window.dispatchEvent(new Event('blur')),
  lost:()=>el.releasePointerCapture(id),
  hide:()=>window.dispatchEvent(new Event('pagehide')),
  dispose:()=>release(),
  remount:()=>{ release=mount() },
  forged:()=>el.dispatchEvent(new PointerEvent('pointerup',{
    pointerId:id||1,button:0,isPrimary:true,clientX:290,clientY:120})),
  mode:s=>{mode=s},
  lock:value=>{el.dataset.locked=value},
  guard:()=>{
    try{ mount();return false }catch(e){ if(e.message!=='SESSION_INPUT')return false }
    const spare=document.createElement('div')
    document.body.append(spare)
    try{
      pointerSession(spare,listen=>listen('pointercancel',()=>{}),accept)
      return false
    }catch(e){if(e.message!=='SESSION_BINDING')return false}
    const prior=retained
    const clean=pointerSession(spare,attach,accept)
    retained=prior
    clean()
    spare.remove()
    return true
  }
}
</script>
"""


class Session(unittest.TestCase):
    def test_genuine_and_cancelled_pointer_sessions(self):
        asyncio.run(self.observe(False))

    def test_locked_item_and_ignored_return(self):
        asyncio.run(self.observe(True))

    async def escape_drag(self, page):
        presses, cleans, commits, active, _ = await page.evaluate("probe.state()")
        self.assertFalse(active)
        await page.mouse.move(30, 30)
        await page.mouse.down()
        await page.mouse.move(290, 120, steps=4)
        held = await page.evaluate("probe.state()")
        self.assertEqual(held[:4], [presses+1, cleans, commits, True])
        self.assertTrue(await page.evaluate("probe.forgedEscape()"))
        self.assertEqual(await page.evaluate("probe.key()"), [False, False])
        await page.keyboard.press("a")
        self.assertEqual(await page.evaluate("probe.state()"), held)
        self.assertEqual((await page.evaluate("probe.drag()"))[:2], [True, True])

        await page.keyboard.press("Escape")
        self.assertEqual(await page.evaluate("probe.key()"), [True, True])
        self.assertEqual(await page.evaluate("probe.drag()"), [False, False, "pointercancel"])
        ended = [presses+1, cleans+1, commits, False, held[4]]
        self.assertEqual(await page.evaluate("probe.state()"), ended)
        await page.keyboard.press("Escape")
        self.assertEqual(await page.evaluate("probe.key()"), [True, False])
        await page.mouse.move(40, 40)
        await page.mouse.up()
        await page.evaluate("probe.late()")
        self.assertEqual(await page.evaluate("probe.state()"), ended)

        await page.mouse.move(30, 30)
        await page.mouse.down()
        await page.mouse.move(290, 120, steps=4)
        await page.mouse.up()
        self.assertEqual((await page.evaluate("probe.state()"))[:4],
                         [presses+2, cleans+2, commits+1, False])
        self.assertEqual(await page.evaluate("probe.drag()"), [False, False, "pointerup"])

    async def observe(self, locked):
        async with _browser() as browser:
            ctx = await browser.new_context(offline=True, service_workers="block", has_touch=True,
                                            accept_downloads=False, permissions=[])
            errors = []
            try:
                await ctx.route("**/*", lambda route: route.abort())
                page = await ctx.new_page()
                page.on("pageerror", lambda x: errors.append("SCRIPT"))
                page.on("request", lambda x: errors.append("EXTERNAL"))
                page.set_default_timeout(5000)
                html = FIXTURE.replace("__MODULE__", MODULE.read_text())
                await page.set_content(html.replace("__OWN_CAPTURE__", str(locked).lower()))
                self.assertTrue(await page.evaluate("!!window.probe"))
                self.assertTrue(await page.evaluate("probe.guard()"))
                expected = [0, 0, 0, False]
                await page.keyboard.press("Escape")
                self.assertEqual(await page.evaluate("probe.key()"), [True, False])
                await page.mouse.click(40, 40, button="right")
                await page.evaluate("probe.forged()")
                self.assertEqual((await page.evaluate("probe.state()"))[:4], expected)
                if locked:
                    await page.evaluate("probe.lock('yes')")
                    await page.mouse.move(30, 30)
                    await page.mouse.down()
                    await page.keyboard.press("Escape")
                    self.assertEqual(await page.evaluate("probe.key()"), [True, False])
                    self.assertEqual(await page.evaluate("probe.drag()"), [False, False, None])
                    await page.mouse.move(55, 60)
                    await page.mouse.move(290, 120)
                    await page.mouse.up()
                    self.assertEqual(await page.evaluate("probe.state()"), [0, 0, 0, False, 0])
                    await page.evaluate("probe.lock('no')")
                    await page.mouse.move(30, 30)
                    await page.mouse.down()
                    await page.mouse.move(290, 120)
                    await page.mouse.up()
                    self.assertEqual((await page.evaluate("probe.state()"))[:4], [1, 1, 1, False])
                    await self.escape_drag(page)
                    await page.evaluate("probe.dispose()")
                    self.assertFalse(errors)
                    return
                session = await ctx.new_cdp_session(page)
                for kind, points in [
                    ("touchStart", [dict(x=40, y=40, id=1)]),
                    ("touchMove", [dict(x=90, y=50, id=1)]),
                    ("touchCancel", []),
                ]:
                    await session.send("Input.dispatchTouchEvent",
                                       {"type": kind, "touchPoints": points})
                await session.detach()
                expected = [1, 1, 0, False]
                self.assertEqual((await page.evaluate("probe.state()"))[:4], expected)
                for cause in ("early", "inside", "uncaptured", "normal", "lost", "blur", "hide",
                              "duplicate", "blurInEnd", "late", "dispose", "normal"):
                    with self.subTest(cause=cause):
                        behavior = {"duplicate": "duplicate", "late": "late", "blurInEnd": "blur"}
                        await page.evaluate("s=>probe.mode(s)", behavior.get(cause, "ok"))
                        await page.mouse.move(30, 30)
                        await page.mouse.down()
                        expected[0] += 1
                        expected[3] = True
                        if cause in ("early", "inside", "uncaptured"):
                            moves = (await page.evaluate("probe.state()"))[4]
                            await page.evaluate("probe.lost()")
                            if cause == "uncaptured":
                                await page.keyboard.press("Escape")
                                self.assertEqual(await page.evaluate("probe.key()"), [True, False])
                            elif cause == "inside":
                                await page.mouse.move(45, 44)
                            else:
                                await page.mouse.move(290, 120)
                            expected[1] += 1
                            expected[3] = False
                            ended = [*expected, moves]
                            self.assertEqual(await page.evaluate("probe.state()"), ended)
                            await page.mouse.up()
                            self.assertEqual(await page.evaluate("probe.state()"), ended)
                            continue
                        await page.mouse.move(290, 120, steps=4)
                        await page.evaluate("probe.forged();probe.late()")
                        actual = await page.evaluate("probe.state()")
                        self.assertEqual(actual[:4], expected)
                        self.assertGreater(actual[4], 0)
                        if cause in ("lost", "blur", "hide", "dispose"):
                            await page.evaluate(f"probe.{cause}()")
                            if cause == "lost":
                                await page.mouse.move(291, 120)
                        await page.mouse.up()
                        await page.evaluate("probe.late()")
                        expected[1] += 1
                        expected[3] = False
                        if cause in ("normal", "late"):
                            expected[2] += 1
                        self.assertEqual((await page.evaluate("probe.state()"))[:4], expected)
                        if cause == "dispose":
                            await page.evaluate("probe.dispose();probe.remount()")
                await self.escape_drag(page)
                await page.evaluate("probe.dispose()")
                self.assertFalse(errors)
            finally:
                await ctx.close()


if __name__ == "__main__":
    unittest.main()
