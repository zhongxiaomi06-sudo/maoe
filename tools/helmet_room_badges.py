"""Render three local emblems during the verified original mouse route."""

import helmet_room_mouse as mouse

view, check = mouse.view, mouse.check


def program(body):
    original = mouse.program(view._entry(view._script("helmet-room-platform.js")))
    check(original == body, "ROOM_BADGE_ENTRY")
    art = view._script("helmet-room-paint.js")
    decorate = view._script("helmet-room-enamel.js")
    patches = [
        (b"let observed,mouse", b",enamel"),
        (b"      observed,", b"\n      async decorate(ids){if(enamel)throw Error();"
         b"enamel=(" + decorate + b")(THREE,observer,ids,(" + art + b"));return enamel.start()},"
         b"\n      decorated:()=>enamel.intact(),"),
        (b"mouse?.stop()", b"\n          enamel?.release()"),
    ]
    for key, fragment in patches:
        check(body.count(key) == 1, "ROOM_BADGE_ENTRY")
        body = body.replace(key, key+fragment)
    restore = body
    for key, fragment in reversed(patches):
        check(restore.count(key+fragment) == 1, "ROOM_BADGE_ENTRY")
        restore = restore.replace(key+fragment, key)
    check(restore == original, "ROOM_BADGE_ENTRY")
    return body


async def _painted(page, handle, size, first, ids, group):
    value = await handle.evaluate("(s,ids)=>s.decorate(ids)", ids)
    check(value is True, "ROOM_BADGE_ID" if value == "ID" else "ROOM_BADGE_PAINT")
    painted = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
    check(view.frame(painted, size) != view.frame(first, size), "ROOM_BADGE_FRAME")
    result = await mouse._exercise(page, handle, size, painted, ids, group)
    check(await handle.evaluate("s=>s.decorated()") is True, "ROOM_BADGE_PAINT")
    return result


async def run(entries, paths, program, ids, points):
    return await mouse.run(entries, paths, program, ids, points, exercise=_painted)
