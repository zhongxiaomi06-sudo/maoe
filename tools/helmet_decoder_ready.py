"""Initialize only the pinned upstream UMD. No project, asset, path or model input."""

import asyncio
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engineering_ui as ui  # noqa: E402
import helmet_browser as desktop  # noqa: E402

# meshoptimizer 0.20.0. Archive and two component pins are independent.
ARCHIVE_SHA512 = ("a25709d6af985678eba1126908bd438f9699c6bd8932bda146eb4c53086e1d9b"
                  "e900bed221980e4fa78c9451784db046491f3db5ac04fe0a81efd27f2eb5bf37")
SCRIPT_SHA256 = "a8646ad374c0dd63ba5bdced22044e58b612b2b79fcc3c77158e87a9693c44c1"
LICENSE_SHA256 = "af0399f6fe106205872fd58c25f5a33fdefd34754b6d96d3f6b4307eb17d05ed"
MAX_ARCHIVE = 1048576
SCRIPT_SIZE = 25487
LICENSE_SIZE = 1079
_SCRIPT = "package/meshopt_decoder.js"
_LICENSE = "package/LICENSE.md"
_PAGE = "https://decoder.invalid/start.html"
_URL = "https://decoder.invalid/decoder.js"
_READY_MS = 10000


class Refusal(ValueError):
    """Only fixed engine codes are allowed in a receipt."""


def require(ok, code):
    if not ok:
        raise Refusal(code)


def check_script(data):
    require(type(data) is bytes and len(data) == SCRIPT_SIZE and
            hashlib.sha256(data).hexdigest() == SCRIPT_SHA256, "SCRIPT")


def unpack(blob):
    require(type(blob) is bytes and 0 < len(blob) <= MAX_ARCHIVE, "LIMIT")
    require(hashlib.sha512(blob).hexdigest() == ARCHIVE_SHA512, "ARCHIVE")
    members = set()
    selected = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
            for member in archive:
                name = member.name
                total += member.size
                require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and
                        member.sparse is None and not member.linkname and
                        name.isascii() and name.startswith("package/") and
                        "\\" not in name and ":" not in name and
                        not set(name.split("/")) & {"", ".", ".."} and
                        all(c.isprintable() for c in name) and
                        len(members) < 20 and name not in members and
                        0 <= member.size and total <= 8 * MAX_ARCHIVE, "MEMBER")
                members.add(name)
                if name in (_SCRIPT, _LICENSE):
                    with archive.extractfile(member) as src:
                        selected[name] = src.read()
    except (tarfile.TarError, OSError, EOFError, OverflowError):
        raise Refusal("ARCHIVE") from None
    require(len(members) == 20 and selected.keys() == {_SCRIPT, _LICENSE}, "MEMBERS")
    check_script(selected[_SCRIPT])
    notice = selected[_LICENSE]
    require(len(notice) == LICENSE_SIZE and hashlib.sha256(notice).hexdigest() == LICENSE_SHA256,
            "LICENSE")
    return selected[_SCRIPT]


# This page never sees a project script. Keep the native receiver and the original
# promise. Counting a call alone would also count a failed instantiation.
_PROBE = r"""(() => {
  const a = WebAssembly, test = a.validate, instantiate = a.instantiate;
  const snapshot = {validations:0, feature:null, starts:0, instances:0, wasmBytes:0};
  let bad = false;
  for (const type of ["error", "unhandledrejection", "securitypolicyviolation"])
    addEventListener(type, () => {bad = true}, true);
  function pin(obj, key, value) {
    Object.defineProperty(obj, key, {value, writable:false, configurable:false});
  }
  const refuse = () => {bad = true; throw new Error("DENIED")};
  pin(URL, "createObjectURL", refuse);
  pin(window, "fetch", refuse);
  pin(window, "XMLHttpRequest", refuse);
  pin(a, "validate", function(...args) {
    snapshot.validations++;
    const result = Reflect.apply(test, this, args);
    snapshot.feature = result;
    return result;
  });
  pin(a, "instantiate", function(...args) {
    const input = args[0];
    if (++snapshot.starts !== 1 ||
        !(input instanceof ArrayBuffer || ArrayBuffer.isView(input))) refuse();
    snapshot.wasmBytes = input.byteLength;
    const result = Reflect.apply(instantiate, this, args);
    result.then(x => {
      if (x.module instanceof a.Module && x.instance instanceof a.Instance) snapshot.instances++;
      else bad = true;
    }, () => {bad = true});
    return result;
  });
  pin(window, "__upstream", async (milliseconds) => {
    const d = window.MeshoptDecoder;
    if (!d || d.supported !== true || !(d.ready instanceof Promise) ||
        typeof d.decodeGltfBuffer !== "function") return "EXPORT";
    const ready = d.ready;
    // Settle the page-side evaluation before closing a hung decoder context.
    let timer;
    const limit = new Promise(resolve => {timer = setTimeout(() => resolve(false), milliseconds)});
    try {
      if (!await Promise.race([ready.then(() => true), limit])) return "TIMEOUT";
    } catch { return "READY" }
    finally { clearTimeout(timer) }
    await new Promise(resolve => setTimeout(resolve, 100));
    if (window.__maoeDenied !== false || bad || window.MeshoptDecoder !== d ||
        d.ready !== ready || d.supported !== true) return "POLICY";
    return {...snapshot};
  });
})()"""


def resources():
    integrity = "sha256-" + base64.b64encode(bytes.fromhex(SCRIPT_SHA256)).decode("ascii")
    html = ('<!doctype html><meta charset="utf-8"><title>Decoder</title>'
            f'<script integrity="{integrity}" src="/decoder.js"></script>')
    headers = ui.headers(html)
    headers["Content-Security-Policy"] = (
        "default-src 'none'; sandbox allow-scripts allow-same-origin; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
        "frame-src 'none'; worker-src 'none'; connect-src 'none'; object-src 'none'; "
        f"script-src '{integrity}' 'wasm-unsafe-eval'; script-src-attr 'none'"
    )
    return html, headers


async def _drive(browser, script):
    check_script(script)
    html, headers = resources()
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False)
    seen, finished = [], []
    denied = False

    def deny(*_):
        nonlocal denied
        denied = True

    async def socket(ws):
        deny()
        await ws.close()

    async def dialog(box):
        deny()
        await box.dismiss()

    async def route(request_route):
        req = request_route.request
        inputs = ((_PAGE, "document", "text/html", html),
                  (_URL, "script", "text/javascript", script))
        if len(seen) < len(inputs):
            address, kind, mime, body = inputs[len(seen)]
            if (req.method == "GET" and req.url == address and req.resource_type == kind and
                    req.frame == page.main_frame and req.redirected_from is None and
                    req.is_navigation_request() == (kind == "document")):
                seen.append(address)
                await request_route.fulfill(content_type=mime, body=body, headers=headers)
                return
        deny()
        await request_route.abort()

    try:
        await ctx.add_init_script(script=ui.GUARD + ";\n" + _PROBE)
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        ctx.on("requestfailed", deny)
        ctx.on("requestfinished", lambda request: finished.append(request.url))
        ctx.on("serviceworker", deny)
        page = await ctx.new_page()
        ctx.on("page", deny)
        page.on("dialog", dialog)
        for key in ("worker", "frameattached", "pageerror", "popup", "download", "crash"):
            page.on(key, deny)
        page.on("console", lambda m: deny() if m.type == "error" else None)
        await page.goto(_PAGE, wait_until="load", timeout=10000)
        sample = await page.evaluate("ms => window.__upstream(ms)", _READY_MS)
        require(page.url == _PAGE and len(page.frames) == 1 and not page.workers and
                len(ctx.pages) == 1 and not ctx.service_workers, "POLICY")
    finally:
        await asyncio.wait_for(ctx.close(), 10)
    require(not denied and seen == [_PAGE, _URL] and sorted(finished) == sorted(seen), "POLICY")
    return sample


def receipt(sample):
    if type(sample) is str and sample in ("EXPORT", "READY", "POLICY", "TIMEOUT"):
        raise Refusal(sample)
    require(type(sample) is dict and sample.keys() ==
            {"validations", "feature", "starts", "instances", "wasmBytes"}, "SAMPLE")
    require(all(type(sample[k]) is int and sample[k] == 1
                for k in ("validations", "starts", "instances")) and
            type(sample["feature"]) is bool and type(sample["wasmBytes"]) is int and
            8 <= sample["wasmBytes"] <= MAX_ARCHIVE, "WASM")
    values = ["upstream-ready-v1", ARCHIVE_SHA512, SCRIPT_SHA256, LICENSE_SHA256,
              SCRIPT_SIZE, LICENSE_SIZE, sample["feature"], sample["wasmBytes"]]
    digest = hashlib.sha256(json.dumps(values, separators=(",", ":")).encode("ascii")).hexdigest()
    return dict(sample, status="observed", upstreamOnly=True, ready=True, supported=True,
                requests=2, workers=0, closed=True, decoded=False, candidateExecuted=False,
                accepted=False, binding=digest)


async def _run(script):
    check_script(script)
    loop = asyncio.get_running_loop()
    failed = False

    def failure(*_):
        nonlocal failed
        failed = True

    loop.set_exception_handler(failure)
    async with desktop._browser(raster_2d=True) as browser:
        sample = await asyncio.wait_for(_drive(browser, script), timeout=25)
    require(not failed, "DRIVER")
    return receipt(sample)


def main():
    try:
        require(len(sys.argv) == 1, "INPUT")
        script = unpack(sys.stdin.buffer.read(MAX_ARCHIVE + 1))
        result = asyncio.run(asyncio.wait_for(_run(script), timeout=110))
    except Refusal as exc:
        result = dict(status="blocked", code=exc.args[0])
    except TimeoutError:
        result = dict(status="blocked", code="TIMEOUT")
    except Exception:
        result = dict(status="blocked", code="BROWSER")
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "observed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
