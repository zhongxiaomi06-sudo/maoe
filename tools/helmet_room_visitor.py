"""Bind one drawn GLTF surface to the original picker for one synchronous call."""

import helmet_room_meet as meet

view, check = meet.view, meet.check


def program(body):
    base = meet.program(body)
    visitor = view._script("helmet-room-visitor.js")
    original = b"original(1,left+width*(1-v),top+height*u,{left,top,width,height})"
    call = b"observer.visitor.pick(person,u,v,observer.current()[2],()=>" + original + b")"
    edits = [
        (b"const roots=new WeakMap()", b"\n  const visitor=(" + visitor + b")(THREE)"),
        (b"if(index===0)avatar=value.scene", b"\n            if(index===1)visitor.remember(value.scene)"),
        (b"frame.spheres=new Set()", b"\n        frame.currentMeshes=new Set()"),
        (b"if(delta>=1){", b"\n            if(object?.isMesh)frame.currentMeshes.add(object)"),
        (b"counts.renders++", b"\n          visitor.frame(frame.currentMeshes,frame.camera)"),
        (b"return {scope,sample,", b"visitor,"),
        (b"  const base=scale()", b"\n  observer.visitor.learn(ids.map(locate),ids,items[4])"),
        (b"      observed,", b"\n      visitor:()=>observer.visitor.result(),"),
    ]
    check(base.count(original) == 1, "ROOM_VISITOR_ENTRY")
    updated = base.replace(original, call)
    for key, extra in edits:
        check(updated.count(key) == 1, "ROOM_VISITOR_ENTRY")
        updated = updated.replace(key, key + extra)
    restore = updated
    for key, extra in reversed(edits):
        check(restore.count(key + extra) == 1, "ROOM_VISITOR_ENTRY")
        restore = restore.replace(key + extra, key)
    check(restore.count(call) == 1 and restore.replace(call, original) == base, "ROOM_VISITOR_ENTRY")
    return updated


async def _exercise(page, handle, size, first, ids, group):
    counts, pictures = await meet._exercise(page, handle, size, first, ids, group)
    bound = await handle.evaluate("s=>s.visitor()")
    check(type(bound) is dict and bound == {"bound": 1, "unbound": 1, "meshHit": 1}
          and all(type(n) is int for n in bound.values()) and counts.keys().isdisjoint(bound),
          "ROOM_VISITOR_COUNTER")
    return dict(counts, **bound), pictures


async def run(entries, paths, body, ids, points):
    return await meet.bloom.passage.actions.mouse.run(entries, paths, body, ids, points, exercise=_exercise)
