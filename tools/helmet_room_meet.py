"""Observe the original endpoint callback and arrival in the current garden."""

import re

import helmet_room_bloom as bloom

view, check = bloom.view, bloom.check


def program(body):
    driver = view._script("helmet-room-passage.js")
    meet = view._script("helmet-room-meet.js")
    anchor = b"    intact,\n    stop(){"
    entry = b"      observed,"
    check(body.count(driver) == driver.count(anchor) == body.count(entry) == 1, "ROOM_MEET_ENTRY")
    method = (b"    terminal(){"
              b"must(phase==='closed'&&stats.secondModel===1&&reported&&!failed&&"
              b"!restoreToken&&!enterToken,'GARDEN');"
              b"return (" + meet + b")(bindings)},\n")
    extra = driver.replace(anchor, method + anchor)
    bridge = b"\n      terminal(){return mouse=mouse.terminal()},"
    updated = body.replace(driver, extra).replace(entry, entry + bridge)
    check(updated.count(extra) == updated.count(entry + bridge) == 1 and
          updated.replace(entry + bridge, entry).replace(extra, driver) == body, "ROOM_MEET_ENTRY")
    return updated


async def _exercise(page, handle, size, first, ids, group):
    stats, pictures = await bloom._exercise(page, handle, size, first, ids, group)
    check(type(stats) is dict and len(pictures) == 7 and pictures[-1] not in pictures[:-1],
          "ROOM_MEET_BEFORE")
    driver = await handle.evaluate_handle("s=>s.terminal()")
    try:
        point = await driver.evaluate("s=>s.arm()")
        check(type(point) is list and len(point) == 2 and all(
            type(x) is int and 0 < x < side for x, side in zip(point, size, strict=True)),
            "ROOM_MEET_POINT")
        await page.mouse.click(*point, button="left", click_count=1)
        result = await driver.evaluate("s=>s.settled()")
        if type(result) is str and re.fullmatch("[A-Z_]{1,20}", result):
            raise ValueError("ROOM_MEET_" + result)
        check(type(result) is dict and all(type(n) is int and n == 1 for n in result.values())
              and set(result) == {"trusted", "picks", "approaches", "moves", "restores",
                                  "ended", "arrivals"}, "ROOM_MEET_COUNTS")
        frame = await page.screenshot(type="png", scale="css", full_page=False, timeout=30000)
        view.frame(frame, size)
        check(frame not in pictures and await driver.evaluate("s=>s.intact()") is True,
              "ROOM_MEET_AFTER")
        for key, value in result.items():
            stats[key] = stats.get(key, 0) + value
        return stats, (*pictures, frame)
    finally:
        await driver.evaluate("s=>s.stop()")
        await driver.dispose()


async def run(entries, paths, body, ids, points):
    return await bloom.passage.actions.mouse.run(entries, paths, body, ids, points, exercise=_exercise)
