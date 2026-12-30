"""Drive four real desktop releases inside the existing offline room viewer."""

import asyncio
import re

import helmet_room_view as view

check = view.check
_CODES = frozenset(("PLAN", "POINTER", "TARGET", "PICK", "ACTOR", "DRAW", "GLOW",
                    "RESTORE", "MOVE", "ARRIVAL", "INPUT", "DRIVER"))


def validate_plan(ids, points):
    check(type(ids) is list and len(ids) == 3 and all(
        type(k) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", k)
        and k not in _RESERVED and not k.startswith("__") for k in ids)
        and len(set(ids)) == 3, "ROOM_IDS")
    check(type(points) is list and len(points) == len(view.VIEWS), "ROOM_POINTS")
    for group, size in zip(points, view.VIEWS, strict=True):
        check(type(group) is list and len(group) == 4 and all(
            type(p) is list and len(p) == 2 and all(
                type(q) is int and 0 < q < side for q, side in zip(p, size, strict=True))
            for p in group) and len(set(map(tuple, group))) == 4, "ROOM_POINTS")


_RESERVED = frozenset(("prototype", "constructor", "toString", "valueOf", "hasOwnProperty",
                         "isPrototypeOf", "propertyIsEnumerable", "toLocaleString"))


def program(body):
    # The original module and its display-only entry remain reproducible.
    driver = view._script("helmet-room-controls.js")
    original = view._entry(view._script("helmet-room-platform.js"))
    check(body == original, "ROOM_PROGRAM")
    pieces = [
        (b"const roots=new WeakMap()", b"\n  let spheres=new Set(),viewCamera=null"),
        (b"if(delta>=1){", b"\n            if(object.geometry instanceof THREE.SphereGeometry"
         b"&&object.material instanceof THREE.MeshStandardMaterial)frame.spheres.add(object)"),
        (b"frame={scene,camera,drawn:0,triangles:0}", b"\n        frame.spheres=new Set()"),
        (b"counts.renders++", b"\n          spheres=frame.spheres;viewCamera=frame.camera"),
        (b"return {scope,sample,", b"current:()=>[counts.renders,spheres,viewCamera],"),
        (b"let observed", b",mouse"),
        (b"      observed,", b"\n      controls(plan){if(mouse)throw Error();return mouse=(" +
         driver + b")(plan,canvas,result,slots,observer,THREE)},"),
        (b"async finish(){\n        try{", b"\n          mouse?.stop()"),
    ]
    for anchor, extra in pieces:
        check(body.count(anchor) == 1, "ROOM_PROGRAM")
        body = body.replace(anchor, anchor+extra)
    restore = body
    for anchor, extra in reversed(pieces):
        check(restore.count(anchor+extra) == 1, "ROOM_PROGRAM")
        restore = restore.replace(anchor+extra, anchor)
    check(restore == original, "ROOM_PROGRAM")
    return body


def _ok(value):
    if value is True:
        return
    code = value if type(value) is str and value in _CODES else "DRIVER"
    raise ValueError("ROOM_CONTROL_"+code)


async def _exercise(page, handle, size, first, ids, group):
    control = await handle.evaluate_handle("(s,p)=>s.controls(p)", dict(ids=ids, points=group))
    pictures = [first]
    try:
        for slot in (1, 2, 3, 0):
            _ok(await control.evaluate("(s,i)=>s.arm(i)", slot))
            await page.mouse.click(*group[slot], button="left", click_count=1)
            _ok(await control.evaluate("s=>s.drawn()"))
            picture = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
            view.frame(picture, size)
            pictures.append(picture)
            _ok(await control.evaluate("s=>s.restore()"))
        stats = await control.evaluate("s=>s.summary()")
        check(type(stats) is dict and stats == dict(
            trusted=4, picks=4, highlights=3, restores=3,
            moves=1, arrivals=1, intermediate=1) and
            all(type(v) is int for v in stats.values()), "ROOM_CONTROL_INPUT")
        return stats, tuple(pictures)
    finally:
        await control.evaluate("s=>s.stop()")
        await control.dispose()


async def run(entries, paths, program, ids, points, *, exercise=_exercise):
    validate_plan(ids, points)
    out = []
    async with view.render.desktop._browser() as browser:
        for size, group in zip(view.VIEWS, points, strict=True):
            async def interact(page, handle, first):
                return await exercise(page, handle, size, first, ids, group)

            try:
                sample, (stats, pictures) = await asyncio.wait_for(view._view(
                    browser, entries, paths, program, size, interact=interact), 180)
                out.append((dict(draw=sample, input=stats), pictures))
            except Exception as exc:
                code = view.h.reason(exc)
                if isinstance(exc, TimeoutError):
                    code = "ROOM_CONTROL_TIMEOUT"
                out.append((code if code.startswith("ROOM_") else "ROOM_BROWSER", None))
    return out
