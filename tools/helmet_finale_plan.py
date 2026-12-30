"""Four real chapter visits, sealed to the two desktop folio sizes."""

from collections.abc import Collection

import helmet as h
import helmet_book_plan as book
import helmet_orbit_plan as orbit

_EXTRA = frozenset({"d0.webp", *(f"d{i}.png" for i in range(2, 7))})
_LENGTH = {"entry": 39, "full": 57, "cancel": 60}


def _drop(view, x, y, ms):
    # CSS leaf is centered, with the original percentage anchors and no
    # transform on its ancestors. Rotation leaves each sprite center fixed.
    width, height = view
    leaf = height - max(64, min(height * .08, 88))
    return dict(action="drag", x=round(width/2 + leaf * 768/1376 * (x-50)/100),
                y=round(height/2 + leaf * (y-50)/100),
                toX=width//2, toY=round(height/2 + leaf * .23), ms=ms)


def _route(previous, kind):
    view = (previous["width"], previous["height"])
    steps = []
    # Retain the three actual collection drags and all four original keys.
    # Wait for both decodes that gate the next key. Completion itself requires
    # frame four to have decoded. No restart or second stroke from the old plan.
    for item in previous["steps"]:
        if item["action"] == "down":
            break
        if item["action"] == "assert" or item.get("selector") == "#frame4":
            continue
        if item.get("selector") in ("#frame2", "#frame3"):
            steps.append(dict(item, ms=1500))
        else:
            steps.append(item.copy())
    steps.extend([
        *orbit._stroke(view, 14), orbit._wait("#finished"),
        orbit._click("#turnPage"), orbit._wait("#ready"),
        book._text("#chapterMark", "第四章"), book._progress(3), book._text("#count", "0 / 2"),
    ])
    if kind != "entry":
        sprinkle = _drop(view, 13, 65, 420)
        if kind == "cancel":
            steps.extend([
                dict(action="down", x=sprinkle["x"], y=sprinkle["y"]),
                dict(action="move", x=sprinkle["toX"], y=sprinkle["toY"]),
                dict(action="key", key="Escape"), dict(action="up"),
                dict(action="assert", selector="#earlyTip", visible=False),
            ])
        else:
            steps.extend([sprinkle.copy(), dict(action="wait", selector="#earlyTip", ms=1500)])
        # The 1500 ms drag requests all 60 move samples from the driver.
        # Only the original chapter's visible result can establish success.
        steps.extend([
            book._text("#count", "0 / 2"),
            _drop(view, 86, 57, 1500), orbit._wait("#poured"), book._text("#count", "1 / 2"),
            sprinkle.copy(), dict(action="wait", selector="#sprinkled", ms=1500),
            dict(action="assert", selector="#finished", visible=False),
            sprinkle.copy(), orbit._wait("#finished"), book._text("#count", "2 / 2"),
            book._progress(4), book._text("#bookAward", "全篇完成"),
            orbit._click("#restart"), orbit._wait("#ready"),
            book._text("#count", "0 / 2"), book._progress(4),
        ])
    h.check(len(steps) == _LENGTH[kind], "FINALE_PLAN")
    result = book._page(*view, steps)
    h.browser.validate_plan(result)
    return result


def plans(drags, kind="full"):
    """Only the three first-page drag inputs vary for either viewport."""
    h.check(type(kind) is str and kind in _LENGTH, "FINALE_PLAN")
    return [_route(previous, kind) for previous in orbit.plans(drags)]


def _inputs(plan):
    h.check(type(plan) is dict and set(plan) == {"width", "height", "steps", "subdirectory"}
            and type(plan["width"]) is int and type(plan["height"]) is int
            and (plan["width"], plan["height"]) in book._VIEWS and plan["subdirectory"] is True
            and type(plan["steps"]) is list and len(plan["steps"]) in _LENGTH.values(),
            "FINALE_PLAN")
    steps = plan["steps"]
    h.check(all(type(step) is dict and all(type(k) is str and type(v) in (str, int, bool)
                                           for k, v in step.items()) for step in steps),
            "FINALE_PLAN")
    return next(k for k, n in _LENGTH.items() if n == len(steps)), steps[1:4]


def validate(plans):
    """Both views must follow the same route, including the cancellation choice."""
    h.check(type(plans) is list and len(plans) == 2, "FINALE_PLAN")
    (kind, a), (other, b) = map(_inputs, plans)
    h.check(kind == other, "FINALE_PLAN")
    expected = [_route(previous, kind) for previous in orbit.plans([a, b])]
    h.check(h.canonical(plans) == h.canonical(expected), "FINALE_PLAN")


def validate_view(plan, names):
    """Rebuild one route and require the exact previous archive plus six images."""
    h.check(isinstance(names, Collection) and len(names) == 34
            and all(type(n) is str for n in names) and len(set(names)) == 34
            and _EXTRA.issubset(names), "FINALE_FILES")
    kind, items = _inputs(plan)
    scene = book._collection(plan["width"], plan["height"], items)
    h.browser.validate_plan(scene)
    previous = orbit._route(book._route(scene))
    orbit.validate_view(previous, set(names) - _EXTRA)
    h.check(h.canonical(plan) == h.canonical(_route(previous, kind)), "FINALE_PLAN")
