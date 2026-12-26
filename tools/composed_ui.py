"""Observe an approved static build in offline mobile Chrome. Never sign acceptance.

python3 -IB tools/composed_ui.py /private/dist
python3 -IB tools/composed_ui.py /private/dist /private/empty < approved-plan.json
The plan contains dist (SHA-256 of the manifest), entry and steps. Optional
wait, diagnose, statsKey and extendedTouch have separate, bounded scopes.
"""

import asyncio
import hashlib
import json
import os
import re
import runpy
import signal
import stat
import sys
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

BASE = "https://maoe.invalid/"
PHONE = {"width": 375, "height": 812}
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
MAX_FILE = 32 * 1024**2
MAX_BUILD = 96 * 1024**2
MIME = {
    "html": "text/html; charset=utf-8",
    "css": "text/css; charset=utf-8",
    "js": "text/javascript",
    "mjs": "text/javascript",
    "json": "application/json",
    "webmanifest": "application/manifest+json",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "avif": "image/avif",
    "ico": "image/x-icon",
    "svg": "image/svg+xml",
    "woff2": "font/woff2",
    "woff": "font/woff",
    "ttf": "font/ttf",
    "otf": "font/otf",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "wav": "audio/wav",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "glb": "model/gltf-binary",
    "gltf": "model/gltf+json",
    "bin": "application/octet-stream",
    "ktx2": "image/ktx2",
}
# Maps and bundler notices affect the build hash but are never served.
EXTRA = {"map", "txt"}
FORBIDDEN = re.compile(
    r"(^|[._ -])(credentials?|secret|private|auth|token|keys?|env|node_modules|"
    r"package|tsconfig|lock|cookie|password)([._ -]|$)",
    re.I,
)
SELECTOR = re.compile(
    r"""(?:[.#]?[a-zA-Z_][\w-]*|\[(?:data-[\w-]+|role|name|type)"""
    r"""(?:=(?:[\w-]+|"[\w-]+"|'[\w-]+'))?\])""",
    re.ASCII,
)
STATS_NAME = re.compile(r"__[A-Za-z][A-Za-z0-9_]{0,61}")
RESERVED_STATS = re.compile(
    r"__(?:proto|constructor|define(?:getter|setter)|lookup(?:getter|setter)|"
    r"maoe|playwright|pw|webdriver|cdp|chrome|devtools|react_devtools|vue_devtools|"
    r"coverage|sessionstorage|localstorage|indexeddb|cookie|secret|credential|password|token)",
    re.ASCII | re.I,
)
STATS_FIELDS = ("depth", "edits", "queue", "meshes", "fps", "broke")


class RefusedError(Exception):
    pass


def require(ok, code="INPUT"):
    if not ok:
        raise RefusedError(code)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def plan(raw):
    require(len(raw) <= 8192)
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(obj, dict))
    require(isinstance(obj.get("steps"), list) and len(obj["steps"]) <= 8)
    for key in ("diagnose", "extendedTouch", "pacedDrag"):
        if key in obj:
            require(obj[key] is True)
    if "statsKey" in obj:
        name = obj["statsKey"]
        require(
            isinstance(name, str) and STATS_NAME.fullmatch(name) and not RESERVED_STATS.match(name)
        )
    if "wait" in obj:
        wait = obj["wait"]
        require(isinstance(wait, dict) and wait.get("when") in ("before", "after", "afterStep"))
        keys = {"when", "ms"}
        if wait["when"] == "afterStep":
            keys.add("step")
            require(type(wait.get("step")) is int and 1 <= wait["step"] < len(obj["steps"]))
        require(wait.keys() - {"selector"} == keys)
        require(type(wait["ms"]) is int and 1 <= wait["ms"] <= 15000)
        if "selector" in wait:
            value = wait["selector"]
            require(isinstance(value, str) and len(value) <= 128 and SELECTOR.fullmatch(value))
    options = {"diagnose", "wait", "statsKey", "extendedTouch", "pacedDrag"}
    require(obj.keys() - options == {"dist", "entry", "steps"})
    require(isinstance(obj["dist"], str) and re.fullmatch("[0-9a-f]{64}", obj["dist"]))
    entry = obj["entry"]
    require(isinstance(entry, str) and len(entry) <= 400)
    path, sep, fragment = entry.partition("#")
    require(path.endswith(".html") and len(path) <= 260)
    require(not sep or re.fullmatch(r"/?[\w-]+(?:/[\w-]+)*", fragment, re.ASCII))
    total_ms = 0
    limit_ms = 6000 if obj.get("extendedTouch") else 3000
    for step in obj["steps"]:
        require(isinstance(step, dict) and step.get("action") in ("click", "tap", "hold", "drag"))
        if step["action"] in ("hold", "drag"):
            keys = {"action", "x", "y", "ms"}
            points = [("x", "y")]
            if step["action"] == "drag":
                keys.update(("toX", "toY"))
                points.append(("toX", "toY"))
            require(
                step.keys() == keys and type(step["ms"]) is int and 100 <= step["ms"] <= limit_ms
            )
            total_ms += step["ms"]
            require(total_ms <= 2 * limit_ms)
            for pair in points:
                for key, bound in zip(pair, PHONE.values(), strict=True):
                    require(type(step[key]) is int and 0 <= step[key] < bound)
            if step["action"] == "drag":
                require((step["x"], step["y"]) != (step["toX"], step["toY"]))
            continue
        if step.keys() == {"action", "selector"}:
            value = step["selector"]
            require(isinstance(value, str) and len(value) <= 128 and SELECTOR.fullmatch(value))
        else:
            require(step.keys() == {"action", "x", "y"})
            for key, maximum in zip(("x", "y"), PHONE.values(), strict=True):
                require(type(step[key]) is int and 0 <= step[key] < maximum)
    return obj


@contextmanager
def private(path, outside=None):
    """Open every component without following links, and pin the final directory."""
    require(path.startswith("/") and not any(s in ("", ".", "..") for s in path.split("/")[1:]))
    fd = os.open("/", DIRECTORY)
    try:
        for name in path.split("/")[1:]:
            child = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            if outside is not None:
                require(not os.path.sameopenfile(fd, outside), "OUTPUT")
        mode = os.fstat(fd)
        require(mode.st_uid == os.getuid() and stat.S_IMODE(mode.st_mode) == 0o700, "PRIVATE")
        require(os.path.realpath(path, strict=True) == path, "PATH")
        yield fd
    finally:
        os.close(fd)


def stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns


def snapshot(root):
    total = 0
    files = {}
    seen = set()

    def walk(fd, prefix="", depth=0):
        nonlocal total
        before = os.fstat(fd)
        require(depth <= 16 and before.st_uid == os.getuid() and not before.st_mode & 0o022)
        with os.scandir(fd) as children:
            for item in children:
                name = item.name
                path = prefix + name
                key = unicodedata.normalize("NFKC", path).casefold()
                require(len(path) <= 400 and len(seen) < 4096 and key not in seen, "LIMIT")
                seen.add(key)
                require(re.fullmatch(r"[\w@][\w@. +()~-]*", name) and not FORBIDDEN.search(name))
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                require(st.st_uid == os.getuid() and st.st_dev == before.st_dev, "PATH")
                if stat.S_ISDIR(st.st_mode):
                    sub = os.open(name, DIRECTORY, dir_fd=fd)
                    try:
                        require(stamp(st) == stamp(os.fstat(sub)), "CHANGED")
                        walk(sub, path + "/", depth + 1)
                    finally:
                        os.close(sub)
                    continue
                require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "PATH")
                suffix = name.rpartition(".")[2].lower()
                require("." in name and (suffix in MIME or suffix in EXTRA), "TYPE")
                total += st.st_size
                require(st.st_size <= MAX_FILE and total <= MAX_BUILD, "LIMIT")
                source = os.open(name, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY, dir_fd=fd)
                with os.fdopen(source, "rb") as stream:
                    require(stamp(st) == stamp(os.fstat(source)), "CHANGED")
                    content = stream.read(st.st_size + 1)
                    require(
                        len(content) == st.st_size and stamp(st) == stamp(os.fstat(source)),
                        "CHANGED",
                    )
                    files[path] = content
        require(stamp(before) == stamp(os.fstat(fd)), "CHANGED")

    walk(root)
    require(any(name.endswith(".html") for name in files), "ENTRY")
    manifest = [
        {"path": name, "hash": hashlib.sha256(files[name]).hexdigest()}
        for name in sorted(files, key=lambda n: n.encode("utf-16-be"))
    ]
    encoded = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode()
    return files, {"dist": hashlib.sha256(encoded).hexdigest(), "files": len(files), "bytes": total}


def write_images(output, fd, frames, root):
    require(not os.listdir(fd), "OUTPUT")
    result = []
    for name, picture in zip(("before.png", "after.png"), frames, strict=True):
        with private(output, outside=root) as current:
            require(os.path.sameopenfile(current, fd), "CHANGED")
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as image:
            image.write(picture)
            image.flush()
            st = os.fstat(image.fileno())
            require(st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600, "OUTPUT")
            require(stamp(st) == stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)), "OUTPUT")
        result.append(os.path.join(output, name))
    with private(output, outside=root) as current:
        require(os.path.sameopenfile(current, fd) and len(os.listdir(current)) == 2, "CHANGED")
    return result


# The trusted monitor is installed before the document in a separate JS world.
# It only observes real input and security errors, never app-declared successes.
MONITOR = """(()=>{
 let taps=0,clicks=0,moves=0,ends=0,blocked=false,pressed=null,touchMs=null;
 addEventListener("touchstart",e=>{if(e.isTrusted){pressed=e.timeStamp;touchMs=null}},true);
 addEventListener("touchmove",e=>{if(e.isTrusted)moves++},true);
 addEventListener("touchend",e=>{
   if(e.isTrusted){
     ends++;
     if(pressed!==null)touchMs=Math.round(e.timeStamp-pressed);
     pressed=null;
   }
 },true);
 addEventListener("pointerdown",e=>{
    if(e.isTrusted){if(e.pointerType==="touch")taps++;else if(e.pointerType==="mouse")clicks++}
 },true);
 addEventListener("securitypolicyviolation",()=>{blocked=true},true);
 globalThis.readObservation=()=>({taps,clicks,moves,ends,blocked,touchMs,
   ready:document.readyState==="complete"&&!!document.body})
})()"""


# A deliberately separate main-world probe. Capture unmodified intrinsics before
# application code. The selected name is a JSON string literal, never a path.
# No enumeration, iteration of page objects, getter, coercion or Promise awaiting.
STATS_PROBE = """const __maoeReadAppStats = (() => {
  const root=globalThis, name=STATS_NAME_LITERAL
  const get=Object.getOwnPropertyDescriptor, own=Object.hasOwn, apply=Reflect.apply
  function data(obj,key){
    const desc=get(obj,key)
    return desc && own(desc,'value') ? desc.value : void 0
  }
  return () => {
    const owner=data(root,name)
    if(!owner || typeof owner!=='object')return null
    const fn=data(owner,'stats')
    if(typeof fn!=='function')return null
    const sample=apply(fn,owner,[])
    if(!sample || typeof sample!=='object')return null
    function read(key){
      const v=data(sample,key)
      return typeof v==='boolean' ||
        (typeof v==='number' && v>=0 && v<=9007199254740991) ? v : null
    }
    return {__proto__:null,depth:read('depth'),edits:read('edits'),queue:read('queue'),
      meshes:read('meshes'),fps:read('fps'),broke:read('broke')}
  }
})()"""


async def application_stats(session):
    # Chrome must be able to rule out side effects. Refusal, thrown exceptions
    # and absent data produce no sample. Never retry without that protection.
    try:
        reply = await asyncio.wait_for(
            session.send(
                "Runtime.evaluate",
                {
                    "expression": "__maoeReadAppStats()",
                    "throwOnSideEffect": True,
                    "returnByValue": True,
                    "allowUnsafeEvalBlockedByCSP": False,
                    "silent": True,
                    "timeout": 400,
                },
            ),
            timeout=1,
        )
    except Exception as exc:
        if isinstance(exc, TimeoutError) or "Execution was terminated" in str(exc):
            raise RefusedError("STATS_TIMEOUT") from None
        raise
    raw = reply["result"].get("value")
    if "exceptionDetails" in reply or not isinstance(raw, dict):
        return None
    # Recheck in the host. Only this fixed shape may reach the receipt.
    result = {}
    for key in STATS_FIELDS:
        value = raw.get(key)
        if type(value) is bool or (type(value) in (int, float) and 0 <= value < 2**53):
            result[key] = value
    return result or None


# Diagnostics are opt-in. They may affect timing and are never acceptance.
# Test capabilities on a separate blank page, not on application canvases.
CAPABILITIES = """() => ['webgl','webgl2'].map(kind=>{
    const canvas=document.createElement('canvas')
    const gl=canvas.getContext(kind)
    if(!gl)return false
    gl.getExtension('WEBGL_lose_context')?.loseContext()
    return true
})"""

# A page can trigger additional calls. Return a bounded mask only, never
# context objects, caller data, native exception messages or file names.
CANVAS = """(()=>{
 let mask=0
 for(const cls of [globalThis.HTMLCanvasElement,globalThis.OffscreenCanvas]){
    if(!cls)continue
    const native=cls.prototype.getContext
    const apply=Reflect.apply
    cls.prototype.getContext=function(kind,...rest){
       const shift=kind==='webgl2'?6:kind==='webgl'||kind==='experimental-webgl'?3:kind==='2d'?0:-1
       try{
          const value=apply(native,this,arguments)
          if(shift>=0)mask|=(value?1:2)<<shift
          return value
       }catch(e){if(shift>=0)mask|=4<<shift;throw e}
    }
 }
 Object.defineProperty(window,'__maoeCanvasMask',{get:()=>mask})
})()"""

CANVAS_DOM = """(()=>{
 const nodes=document.querySelectorAll('canvas')
 for(const node of nodes){
   const rect=node.getBoundingClientRect()
   if(rect.width>0&&rect.height>0&&node.width&&node.height)return 'SIZED'
 }
 if(nodes.length)return 'ZERO_SIZE'
 return document.querySelector('taro-canvas-core,taro-canvas')?'HOST_ONLY':'NONE'
})()"""


def console_hints(item):
    """Untrusted app clues only. Never inspect remote objects or call getters."""
    hints = set()
    for arg in item.get("args", [])[:8]:
        if arg.get("type") == "string":
            text = str(arg.get("value", ""))[:512].lower()
            if re.search(r"canvas|three|webgl|scene|画布|场景", text):
                hints.add("GRAPHICS_LOG")
            if re.search(r"init|创建|初始化", text):
                hints.add("INIT_LOG")
            if re.search(r"callback|回调", text):
                hints.add("CALLBACK_LOG")
        for prop in (arg.get("preview") or {}).get("properties", [])[:12]:
            key = prop.get("name", "")
            value = prop.get("value")
            if key in ("node", "hasNode") and prop.get("type") == "boolean":
                hints.add("NODE_TRUE" if value == "true" else "NODE_FALSE")
            if key in ("width", "height") and prop.get("type") == "number":
                try:
                    positive = float(value) > 0
                except (ValueError, TypeError):
                    continue
                hints.add(key.upper() + ("_POSITIVE" if positive else "_NONPOSITIVE"))
    if item.get("type") == "warning":
        hints.add("WARNING")
    return hints


def fault_category(item):
    # CDP can report caught exceptions. Classify in memory only. Do not
    # evaluate getters, retrieve call frames or emit any part of the text.
    data = item.get("data") or {}
    text = str(data.get("description", ""))[:480].split("\n", 1)[0].lower()
    for name, pattern in (
        ("IMAGE_FACTORY", r"\bcreateimage\b"),
        ("IMAGE_DATA", r"\b(?:createimagedata|createimagebitmap|todataurl)\b"),
        ("ANIMATION_FRAME", r"\b(?:request|cancel)animationframe\b"),
        ("EVENT_API", r"\b(?:addeventlistener|removeeventlistener|dispatchevent)\b"),
        ("CANVAS_SIZE", r"\b(?:clientwidth|clientheight|offsetwidth|offsetheight)\b"),
        ("DOM_RECT", r"\bgetboundingclientrect\b"),
        ("TOUCH", r"\b(?:touches|changedtouches|ontouchstart|ontouchmove|ontouchend)\b"),
        ("DOCUMENT", r"\b(?:ownerdocument|createelementns|createelement|document)\b"),
        ("STYLE", r"\bstyle\b"),
        ("READ_ONLY", r"read.only|only a getter|cannot redefine property|not extensible"),
        ("ILLEGAL_RECEIVER", r"illegal invocation|incompatible receiver|illegal constructor"),
        (
            "CANVAS_INSTANCE",
            r"instanceof|invalid canvas|expected.*canvas|canvas.*(?:expect|invalid)",
        ),
        ("CANVAS_METHOD", r"getcontext|offscreencanvas|htmlcanvaselement"),
        ("WEBGL", r"webgl|shader|gl context|glsl"),
        ("PLATFORM", r"(?:\btt|\bwx|\bmy|\buni|\btaro) is not defined|not implemented"),
        ("CANVAS_MISSING_VALUE", r"cannot read properties of (?:null|undefined).*canvas"),
        ("CANVAS_MISSING_METHOD", r"canvas.*not a (?:function|constructor)"),
        ("CANVAS_TYPE", r"typeerror.*canvas"),
        ("CANVAS", r"canvas|drawingbuffer"),
        ("SECURITY", r"securityerror|unsafe-eval|content security policy"),
        ("MISSING_GLOBAL", r"referenceerror"),
        ("MISSING_VALUE", r"cannot read properties of (?:null|undefined)"),
        ("MISSING_METHOD", r"not a function|not a constructor"),
        ("TYPE", r"typeerror"),
        ("RANGE", r"rangeerror"),
        ("SYNTAX", r"syntaxerror"),
    ):
        if re.search(pattern, text):
            return name
    return "OTHER"


def drag_samples(ms):
    return min(60, max(3, round(ms / 1000 * 30)))


async def touch(session, step, *, paced=False):
    # Fixed single-finger input in CSS pixels, no script from the request.
    async def send(kind, points):
        await session.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    x, y, duration = step["x"], step["y"], step["ms"] / 1000
    loop = asyncio.get_running_loop()
    begin = loop.time()
    sent = 0
    await send("touchStart", [{"x": x, "y": y, "id": 0}])
    if step["action"] == "hold":
        await asyncio.sleep(duration)
    else:
        start = begin if paced else loop.time()
        count = drag_samples(step["ms"])
        n = 0
        while n < count:
            n += 1
            if paced:
                # Skip expired intermediate points under CDP backpressure.
                # Never fabricate event timestamps or skip the real endpoint.
                n = min(count, max(n, int((loop.time() - start) * count / duration) + 1))
            await asyncio.sleep(max(0, start + duration * n / count - loop.time()))
            if paced:
                n = min(count, max(n, int((loop.time() - start) * count / duration)))
            ratio = n / count
            sent += 1
            await send(
                "touchMove",
                [
                    {
                        "x": x + (step["toX"] - x) * ratio,
                        "y": y + (step["toY"] - y) * ratio,
                        "id": 0,
                    }
                ],
            )
    await send("touchEnd", [])
    return sent


async def shutdown(resource, phase, *, budget=5):
    # A slow close must not mask a more specific policy or action failure.
    pending_failure = sys.exc_info()[0] is not None
    try:
        await asyncio.wait_for(resource.close(), timeout=budget)
    except Exception as exc:
        if not pending_failure:
            timed = isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError"
            raise RefusedError(phase + ("_TIMEOUT" if timed else "_FAILED")) from None


async def observe(browser, files, request):
    # Same trusted, fixed script policy as the small-page runner. No build scripts
    # or python files from the dist are loaded by the host.
    trusted = Path(__file__).resolve().with_name("engineering_ui.py")
    metadata = trusted.lstat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1, "RUNNER")
    engine = runpy.run_path(str(trusted))
    # SPAs update history during startup. Allow same-document history only,
    # retaining the small-page runner's blocking of links, popups and sockets.
    guard = engine["GUARD"]
    require(guard.count("if(!event.hashChange)") == 1, "RUNNER")
    guard = guard.replace(
        "if(!event.hashChange)",
        "if(!event.destination.sameDocument || "
        "new URL(event.destination.url).origin!==location.origin)",
    )
    entry, _, fragment = request["entry"].partition("#")
    start = BASE + quote(entry)
    headers = engine["headers"](files[entry].decode("utf-8"))
    headers["Content-Security-Policy"] += (
        "; img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' blob:;"
        " manifest-src 'self'; object-src 'none'"
    )
    resources = {
        BASE + quote(name): (MIME[suffix], body)
        for name, body in files.items()
        if (suffix := name.rpartition(".")[2].lower()) in MIME
    }
    ctx = await browser.new_context(
        viewport=PHONE,
        screen=PHONE,
        device_scale_factor=1,
        is_mobile=True,
        has_touch=True,
        locale="zh-CN",
        timezone_id="UTC",
        service_workers="block",
        offline=True,
        accept_downloads=False,
        permissions=[],
        bypass_csp=False,
    )
    loaded = False
    problem = None
    traffic = 0
    count = 0
    last = asyncio.get_running_loop().time()
    pending = set()
    world = None
    diagnose = request.get("diagnose") is True
    observation = {}
    timing = {}
    stats = {"untrusted": True, "steps": []} if "statsKey" in request else None
    paced = request.get("pacedDrag") is True
    timed_steps = stats is not None or request.get("extendedTouch") is True or paced
    step_timings = []
    faults = []
    hints = set()
    pauses = 0

    async def resume(item):
        nonlocal pauses
        pauses += 1
        try:
            if item.get("reason") in {"exception", "promiseRejection"} and pauses <= 32:
                category = fault_category(item)
                if category not in faults:
                    faults.append(category)
            if pauses == 32:
                observation["limited"] = True
                await session.send("Debugger.setPauseOnExceptions", {"state": "none"})
        finally:
            await session.send("Debugger.resume")

    async def sample():
        result = await session.send(
            "Runtime.evaluate",
            {"contextId": world, "expression": CANVAS_DOM, "returnByValue": True},
        )
        dom = result["result"].get("value")
        require(dom in ("NONE", "ZERO_SIZE", "HOST_ONLY", "SIZED"), "BROWSER")
        mask = await page.evaluate("window.__maoeCanvasMask")
        require(type(mask) is int and 0 <= mask < 512, "BROWSER")
        categories = ("OK", "NULL", "THREW")
        return {
            "canvas": dom,
            "contexts": {
                key: [name for i, name in enumerate(categories) if mask & (1 << (3 * n + i))]
                for n, key in enumerate(("2d", "webgl", "webgl2"))
            },
            "faults": list(faults),
            "appHints": sorted(hints),
        }

    def deny(*_):
        nonlocal problem
        problem = "POLICY"

    def error(*_):
        nonlocal problem
        problem = problem or "SCRIPT"

    async def intercept(route):
        nonlocal loaded, traffic, count
        req = route.request
        url = req.url.partition("?")[0].partition("#")[0]
        resource = resources.get(url)
        count += 1
        if resource and req.method == "GET" and count <= 2048:
            kind, content = resource
            traffic += len(content)
            if traffic <= 2 * MAX_BUILD:
                if not loaded and url == start and req.resource_type == "document":
                    loaded = True
                    await route.fulfill(headers=headers, content_type=kind, body=content)
                    return
                if (
                    loaded
                    and req.resource_type
                    in {
                        "script",
                        "image",
                        "stylesheet",
                        "media",
                        "font",
                        "xhr",
                        "fetch",
                        "manifest",
                    }
                    and not kind.startswith("text/html")
                ):
                    await route.fulfill(
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
                        content_type=kind,
                        body=content,
                    )
                    return
        deny()
        await route.abort()

    async def reject_socket(socket):
        deny()
        await socket.close()

    def finished(req):
        nonlocal last
        pending.discard(req)
        last = asyncio.get_running_loop().time()

    def created(item):
        nonlocal world
        if item["context"].get("name") == "maoe-observe":
            world = item["context"]["id"]

    async def settle():
        # Observe an interval without resource activity or script errors, not a
        # fixed bitmap. Animating WebGL scenes need not stop drawing.
        loop = asyncio.get_running_loop()
        begin = loop.time()
        while pending or loop.time() - max(last, begin) < 0.4:
            require(not problem, problem)
            require(loop.time() - begin < 4, "UNSTABLE")
            await asyncio.sleep(0.05)
        require(not problem, problem)
        require(loaded and world and page.url.startswith(BASE), "NAVIGATION")
        require(await page.evaluate("window.__maoeDenied === false"), "POLICY")
        reply = await session.send(
            "Runtime.evaluate",
            {
                "contextId": world,
                "expression": "readObservation()",
                "returnByValue": True,
            },
        )
        status = reply["result"].get("value")
        require(status and not status["blocked"], "POLICY")
        require(status["ready"], "UNSTABLE")
        return status

    async def read_stats():
        require(not problem, problem)
        result = await application_stats(session)
        # Even a rejected call must pass the same policy and quiet interval as
        # a real input. The probe cannot introduce additional trusted events.
        require(await settle() == status, "ACTION")
        return result

    async def wait_at(when):
        options = request.get("wait", {})
        if options.get("when") != when:
            return
        loop = asyncio.get_running_loop()
        ms = options["ms"]
        start = loop.time()
        deadline = start + ms / 1000
        target = page.locator("css=" + options["selector"]) if "selector" in options else None
        state = "TIMEOUT" if target is not None else "ELAPSED"
        while loop.time() < deadline:
            require(not problem, problem)
            if target is not None and await target.is_visible() and loop.time() <= deadline:
                state = "VISIBLE"
                break
            await asyncio.sleep(max(0, min(0.1, deadline - loop.time())))
        timing.update(
            when=when, limitMs=ms, elapsedMs=round((loop.time() - start) * 1000), state=state
        )

    async def picture():
        # High-load software WebGL and compositor readback can exceed the
        # 3.5 s frame cap before any input. Spend the existing observation
        # budget instead. No replay of interactions or longer total deadline.
        data = await page.screenshot(full_page=False, type="png", scale="css", timeout=8000)
        require(data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) <= 2 * 1024**2, "SCREENSHOT")
        require(
            int.from_bytes(data[16:20]) == PHONE["width"]
            and int.from_bytes(data[20:24]) == PHONE["height"],
            "VIEWPORT",
        )
        return data

    phase = "CONTEXT"
    try:
        await ctx.route("**/*", intercept)
        await ctx.route_web_socket("**/*", reject_socket)
        if diagnose:
            blank = await ctx.new_page()
            webgl, webgl2 = await blank.evaluate(CAPABILITIES)
            await blank.close()
            observation.update(webgl=webgl, webgl2=webgl2, limited=False)
            await ctx.add_init_script(script=CANVAS)
        await ctx.add_init_script(script=guard)
        page = await ctx.new_page()
        session = await ctx.new_cdp_session(page)
        session.on("Runtime.executionContextCreated", created)
        await session.send("Page.enable")
        await session.send("Runtime.enable")
        if stats is not None:
            source = STATS_PROBE.replace("STATS_NAME_LITERAL", json.dumps(request["statsKey"]))
            await session.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
        if diagnose:
            session.on("Runtime.consoleAPICalled", lambda item: hints.update(console_hints(item)))
            session.on("Debugger.paused", resume)
            await session.send("Debugger.enable", {"maxScriptsCacheSize": 0})
            await session.send("Debugger.setPauseOnExceptions", {"state": "all"})
        await session.send(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": MONITOR,
                "worldName": "maoe-observe",
            },
        )
        ctx.on("page", deny)
        for event in ("popup", "dialog", "download", "filechooser", "frameattached", "worker"):
            page.on(event, deny)
        page.on("pageerror", error)
        page.on("console", lambda msg: error() if msg.type == "error" else None)
        page.on("request", lambda req: pending.add(req))
        page.on("requestfinished", finished)
        page.on("requestfailed", deny)
        page.set_default_timeout(2200)
        phase = "NAVIGATE"
        await page.goto(start + ("#" + fragment if fragment else ""), timeout=7500)
        phase = "READY"
        status = await settle()
        if request.get("wait", {}).get("when") == "before":
            phase = "WAIT_BEFORE"
            await wait_at("before")
            status = await settle()
            require(timing["state"] != "TIMEOUT" or not request["steps"], "WAIT_TIMEOUT")
        phase = "FRAME_BEFORE"
        before = await picture()
        if diagnose:
            observation["before"] = await sample()
        if stats is not None:
            phase = "STATS"
            stats["before"] = await read_stats()
        for number, step in enumerate(request["steps"], 1):
            phase = "INPUT_ACTION"
            tap = step["action"] != "click"
            gesture = step["action"] in ("drag", "hold")
            started = asyncio.get_running_loop().time()
            if gesture:
                sent = await touch(session, step, paced=paced)
            elif "selector" in step:
                target = page.locator("css=" + step["selector"])
                if tap:
                    await target.tap()
                else:
                    await target.click()
            elif tap:
                await page.touchscreen.tap(step["x"], step["y"])
            else:
                await page.mouse.click(step["x"], step["y"])
            if timed_steps:
                elapsed = round((asyncio.get_running_loop().time() - started) * 1000)
                row = {"step": number, "action": step["action"], "elapsedMs": elapsed}
                if gesture:
                    row["requestedMs"] = step["ms"]
                step_timings.append(row)
            previous, status = status, await settle()
            metric = "taps" if tap else "clicks"
            require(status[metric] == previous[metric] + 1, "ACTION")
            if gesture:
                require(status["ends"] == previous["ends"] + 1, "ACTION")
                if paced:
                    require(type(status["touchMs"]) is int and status["touchMs"] >= 0, "ACTION")
                    row["touchMs"] = status["touchMs"]
                if step["action"] == "drag":
                    require(status["moves"] > previous["moves"], "ACTION")
                    if paced:
                        row.update(
                            sentMoves=sent,
                            skippedMoves=drag_samples(step["ms"]) - sent,
                            trustedMoves=status["moves"] - previous["moves"],
                        )
            if request.get("wait", {}).get("step") == number:
                phase = "WAIT_STEP"
                await wait_at("afterStep")
                timing["step"] = number
                require(timing["state"] != "TIMEOUT", "WAIT_TIMEOUT")
                status = await settle()
            if stats is not None:
                phase = "STATS"
                stats["steps"].append(await read_stats())
        phase = "WAIT_AFTER"
        await wait_at("after")
        if not request["steps"] or timing.get("when") == "after":
            await settle()
        phase = "FRAME_AFTER"
        after = await picture()
        if diagnose:
            observation["after"] = await sample()
        if stats is not None:
            phase = "STATS"
            stats["after"] = await read_stats()
        else:
            await settle()
        return (before, after), {
            **({"diagnostic": observation} if diagnose else {}),
            **({"wait": timing} if timing else {}),
            **({"stats": stats} if stats is not None else {}),
            **({"stepTimings": step_timings} if timed_steps else {}),
        }
    except RefusedError:
        raise
    except Exception as exc:
        timed = isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError"
        raise RefusedError(problem or phase + ("_TIMEOUT" if timed else "_FAILED")) from None
    finally:
        await shutdown(ctx, "CONTEXT_CLOSE")


async def run(files, request):
    from playwright.async_api import async_playwright

    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    # Keep the context close and browser close inside the original 65 s
    # process deadline. A slow browser can borrow unused observation time.
    deadline = loop.time() + 52
    budget = 35 + (8 if "statsKey" in request else 0) + (6 if request.get("extendedTouch") else 0)
    async with async_playwright() as api:
        try:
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
                    "--use-angle=swiftshader",
                    "--js-flags=--max-old-space-size=256",
                ],
            )
        except Exception as exc:
            code = "LAUNCH_TIMEOUT" if type(exc).__name__ == "TimeoutError" else "LAUNCH_FAILED"
            raise RefusedError(code) from None
        try:
            timeout = min(budget, deadline - loop.time())
            return await asyncio.wait_for(observe(browser, files, request), timeout=timeout)
        except TimeoutError:
            raise RefusedError("OBSERVATION_TIMEOUT") from None
        finally:
            remaining = min(15, max(0, deadline + 10 - loop.time()))
            await shutdown(browser, "BROWSER_CLOSE", budget=remaining)


def main(args):
    require(len(args) in (1, 2))
    path = args[0]
    with private(path) as root:
        files, summary = snapshot(root)
        if len(args) == 1:
            return {"ok": True, **summary}
        request = plan(sys.stdin.buffer.read(8193))
        require(summary["dist"] == request["dist"], "STALE")
        require(request["entry"].partition("#")[0] in files, "ENTRY")
        output = args[1]
        require(os.path.commonpath([path, output]) not in (path, output), "OUTPUT")
        with private(output, outside=root) as target:
            require(not os.listdir(target), "OUTPUT")
            with tempfile.TemporaryDirectory(prefix="maoe-phone-", dir="/private/tmp") as home:
                os.environ.clear()
                os.environ.update(HOME=home, TMPDIR=home, PATH="/usr/bin:/bin")
                os.chdir(home)
                try:
                    frames, evidence = asyncio.run(run(files, request))
                except RefusedError:
                    raise
                except asyncio.CancelledError:
                    raise RefusedError("CANCELLED") from None
                except Exception:
                    raise RefusedError("DRIVER_FAILED") from None
                finally:
                    os.chdir("/")
            with private(path) as current:
                require(os.path.sameopenfile(root, current), "CHANGED")
                require(snapshot(current)[1] == summary, "CHANGED")
            screenshots = write_images(output, target, frames, root)
            return {
                "ok": True,
                **summary,
                "loaded": True,
                "stable": True,
                "actions": len(request["steps"]),
                "changed": frames[0] != frames[1],
                "screenshots": screenshots,
                **evidence,
                "accepted": False,
            }


if __name__ == "__main__":
    os.umask(0o077)
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 2)
    try:
        receipt = main(sys.argv[1:])
    except (Exception, asyncio.CancelledError) as exc:
        receipt = {
            "ok": False,
            "code": str(exc) if isinstance(exc, RefusedError) else "REFUSED",
            "accepted": False,
        }
    print(json.dumps(receipt, ensure_ascii=False, separators=(",", ":")))
    sys.exit(0 if receipt["ok"] else 2)
