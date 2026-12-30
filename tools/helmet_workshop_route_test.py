"""Synthetic plans and frame receipts only. Do not mount or drive a scene."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_browser as browser  # noqa: E402
import helmet_workshop_route as route  # noqa: E402

_DRAGS = (5, 8, 10, 13, 15, 17, 22, 25, 27)
_DOORS = (1, 2, 6, 18, 19, 23)
_TIMERS = (8, 15, 27)


def _guide(n):
    return dict(action="assert", selector="#guide", visible=True, textSha256=f"{n:064x}")


def plan(width=1366, height=768, claims=False):
    steps = [dict(action="wait", selector="#guide"), _guide(0)]
    for n in range(1, 28):
        x, y = width // 3 + 5 * (n - int(n in _DRAGS)), height // 2
        if n in _DRAGS:
            steps.append(dict(action="drag", x=x, y=y, toX=x+13, toY=y, ms=200))
        else:
            steps.append(dict(action="click", x=x, y=y))
        if claims and n < 27:
            steps.append(_guide(n))
    steps.extend([dict(action="assert", selector="#result", visible=True),
                  dict(action="click", selector="#again"),
                  dict(action="assert", selector="#result", visible=False), _guide(0)])
    return dict(width=width, height=height, subdirectory=True, steps=steps)


def rows(plan):
    observations = []
    number, hits, drops = 1, 0, 0
    for step in [{}] + plan["steps"]:
        elapsed = frames = 0
        if "x" in step:
            hits += 1
            drops += int(step["action"] == "drag")
            if hits in _DOORS:
                elapsed, frames = 3500, 90
            if hits in _TIMERS:
                elapsed, frames = 2500, 45
        elif step.get("selector") == "#again":
            number, hits, drops = 2, 0, 0
        observations.append(dict(
            round=number, accepted=hits, presses=hits, forwarded=hits, cancels=0,
            hits=hits, picks=hits-drops, drops=drops, ready=True, done=hits == 27,
            selected=hits in (4, 7, 9, 12, 14, 16, 21, 24, 26), pending=False,
            elapsedMs=elapsed, frames=frames,
        ))
    return observations


def second_plan(width=1366, height=768, stop=22):
    p = plan(width, height)
    steps = p["steps"]
    steps[30] = dict(action="click", selector="#nextChapter")
    steps[32] = _guide(100)
    for n in range(1, stop + 1):
        drag = n in (5, 9, 19, 22)
        x, y = width // 3 + 5 * (n - int(drag)), height // 2
        if drag:
            steps.append(dict(action="drag", x=x, y=y, toX=x+13, toY=y, ms=200))
        else:
            steps.append(dict(action="click", x=x, y=y))
        if n == 7:
            steps.append(dict(action="click", selector="#confirmDesign"))
    if stop == 22:
        steps.extend([dict(action="assert", selector="#result", visible=True),
                      dict(action="click", selector="#again"),
                      dict(action="assert", selector="#result", visible=False), _guide(100)])
    else:
        steps.append(_guide(100 + stop))
    return p


def second_rows(p):
    observations = [dict(r, second=False, confirming=False, stitches=0, craft=0)
                    for r in rows(plan(p["width"], p["height"]))[:31]]
    number, hits, drops = 2, 0, 0
    confirming = False
    for step in p["steps"][30:]:
        elapsed = frames = 0
        if "x" in step:
            hits += 1
            drops += int(step["action"] == "drag")
            if hits in (1, 2, 6, 20):
                elapsed, frames = 3500, 90
            confirming = hits == 7
        elif step["selector"] == "#confirmDesign":
            confirming = False
        elif step["selector"] == "#again":
            number, hits, drops = 3, 0, 0
        observations.append(dict(
            round=number, accepted=hits, presses=hits, forwarded=hits, cancels=0,
            hits=hits, picks=hits-drops, drops=drops, ready=True, done=hits == 22,
            selected=hits in (4, 8, 18, 21), pending=False, second=True, confirming=confirming,
            craft=sum(n <= hits for n in (3, 5, 9, 17, 19, 22)),
            stitches=sum(1 for n in range(10, 18) if n <= hits), elapsedMs=elapsed, frames=frames,
        ))
    return observations


class WorkshopRoute(unittest.TestCase):
    def reject(self, obj):
        with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
            route.modes(obj)
        with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
            route.verify(obj, [], complete=False)

    def test_two_chapters_and_replay(self):
        for w, h in ((1366, 768), (1920, 1080)):
            p = second_plan(w, h)
            browser.validate_plan(p)
            observed = second_rows(p)
            snapshot = copy.deepcopy((p, observed))
            self.assertEqual(route.context(p), "second")
            self.assertIsNone(route.context(plan(w, h)))
            self.assertEqual(route.modes(p, context="second"), route.modes(p))
            self.assertEqual(len(route.modes(p)), 61)
            self.assertTrue(route.verify(p, observed))
            self.assertTrue(route.verify(p, observed, context="second"))
            self.assertEqual([(r["round"], r["hits"]) for r, mode in zip(observed, route.modes(p))
                              if mode == "travel"],
                             [(1, n) for n in _DOORS] + [(2, n) for n in (1, 2, 6, 20)])
            self.assertEqual([r["hits"] for r, mode in zip(observed, route.modes(p))
                              if mode == "work"], list(_TIMERS))
            self.assertEqual([(r["hits"], r["confirming"]) for r in observed[40:42]],
                             [(7, True), (7, False)])
            self.assertEqual([r["stitches"] for r in observed[43:52]], list(range(9)))
            self.assertEqual((observed[-4]["drops"], observed[-4]["picks"]), (4, 18))
            self.assertEqual((observed[-1]["round"], observed[-1]["stitches"]), (3, 0))
            self.assertEqual((p, observed), snapshot)

    def test_checkpoints_and_failed_prefixes_do_not_overlap(self):
        for n in range(23):
            p = second_plan(stop=n)
            if n not in (2, 3, 5, 6, 7, 9, 17, 19, 20, 22):
                self.reject(p)
                continue
            browser.validate_plan(p)
            observed = second_rows(p)
            self.assertEqual(len(observed), len(p["steps"])+1)
            self.assertTrue(route.verify(p, observed))
            for size in range(len(observed)):
                self.assertFalse(route.verify(p, observed[:size], False))
                with self.assertRaises(ValueError):
                    route.verify(p, observed[:size])
            with self.assertRaises(ValueError):
                route.verify(p, observed, False)
            if n != 22:
                self.assertEqual(observed[-1]["accepted"], n)
                self.assertFalse(observed[-1]["done"])
                del p["steps"][-1]["textSha256"]
                self.reject(p)

    def test_no_shortcuts_or_extra_controls(self):
        for idx, patch_ in (
            (29, dict(visible=False)), (30, dict(selector="#again")), (31, dict(visible=0)),
            (32, dict(textSha256="x"*64)), (32, dict(visible=False)), (39, dict(x=True)),
            (40, dict(selector="#again")), (40, dict(extra=0)), (40, dict(action="assert")),
            (-4, dict(visible=False)), (-3, dict(selector="#restart")), (-2, dict(visible=True)),
            (-1, dict(textSha256="0"*64)), (-1, dict(visible=False)),
        ):
            p = second_plan()
            p["steps"][idx].update(patch_)
            self.reject(p)
        for index in (0, 1, 6, 29, 30, 31, 32, 39, 40, -4, -3, -2, -1):
            p = second_plan()
            del p["steps"][index]
            self.reject(p)
        for context in (False, "sample", "second", {}):
            with self.assertRaises(ValueError):
                route.modes(plan(), context=context)
        p = second_plan(stop=7)
        p["steps"].pop(-2)
        self.reject(p)
        p = second_plan(stop=7)
        p["steps"].insert(29, _guide(27))
        self.reject(p)

    def test_second_drag_limits_and_shared_budget(self):
        for index in (37, 42, 52, 55):
            for change in (dict(ms=6001), dict(ms=False), dict(toX=1366), dict(toY=768)):
                p = second_plan()
                p["steps"][index].update(change)
                self.reject(p)
            p = second_plan()
            p["steps"][index]["x"] -= 1
            self.reject(p)
            p = second_plan()
            step = p["steps"][index]
            step["toX"] = step["x"] + 12
            self.reject(p)
        p = second_plan()
        drags = [s for s in p["steps"] if s["action"] == "drag"]
        for step in drags:
            step["ms"] = 3200
        drags[-1]["ms"] += 400
        self.assertTrue(route.verify(p, second_rows(p)))
        drags[-1]["ms"] += 1
        self.reject(p)

    def test_stitches_design_and_reset_bind_every_row(self):
        p = second_plan()
        observed = second_rows(p)
        for index, row in enumerate(observed):
            for k in ("second", "confirming", "stitches", "craft", "selected", "round", "done",
                      "accepted", "presses", "hits", "drops", "pending"):
                wrong = not row[k] if type(row[k]) is bool else (row[k]+1) % 9
                with self.subTest(index=index, key=k), patch.dict(row, {k: wrong}):
                    with self.assertRaises(ValueError):
                        route.verify(p, observed)
                    if index < len(observed)-1:
                        with self.assertRaises(ValueError):
                            route.verify(p, observed[:index+1], complete=False)
        for i in (0, 30, 31, 40, 41, 56, 60):
            for key in ("second", "confirming", "stitches", "craft"):
                changed = copy.deepcopy(observed)
                del changed[i][key]
                with self.assertRaises(ValueError):
                    route.verify(p, changed)
        with self.assertRaises(ValueError):
            route.verify(plan(), observed[:34])
        with self.assertRaises(ValueError):
            route.verify(p, rows(plan()), complete=False)

    def test_both_viewports_and_optional_guide_assertions(self):
        for w, h in [(1366, 768), (1920, 1080)]:
            for claims in (False, True):
                p = plan(w, h, claims)
                observations = rows(p)
                before = copy.deepcopy((p, observations))
                browser.validate_plan(p)
                modes = route.modes(p)
                self.assertEqual(len(modes), 60 if claims else 34)
                self.assertEqual(modes.count("sample"), len(modes)-9)
                for label, expected in (("travel", _DOORS), ("work", _TIMERS)):
                    self.assertEqual(tuple(r["hits"] for r, mode in zip(observations, modes)
                                           if mode == label), expected)
                self.assertIs(route.verify(p, observations), True)
                self.assertEqual((p, observations), before)
                self.assertEqual(observations[-4]["drops"], 9)
                self.assertEqual(observations[-4]["picks"], 18)
                self.assertEqual(observations[-3]["round"], 2)

    def test_only_full_subdirectory_protocol(self):
        p = plan()
        for bad in (None, {}, dict(p, width=True), dict(p, height=768.0), dict(p, width=1920),
                    dict(p, steps=tuple(p["steps"])), dict(p, subdirectory=1),
                    dict(p, subdirectory=False), dict(p, geometry={})):
            self.reject(bad)
        for index, changes in [
            (0, {"selector": "#surface"}), (0, {"ms": 3000}), (1, {"visible": 1}),
            (1, {"textSha256": "A"*64}), (1, {"textSha256": None}), (1, {"visible": False}),
            (1, {"action": "wait"}), (-4, {"visible": 1}), (-4, {"visible": False}),
            (-3, {"selector": "#restart"}), (-2, {"visible": 0}),
            (-2, {"visible": True}), (-1, {"textSha256": "1"*64}),
            (-1, {"selector": "#feedback"}), (-1, {"transition": True}),
        ]:
            bad = plan()
            bad["steps"][index].update(changes)
            with self.subTest(index=index, changes=changes):
                self.reject(bad)
        for i in (0, 1, 10, 54, -4, -3, -2, -1):
            bad = plan(claims=True)
            bad["steps"].pop(i)
            self.reject(bad)

    def test_statement_order_and_guide_shape(self):
        p = plan()
        p["steps"].insert(3, _guide(1))
        self.assertIs(route.verify(p, rows(p)), True)
        for extra in (None, {}, _guide(0), dict(action="click", selector="#again"),
                      dict(action="wait", selector="#guide")):
            bad = copy.deepcopy(p)
            bad["steps"].insert(3, extra)
            self.reject(bad)
        for extra in (dict(_guide(1), visible=False), dict(_guide(1), selector="#result"),
                      dict(_guide(1), textSha256="c"*63), dict(_guide(1), observeMs=3500)):
            bad = copy.deepcopy(p)
            bad["steps"][3] = extra
            self.reject(bad)
        for index in (2, -4):
            bad = plan()
            bad["steps"].insert(index, _guide(7))
            self.reject(bad)

    def test_no_alternate_input_or_invalid_drag(self):
        for n in range(1, 28):
            p = plan()
            p["steps"][n+1] = dict(action="click", x=2, y=2) if n in _DRAGS else dict(
                action="drag", x=2, y=2, toX=18, toY=2, ms=80)
            self.reject(p)
        for n in _DRAGS:
            for key in ("x", "y"):
                p = plan(claims=True)
                p["steps"][2*n][key] += 1
                self.reject(p)
        for bad in (dict(x=True), dict(y=0.0), dict(x=-1), dict(toX=1366), dict(toY=768),
                    dict(toX=[]), dict(ms=59), dict(ms=6001), dict(ms=True),
                    dict(selector="#surface"), dict(action="down")):
            p = plan()
            p["steps"][6].update(bad)
            self.reject(p)
        p = plan()
        drag = p["steps"][6]
        drag["toX"] = drag["x"]+12
        self.reject(p)
        drag["toY"] += 1
        self.assertIs(route.verify(p, rows(p)), True)
        for n in _DRAGS:
            p["steps"][n+1]["ms"] = 6000
        self.reject(p)

    def test_complete_and_strict_prefix_are_disjoint(self):
        p = plan(claims=True)
        full = rows(p)
        for length in range(len(full)):
            prefix = full[:length]
            self.assertIs(route.verify(p, prefix, False), False)
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                route.verify(p, prefix)
            if length:
                before = prefix[-1]
                prefix[-1] = dict(before, accepted=before["accepted"]+1)
                with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                    route.verify(p, prefix, False)
        for bad, flag in [(full, False), (full, 1), (tuple(full), True),
                          (full+[full[-1]], True), (None, False)]:
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                route.verify(p, bad, flag)

    def test_every_counter_and_flag_is_bound_including_restart(self):
        p = plan()
        observed = rows(p)
        for i, original in enumerate(observed):
            for key, value in original.items():
                bad = int(value) if type(value) is bool else float(value)
                with self.subTest(i=i, key=key), patch.dict(original, {key: bad}):
                    with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                        route.verify(p, observed)
                if key not in ("frames", "elapsedMs"):
                    bad = not value if type(value) is bool else value + 1
                    with self.subTest(i=i, key=key), patch.dict(original, {key: bad}):
                        with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                            route.verify(p, observed)
        for bad in (dict(observed[0], stage=0), {}, None):
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                route.verify(p, [bad], False)

    def test_each_mode_delegates_to_watcher(self):
        p = plan()
        observed = rows(p)
        for i in (0, 3, 10, 29, -3, -1):
            with patch.dict(observed[i], elapsedMs=-1):
                with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                    route.verify(p, observed)
        with patch("helmet_workshop_watch.valid", return_value=True) as valid:
            self.assertIs(route.verify(p, observed), True)
            self.assertEqual([c.args for c in valid.call_args_list],
                             list(zip(observed, route.modes(p))))
        with patch("helmet_workshop_watch.valid", return_value=False):
            with self.assertRaisesRegex(ValueError, "^WORKSHOP_ROUTE$"):
                route.verify(p, observed)


if __name__ == "__main__":
    unittest.main()
