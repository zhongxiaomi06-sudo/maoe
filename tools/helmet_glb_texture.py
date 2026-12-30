"""Isolated image-only GLB check. No game, model loader, file input or pixel output."""

import asyncio

import engineering_ui as ui
import helmet_browser as desktop

_PAGE = "https://textures.invalid/index.html"
_ADDR = tuple(f"https://textures.invalid/texture-{i}" for i in range(3))
_DIMS = ((862106, True), (323308, False), (3081893, True))
_HTML = '<!doctype html><meta charset="utf-8"><title>Texture check</title>'
_PROBE = """async urls=>{
  const canvas=document.createElement("canvas");
  canvas.width=canvas.height=32;
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  if(!ctx)return null;
  const results=[];
  for(const url of urls){
    const item=new Image();
    item.src=url;
    await item.decode();
    if(!item.complete||item.currentSrc!==url)return null;
    const {naturalWidth:width,naturalHeight:height}=item;
    const bitmap=await createImageBitmap(item);
    try{
      if(bitmap.width!==width||bitmap.height!==height)return null;
      ctx.clearRect(0,0,32,32);
      ctx.drawImage(bitmap,0,0,32,32);
      const data=ctx.getImageData(0,0,32,32).data;
      if(data.length!==4096||!data.some((v,i)=>i%4===3&&v>0))return null;
      results.push([width,height]);
    }finally{
      bitmap.close();
      item.removeAttribute("src");
    }
    if(bitmap.width||bitmap.height)return null;
  }
  canvas.width=canvas.height=0;
  return window.__maoeDenied===false?results:null;
}"""


def _require(ok, code="GLB_TEXTURE_POLICY"):
    if not ok:
        raise ValueError(code)


def _input(groups):
    _require([len(group) for group in groups] == [3, 0], "GLB_TEXTURE_COUNT")
    for (row, data), (length, png) in zip(groups[0], _DIMS, strict=True):
        _require(row == dict(bytes=length, png=png, channels=3, width=2048, height=2048)
                 and type(data) is bytes and len(data) == length, "GLB_TEXTURE_PROFILE")
    return groups[0]


async def _drive(browser, records):
    context = await browser.new_context(offline=True, service_workers="block",
                                        permissions=[], accept_downloads=False, bypass_csp=False)
    headers = ui.headers(_HTML)
    headers["Content-Security-Policy"] = (
        "default-src 'none'; sandbox allow-scripts allow-same-origin; "
        "img-src 'self'; script-src 'none'; connect-src 'none'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'; frame-src 'none'; worker-src 'none'"
    )
    entries = [(_PAGE, "document", "text/html", _HTML)]
    for url, (meta, data) in zip(_ADDR, records, strict=True):
        entries.append((url, "image", "image/png" if meta["png"] else "image/jpeg", data))
    seen, finished = [], []
    denied = False

    def deny(*_):
        nonlocal denied
        denied = True

    async def route(r):
        req = r.request
        if len(seen) < len(entries):
            url, kind, mime, body = entries[len(seen)]
            if (req.method == "GET" and req.url == url and req.resource_type == kind
                    and req.frame == page.main_frame and req.redirected_from is None
                    and req.is_navigation_request() == (kind == "document")):
                seen.append(url)
                await r.fulfill(content_type=mime, body=body, headers=headers)
                return
        deny()
        await r.abort()

    async def socket(ws):
        deny()
        await ws.close()

    async def dialog(box):
        deny()
        await box.dismiss()

    try:
        await context.add_init_script(script=ui.GUARD)
        await context.route("**/*", route)
        await context.route_web_socket("**/*", socket)
        context.on("requestfailed", deny)
        context.on("requestfinished", lambda request: finished.append(request.url))
        context.on("serviceworker", deny)
        page = await context.new_page()
        context.on("page", deny)
        page.on("dialog", dialog)
        for name in ("frameattached", "pageerror", "popup", "crash", "download", "worker"):
            page.on(name, deny)
        page.on("console", lambda event: deny() if event.type == "error" else None)
        await page.goto(_PAGE, wait_until="load", timeout=15000)
        try:
            observed = await page.evaluate(_PROBE, list(_ADDR))
        except Exception:
            raise ValueError("GLB_TEXTURE_DECODE") from None
        _require(page.url == _PAGE and len(page.frames) == 1 and not page.workers and
                 len(context.pages) == 1 and not context.service_workers)
    finally:
        await asyncio.wait_for(context.close(), 10)
    _require(not denied and seen == [_PAGE, *_ADDR] and sorted(finished) == sorted(seen))
    _require(observed == [[row["width"], row["height"]] for row, _ in records],
             "GLB_TEXTURE_RASTER")


async def _run(records):
    failed = False

    def deny(*_):
        nonlocal failed
        failed = True

    asyncio.get_running_loop().set_exception_handler(deny)
    async with desktop._browser(raster_2d=True) as browser:
        await asyncio.wait_for(_drive(browser, records), 45)
    _require(not failed)


def observe(groups):
    records = _input(groups)
    try:
        asyncio.run(asyncio.wait_for(_run(records), 120))
    except ValueError:
        raise
    except TimeoutError:
        raise ValueError("GLB_TEXTURE_TIMEOUT") from None
    except Exception:
        raise ValueError("GLB_TEXTURE_DRIVER") from None
    return receipt()


def receipt():
    """Fixed schema for comparison with a prior, independently retained T101 observation."""
    return dict(decoded=3, drawn=3, bitmapsClosed=3, requests=4, workers=0, closed=True,
                sceneLoaded=False)
