"""Bind a bounded TSX handler to an existing observer without loading its page."""

from pathlib import Path
import json
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_badges as badges  # noqa: E402

view, check, mouse = badges.view, badges.check, badges.mouse
h = view.h
_LIMIT = 1_400_000
_PIPE = """
import {readFileSync} from 'node:fs'
import {linkUsage} from './tools/helmet-room-actions.mjs'
try {
  const arg=JSON.parse(readFileSync(0,'utf8'))
  process.stdout.write(JSON.stringify(linkUsage(arg)))
}catch(error){
  const msg=error?.message
  const code=/^ROOM_ACTION_[A-Z_]{1,28}$/.test(msg)?msg:'ROOM_ACTION_SYNTAX'
  process.stdout.write(JSON.stringify({code}))
  process.exitCode=2
}
"""


def project(scene, ids, usage):
    check(type(usage) is dict and set(usage) == {
        "page", "pageHash", "actionHash", "others", "scales", "rooms"
    } and all(type(v) is str and v for v in (scene, usage["page"])), "ROOM_ACTION_INPUT")
    h.require_hash(usage["pageHash"])
    h.require_hash(usage["actionHash"])
    check(h.sha(usage["page"].encode()) == usage["pageHash"], "ROOM_ACTION_HASH")
    raw = h.canonical(dict(scene=scene, ids=ids, **usage))
    check(0 < len(raw) <= _LIMIT, "ROOM_ACTION_LIMIT")
    runtime = h.lab.node(h.lab.ROOT)
    check(Path(runtime).is_absolute(), "ROOM_ACTION_RUNTIME")
    proc = subprocess.run([runtime, "--max-old-space-size=256", "--input-type=module", "-e", _PIPE],
                          cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
                          input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    check(0 < len(proc.stdout) <= 48000, "ROOM_ACTION_PIPE")
    obj = json.loads(proc.stdout, object_pairs_hook=h.unique)
    check(type(obj) is dict, "ROOM_ACTION_PIPE")
    if proc.returncode:
        code = obj.get("code")
        raise ValueError(code if type(code) is str and
                         re.fullmatch("ROOM_ACTION_[A-Z_]{1,28}", code) else "ROOM_ACTION_PIPE")
    check(set(obj) == {"text", "counts"} and type(obj["text"]) is str
          and 0 < len(obj["text"].encode()) <= 32000, "ROOM_ACTION_PIPE")
    script = obj["text"].encode()
    counts = obj["counts"]
    check(type(counts) is dict and 1 <= len(counts) <= 20 and all(
        re.fullmatch("[a-zA-Z]{1,24}", k) and type(n) is int and 0 <= n <= 512
        for k, n in counts.items()), "ROOM_ACTION_COUNTS")
    proof = h.sha(h.canonical(["room-action", 1, h.sha(raw), h.sha(script), counts]))
    return script, dict(status="static", usageProof=proof, counts=counts, executed=False,
                        accepted=False, submitted=False, modelCalls=0)


def script(scene, ids, usage, proof):
    h.require_hash(proof)
    body, result = project(scene, ids, usage)
    check(proof == result["usageProof"], "ROOM_ACTION_PROOF")
    return body


def program(body, handler):
    entry = view._entry(view._script("helmet-room-platform.js"))
    check(body == badges.program(mouse.program(entry)), "ROOM_ACTION_ENTRY")
    driver = view._script("helmet-room-use.js")
    patches = [
        (b"const roots=new WeakMap()", b"\n  let avatar=null"),
        (b"roots.set(value.scene,1<<index)", b"\n            if(index===0)avatar=value.scene"),
        (b"return {scope,sample,", b"actor:()=>avatar,"),
        (b"      observed,", b"\n      use(ids){if(mouse||!enamel||!enamel.intact())throw Error();"
         b"return mouse=(" + driver + b")(ids,canvas,result,slots,observer,THREE,("
         + handler + b"))},"),
    ]
    original = body
    for anchor, extra in patches:
        check(body.count(anchor) == 1, "ROOM_ACTION_ENTRY")
        body = body.replace(anchor, anchor+extra)
    restore = body
    for anchor, extra in reversed(patches):
        check(restore.count(anchor+extra) == 1, "ROOM_ACTION_ENTRY")
        restore = restore.replace(anchor+extra, anchor)
    check(restore == original, "ROOM_ACTION_ENTRY")
    return body


async def _exercise(page, handle, size, first, ids, group):
    async def capture():
        picture = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
        view.frame(picture, size)
        return picture

    check(await handle.evaluate("(s,ids)=>s.decorate(ids)", ids) is True, "ROOM_ACTION_PAINT")
    pictures = [await capture()]
    check(pictures[0] != first, "ROOM_ACTION_PAINT")
    driver = await handle.evaluate_handle("(s,ids)=>s.use(ids)", ids)
    try:
        for i in range(5):
            point = await driver.evaluate("s=>s.arm()")
            if type(point) is str and re.fullmatch("[A-Z_]{1,24}", point):
                raise ValueError("ROOM_USE_"+point+"_"+"ABCDE"[i])
            check(type(point) is list and len(point) == 2 and all(
                type(x) is int and 0 < x < side for x, side in zip(point, size, strict=True)),
                "ROOM_USE_POINT")
            await page.mouse.click(*point, button="left", click_count=1)
            status = await driver.evaluate("s=>s.settled()")
            if status is not True:
                code = status if type(status) is str and re.fullmatch("[A-Z_]{1,24}", status) else "STEP"
                raise ValueError("ROOM_USE_"+code+"_"+"ABCDE"[i])
            pictures.append(await capture())
        return await driver.evaluate("s=>s.summary()"), tuple(pictures)
    finally:
        await driver.evaluate("s=>s.stop()")
        await driver.dispose()


async def run(entries, paths, body, ids, points):
    return await mouse.run(entries, paths, body, ids, points, exercise=_exercise)


if __name__ == "__main__":
    try:
        check(len(sys.argv) == 1, "ROOM_ACTION_INPUT")
        data = sys.stdin.buffer.read(_LIMIT+1)
        check(len(data) <= _LIMIT, "ROOM_ACTION_LIMIT")
        req = json.loads(data.decode(), object_pairs_hook=h.unique)
        check(type(req) is dict and set(req) == {"scene", "ids", "usage"}, "ROOM_ACTION_INPUT")
        print(h.canonical(project(**req)[1]).decode())
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), executed=False, accepted=False)))
        sys.exit(2)
