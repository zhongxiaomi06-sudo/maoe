"""Extend an already rebuilt room route by a single trusted doorway release."""

import re

import helmet_room_actions as actions

view, check = actions.view, actions.check


def program(body):
    driver = view._script("helmet-room-use.js")
    passage = view._script("helmet-room-passage.js")
    check(body.count(driver) == 1, "ROOM_GATE_ENTRY")
    anchor = b"    arm:()=>attempt(()=>{"
    check(driver.count(anchor) == 1, "ROOM_GATE_ENTRY")
    method = (b"    cross(){"
              b"must(phase==='closed'&&committed&&!token&&index===5&&!failure,'SUMMARY');"
              b"return (" + passage + b")({link,state,canvas,observer,original,kind,"
              b"keys,equal,must,pair,position})},\n")
    extra = driver.replace(anchor, method + anchor)
    entry = b"      observed,"
    bridge = b"\n      gate(){return mouse=mouse.cross()},"
    check(body.count(entry) == 1, "ROOM_GATE_ENTRY")
    updated = body.replace(driver, extra).replace(entry, entry + bridge)
    check(updated.count(extra) == updated.count(entry + bridge) == 1 and
          updated.replace(entry + bridge, entry).replace(extra, driver) == body, "ROOM_GATE_ENTRY")
    return updated


async def _exercise(page, handle, size, first, ids, group):
    # This closes only the pointer listener. The same instance, state, camera
    # and original animation loop must remain live through the transition.
    stats, pictures = await actions._exercise(page, handle, size, first, ids, group)
    check(type(stats) is dict and len(pictures) == 6, "ROOM_GATE_BEFORE")
    driver = await handle.evaluate_handle("s=>s.gate()")
    try:
        point = await driver.evaluate("s=>s.arm()")
        check(type(point) is list and len(point) == 2 and all(
            type(x) is int and 0 < x < side for x, side in zip(point, size, strict=True)),
            "ROOM_GATE_POINT")
        await page.mouse.click(*point, button="left", click_count=1)
        result = await driver.evaluate("s=>s.settled()")
        if type(result) is str and re.fullmatch("[A-Z_]{1,22}", result):
            raise ValueError("ROOM_GATE_" + result)
        check(type(result) is dict and all(type(n) is int and n == 1 for n in result.values())
              and set(result) == {"trusted", "picks", "approaches", "moves", "restores",
                                  "opened", "entered", "secondModel"}, "ROOM_GATE_COUNTS")
        frame = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
        view.frame(frame, size)
        check(frame not in pictures and await driver.evaluate("s=>s.intact()") is True,
              "ROOM_GATE_AFTER")
        for key, value in result.items():
            stats[key] = stats.get(key, 0) + value
        return stats, (*pictures, frame)
    finally:
        await driver.evaluate("s=>s.stop()")
        await driver.dispose()


async def run(entries, paths, body, ids, points):
    return await actions.mouse.run(entries, paths, body, ids, points, exercise=_exercise)
