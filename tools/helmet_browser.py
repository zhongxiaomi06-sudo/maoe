"""Offline desktop observation of an in-memory static game. Never grant acceptance."""

import asyncio
import hashlib
import json
import re
import runpy
import stat
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote

# Additional desktop sizes require a host-specific route and package contract.
GRID_VIEWS = frozenset({(1280, 720), (1440, 900)})
_ORIGIN = "https://maoe.invalid/"
_ENTRY = _ORIGIN + "index.html"
_SUBDIRECTORY = _ORIGIN + "desktop/package/"
_SELECTOR = re.compile(
    r"""(?:[.#]?[A-Za-z_][\w-]*|\[data-[\w-]+=(?:"[\w-]+"|'[\w-]+'|[\w-]+)\])""",
    re.ASCII,
)
_KEYS = {
    "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Escape", "Space", "Enter",
    "Tab", "w", "a", "s", "d", "r", "p", "f", "KeyW", "KeyA", "KeyS", "KeyD", "KeyR", "KeyF",
    "W", "A", "S", "D", "R", "F", "+", "-", "Equal", "Minus", "NumpadAdd", "NumpadSubtract",
}
_SPLIT_MS = 3000
_SPLIT_CODES = {k: "Key" + k.upper() for k in _KEYS if len(k) == 1 and k.isalpha()}
_SPLIT_CODES.update({"+": "Equal", "-": "Minus"})
_MAX_BYTES = 256_000_000
_TYPES = {
    "js": "text/javascript", "mjs": "text/javascript", "css": "text/css",
    "json": "application/json", "png": "image/png", "jpg": "image/jpeg",
    "jpeg": "image/jpeg", "webp": "image/webp", "avif": "image/avif", "gif": "image/gif",
    "svg": "image/svg+xml", "ico": "image/x-icon", "woff2": "font/woff2",
    "woff": "font/woff", "ttf": "font/ttf", "otf": "font/otf",
    "mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "m4a": "audio/mp4",
    "mp4": "video/mp4", "webm": "video/webm", "glb": "model/gltf-binary",
    "gltf": "model/gltf+json", "bin": "application/octet-stream", "ktx2": "image/ktx2",
    "webmanifest": "application/manifest+json", "bmp": "image/bmp", "vtt": "text/vtt",
    "wasm": "application/wasm", "oga": "audio/ogg", "opus": "audio/ogg",
    "flac": "audio/flac", "aac": "audio/aac", "mov": "video/quicktime",
    "eot": "application/vnd.ms-fontobject", "xml": "application/xml",
    **dict.fromkeys("txt vert frag glsl wgsl".split(), "text/plain"),
    **dict.fromkeys(
        "tga hdr exr dds ktx basis data atlas dat fbx obj mtl".split(), "application/octet-stream"
    ),
}


class _RefusalError(ValueError):
    pass


READOUT_PHASES = ("SETTLE_OBSERVE", "SETTLE_SNAP", "SETTLE_TARGET", "SETTLE_TEMPERATURE",
                  "SETTLE_VISIBLE", "SETTLE_STATE", "SETTLE_QUIET", "SETTLE_EVALUATE")


class _ReadoutTimeoutError(_RefusalError):
    def __init__(self, phase):
        super().__init__("READOUT_TIMEOUT")
        self.phase = phase


# Only a failed gameplay expectation can retain the previously validated
# prefix. A privacy, transport, monitor, script or shutdown failure discards it.
EXPECTATION_FAILURES = frozenset(
    {"ASSERTION", "TEXT_MISMATCH", "TARGET", "WAIT_TIMEOUT", "TRANSITION", "AMBIGUOUS",
     "TEXT_UNCHANGED", "FOCUS", "AIR_LAUNCH", "AIR_PRESS"}
)


# Only capture failures from the fixed workshop observer can retain its
# paired prefix. An unknown response is still a monitor failure.
_WORKSHOP_WATCH_FAILURES = frozenset({
    "WORKSHOP_LAYOUT", "WORKSHOP_STATE", "WORKSHOP_UNSTABLE", "WORKSHOP_TIMEOUT",
})
WORKSHOP_CAPTURE_FAILURES = _WORKSHOP_WATCH_FAILURES | {"WORKSHOP_ROUTE"}


def _workshop_prefix(code, phase, index, results, frames, rows):
    # index is the one-based plan step, also the number of preceding PNGs
    # including the initial state. Never keep a half-recorded failing sample.
    return (phase == "CAPTURE" and code in WORKSHOP_CAPTURE_FAILURES and index > 0
            and len(results) + 1 == len(frames) == len(rows) == index)


def _require(ok, code="INPUT"):
    if not ok:
        raise _RefusalError(code)


def _target(step):
    name = step.get("selector")
    _require(type(name) is str and len(name) <= 96 and _SELECTOR.fullmatch(name))


def validate_groups(groups):
    _require(type(groups) is list and 1 <= len(groups) <= 16)
    seen, total = set(), 0
    for group in groups:
        _require(type(group) is list and len(group) == 3)
        name, count, mode = group
        _require(type(name) is str and len(name) <= 96
                 and re.fullmatch(r"[.#][A-Za-z_][A-Za-z0-9_-]*", name)
                 and type(count) is int and 1 <= count <= 128
                 and mode in ("frame", "copy", "hit") and (name, mode) not in seen)
        total += count
        seen.add((name, mode))
    _require(total <= 128)


def valid_readability(rows, groups):
    if type(rows) is not list or len(rows) != len(groups):
        return False
    for row, (_, count, mode) in zip(rows, groups):
        if not (
            type(row) is dict
            and set(row) == {"count", "hidden", "clipped", "truncated", "small", "blocked"}
            and all(type(n) is int and 0 <= n <= count for n in row.values())
            and row["count"] == count
            and (mode == "copy" or not (row["truncated"] or row["small"]))
            and (mode == "hit" or not row["blocked"])
        ):
            return False
    return True


def check_return_plan(plan, transition):
    """Extend only the observation time of two identical, bounded return runs."""
    import helmet_stage

    _require(type(transition) is dict and "home" in transition and "pack" in transition)
    _require(set(plan) - {"subdirectory"} == {"width", "height", "steps"})
    steps = plan["steps"]
    _require(60 < len(steps) <= 71 and len(steps) % 2 == 1
             and all(type(s) is dict and "action" in s for s in steps))
    middle = len(steps)//2
    _require(steps[middle] == dict(action="click", selector="#restart")
             and steps[:middle] == steps[middle+1:])
    helmet_stage.check_transition_path(steps, transition)
    _require(steps[0] == dict(action="wait", selector="#reading"))
    count, seen = 0, False
    for index, step in enumerate(steps[1:middle], 1):
        if step["action"] == "assert":
            if "observeMs" in step:
                _require(len(steps) == 71 and index == 30 and count == 6 and not seen
                         and type(steps[middle+1+index].get("observeMs")) is int
                         and type(step["observeMs"]) is int and step["observeMs"] == 3500)
            _require(set(step) <= {"action", "selector", "textSha256", "visible", "observeMs"}
                     and step.get("visible", True) is True
                     and step.get("selector") == "#reading"
                     and step.get("textSha256") == hashlib.sha256(str(count).encode()).hexdigest())
            seen = True
        else:
            _require(seen and step["action"] in ("click", "drag"))
            count += 1
            seen = False
    _require(seen and count == 6)


_INLINE_COOK_HITS = frozenset({4, 5, 7, 9, 10, 11, 12, 13, 14})


def timed_lap_steps(transition):
    """Count only the checks in one sealed lap, excluding the central restart."""
    if "parcel" in transition:
        import helmet_stage

        return 30 + 2 * (len(helmet_stage.transition_stages(transition)) - 18)
    return 30 if "drain" in transition else 26


def scene_route(plan, transition):
    """Verify both laps and derive inline claims and timed steps from their real inputs."""
    import helmet_stage

    _require(type(transition) is dict and {"next", "collect", "pack", "home"} <= transition.keys())
    _require(set(plan) - {"subdirectory"} == {"width", "height", "steps"})
    steps = plan["steps"]
    stages = helmet_stage.transition_stages(transition)
    _require(type(steps) is list)
    budget = timed_lap_steps(transition)
    compact = "cook" in transition and len(steps) == 2 * budget + 1
    if "drain" in transition:
        _require(compact and len(stages) >= 18)
    middle = budget if compact else {7: 16, 9: 21, 11: 25, 12: 27, 14: 31, 16: 35}[len(stages)]
    _require(len(steps) == 2 * middle + 1
             and all(type(s) is dict and "action" in s for s in steps))
    _require(steps[middle] == dict(action="click", selector="#restart")
             and steps[:middle] == steps[middle+1:])
    helmet_stage.check_transition_path(steps, transition)
    count_frames = any("sceneFrames" in step for step in steps)
    extended = any("sceneLimitMs" in step for step in steps)
    if extended:
        _require((plan["width"], plan["height"]) == (1920, 1080) and compact
                 and transition.get("parcel", {}).get("stop") in ("counter", "finish")
                 and len(steps) in (93, 101) and count_frames)
    _require("prep" not in transition or count_frames)
    inline, schedule = {}, {}
    for lap, offset in enumerate((0, middle + 1), 1):
        _require(steps[offset] == dict(action="wait", selector="#reading"))
        i = offset + 1
        for count in range(len(stages)):
            if count:
                drag = count in helmet_stage.DROP_RELEASES
                _require(steps[i]["action"] == ("drag" if drag else "click"))
                if count in (8, 15, 27):
                    schedule[i] = (lap, count)
                i += 1
                if compact and count in _INLINE_COOK_HITS:
                    inline[i-1] = count
                    continue
            claim = dict(action="assert", selector="#reading", visible=True,
                         textSha256=hashlib.sha256(str(count).encode()).hexdigest())
            delay = {1: 3500, 2: 3500, 3: 1000, 6: 3500, 18: 3500, 19: 3500,
                     20: 1000, 23: 3500}.get(count)
            for repetition in range({6: 3, 8: 2}.get(count, 1)):
                step = steps[i]
                if delay and not repetition:
                    expected = dict(claim, sceneMs=delay)
                    if count_frames:
                        schedule[i] = (lap, count)
                        expected["sceneFrames"] = 12 if delay == 1000 else 90
                        _require(type(step.get("sceneFrames")) is int)
                        if extended and delay == 3500:
                            expected["sceneLimitMs"] = 30000
                            _require(type(step.get("sceneLimitMs")) is int)
                    _require(type(step.get("sceneMs")) is int and step == expected)
                else:
                    _require(step == claim)
                _require(step.get("visible") is True)
                i += 1
        _require(i == offset + middle)
    return inline, schedule


def _validate(plan, *, numeric_surface=False, survey=False, touch=None, dial=False, thermal=False):
    _require(type(plan) is dict and set(plan) - {
        "maskedOutput", "geometry", "readability", "gridLayout", "subdirectory",
        "bootstrapReplace", "bootstrapFragment", "dialKeys"}
             == {"width", "height", "steps"})
    _require("subdirectory" not in plan or plan["subdirectory"] is True)
    if "bootstrapReplace" in plan:
        _require(plan["bootstrapReplace"] is True and plan.get("subdirectory") is True
                 and set(plan) <= {"width", "height", "steps", "geometry", "subdirectory",
                                   "bootstrapReplace", "bootstrapFragment"})
    if "bootstrapFragment" in plan:
        from helmet_bootstrap import valid_fragment

        _require(plan.get("bootstrapReplace") is True and valid_fragment(plan["bootstrapFragment"]))
    if "readability" in plan:
        validate_groups(plan["readability"])
    if "gridLayout" in plan:
        groups = plan.get("readability", [])
        _require(plan["gridLayout"] is True and 8 <= len(groups) <= 15)
        _require(all(n == 1 and mode == "frame" for _, n, mode in groups[:5]))
        _require(groups[5][2] == "hit" and groups[6][2] == "copy"
                 and groups[5][1] >= groups[6][1])
        _require(all(n == 1 and mode == "hit" for _, n, mode in groups[7:]))
    if "geometry" in plan:
        geometry = plan["geometry"]
        _require(type(geometry) is dict and 1 <= len(geometry) <= 16)
        for name, count in geometry.items():
            _require(type(name) is str and len(name) <= 96
                     and re.fullmatch(r"body|[.#][A-Za-z_][A-Za-z0-9_-]*", name)
                     and type(count) is int and 1 <= count <= 128)
        _require(sum(geometry.values()) <= 128)
    if "maskedOutput" in plan:
        name = plan["maskedOutput"]
        _require(type(name) is str and re.fullmatch(r"#[A-Za-z][A-Za-z0-9_-]{0,79}", name))
    w, h, steps = plan["width"], plan["height"], plan["steps"]
    _require(type(w) is int and type(h) is int)
    extra_grid = (w, h) in GRID_VIEWS
    extra_host = extra_grid and (survey or dial)
    extra_thermal = extra_grid and thermal
    if extra_thermal:
        _require(thermal is True and numeric_surface is True and not (survey or dial)
                 and touch is None and set(plan) == {"width", "height", "steps"})
    elif extra_host:
        allowed = {"width", "height", "steps", "subdirectory"}
        if dial is True:
            allowed.add("dialKeys")
        _require((survey is True) != (dial is True) and not numeric_surface and touch is None
                 and plan.get("subdirectory") is True and set(plan) <= allowed)
    elif extra_grid:
        _require(not numeric_surface and not survey and plan.get("gridLayout") is True
                 and plan.get("subdirectory") is True and "geometry" in plan
                 and "maskedOutput" not in plan)
    else:
        _require((w, h) in {(1366, 768), (1920, 1080)})
    transition = touch.get("transition") if type(touch) is dict else None
    parcel = type(transition) is dict and "parcel" in transition
    _require(type(steps) is list and len(steps) <= (101 if parcel else 72))
    if (any(type(s) is dict and ("sceneMs" in s or "sceneFrames" in s) for s in steps)
            or parcel or (type(transition) is dict and "wash" in transition)):
        import helmet_touch

        _require(not (survey or numeric_surface or dial) and type(touch) is dict)
        helmet_touch.validate(touch)
        scene_route(plan, transition)
    elif len(steps) > 60 and touch is not None:
        import helmet_touch

        _require(not survey and not numeric_surface)
        helmet_touch.validate(touch)
        check_return_plan(plan, touch.get("transition"))
    elif survey is True and any(type(s) is dict and s.get("action") == "wheel" for s in steps):
        from helmet_survey import story_steps

        _require(not (numeric_surface or dial or touch) and plan.get("subdirectory") is True
                 and set(plan) == {"width", "height", "steps", "subdirectory"})
        story_steps(plan)
    elif len(steps) > 60:
        _require(survey is True and not numeric_surface and plan.get("subdirectory") is True
                 and set(plan) <= {"width", "height", "steps", "subdirectory",
                                   "geometry", "readability"})
        from helmet_survey import rescore_steps

        rescore_steps(steps)
    if any(type(s) is dict and "question" in s for s in steps):
        _require(survey is True and not numeric_surface and plan.get("subdirectory") is True
                 and set(plan) <= {"width", "height", "steps", "subdirectory",
                                   "geometry", "readability"})
        from helmet_survey import shortcut_steps

        shortcut_steps(steps)
    guarded = any(type(s) is dict and "focus" in s for s in steps)
    transfers = {}
    if "dialKeys" in plan:
        from helmet_dial_keys import route

        _require(dial is True and not survey and not numeric_surface and touch is None
                 and plan["dialKeys"] is True and guarded and plan.get("subdirectory") is True
                 and set(plan) == {"width", "height", "steps", "subdirectory", "dialKeys"})
        transfers = route(steps)
    pinned = None
    if guarded:
        _require(not numeric_surface and "maskedOutput" not in plan
                 and plan.get("subdirectory") is True)
    budget, held, has_input = 0, False, False
    cooled = False
    pressed = None
    for index, step in enumerate(steps):
        _require(type(step) is dict and type(step.get("action")) is str)
        action = step["action"]
        if action == "cool" or "takeover" in step:
            from helmet_stage import cooling_path

            # A single fixed wait, either a passive sample or the precondition
            # of a real mouse press. Only the latter counts as an input.
            _require(numeric_surface is True and thermal is True and not (dial or survey)
                     and touch is None and not held and pressed is None and not cooled
                     and set(plan) <= {"width", "height", "steps", "subdirectory"}
                     and cooling_path(steps, index))
            cooled, has_input = True, False
            if action == "cool":
                continue
        has_input |= action not in {"wait", "assert"}
        keys = step.keys() - {"action"}
        if guarded and action not in {"wait", "assert"}:
            _require(action == "key" and keys == {"key", "focus"}
                     and step["key"] in ("Tab", "Enter", "Space")
                     and type(step["focus"]) is str and len(step["focus"]) <= 96
                     and step["focus"].startswith(("#", "[data-"))
                     and not step["focus"].lower().startswith("[data-private=")
                     and not re.search(r"=(?:[0-9-])", step["focus"])
                     and _SELECTOR.fullmatch(step["focus"]))
            if step["key"] == "Tab":
                pinned = step["focus"]
            else:
                _require(step["focus"] == pinned)
                if index in transfers:
                    pinned = transfers[index]
            budget += 50
            continue
        if held:
            _require(action in {"move", "up", "wait", "assert", "key", "keydown", "keyup"})
        if action in {"wait", "assert"}:
            _target(step)
            if action == "wait":
                _require(keys <= {"selector", "ms"})
                ms = step.get("ms", 3000)
                _require(type(ms) is int and 1 <= ms <= 10000)
                budget += ms
            else:
                if "sceneMs" in keys:
                    budget += step["sceneMs"]
                    keys = keys - {"sceneMs", "sceneFrames", "sceneLimitMs"}
                if "observeMs" in keys:
                    _require(touch is not None and len(steps) == 71 and index in (30, 66)
                             and type(step["observeMs"]) is int and step["observeMs"] == 3500)
                    budget += step["observeMs"]
                    keys = keys - {"observeMs"}
                _require(keys <= {"selector", "visible", "transition", "textSha256",
                                  "textTransition", "replacedFromSha256"})
                if "replacedFromSha256" in step:
                    prior = step["replacedFromSha256"]
                    _require(has_input and "textSha256" in step
                             and "transition" not in step and "textTransition" not in step
                             and re.fullmatch(r"#[A-Za-z_][\w-]*", step["selector"], re.ASCII)
                             and type(prior) is str and re.fullmatch(r"[0-9a-f]{64}", prior)
                             and prior != step["textSha256"])
                if "textTransition" in step:
                    _require(step["textTransition"] is True and "textSha256" in step
                             and "transition" not in step and has_input)
                _require(type(step.get("visible", True)) is bool)
                _require(step.get("transition", True) is True)
                _require("transition" not in step or has_input)
                if "textSha256" in step:
                    digest = step["textSha256"]
                    _require(
                        step.get("visible", True) is True
                        and type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest)
                    )
        elif action in {"keydown", "keyup"}:
            _require(keys == {"key"} and type(step["key"]) is str and step["key"] in _KEYS)
            if action == "keydown":
                _require(pressed is None)
                pressed, start = step["key"], budget
            else:
                _require(pressed == step["key"])
                # Reserve the whole hold once, including any waits or drag.
                _require(budget - start <= _SPLIT_MS, "LIMIT")
                pressed, budget = None, start + _SPLIT_MS
        elif action == "key":
            _require(pressed is None)
            if "settleReadout" in keys:
                limit = "atLimit" in keys
                required = {"key", "settleReadout", "thermalTarget", "stateSha256"}
                if limit:
                    required.add("atLimit")
                _require(numeric_surface is True and thermal is True and not held
                         and not (dial or survey) and touch is None
                         and keys == required
                         and step["settleReadout"] is True
                         and step["key"] in ("ArrowRight", "ArrowLeft")
                         and type(step["thermalTarget"]) is int
                         and 28 <= step["thermalTarget"] <= 92
                         and type(step["stateSha256"]) is str
                         and re.fullmatch("[a-f0-9]{64}", step["stateSha256"])
                         and any(s == {"action": "key", "key": "Tab"} for s in steps[:index]))
                if limit:
                    bound = 28 if step["key"] == "ArrowLeft" else 92
                    claim = dict(action="assert", selector="#reading",
                                 textSha256=hashlib.sha256(str(bound).encode()).hexdigest())
                    _require(step["atLimit"] is True and step["thermalTarget"] == bound
                             and 0 < index < len(steps)-1
                             and steps[index-1] == steps[index+1] == claim)
                budget += 10050
                continue
            if "question" in step:
                budget += 50
                continue
            _require(keys <= {"key", "ms"})
            _require(type(step.get("key")) is str and step["key"] in _KEYS)
            ms = step.get("ms", 50)
            _require(type(ms) is int and 20 <= ms <= 3000)
            budget += ms
        elif action in {"click", "hover"} and keys == {"selector"}:
            _target(step)
        elif action == "up":
            _require(held)
            if keys:
                if "thermalTarget" in keys or "stateSha256" in keys:
                    _require(thermal is True and {"thermalTarget", "stateSha256"} <= keys
                             and type(step["thermalTarget"]) is int
                             and 28 <= step["thermalTarget"] <= 92
                             and type(step["stateSha256"]) is str
                             and re.fullmatch("[a-f0-9]{64}", step["stateSha256"]))
                    keys = keys - {"thermalTarget", "stateSha256"}
                _require(numeric_surface and keys == {"settleReadout"}
                         and step["settleReadout"] is True and pressed is None)
                budget += 10000
            held = False
        else:
            _require(action in {"click", "drag", "move", "down", "wheel"})
            if action == "down":
                held = True
                if "takeover" in keys:
                    keys = keys - {"takeover", "ceiling"}
            expected = {"x", "y"}
            if action == "wheel":
                expected.add("deltaY")
                if "deltaX" in step:
                    expected.add("deltaX")
                dx, dy = step.get("deltaX", 0), step.get("deltaY")
                _require(all(type(n) is int and abs(n) <= 3000 for n in (dx, dy)) and (dx or dy))
            if action == "drag":
                expected |= {"toX", "toY", "ms"}
                _require(type(step.get("ms")) is int and 60 <= step["ms"] <= 6000)
                budget += step["ms"]
            _require(keys == expected)
            for k in keys - {"ms", "deltaX", "deltaY"}:
                _require(type(step[k]) is int and 0 <= step[k] < (w if k in {"x", "toX"} else h))
            if action == "drag":
                _require((step["x"], step["y"]) != (step["toX"], step["toY"]))
    _require(not held and pressed is None)
    _require(not guarded or pinned is not None)
    if parcel:
        # The original two laps retain their budget. Only new, sealed camera
        # holds and at most three extra drags per lap have their own allowance.
        suffix = steps[30:len(steps)//2]
        extra = sum(s.get("sceneMs", 0) + s.get("ms", 0) for s in suffix)
        _require(extra <= 11500 + 3 * 1000 and all(s.get("ms", 0) <= 1000 for s in suffix),
                 "LIMIT")
        budget -= 2 * extra
    _require(budget <= 45000, "LIMIT")
    if extra_thermal:
        import helmet_thermal

        _require(helmet_thermal.supplemental_route(plan))
    elif extra_host:
        _require(all(s["action"] in ("wait", "assert")
                     or (s["action"] == "click" and "selector" in s)
                     or (s["action"] == "key" and ("focus" in s or "question" in s))
                     or (survey and s["action"] == "wheel") for s in steps))
        activation = next((i for i, s in enumerate(steps)
                           if s["action"] == "click" or
                           (s["action"] == "key" and s["key"] != "Tab")), None)
        _require(activation is not None and any(
            s["action"] == "assert" and "textSha256" in s for s in steps[activation+1:]
        ))
    elif extra_grid:
        # Keep the guarded keyboard route separate from click + keyboard play.
        _require(all(s["action"] in ("assert", "wait")
                     or (s["action"] == "click" and "selector" in s)
                     or (s["action"] == "key" and s["key"] in ("Tab", "Space", "Enter"))
                     for s in steps))
        _require(any(s["action"] == "click" or (
            "focus" in s and s["key"] in ("Space", "Enter")
        ) for s in steps) and any(s.get("textTransition") for s in steps))
    return {"width": w, "height": h}, [s.copy() for s in steps]


def valid_scene_wait(sample, step):
    return (type(sample) is dict and set(sample) == {"elapsedMs", "frames"}
            and type(sample["elapsedMs"]) is int and type(sample["frames"]) is int
            and step["sceneMs"] <= sample["elapsedMs"] <= step.get("sceneLimitMs", 20000)
            and step["sceneFrames"] <= sample["frames"] <= 4096)


def validate_plan(plan, *, numeric_surface=False, survey=False, touch=None, dial=False,
                  thermal=False):
    """Check the exact desktop plan without launching a browser or touching the game."""
    _validate(plan, numeric_surface=numeric_surface, survey=survey, touch=touch, dial=dial,
              thermal=thermal)


def cold_limit(step):
    return (step.get("atLimit") is True and step.get("thermalTarget") == 28
            and step.get("key") == "ArrowLeft" and step.get("action") == "key")


def valid_readout_wait(wait, *, thermal=False, matched=False, cold=False):
    if cold:
        if (not matched or type(wait) is not dict or type(wait.get("restMs")) is not int
                or not 0 <= wait["restMs"] <= 9000):
            return False
        wait = {k: v for k, v in wait.items() if k != "restMs"}
    if matched:
        if not thermal or type(wait) is not dict or wait.get("thermalMatched") is not True:
            return False
        wait = {k: v for k, v in wait.items() if k != "thermalMatched"}
    if thermal:
        if type(wait) is not dict or wait.get("snapped") is not True:
            return False
        wait = {k: v for k, v in wait.items() if k != "snapped"}
    return (type(wait) is dict and set(wait) == {"elapsedMs", "quietMs", "frames"}
            and all(type(value) is int for value in wait.values())
            and (500 if cold else 150) <= wait["quietMs"] <= wait["elapsedMs"]
            and wait["elapsedMs"] <= (20000 if matched else 10000)
            and 3 <= wait["frames"] <= 10000)


async def _wait_cooling(evaluate, status, release, *, floor=False, takeover=False, goal=None,
                       ceiling=False):
    """Use only the isolated world's fixed monitor after a verified hot frame."""
    import helmet_cooling

    _require(type(release) is dict and release.get("action") == "up"
             and valid_readout_wait(release.get("readoutWait"), thermal=True, matched=True),
             "COOLING_START")
    before = await status()
    try:
        row = await asyncio.wait_for(
            evaluate(helmet_cooling.expression(floor=floor, takeover=takeover, goal=goal,
                                               ceiling=ceiling),
                     await_promise=True),
            timeout=100 if floor else 40,
        )
    except TimeoutError:
        await status()
        raise _RefusalError("COOLING_TIMEOUT") from None
    after = await status()
    if type(row) is str and row in helmet_cooling.CODES:
        raise _RefusalError(row)
    _require(helmet_cooling.valid(row, floor=floor) is True, "MONITOR")
    _require(all(before[k] == after[k] for k in
                 ("down", "up", "clicks", "presses", "releases", "wheels")), "COOLING_UNSTABLE")
    return row


def _resources(files):
    _require(type(files) is dict and 0 < len(files) <= 4096 and "index.html" in files, "PACKAGE")
    seen, resources, total = set(), {}, 0
    for name, body in files.items():
        _require(type(name) is str and type(body) is bytes, "PACKAGE")
        total += len(body)
        _require(len(body) <= 128_000_000 and total <= _MAX_BYTES, "LIMIT")
        normalized = unicodedata.normalize("NFKC", name).casefold()
        _require(normalized not in seen and 0 < len(name) <= 400, "PACKAGE")
        seen.add(normalized)
        _require(
            all(part and not part.startswith(".") for part in normalized.split("/"))
            and not re.search(r"[\\:#?%\x00-\x1f\x7f]", normalized),
            "PACKAGE",
        )
        kind = _TYPES.get(name.rpartition(".")[2].lower())
        if name == "index.html":
            _require(0 < len(body) <= 16_000_000, "PACKAGE")
            kind = "text/html; charset=utf-8"
        if kind:
            resources[_ORIGIN + name] = (kind, body)
    return resources


# Installed in a Chrome isolated world before any game script. Observe actual browser
# events, never values reported by game code. Refuse editable controls even transiently.
_MONITOR = r"""(()=>{
 let down=0, up=0, moves=0, positions=0, wheels=0, clicks=0, presses=0, releases=0;
 let denied=false, privateInput=false;
 let expectedCode, keyMatched=false, keyStart=null, heldMs=null;
 const output=__OUTPUT_SELECTOR__;
 const fixed=output?'textarea'+output+'[readonly]:not([name],[form],[autocomplete],[type],'
   +'[role],[contenteditable],[data-private],[autofocus])':null;
 const edits=(fixed?'textarea:not('+fixed+')':'textarea')
    +',select,input:not([type=button],[type=range],[type=checkbox],[type=radio]),'
    +'[contenteditable]:not([contenteditable=false]),[role=textbox]';
 const safeOutput=()=>{
    if(!fixed)return true;
    const nodes=document.querySelectorAll(output);
    return nodes.length===1&&nodes[0].matches(fixed)&&!nodes[0].form&&!nodes[0].defaultValue&&
      nodes[0].placeholder.length<=200&&!nodes[0].closest('[data-private]')&&
      document.activeElement!==nodes[0];
 };
 const editable=n=>n?.nodeType===1&&(n.matches(edits)||n.querySelector(edits));
 new MutationObserver(changes=>{
    for(const change of changes){
      if(change.type==='attributes' && editable(change.target))privateInput=true;
      if(fixed&&change.type==='attributes'&&change.target.localName==='textarea')privateInput=true;
      for(const el of change.addedNodes)if(editable(el))privateInput=true;
    }
 }).observe(document,{childList:true,subtree:true,attributes:true,
                      attributeFilter:['type','contenteditable','role','id','readonly','name',
                        'form','autocomplete','data-private','autofocus','placeholder']});
 for(const type of ['paste','copy','cut','beforeinput','focusin']){
    addEventListener(type,e=>{
      if(type!=='focusin'||e.composedPath().some(n=>n?.matches?.(edits+',textarea'))){
        privateInput=true;e.preventDefault()
      }
    },true)
 }
 addEventListener('securitypolicyviolation',()=>{denied=true},true);
 addEventListener('wheel',e=>{if(e.isTrusted)wheels++},true);
 for(const type of ['pointerdown','pointerup','pointermove','click','keydown','keyup']){
   addEventListener(type,e=>{
     if(!e.isTrusted)return;
     if(type==='keydown'){presses++;return}
     if(type==='keyup'){releases++;return}
     if(e.pointerType!=='mouse')return;
     if(type==='pointerdown'&&e.button===0)down++;
     if(type==='pointerup'&&e.button===0)up++;
     if(type==='pointermove'){positions++;if(e.buttons===1)moves++}
     if(type==='click'&&e.button===0)clicks++
   },true)
 }
 globalThis.statusForDesktop=()=>({
   down,up,moves,positions,wheels,clicks,presses,releases,denied,keyMatched,heldMs,
   privateInput:privateInput||!safeOutput()||document.designMode==='on'||
                !!document.querySelector(edits),
   ready:document.readyState==='complete'&&!!document.body
 });
 globalThis.desktopTarget=selector=>{
    const nodes=document.querySelectorAll(selector);
    if(nodes.length>1)return 'AMBIGUOUS';
    const el=nodes[0];
    if(!el||!el.checkVisibility({opacityProperty:true,visibilityProperty:true}))return 'ABSENT';
    const b=el.getBoundingClientRect();
    if(b.width<=0||b.height<=0||b.bottom<=0||b.right<=0||
       b.top>=innerHeight||b.left>=innerWidth)return 'ABSENT';
    return 'VISIBLE'
 }
 // Read only rendered text, in the same isolated world as the visibility check.
 // Neither the text nor its digest crosses back to the host.
 function textTarget(selector){
    if(statusForDesktop().privateInput)return 'PRIVACY';
    const state=desktopTarget(selector);
    if(state!=='VISIBLE')return state;
    const el=document.querySelector(selector);
    const sensitive='input,textarea,select,[role=textbox i],[role=searchbox i],[data-private]';
    if(el.closest(sensitive)||el.querySelector(sensitive)||el.isContentEditable)return 'PRIVACY';
    if(!(el instanceof HTMLElement))return 'TEXT_MISMATCH';
    return el;
 }
 const previousText=new Map(), trustedText=new Set();
 async function textHash(text){
    const raw=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text));
    return Array.from(new Uint8Array(raw),b=>b.toString(16).padStart(2,'0')).join('')
 }
 // Measure in this isolated world only. IntersectionObserver supplies the
 // browser's actual ancestor/viewport clipping, including transformed boxes.
 // Only a digest or a fixed refusal code can cross the CDP boundary.
 globalThis.desktopGeometry=async groups=>{
    const sensitive='input,textarea,select,[role~=textbox i],[role~=searchbox i],[data-private]';
    const privateNode=el=>el&&(el.closest(sensitive)||el.isContentEditable);
    const select=()=>{
      if(statusForDesktop().privateInput||privateNode(document.activeElement))return 'PRIVACY';
      const targets=[];
      for(const [name,count] of groups){
        const nodes=document.querySelectorAll(name);
        if(nodes.length!==count)return 'GEOMETRY_COUNT';
        for(const el of nodes){
          if(privateNode(el)||el.querySelector(sensitive))return 'PRIVACY';
          targets.push(el)
        }
      }
      return targets
    };
    const nodes=select();
    if(typeof nodes==='string')return nodes;
    const entries=await new Promise(resolve=>{
      const observer=new IntersectionObserver(rows=>{
        observer.disconnect();
        resolve(new Map(rows.map(row=>[row.target,row])))
      });
      for(const el of new Set(nodes))observer.observe(el)
    });
    const check=select();
    if(typeof check==='string')return check;
    const rect=r=>[r.x,r.y,r.width,r.height];
    const scroll=el=>[el.clientWidth,el.clientHeight,el.scrollWidth,el.scrollHeight,
                      el.scrollLeft,el.scrollTop];
    const rows=[];
    for(const [i,el] of nodes.entries()){
      const entry=entries.get(el);
      if(!entry||el!==check[i])return 'GEOMETRY_UNSTABLE';
      const b=entry.boundingClientRect;
      const hit=b.width>0&&b.height>0?document.elementFromPoint(b.x+b.width/2,b.y+b.height/2):null;
      if(privateNode(hit))return 'PRIVACY';
      rows.push([rect(b),rect(entry.intersectionRect),entry.isIntersecting,scroll(el),
        el.checkVisibility({opacityProperty:true,visibilityProperty:true}),
        !!hit&&el.contains(hit),document.activeElement===el,el.contains(document.activeElement)])
    }
    return textHash(JSON.stringify([1,groups,innerWidth,innerHeight,scrollX,scrollY,
      scroll(document.scrollingElement||document.documentElement),rows]))
 };
 globalThis.desktopText=async(selector,expected,claim)=>{
    const el=textTarget(selector);
    if(typeof el==='string')return el;
    const text=el.innerText;
    if(await textHash(text)!==expected)return 'TEXT_MISMATCH';
    if(claim!==undefined){
      const old=previousText.get(claim);
      if(!trustedText.has(claim)||!old||old.text===text)return 'TEXT_UNCHANGED';
      if(old.prior){
        if(await textHash(old.text)!==old.prior||old.el.isConnected||
           el.parentElement!==old.parent||!old.parent?.isConnected||
           el.tagName!==old.tag||el.id!==old.id||el.className!==old.cls||
           (old.successor&&old.successor!==el))return 'TEXT_UNCHANGED';
        old.successor=el
      }else if(old.el!==el)return 'TEXT_UNCHANGED'
    }
    if(textTarget(selector)!==el||text!==el.innerText)return 'TEXT_MISMATCH';
    return 'VISIBLE'
 };
 // Evidence of change requires the opposite state before sending the command AND
 // at the first trusted event. Hover, elapsed time and a preexisting screen do not count.
 let expected, pending=[], triggered=new Set();
 const unmet=({selector,visible})=>desktopTarget(selector)===(visible?'ABSENT':'VISIBLE');
 globalThis.armDesktop=(type,items,code)=>{
    expected=type;
    expectedCode=code;
    keyMatched=false;
    pending=items.filter(item=>!item.text&&unmet(item));
    triggered.clear()
    previousText.clear();trustedText.clear();
    for(const {selector,index,text,prior,previous} of items)if(text){
      const el=textTarget(selector);
      if(typeof el!=='string'&&(previous===undefined||el.innerText===String(previous)))
       previousText.set(index,{
        el,text:el.innerText,selector,prior,parent:el.parentElement,
        tag:el.tagName,id:el.id,cls:el.className
      })
    }
 };
 for(const type of ['keydown','keyup','pointerdown','pointermove','pointerup','wheel']){
    addEventListener(type,e=>{
       if(!e.isTrusted||expected!==type)return;
       expected=null;
       if(expectedCode){
         if(e.code!==expectedCode||e.repeat)return;
         if(type==='keydown'){
           if(keyStart!==null)return;
           keyStart=e.timeStamp;
         }else{
           if(keyStart===null)return;
           heldMs=Math.round(e.timeStamp-keyStart);
           keyStart=null;
         }
         keyMatched=true;
       }
       for(const item of pending)if(unmet(item))triggered.add(item.index)
       for(const [index,old] of previousText){
         if(textTarget(old.selector)===old.el&&old.el.innerText===old.text&&
            (!old.prior||(old.parent===old.el.parentElement&&old.cls===old.el.className&&
                          old.id===old.el.id)))trustedText.add(index)
       }
    },true)
 }
 globalThis.desktopTransition=index=>triggered.has(index);
 /*layout-monitor*/
})()"""


def accent_summary(rows, count, trace=False):
    fields = ("marks", "oval", "notices", "overlap", "clipped")
    if trace:
        fields += ("traces",)
    if type(rows) is not list or not rows:
        return None
    for row in rows:
        if (type(row) is not dict or row.keys() != set(fields)
                or any(type(v) is not int or v < 0 for v in row.values())
                or (trace and row["traces"] > 16)
                or not row["oval"] <= row["marks"] <= count
                or not max(row["overlap"], row["clipped"]) <= row["notices"] <= 1):
            return None
    if trace and rows[0]["traces"] != 0:
        return None
    return dict(samples=len(rows), **{k: sum(row[k] for row in rows) for k in fields})


def mount_digest(viewport, steps, frames, *, entry=_SUBDIRECTORY + "index.html",
                 bootstrap=False, fragment=None):
    """Bind the observed mount to the input plan and exact ordered frame hashes."""
    parts = [entry, viewport, steps, frames]
    if bootstrap:
        parts.append("bootstrap-replace-v1")
    if fragment is not None:
        from helmet_bootstrap import valid_fragment

        _require(bootstrap is True and valid_fragment(fragment))
        parts.extend(["bootstrap-fragment-v1", fragment])
    payload = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _book_scope(plan, names):
    """Return separate frame storage and cancellation privileges after reconstruction."""
    if len(names) == 34:
        from helmet_finale_plan import validate_view
    elif len(names) == 28:
        from helmet_orbit_plan import validate_view
    else:
        from helmet_book_plan import validate_view

    try:
        validate_view(plan, names)
    except ValueError:
        raise _RefusalError("INPUT") from None
    large = len(names) in (28, 34) and (plan["width"], plan["height"]) == (1920, 1080)
    # validate_view rebuilt every step, including the Escape and release in
    # the only 60-step finale. The 60-step orbit has a different archive.
    cancel = len(names) == 34 and len(plan["steps"]) == 60
    return large, cancel


def _check_book_view(plan, names):
    return _book_scope(plan, names)[0]


def _book_observation(resources, viewport, steps, evidence, subdirectory, location):
    # The mount is a browser alias. Only the original root-level package
    # resources may participate in either the time or the byte allowance.
    _require(evidence is True and subdirectory is True
             and all(url.startswith(_ORIGIN) for url in resources))
    large, cancel = _book_scope(dict(viewport, steps=steps, subdirectory=True),
                                [url.removeprefix(_ORIGIN) for url in resources])
    if location is not None:
        if large:
            location["_large_orbit"] = True
        if cancel:
            location["_finale_cancel"] = True
    return large


def _book_capture(location):
    return location is not None and (location.get("_large_orbit") is True
                                     or location.get("_finale_cancel") is True)


class _FrameBudget:
    """Count every screenshot. Only a validated book view can intern equal PNG bytes."""

    def __init__(self, viewport, *, book, large_orbit=False):
        if large_orbit:
            _require(book is True and (viewport["width"], viewport["height"]) == (1920, 1080))
        self.large_orbit = large_orbit
        self.viewport = viewport
        self.total = self.distinct = 0
        self.pool = {} if book else None

    def retain(self, data):
        size = len(data)
        _require((not self.large_orbit or type(data) is bytes)
                 and data.startswith(b"\x89PNG\r\n\x1a\n"),
                 "ORBIT_FRAME_FORMAT" if self.large_orbit else "SCREENSHOT")
        _require(size <= 9 * 1024**2, "ORBIT_FRAME_SIZE" if self.large_orbit else "SCREENSHOT")
        _require(int.from_bytes(data[16:20]) == self.viewport["width"]
                 and int.from_bytes(data[20:24]) == self.viewport["height"],
                 "ORBIT_FRAME_VIEW" if self.large_orbit else "SCREENSHOT")
        self.total += size
        if self.pool is None:
            _require(self.total <= 96 * 1024**2, "SCREENSHOT")
            return data
        _require(type(data) is bytes and self.total <= 192 * 1024**2,
                 "ORBIT_FRAME_TOTAL" if self.large_orbit else "SCREENSHOT")
        # bytes keys compare the entire payload, even on a hash collision.
        previous = self.pool.get(data)
        if previous is not None:
            return previous
        self.distinct += size
        if self.large_orbit:
            _require(self.distinct <= 160 * 1024**2, "ORBIT_FRAME_DISTINCT")
        else:
            _require(self.distinct <= 96 * 1024**2, "SCREENSHOT")
        self.pool[data] = data
        return data


async def _capture_png(page, mask, surface, location, index):
    """Track only exceptions from the actual screenshot, never an input or its result."""
    limit = 30000 if _book_capture(location) else (20000 if surface else 15000)
    try:
        return await page.screenshot(
            type="png", full_page=False, scale="css", timeout=limit,
            mask=mask, mask_color="#222222",
        )
    except (asyncio.CancelledError, Exception) as exc:
        if location is not None:
            # Match by identity after context and browser teardown. Discard the
            # private marker even if another exception supersedes this one.
            location["_capture"] = (index, exc)
        raise


def _capture_source(exc, cause):
    if type(exc) is TimeoutError and isinstance(cause, asyncio.CancelledError):
        return "VIEW" if exc.__cause__ is cause else None
    if exc is cause and type(exc).__name__ == "TimeoutError":
        from playwright.async_api import TimeoutError as FrameTimeout

        if type(exc) is FrameTimeout:
            return "FRAME"
    return None


def _art_timeout(location, phase, exc):
    step = location.get("_art_step", 0)
    row = dict(ok=False, code="ART_TIMEOUT", failedStep=step, failedPhase=phase)
    capture = location.pop("_capture", None)
    if (_book_capture(location) and phase == "CAPTURE"
            and capture is not None and capture[0] == step):
        source = _capture_source(exc, capture[1])
        if source is not None:
            row["timeoutSource"] = source
    return row


LAP_LIMIT_MS = 180_000


def lap_budget(plan):
    """Called after scene_route validated the entire sealed step sequence."""
    return 240_000 if any("sceneLimitMs" in s for s in plan["steps"]) else LAP_LIMIT_MS


def lap_marker(plans):
    limits = [lap_budget(plan) for plan in plans]
    return limits if max(limits) > LAP_LIMIT_MS else LAP_LIMIT_MS


def compact_laps(plan, touch):
    """A time extension is available only for the sealed, replayed two-timer path."""
    if (type(touch) is not dict or "forward" not in touch
            or type(touch.get("transition")) is not dict or "cook" not in touch["transition"]
            or len(plan["steps"]) != 2 * timed_lap_steps(touch["transition"]) + 1):
        return False
    validate_plan(plan, touch=touch)
    inline, _ = scene_route(plan, touch["transition"])
    return len(inline) == 18


def _check_first_lap(steps, transition, results, frames, rows):
    """Check the entire observed prefix before permitting the single real restart."""
    import helmet_stage

    size = timed_lap_steps(transition)
    _require(len(steps) == 2 * size + 1 and len(results) == size
             and len(frames) == len(rows) == size + 1
             and all(frames) and steps[size] == dict(action="click", selector="#restart"),
             "MONITOR")
    try:
        helmet_stage.check_rows(rows, steps[:size], True, transition=transition, complete=False)
    except ValueError:
        raise _RefusalError("SURFACE_FRAME") from None
    end = rows[-1]
    stages = helmet_stage.transition_stages(transition)
    _require(end["round"] == 1 and end["hits"] == len(stages) - 1 and end["stage"] == stages[-1]
             and end["transitioned"] and end["ready"] and end["pixels"]["nonUniform"],
             "SURFACE_FRAME")
    for i, result in enumerate(results):
        step = steps[i]
        _require(result.get("action") == step["action"]
                 and result.get("changed") is (frames[i] != frames[i+1]), "MONITOR")
        if step["action"] == "assert":
            _require(result.get("textMatched") is True and type(result.get("transition")) is bool,
                     "MONITOR")
            if "sceneFrames" in step:
                sample = dict(elapsedMs=result.get("observedMs"),
                              frames=result.get("observedFrames"))
                _require(valid_scene_wait(sample, step), "MONITOR")
        elif rows[i+1]["changed"] and rows[i+1]["hits"] in _INLINE_COOK_HITS:
            _require(all(result.get(k) is True for k in
                         ("inlineReading", "textMatched", "textTransition")), "MONITOR")
    return lap_floor(results, end, steps[:size])


def lap_floor(results, end, sealed_steps):
    # Each drag finishes before its release starts a timer. The subsequent
    # input settle can overlap that timer and must not be added a second time.
    drag_ms = sum(s["ms"] for s in sealed_steps if s["action"] == "drag")
    return (drag_ms + sum(r.get("observedMs", 0) for r in results)
            + end["washMs"] + end["cookMs"] + end.get("pourMs", 0))


class _LapClock:
    """One monotonic deadline, advanced exactly once, without banking unused time."""

    def __init__(self, milliseconds=LAP_LIMIT_MS):
        _require(type(milliseconds) is int and milliseconds in (LAP_LIMIT_MS, 240_000))
        self.seconds = milliseconds / 1000
        self.now = asyncio.get_running_loop().time
        self.start = self.now()
        self.boundary = None
        self.limit = asyncio.timeout_at(self.start + self.seconds)

    def current(self):
        now = self.now()
        _require(not self.limit.expired() and now < self.limit.when(), "CANVAS_LAP_TIMEOUT")
        return now

    def remaining(self):
        return max(0, self.start + 2*self.seconds - self.now())

    def split(self, minimum_ms):
        _require(self.boundary is None, "MONITOR")
        now = self.current()
        _require(int((now-self.start)*1000) >= minimum_ms, "MONITOR")
        self.boundary = now
        self.limit.reschedule(min(self.start + 2*self.seconds, self.boundary + self.seconds))

    def elapsed(self):
        _require(self.boundary is not None, "MONITOR")
        return [int((self.boundary-self.start)*1000), int((self.current()-self.boundary)*1000)]


async def _observe(
    browser, resources, viewport, steps, masked=None, *, evidence=False, geometry=None,
    readability=None, grid_layout=False, accents=None, surface=None, timing=None, location=None,
    subdirectory=False, bootstrap_replace=False, fragment=None, survey=False, transfers=None,
    laps=None, workshop=False, artwork=False,
):
    def progress(stage):
        if timing is not None:
            timing[0] = stage

    progress("CONTEXT")
    book = artwork is True and _ORIGIN + "maoe-book.js" in resources
    large_orbit = book and _book_observation(resources, viewport, steps, evidence,
                                             subdirectory, location)
    budget = _FrameBudget(viewport, book=book, large_orbit=large_orbit)
    _require(fragment is None or bootstrap_replace is True)
    _require(not bootstrap_replace or (subdirectory and surface is None and accents is None
                                      and readability is None and masked is None))
    entry = _SUBDIRECTORY + "index.html" if subdirectory else _ENTRY
    # Reuse the engine's script-hash CSP, denied-API guard and permissions policy.
    utility = Path(__file__).resolve().with_name("engineering_ui.py")
    info = utility.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "RUNNER")
    engine = runpy.run_path(str(utility))
    headers = engine["headers"](resources[_ENTRY][1].decode("utf-8-sig"))
    headers["Content-Security-Policy"] += (
        "; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:"
        "; object-src 'none'; manifest-src 'self'"
    )
    ctx = await browser.new_context(
        viewport=viewport, screen=viewport, device_scale_factor=1, is_mobile=False, has_touch=False,
        offline=True, service_workers="block", accept_downloads=False, permissions=[],
        bypass_csp=False, locale="zh-CN", timezone_id="UTC",
    )
    loop = asyncio.get_running_loop()
    problem = world = None
    loaded = False
    pending = set()
    last = loop.time()
    traffic = requests = 0

    def deny(*_, code="POLICY_REQUEST"):
        nonlocal problem
        # Aborting an escaped request also raises requestfailed. Retain its specific cause.
        if not subdirectory or not problem:
            problem = code if subdirectory else "POLICY"

    def error(item, *, console=False):
        nonlocal problem
        if problem:
            return
        problem = "SCRIPT"
        if surface is not None:
            from helmet_stage import script_issue

            problem = script_issue(item.text if console else str(item), console=console)

    async def dialog(box):
        deny(code="POLICY_DIALOG")
        await box.dismiss()

    async def socket(ws):
        deny(code="POLICY_SOCKET")
        await ws.close()

    async def intercept(route):
        nonlocal loaded, requests, traffic, problem
        req = route.request
        addr = req.url.partition("?")[0].partition("#")[0]
        requests += 1
        if subdirectory and addr.startswith(_ORIGIN):
            # Check the literal mount (including its trailing slash) before URL decoding.
            # Only then translate to the existing in-memory package keys. No root fallback.
            if not addr.startswith(_SUBDIRECTORY):
                problem = problem or "SUBDIRECTORY_ESCAPE"
                await route.abort()
                return
            addr = _ORIGIN + addr[len(_SUBDIRECTORY):]
        if addr.startswith(_ORIGIN) and not re.search(r"%(?:2f|5c)", addr, re.I):
            addr = unquote(addr)
        if req.method == "GET" and addr in resources and requests <= 8192:
            mime, body = resources[addr]
            traffic += len(body)
            if traffic <= 2 * _MAX_BYTES:
                if not loaded and req.url == entry and req.resource_type == "document":
                    loaded = True
                    await route.fulfill(content_type=mime, headers=headers, body=body)
                    return
                if loaded and addr != _ENTRY and req.resource_type in {
                    "script", "stylesheet", "font", "image", "media", "fetch", "xhr", "manifest",
                }:
                    await route.fulfill(
                        content_type=mime, body=body,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
                    )
                    return
        deny(code="POLICY_RESOURCE" if addr.startswith(_ORIGIN) else "POLICY_EXTERNAL")
        await route.abort()

    def finished(req):
        nonlocal last
        last = loop.time()
        pending.discard(req)

    def created(event):
        nonlocal world
        context = event["context"]
        if context.get("name") == "maoe-desktop":
            world = context["id"]

    async def evaluate(expr, *, await_promise=False):
        _require(world is not None, "MONITOR")
        response = await session.send(
            "Runtime.evaluate", {
                "contextId": world, "expression": expr, "returnByValue": True,
                "awaitPromise": await_promise,
            }
        )
        _require("exceptionDetails" not in response, "MONITOR")
        return response["result"].get("value")

    async def refusal():
        nonlocal problem
        if subdirectory:
            from helmet_policy import CODES

            cause = await evaluate("desktopDenial()")
            if problem in {None, "SCRIPT", "POLICY_REQUEST"}:
                problem = cause if type(cause) is str and cause in CODES else "POLICY_GUARD"
        raise _RefusalError(problem or "POLICY")

    async def status():
        _require(loaded and page.url.split("#", 1)[0] == entry,
                 "POLICY_ENTRY" if subdirectory else "POLICY")
        allowed = await page.evaluate("window.__maoeDenied === false") is True
        _require(subdirectory or allowed, "POLICY")
        state = await evaluate("!desktopBootRejected() && statusForDesktop()"
                               if bootstrap_replace else "statusForDesktop()")
        if not allowed or type(state) is not dict or state.get("denied") is not False:
            await refusal()
        _require(state["privateInput"] is False, "PRIVACY")
        _require(not problem, problem)
        _require(state["ready"], "LOAD")
        return state

    async def settle():
        start = loop.time()
        while pending or loop.time() - max(last, start) < 0.18:
            if problem:
                await status()
            _require(loop.time() - start < 4, "UNSTABLE")
            await asyncio.sleep(0.04)
        return await status()

    async def target(step, claim=None):
        limit = loop.time() + (step.get("ms", 3000) / 1000 if step["action"] == "wait" else 0)
        expected = "VISIBLE" if step.get("visible", True) else "ABSENT"
        selector = json.dumps(step["selector"])
        while True:
            if "textSha256" in step:
                digest = json.dumps(step["textSha256"])
                changed = step.get("textTransition") or "replacedFromSha256" in step
                arg = f",{claim}" if claim is not None and changed else ""
                state = await evaluate(f"desktopText({selector},{digest}{arg})", await_promise=True)
                _require(state != "PRIVACY", "PRIVACY")
                _require(state != "TEXT_UNCHANGED", "TEXT_UNCHANGED")
                _require(state != "TEXT_MISMATCH", "TEXT_MISMATCH")
            else:
                state = await evaluate(f"desktopTarget({selector})")
            _require(state != "AMBIGUOUS", "AMBIGUOUS")
            if state == expected:
                return
            failure = {"wait": "WAIT_TIMEOUT", "assert": "ASSERTION"}
            _require(loop.time() < limit, failure.get(step["action"], "TARGET"))
            await asyncio.sleep(0.05)
            await status()

    input_phase = None
    resume_press = False
    if artwork and _ORIGIN + "heating.js" in resources:
        from helmet_heating import route as heating_route

        resume_press = steps == heating_route(viewport["width"], viewport["height"],
                                              "resume")["steps"]

    async def release_second(offset):
        # Both routes require a decoded second image and the corresponding
        # readout. Only the new combined route defers its first screenshot.
        await target(steps[offset])
        await target(steps[offset+2])
        await page.mouse.up()

    async def act(step, before, index):
        nonlocal input_phase
        action = step["action"]
        if action == "key":
            if "settleReadout" in step:
                limit = json.dumps(step.get("atLimit", False))
                _require(await evaluate(
                    f'desktopArmArrow({json.dumps(step["key"])},{step["thermalTarget"]},{limit})'
                ) is True, "SURFACE_UNSTABLE")
            if "question" in step:
                _require(survey and await evaluate(
                    f'armDeck({json.dumps(step["key"])},{step["question"]})'
                ) is True, "DECK_KEY")
            if "focus" in step:
                following = steps[index+1:index+3]
                advance = survey and step["key"] == "Enter" and step["focus"] == "#next" and (
                    len(following) == 2 and
                    {s.get("selector") for s in following} == {"#counter", "#prompt"} and
                    all(s["action"] == "assert" and "textSha256" in s for s in following)
                )
                destination = (transfers or {}).get(index)
                arm = (f'armButtonKey({json.dumps(step["key"])},{json.dumps(step["focus"])},'
                       f'{json.dumps(advance)},{json.dumps(destination)})')
                _require(await evaluate(arm) is True, "FOCUS")
            await page.keyboard.press(step["key"], delay=step.get("ms", 50))
        elif action == "keydown":
            await page.keyboard.down(step["key"])
        elif action == "keyup":
            await page.keyboard.up(step["key"])
        elif action == "hover":
            await target(step)
            await page.locator("css=" + step["selector"]).hover()
        elif action in {"down", "move", "wheel"}:
            await page.mouse.move(step["x"], step["y"])
            if action == "down":
                if step.get("airStart") is True:
                    from helmet_airpress import ARM

                    _require(artwork and index == 2 and await evaluate(ARM) is True, "MONITOR")
                    await page.keyboard.press("Space", delay=60)
                    flying = await evaluate("waitAirLaunch()", await_promise=True)
                    state = await status()
                    _require(state["presses"] == before["presses"] + 1
                             and state["releases"] == before["releases"] + 1, "ACTION")
                    _require(flying is True, "AIR_LAUNCH")
                if step.get("takeover") is True:
                    arm = f'globalThis.desktopCoolingTakeover?.("arm",{step["x"]},{step["y"]})'
                    _require(await evaluate(arm) is True, "COOLING_UNSTABLE")
                await page.mouse.down()
                if step.get("airStart") is True:
                    accepted = await evaluate("airPressSample()")
                    await status()
                    _require(accepted is True, "AIR_PRESS")
            elif action == "wheel":
                await page.mouse.wheel(step.get("deltaX", 0), step["deltaY"])
        elif action == "up":
            if resume_press and index == 3:
                await release_second(4)
            else:
                await page.mouse.up()
        elif action == "click":
            if step.get("holdSecond") is True:
                _require(artwork is True and index == 2, "MONITOR")
                await page.mouse.move(step["x"], step["y"])
                input_phase = "DISPATCH"
                await page.mouse.down()
                await release_second(3)
            elif "selector" in step:
                await target(step)
                input_phase = "DISPATCH"
                await page.locator("css=" + step["selector"]).click()
            else:
                input_phase = "DISPATCH"
                await page.mouse.click(step["x"], step["y"])
        elif action == "drag":
            x, y = step["x"], step["y"]
            input_phase = "DISPATCH"
            await page.mouse.move(x, y)
            await page.mouse.down()
            start = loop.time()
            count = min(60, max(3, step["ms"] // 25))
            for i in range(1, count + 1):
                ratio = i / count
                await asyncio.sleep(max(0, start + step["ms"] * ratio / 1000 - loop.time()))
                _require(not problem, problem)
                await page.mouse.move(
                    x + (step["toX"] - x) * ratio, y + (step["toY"] - y) * ratio
                )
            await page.mouse.up()
        else:
            await target(step)
            return
        input_phase = "SETTLE"
        after = await settle()
        if step.get("airStart") is True:
            _require(after["up"] == before["up"] and after["presses"] == before["presses"]+1
                     and after["releases"] == before["releases"]+1, "ACTION")
        if resume_press and index == 3:
            await target(steps[6])
        if step.get("holdSecond") is True:
            await target(steps[5])
        if "question" in step:
            _require(await evaluate("checkDeck(false)") is True, "DECK_KEY")
        if "focus" in step:
            _require(await evaluate("buttonKeyObserved(false)") is True, "FOCUS")
        if action in {"keydown", "keyup"}:
            _require(
                after["keyMatched"] is True
                and after["presses"] - before["presses"] == int(action == "keydown")
                and after["releases"] - before["releases"] == int(action == "keyup"),
                "ACTION",
            )
            if action == "keyup":
                _require(0 < after["heldMs"] <= _SPLIT_MS, "KEY_TIMEOUT")
            return after
        if action in {"move", "hover"}:
            metric = "moves" if before["down"] > before["up"] else "positions"
            _require(after[metric] > before[metric], "ACTION")
            return
        fields = {
            "key": ("presses", "releases"), "down": ("down",), "up": ("up",),
            "wheel": ("wheels",),
        }.get(action, ("down", "up"))
        _require(all(after[k] == before[k] + 1 for k in fields), "ACTION")
        if action == "drag":
            _require(after["moves"] > before["moves"], "ACTION")
        if action == "click":
            _require(after["clicks"] == before["clicks"] + 1, "ACTION")

    frames = []
    samples = []
    surface_rows = []
    work_rows = []
    if workshop:
        import helmet_workshop_route as route
        import helmet_workshop_watch as watch

        work_plan = dict(viewport, steps=steps, subdirectory=subdirectory)
        work_context = route.context(work_plan)
        work_modes = route.modes(work_plan)

    async def watch_workshop(mode):
        try:
            row = await asyncio.wait_for(
                evaluate(watch.expression(mode, context=work_context), await_promise=True),
                timeout={"sample": 6, "travel": watch.travel_ms(work_context)/1000+2,
                         "work": 8}[mode],
            )
        except TimeoutError:
            raise _RefusalError("WORKSHOP_TIMEOUT") from None
        await status()
        if type(row) is str and row in _WORKSHOP_WATCH_FAILURES:
            raise _RefusalError(row)
        _require(watch.valid(row, mode, context=work_context), "MONITOR")
        return row

    touch = surface is not None and "forward" in surface
    monitor_args = json.dumps(touch)
    inline, schedule = {}, {}
    if touch and "transition" in surface:
        from helmet_stage import transition_stages

        transition = surface["transition"]
        monitor_args += "," + json.dumps(transition_stages(transition))
        if "wash" in transition or any("sceneFrames" in s for s in steps):
            inline, schedule = scene_route(dict(viewport, steps=steps), transition)

    async def measure():
        rows = await evaluate(
            f"desktopReadability({json.dumps(readability)}, {json.dumps(grid_layout)})",
            await_promise=True,
        )
        for code in ("PRIVACY", "READABILITY_COUNT", "READABILITY_UNSTABLE",
                     "READABILITY_START", "READABILITY_INTERSECTION", "READABILITY_REPLACED",
                     "READABILITY_TIMEOUT", "READABILITY_INCOMPLETE",
                     "READABILITY_FONT", "READABILITY_MOVING", "READABILITY_CAPTURE"):
            _require(rows != code, code)
        _require(valid_readability(rows, readability), "MONITOR")
        return rows

    async def geometry_hash():
        groups = json.dumps(sorted(geometry.items()))
        value = await evaluate(f"desktopGeometry({groups})", await_promise=True)
        for code in ("PRIVACY", "GEOMETRY_COUNT", "GEOMETRY_UNSTABLE"):
            _require(value != code, code)
        _require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "MONITOR")
        return value

    async def capture(index=0, *, settle_readout=False):
        progress("BEFORE_CAPTURE")
        # The isolated monitor watches this output through the one native PNG.
        args = monitor_args + (",true" if index-1 in inline else "")
        await status()
        wait = None
        match_args = None
        if accents is not None:
            sample = await evaluate(
                f"desktopAccents({json.dumps(readability)}, {json.dumps(accents)}, "
                f"{json.dumps(not samples)})"
            )
            _require(sample != "PRIVACY", "PRIVACY")
            samples.append(sample)
            _require(accent_summary(samples, readability[5][1], "trace" in accents)
                     is not None, "ACCENT_SCOPE")
        if settle_readout:
            _require(surface is not None and not touch, "INPUT")
            thermal = "thermal" in surface
            poll = "desktopSettleReadout(true)" if thermal else "desktopSettleReadout()"
            detail = False
            if "thermalTarget" in steps[index-1]:
                target = steps[index-1]
                detail = target["action"] == "up" or target.get("atLimit") is True
                match_args = str(target["thermalTarget"]) + "," + json.dumps(target["stateSha256"])
                key = "," + json.dumps(target["key"]) if target["action"] == "key" else ""
                poll = f"desktopSettleReadout(true,{match_args}{key})"
            progress("SETTLE_READOUT")
            try:
                sample = await asyncio.wait_for(
                    evaluate(poll, await_promise=True), timeout=20.5 if match_args else 10.5
                )
            except TimeoutError:
                await status()
                if detail:
                    raise _ReadoutTimeoutError("SETTLE_EVALUATE") from None
                raise _RefusalError("READOUT_TIMEOUT") from None
            await status()
            if detail and type(sample) is str and sample in READOUT_PHASES:
                raise _ReadoutTimeoutError(sample)
            for failure in ("PRIVACY", "READOUT_LAYOUT", "SURFACE_UNSTABLE", "READOUT_TIMEOUT"):
                _require(sample != failure, failure)
            _require(type(sample) is dict and set(sample) == {"state", "wait"}
                     and valid_readout_wait(sample["wait"], thermal=thermal,
                                            cold=cold_limit(steps[index-1]),
                                            matched=match_args is not None), "MONITOR")
            state, wait = sample["state"], sample["wait"]
            _require(type(state) is dict and state.get("ready") is True, "SURFACE_UNSTABLE")
        elif surface is not None:
            state = await evaluate(f"desktopSurface(false,{args})")
            for failure in ("PRIVACY", "READOUT_LAYOUT", "SURFACE_UNSTABLE"):
                _require(state != failure, failure)
        if workshop:
            # Movement waits depend solely on the approved route. Checking the
            # cumulative counters before each shot also stops a missed pick
            # before the next real pointer action.
            sample = await watch_workshop(work_modes[index])
            try:
                route.verify(work_plan, [*work_rows, sample], complete=index == len(steps))
            except ValueError:
                raise _RefusalError("WORKSHOP_ROUTE") from None
        mask = [page.locator("textarea")] if masked else []
        progress("CAPTURE")
        track = _book_capture(location) or (evidence is True and touch and "transition" in surface)
        data = await _capture_png(page, mask, surface, location if track else None, index)
        progress("AFTER_CAPTURE")
        data = budget.retain(data)
        await status()
        if surface is not None:
            from helmet_stage import record

            stable = await evaluate(f"desktopSurface(true,{args})")
            _require(stable != "PRIVACY", "PRIVACY")
            _require(stable != "READOUT_LAYOUT", "READOUT_LAYOUT")
            _require(stable != "READOUT_CHANGED", "READOUT_CHANGED")
            _require(stable is True, "SURFACE_UNSTABLE")
            if match_args is not None:
                matched = await evaluate(f"desktopThermalMatched({match_args})",
                                         await_promise=True)
                await status()
                _require(matched is True, "READOUT_CHANGED")
            try:
                surface_rows.append(record(state, surface, viewport, data, touch))
            except ValueError:
                raise _RefusalError("SURFACE_FRAME") from None
        if workshop:
            stable = await watch_workshop("sample")
            _require({**sample, "elapsedMs": 0, "frames": 0} == stable, "WORKSHOP_UNSTABLE")
            work_rows.append(sample)
        frames.append(data)
        return wait

    try:
        await ctx.route("**/*", intercept)
        await ctx.route_web_socket("**/*", socket)
        guard = engine["GUARD"]
        if bootstrap_replace:
            import helmet_bootstrap

            guard = helmet_bootstrap.guard(guard, entry, fragment)
        await ctx.add_init_script(script=guard)
        page = await ctx.new_page()
        ctx.on("page", lambda _: deny(code="POLICY_WINDOW"))
        for event in ("popup", "download", "filechooser", "frameattached", "worker"):
            page.on(event, lambda _, event=event: deny(code="POLICY_" + event.upper()))
        page.on("dialog", dialog)
        page.on("pageerror", error)
        page.on("console", lambda msg: error(msg, console=True) if msg.type == "error" else None)
        page.on("request", lambda request: pending.add(request))
        page.on("requestfinished", finished)
        page.on("requestfailed", deny)
        session = await ctx.new_cdp_session(page)
        session.on("Runtime.executionContextCreated", created)
        await session.send("Page.enable")
        await session.send("Runtime.enable")
        script = _MONITOR.replace("__OUTPUT_SELECTOR__", json.dumps(masked))
        if survey and any("question" in step for step in steps):
            from helmet_survey import SHORTCUT_MONITOR

            script += "\n" + SHORTCUT_MONITOR
        if survey and any(step["action"] == "wheel" for step in steps):
            from helmet_survey import story_monitor

            script += "\n" + story_monitor(resources[_ORIGIN + "maoe-data.js"][1], steps)
        if any("focus" in step for step in steps):
            from helmet_focus import MONITOR as FOCUS

            script += "\n" + FOCUS
        if bootstrap_replace:
            script += "\n" + helmet_bootstrap.monitor(fragment)
        if subdirectory:
            from helmet_policy import MONITOR as POLICY

            script += "\n" + POLICY
        if readability is not None:
            from helmet_readability import MONITOR

            script = script.replace("/*layout-monitor*/", MONITOR)
        if accents is not None:
            from helmet_accents import MONITOR as ACCENTS

            script += "\n" + ACCENTS
        if surface is not None:
            from helmet_stage import MONITOR as STAGE

            script += "\n" + STAGE
        await session.send("Page.addScriptToEvaluateOnNewDocument", {
            "source": script,
            "worldName": "maoe-desktop",
        })
        progress("LOAD")
        page.set_default_timeout(10000 if surface or workshop or artwork else 2200)
        await page.goto(entry, wait_until="load",
                        timeout=30000 if surface or workshop or artwork else 15000)
        progress("READY")
        await settle()
        if bootstrap_replace:
            _require(await page.evaluate("window.__maoeBootObserved === true") is True
                     and await evaluate("desktopBootObserved()") is True, "BOOTSTRAP_MISSING")
            if fragment is not None:
                _require(page.url == entry + fragment, "POLICY_ENTRY")
        if geometry is not None:
            initial_geometry = await geometry_hash()
        if readability is not None:
            initial_readability = await measure()
        await capture()
        if readability is not None:
            _require(initial_readability == await measure(), "READABILITY_UNSTABLE")
        if geometry is not None:
            _require(initial_geometry == await geometry_hash(), "GEOMETRY_UNSTABLE")
        results = []
        failed = None
        phase = "CHECK"

        async def await_effect(round_number, hit):
            method, after = {8: ("desktopWash", "prep"), 15: ("desktopCook", "drain"),
                             27: ("desktopPour", None)}[hit]
            final = "false" if after in surface["transition"] else "true"
            query = f"{method}({round_number},{final})"
            while True:
                await status()
                state = await evaluate(query)
                if state == "complete":
                    return
                _require(state == "waiting", "SURFACE_UNSTABLE")
                await asyncio.sleep(0.05)

        resume_base = None

        async def perform(i, step):
            nonlocal phase, input_phase, resume_base
            if artwork:
                location["_art_step"] = i+1
            input_phase = "ARM"
            progress("INPUT" if step["action"] not in {"wait", "assert", "cool"} else "CLAIM")
            phase = "CHECK"
            action = step["action"]
            count = inline.get(i)
            if count is not None:
                reading = dict(action="assert", selector="#reading", visible=True,
                               textSha256=hashlib.sha256(str(count).encode()).hexdigest(),
                               textTransition=True)
            if action not in {"assert", "wait", "cool"}:
                event = {
                    "key": "keydown", "keydown": "keydown", "keyup": "keyup",
                    "up": "pointerup", "wheel": "wheel",
                    "move": "pointermove", "hover": "pointermove",
                }.get(action, "pointerdown")
                following = []
                if count is not None:
                    following.append(dict(index=i, selector="#reading", visible=True,
                                          text=True, previous=count-1))
                for j in range(i + 1, len(steps)):
                    claim = steps[j]
                    if claim["action"] == "wait":
                        continue
                    if claim["action"] != "assert":
                        break
                    following.append({
                        "index": j, "selector": claim["selector"],
                        "visible": claim.get("visible", True),
                        "text": claim.get("textTransition", False) or "replacedFromSha256" in claim,
                        "prior": claim.get("replacedFromSha256"),
                    })
                code = None
                if action in {"keydown", "keyup"}:
                    code = _SPLIT_CODES.get(step["key"], step["key"])
                await evaluate(
                    f"armDesktop({json.dumps(event)}, {json.dumps(following)}, {json.dumps(code)})"
                )
            story = survey and action == "wheel"
            if story:
                _require(await evaluate(f'armStory({i-54},{step["x"]},{step["y"]})') is True,
                         "STORY_TARGET")
            input_phase = "CHECK"
            takeover = step.get("takeover") is True
            if action == "cool" or takeover:
                from helmet_stage import cooling_hit

                _require(cooling_hit(steps, i, surface_rows), "COOLING_START")
                cooling_wait = await _wait_cooling(
                    evaluate, status, results[-1], floor=step.get("floor", False),
                    takeover=takeover, goal=steps[i-1]["thermalTarget"] if takeover else None,
                    ceiling=step.get("ceiling", False),
                )
            if action != "cool":
                observed = await act(step, await status(), i)
            if story:
                _require(await evaluate("storyPosition(false)") is True, "STORY_POSITION")
            lap, hit = schedule.get(i, (0, 0))
            if hit in (8, 15, 27):
                label, deadline = {8: ("WASH", 7), 15: ("COOK", 6.5), 27: ("POUR", 5.6)}[hit]
                progress(label)
                try:
                    await asyncio.wait_for(await_effect(lap, hit), deadline)
                except TimeoutError:
                    reason = "CANVAS_" + label + "_TIMEOUT"
                    raise _RefusalError(problem or reason) from None
            hold = step.get("sceneMs", step.get("observeMs"))
            if "sceneFrames" in step:
                # The sealed plan has two equal laps separated by one restart.
                # Observe browser scheduling only. Do not infer where the camera is.
                progress("SCENE")
                scene_limit = step.get("sceneLimitMs", 20000)
                args = (lap, hit, hold, step["sceneFrames"], scene_limit)
                try:
                    sample = await asyncio.wait_for(
                        evaluate(f"desktopSceneWait(...{json.dumps(args)})", await_promise=True),
                        timeout=scene_limit/1000 + 0.5,
                    )
                except TimeoutError:
                    raise _RefusalError(problem or "CANVAS_SCENE_TIMEOUT") from None
                await status()
                for reason in ("SURFACE_UNSTABLE", "PRIVACY", "CANVAS_SCENE_TIMEOUT"):
                    _require(sample != reason, reason)
                _require(valid_scene_wait(sample, step), "MONITOR")
                elapsed = sample["elapsedMs"]
                await target(step, i)
            elif hold is not None:
                # The bound readout must match before the pause, at acquisition
                # and after capture. Elapsed time alone cannot certify camera rest.
                progress("OBSERVE")
                start = loop.time()
                deadline = start + hold / 1000
                while loop.time() < deadline:
                    await asyncio.sleep(max(0, deadline - loop.time()))
                elapsed = int((loop.time() - start) * 1000)
                _require(hold <= elapsed <= hold + 3000, "CANVAS_OBSERVE_TIMEOUT")
                await status()
                await target(step, i)
            # Pin the replacement itself on both sides of the screenshot.
            if "replacedFromSha256" in step:
                await target(step, i)
            if count is not None:
                input_phase = phase = "INLINE_BEFORE"
                await target(reading, i)
            phase = "CAPTURE"
            floor = action == "cool" and step.get("floor") is True
            if floor:
                _require(await evaluate("globalThis.desktopCoolingFloor?.(false)") is True,
                         "COOLING_UNSTABLE")
            if takeover:
                # The native down freezes a relative setpoint. A wall-clock
                # network quiet period does not mean that the bridge has had
                # a chance to display that last sample. Keep capture, input
                # and mutation guards armed throughout both paints.
                try:
                    painted = await asyncio.wait_for(evaluate(
                        "new Promise(r=>requestAnimationFrame(a=>"
                        "requestAnimationFrame(b=>r(b>a))))", await_promise=True), timeout=4)
                except TimeoutError:
                    await status()
                    raise _RefusalError("COOLING_TIMEOUT") from None
                _require(painted is True, "COOLING_UNSTABLE")
                _require(await evaluate('globalThis.desktopCoolingTakeover?.("before")') is True,
                         "COOLING_UNSTABLE")
            wait = await capture(i+1, settle_readout=step.get("settleReadout", False))
            if floor:
                _require(await evaluate("globalThis.desktopCoolingFloor?.(true)") is True,
                         "COOLING_UNSTABLE")
            result = {"action": action, "changed": frames[-1] != frames[-2]}
            if step.get("airStart") is True:
                result.update(airStart=True, shortKey=True)
            if step.get("holdSecond") is True:
                result.update(holdSecond=True)
            if takeover:
                import helmet_cooling

                proof = await evaluate('globalThis.desktopCoolingTakeover?.("after")')
                bound = helmet_cooling.valid_takeover(proof, ceiling=step.get("ceiling", False))
                _require(bound and
                         all(proof[k] == v for k, v in cooling_wait.items()), "COOLING_UNSTABLE")
                result["takeoverWait"] = proof
                resume_base = surface_rows[i]
            if count is not None:
                phase = "INLINE_AFTER"
                await target(reading, i)
                result.update(inlineReading=True, textMatched=True, textTransition=True)
            if story:
                from helmet_survey import story_mark

                _require(await evaluate("storyPosition(true)") is True, "STORY_POSITION")
                result["storyScroll"] = story_mark(steps, i)
            if hold is not None:
                result["observedMs"] = elapsed
            if "sceneFrames" in step:
                result["observedFrames"] = sample["frames"]
            if "question" in step:
                _require(await evaluate("checkDeck(true)") is True, "DECK_KEY")
                result.update(trusted=True, deckMatched=True)
            if "focus" in step:
                phase = "FOCUS_CHECK"
                _require(await evaluate("buttonKeyObserved(true)") is True, "FOCUS")
                result["focusMatched"] = True
                if transfers and i in transfers:
                    result["focusTransferred"] = True
                if step["key"] != "Tab":
                    result["activated"] = True
            if wait is not None:
                result["readoutWait"] = wait
                if action == "key":
                    result.update(trusted=True, knobMatched=True)
                    if step.get("atLimit") is True:
                        result["atLimit"] = True
            if action == "cool":
                _require(cooling_hit(steps, i, surface_rows, after=True), "COOLING_UNSTABLE")
                result["coolingWait"] = cooling_wait
                if step.get("resume") is True:
                    resume_base = surface_rows[i+1]
                    result["coolingWait"] = dict(cooling_wait, resume=True)
            elif resume_base is not None:
                from helmet_stage import resume_hit

                _require(resume_hit(resume_base, surface_rows[i+1]), "COOLING_UNSTABLE")
                if action == "up":
                    _require(valid_readout_wait(wait, thermal=True, matched=True),
                             "COOLING_UNSTABLE")
                    result["resumed"] = True
            if action in {"keydown", "keyup"}:
                result["trusted"] = observed["keyMatched"]
                if action == "keyup":
                    result["heldMs"] = observed["heldMs"]
            if action == "assert":
                progress("CLAIM")
                phase = "POST_CAPTURE"
                await target(step, i)
                if "textSha256" in step:
                    result["textMatched"] = True
                if step.get("textTransition"):
                    result["textTransition"] = True
                if "replacedFromSha256" in step:
                    result["textReplaced"] = True
                result["transition"] = await evaluate(f"desktopTransition({i})") is True
                phase = "TRANSITION"
                _require(not step.get("transition") or result["transition"], "TRANSITION")
            results.append(result)

        deadline = None
        for i, step in enumerate(steps):
            if laps is not None and i == timed_lap_steps(transition):
                progress("LAP")
                await status()
                minimum = _check_first_lap(steps, transition, results, frames, surface_rows)
                laps.split(minimum)
            if step["action"] == "keydown":
                deadline = loop.time() + _SPLIT_MS / 1000
            try:
                if deadline is None:
                    await perform(i, step)
                else:
                    # One deadline, including waits, screenshots and release.
                    try:
                        await asyncio.wait_for(perform(i, step), deadline - loop.time())
                    except TimeoutError:
                        raise _RefusalError("KEY_TIMEOUT") from None
                    if step["action"] == "keyup":
                        deadline = None
            except _RefusalError as exc:
                if (location is not None and timing == ["SCENE"] and evidence is True
                        and touch and "sceneFrames" in step and str(exc) == "CANVAS_SCENE_TIMEOUT"):
                    location["_scene"] = (i+1, exc)
                if (location is not None and evidence and survey and step["action"] == "wheel"
                        and 54 <= i < len(steps) - 3
                        and str(exc) in ("STORY_TARGET", "STORY_POSITION")):
                    location.update(failedStep=i+1, failedAction="wheel", failedPhase=phase)
                # A scene script error discards *all* frames. Keep only the
                # observer's location, never the callback, selector or message.
                if (location is not None and evidence and touch and "transition" in surface
                        and problem == str(exc) == "SCENE_TRANSITION"):
                    location.update(failedStep=i+1, failedAction=step["action"], failedPhase=phase)
                drift = (surface is not None and (not touch or i in inline)
                         and phase == "CAPTURE" and str(exc) == "READOUT_CHANGED")
                timeout = (surface is not None and not touch and phase == "CAPTURE"
                           and str(exc) == "READOUT_TIMEOUT" and step.get("settleReadout") is True)
                if timeout:
                    phase = exc.phase if isinstance(exc, _ReadoutTimeoutError) else "SETTLE_READOUT"
                missed = workshop is True and evidence is True and _workshop_prefix(
                    str(exc), phase, i+1, results, frames, work_rows,
                )
                if not evidence or (not drift and not timeout and not missed
                                    and str(exc) not in EXPECTATION_FAILURES):
                    raise
                # Preserve only finished pairs. A failed capture can follow
                # a delivered input, so this prefix must never trigger a retry.
                del frames[len(results) + 1:]
                failed = dict(code=str(exc), failedStep=i+1, failedAction=step["action"],
                              failedPhase=phase)
                break
            except (asyncio.CancelledError, Exception) as exc:
                if (location is not None and timing == ["SCENE"] and evidence is True
                        and touch and "sceneFrames" in step
                        and isinstance(exc, asyncio.CancelledError)):
                    location["_scene"] = (i+1, exc)
                if (location is not None and timing == ["INPUT"] and evidence is True and touch
                        and "transition" in surface and step["action"] in ("click", "drag")):
                    location["_input"] = (i+1, input_phase, exc)
                raise
        progress("SETTLE")
        await settle()
        observed_entry = page.url.split("#", 1)[0]
        if bootstrap_replace:
            # A second navigation can arrive after settle() or between the two worlds.
            main_ok = await page.evaluate(
                "window.__maoeDenied === false && window.__maoeBootObserved === true"
            )
            state = await evaluate(
                "desktopBootObserved() && !desktopBootRejected() && statusForDesktop()"
            )
            if main_ok is not True or type(state) is not dict or state.get("denied") is not False:
                await refusal()
            _require(state["privateInput"] is False, "PRIVACY")
            _require(state["ready"], "LOAD")
            _require(page.url.split("#", 1)[0] == entry, "POLICY_ENTRY")
            if fragment is not None:
                _require(page.url == entry + fragment, "POLICY_ENTRY")
        progress("TEARDOWN")
    finally:
        try:
            close_limit = 20 if surface else 10
            if laps is not None:
                # A cancelled observation may still be unwinding. Never add a
                # full context-close allowance beyond this viewport's hard stop.
                close_limit = min(close_limit, laps.remaining())
            await asyncio.wait_for(ctx.close(), timeout=close_limit)
        except TimeoutError:
            if surface or artwork:
                raise _RefusalError("CONTEXT_CLOSE_TIMEOUT") from None
            raise
        _require(not problem, problem)
    actions = sum(row["action"] not in {"wait", "assert", "cool"} for row in results)
    report = {
        "ok": True, "accepted": False, "origin": "offline-https", "viewport": viewport,
        "actions": actions, "assertions": sum(r["action"] == "assert" for r in results),
        "transitions": sum(r.get("transition", False) for r in results),
        "steps": results, "frames": len(frames),
        "sha256": [hashlib.sha256(frame).hexdigest() for frame in frames],
    }
    if len(results) >= 3 and ("airStart" in results[2] or "holdSecond" in results[2]):
        report["inputActions"] = actions + 1
    if masked:
        report["outputMasked"] = True
    if subdirectory:
        _require(observed_entry == entry, "POLICY_ENTRY")
        report["subdirectory"] = True
        report["mountSha256"] = mount_digest(
            viewport, steps, report["sha256"], entry=observed_entry, bootstrap=bootstrap_replace,
            fragment=fragment,
        )
        if bootstrap_replace:
            report["bootstrapReplace"] = True
        if fragment is not None:
            report["bootstrapFragment"] = True
    if geometry is not None:
        report["geometrySha256"] = initial_geometry
    if readability is not None:
        report["readability"] = initial_readability
    if accents is not None:
        # Discard the same partial suffix as the screenshot evidence.
        report["accentFrames"] = samples[:len(frames)]
        report["accents"] = accent_summary(report["accentFrames"], readability[5][1],
                                            "trace" in accents)
    if surface is not None:
        import helmet_stage

        protocol = "touch" if touch else "surface"
        report[protocol+"Frames"] = surface_rows[:len(frames)]
        report[protocol] = helmet_stage.summary(report[protocol+"Frames"], touch)
    if workshop:
        report["workshopFrames"] = work_rows[:len(frames)]
    if inline:
        report["inlineAssertions"] = sum(r.get("inlineReading", False) for r in results)
    if inline or any(step.get("textTransition") for step in steps):
        report["textTransitions"] = sum(r.get("textTransition", False) for r in results)
    if any("replacedFromSha256" in step for step in steps):
        report["textReplacements"] = sum(r.get("textReplaced", False) for r in results)
    if failed:
        report.update(ok=False, partial=True, **failed)
    return report, frames


@asynccontextmanager
async def _browser(*, raster_2d=False):
    from playwright.async_api import async_playwright

    async with async_playwright() as api:
        browser = await api.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True, timeout=30000,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
            args=[
                "--disable-background-networking", "--no-proxy-server", "--disable-extensions",
                "--disable-sync", "--disable-quic", "--host-resolver-rules=MAP * ~NOTFOUND",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                *(["--disable-gpu", "--disable-webgl"] if raster_2d else
                  ["--use-angle=swiftshader"]),
                "--js-flags=--max-old-space-size=256",
            ],
        )
        try:
            yield browser
        finally:
            # An overloaded compositor can take longer to close than it took to launch.
            # Do not retry an interaction when only the shutdown is uncertain.
            try:
                await asyncio.wait_for(browser.close(), timeout=40)
            except TimeoutError:
                raise _RefusalError("CLOSE_TIMEOUT") from None


async def _run(resources, viewport, steps, masked=None, *, evidence=False, geometry=None,
               readability=None, grid_layout=False, accents=None, surface=None, subdirectory=False,
               bootstrap_replace=False, fragment=None, survey=False, transfers=None,
               workshop=False, artwork=False):
    # This loop belongs exclusively to this observation. Do not allow a late driver
    # exception to log a URL or a page-controlled string on the owner's stderr.
    driver_error = False

    def failed(_loop, _context):
        nonlocal driver_error
        driver_error = True

    timing = ["START"] if surface is not None or artwork else None
    location = {}
    if artwork is True and _ORIGIN + "maoe-book.js" in resources:
        _book_observation(resources, viewport, steps, evidence, subdirectory, location)
    asyncio.get_running_loop().set_exception_handler(failed)
    try:
        async with (_browser(raster_2d=True) if artwork else _browser()) as browser:
            laps = None
            if (evidence is True and masked is None and geometry is None and readability is None
                    and not grid_layout and accents is None and not bootstrap_replace
                    and fragment is None and not survey and transfers is None
                    and compact_laps(dict(viewport, steps=steps), surface)):
                laps = _LapClock(lap_budget({"steps": steps}))
            observation = _observe(
                browser, resources, viewport, steps, masked, evidence=evidence, geometry=geometry,
                readability=readability, grid_layout=grid_layout, accents=accents, surface=surface,
                timing=timing, location=location, subdirectory=subdirectory,
                bootstrap_replace=bootstrap_replace, fragment=fragment, survey=survey,
                transfers=transfers, laps=laps, workshop=workshop, artwork=artwork,
            )
            if laps is None:
                if workshop:
                    import helmet_workshop_route as route
                    pair = route.context(dict(viewport, steps=steps, subdirectory=subdirectory))
                    limit = 510 if pair == "second" else 300
                elif location.get("_finale_cancel") is True:
                    limit = 300
                else:
                    limit = 180 if surface or artwork else 90
                    if surface and any(s["action"] == "cool" and s.get("floor") is True
                                       for s in steps):
                        limit += 60
                result = await asyncio.wait_for(observation, timeout=limit)
            else:
                async with laps.limit:
                    result = await observation
                    if result[0]["ok"] is True:
                        result[0]["lapMs"] = laps.elapsed()
                    else:
                        laps.current()
            if timing:
                timing[0] = "BROWSER_CLOSE"
    except Exception as exc:
        # Never let a prior scene failure mask a later close or driver failure.
        if artwork and type(exc).__name__=="TimeoutError":
            _require(not driver_error, "BROWSER")
            return _art_timeout(location, timing[0], exc), []
        capture = location.pop("_capture", None)
        attempt = location.pop("_input", None)
        pending = location.pop("_scene", None)
        if (pending and timing == ["SCENE"] and evidence is True and "forward" in surface
                and "transition" in surface):
            index, cause = pending
            source = "SCENE" if exc is cause else _capture_source(exc, cause)
            if source in ("SCENE", "VIEW"):
                _require(not driver_error, "BROWSER")
                return dict(ok=False, code="CANVAS_SCENE_TIMEOUT", failedStep=index,
                            failedAction="assert", failedPhase="SCENE", timeoutSource=source), []
            if type(exc).__name__ == "TimeoutError":
                raise _RefusalError("BROWSER") from None
        if (attempt and timing == ["INPUT"] and evidence is True and "forward" in surface
                and "transition" in surface):
            index, phase, cause = attempt
            source = _capture_source(exc, cause)
            if source:
                _require(not driver_error, "BROWSER")
                return dict(ok=False, code="CANVAS_INPUT_TIMEOUT", failedStep=index,
                            failedAction=steps[index-1]["action"], failedPhase=phase,
                            timeoutSource="INPUT" if source == "FRAME" else source), []
            if type(exc).__name__ == "TimeoutError":
                raise _RefusalError("BROWSER") from None
        if (capture and timing == ["CAPTURE"] and evidence is True and "forward" in surface
                and "transition" in surface):
            index, cause = capture
            source = _capture_source(exc, cause)
            # A later close timeout must not inherit the screenshot's stage.
            if not source and exc is not cause and type(exc).__name__ == "TimeoutError":
                raise _RefusalError("BROWSER") from None
            if source:
                _require(not driver_error, "BROWSER")
                action = steps[index-1]["action"] if index else "initial"
                return dict(ok=False, code="CANVAS_CAPTURE_TIMEOUT", failedStep=index,
                            failedAction=action, failedPhase="CAPTURE", timeoutSource=source), []
        if isinstance(exc, _RefusalError) and str(exc) in (
            "SCENE_TRANSITION", "STORY_TARGET", "STORY_POSITION",
        ):
            if driver_error:
                raise _RefusalError("BROWSER") from None
            if location:
                return dict(ok=False, code=str(exc), **location), []
        if timing and type(exc).__name__ == "TimeoutError":
            raise _RefusalError("CANVAS_"+timing[0]+"_TIMEOUT") from None
        raise
    _require(not driver_error, "BROWSER")
    return result


def observe_desktop(
    files: dict[str, bytes], plan: dict, *, evidence=False, accents=None, surface=None,
    bootstrap_replace=False, survey=False, dial=False, workshop=False, artwork=False,
) -> tuple[dict, list[bytes]]:
    """Return one viewport PNG at launch and one per step. No disk output or retries."""
    try:
        from helmet_airpress import ordinary, requested

        air = requested(plan)
        pause = (type(plan) is dict and type(plan.get("steps")) is list
                 and any(type(s) is dict and "holdSecond" in s for s in plan["steps"]))
        if pause:
            from helmet_heating import pause_pointer

            _require(artwork is True and evidence is True and "heating.js" in files
                     and len(files) == 11)
            try:
                plan = pause_pointer(plan)
            except ValueError:
                raise _RefusalError("INPUT") from None
        if air:
            _require(artwork is True and evidence is True and "maoe-paint.js" in files
                     and "maoe-core.js" in files and len(files) == 25)
            try:
                plan = ordinary(plan)
            except ValueError:
                raise _RefusalError("INPUT") from None
        viewport, steps = _validate(
            plan, numeric_surface=type(surface) is dict and "forward" not in surface,
            thermal=type(surface) is dict and "thermal" in surface,
            survey=survey, dial=dial,
            touch=surface if type(surface) is dict and "forward" in surface else None,
        )
        if air:
            steps[2]["airStart"] = True
        if pause:
            steps[2]["holdSecond"] = True
        if any(s["action"] == "key" and "settleReadout" in s for s in steps):
            import helmet_thermal_keys

            helmet_thermal_keys.validate(surface.get("nudge"))
        transfers = None
        book = type(files) is dict and "maoe-book.js" in files and "maoe-progress.js" in files
        if artwork or book:
            _require(artwork is True and evidence is True and plan.get("subdirectory") is True
                     and set(plan) == {"width", "height", "subdirectory", "steps"}
                     and not (survey or dial or workshop or bootstrap_replace)
                     and surface is None and accents is None)
            if ("maoe-book.js" in files or "maoe-progress.js" in files
                    or any(s.get("selector") in ("#chapterMark", "#bookCount", "#turnPage")
                           for s in steps)):
                _check_book_view(plan, files)
            else:
                _require("reader.js" in files and len(files) == 12 or
                         "heating.js" in files and len(files) == 11
                         and "index.html" in files and all(
                             re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.(?:png|webp)", name)
                             for name in files.keys() - {"index.html", "heating.js"}) or
                         "maoe-paint.js" in files and len(files) == 25)
        if workshop:
            import helmet_workshop_route

            needed = {"index.html", "maoe-workshop.js", "maoe-core.js", "maoe-factory.js"}
            notes = set(files) - needed
            _require(workshop is True and evidence is True and surface is None and accents is None
                     and not (dial or survey or bootstrap_replace) and needed <= set(files)
                     and 2 <= len(notes) <= 32 and all(n.endswith(".txt") for n in notes))
            try:
                helmet_workshop_route.modes(plan)
            except ValueError:
                raise _RefusalError("INPUT") from None
        if (survey or dial) and (viewport["width"], viewport["height"]) in GRID_VIEWS:
            import helmet_dial

            expected = (helmet_dial.ARCHIVE if dial else
                        {"index.html", "maoe-data.js", "maoe-core.js", "maoe-deck.js"})
            _require(evidence is True and set(files) == expected and surface is None
                     and not bootstrap_replace and accents is None)
        if "dialKeys" in plan:
            import helmet_dial
            from helmet_dial_keys import route

            _require(evidence is True and set(files) == helmet_dial.ARCHIVE
                     and not bootstrap_replace and accents is None and surface is None)
            transfers = route(steps)
        _require(not survey or (surface is None and accents is None and not bootstrap_replace))
        _require(bootstrap_replace is plan.get("bootstrapReplace", False))
        if surface is not None and (viewport["width"], viewport["height"]) in GRID_VIEWS:
            needed = {"index.html", "maoe-surface.js", "maoe-core.js", "maoe-factory.js"}
            notes = set(files) - needed
            _require(type(surface) is dict and "thermal" in surface and "nudge" in surface
                     and (surface.get("width"), surface.get("height")) == (390, 844)
                     and evidence is True and accents is None
                     and not (survey or dial or workshop or artwork or bootstrap_replace)
                     and needed <= set(files) and 2 <= len(notes) <= 32
                     and all(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,98}\.txt", n)
                             for n in notes))
        _require(surface is None or not any("focus" in s for s in steps))
        _require(not bootstrap_replace or (surface is None and accents is None))
        if surface is not None:
            import helmet_stage

            if type(surface) is dict and "forward" in surface:
                import helmet_touch

                helmet_touch.validate(surface)
                if "transition" in surface:
                    helmet_stage.check_transition_path(steps, surface["transition"])
            else:
                helmet_stage.surface.validate(surface)
                if any(s["action"] == "cool" or "takeover" in s for s in steps):
                    _require(evidence is True and "thermal" in surface)
        if accents is not None:
            from helmet_fit import valid_accents

            _require(plan.get("gridLayout") is True and "readability" in plan
                     and valid_accents(accents, [row[0] for row in plan["readability"]]),
                     "ACCENT_SCOPE")
        resources = _resources(files)
        return asyncio.run(
            _run(resources, viewport, steps, plan.get("maskedOutput"), evidence=evidence,
                 geometry=plan["geometry"].copy() if "geometry" in plan else None,
                 readability=[row.copy() for row in plan["readability"]]
                 if "readability" in plan else None, grid_layout=plan.get("gridLayout", False),
                 accents=accents, surface=surface, subdirectory=plan.get("subdirectory", False),
                 bootstrap_replace=bootstrap_replace, fragment=plan.get("bootstrapFragment"),
                 survey=survey, transfers=transfers, workshop=workshop, artwork=artwork)
        )
    except _RefusalError as exc:
        code = str(exc)
    except ImportError:
        code = "DEPENDENCY"
    except Exception as exc:
        code = "TIMEOUT" if type(exc).__name__ == "TimeoutError" else "BROWSER"
    # Neither raw driver errors nor game text may enter the caller's exception chain.
    raise ValueError(code)
