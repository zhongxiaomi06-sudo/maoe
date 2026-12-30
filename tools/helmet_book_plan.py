"""Fixed two-view route for one book, including a full reread of chapter one."""

import helmet as h
import helmet_collection as c
import helmet_heating as heating

_VIEWS = ((1366, 768), (1920, 1080))
_WAIT_MS = 3000
_FIXED = {"index.html", "maoe-book.js", "maoe-progress.js", "a9.webp", "b0.webp",
          *(f"a{i}.png" for i in range(6, 9)), *(f"b{i}.png" for i in range(2, 8))}
_ARCHIVES = {
    frozenset(_FIXED | {f"a{i}.webp" if i == bg else f"a{i}.png" for i in range(6)})
    for bg in range(6)
}


def _text(selector, text):
    return dict(action="assert", selector=selector, textSha256=h.sha(text.encode()))


def _progress(n):
    return _text("#bookCount", f"已完成 {n} / 4")


def _page(width, height, steps):
    return dict(width=width, height=height, subdirectory=True, steps=steps)


def _collection(width, height, items):
    h.check(type(items) is list and len(items) == 3, "BOOK_DRAGS")
    steps = [dict(action="wait", selector="#ready", ms=_WAIT_MS),
             dict(action="assert", selector="#count", textSha256=c.COUNTS[0])]
    for i, drag in enumerate(items, 1):
        h.check(type(drag) is dict and drag.get("action") == "drag", "BOOK_DRAGS")
        steps.extend([drag.copy(), dict(action="assert", selector="#count",
                                       textSha256=c.COUNTS[i], textTransition=True)])
    steps.append(dict(action="wait", selector="#finished", ms=_WAIT_MS))
    return _page(width, height, steps)


def _route(collection):
    width, height = collection["width"], collection["height"]
    scene = collection["steps"]
    h.check(len({(s["x"], s["y"]) for s in scene if s["action"] == "drag"}) == 3,
            "BOOK_DRAGS")
    # Keep the original four keys, image checks, completion and chapter restart.
    # Only the combined route has a shorter per-wait allowance.
    keys = [dict(s, ms=_WAIT_MS) if s["action"] == "wait" else s
            for s in heating.route(width, height, "keys")["steps"]]
    first = _text("#chapterMark", "第一章")
    second = _text("#chapterMark", "第二章")
    turn = dict(action="click", selector="#turnPage")
    hidden = dict(action="assert", selector="#finished", visible=False)
    steps = [
        scene[0], first, _progress(0),
        dict(action="assert", selector="#turnPage", visible=False),
        *scene[1:], _progress(1), turn,
        keys[0], second, _progress(1), hidden, *keys[1:-4], _progress(2),
        *keys[-4:], second, _progress(2), turn,
        scene[0], first, _progress(2), hidden, *scene[1:], _progress(2), turn,
        keys[0], second, _progress(2), hidden, keys[1],
    ]
    # Each occurrence is independent, even when both visits use the same gesture.
    plan = _page(width, height, [s.copy() for s in steps])
    h.browser.validate_plan(plan)
    return plan


def _build(drags):
    h.check(type(drags) is list and len(drags) == len(_VIEWS), "BOOK_DRAGS")
    scenes = [_collection(w, ht, items) for (w, ht), items in zip(_VIEWS, drags)]
    c.validate_plans(scenes)
    return [_route(scene) for scene in scenes]


def plans(drags):
    """Accept three collection drags per viewport and no caller-supplied control steps."""
    return _build(drags)


def _drags(plan):
    h.check(type(plan) is dict and set(plan) == {"width", "height", "subdirectory", "steps"}
            and type(plan["steps"]) is list and len(plan["steps"]) == 58, "BOOK_PLAN")
    steps = plan["steps"]
    h.check(all(type(s) is dict and all(type(k) is str for k in s) for s in steps),
            "BOOK_PLAN")
    return [s for s in steps if s.get("action") == "drag"][:3]


def validate(plans):
    """Rebuild both routes from the first visits and require exact JSON, including types."""
    h.check(type(plans) is list and len(plans) == len(_VIEWS), "BOOK_PLAN")
    expected = _build([_drags(plan) for plan in plans])
    h.check(h.canonical(plans) == h.canonical(expected), "BOOK_PLAN")


def validate_view(plan, names):
    """Check the material footprint and the single route entering the desktop driver."""
    h.check(frozenset(names) in _ARCHIVES, "BOOK_FILES")
    items = _drags(plan)
    width, height = plan["width"], plan["height"]
    h.check((width, height) in _VIEWS, "BOOK_PLAN")
    scene = _collection(width, height, items)
    h.browser.validate_plan(scene)
    # The collection admission above the driver checks a pair. Repeat its
    # stage bounds here without fabricating gestures for the other viewport.
    leaf = height-max(64, min(.08*height, 88))
    for s in items:
        h.check(all(abs(x-width/2) < leaf*384/1376 and abs(y-height/2) < leaf/2
                    for x, y in ((s["x"], s["y"]), (s["toX"], s["toY"]))), "BOOK_DRAGS")
    h.check(h.canonical(plan) == h.canonical(_route(scene)), "BOOK_PLAN")
