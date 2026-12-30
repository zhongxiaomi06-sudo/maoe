"""Sealed three-page route. Only the three chapter-one drags vary by viewport."""

from collections.abc import Collection

import helmet as h
import helmet_book_plan as book

_EXTRA = frozenset({"c0.webp", *(f"c{i}.png" for i in (1, 2, 3, 4, 5, 7, 8))})
# CSS pixels (center x, center y, radius) for the two fixed stage sizes.
_CIRCLES = {(1366, 768): (683, 376, 100), (1920, 1080): (960, 530, 140)}
_LENGTH = 60


def _wait(selector):
    # Reserve the same worst-case 5900 ms for the three original drags.
    return dict(action="wait", selector=selector, ms=2900 if selector == "#orbitPaused" else 3000)


def _click(selector):
    return dict(action="click", selector=selector)


def _stroke(view, quarters):
    x, y, r = _CIRCLES[view]
    points = ((x, y+r), (x-r, y), (x, y-r), (x+r, y))
    # A small radial movement establishes the initial angle on each press.
    yield dict(action="down", x=x+r, y=y)
    yield dict(action="move", x=x+r-2, y=y)
    for i in range(quarters):
        px, py = points[i % 4]
        yield dict(action="move", x=px, y=py)
    yield dict(action="up")


def _route(previous):
    w, height = previous["width"], previous["height"]
    # Keep the admitted first visit through chapter two, excluding its restart
    # and the per-frame count assertions. The frame waits still check decoding.
    steps = []
    for step in previous["steps"]:
        if step.get("selector") == "#restart":
            break
        if step["action"] != "assert" or (
            step.get("selector") == "#bookCount" and steps[-1].get("selector") == "#finished"
        ):
            steps.append(step.copy())
    steps.extend([
        _click("#turnPage"), _wait("#ready"), book._text("#chapterMark", "第三章"),
        book._progress(2), book._text("#count", "0%"),
        *_stroke((w, height), 4), _wait("#orbitPaused"),
        dict(action="assert", selector="#finished", visible=False),
        *_stroke((w, height), 10), _wait("#finished"), book._text("#count", "100%"),
        book._progress(3), _click("#restart"), _wait("#ready"), book._text("#count", "0%"),
        dict(action="assert", selector="#finished", visible=False), book._progress(3),
        _click("#prevPage"), _wait("#ready"), book._text("#chapterMark", "第二章"),
        book._progress(3), _click("#turnPage"), _wait("#ready"),
        book._text("#chapterMark", "第三章"), book._text("#count", "0%"),
    ])
    h.check(len(steps) == _LENGTH, "ORBIT_PLAN")
    result = book._page(w, height, steps)
    h.browser.validate_plan(result)
    return result


def plans(drags):
    """Build both complete plans after validating the original drag inputs."""
    return [_route(previous) for previous in book.plans(drags)]


def _drags(plan):
    h.check(type(plan) is dict and set(plan) == {"width", "height", "steps", "subdirectory"}
            and type(plan["width"]) is int and type(plan["height"]) is int
            and (plan["width"], plan["height"]) in _CIRCLES and plan["subdirectory"] is True
            and type(plan["steps"]) is list and len(plan["steps"]) == _LENGTH, "ORBIT_PLAN")
    h.check(all(type(step) is dict and all(type(k) is str and type(v) in (str, int, bool)
                                           for k, v in step.items())
                for step in plan["steps"]), "ORBIT_PLAN")
    return plan["steps"][1:4]


def validate(plans):
    h.check(type(plans) is list and len(plans) == 2, "ORBIT_PLAN")
    previous = book.plans([_drags(item) for item in plans])
    expected = [_route(plan) for plan in previous]
    h.check(h.canonical(plans) == h.canonical(expected), "ORBIT_PLAN")


def validate_view(plan, names):
    """Check the exact 28 files and route again at the single-view driver boundary."""
    h.check(isinstance(names, Collection) and len(names) == 28
            and all(type(n) is str for n in names) and _EXTRA.issubset(names), "ORBIT_FILES")
    items = _drags(plan)
    scene = book._collection(plan["width"], plan["height"], items)
    h.browser.validate_plan(scene)
    previous = book._route(scene)
    book.validate_view(previous, set(names) - _EXTRA)
    h.check(h.canonical(plan) == h.canonical(_route(previous)), "ORBIT_PLAN")
