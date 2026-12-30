"""Add the pinned garden hedge to the existing offline seven-frame route."""

import helmet_room_passage as passage

view, check = passage.view, passage.check


def program(body):
    observer = view._script("helmet-room-hedge.js")
    patches = [
        (b"const roots=new WeakMap()", b"\n  const hedge=(" + observer + b")(THREE)"),
        (b"function success(value){", b"\n          if(kind==='texture')hedge.loaded(index,value)"),
        (b"if(!outer&&this.getRenderTarget()===null)preparePanel(scene)",
         b"\n          if(!outer&&this.getRenderTarget()===null)hedge.prepare(scene)"),
        (b"if(delta>=1){", b"\n            if(hedge.matches(object,args[3]))frame.hedge=true"),
        (b"counts.renders++", b"\n          hedge.finish(frame.hedge===true)"),
        (b"return {scope,sample,", b"hedge:()=>hedge.result(),"),
        (b"      observed,", b"\n      hedge:()=>observer.hedge(),"),
    ]
    original = body
    for anchor, addition in patches:
        check(body.count(anchor) == 1, "ROOM_HEDGE_ENTRY")
        body = body.replace(anchor, anchor + addition)
    restore = body
    for anchor, addition in reversed(patches):
        check(restore.count(anchor + addition) == 1, "ROOM_HEDGE_ENTRY")
        restore = restore.replace(anchor + addition, anchor)
    check(original == restore, "ROOM_HEDGE_ENTRY")
    return body


async def _exercise(page, handle, size, first, ids, group):
    counts, pictures = await passage._exercise(page, handle, size, first, ids, group)
    result = await handle.evaluate("s=>s.hedge()")
    check(type(result) is dict and result == {"hedge": 1, "hedgeDrawn": 1} and
          all(type(v) is int for v in result.values()) and counts.keys().isdisjoint(result),
          "ROOM_HEDGE_DRAW")
    return dict(counts, **result), pictures


async def run(entries, paths, body, ids, points):
    return await passage.actions.mouse.run(entries, paths, body, ids, points, exercise=_exercise)
