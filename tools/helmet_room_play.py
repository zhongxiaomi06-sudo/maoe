"""Build an independent desktop page from the verified original scene and actions."""

import asyncio
import base64
import collections
import io
import json
import re
import tarfile
from pathlib import Path

import helmet_glb_library as library
import helmet_room_visitor as visitor
import helmet_room_actions as actions
import helmet_room_bloom as bloom

view, check, h = actions.view, actions.check, actions.h
_ROOT = "https://garden.invalid/reading/volume/"


def _fragments(body):
    # Recover the exact action closure, never ship the test route, target
    # coordinates, observer entry, QA listeners, or a substitute decision tree.
    marker = b"__ROOM_BOUND_PAIR__"
    base = view._entry(view._script("helmet-room-platform.js"))
    badges = actions.badges.program(actions.mouse.program(base))
    usage = actions.program(badges, marker)
    template = visitor.program(bloom.program(bloom.passage.program(usage)))
    check(template.count(marker) == 1, "ROOM_PLAY_TEMPLATE")
    prefix, suffix = template.split(marker)
    check(body.startswith(prefix) and body.endswith(suffix) and
          0 < len(body)-len(prefix)-len(suffix) <= 32000, "ROOM_PLAY_SOURCE")
    pair = body[len(prefix):-len(suffix)]
    check(pair.startswith(b"({bind:") and pair.endswith(b"})") and
          template.replace(marker, pair) == body, "ROOM_PLAY_SOURCE")
    # The renderer wrapper supplies actual drawn targets and the verified
    # alpha fixes. It has no knowledge of the plan or the handler.
    a, b = b"    const instrument=", b"\n    const canvas=document.querySelector"
    check(prefix.count(a) == prefix.count(b) == 1, "ROOM_PLAY_TEMPLATE")
    render = prefix.split(a)[1].split(b)[0]
    check(render.startswith(b"(function(") and render.rstrip().endswith(b"})")
          and b"visitor," in render and b"hedge:" in render, "ROOM_PLAY_TEMPLATE")
    return render, pair


def _files(assets, notice):
    entries, paths, body = assets
    check(len(entries) == 21 and len(paths) == len(set(paths)) == 14, "ROOM_PLAY_ASSETS")
    files = {key.removeprefix(view._BASE): row[2] for key, row in entries.items()}
    base = set(view.render._FILES) | {"scene.js", "decoder.js", "index.html"}
    check(set(files) == base | {p[2:] for p in paths}, "ROOM_PLAY_ASSETS")
    for i, path in enumerate(paths):
        ext = "webp" if i < 11 else "png" if i == 11 else "glb"
        check(path == "./r/" + h.sha(files[path[2:]]) + "." + ext, "ROOM_PLAY_ASSETS")
    render, pair = _fragments(body)
    source = view._script("helmet-room-play.js")
    fragments = {
        b"__PLATFORM__": view._script("helmet-room-platform.js"),
        b"__DECORATE__": view._script("helmet-room-enamel.js"),
        b"__PAINT__": view._script("helmet-room-paint.js"),
        b"__SIGHTLINE__": view._script("helmet-room-sight.js"),
        b"__PORTRAIT__": view._script("helmet-room-portrait.mjs"),
        b"__OBSERVER__": render, b"__ACTIONS__": pair,
        b"__ROUTES__": h.canonical(paths),
    }
    # Single non-recursive expansion. No interpolation into project text.
    check(all(source.count(k) == 1 for k in fragments), "ROOM_PLAY_TEMPLATE")
    files["story.js"] = re.sub(b"|".join(fragments), lambda m: fragments[m[0]], source)
    page = view._script("helmet-room-play.html")
    check(page.count(b"__INTEGRITY__") == 1, "ROOM_PLAY_TEMPLATE")
    integrity = base64.b64encode(bytes.fromhex(h.sha(files["decoder.js"])))
    files["index.html"] = page.replace(b"__INTEGRITY__", integrity)
    policy = view._policy(files["index.html"].decode())["Content-Security-Policy"]
    # Frame ancestors and sandbox are header-only. The isolated browser
    # still sends both headers. Keep a second local-only guard in the ZIP.
    directives = [s for s in policy.split("; ") if not s.startswith(("frame-ancestors ", "sandbox "))]
    meta = '<meta http-equiv="Content-Security-Policy" content="'+"; ".join(directives)+'">'
    tag = b'<meta charset="utf-8">'
    check(files["index.html"].count(tag) == 1, "ROOM_PLAY_TEMPLATE")
    files["index.html"] = files["index.html"].replace(tag, tag+meta.encode())
    size, digest = library._PINS["LICENSE"]
    name = library._TOOLS/"spatial"/"node_modules"/"three"/"LICENSE"
    check(name.resolve() == name and name.stat().st_nlink == 1 and name.stat().st_size == size,
          "ROOM_PLAY_NOTICE")
    files["three.txt"] = name.read_bytes()
    check(h.sha(files["three.txt"]) == digest, "ROOM_PLAY_NOTICE")
    files["meshopt.txt"] = notice
    return files


def assemble(assets, decoder):
    raw = base64.b64decode(decoder, validate=True)
    check(view.decoder.unpack(raw) == assets[0][view._BASE + "decoder.js"][2], "ROOM_PLAY_DECODER")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        with archive.extractfile(view.decoder._LICENSE) as stream:
            notice = stream.read(view.decoder.LICENSE_SIZE + 1)
    check(len(notice) == view.decoder.LICENSE_SIZE and
          h.sha(notice) == view.decoder.LICENSE_SHA256, "ROOM_PLAY_NOTICE")
    files = _files(assets, notice)
    check(all((len(files[k]), h.sha(files[k])) == library._PINS[k]
              for k in view.render._FILES), "ROOM_PLAY_LIBRARY")
    return files


# The test lives outside the archive. It receives counts, not a game object.
_INIT = """(()=>{
  const counts=Object.create(null)
  window.addEventListener('garden-step',e=>{
    if(typeof e.detail==='string')counts[e.detail]=(counts[e.detail]||0)+1
  })
  Object.defineProperty(window,'gardenCounts',{get:()=>({...counts})})
})()"""
_TARGET = {(1366, 768): ((702, 282), (747, 495)), (1920, 1080): ((988, 399), (1050, 699)),
           (320, 180): ((160, 90), (240, 90)), (400, 200): ((200, 100), (300, 100))}
_TYPES = {"html": ("document", "text/html"), "js": ("script", "text/javascript"),
          "webp": ("image", "image/webp"), "png": ("image", "image/png"),
          "glb": ("fetch", "model/gltf-binary")}


def taps(size, points):
    return tuple(map(tuple, (points[2], points[3], points[1], points[2], points[3],
                             *_TARGET[size], points[1])))


async def _wait_result(page, *, timeout_ms=15_000):
    # A wall-clock delay can expire before the compositor starts the entrance.
    # Require a paint opportunity between two fully visible samples. Inspect
    # only the panel and card themselves, never their looping ornaments.
    probe = """timeout=>new Promise(resolve=>{
      const started=performance.now()
      function ready(el){
        if(!el||el.hidden)return false
        const b=el.getBoundingClientRect(),s=getComputedStyle(el)
        return b.width>0&&b.height>0&&b.left>=0&&b.right<=innerWidth&&
          b.top>=0&&b.bottom<=innerHeight&&s.visibility==='visible'&&Number(s.opacity)===1&&
          (s.transform==='none'||new DOMMatrixReadOnly(s.transform).isIdentity)&&
          el.getAnimations({subtree:false}).every(a=>a.playState==='finished')
      }
      let previous=false
      function sample(){
        if(performance.now()-started>=timeout)return resolve(false)
        const visible=!document.hidden&&document.body.dataset.page==='result'&&
          ready(document.getElementById('result'))&&ready(document.querySelector('#result > .end'))
        if(visible&&previous)return resolve(true)
        previous=visible
        requestAnimationFrame(sample)
      }
      requestAnimationFrame(sample)
    })"""
    try:
        # The page clock alone cannot bound a stalled animation-frame queue.
        painted = await asyncio.wait_for(page.evaluate(probe, timeout_ms), timeout_ms / 1000)
    except TimeoutError:
        painted = False
    check(painted is True, "ROOM_PLAY_RESULT_TIMEOUT")


async def _play(browser, files, size, taps, progress):
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False, device_scale_factor=1,
                                    viewport={"width": size[0], "height": size[1]})
    headers = view._policy(files["index.html"].decode())
    seen, done, bad = [], [], []
    allowed = {_ROOT + name: (*_TYPES[name.split(".")[-1]], data)
               for name, data in files.items() if not name.endswith(".txt")}
    index = _ROOT + "index.html"
    code = "ROOM_PLAY_SETUP"

    async def route(task):
        req = task.request
        if (req.url not in allowed or req.method != "GET" or len(seen) >= 150
                or req.frame != page.main_frame or req.redirected_from is not None
                or req.resource_type != allowed[req.url][0]
                or req.is_navigation_request() != (req.url == index)
                or seen.count(req.url) >= dict(image=64, fetch=2).get(req.resource_type, 1)):
            bad.append("ROOM_PLAY_ROUTE")
            await task.abort()
            return
        seen.append(req.url)
        _, mime, data = allowed[req.url]
        await task.fulfill(content_type=mime, body=data, headers=headers)

    async def socket(ws):
        bad.append("ROOM_PLAY_SOCKET")
        await ws.close()

    async def settled(mode, step, clicks, delay=100):
        await page.wait_for_function("""([mode,step,clicks])=>{
          const d=document.body?.dataset
          return d?.page==='failure'||(d?.page===mode&&Number(d.step)===step&&
            d.motion==='idle'&&(gardenCounts.trusted||0)===clicks)
        }""", arg=[mode, step, clicks], timeout=85000)
        reason = await page.evaluate("()=>document.body.dataset.reason||''")
        if reason:
            raise ValueError("ROOM_PLAY_"+reason if re.fullmatch("[A-Z_]{1,28}", reason) else code)
        await page.wait_for_timeout(delay)
        if mode == "result":
            await _wait_result(page)
        # Check the user-facing state after the transition, including legibility
        # and correspondence between the collected items and the original flags.
        visible = await page.evaluate("""([mode,n])=>{
          const node=id=>document.getElementById(id)
          function inside(e){
            const b=e.getBoundingClientRect()
            return b.width>0&&b.height>0&&b.left>=0&&b.right<=innerWidth&&b.top>=0&&
              b.bottom<=innerHeight&&getComputedStyle(e).visibility==='visible'&&
              e.scrollWidth<=e.clientWidth+2&&e.scrollHeight<=e.clientHeight+2
          }
          const d=document.body.dataset
          if(d.page!==mode||Number(d.step)!==n||d.motion!=='idle'||window.__maoeDenied||
             document.querySelectorAll('#stage canvas').length!==1)return false
          if(n===4&&(node('guide').hidden||!inside(node('guide'))))return false
          if(mode==='result')return !node('result').hidden&&inside(node('again'))&&
            inside(document.querySelector('.end'))&&node('controls').hidden&&
            document.querySelector('.end h2').innerText.length>0
          return node('result').hidden&&!node('controls').hidden&&
            ['top','room','size','home','reset','chain','dialogue'].every(id=>inside(node(id)))&&
            node('tip').innerText.length>0&&node('chain').children.length===3&&
            [...node('chain').children].every((el,i)=>el.dataset.on===String(i<n))
        }""", [mode, step])
        check(visible is True, "ROOM_PLAY_UI_"+"ABCDEFGHIJ"[len(pictures)])
        check(not bad, bad[0] if bad else code)
        picture = await page.screenshot(type="png", scale="css", full_page=False, timeout=35000)
        view.frame(picture, size)
        pictures.append(picture)

    pictures = []
    try:
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        await ctx.add_init_script(script=view.ui.GUARD)
        await ctx.add_init_script(script=_INIT)
        page = await ctx.new_page()
        for kind in ("page", "serviceworker", "requestfailed"):
            ctx.on(kind, lambda *_: bad.append("ROOM_PLAY_CONTEXT"))
        for kind in ("frameattached", "pageerror", "popup", "crash", "dialog", "download", "worker"):
            page.on(kind, lambda *_: bad.append("ROOM_PLAY_PAGE"))
        page.on("console", lambda m: bad.append("ROOM_PLAY_CONSOLE") if m.type == "error" else None)
        ctx.on("requestfinished", lambda q: done.append(q.url))
        progress[0] = code = "ROOM_PLAY_COVER"
        await page.goto(index, wait_until="load", timeout=30000)
        await page.locator("#start").click(timeout=40000)
        progress[0] = code = "ROOM_PLAY_BOOT"
        await settled("play", 0, 0, 400)
        for i, (point, step) in enumerate(zip(taps, (0, 0, 1, 2, 3, 4, 5, 1), strict=True), 1):
            progress[0] = code = "ROOM_PLAY_TAP_"+"ABCDEFGH"[i-1]
            if i == 8:
                progress[0] = "ROOM_PLAY_RESTART"
                await page.locator("#again").click(timeout=40000)
                await settled("play", 0, 7, 400)
            progress[0] = code
            await page.mouse.click(*point, button="left", click_count=1)
            await settled("result" if i == 7 else "play", step, i, 550 if i == 7 else 130)
            if i <= 2:
                check(await page.evaluate("""n=>gardenCounts.rejected===n&&
                  document.getElementById('tip').dataset.tone==='no'""", i) is True, "ROOM_PLAY_REJECT")
        progress[0] = code = "ROOM_PLAY_CLOSE"
        await page.locator("#home").click(timeout=25000)
        await page.wait_for_function("()=>document.body.dataset.page==='cover'", timeout=12000)
        check(await page.evaluate("""()=>!window.__maoeDenied&&
              !document.querySelector('#stage canvas')&&!document.getElementById('cover').hidden"""),
              "ROOM_PLAY_CLOSE")
        counts = await page.evaluate("()=>gardenCounts")
        check(page.url == index and len(page.frames) == len(ctx.pages) == 1 and
              not page.workers and not ctx.service_workers, "ROOM_PLAY_CONTEXT")
    except ValueError:
        raise
    except Exception:
        raise ValueError(bad[0] if bad else code) from None
    finally:
        await ctx.close()
    check(not bad, bad[0] if bad else code)
    mandatory = {u for u, row in allowed.items() if row[0] != "image"}
    check(mandatory <= set(seen) and any(allowed[u][0] == "image" for u in seen) and
          collections.Counter(seen) == collections.Counter(done), "ROOM_PLAY_REQUESTS")
    return counts, tuple(pictures)


async def run(files, ids, points):
    actions.mouse.validate_plan(ids, points)
    plan = tuple(taps(size, group) for size, group in zip(view.VIEWS, points, strict=True))
    return await _drive(files, view.VIEWS, plan)


async def _drive(files, views, plan):
    results = []
    async with view.render.desktop._browser() as browser:
        for size, group in zip(views, plan, strict=True):
            try:
                progress = ["ROOM_PLAY_SETUP"]
                results.append(await asyncio.wait_for(_play(browser, files, size, group, progress), 300))
            except Exception as exc:
                reason = h.reason(exc)
                code = progress[0]+"_TIMEOUT" if isinstance(exc, TimeoutError) else "ROOM_PLAY_BROWSER"
                results.append((reason if reason.startswith("ROOM_") else code, None))
    return results
