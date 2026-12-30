"""Browser-only observation of a pinned, untouched illustrated game.

No physics invocation, state import, scripted DOM events or page rewriting.
The fixed clock sets browser time, never the game's state or its inputs.
"""

import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone

import engineering_ui as ui
import helmet as h
import helmet_browser as desktop

check = h.check
SIZES = ((1366, 768), (1920, 1080))
BASE = "https://field.invalid/desktop/volume/"
TYPES = {"html": ("document", "text/html"), "js": ("script", "text/javascript"),
         "png": ("image", "image/png")}
STAGES = ("SETUP", "LOAD", "SELECT", "START", "KEY", "JUMP", "FINISH", "CAPTURE",
          "NEXT", "RESET", "POLICY", "CLOSE")


def timings(course):
    """A release inside the tick, strictly after the previous physics sample."""
    times = []
    for tick in course["releases"]:
        check(type(tick) is int and 0 < abs(tick) <= course["frames"], "CLOCK_RANGE")
        up = ((abs(tick) - 1) * 1000) // 120 + 1
        hold = 60 if tick > 0 else (220 if not times and up < 300 else 300)
        down = up - hold
        check((not times and down >= 0) or (times and down >= times[-1][1] + 20),
              "CLOCK_SPACING")
        times.append([down, up])
    check(times and times[-1][1] <= (course["frames"] * 1000 + 119) // 120, "CLOCK_RANGE")
    return times


def sequence(routes, mode):
    check(mode in ("controlled", "realtime"), "CLOCK_MODE")
    check(len(routes) == 8 and [r["level"] for r in routes] == list(range(1, 9)), "CLOCK_ROUTES")
    return routes if mode == "controlled" else routes[1:2]


# Every entry is read from an ordinary UI node. Listeners are independent of
# the game's input bridge and only observe native events in capture phase.
_OBSERVE = r"""
(()=>{
  const by=id=>document.getElementById(id);
  const inside=e=>{
    const r=e.getBoundingClientRect();
    return r.width>0&&r.height>0&&r.left>=0&&r.right<=innerWidth+1&&
      r.top>=0&&r.bottom<=innerHeight+1&&e.checkVisibility({visibilityProperty:true,
      opacityProperty:true})&&e.scrollWidth<=e.clientWidth+2&&e.scrollHeight<=e.clientHeight+2;
  };
  let epoch=performance.now(),button="",down=null,clicks=0,ok=true;
  const log=[];
  const valid=e=>e.isTrusted&&e.code==="Space"&&!e.isComposing&&!e.repeat&&
    !e.altKey&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&
    [by("play"),document.body,document.documentElement].includes(e.target);
  addEventListener("keydown",e=>{
    if(!valid(e)||down!==null){ok=false;return}
    down=[e.timeStamp,performance.now()];
  },true);
  addEventListener("keyup",e=>{
    if(!valid(e)||down===null){ok=false;return}
    const duration=e.timeStamp-down[0],now=performance.now();
    if(!(duration>0&&duration<3000))ok=false;
    log.push([Math.round(down[1]-epoch),Math.round(now-epoch),Math.floor(duration)]);
    down=null;
  },true);
  addEventListener("click",e=>{
    const target=e.target.closest("button");
    if(!e.isTrusted||down!==null||e.button!==0||!target)ok=false;
    button=target?.id;clicks++;epoch=performance.now();log.length=0;
  },true);
  Object.defineProperty(window,"rhythmTime",{value:()=>performance.now()-epoch});
  Object.defineProperty(window,"readRhythm",{value:()=>({
    ok:ok&&!down&&!document.hidden&&window.__maoeDenied===false,
    button,clicks,elapsed:performance.now()-epoch,log,
    level:by("level").textContent,round:by("round").textContent,
    cleared:by("cleared").textContent,phase:by("phase").textContent,
    jump:by("jump").textContent,short:by("short").textContent,long:by("long").textContent,
    status:by("phase").className,ready:!by("ready").hidden,
    next:by("next").hidden?"":by("next").textContent,
    selected:Array.from({length:8},(_,i)=>by("level"+(i+1)).ariaPressed==="true"),
    stamps:Array.from({length:8},(_,i)=>by("level"+(i+1)).dataset.passed==="true"),
    visible:["phase","play","cleared","level","round","jump","short","long","restart",
      ...Array.from({length:8},(_,i)=>"level"+(i+1)),...(by("next").hidden?[]:["next"])].every(
        id=>inside(by(id)))
  })});
})()
"""


def _keys(points, log, fixed):
    check(len(log) == len(points), "CLOCK_KEYS")
    previous = -1
    for (start, end), sample in zip(points, log, strict=True):
        check(type(sample) is list and len(sample) == 3 and
              all(type(n) is int and 0 <= n < 180000 for n in sample), "CLOCK_TIME")
        a, b, duration = sample
        check(0 < duration < 3000 and previous < a < b and (duration >= 220) == (end-start >= 220),
              "CLOCK_HOLD")
        previous = b
        if fixed:
            check(sample == [start, end, end-start], "CLOCK_OFFSET")


def _check(row, course, n, button, clicks, fixed, end=False, reset=False):
    level = 1 if reset else course["level"]
    round_no = 10 if reset else level+1 if fixed else 2
    check(row["ok"] and row["ready"] and row["button"] == button and row["clicks"] == clicks,
          "CLOCK_INPUT_EVENT")
    check(row["visible"], "CLOCK_LAYOUT")
    check(row["level"] == str(level) and row["round"] == str(round_no)
          and row["selected"] == [i == level for i in range(1, 9)], "CLOCK_ROUND")
    _keys(timings(course)[:n], row["log"], fixed)
    short = sum(r > 0 for r in course["releases"][:n])
    check(row["long"] == str(n-short) and row["short"] == str(short), "CLOCK_CONSUME")
    check(row["jump"] == str(n), "CLOCK_LAUNCH")
    passed = ((level-1) if fixed else 0) + int(end)
    check(row["cleared"] == str(passed) and row["stamps"] ==
          [i <= passed if fixed else end and i == level for i in range(1, 9)], "CLOCK_STAMPS")
    if end:
        expected = ("八关通关", "再玩一轮") if passed == 8 else ("到达终点", "下一关")
        check(row["status"] == "reached" and (row["phase"], row["next"]) == expected,
              "CLOCK_GOAL")
    else:
        check(row["status"] == "" and not row["next"], "CLOCK_EARLY")
        if fixed and not n:
            # Only the first course guarantees a grounded spawn.
            allowed = ("准备起跳",) if level == 1 else ("准备起跳", "空中")
            check(row["phase"] in allowed, "CLOCK_START")


async def _play(browser, files, size, routes, mode, progress):
    width, height = size
    fixed = mode == "controlled"
    viewport = dict(width=width, height=height)
    ctx = await browser.new_context(viewport=viewport, screen=viewport, offline=True,
                                    permissions=[], accept_downloads=False, service_workers="block",
                                    locale="zh-CN", timezone_id="UTC", device_scale_factor=1)
    index = BASE + "index.html"
    seen, done, bad = [], [], []
    allowed = {BASE+k: (*TYPES[k.rsplit(".", 1)[1]], v) for k, v in files.items()}
    headers = ui.headers(files["index.html"].decode("utf-8"))
    headers["Content-Security-Policy"] += (
        "; img-src 'self'; object-src 'none'; manifest-src 'none'; font-src 'none'")
    pictures, logs = progress["pictures"], progress["logs"]

    async def intercept(route):
        q = route.request
        if (q.url not in allowed or q.url in seen or q.method != "GET" or
                q.resource_type != allowed[q.url][0] or q.redirected_from is not None or
                q.frame != page.main_frame or q.is_navigation_request() != (q.url == index)):
            bad.append("CLOCK_ROUTE")
            await route.abort()
            return
        seen.append(q.url)
        _, mime, blob = allowed[q.url]
        await route.fulfill(body=blob, content_type=mime, headers=headers)

    async def socket(ws):
        bad.append("CLOCK_SOCKET")
        await ws.close()

    def clean():
        check(not bad, bad[0] if bad else "CLOCK_POLICY")

    async def read():
        clean()
        sample = await page.evaluate("readRhythm()")
        clean()
        return sample

    async def click(name):
        b = await page.locator("#"+name).bounding_box(timeout=4000)
        check(b is not None, "CLOCK_BUTTON")
        await page.mouse.click(b["x"]+b["width"]/2, b["y"]+b["height"]/2)

    async def capture():
        progress["stage"] = "CAPTURE"
        image = await page.screenshot(type="png", scale="css", full_page=False, timeout=20000)
        clean()
        pictures.append(image)

    async def advance(target):
        nonlocal offset
        if fixed:
            check(offset <= target, "CLOCK_BACKWARD")
            while offset < target:
                span = min(320, target-offset)
                await page.clock.fast_forward(span)
                offset += span
        else:
            now = await page.evaluate("rhythmTime()")
            if now < target:
                await asyncio.sleep((target-now)/1000)

    try:
        await ctx.route("**/*", intercept)
        await ctx.route_web_socket("**/*", socket)
        await ctx.add_init_script(script=ui.GUARD)
        page = await ctx.new_page()
        for name in ("page", "serviceworker", "requestfailed"):
            ctx.on(name, lambda *_: bad.append("CLOCK_CONTEXT"))
        for name in ("frameattached", "pageerror", "popup", "crash", "dialog", "download", "worker"):
            page.on(name, lambda *_: bad.append("CLOCK_PAGE"))
        page.on("console", lambda m: bad.append("CLOCK_CONSOLE") if m.type == "error" else None)
        ctx.on("requestfinished", lambda q: done.append(q.url))
        if fixed:
            t = datetime(2020, 1, 1, tzinfo=timezone.utc)
            await page.clock.install(time=t)
            await page.clock.pause_at(t+timedelta(seconds=3))
        progress["stage"] = "LOAD"
        await page.goto(index, wait_until="load", timeout=30000)
        await page.evaluate("document.fonts.ready.then(()=>true)")
        for _ in range(200):
            clean()
            if await page.evaluate("!document.getElementById('ready').hidden"):
                break
            await asyncio.sleep(.05)
        else:
            raise ValueError("CLOCK_NOT_READY")
        await page.evaluate(_OBSERVE)
        check(set(seen) == set(allowed), "CLOCK_ASSETS")
        button = "restart" if fixed else "level2"
        for clicks, course in enumerate(sequence(routes, mode), 1):
            progress.update(stage="SELECT" if clicks == 1 else "NEXT", level=course["level"], index=0, latest=[])
            await click(button)
            offset = 0
            progress["stage"] = "START"
            _check(await read(), course, 0, button, clicks, fixed)
            if fixed:
                await capture()
            times = timings(course)
            for n, (down, up) in enumerate(times, 1):
                progress.update(stage="KEY", index=n)
                await advance(down)
                await page.keyboard.down("Space")
                await advance(up)
                await page.keyboard.up("Space")
                progress["stage"] = "JUMP"
                if fixed:
                    await advance(up+20)
                else:
                    # Observe the frame consuming the release without spending
                    # the budget for the following press waiting on the DOM.
                    cutoff = min(up+150, times[n][0]-8) if n < len(times) else up+150
                    while True:
                        seen_count, now = await page.evaluate(
                            "[Number(document.getElementById('short').textContent)+"
                            "Number(document.getElementById('long').textContent),rhythmTime()]")
                        if seen_count >= n or now >= cutoff:
                            break
                        await asyncio.sleep(.004)
                row = await read()
                progress["latest"] = row["log"][-1] if row["log"] else []
                # A terminal event could coincide with the final launch.
                _check(row, course, n, button, clicks, fixed,
                       end=n == len(times) and row["status"] == "reached")
                if n == 1:
                    logs.append([])
                logs[-1].append(progress["latest"])
                progress["verified"] += 1
            progress["stage"] = "FINISH"
            await advance(max(up+20, (course["frames"]*1000+119)//120 + (35 if fixed else 500)))
            row = await read()
            _check(row, course, len(times), button, clicks, fixed, end=True)
            check(logs[-1] == row["log"], "CLOCK_KEYS")
            await capture()
            button = "next"
        if fixed:
            progress.update(stage="RESET", level=1, index=0)
            await click("next")
            _check(await read(), routes[0], 0, "next", 9, True, reset=True)
            await capture()
        progress["stage"] = "POLICY"
        clean()
        check(page.url == index and Counter(seen) == Counter(done) and
              set(seen) == set(allowed) and not await page.evaluate("window.__maoeDenied"),
              "CLOCK_REQUESTS")
    except ValueError as exc:
        # Retain a failed action's screen only when still on the pinned page.
        # Never continue the route to obtain a better frame.
        if (h.reason(exc) in {"CLOCK_HOLD", "CLOCK_OFFSET", "CLOCK_LAUNCH",
                             "CLOCK_EARLY", "CLOCK_STAMPS", "CLOCK_CONSUME",
                             "CLOCK_GOAL", "CLOCK_LAYOUT", "CLOCK_ROUND"}
                and progress["stage"] in ("JUMP", "FINISH") and not bad and
                page.url == index and set(seen) == set(allowed) and
                not await page.evaluate("window.__maoeDenied")):
            png = await page.screenshot(type="png", scale="css", timeout=15000)
            clean()
            pictures.append(png)
        raise
    finally:
        await ctx.close()
    clean()
    progress["stage"] = "CLOSE"


async def run(files, routes, mode):
    result = []
    async with desktop._browser(raster_2d=True) as browser:
        for size in SIZES:
            state = dict(stage="SETUP", pictures=[], logs=[], level=0, index=0, verified=0, latest=[])
            try:
                await asyncio.wait_for(_play(browser, files, size, routes, mode, state), 300)
            except Exception as exc:
                code = h.reason(exc)
                state["code"] = (code if code.startswith("CLOCK_") else
                                 "CLOCK_TIMEOUT" if isinstance(exc, TimeoutError) else "CLOCK_BROWSER")
            result.append(state)
    return result
