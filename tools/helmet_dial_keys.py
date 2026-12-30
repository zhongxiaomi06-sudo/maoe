"""Validate the sealed dial's single keyboard replay before allowing any focus transfer."""

import hashlib
import re


def route(steps):
    """Return the three zero-based Space destinations, never a caller-supplied target."""
    def require(ok):
        if not ok:
            raise ValueError("INPUT")

    require(type(steps) is list and len(steps) == 43 and all(type(s) is dict for s in steps))
    trace = enumerate(steps)
    transfers = {}

    def key(code, selector, destination=None):
        index, step = next(trace)
        require(step == dict(action="key", key=code, focus=selector))
        if destination is not None:
            transfers[index] = destination

    def appeared(selector):
        _, step = next(trace)
        require(step == dict(action="assert", selector=selector, transition=True)
                and step["transition"] is True)

    def text(selector, value=None, *, changed=False):
        _, step = next(trace)
        digest = step.get("textSha256")
        require(type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest))
        expected = dict(action="assert", selector=selector, textSha256=digest)
        if changed:
            require(step.get("textTransition") is True)
            expected["textTransition"] = True
        require(step == expected)
        if value is not None:
            require(digest == hashlib.sha256(value.encode("utf-8")).hexdigest())
        return digest

    def interval(index):
        text("#step", f"{index} / 8", changed=index > 1)
        # Only progress and interval change on every turn. Durations may repeat.
        return text("#span", changed=index > 1), text("#duration")

    key("Tab", "#start")
    key("Space", "#start", "#next")
    appeared("#run")
    first = interval(1)
    spans = {first[0]}
    for index in range(2, 9):
        key("Enter", "#next")
        span, _ = interval(index)
        require(span not in spans)
        spans.add(span)
    text("#next", "结束预演")
    key("Space", "#next", "#start")
    appeared("#plan")
    appeared("#feedback")
    key("Space", "#start", "#next")
    appeared("#run")
    require(interval(1) == first and next(trace, None) is None)
    return transfers
