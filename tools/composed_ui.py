"""Observe an approved static build in offline mobile Chrome. Never sign acceptance.

python3 -IB tools/composed_ui.py /private/dist
python3 -IB tools/composed_ui.py /private/dist /private/empty < approved-plan.json
python3 -IB tools/composed_ui.py --validate-plan < approved-plan.json
The plan contains dist (SHA-256 of the manifest), entry and steps. Optional
wait, diagnose, statsKey and extendedTouch have separate, bounded scopes.
An optional claim checks a newly visible effect or a numeric trend. It
requires real input and excludes wait, diagnostics and application stats.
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
RESOURCE_GROUPS = {
    key: key.upper()
    for key in (
        "document",
        "stylesheet",
        "image",
        "media",
        "font",
        "script",
        "texttrack",
        "xhr",
        "fetch",
        "eventsource",
        "websocket",
        "manifest",
    )
}
GUARD_GROUPS = (
    "GUARD",
    "POPUP",
    "DOWNLOAD",
    "NAVIGATION",
    "WORKER",
    "SOCKET",
    "DIALOG",
    "FILE_CHOOSER",
    "BEACON",
    "CSP",
)


class RefusedError(Exception):
    pass


class ObservationError(RefusedError):
    """Only an observed input boundary can testify to a failed run's progress."""

    def __init__(self, code, started_input, diagnostic=None):
        super().__init__(code)
        self.receipt = {"ok": False, "code": code, "accepted": False, "startedInput": started_input}
        if diagnostic is not None:
            self.receipt["diagnostic"] = diagnostic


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
    if "claim" in obj:
        claim = obj["claim"]
        require(obj["steps"] and not ({"wait", "diagnose", "statsKey"} & obj.keys()))
        require(isinstance(claim, dict))
        require(type(claim.get("ms")) is int and 1 <= claim["ms"] <= 8000)
        gone = claim.get("gone", [])
        if "gone" in claim:
            require(isinstance(gone, list) and 1 <= len(gone) <= 2)
            require(all(isinstance(s, str) for s in gone) and len(set(gone)) == len(gone))
        if "metric" in claim:
            require(
                claim.keys() - {"gone", "metricIndex"}
                == {"ready", "metric", "ms", "trend", "settleMs"}
            )
            if "metricIndex" in claim:
                require(type(claim["metricIndex"]) is int and claim["metricIndex"] in (0, 1))
            require(claim["trend"] in (["up", "down"], ["up", "down", "up"]))
            require(len(obj["steps"]) == len(claim["trend"]) - 1)
            require(type(claim["settleMs"]) is int and 1 <= claim["settleMs"] <= 15000)
            other = "metric"
        else:
            require(claim.keys() - {"gone"} == {"ready", "effect", "ms"})
            require(claim["ready"] != claim["effect"])
            other = "effect"
        require(claim["ready"] not in gone and claim[other] not in gone)
        for value in (claim["ready"], claim[other], *gone):
            require(isinstance(value, str) and len(value) <= 128 and SELECTOR.fullmatch(value))
    if "graphics" in obj:
        require(obj["graphics"] == "webgl1")
        require("claim" in obj or (obj.get("diagnose") is True and not obj["steps"]))
        require("statsKey" not in obj)
    if "loadSites" in obj:
        require(
            obj.keys() - {"wait"} == {"dist", "entry", "steps", "diagnose", "loadSites"}
            and not obj["steps"]
            and obj["loadSites"] is True
        )
        if "wait" in obj:
            require(set(wait) == {"when", "ms"} and wait["when"] == "before")
    if "materialProbe" in obj:
        require(
            obj.keys() - {"wait"} == {"dist", "entry", "steps", "materialProbe", "diagnose"}
            and not obj["steps"]
            and obj["materialProbe"] is True
        )
        if "wait" in obj:
            require(set(wait) == {"when", "ms"} and wait["when"] == "before")
    if "fragmentProbe" in obj:
        item = obj["fragmentProbe"]
        require(
            obj.keys() - {"wait"} == {"dist", "entry", "steps", "fragmentProbe", "diagnose"}
            and not obj["steps"]
            and isinstance(item, dict)
            and set(item) == {"module", "start", "end", "sha256"}
            and all(
                type(item[k]) is str and re.fullmatch("[0-9a-f]{64}", item[k])
                for k in ("module", "sha256")
            )
            and type(item["start"]) is int
            and type(item["end"]) is int
            and 0 < item["start"] < item["end"] < MAX_FILE
            and 64 <= item["end"] - item["start"] <= 65536
        )
        if "wait" in obj:
            require(set(wait) == {"when", "ms"} and wait["when"] == "before")
    if "traceSteps" in obj:
        # Local review only. Preserve the existing semantic end condition and
        # trusted input checks. No extra actions, probes, or timeout budget.
        require(obj.keys() == {"entry", "dist", "steps", "claim", "traceSteps"})
        require(obj["traceSteps"] is True and "effect" in obj["claim"])
        require(2 <= len(obj["steps"]) <= 6)
        require(all(isinstance(s, dict) and s.get("action") == "tap" for s in obj["steps"]))
    options = {
        "traceSteps",
        "loadSites",
        "diagnose",
        "wait",
        "statsKey",
        "extendedTouch",
        "pacedDrag",
        "claim",
        "graphics",
        "fragmentProbe",
        "materialProbe",
    }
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
                if "midX" in step or "midY" in step:
                    keys.update(("midX", "midY"))
                    points.append(("midX", "midY"))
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
                if "midX" in step:
                    require(
                        (step["midX"], step["midY"])
                        not in ((step["x"], step["y"]), (step["toX"], step["toY"]))
                    )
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


def fragment_template(files, spec):
    # Only an already admitted, unique, literal fragment in this exact build.
    # No caller source text, additional paths, expressions or shader queries.
    scripts = [b for name, b in files.items() if name.endswith((".js", ".mjs"))]
    matches = [b for b in scripts if hashlib.sha256(b).hexdigest() == spec["module"]]
    require(len(matches) == 1, "FRAGMENT_MODULE")
    script = matches[0]
    first, end = spec["start"], spec["end"]
    raw = script[first:end]
    require(
        end < len(script)
        and script[first - 1] == script[end] == 96
        and hashlib.sha256(raw).hexdigest() == spec["sha256"]
        and not any(x in raw for x in (b"${", b"\x60", b"\x00", b"\\", b"\r"))
        and 1 <= raw.count(b"\n") < 4095
        and re.search(rb"\bvoid\s+main\s*\(", raw)
        and not re.search(rb"#\s*line\b", raw),
        "FRAGMENT_BINDING",
    )
    require(
        script.find(raw) == first == script.rfind(raw)
        and not any(raw in b for b in scripts if b is not script),
        "FRAGMENT_AMBIGUOUS",
    )
    text = raw.decode("utf-8", "replace")
    require(
        text.encode() == raw and "\u2028" not in text and "\u2029" not in text, "FRAGMENT_BINDING"
    )
    return text


def write_images(output, fd, frames, root):
    require(not os.listdir(fd), "OUTPUT")
    result = []
    require(2 <= len(frames) <= 7, "OUTPUT")
    names = ["before.png", *(f"step-{i}.png" for i in range(1, len(frames) - 1)), "after.png"]
    for name, picture in zip(names, frames, strict=True):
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
        require(
            os.path.sameopenfile(current, fd) and set(os.listdir(current)) == set(names), "CHANGED"
        )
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


# Diagnostic only, in the isolated observation world. Do not copy blocked
# addresses, policy text or script samples into a CDP response. The ordinary
# monitor and guard independently reject violations, including synthetic ones.
CSP_MONITOR = """;(()=>{
 let first=null;
 addEventListener("securitypolicyviolation",e=>{
   if(first!==null||!e.isTrusted||e.disposition!=="enforce")return;
   switch(e.effectiveDirective){
     case "connect-src": first="CONNECT";break;
     case "img-src": first="IMAGE";break;
     case "font-src": first="FONT";break;
     case "worker-src": first="WORKER";break;
     case "script-src-attr": first="SCRIPT_INLINE";break;
     case "script-src": case "script-src-elem":
       first=e.blockedURI==="inline"?"SCRIPT_INLINE":
         e.blockedURI==="eval"||e.blockedURI==="wasm-eval"?"SCRIPT_EVAL":"SCRIPT";
       break;
     default: first="OTHER";
   }
 },true);
 globalThis.readCspGroup=()=>first;
})()"""


# Only in diagnostics with no planned input. A trusted enforcement event
# supplies at most two categories. Its blocked address stays in this world.
POLICY_MONITOR = """;(()=>{
 let first=null;
 addEventListener("securitypolicyviolation",e=>{
   if(first!==null||!e.isTrusted||e.disposition!=="enforce")return;
   const addr=e.blockedURI;
   const scope=addr===location.origin||addr.startsWith(location.origin+"/")?"LOCAL":
     /^(?:https?|wss?):/.test(addr)?"EXTERNAL":"OTHER";
   const types={"connect-src":"CONNECT","img-src":"IMAGE","font-src":"FONT",
     "worker-src":"WORKER","script-src-attr":"SCRIPT","script-src":"SCRIPT",
     "script-src-elem":"SCRIPT","style-src":"STYLESHEET","style-src-elem":"STYLESHEET",
     "media-src":"MEDIA","frame-src":"FRAME","manifest-src":"MANIFEST"};
   first=[types[e.effectiveDirective]||"OTHER",scope];
 },true);
 globalThis.readPolicyCsp=()=>first;
})()"""


def policy_guard(source):
    """Annotate the fixed guard, retaining its immutable flag and every rejection."""
    for needle, replacement in (
        (
            "let denied = false;",
            """let denied = false, first=0;
            Object.defineProperty(window,'__maoeDenyKind',{get:()=>first});
            function tag(n){if(!first)first=n}
            function blocked(key){
              const n=key==='open'?1:key==='Worker'||key==='SharedWorker'?4:
                ['WebSocket','WebTransport','RTCPeerConnection','webkitRTCPeerConnection',
                 'EventSource'].includes(key)?5:
                ['print','alert','prompt','confirm'].includes(key)?6:
                key==='sendBeacon'?8:7;
              return function(){tag(n);return deny()}
            }""",
        ),
        ("()=>{denied=true}", "()=>{denied=true;tag(9)}"),
        (
            "denied=true; event.preventDefault()",
            "denied=true; event.preventDefault();"
            "tag(link.hasAttribute('download')?2:link.target?1:3)",
        ),
        ("denied=true;event.preventDefault()", "denied=true;event.preventDefault();tag(3)"),
        ("value:deny,configurable", "value:blocked(key),configurable"),
        ("'sendBeacon',{value:deny}", "'sendBeacon',{value:blocked('sendBeacon')}"),
    ):
        require(source.count(needle) == 1, "RUNNER")
        source = source.replace(needle, replacement)
    return source


# This closure lives only in the isolated observation world. Neither text
# nor readings cross CDP. The page cannot substitute its own DOM methods.
CLAIM = r""";((spec)=>{
 const unique=selector=>{
   const nodes=document.querySelectorAll(selector)
   if(nodes.length>1)throw 'AMBIGUOUS'
   return nodes[0]
 }
 const visible=el=>{
   if(!el||!el.checkVisibility({opacityProperty:true,visibilityProperty:true}))return false
   const b=el.getBoundingClientRect()
   if(!b.width||!b.height)return false
   if(b.left>=innerWidth||b.top>=innerHeight||b.right<=0||b.bottom<=0)return 'OFFSCREEN'
   return true
 }
 function ready(){
   const node=unique(spec.ready)
   return visible(node)===true&&
     (!(node instanceof HTMLCanvasElement)||node.width>0&&node.height>0)&&
     (spec.gone||[]).every(selector=>visible(unique(selector))===false)
 }
 const parse=text=>{
   if(typeof text!=='string'||text.length>256||/NaN|Infinity/i.test(text))throw 'METRIC'
   const values=text.match(/[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+-]?\d+)?/g)
   if(values?.length!==(spec.metricIndex===undefined?1:2)||
      !values.every(v=>Number.isFinite(Number(v))))throw 'METRIC'
   return Number(values[spec.metricIndex??0])
 }
 function metric(){
   const node=unique(spec.metric)
   if(visible(node)!==true)throw 'METRIC'
   if(spec.metricIndex!==undefined){
     // Adjacent child readings may have no separator in the parent's
     // textContent. Separate visible text nodes and reject hidden digits.
     const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT)
     const parts=[]
     for(let child;child=walker.nextNode();){
       if(parts.length>=64)throw 'METRIC'
       const text=child.textContent
       if(/\d/.test(text)&&visible(child.parentElement)!==true)throw 'METRIC'
       parts.push(text)
     }
     return parse(parts.join(' '))
   }
   const value=parse(node.textContent)
   if(typeof node.innerText==='string'){
     if(parse(node.innerText)!==value)throw 'METRIC'
   }else if(node.childElementCount)throw 'METRIC'
   return value
 }
 const refusal=code=>['AMBIGUOUS','METRIC','PRESENT','READY'].includes(code)?code:'EVIDENCE'
 let inputs=0,failed,baseline,anchor,peak,rest,mode,previous,edge,streak=0
 // Capture again at trusted contact. An automatic change during the
 // screenshot, hover, or an actionability wait cannot earn the claim.
 addEventListener('pointerdown',e=>{
   if(!e.isTrusted||failed)return
   inputs++
   try{
     if((inputs===1||spec.metric)&&!ready())throw 'READY'
     if(spec.metric){
       anchor=metric()
       if(inputs===1?anchor!==baseline:rest===undefined||anchor>rest)throw 'EVIDENCE'
     }else if(visible(unique(spec.effect))!==false)throw 'PRESENT'
   }catch(code){failed=refusal(code)}
 },true)
 globalThis.readClaim=stage=>{
   if(failed)return failed
   try{
     if(stage==='READY'&&!ready()){streak=0;return 'WAIT'}
     if(stage!=='READY'&&spec.metric&&!ready())return 'EVIDENCE'
     if(stage!=='READY'&&!inputs)return 'EVIDENCE'
     if(!spec.metric){
       const state=visible(unique(spec.effect))
       if(stage==='READY')return state===false?'OK':'PRESENT'
       return state===true?'OK':'WAIT'
     }
     const n=metric()
     if(stage==='CONFIRM')return (inputs===2?n>anchor:n<peak)?'OK':'EVIDENCE'
     const initial=stage==='READY', down=stage==='DOWN'
     if(mode!==stage){mode=stage;streak=0}
     if(!initial&&!(down?n<peak:n>anchor)){streak=0;return 'WAIT'}
     // Require three consecutive, directionally consistent observations.
     // Plateaus are valid; a single spike or a drifting baseline is not.
     if(streak&&(initial?n!==previous:down?n>previous:n<previous))streak=0
     if(!streak)edge=n
     previous=n
     if(++streak<3)return 'WAIT'
     if(initial)baseline=n
     else if(down)rest=edge
     else peak=edge
     return 'OK'
   }catch(code){return refusal(code)}
 }
})(CLAIM_LITERAL)"""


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
CANVAS = r"""(()=>{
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
 // Only observe status checks made by the renderer. No extra calls to
 // the graphics driver, and never inspect program objects or shader source.
 let gpu=0
 // Classify only diagnostics already requested by the page. Never fetch
 // source or query another handle. No log, symbol or line leaves the page.
 const stages=new WeakMap(), driver=[0,0,0,0]
 const setStage=stages.set.bind(stages),getStage=stages.get.bind(stages)
 const slice=Function.prototype.call.bind(String.prototype.slice)
 const match=Function.prototype.call.bind(RegExp.prototype.test)
 function note(stage,message){
   if(typeof message!=='string')return
   const text=slice(message,0,4096)
   const isError=/(?:^|\n)\s*(?:error\b|[^\n]{0,44}\berror\s*:)|failed to link|not compiled/i
   if(!match(isError,text))return
   const issue=match(/macro[^\n]{0,80}(?:redefin|already defined)|redefin[^\n]{0,80}macro/i,text)?1:
     match(/redeclara|redefin|already (?:declared|defined)/i,text)?2:
     match(/version directive|(?:unsupported|invalid|incorrect) (?:shader )?version/i,text)||
     match(/version [^\n]{0,30}not supported/i,text)?3:
     match(/undeclared identifier|unknown variable|reserved word/i,text)||
     match(/undefined (?:symbol|variable)/i,text)?4:
     match(/syntax error|unexpected token/i,text)?5:
     match(/cannot convert|type mismatch|no matching overload|incompatible types/i,text)?6:
     match(/precision/i,text)?7:
     match(/too many|exceeds|out of resources/i,text)?8:
     match(/link error|not linked|program link|link failed|not compiled/i,text)?9:
     match(/extension/i,text)?10:11
   driver[stage]=driver[stage]&&driver[stage]!==issue?12:issue
 }
 Object.defineProperty(window,'__maoeDriverMask',{get:()=>
   driver[0]+16*driver[1]+256*driver[2]+4096*driver[3]})
 for(const cls of [globalThis.WebGLRenderingContext,globalThis.WebGL2RenderingContext]){
   if(!cls)continue
   const apply=Reflect.apply
   for(const method of ['createShader','getShaderInfoLog','getProgramInfoLog']){
     const native=cls.prototype[method]
     if(typeof native!=='function')continue
     cls.prototype[method]=function(key){
       const result=apply(native,this,arguments)
       try{
         if(method==='createShader'){
           if(result&&key===0x8b31)setStage(result,0)
           if(result&&key===0x8b30)setStage(result,1)
         }else note(method==='getProgramInfoLog'?2:(getStage(key)??3),result)
       }catch{}
       return result
     }
   }
   for(const [method,offset] of [['getShaderParameter',0],['getProgramParameter',2]]){
     const original=cls.prototype[method]
     if(typeof original!=='function')continue
     cls.prototype[method]=function(handle,key){
       const value=apply(original,this,arguments)
       const shift=offset===0?(key===0x8b81?0:-1):key===0x8b82?2:key===0x8b83?4:-1
       if(shift>=0&&typeof value==='boolean')gpu|=(value?1:2)<<shift
       return value
     }
   }
 }
 Object.defineProperty(window,'__maoeProgramMask',{get:()=>gpu})
 // Only the optional compatibility build reports a single-node query and
 // its result. No Python bindings, selectors, objects or callback invocation.
 // The page can forge this hint, so it never contributes to acceptance.
 let probe=0, methods=-1
 const query=document.querySelectorAll.bind(document)
 const descriptor=Object.getOwnPropertyDescriptor, parent=Object.getPrototypeOf
 // Only a single real HTML canvas can be associated with a query.
 // A property accessor is unknown. Never invoke it to inspect capabilities.
 function inspectMethods(){
   const nodes=query('canvas')
   if(nodes.length!==1)return -1
   let value=0
   for(const name of ['createImage','cancelAnimationFrame','requestAnimationFrame','getContext']){
     let p=nodes[0], item
     for(let i=0;i<8&&p;i++){
       item=descriptor(p,name)
       if(item)break
       p=parent(p)
     }
     value=3*value+(!item?(p?0:2):!descriptor(item,'value')?0:typeof item.value==='function'?1:2)
   }
   return value
 }
 Object.defineProperty(window,'__maoeCanvasMethods',{get:()=>methods})
 const tri=x=>x===0||x===1||x===2
 Object.defineProperty(window,'__maoeCanvasProbe',{value:function(phase,node,width,height){
    methods=-1
    if(arguments.length!==4){probe=0;return}
    if(phase==='QUERY'&&node===0&&width===0&&height===0){probe=1;return}
    if(phase==='CALLBACK'&&probe===1&&tri(node)&&tri(width)&&tri(height)){
       probe=2+9*node+3*width+height
       if(node===1)try{methods=inspectMethods()}catch{}
       return
    }
    probe=0
 }})
 Object.defineProperty(window,'__maoeSelectorMask',{get:()=>probe})
})()"""

# This optional local probe only follows the one byte-bound literal above.
# Never export submitted text, unbounded diagnostics or application keys.
FRAGMENT = r"""(()=>{
 const body=__BOUND_LITERAL__, lines=body.split('\n').length
 const find=Function.prototype.call.bind(String.prototype.indexOf)
 const slice=Function.prototype.call.bind(String.prototype.slice)
 const test=Function.prototype.call.bind(RegExp.prototype.test)
 const exec=Function.prototype.call.bind(RegExp.prototype.exec)
 const apply=Reflect.apply, fragments=new WeakMap(),attached=new WeakMap()
 const get=Function.prototype.call.bind(WeakMap.prototype.get)
 const set=Function.prototype.call.bind(WeakMap.prototype.set)
 let count=0, line=0, kind=0, link=0
 function error(offset,msg){
   if(kind||typeof msg!=='string')return
   const text=slice(msg,0,4096)
   const row=exec(/(?:^|\n)\s*ERROR:\s*0:(\d{1,7}):([^\n]{0,500})/i,text)
   if(!row)return
   const n=(+row[1])-offset, part=row[2]
   if(n<1||n>lines){kind=1;return}
   line=n
   kind=test(/cannot convert|conversion/i,part)?2:
     test(/matching overload|overloaded function/i,part)?3:
     test(/dimension|different sizes|vector size/i,part)?4:
     test(/operand|operator/i,part)?5:test(/assign/i,part)?6:test(/return/i,part)?7:
     test(/type mismatch|incompatible types/i,part)?8:
     test(/identifier|unknown variable/i,part)?9:test(/syntax/i,part)?10:11
 }
 for(const c of [globalThis.WebGLRenderingContext,globalThis.WebGL2RenderingContext]){
   if(!c)continue
   for(const name of ['createShader','shaderSource','getShaderInfoLog','attachShader',
     'getProgramParameter']){
     const fn=c.prototype[name]
     if(typeof fn!=='function')continue
     c.prototype[name]=function(a,b){
       const value=apply(fn,this,arguments)
       try{
         if(name==='createShader'&&a===0x8b30&&value)set(fragments,value,-1)
         if(name==='shaderSource'&&get(fragments,a)!==undefined){
           if(get(fragments,a)>=0)count=2
           set(fragments,a,-1)
           if(typeof b==='string'&&b.length<=524288){
             const at=find(b,body)
             if(at>=0){
               count++
               if(find(b,body,at+1)!==-1||test(/#\s*line\b|\r/,b)||
                 (at>0&&b[at-1]!=='\n'&&body[0]!=='\n'))count=2
               let offset=0
               for(let i=0;i<at;i++)if(b[i]==='\n')offset++
               set(fragments,a,offset)
             }
           }
         }
         if(name==='getShaderInfoLog'&&get(fragments,a)>=0)error(get(fragments,a),value)
         if(name==='attachShader'&&get(fragments,b)>=0)set(attached,a,true)
         if(name==='getProgramParameter'&&b===0x8b82&&get(attached,a)&&typeof value==='boolean')
           link|=value?1:2
       }catch{}
       return value
     }
   }
 }
 Object.defineProperty(window,'__maoeBoundFragment',{get:()=>
   count===1?2+4*(line+4096*(kind+16*link)):count?1:0})
})()"""


async def fragment_result(page, text):
    unknown = {"match": "UNKNOWN", "line": 0, "kind": "UNKNOWN", "link": "UNKNOWN"}
    try:
        data = await asyncio.wait_for(page.evaluate("window.__maoeBoundFragment"), timeout=0.6)
    except Exception:
        return unknown
    if type(data) is not int or not (0 <= data < 4 * 4096 * 16 * 4):
        return unknown
    if data in (0, 1):
        return {**unknown, "match": "MULTIPLE" if data else "NONE"}
    number, kind, link = data >> 2 & 4095, data >> 14 & 15, data >> 18
    tags = (
        "UNKNOWN",
        "OUTSIDE",
        "CONVERSION",
        "OVERLOAD",
        "DIMENSION",
        "OPERANDS",
        "ASSIGNMENT",
        "RETURN",
        "TYPES",
        "IDENTIFIER",
        "SYNTAX",
        "OTHER",
    )
    if (
        data & 3 != 2
        or number > text.count("\n") + 1
        or kind >= len(tags)
        or (number == 0) != (kind < 2)
    ):
        return unknown
    return dict(
        match="ONE", line=number, kind=tags[kind], link=("UNKNOWN", "OK", "FAILED", "MIXED")[link]
    )


# Group actual failures by shader object, not by the last program created.
# Markers are compiler hints, never project or material identity. Only
# bounded masks leave the page. No application callbacks or driver requests.
MATERIAL = r"""(()=>{
 const src=new WeakMap(), bound=new WeakMap(), links=new WeakMap()
 const get=Function.prototype.call.bind(WeakMap.prototype.get)
 const set=Function.prototype.call.bind(WeakMap.prototype.set)
 const test=Function.prototype.call.bind(RegExp.prototype.test)
 const exec=Function.prototype.call.bind(RegExp.prototype.exec)
 const slice=Function.prototype.call.bind(String.prototype.slice)
 const apply=Reflect.apply
 const rows=Object.create(null), recorded=new WeakMap()
 let nrow=0, used=0, limited=false, different=false
 function record(shader,log){
   const text=get(src,shader)
   if(!text||typeof log!=='string')return
   const row=exec(/(?:^|\n)\s*ERROR:\s*0:(\d{1,7}):([^\n]{0,500})/i,slice(log,0,4096))
   if(!row)return
   if(get(recorded,shader))return
   if(nrow>=16){limited=true;return}
   set(recorded,shader,true)
   const msg=row[2], line=+row[1]
   const head=slice(text,0,8192)
   const label=exec(/(?:^|\n)\s*#define\s+SHADER_(?:TYPE|NAME)\s+(\w{1,64})\b/,head)
   const tag=label?label[1]:''
   const family=test(/^(?:PointsMaterial|points)$/i,tag)?1:
     test(/^(?:MeshStandardMaterial|MeshPhysicalMaterial|standard|physical)$/i,tag)?2:
     test(/^(?:MeshBasicMaterial|basic)$/i,tag)?3:
     test(/^(?:MeshLambertMaterial|lambert)$/i,tag)?4:
     test(/^(?:MeshPhongMaterial|phong)$/i,tag)?5:
     test(/^(?:ShaderMaterial|RawShaderMaterial)$/i,tag)?6:
     test(/^(?:SpriteMaterial|sprite)$/i,tag)?7:
     test(/^(?:MeshDepthMaterial|MeshDistanceMaterial|depth|distanceRGBA)$/i,tag)?8:
     test(/^(?:LineBasicMaterial|LineDashedMaterial|dashed)$/i,tag)?9:
     test(/\bgl_PointCoord\b/,text)?10:test(/\b(?:STANDARD|PHYSICAL)\b/,head)?11:0
   const issue=test(/matching overload|overloaded function/i,msg)?1:
     test(/dimension|different sizes|vector size/i,msg)?2:
     test(/cannot convert|conversion/i,msg)?3:test(/operand|operator/i,msg)?4:
     test(/assign/i,msg)?5:test(/syntax/i,msg)?6:test(/undeclared identifier/i,msg)?7:8
   let statement=''
   if(line>0&&line<=8192&&!test(/#\s*line\b|\r/,text)){
     let n=1,start=0
     for(let i=0;i<=text.length;i++)if(i===text.length||text[i]==='\n'){
       if(n++===line){statement=slice(text,start,i<start+512?i:start+512);break}
       start=i+1
     }
   }
   const classify=s=>test(/\btexture2D\b/,s)?1:test(/\btexture\b/,s)?2:
     test(/\btexture(?:Cube|Lod|2DProj|2DLodEXT|Proj|Grad)\b/,s)?3:
     test(/\b(?:mix|clamp|smoothstep|step)\b/,s)?4:
     test(/\b(?:min|max|pow|mod|abs|floor|ceil|round|exp)\b/,s)?5:
     test(/\b(?:normalize|dot|cross|reflect|refract|length)\b/,s)?6:
     test(/\b(?:dFdx|dFdy|fwidth)\b/,s)?7:
     test(/\b(?:vec[234]|mat[234]|float|int)\b/,s)?8:
     test(/(?:colorspace|toneMapping|linearTo|srgb|encodings)/i,s)?9:
     test(/(?:shadow|pcf)/i,s)?10:test(/(?:fog|light|irradiance)/i,s)?11:0
   const symbol=exec(/^\s*'([^']{1,80})'/,msg)
   const gl3=test(/#version\s+300\s+es/i,head)?1:0
   const features=(test(/#define\s+USE_MAP\b/,head)?1:0)+
     (test(/#define\s+USE_ENVMAP\b/,head)?2:0)+(test(/#define\s+USE_SHADOWMAP\b/,head)?4:0)+
     (test(/#define\s+USE_FOG\b/,head)?8:0)
   const data=1+4*(family+16*(issue+16*(classify(statement)+16*((symbol?classify(symbol[1]):0)+
     16*(gl3+2*features)))))
   const op=symbol?symbol[1]:''
   const builtin=test(/^mix$/,op)?1:test(/^smoothstep$/,op)?2:test(/^step$/,op)?3:
     test(/^clamp$/,op)?4:test(/^min$/,op)?5:test(/^max$/,op)?6:test(/^pow$/,op)?7:
     test(/^mod$/,op)?8:test(/^dot$/,op)?9:test(/^normalize$/,op)?10:
     test(/^texture2D$/,op)?11:test(/^texture$/,op)?12:test(/^textureCube$/,op)?13:
     test(/^(?:linearToOutputTexel|mapTexelToLinear|LinearTosRGB|sRGBToLinear)$/,op)?14:
     test(/^(?:unpackRGBAToDepth|packDepthToRGBA|getShadow)$/,op)?15:0
   const flags=(test(/#define\s+texture2D\s+texture\b/,head)?1:0)+
     (test(/\b(?:sampler\w*|vec[234]|float)\s+texture\b/,text)?2:0)+
     (test(/\bgl_FragColor\b/,statement)?4:0)+(test(/\bgl_FragCoord\b/,statement)?8:0)+
     (test(/\btexture2D\s*\(/,statement)?16:0)+(test(/\b(?:shadow|pcf)/i,statement)?32:0)+
     (test(/\b(?:fog|light|irradiance)/i,statement)?64:0)
   if(!statement||nrow&&statement!==rows[0].statement)different=true
   rows[nrow++]={shader,statement,data,detail:builtin+16*flags}
 }
 for(const c of [globalThis.WebGLRenderingContext,globalThis.WebGL2RenderingContext]){
   if(!c)continue
   for(const name of ['createShader','shaderSource','getShaderInfoLog','attachShader',
     'getProgramParameter']){
     const fn=c.prototype[name]
     if(typeof fn!=='function')continue
     c.prototype[name]=function(a,b){
       const v=apply(fn,this,arguments)
       try{
         if(name==='createShader'&&a===0x8b30&&v)set(src,v,'')
         if(name==='shaderSource'&&get(src,a)!==undefined){
           if(typeof b==='string'&&b.length<=524288&&(used+=b.length)<=4194304)set(src,a,b)
           else limited=true
         }
         if(name==='attachShader'&&get(src,b)!==undefined)set(bound,a,b)
         if(name==='getProgramParameter'&&b===0x8b82&&get(bound,a)&&typeof v==='boolean'){
           const shader=get(bound,a)
           set(links,shader,(get(links,shader)||0)|(v?1:2))
         }
         if(name==='getShaderInfoLog')record(a,v)
       }catch{limited=true}
       return v
     }
   }
 }
 Object.defineProperty(window,'__maoeMaterial',{get:()=>{
    if(limited)return 3
    if(!nrow)return 0
    const masks=[different?0:1]
    for(let i=0;i<nrow;i++){
      const r=rows[i]
      masks[1+i*2]=r.data+8388608*(get(links,r.shader)||0)
      masks[2+i*2]=r.detail
    }
    return masks
 }})
})()"""


def material_groups(value):
    empty = dict(match="UNKNOWN")
    if type(value) is list:
        if not (
            3 <= len(value) <= 33
            and len(value) % 2
            and all(type(v) is int for v in value)
            and value[0] in (0, 1)
        ):
            return empty
        symbols = (
            "UNKNOWN",
            "MIX",
            "SMOOTHSTEP",
            "STEP",
            "CLAMP",
            "MIN",
            "MAX",
            "POW",
            "MOD",
            "DOT",
            "NORMALIZE",
            "TEXTURE2D",
            "TEXTURE",
            "TEXTURECUBE",
            "COLOR",
            "SHADOW",
        )
        tags = (
            "ALIAS_2D",
            "NAME_TEXTURE",
            "FRAG_COLOR",
            "FRAG_COORD",
            "CALL_2D",
            "SHADOW",
            "LIGHT",
        )
        groups = []
        for mask, detail in zip(value[1::2], value[2::2], strict=True):
            item = material_groups(mask)
            if item.pop("match") != "ONE" or not 0 <= detail < 2048:
                return empty
            item["builtin"] = symbols[detail & 15]
            item["hints"] = [tag for i, tag in enumerate(tags) if detail & (16 << i)]
            if len(value) == 3:
                return {"match": "ONE", **item}
            for group in groups:
                if all(group[k] == v for k, v in item.items()):
                    group["count"] += 1
                    break
            else:
                groups.append({**item, "count": 1})
        return dict(match="MULTIPLE", sameStatement=bool(value[0]), groups=groups)
    if type(value) is not int or not 0 <= value < 2**25:
        return empty
    if value in (0, 2, 3):
        return {"match": {0: "NONE", 2: "MULTIPLE", 3: "LIMIT"}[value]}
    family = (
        "UNKNOWN",
        "POINTS",
        "STANDARD",
        "BASIC",
        "LAMBERT",
        "PHONG",
        "CUSTOM",
        "SPRITE",
        "DEPTH",
        "LINE",
        "POINT_COORD_HINT",
        "PHYSICAL_HINT",
    )
    errors = (
        "UNKNOWN",
        "OVERLOAD",
        "DIMENSION",
        "CONVERSION",
        "OPERANDS",
        "ASSIGNMENT",
        "SYNTAX",
        "IDENTIFIER",
        "OTHER",
    )
    ops = (
        "UNKNOWN",
        "TEXTURE2D",
        "TEXTURE",
        "TEXTURE_OTHER",
        "BLEND",
        "MATH",
        "VECTOR",
        "DERIVATIVE",
        "CONSTRUCTOR",
        "COLOR",
        "SHADOW",
        "LIGHT",
    )
    f, e, stmt, sym = ((value >> shift) & 15 for shift in (2, 6, 10, 14))
    if value & 3 != 1 or f >= len(family) or not 0 < e < len(errors) or max(stmt, sym) >= len(ops):
        return empty
    return dict(
        match="ONE",
        family=family[f],
        kind=errors[e],
        statement=ops[stmt],
        symbol=ops[sym],
        glsl300=bool(value & 1 << 18),
        features=[
            tag for i, tag in enumerate(("MAP", "ENV", "SHADOW", "FOG")) if value & (1 << (19 + i))
        ],
        link=("UNKNOWN", "OK", "FAILED", "MIXED")[value >> 23],
    )


CANVAS_DOM = """(()=>{
 const nodes=document.querySelectorAll('canvas')
 for(const node of nodes){
   const rect=node.getBoundingClientRect()
   if(rect.width>0&&rect.height>0&&node.width&&node.height)return 'SIZED'
 }
 if(nodes.length)return 'ZERO_SIZE'
 return document.querySelector('taro-canvas-core,taro-canvas')?'HOST_ONLY':'NONE'
})()"""


def selector_hint(mask):
    """Last SDK result, not DOM dimensions or proof of application execution."""
    if type(mask) is not int or not 0 <= mask <= 28:
        mask = 0
    value = max(0, mask - 2)
    size = ("UNKNOWN", "POSITIVE", "NONPOSITIVE")
    return {
        "untrusted": True,
        "query": "OBSERVED" if mask else "UNKNOWN",
        "callback": "OBSERVED" if mask >= 2 else "UNKNOWN",
        "node": ("UNKNOWN", "PRESENT", "ABSENT")[value // 9],
        "width": size[(value // 3) % 3],
        "height": size[value % 3],
    }


def canvas_methods(mask):
    value = mask if type(mask) is int and 0 <= mask < 81 else 0
    names = ("context", "animation", "cancel", "image")
    return {
        name: ("UNKNOWN", "PRESENT", "ABSENT")[value // (3**i) % 3] for i, name in enumerate(names)
    }


def script_type(error):
    # Playwright's name can be set to any string by the application.
    name = getattr(error, "name", None)
    if not isinstance(name, str):
        return "UNKNOWN"
    return {
        "Error": "ERROR",
        "TypeError": "TYPE_ERROR",
        "ReferenceError": "REFERENCE_ERROR",
        "SyntaxError": "SYNTAX_ERROR",
        "RangeError": "RANGE_ERROR",
        "EvalError": "EVAL_ERROR",
        "URIError": "URI_ERROR",
        "DOMException": "DOM_EXCEPTION",
    }.get(name, "UNKNOWN")


def driver_groups(value):
    categories = (
        "UNKNOWN",
        "MACRO_REDEFINITION",
        "REDECLARATION",
        "VERSION",
        "IDENTIFIER",
        "SYNTAX",
        "TYPES",
        "PRECISION",
        "LIMIT",
        "LINK",
        "EXTENSION",
        "OTHER",
        "MULTIPLE",
    )
    bits = value if type(value) is int and 0 <= value < 65536 else 0
    result = {}
    for index, stage in enumerate(("vertex", "fragment", "program", "unknown")):
        code = (bits >> (4 * index)) & 15
        result[stage] = categories[code] if code < len(categories) else "UNKNOWN"
    return result


def error_group(text):
    # Primitive error arguments only. Classification is untrusted and can
    # never change the refusal, release an input or issue acceptance.
    text = text[:4096].lower()
    if re.search(r"\bshader|glsl|webglprogram|validate_status|linkprogram|fragment shader", text):
        for key, pattern in (
            ("SHADER_MACRO", r"macro[^\n]{0,80}redefin|redefin[^\n]{0,80}macro"),
            ("SHADER_REDECLARATION", r"redeclara|redefin|already (?:declared|defined)"),
            ("SHADER_VERSION", r"version directive|(?:invalid|unsupported) (?:shader )?version"),
            ("SHADER_IDENTIFIER", r"undeclared identifier|unknown variable|reserved word"),
            ("SHADER_TYPES", r"cannot convert|type mismatch|no matching overload|dimension"),
            ("SHADER_SYNTAX", r"syntax error|unexpected token"),
            ("SHADER_PRECISION", r"precision (?:mismatch|error|qualifier)"),
            ("SHADER_LIMIT", r"too many|exceeds|out of resources"),
            ("SHADER_LINK", r"link error|not linked|program link|link failed"),
        ):
            if re.search(pattern, text):
                return key
        return "SHADER"
    for key, pattern in (
        ("CSP", r"content security policy|unsafe-eval|refused to (?:execute|load|connect)"),
        (
            "GPU_CONTEXT",
            r"context (?:creation|lost|could not be created)|error creating webgl context",
        ),
        ("GPU_EXTENSION", r"(?:webgl|three|extension).{0,120}(?:not supported|unsupported)"),
        (
            "GPU_MATERIAL",
            r"unknown (?:uniform|material)|not a property of|shader material|uniform[1-4]",
        ),
        ("GPU_BUFFER", r"framebuffer|bufferattribute|buffergeometry|bounding sphere"),
        ("TEXTURE", r"\btexture|webgltextures|teximage|imagebitmap|data texture"),
        ("ASSET", r"failed to (?:fetch|load)|networkerror|asset|image load|加载失败"),
        ("GRAPHICS", r"\bthree\b|webgl|canvas|renderer|场景|画布"),
        ("ENVIRONMENT", r"not implemented|not supported|is not defined|未实现|不支持"),
        ("FRAMEWORK", r"react|hook|component|taro|hydration"),
        ("INITIALIZE", r"init|初始化"),
    ):
        if re.search(pattern, text):
            return key
    return "OTHER"


CSP_GROUPS = (
    "CONNECT",
    "IMAGE",
    "SCRIPT_INLINE",
    "SCRIPT_EVAL",
    "SCRIPT",
    "WORKER",
    "FONT",
    "OTHER",
)


def csp_group(text):
    """Fallback only for the first CSP console error. Return no app-controlled strings."""
    if not isinstance(text, str):
        return "OTHER"
    # Discard address tokens before checking hints. A path containing e.g.
    # "worker-src" need not be a worker policy failure.
    text = re.sub(r"""//[^\s"'<>]+""", "", text[:4096].lower())
    for key, pattern in (
        ("CONNECT", r"\bconnect-src\b|refused to connect\b|\bconnecting to\b"),
        ("IMAGE", r"\bimg-src\b|\b(?:load|loading) (?:the |an )?image\b"),
        ("WORKER", r"\bworker-src\b|\b(?:create|creating) (?:a )?(?:shared )?worker\b"),
        ("FONT", r"\bfont-src\b|\b(?:load|loading) (?:the |a )?font\b"),
        ("SCRIPT_INLINE", r"\bscript-src-attr\b|\binline (?:script|event handler|javascript)\b"),
        ("SCRIPT_EVAL", r"\bunsafe-eval\b|\bevaluat(?:e|ing) a string as javascript\b"),
        ("SCRIPT", r"\bscript-src(?:-elem)?\b|\b(?:load|loading) (?:the |a )?script\b"),
    ):
        if re.search(pattern, text):
            return key
    return "OTHER"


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


class LoadSites:
    """Local-only coordinates in an already observed external script.

    Read only existing debugger events. Never fetch scripts, maps, expressions,
    scopes or stack text. Unmatched top frames do not fall through to a caller.
    """

    def __init__(self, files):
        scripts = sorted(
            (path for path in files if path.endswith((".js", ".mjs"))),
            key=lambda path: path.encode("utf-16-be"),
        )
        self.assets = {
            BASE + quote(path): (slot, files[path]) for slot, path in enumerate(scripts, 1)
        }
        self.served_urls = set()
        self.hashes = {}
        self.bindings = {}
        self.events = []
        self.unbound = 0
        self.console_count = 0
        self.limited = False

    def served(self, url):
        if url in self.assets:
            self.served_urls.add(url)

    def parsed(self, event):
        sid = event.get("scriptId")
        if type(sid) is not str or not re.fullmatch("[0-9]{1,16}", sid):
            return
        if sid in self.bindings:
            self.bindings[sid] = None
            return
        if len(self.bindings) >= 4096:
            self.limited = True
            return
        self.bindings[sid] = None
        url = event.get("url")
        if (
            type(url) is not str
            or len(url) > 8192
            or event.get("hasSourceURL")
            or event.get("isLiveEdit")
            or event.get("startLine") != 0
            or event.get("startColumn") != 0
            or event.get("scriptLanguage") != "JavaScript"
            or (event.get("executionContextAuxData") or {}).get("isDefault") is not True
        ):
            return
        key = url.partition("?")[0].partition("#")[0]
        if key not in self.served_urls:
            return
        slot, body = self.assets[key]
        if slot not in self.hashes:
            self.hashes[slot] = hashlib.sha256(body).hexdigest()
        if event.get("hash") == self.hashes[slot]:
            self.bindings[sid] = (slot, body)

    def note(self, item, phase):
        if len(self.events) + self.unbound - self.console_count >= 32:
            self.limited = True
            return
        self.unbound += 1
        frames = item.get("callFrames")
        if type(frames) is not list or not frames or type(frames[0]) is not dict:
            return
        pos = frames[0].get("location")
        kind = "REJECTION" if item.get("reason") == "promiseRejection" else "EXCEPTION"
        error = {
            "TypeError": "TYPE_ERROR",
            "ReferenceError": "REFERENCE_ERROR",
            "SyntaxError": "SYNTAX_ERROR",
        }.get((item.get("data") or {}).get("className"), "OTHER")
        self._locate(pos, kind, error, phase)

    def console(self, item, phase):
        # Only a delivered location. Ignore arguments, object references and
        # lower frames. A warning may be unrelated to any exception.
        if self.console_count >= 12:
            self.limited = True
            return
        self.console_count += 1
        self.unbound += 1
        frames = (item.get("stackTrace") or {}).get("callFrames")
        if type(frames) is list and frames:
            kind = "WARNING" if item.get("type") == "warning" else "CONSOLE_ERROR"
            self._locate(frames[0], kind, "OTHER", phase)

    def _locate(self, pos, kind, error, phase):
        if type(pos) is not dict or type(pos.get("scriptId")) is not str:
            return
        target = self.bindings.get(pos["scriptId"])
        if not target:
            return
        slot, body = target
        line, column = pos.get("lineNumber"), pos.get("columnNumber")
        if not all(type(i) is int and 0 <= i < len(body) for i in (line, column)):
            return
        stages = {"NAVIGATE", "READY", "WAIT_BEFORE", "FRAME_BEFORE", "WAIT_AFTER", "FRAME_AFTER"}
        self.events.append(
            (
                body,
                dict(
                    slot=slot,
                    line=line + 1,
                    column=column + 1,
                    kind=kind,
                    phase=phase if phase in stages else "OTHER",
                    error=error,
                ),
            )
        )
        self.unbound -= 1

    def report(self, limited):
        # Check line boundaries once per file outside the paused callback.
        # V8 uses UTF-16 code units. Ignore byte offsets and source maps.
        valid = set()
        by_slot = {}
        for i, (_, event) in enumerate(self.events):
            by_slot.setdefault(event["slot"], []).append(i)
        for indices in by_slot.values():
            body = self.events[indices[0]][0]
            if len(body) > 8 * 1024**2:
                self.limited = True
                continue
            try:
                text = body.decode("utf-8")
            except UnicodeError:
                continue
            if text.startswith("\ufeff"):
                continue
            lines = {}
            for i in indices:
                lines.setdefault(self.events[i][1]["line"], []).append(i)
            begin = 0
            for line, stop in enumerate(re.finditer(r"\r\n|[\n\r\u2028\u2029]|\Z", text), 1):
                if line > 100000:
                    self.limited = True
                    break
                if line in lines:
                    units = len(text[begin : stop.start()].encode("utf-16-le")) // 2
                    valid.update(i for i in lines.pop(line) if self.events[i][1]["column"] <= units)
                if not lines:
                    break
                begin = stop.end()
        return dict(
            untrusted=True,
            limited=self.limited or limited,
            unbound=self.unbound + len(self.events) - len(valid),
            events=[self.events[i][1] for i in sorted(valid)],
        )


def diagnostic_review(diagnostic):
    """Return only a closed investigation category. Page signals cannot grant a retry."""
    failure = diagnostic.get("failure", {})
    hints = diagnostic.get("loadHints", {})
    if (
        "policy" in diagnostic
        or failure.get("consoleGroup") == "CSP"
        or "cspGroup" in failure
        or any(
            "SECURITY" in diagnostic.get(k, {}).get("faults", [])
            for k in ("failure", "before", "after")
        )
    ):
        return "CHECK_OFFLINE_POLICY"
    if diagnostic.get("limited") or hints.get("limited"):
        return "CHECK_EVIDENCE_LIMIT"
    if failure.get("program", {}).get("link") in ("FAILED", "MIXED"):
        return "CHECK_GRAPHICS_LINK"
    if failure.get("program", {}).get("compile") in ("FAILED", "MIXED"):
        return "CHECK_GRAPHICS_COMPILE"
    signals = set(failure.get("faults", []))
    if hints.get("untrusted") is True and hints.get("limited") is False:
        before = hints.get("before", {})
        for kind in ("exception", "warning", "error", "log"):
            signals.update(before.get(kind, []))
    if signals & {"MISSING_GLOBAL", "PLATFORM", "PLATFORM_API", "UNDEFINED_NAME"}:
        return "CHECK_HOST_BINDINGS"
    if signals & {"IMAGE_FACTORY", "ANIMATION_FRAME", "CANVAS_METHOD", "CANVAS_MISSING_METHOD"}:
        return "CHECK_CANVAS_API"
    if signals & {"ASSET_DECODE", "MISSING_FILE"}:
        return "CHECK_ASSET_INPUTS"
    if signals & {"EMPTY_DATA", "INVALID_JSON"}:
        return "CHECK_DATA_INPUTS"
    if signals & {"NETWORK", "FETCH_FAILED"}:
        return "CHECK_OFFLINE_DEPENDENCIES"
    if signals & {"TYPE", "TYPE_ERROR", "MISSING_VALUE", "MISSING_METHOD"} or diagnostic.get(
        "firstScript", {}
    ).get("type") in ("TYPE_ERROR", "SYNTAX_ERROR", "REFERENCE_ERROR", "ERROR"):
        return "CHECK_SCRIPT_LOCATION"
    return "CHECK_STARTUP_EVIDENCE"


def review_windows(diagnostic):
    """Summarize the same run, without attributing cumulative faults to a retry."""
    hints = diagnostic["loadHints"]
    result = dict(advisoryOnly=True, canRetry=False)
    if "after" not in hints:
        result["before"] = diagnostic_review(diagnostic)
        return result
    for window in ("before", "after"):
        # Only loadHints is split at the input boundary. A caught exception
        # from startup remains in the cumulative list after a quiet tap.
        scoped = {
            "untrusted": hints.get("untrusted"),
            "limited": hints.get("limited"),
            "before": hints[window],
        }
        category = diagnostic_review({"loadHints": scoped})
        if window == "after" and category == "CHECK_STARTUP_EVIDENCE":
            category = "CHECK_INPUT_EFFECT"
        result[window] = category
    return result


def load_hint(message):
    """Classify explicit signals only, never a stack frame or generic loading copy."""
    if not isinstance(message, str):
        return "UNKNOWN"
    line = message[:513].partition("\n")[0]
    if len(line) > 512:
        return "UNKNOWN"
    kind, _, text = line.strip().lower().partition(":")
    if kind not in (
        "error",
        "typeerror",
        "syntaxerror",
        "referenceerror",
        "encodingerror",
        "invalidstateerror",
        "networkerror",
        "domexception",
    ):
        kind, text = "", line
    text = text.strip().lower().rstrip(".。")
    for category, pattern in (
        (
            "ASSET_DECODE",
            r"(?:the )?source image (?:cannot|could not) be decoded"
            r"|(?:image|asset|audio)_decode_failed"
            r"|(?:image|audio|asset) decode failed|failed to decode (?:image|audio|asset)"
            r"|(?:图像|图片|音频|素材)解码失败",
        ),
        (
            "MISSING_FILE",
            r"enoent(?:: .*)?|(?:net::)?err_file_not_found"
            r"|local file not found|本地文件不存在",
        ),
        (
            "EMPTY_DATA",
            r"(?:response )?data (?:is )?empty|empty[ _](?:data|response(?: body)?)"
            r"|数据为空|空数据",
        ),
        (
            "INVALID_JSON",
            r"unexpected end of json input|invalid[ _]json|json parse error|json\s*解析失败"
            r"|.* is not valid json|(?:expected|unexpected|bad|unterminated|no number).*"
            r" in json at position \d+(?: \(line \d+ column \d+\))?",
        ),
        ("FETCH_FAILED", r"failed to fetch"),
        (
            "NETWORK",
            r"network(?: request)?[ _](?:failed|error)|网络错误|网络请求失败"
            r"|networkerror when attempting to fetch resource"
            r"|net::err_(?:internet_disconnected|connection_refused|name_not_resolved|timed_out)",
        ),
        ("PLATFORM_API", r"(?:tt|wx|my|uni|taro)(?:\.[\w$]+)? is not (?:defined|a function)"),
        ("UNDEFINED_NAME", r"[\w$]+ is not defined"),
        ("MISSING_VALUE", r"cannot read properties of (?:null|undefined)(?: \(reading .*\))?"),
    ):
        if re.fullmatch(pattern, text):
            return category
    return {
        "typeerror": "TYPE_ERROR",
        "referenceerror": "REFERENCE_ERROR",
        "syntaxerror": "SYNTAX_ERROR",
        "networkerror": "NETWORK",
    }.get(kind, "UNKNOWN")


def load_arguments(args):
    # Only already-delivered CDP primitives, native error descriptions and
    # shallow string previews. Never dereference a handle, getter or stack.
    signals = set()
    for arg in args[:8]:
        if arg.get("type") == "string":
            signals.add(load_hint(arg.get("value")))
        elif arg.get("subtype") == "error":
            signals.add(load_hint(arg.get("description")))
        elif arg.get("type") == "object":
            for prop in (arg.get("preview") or {}).get("properties", [])[:12]:
                if prop.get("type") == "string" and prop.get("name") in (
                    "code",
                    "message",
                    "errMsg",
                    "error",
                ):
                    signals.add(load_hint(prop.get("value")))
    return signals - {"UNKNOWN"}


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
        pivot = count // 2 if "midX" in step else 0
        n = 0
        while n < count:
            limit = pivot if n < pivot else count
            n += 1
            if paced:
                # Skip expired intermediate points under CDP backpressure.
                # Never fabricate event timestamps or skip the real endpoint.
                n = min(limit, max(n, int((loop.time() - start) * count / duration) + 1))
            await asyncio.sleep(max(0, start + duration * n / count - loop.time()))
            if paced:
                n = min(limit, max(n, int((loop.time() - start) * count / duration)))
            # Never skip a requested waypoint, even under backpressure.
            if pivot and n <= pivot:
                tx, ty = step["midX"], step["midY"]
                ratio = n / pivot
            else:
                if pivot:
                    x, y = step["midX"], step["midY"]
                tx, ty = step["toX"], step["toY"]
                ratio = (n - pivot) / (count - pivot)
            sent += 1
            await send(
                "touchMove",
                [
                    {
                        "x": x + (tx - x) * ratio,
                        "y": y + (ty - y) * ratio,
                        "id": 0,
                    }
                ],
            )
    await send("touchEnd", [])
    return sent


async def shutdown(resource, phase, *, budget=5):
    # Preserve cancellation and terminal failures. An unconfirmed close must
    # never leave a recoverable pre-input result for the owner to act upon.
    pending = sys.exc_info()[1]
    try:
        await asyncio.wait_for(resource.close(), timeout=budget)
    except Exception as exc:
        if pending is None or (
            isinstance(pending, ObservationError)
            and str(pending) in ("SCRIPT", "CLAIM_READY")
            and pending.receipt["startedInput"] is False
        ):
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
    policy_enabled = request.get("diagnose") is True and not request["steps"]
    if policy_enabled:
        guard = policy_guard(guard)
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
    sites = LoadSites(files) if request.get("loadSites") else None
    literal = (
        fragment_template(files, request["fragmentProbe"]) if "fragmentProbe" in request else None
    )
    claim = request.get("claim")
    observation = {}
    started_input = False
    measured = []
    timing = {}
    stats = {"untrusted": True, "steps": []} if "statsKey" in request else None
    paced = request.get("pacedDrag") is True
    timed_steps = stats is not None or request.get("extendedTouch") is True or paced
    step_timings = []
    faults = []
    hints = set()
    pauses = 0
    first_script = None
    first_console = None
    first_csp = "OTHER"
    first_policy = None
    # Group by the first dispatch attempt. Cumulative appHints/faults cannot
    # distinguish a repeated exception from a quiet retry. Neither proves cause.
    load_groups = {"before": {}, "after": {}}
    load_counts = {}
    load_limited = False

    def record_load(kind, args):
        nonlocal load_limited
        window = "after" if started_input else "before"
        # Noisy startup logs must not consume the warning or exception budget.
        count = load_counts.get((window, kind), 0)
        if count == 64:
            load_limited = True
            return
        load_counts[window, kind] = count + 1
        signals = load_arguments(args)
        if signals or kind != "log":
            load_groups[window].setdefault(kind, set()).update(signals or {"UNKNOWN"})

    def load_report():
        report = {"untrusted": True, "limited": load_limited or observation["limited"]}
        windows = ("before", "after") if started_input else ("before",)
        for window in windows:
            report[window] = {key: sorted(values) for key, values in load_groups[window].items()}
        return report

    def console_args(item):
        hints.update(console_hints(item))
        kind = item.get("type")
        if sites is not None and kind in ("warning", "error"):
            sites.console(item, phase)
        if kind in ("warning", "error", "log"):
            record_load(kind, item.get("args", []))

    def console_event(msg):
        nonlocal first_console, first_csp
        if msg.type != "error":
            return
        error()
        if diagnose and first_console is None:
            text = msg.text[:4096]
            first_console = error_group(text)
            if first_console == "CSP":
                first_csp = csp_group(text)

    async def resume(item):
        nonlocal pauses
        pauses += 1
        try:
            if item.get("reason") in {"exception", "promiseRejection"} and pauses <= 32:
                if sites is not None:
                    sites.note(item, phase)
                record_load("exception", [item.get("data") or {}])
                category = fault_category(item)
                if category not in faults:
                    faults.append(category)
            if pauses == 32:
                observation["limited"] = True
                await session.send("Debugger.setPauseOnExceptions", {"state": "none"})
        finally:
            await session.send("Debugger.resume")

    async def sample():
        nonlocal first_csp
        # Reuse the existing observation, without an extra browser operation.
        csp = first_console == "CSP"
        expression = "[" + CANVAS_DOM + ",readCspGroup()]" if csp else CANVAS_DOM
        result = await session.send(
            "Runtime.evaluate",
            {"contextId": world, "expression": expression, "returnByValue": True},
        )
        dom = result["result"].get("value")
        if csp:
            dom, trusted = dom
            if trusted in CSP_GROUPS:
                first_csp = trusted
        require(dom in ("NONE", "ZERO_SIZE", "HOST_ONLY", "SIZED"), "BROWSER")
        mask = await page.evaluate("window.__maoeCanvasMask")
        require(type(mask) is int and 0 <= mask < 512, "BROWSER")
        categories = ("OK", "NULL", "THREW")
        return {
            "canvas": dom,
            "selector": selector_hint(await page.evaluate("window.__maoeSelectorMask")),
            "methods": canvas_methods(await page.evaluate("window.__maoeCanvasMethods")),
            "contexts": {
                key: [name for i, name in enumerate(categories) if mask & (1 << (3 * n + i))]
                for n, key in enumerate(("2d", "webgl", "webgl2"))
            },
            "faults": list(faults),
            "appHints": sorted(hints),
        }

    def deny(reason, resource="UNKNOWN", scope="UNKNOWN"):
        nonlocal problem, first_policy
        problem = "POLICY"
        if policy_enabled and first_policy is None:
            first_policy = {
                "phase": phase,
                "reason": reason,
                "resource": resource,
                "scope": scope,
            }

    def denied_request(req, reason):
        if not policy_enabled:
            deny("REQUEST")
            return
        address = req.url.partition("?")[0].partition("#")[0]
        scope = (
            "LOCAL"
            if address.startswith(BASE)
            else "EXTERNAL"
            if address.startswith(("http:", "https:", "ws:", "wss:"))
            else "OTHER"
        )
        if scope == "EXTERNAL":
            reason = "EXTERNAL"
        elif scope == "LOCAL" and address not in resources:
            reason = "MISSING"
        deny(reason, RESOURCE_GROUPS.get(req.resource_type, "OTHER"), scope)

    def denied_guard(kind):
        reason = (
            GUARD_GROUPS[kind] if type(kind) is int and 0 <= kind < len(GUARD_GROUPS) else "GUARD"
        )
        deny(reason)

    async def policy_error():
        if not policy_enabled or started_input:
            return ObservationError("POLICY", started_input)
        if first_policy is None:
            deny("GUARD")
        report = dict(first_policy)
        if report["reason"] == "CSP":
            # Only the isolated monitor can corroborate the browser event.
            # Never consult a page getter, navigate or retry after rejection.
            report["reason"] = "GUARD"
            try:
                sample = await asyncio.wait_for(
                    session.send(
                        "Runtime.evaluate",
                        {
                            "contextId": world,
                            "expression": "readPolicyCsp()",
                            "returnByValue": True,
                        },
                    ),
                    timeout=0.4,
                )
                group, scope = sample["result"]["value"]
                if group in (*RESOURCE_GROUPS.values(), "OTHER", "CONNECT", "WORKER", "FRAME") and (
                    scope in ("LOCAL", "EXTERNAL", "OTHER")
                ):
                    report.update(reason="CSP", resource=group, scope=scope)
            except Exception:
                pass
        return ObservationError("POLICY", False, {"policy": report})

    def error(*event):
        nonlocal problem, first_script
        if diagnose and first_script is None:
            kind = script_type(event[0]) if event else "CONSOLE_ERROR"
            first_script = {"phase": phase, "type": kind}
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
                    if sites is not None and req.resource_type == "script":
                        sites.served(url)
                    await route.fulfill(
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
                        content_type=kind,
                        body=content,
                    )
                    return
        reason = (
            "METHOD"
            if req.method != "GET"
            else "REQUEST_LIMIT"
            if count > 2048
            else "BYTE_LIMIT"
            if traffic > 2 * MAX_BUILD
            else "NAVIGATION"
            if req.resource_type == "document"
            else "HTML"
            if resource and resource[0].startswith("text/html")
            else "RESOURCE_TYPE"
        )
        denied_request(req, reason)
        await route.abort()

    async def reject_socket(socket):
        deny("SOCKET", "WEBSOCKET")
        await socket.close()

    def finished(req):
        nonlocal last
        pending.discard(req)
        last = asyncio.get_running_loop().time()

    def created(item):
        nonlocal world
        if item["context"].get("name") == "maoe-observe":
            world = item["context"]["id"]

    async def guard_status():
        require(world is not None, "GUARD_UNPROVEN")
        if policy_enabled:
            allowed, kind = await page.evaluate(
                "[window.__maoeDenied === false,window.__maoeDenyKind]"
            )
            if allowed is False:
                denied_guard(kind)
        else:
            allowed = await page.evaluate("window.__maoeDenied === false")
        require(allowed is not False, "POLICY")
        require(allowed is True, "GUARD_UNPROVEN")
        reply = await session.send(
            "Runtime.evaluate",
            {
                "contextId": world,
                "expression": "readObservation()",
                "returnByValue": True,
            },
        )
        status = reply["result"].get("value")
        require(type(status) is dict and type(status.get("blocked")) is bool, "GUARD_UNPROVEN")
        if status["blocked"]:
            deny("CSP")
            raise RefusedError("POLICY")
        return status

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
        status = await guard_status()
        # A denial may arrive while the isolated-world read is in flight.
        require(not problem, problem)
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

    async def check_claim(stage, ms):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + ms / 1000
        while True:
            require(not problem, problem)
            reply = await session.send(
                "Runtime.evaluate",
                {
                    "contextId": world,
                    "expression": f"readClaim('{stage}')",
                    "returnByValue": True,
                },
            )
            require(not problem, problem)
            code = reply["result"].get("value")
            if code in ("AMBIGUOUS", "METRIC", "PRESENT", "READY"):
                raise RefusedError("CLAIM_" + code)
            require(code in ("OK", "WAIT"), "CLAIM_EVIDENCE")
            remaining = deadline - loop.time()
            if code == "OK" and (ms == 0 or remaining >= 0):
                return
            require(remaining > 0, "CLAIM_" + (stage if ms else "EVIDENCE"))
            await asyncio.sleep(min(0.1, remaining))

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
        comparison = request.get("graphics") == "webgl1"
        if diagnose or comparison:
            blank = await ctx.new_page()
            webgl, webgl2 = await blank.evaluate(CAPABILITIES)
            await blank.close()
            if comparison:
                require(webgl is True and webgl2 is False, "GRAPHICS_UNAVAILABLE")
        if diagnose:
            observation.update(webgl=webgl, webgl2=webgl2, limited=False)
            init = CANVAS
            if literal is not None:
                init += ";\n" + FRAGMENT.replace("__BOUND_LITERAL__", json.dumps(literal))
            if request.get("materialProbe"):
                init += ";\n" + MATERIAL
            await ctx.add_init_script(script=init)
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
            session.on("Runtime.consoleAPICalled", console_args)
            session.on("Debugger.paused", resume)
            if sites is not None:
                session.on("Debugger.scriptParsed", sites.parsed)
            await session.send("Debugger.enable", {"maxScriptsCacheSize": 0})
            await session.send("Debugger.setPauseOnExceptions", {"state": "all"})
        monitor = MONITOR + (CSP_MONITOR if diagnose else "")
        if policy_enabled:
            monitor += POLICY_MONITOR
        if claim:
            monitor += CLAIM.replace("CLAIM_LITERAL", json.dumps(claim))
        await session.send(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": monitor,
                "worldName": "maoe-observe",
            },
        )
        ctx.on("page", lambda _: deny("POPUP"))
        for event, reason in (
            ("popup", "POPUP"),
            ("dialog", "DIALOG"),
            ("download", "DOWNLOAD"),
            ("filechooser", "FILE_CHOOSER"),
            ("frameattached", "FRAME"),
            ("worker", "WORKER"),
        ):
            page.on(event, lambda _, code=reason: deny(code))
        page.on("pageerror", error)
        page.on("console", console_event)
        page.on("request", lambda req: pending.add(req))
        page.on("requestfinished", finished)
        page.on("requestfailed", lambda req: denied_request(req, "REQUEST_FAILED"))
        page.set_default_timeout(2200)
        phase = "NAVIGATE"
        # Browser startup under concurrent local builds can consume >7.5s.
        # Borrow time only from the same observation deadline, never repeat input.
        await page.goto(start + ("#" + fragment if fragment else ""), timeout=15000)
        phase = "READY"
        status = await settle()
        if claim:
            await check_claim("READY", claim["ms"])
        if request.get("wait", {}).get("when") == "before":
            phase = "WAIT_BEFORE"
            await wait_at("before")
            status = await settle()
            require(timing["state"] != "TIMEOUT" or not request["steps"], "WAIT_TIMEOUT")
        phase = "FRAME_BEFORE"
        before = await picture()
        trace = request.get("traceSteps", False)
        intermediate = []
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
            # Set before dispatch: failure, timeout or a missing target does
            # not imply an in-flight input can safely be attempted again.
            started_input = True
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
            if claim and "metric" in claim:
                await check_claim("UP" if number == 1 else "REBOUND", claim["ms"])
                measured.append("up")
            elif claim and number == len(request["steps"]):
                await check_claim("EFFECT", claim["ms"])
            previous, status = status, await settle()
            metric = "taps" if tap else "clicks"
            require(status[metric] == previous[metric] + 1, "ACTION")
            if trace:
                require(status["ends"] == previous["ends"] + 1, "ACTION")
                if number < len(request["steps"]):
                    phase = "FRAME_STEP"
                    intermediate.append(await picture())
                    status = await settle()
                    require(status["taps"] == status["ends"] == number, "ACTION")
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
            if claim and "metric" in claim and number == 1:
                await check_claim("DOWN", claim["settleMs"])
                measured.append("down")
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
        if claim:
            await check_claim("CONFIRM", 0)
        after = await picture()
        if diagnose:
            observation["after"] = await sample()
            if literal is not None:
                observation["fragment"] = await fragment_result(page, literal)
        if stats is not None:
            phase = "STATS"
            stats["after"] = await read_stats()
        else:
            await settle()
        evidence = {}
        if claim:
            await check_claim("CONFIRM", 0)
            if "metric" in claim:
                require(measured == claim["trend"], "CLAIM_EVIDENCE")
                evidence["claim"] = {"ready": True, "trend": measured}
            else:
                evidence["claim"] = {"ready": True, "absentBefore": True, "visibleAfter": True}
        frames = (before, *intermediate, after)
        if diagnose:
            observation["loadHints"] = load_report()
            if sites is not None:
                observation["loadSites"] = sites.report(observation["limited"])
        if trace:
            require(len(frames) == len(request["steps"]) + 1, "ACTION")
            evidence["beforeSha256"] = hashlib.sha256(before).hexdigest()
            evidence["trace"] = [
                {
                    "step": i,
                    "trusted": True,
                    "changed": frame != frames[i - 1],
                    "sha256": hashlib.sha256(frame).hexdigest(),
                }
                for i, frame in enumerate(frames[1:], 1)
            ]
        return frames, {
            **evidence,
            **({"diagnostic": observation} if diagnose else {}),
            **({"wait": timing} if timing else {}),
            **({"stats": stats} if stats is not None else {}),
            **({"stepTimings": step_timings} if timed_steps else {}),
        }
    except Exception as exc:
        timed = isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError"
        code = str(exc) if isinstance(exc, RefusedError) else problem
        if code == "POLICY" or problem == "POLICY":
            raise await policy_error() from None
        # settle() can stop on the first script error before it reads either
        # guard. Recheck this same page, never reload it to fill an unknown.
        if code in ("SCRIPT", "CLAIM_READY"):
            try:
                await asyncio.wait_for(guard_status(), timeout=1)
            except Exception as guard_error:
                if problem == "POLICY" or (
                    isinstance(guard_error, RefusedError) and str(guard_error) == "POLICY"
                ):
                    raise await policy_error() from None
                raise ObservationError("GUARD_UNPROVEN", started_input) from None
            if problem == "POLICY":
                raise await policy_error() from None
            if problem == "SCRIPT":
                code = "SCRIPT"
        if code == "SCRIPT" and first_script is not None:
            # No new interaction or screenshots on refusal. A failing page
            # may already be gone; in that case leave all probe data unknown.
            mask = None
            try:
                expression = "window.__maoeDenied === false ? window.__maoeSelectorMask : -1"
                if policy_enabled:
                    expression = "[" + expression + ",window.__maoeDenyKind]"
                mask = await asyncio.wait_for(page.evaluate(expression), timeout=0.5)
                if policy_enabled:
                    mask, kind = mask
                    if mask == -1:
                        denied_guard(kind)
            except Exception:
                pass
            if problem == "POLICY" or mask == -1:
                raise await policy_error() from None
            # Preserve bounded clues collected *in this same run*. A failure
            # may destroy the execution context. Never reload to populate it.
            failure = {"faults": list(faults), "appHints": sorted(hints)}
            try:
                failure = await asyncio.wait_for(sample(), timeout=0.7)
                bits = await asyncio.wait_for(
                    page.evaluate("window.__maoeProgramMask"), timeout=0.4
                )
                if type(bits) is int and 0 <= bits < 64:
                    failure["program"] = {
                        key: ("UNKNOWN", "OK", "FAILED", "MIXED")[bits >> (i * 2) & 3]
                        for i, key in enumerate(("compile", "link", "validate"))
                    }
                failure["driver"] = driver_groups(
                    await asyncio.wait_for(page.evaluate("window.__maoeDriverMask"), timeout=0.4)
                )
                if request.get("materialProbe"):
                    failure["material"] = material_groups(
                        await asyncio.wait_for(page.evaluate("window.__maoeMaterial"), timeout=0.5)
                    )
            except Exception:
                pass
            if first_console:
                failure["consoleGroup"] = first_console
                if first_console == "CSP":
                    failure["cspGroup"] = first_csp
            if problem == "POLICY":
                raise await policy_error() from None
            diagnostic = {
                "firstScript": first_script,
                "selector": selector_hint(mask),
                "failure": failure,
                "loadHints": load_report(),
                "limited": observation.get("limited", True),
            }
            if sites is not None:
                diagnostic["loadSites"] = sites.report(observation.get("limited", True))
            if literal is not None:
                diagnostic["fragment"] = await fragment_result(page, literal)
            if problem == "POLICY":
                raise await policy_error() from None
            raise ObservationError("SCRIPT", started_input, diagnostic) from None
        code = code or phase + ("_TIMEOUT" if timed else "_FAILED")
        raise ObservationError(code, started_input) from None
    finally:
        pending_error = sys.exc_info()[1]
        await shutdown(ctx, "CONTEXT_CLOSE")
        # Late denials suppress frames and recovery in every mode. Never reset
        # the input boundary or replace an existing (more precise) refusal.
        if problem == "POLICY" and (
            pending_error is None
            or (isinstance(pending_error, ObservationError) and str(pending_error) != "POLICY")
        ):
            info = {"policy": dict(first_policy)} if policy_enabled and first_policy else None
            raise ObservationError("POLICY", started_input, info) from None


async def run(files, request):
    from playwright.async_api import async_playwright

    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    # Keep the context close and browser close inside the original 65 s
    # process deadline. A slow browser can borrow unused observation time.
    deadline = loop.time() + 52
    budget = 35 + (8 if "statsKey" in request else 0) + (6 if request.get("extendedTouch") else 0)
    if "claim" in request:
        budget = 52  # bounded by the same process, launch and cleanup deadlines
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
                    *(["--disable-webgl2"] if request.get("graphics") == "webgl1" else []),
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
    if args == ["--validate-plan"]:
        plan(sys.stdin.buffer.read(8193))
        return {"ok": True}
    path = args[0]
    with private(path) as root:
        files, summary = snapshot(root)
        if len(args) == 1:
            return {"ok": True, **summary}
        request = plan(sys.stdin.buffer.read(8193))
        require(summary["dist"] == request["dist"], "STALE")
        if "fragmentProbe" in request:
            fragment_template(files, request["fragmentProbe"])
        require(request["entry"].partition("#")[0] in files, "ENTRY")
        output = args[1]
        require(os.path.commonpath([path, output]) not in (path, output), "OUTPUT")
        with private(output, outside=root) as target:
            require(not os.listdir(target), "OUTPUT")
            rejected = None
            with tempfile.TemporaryDirectory(prefix="maoe-phone-", dir="/private/tmp") as home:
                os.environ.clear()
                os.environ.update(HOME=home, TMPDIR=home, PATH="/usr/bin:/bin")
                os.chdir(home)
                try:
                    frames, evidence = asyncio.run(run(files, request))
                except ObservationError as exc:
                    rejected = exc.receipt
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
            receipt = rejected if rejected is not None else evidence
            diagnostic = receipt.get("diagnostic")
            if diagnostic and "loadHints" in diagnostic and "policy" not in diagnostic:
                diagnostic["review"] = review_windows(diagnostic)
            if "graphics" in request:
                receipt.update(graphics="webgl1", observationOnly=True)
            if rejected is not None:
                return rejected
            screenshots = write_images(output, target, frames, root)
            return {
                "ok": True,
                **summary,
                "loaded": True,
                "stable": True,
                "actions": len(request["steps"]),
                "changed": frames[0] != frames[-1],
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
