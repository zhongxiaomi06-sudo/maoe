"""Isolated, one-shot world start. The module-load observer keeps its zero-worker policy."""

import asyncio
from collections import Counter
import hashlib
from pathlib import Path
import re

import engineering_ui as ui
import helmet_browser as desktop
import helmet_probe as compute
import helmet_world_probe as host

CODES = frozenset("TERRAIN_"+s for s in """
ATTRIBUTE BOUNDS BROWSER CLOSE EMPTY FACTORY FLAT GEOMETRY GROUP HOST INDEX INSTANCE
LIMIT LINK MESSAGES NUMBER OBSERVER ORDER ORIGIN POLICY POSITION READY_TIMEOUT RECEIPT
SIZE THREAD TIMEOUT
""".split())
EXTRA = frozenset()
_KEYS = set("pool sent received detailSent detailReceived bytes visible hidden vertices triangles".split())


def _check(ok, code="TERRAIN_POLICY"):
    if not ok:
        raise ValueError(code)


def validate(sample):
    _check(type(sample) is dict and set(sample) == _KEYS | {"requests", "closed", "ready"}
           and sample["ready"] is sample["closed"] is True and
           all(type(sample[k]) is int for k in _KEYS | {"requests"}), "TERRAIN_RECEIPT")
    p, n, t = sample["pool"], sample["vertices"], sample["triangles"]
    _check(2 <= p <= 4 and sample["requests"] == p+3 and
           0 <= sample["detailReceived"] <= sample["detailSent"] <= 2048 and
           1 <= sample["visible"] <= sample["received"] <= sample["sent"] <= p*2048 and
           0 <= sample["hidden"] <= 4096-sample["visible"] and
           3*sample["visible"] <= n <= 500_000*sample["visible"] and
           sample["visible"] <= t <= 1_000_000*sample["visible"] and
           36*n+12*t <= sample["bytes"] <= 192*1024**2, "TERRAIN_RECEIPT")


def _observer():
    return Path(__file__).with_name("helmet-terrain-observer.js").read_bytes()


def observer_digest():
    return hashlib.sha256(_observer()).hexdigest()


def _phase(ground):
    # These observers are fixed engine code. No path, callback, or name is
    # accepted from a request. The older entry always uses the original probe.
    if type(ground) is not bool:
        import helmet_density_probe as density
        if type(ground) is not density.Phase:
            import helmet_landscape_probe as landscape
            if type(ground) is not landscape.Phase:
                import helmet_relief_probe as relief
                if type(ground) is not relief.Phase:
                    import helmet_excavate_probe as excavate
                    if type(ground) is not excavate.Phase:
                        _check(_live(ground), "TERRAIN_OBSERVER")
        return ground
    if ground:
        import helmet_ground_probe as phase
    else:
        import helmet_terrain_probe as phase
    return phase


def _live(ground):
    if type(ground) is bool:
        return False
    import helmet_strike_probe as strike
    return type(ground) is strike.Phase


def _display(ground):
    if type(ground) is bool:
        return False
    import helmet_landscape_probe as landscape
    if type(ground) is landscape.Phase:
        return True
    import helmet_relief_probe as relief
    return type(ground) is relief.Phase


def _prepare(scripts, digests, roles, point, proof, *, ground=False):
    _check(type(scripts) is type(digests) is dict and
           set(scripts) == set(digests) == {"host", "mesh", "detail"} and
           all(type(v) is bytes and 0 < len(v) <= 16_000_000 and
               hashlib.sha256(v).hexdigest() == digests[k] for k, v in scripts.items()) and
           len(set(digests.values())) == 3)
    host.validate_roles(roles)
    _check(type(point) is str and re.fullmatch("[a-f0-9]{48}", point), "TERRAIN_POSITION")
    source = _phase(ground)._observer()
    _check(hashlib.sha256(source).hexdigest() == proof, "TERRAIN_OBSERVER")
    # Replace only the Worker slot with the dedicated guard. Keep every other
    # denial, including SharedWorker, service workers, graphics and storage.
    token = "'Worker',"
    _check(ui.GUARD.count(token) == 1)
    paths = ["./" + role + "-" + digests[role] + ".js" for role in ("mesh", "detail")]
    init = (ui.GUARD.replace(token, "") + ";\n" + host._PROBE + ";\n" + source.decode()
            + "(['" + "','".join(paths) + "']);")
    if _display(ground) or _live(ground):
        # The page itself still gets the original canvas/GPU denials. Only
        # this private lexical scope can create the single context.
        init = "((originalContext)=>{\n" + init + "\n})(HTMLCanvasElement.prototype.getContext)"
    urls = [host._PAGE.rsplit("/", 1)[0] + path[1:] for path in paths]
    html, headers = host._resources(digests["host"])
    csp = headers["Content-Security-Policy"]
    _check(csp.count("worker-src 'none'") == 1)
    headers["Content-Security-Policy"] = csp.replace("worker-src 'none'", "worker-src " + " ".join(urls))
    return init, urls, html, headers


async def _drive(browser, scripts, digests, roles, point, proof, *, ground=False):
    phase = _phase(ground)
    init, urls, html, headers = _prepare(scripts, digests, roles, point, proof, ground=ground)
    pages = [host._PAGE, host._SCRIPT]
    workers = dict(zip(urls, [scripts["mesh"], scripts["detail"]], strict=True))
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False,
                                    **(dict(viewport={"width": 1366, "height": 768},
                                            device_scale_factor=1) if _live(ground) else {}))
    seen, visits, finished = [], [], []
    spawned, retired = [], []
    refused = False

    def deny(*_):
        nonlocal refused
        refused = True

    async def socket(ws):
        deny()
        await ws.close()

    async def dialog(box):
        deny()
        await box.dismiss()

    def register(worker):
        if worker.url not in workers or len(spawned) >= 5:
            deny()
        spawned.append(worker)
        worker.on("close", lambda *_: retired.append(worker))

    async def route(r):
        q = r.request
        if not refused and q.method == "GET" and not q.redirected_from:
            if len(seen) < 2:
                i = len(seen)
                if (q.url == pages[i] and q.resource_type == ("document", "script")[i]
                        and q.frame == page.main_frame and q.is_navigation_request() == (i == 0)):
                    seen.append(q.url)
                    return await r.fulfill(content_type=("text/html", "text/javascript")[i] + "; charset=utf-8",
                                           body=html if i == 0 else scripts["host"], headers=headers)
            elif (q.url in workers and not q.is_navigation_request() and
                  q.resource_type in ("script", "other") and
                  seen.count(q.url) < (4 if q.url == urls[0] else 1)):
                seen.append(q.url)
                return await r.fulfill(content_type="text/javascript; charset=utf-8", body=workers[q.url],
                                       headers={**compute._HEADERS,
                                                "Content-Security-Policy": compute._DENY + "'none'"})
        deny()
        await r.abort()

    try:
        await ctx.add_init_script(script=init)
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        ctx.on("requestfailed", deny)
        ctx.on("requestfinished", lambda req: finished.append(req.url))
        ctx.on("serviceworker", deny)
        page = await ctx.new_page()
        ctx.on("page", deny)
        page.on("framenavigated", lambda frame: visits.append(frame.url))
        page.on("worker", register)
        page.on("dialog", dialog)
        for event in ("frameattached", "pageerror", "popup", "download", "filechooser", "websocket", "crash"):
            page.on(event, deny)
        page.on("console", lambda m: deny() if m.type == "error" else None)
        await page.goto(host._PAGE, wait_until="load", timeout=20000)
        _check(not refused and seen == pages and visits == pages[:1] and not spawned)
        runner = asyncio.create_task(page.evaluate("([r,p])=>window.__maoeTerrainRun(r,p)", [roles, point]))
        try:
            # The idle thread may not be used before the factory resolves.
            # Wait for its actual request and worker event before allowing teardown.
            while not runner.done():
                if refused:
                    raise ValueError("TERRAIN_POLICY")
                if (seen.count(urls[1]) == 1 and len(spawned) >= 3 and
                        Counter(w.url for w in spawned) == Counter(seen[2:]) and
                        Counter(finished) == Counter(seen)):
                    await page.evaluate("()=>window.__maoeTerrainLoaded()")
                    if _live(ground):
                        await phase.capture(page, runner, lambda: not refused)
                    break
                await asyncio.sleep(.04)
            result = await runner
        finally:
            if not runner.done():
                runner.cancel()
            await asyncio.gather(runner, return_exceptions=True)
        if type(result) is dict and set(result) == {"code"}:
            code = result["code"]
            raise ValueError(code if type(code) is str and code in phase.CODES else "TERRAIN_BROWSER")
        # Require actual worker close events before disposing of the context.
        for _ in range(100):
            if spawned and len(retired) == len(spawned) and not page.workers:
                break
            await asyncio.sleep(.05)
        _check(not page.workers and len(spawned) >= 3 and Counter(retired) == Counter(spawned),
               "TERRAIN_CLOSE")
        if _live(ground):
            _check(not refused and type(result) is dict and set(result) == _KEYS | phase.EXTRA-{"frames"},
                   "STRIKE_INPUT")
            result["frames"] = [hashlib.sha256(b).hexdigest() for b in phase.pictures]
            import helmet_strike_probe as strike
            strike.verify_pictures(dict(result, requests=len(seen), closed=True, ready=True), phase.pictures)
        if _display(ground):
            _check(not refused and type(result) is dict and
                   set(result) == _KEYS | phase.prior.EXTRA, "LANDSCAPE_INPUT")
            phase.prior.validate(dict(result, requests=len(seen), closed=True, ready=True))
            result["frames"] = await phase.capture(page)
            _check(not page.workers and Counter(retired) == Counter(spawned), "TERRAIN_CLOSE")
        _check(page.url == host._PAGE and len(page.frames) == len(ctx.pages) == 1
               and not ctx.service_workers and
               await page.evaluate("r=>window.__maoeHostProbe(r)==='OK'", roles))
    finally:
        await asyncio.wait_for(ctx.close(), timeout=12)
    _check(not refused and visits == pages[:1] and Counter(finished) == Counter(seen) and
           type(result) is dict and set(result) == (_KEYS | phase.EXTRA))
    sample = dict(result, requests=len(seen), closed=True, ready=True)
    phase.validate(sample)
    expected = Counter([urls[0]]*sample["pool"] + [urls[1]])
    _check(Counter(seen[2:]) == Counter(w.url for w in spawned) == expected)
    return sample


async def run(scripts, digests, roles, point, proof, *, ground=False):
    phase = _phase(ground)
    _prepare(scripts, digests, roles, point, proof, ground=ground)
    loop = asyncio.get_running_loop()
    prior, failed = loop.get_exception_handler(), False

    def error(*_):
        nonlocal failed
        failed = True

    loop.set_exception_handler(error)
    try:
        display = _display(ground) or _live(ground)
        async with desktop._browser(raster_2d=not display) as browser:
            sample = await asyncio.wait_for(
                _drive(browser, scripts, digests, roles, point, proof, ground=ground), 165 if display else 105)
        _check(not failed, "TERRAIN_BROWSER")
        return sample
    except TimeoutError:
        raise ValueError("TERRAIN_TIMEOUT") from None
    except Exception as exc:
        code = exc.args[0] if type(exc) is ValueError and len(exc.args) == 1 else None
        raise ValueError(code if type(code) is str and code in phase.CODES else "TERRAIN_BROWSER") from None
    finally:
        loop.set_exception_handler(prior)
