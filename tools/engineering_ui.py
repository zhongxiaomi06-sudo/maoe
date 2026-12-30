"""Offline static UI verification. No server, project paths, console output or browser profile."""

import asyncio
import base64
import hashlib
import json
import signal
import sys
from html.parser import HTMLParser
from urllib.parse import quote

ORIGIN = "https://maoe.invalid/"
TYPES = {
    "js": ("text/javascript", {"script"}),
    "mjs": ("text/javascript", {"script"}),
    "css": ("text/css", {"stylesheet"}),
    "json": ("application/json", {"script", "fetch", "xhr"}),
}
VIEWPORTS = {"desktop": (1200, 800), "mobile": (390, 844)}


class Scripts(HTMLParser):
    """Authorize inline script bodies by hash, never inline event handlers or eval."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.hashes = []

    def handle_starttag(self, tag, attrs):
        self.inside = tag == "script" and "src" not in dict(attrs)

    def handle_endtag(self, tag):
        self.inside = False

    def handle_data(self, data):
        if self.inside:
            digest = hashlib.sha256(data.encode()).digest()
            self.hashes.append("'sha256-" + base64.b64encode(digest).decode() + "'")


def headers(html):
    scripts = Scripts()
    scripts.feed(html.replace("\r\n", "\n").replace("\r", "\n"))
    scripts.close()
    csp = (
        "default-src 'none'; sandbox allow-scripts allow-same-origin; "
        "script-src 'self' " + " ".join(scripts.hashes) + "; script-src-attr 'none'; "
        "style-src 'self' 'unsafe-inline'; connect-src 'self'; form-action 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; worker-src 'none'; frame-src 'none'"
    )
    return {
        "Content-Security-Policy": csp,
        "Permissions-Policy": (
            "geolocation=(), microphone=(), camera=(), payment=(), "
            "clipboard-read=(), clipboard-write=(), display-capture=(), usb=(), serial=()"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-DNS-Prefetch-Control": "off",
        "Cache-Control": "no-store",
    }


# No binding to Python or the filesystem. A page may trip this flag, not clear it.
GUARD = """(() => {
  let denied = false;
  function deny(){denied=true; throw new DOMException('Denied', 'SecurityError')}
  Object.defineProperty(window, '__maoeDenied', {get:()=>denied});
  addEventListener('securitypolicyviolation', ()=>{denied=true}, true);
  addEventListener('click', event=>{
    const link=event.target.closest?.('a,area');
    if(link && (link.target || link.hasAttribute('download') ||
       (link.hasAttribute('href') && !link.getAttribute('href').startsWith('#')))){
      denied=true; event.preventDefault()
    }
  },true);
  if(window.navigation)navigation.addEventListener('navigate',event=>{
    if(!event.hashChange){denied=true;event.preventDefault()}
  });
  for(const key of ['open','WebSocket','WebTransport','RTCPeerConnection',
    'webkitRTCPeerConnection','Worker','SharedWorker','EventSource','showOpenFilePicker',
    'showSaveFilePicker','showDirectoryPicker','webkitRequestFileSystem',
    'webkitResolveLocalFileSystemURL','print','alert','prompt','confirm']){
    Object.defineProperty(window,key,{value:deny,configurable:false,writable:false})
  }
  Object.defineProperty(navigator,'sendBeacon',{value:deny});
})()"""


# Read the browser DOM in a separate world. The candidate cannot replace these
# methods, declare itself interactive or send any results back to the host.
OBSERVE = """(()=>{
 function matches(step){
  const nodes=document.querySelectorAll(step.selector);
  if(nodes.length>1)return null;
  const el=nodes[0];
  if(!el)return false;
  const box=el.getBoundingClientRect();
  if(!box.width||!box.height||
    !el.checkVisibility({opacityProperty:true,visibilityProperty:true}))return false;
  return step.action==="visible"||el.innerText===step.value
 }
 // Also sample at trusted input. Changes caused by hover or waiting for
 // a disabled control before the click are not evidence of a click.
 let pending=[], triggered=new Set(), expected;
 globalThis.arm=(action,checks)=>{
   triggered.clear();
   expected=action==="click"?"pointerdown":"beforeinput";
   pending=checks.filter(([,step])=>matches(step)===false);
 };
 function capture(event){
   if(!event.isTrusted||event.type!==expected)return;
   expected=null;
   for(const [index,step] of pending)if(matches(step)===false)triggered.add(index);
 }
 addEventListener("pointerdown",capture,true);
 addEventListener("beforeinput",capture,true);
 globalThis.changed=(index,step)=>triggered.has(index)&&matches(step)===true
})()"""


async def observer(page):
    session = await page.context.new_cdp_session(page)
    tree = await session.send("Page.getFrameTree")
    world = await session.send(
        "Page.createIsolatedWorld", {"frameId": tree["frameTree"]["frame"]["id"]}
    )

    async def evaluate(expression):
        reply = await session.send(
            "Runtime.evaluate",
            {
                "contextId": world["executionContextId"],
                "expression": expression,
                "returnByValue": True,
            },
        )
        return reply["result"].get("value")

    await evaluate(OBSERVE)
    return evaluate


async def execute(page, step, evaluate, following):
    target = page.locator("css=" + step["selector"])
    action = step["action"]
    try:
        await target.wait_for(state="visible")
        if not await target.evaluate("el=>el.checkVisibility({opacityProperty:true})"):
            return "TARGET"
    except Exception:
        return "TARGET"
    if action in {"click", "fill"}:
        # Pair an assertion only with its nearest preceding action. Absent
        # elements count as unmet, ambiguous or unreadable ones do not.
        checks = []
        for number, assertion in following:
            if assertion["action"] not in {"text", "visible"}:
                break
            checks.append((number, assertion))
        await evaluate(f"arm({json.dumps(action)}, {json.dumps(checks)})")
    if action == "click":
        await target.click()
    elif action == "fill":
        await target.fill(step["value"])
    elif action == "text":
        # innerText compares rendered text. No normalization of spaces or substrings.
        until = asyncio.get_running_loop().time() + 1.0
        while await target.inner_text() != step["value"]:
            if asyncio.get_running_loop().time() >= until:
                return "TEXT"
            await asyncio.sleep(0.05)
    elif action != "visible":
        return "INPUT"
    return "OK"


def observed(result, evidence):
    # Store only a bounded failure classification, never text, PNGs or selectors.
    if result["code"] in {"POLICY", "SCRIPT", "TEXT", "TARGET", "ACTION", "LOAD", "TIMEOUT"}:
        evidence.update({key: result[key] for key in ("code", "view", "step")})
    return result


def interrupted(evidence):
    if "code" in evidence:
        return {key: evidence[key] for key in ("code", "view", "step")} | {"cleanupFailed": True}
    return {"code": "DEPENDENCY", **({"stage": evidence["stage"]} if "stage" in evidence else {})}


async def inspect_view(browser, data, view, position, evidence):
    width, height = VIEWPORTS[view]
    entry = data["ui"]["entry"]
    resources = {ORIGIN + quote(k): v for k, v in data["files"].items()}
    start = ORIGIN + quote(entry)
    response_headers = headers(resources[start])
    evidence["stage"] = "CONTEXT"
    ctx = await browser.new_context(
        viewport={"width": width, "height": height},
        locale="zh-CN",
        timezone_id="UTC",
        permissions=[],
        accept_downloads=False,
        service_workers="block",
        offline=True,
        bypass_csp=False,
        reduced_motion="reduce",
    )
    problem = None
    loaded = False
    number = 0

    def deny(*_):
        nonlocal problem
        problem = "POLICY"

    def error(*_):
        nonlocal problem
        problem = problem or "SCRIPT"

    async def route_asset(route):
        nonlocal loaded
        req = route.request
        if req.method == "GET" and req.url in resources:
            if not loaded and req.url == start and req.resource_type == "document":
                loaded = True
                await route.fulfill(
                    content_type="text/html; charset=utf-8",
                    headers=response_headers,
                    body=resources[start],
                )
                return
            kind = TYPES.get(req.url.rsplit(".", 1)[-1])
            if loaded and kind and req.resource_type in kind[1]:
                await route.fulfill(
                    content_type=kind[0] + "; charset=utf-8",
                    headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
                    body=resources[req.url],
                )
                return
        deny()
        await route.abort()

    async def no_socket(socket):
        deny()
        await socket.close()

    async def violation():
        if await page.evaluate("window.__maoeDenied !== false"):
            return "POLICY"
        return problem

    started = False
    try:
        await ctx.route("**/*", route_asset)
        await ctx.route_web_socket("**/*", no_socket)
        await ctx.add_init_script(script=GUARD)
        evidence["stage"] = "PAGE"
        page = await ctx.new_page()
        ctx.on("page", deny)
        for event in ["download", "filechooser", "frameattached", "popup", "dialog"]:
            page.on(event, deny)
        page.on("pageerror", error)
        page.on("console", lambda msg: error() if msg.type == "error" else None)
        page.set_default_timeout(1400)
        started = position["started"] = True
        await page.goto(start, wait_until="load", timeout=4500)
        if not loaded or page.url.split("#")[0] != start:
            deny()
        code = await violation()
        changed = []
        if not code:
            steps = data["ui"]["steps"]
            evaluate = await observer(page)
            for number, step in enumerate(steps, 1):
                position["step"] = number
                following = enumerate(steps[number:], number + 1)
                code = await execute(page, step, evaluate, following)
                code = await violation() or code
                if code != "OK":
                    break
                if step["action"] in {"visible", "text"}:
                    if await evaluate(f"changed({number}, {json.dumps(step)})") is True:
                        changed.append(number)
        await page.wait_for_timeout(90)
        code = await violation() or code
        png = None
        if code == "TEXT" or (code == "OK" and view == "mobile"):
            capture = await page.screenshot(type="png", full_page=False, timeout=1800)
            code = await violation() or code
            if code in {"OK", "TEXT"} and len(capture) <= 2 * 1024 * 1024:
                png = base64.b64encode(capture).decode("ascii")
        position["finished"] = True
        return observed(
            {"code": code, "step": number, "view": view, "png": png, "changed": changed},
            evidence,
        )
    except Exception:
        if not started:
            return interrupted(evidence)
        fallback = "LOAD" if not number else "ACTION"
        return observed({"code": problem or fallback, "view": view, "step": number}, evidence)
    finally:
        if started:
            evidence["stage"] = "CONTEXT_CLOSE"
        await asyncio.wait_for(ctx.close(), timeout=2)


async def verify(data, evidence):
    evidence["stage"] = "DRIVER"
    from playwright.async_api import async_playwright

    async with async_playwright() as api:
        evidence["stage"] = "LAUNCH"
        browser = await api.chromium.launch(
            channel="chrome",
            headless=True,
            chromium_sandbox=True,
            timeout=15000,
            args=[
                "--disable-background-networking",
                "--no-proxy-server",
                "--disable-extensions",
                "--disable-sync",
                "--disable-quic",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--js-flags=--max-old-space-size=128",
            ],
        )
        try:
            changes = {}
            for view in VIEWPORTS:
                position = {"step": 0, "view": view}
                try:
                    result = await asyncio.wait_for(
                        inspect_view(browser, data, view, position, evidence), timeout=8
                    )
                except TimeoutError:
                    if (
                        "code" in evidence
                        or not position.get("started")
                        or position.get("finished")
                    ):
                        return interrupted(evidence)
                    return observed(
                        {"code": "TIMEOUT", "view": view, "step": position["step"]}, evidence
                    )
                if result["code"] != "OK":
                    return result
                changes[view] = result.pop("changed")
            return {**result, "changes": changes}
        finally:
            evidence["stage"] = "BROWSER_CLOSE"
            # Chromium may still be draining the final screenshot on a busy host.
            # The outer deadline and failure on an unconfirmed exit still apply.
            await asyncio.wait_for(browser.close(), timeout=40)
            evidence["stage"] = "DRIVER_CLOSE"


async def main():
    task = asyncio.current_task()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    evidence = {}
    try:
        return await verify(json.loads(sys.stdin.buffer.read(7 * 1024 * 1024)), evidence)
    except asyncio.CancelledError:
        return {"code": "CANCELLED", "step": 0, "view": "desktop"}
    except Exception:
        # Playwright exceptions may contain text, selectors, local paths and URLs.
        return interrupted(evidence)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), separators=(",", ":")))
