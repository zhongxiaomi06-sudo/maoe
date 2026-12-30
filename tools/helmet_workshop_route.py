"""Audit a user-supplied workshop route without driving the scene or generating inputs."""

import re

from helmet_stage import DROP_RELEASES

_TRAVEL = (1, 2, 6, 18, 19, 23)
_WORK = (8, 15, 27)
_SECOND_TRAVEL = (1, 2, 6, 20)
_SECOND_DROPS = (5, 9, 19, 22)
_SECOND_STOPS = (2, 3, 5, 6, 7, 9, 17, 19, 20)
_COUNTERS = {"round", "accepted", "presses", "forwarded", "cancels", "hits", "picks", "drops",
             "elapsedMs", "frames"}
_FLAGS = {"ready", "done", "selected", "pending"}


def _require(ok):
    if not ok:
        raise ValueError("WORKSHOP_ROUTE")


def _guide(step):
    _require(set(step) == {"action", "selector", "visible", "textSha256"}
             and step["action"] == "assert" and step["selector"] == "#guide"
             and step["visible"] is True and type(step["textSha256"]) is str
             and re.fullmatch("[a-f0-9]{64}", step["textSha256"]))
    return step["textSha256"]


def _result(step, visible):
    _require(step == {"action": "assert", "selector": "#result", "visible": visible}
             and step["visible"] is visible)


def _pointer(step, w, h, drag, start):
    _require(step["action"] == ("drag" if drag else "click"))
    coords = {"x", "y", "toX", "toY"} if drag else {"x", "y"}
    _require(set(step) == coords | ({"action", "ms"} if drag else {"action"}))
    for key in coords:
        limit = w if key in ("x", "toX") else h
        _require(type(step[key]) is int and 0 <= step[key] < limit)
    point = (step["x"], step["y"])
    if drag:
        _require(type(step["ms"]) is int and 60 <= step["ms"] <= 6000)
        _require(start == point and
                 (point[0] - step["toX"]) ** 2 + (point[1] - step["toY"]) ** 2 > 144)
    return None if drag else point


def _second(steps, w, h, path, budget):
    """Only the fixed first win unlocks the second round. Do not skip the design click."""
    _require(36 <= len(steps) <= 60)
    _result(steps[29], True)
    _require(steps[30] == {"action": "click", "selector": "#nextChapter"})
    _result(steps[31], False)
    initial = _guide(steps[32])
    path.extend([("sample", 1, 27, False)] + [("sample", 2, 0, False)] * 3)
    full = len(steps) == 60
    if full:
        _result(steps[-4], True)
        _require(steps[-3] == {"action": "click", "selector": "#again"})
        _result(steps[-2], False)
        _require(_guide(steps[-1]) == initial)
    else:
        _guide(steps[-1])
    controls = steps[33:-4 if full else -1]
    index = count = 0
    start = None
    while index < len(controls):
        count += 1
        step = controls[index]
        start = _pointer(step, w, h, count in _SECOND_DROPS, start)
        budget += step.get("ms", 0)
        mode = "travel" if count in _SECOND_TRAVEL else "sample"
        path.append((mode, 2, count, count == 7))
        index += 1
        if count == 7:
            _require(index < len(controls) and
                     controls[index] == {"action": "click", "selector": "#confirmDesign"})
            path.append(("sample", 2, count, False))
            index += 1
    _require(budget <= 45000)
    if full:
        _require(count == 22)
        path.extend([("sample", 2, 22, False)] + [("sample", 3, 0, False)] * 3)
    else:
        _require(count in _SECOND_STOPS)
        path.append(("sample", 2, count, False))


def _path(plan, expected=None):
    """Return the context and (mode, round, accepted canvas inputs, confirming) per frame."""
    _require(type(plan) is dict and set(plan) == {"width", "height", "subdirectory", "steps"}
             and plan["subdirectory"] is True)
    w, h, steps = plan["width"], plan["height"], plan["steps"]
    _require(type(w) is int and type(h) is int and (w, h) in ((1366, 768), (1920, 1080)))
    _require(type(steps) is list and 33 <= len(steps) <= 60
             and all(type(s) is dict and type(s.get("action")) is str for s in steps))
    second = steps[30] == {"action": "click", "selector": "#nextChapter"}
    _require(expected is None or (type(expected) is str and expected == "second" and second))
    _require(steps[0] == {"action": "wait", "selector": "#guide"})
    initial = _guide(steps[1])
    if not second:
        _require(len(steps) <= 59 and initial == _guide(steps[-1]))
        _result(steps[-4], True)
        _result(steps[-2], False)
        _require(steps[-3] == {"action": "click", "selector": "#again"})

    # Initial capture, ready wait and guide. Optional intermediate guide claims
    # are confined to the original route. The two-chapter prefix is fixed.
    path = [("sample", 1, 0, False)] * 3
    count = 0
    start = None
    claimed = False
    budget = 3000
    for step in steps[2:29 if second else -4]:
        if step["action"] == "assert":
            _require(not second and 0 < count < 27 and not claimed)
            _guide(step)
            path.append(("sample", 1, count, False))
            claimed = True
            continue
        count += 1
        claimed = False
        start = _pointer(step, w, h, count in DROP_RELEASES, start)
        budget += step.get("ms", 0)
        mode = "travel" if count in _TRAVEL else "work" if count in _WORK else "sample"
        path.append((mode, 1, count, False))
    _require(count == 27 and budget <= 45000)
    if second:
        _second(steps, w, h, path, budget)
        return "second", path
    # Result visible, user clicked replay, result hidden, original guide restored.
    return None, path + [("sample", 1, 27, False)] + [("sample", 2, 0, False)] * 3


def context(plan):
    """Choose an observer only after validating the entire plan."""
    return _path(plan)[0]


def modes(plan, context=None) -> list[str]:
    return [sample[0] for sample in _path(plan, context)[1]]


def verify(plan, rows, complete=True, context=None) -> bool:
    """Validate a full plan and its rows. A well-formed strict prefix returns False."""
    from helmet_workshop_watch import valid

    kind, path = _path(plan, context)
    _require(type(complete) is bool and type(rows) is list)
    _require(len(rows) == len(path) if complete else len(rows) < len(path))
    counters = _COUNTERS | {"stitches", "craft"} if kind else _COUNTERS
    flags = _FLAGS | {"second", "confirming"} if kind else _FLAGS
    for row, (mode, number, count, confirming) in zip(rows, path):
        _require(type(row) is dict and set(row) == counters | flags
                 and all(type(row[k]) is int for k in counters)
                 and all(type(row[k]) is bool for k in flags))
        if kind == "second":
            _require(valid(row, mode, context=kind) is True)
            second = number >= 2
            expected = sum(count >= n for n in (3, 5, 9, 17, 19, 22)) if second else 0
            _require(row["craft"] == expected)
            _require(row["second"] is second and row["confirming"] is confirming
                     and row["stitches"] == (max(0, min(count - 9, 8)) if second else 0))
        else:
            _require(valid(row, mode) is True)
            second = False
        releases = _SECOND_DROPS if second else DROP_RELEASES
        drops = sum(n <= count for n in releases)
        _require(row["round"] == number and row["ready"] and not row["pending"]
                 and row["cancels"] == 0 and row["drops"] == drops
                 and row["picks"] == count - drops
                 and row["done"] == (count == (22 if second else 27))
                 and row["selected"] == (count + 1 in releases)
                 and row["accepted"] == row["presses"] == row["forwarded"] == row["hits"] == count)
    return complete
