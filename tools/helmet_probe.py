"""Dedicated offline browser for one pinned worker. No project page, model, ZIP or network."""
import asyncio
import hashlib

import helmet_browser as desktop
import helmet_mesh as mesh
import helmet_samples as samples


def _protocol(plan):
    if type(plan) is dict and "levels" in plan:
        import helmet_jump
        return helmet_jump
    return samples if type(plan) is dict and "maxExclusive" in plan else mesh

_ORIGIN = "https://compute.invalid/"
_PAGE = _ORIGIN + "check.html"
_WORKER = _ORIGIN + "compute.js"
_DENY = ("default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
         "connect-src 'none'; script-src 'none'; object-src 'none'; worker-src ")
_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer"}
# The trusted host sends data, never snippets. No project-controlled value is
# evaluated or returned other than validated lengths. A received buffer does
# not prove that its sender lost ownership.
_DRIVER = r"""p => new Promise(resolve => {
  const w = new Worker('/compute.js');
  let finished=false, replies=0, sent=0, chunk;
  const samples=[];
  function finish(r) {
    if(finished) return;
    finished=true;
    w.terminate();
    resolve(r);
  }
  const fail=code=>finish({code});
  w.onerror=e=>{ e.preventDefault(); fail("WORKER_ERROR"); };
  w.onmessageerror=()=>fail("WORKER_CLONE");
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const plain=o=>o!==null && typeof o==="object" && Object.getPrototypeOf(o)===Object.prototype;
  const send=()=>w.postMessage(p.messages[sent++]);
  w.onmessage=({data:o})=>{
    try {
      if (replies>=3) return fail("EXTRA_REPLY");
      const q=p.messages[replies*2];
      if (!plain(o) || Object.keys(o).length!==4 ||
          ![p.kind,p.request,p.version,p.payload].every(k=>own(o,k)) ||
          o[p.kind]!==p.response || o[p.request]!==q[p.request] || o[p.version]!==q[p.version])
        return fail("CORRELATION");
      const data=o[p.payload];
      if (!replies) {
        if (data!==null) return fail("EMPTY_CONTROL");
      } else {
        const keys=[...p.vectors,p.indices];
        if(!plain(data) || !keys.every(k=>own(data,k)) ||
           !Object.keys(data).every(k=>keys.includes(k) ||
              (k===p.request && Number.isFinite(data[k]))))
          return fail("PAYLOAD");
        if(!keys.includes(p.request)){
          const marker=own(data,p.request)?data[p.request]:null;
          if(replies===1) chunk=marker;
          if(replies===2 && chunk!==marker) return fail("CORRELATION");
        }
        const arrays=keys.map(k=>data[k]);
        if (!arrays.every((a,i)=>a instanceof (i===3?Uint32Array:Float32Array) &&
            a.buffer instanceof ArrayBuffer && !a.buffer.resizable && a.byteOffset===0 &&
            a.byteLength===a.buffer.byteLength && a.length>0) ||
            new Set(arrays.map(a=>a.buffer)).size!==4) return fail("BUFFER");
        const n=arrays[0].length/3, m=arrays[3].length;
        if (!Number.isInteger(n) || n>500000 || m>3000000 || m%6!==0 ||
            !arrays.slice(0,3).every(a=>a.length===3*n && a.every(Number.isFinite)) ||
            !arrays[3].every(i=>i<n)) return fail("GEOMETRY");
        samples.push({vertices:n,indices:m});
      }
      replies++;
      if (replies<3) {send();send();}
      else setTimeout(()=>finish({sent,replies,samples}),250);
    } catch {fail("WORKER_PROTOCOL");}
  };
  setTimeout(()=>fail("WORKER_TIMEOUT"),20000);
  send();
})"""
CODES = frozenset({"WORKER_ERROR", "WORKER_CLONE", "EXTRA_REPLY", "CORRELATION",
                   "EMPTY_CONTROL", "PAYLOAD", "BUFFER", "GEOMETRY", "WORKER_PROTOCOL",
                   "WORKER_TIMEOUT", "WORKER_POLICY", "MESH_RESULT", "BROWSER", "CLOSE_TIMEOUT"})


def codes(plan):
    if type(plan) is dict and "levels" in plan:
        import helmet_jump

        return helmet_jump.CODES | {
            "WORKER_ERROR", "WORKER_TIMEOUT", "WORKER_POLICY", "BROWSER",
            "CLOSE_TIMEOUT", "JUMP_RESULT",
        }
    return CODES


async def _physics(page, plan, *, contact=None):
    """Run fixed engine instrumentation in the worker and reject unsolicited messages."""
    import helmet_jump

    helmet_jump.validate(plan)
    async with page.expect_worker(timeout=10000) as pending:
        await page.evaluate("""() => {
          const w = new Worker('/compute.js');
          let bad = false;
          w.onmessage = w.onmessageerror = w.onerror = () => {bad = true};
          window.endProbe = () => {w.terminate(); return bad};
        }""")
    worker = await pending.value
    if worker.url != _WORKER:
        raise ValueError("WORKER_POLICY")
    # Only the engine runner is code. Field names are passed as data and
    # messages emitted by the compiled script can never substitute a result.
    driver = """plan => {
        try { return (""" + helmet_jump.runner(plan, expected=contact) + """)(plan) }
        catch (error) {
          const code = error?.message;
          return {code:typeof code==='string' && /^JUMP_[A-Z_]{2,24}$/.test(code)
            ? code : 'WORKER_ERROR'}
        }
    }"""
    try:
        answer = await asyncio.wait_for(worker.evaluate(driver, plan),
                                        timeout=60 if "courseLevel" in plan else 20)
    except TimeoutError:
        raise ValueError("WORKER_TIMEOUT") from None
    finally:
        refused = await page.evaluate("() => window.endProbe()")
    if refused:
        raise ValueError("WORKER_POLICY")
    if type(answer) is dict and "code" in answer:
        code = answer["code"]
        if type(code) is not str or not code.startswith("JUMP_") or code not in codes(plan):
            raise ValueError("WORKER_ERROR")
    return answer


async def _drive(browser, script, plan, *, contact=None):
    ctx = await browser.new_context(
        offline=True, service_workers="block", accept_downloads=False, permissions=[]
    )
    requests = []
    workers = []
    refused = False

    def deny(*args):
        nonlocal refused
        refused = True

    async def socket(ws):
        deny()
        await ws.close()

    async def route(r):
        q = r.request
        if q.method == "GET" and not q.redirected_from and not refused:
            if not requests and q.url == _PAGE and q.resource_type == "document":
                requests.append("PAGE")
                return await r.fulfill(
                    content_type="text/html", body="<!doctype html><title>Probe</title>",
                    headers={**_HEADERS, "Content-Security-Policy": _DENY + _WORKER},
                )
            if requests == ["PAGE"] and q.url == _WORKER and q.resource_type in ("script", "other"):
                requests.append("WORKER")
                return await r.fulfill(
                    content_type="text/javascript", body=script,
                    headers={**_HEADERS, "Content-Security-Policy": _DENY + "'none'"},
                )
        deny()
        await r.abort()

    try:
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        ctx.on("serviceworker", deny)
        page = await ctx.new_page()
        ctx.on("page", deny)
        page.on("worker", lambda w: workers.append(w.url))
        for name in ("websocket", "download", "pageerror", "crash", "frameattached", "popup"):
            page.on(name, deny)
        page.on("console", lambda m: deny() if m.type == "error" else None)
        await page.goto(_PAGE, wait_until="load", timeout=10000)
        if "levels" in plan:
            answer = await _physics(page, plan, contact=contact)
        else:
            driver = samples._DRIVER if _protocol(plan) is samples else _DRIVER
            answer = await page.evaluate(driver, plan)
    finally:
        await asyncio.wait_for(ctx.close(), timeout=8)
    if refused or requests != ["PAGE", "WORKER"] or workers != [_WORKER]:
        raise ValueError("WORKER_POLICY")
    if type(answer) is dict and answer.get("code") in codes(plan):
        raise ValueError(answer["code"])
    _protocol(plan).validate_result(plan, answer)
    return answer


async def _run(script, plan, *, contact=None):
    failed = False

    def failed_driver(loop, context):
        nonlocal failed
        failed = True

    asyncio.get_running_loop().set_exception_handler(failed_driver)
    async with desktop._browser() as browser:
        deadline = 90 if "courseLevel" in plan and "levels" in plan else 50
        result = await asyncio.wait_for(_drive(browser, script, plan, contact=contact),
                                        timeout=deadline)
    if failed:
        raise ValueError("BROWSER")
    return result


def observe(script, expected, plan, *, contact=None):
    _protocol(plan).validate(plan)
    bound = {"courseLevel", "springLevel", "landingLevel", "restLevel"}
    if bound.intersection(plan) or contact is not None:
        if "levels" not in plan:
            raise ValueError("WORKER_POLICY")
        import helmet_jump
        helmet_jump.runner(plan, expected=contact)
    if type(script) is not bytes or not 0 < len(script) <= 8_000_000 or (
        hashlib.sha256(script).hexdigest() != expected
    ):
        raise ValueError("WORKER_HASH")
    try:
        return asyncio.run(_run(script, plan, contact=contact))
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) else None
        raise ValueError(code if code in codes(plan) else "BROWSER") from None
