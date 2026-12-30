"""Timed return and washing with an isolated synthetic renderer and state module."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_gesture_test as g  # noqa: E402
import helmet_touch as touch  # noqa: E402

WASH = dict(command="begin:rinse", finish="finish:rinse", place="basin",
            cleanPhase="rinsed", nextId="cuttingboard")
HOME_SCRIPT = "69eec30f48ebcc1f7c44a710838e90d5c40d9f134a3350118acabc6b4ea23088"
WAITS = {3: 3500, 5: 3500, 7: 1000, 13: 3500}


def extend(source, edits):
    """Do not silently drop a fixture check if a parent snippet changes."""
    for old, new in edits:
        if source.count(old) != 1:
            raise AssertionError(old)
        source = source.replace(old, new)
    return source


# An early completion, a stale progress object, or skipping the actual pair
# must fail inside the synthetic core even if the bridge reports success.
CORE = extend(g.HOME_CORE, [
    (b"let rounds=0,", b"let washing=null, started=0, rounds=0,"),
    (b"if(paired)throw", b"if(washing || paired)throw"),
    (b"if(state.place==='atrium' && state.crop.present)", b"""
    if(state.place==='atrium' && state.crop.spot==='basin'){
        if(washing===state)return {state,source:'sink'};
        return {state,source:'pear',target:'cuttingboard'};
    }
    if(state.place==='atrium' && state.crop.present)"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && current.place==='atrium' && current.crop.spot==='basket' &&
       a==='pear' && b==='sink'){
        paired='rinse';
        return 'begin:rinse';
    }"""),
    (b"else if(paired && command==='put:tray')", b"else if(paired===true && command==='put:tray')"),
    (b"}else throw Error('WRONG_ACTION');", b"""
    }else if(command==='begin:rinse' && paired==='rinse' && !washing){
        paired=false;
        started=performance.now();
        current={...state,crop:{...crop,spot:'basin'}};
        washing=current;
        return {progress:current,signal:'finish:rinse'};
    }else if(command==='finish:rinse' && washing===state && crop.grade==='fresh'){
        if(performance.now()-started<2499)throw Error('EARLY_FINISH');
        washing=null;
        crop={...crop,grade:'rinsed'};
    }else throw Error('WRONG_ACTION');"""),
])


# Retain the original bounds, trusted-pointer probes and two distinct drag
# targets. A new item pick after return is required before the second drag.
SCENE = extend(g.HOME_SCENE, [
    (b"selected===(synced===3)", b"selected===(synced===3 || synced===5)"),
    (b"'exitgate','pear'][synced]", b"'exitgate','pear','sink','pear'][synced]"),
    (b"state=next;", b"""
            if(synced===5 || synced===6){
                check(next.place==='atrium' && next.crop!==state.crop && next.crop.present);
                check(next.crop.spot==='basin' && next.crop.grade===(synced===5?'fresh':'rinsed'));
                check(synced===5 ? !Object.hasOwn(nextGuide,'target') :
                      nextGuide.target==='cuttingboard');
                check(state.crop.grade==='fresh' && state.crop.spot===(synced===5?'basket':'basin'\
));
            }
            state=next;"""),
    (b"synced===3 && cleared===3", b"(synced===3 || synced===5) && cleared===synced"),
    (b"draw('#459691');", b"draw(synced===3?'#459691':'#735ac1');"),
    (b"'#799154'][cleared++]", b"'#799154','#216788','#26ab87'][cleared++]"),
    (b".125,.25,.625][cleared]", b".125,.25,.625,.375][cleared]"),
    (b"check(start.moved && Math.abs(x-.875)<.01);",
     b"check(start.moved && Math.abs(x-(cleared===5?.75:.875))<.01);"),
    (b"hooks.drop('pear','tray');", b"hooks.drop('pear',cleared===5?'sink':'tray');"),
    (b"'pear','exitgate'][cleared]", b"'pear','exitgate','pear'][cleared]"),
])


def route(plan, wash):
    inputs = [s for s in plan["steps"] if s["action"] in {"click", "drag"}]
    actions = inputs[:6]
    if wash:
        width, y = plan["width"], plan["height"] // 2
        x = round(width * .375)
        actions += [dict(action="click", x=x, y=y),
                    dict(action="drag", x=x, y=y, toX=round(width * .75), toY=y, ms=200)]
    lap = [dict(action="wait", selector="#reading"), dict(g.doors.reading(0), visible=True)]
    for number, action in enumerate(actions, 1):
        lap.append(action)
        assertion = dict(g.doors.reading(number), visible=True)
        if len(lap) in WAITS:
            assertion["sceneMs"] = WAITS[len(lap)]
        lap.append(assertion)
        for _ in range({6: 2, 8: 1}.get(number, 0)):
            lap.append(dict(g.doors.reading(number), visible=True))
    return dict(plan, steps=lap+[inputs[6]]+copy.deepcopy(lap))


class Wash(unittest.TestCase):
    def test_wash_timeout_is_not_a_gameplay_failure(self):
        from helmet_stage import script_issue

        self.assertEqual(script_issue("MAOE_STAGE_WASH_TIMEOUT", console=True),
                         "CANVAS_WASH_TIMEOUT")
        self.assertEqual(script_issue("MAOE_STAGE_TRANSITION", console=True), "SCENE_TRANSITION")
        self.assertEqual(script_issue("MAOE_STAGE_WASH_TIMEOUT", console=False), "SCENE_EXCEPTION")
        self.assertEqual(script_issue("MAOE_STAGE_WASH_TIMEOUT other", console=True),
                         "SCENE_CONSOLE")

    prepare = g.Gesture.prepare
    prepare_home = g.Gesture.prepare_home
    handoff = g.Gesture.handoff
    run_fixture = g.Gesture.run_fixture

    def fixture(self, wash=True):
        if wash:
            self.prepare_home(SCENE, CORE)
            self.req["touch"]["transition"]["wash"] = WASH.copy()
        else:
            self.prepare_home()
        self.req["plans"] = [route(p, wash) for p in self.req["plans"]]

    def verify_laps(self, view, plan, wash):
        stages = (0, 1, 2, 3, 3, 4, 5, 5, 7) if wash else (0, 1, 2, 3, 3, 4, 5)
        size = 21 if wash else 16
        rows, totals = view["touchFrames"], view["touch"]
        self.assertEqual(len(plan["steps"]), 2*size+1)
        self.assertEqual((len(rows), view["frames"]), (2*size+2,)*2)
        self.assertEqual((view["actions"], view["assertions"]), (17, 24) if wash else (13, 18))
        self.assertEqual((totals["rounds"], totals["transitions"]), (2, 14 if wash else 10))
        for k in ("presses", "forwarded", "hits"):
            self.assertEqual(totals[k], 16 if wash else 12)
        for k in ("endPicks", "picks"):
            self.assertEqual(totals[k], 12 if wash else 10)
        for k in ("endDrops", "drops"):
            self.assertEqual(totals[k], 4 if wash else 2)
        self.assertEqual((totals["unattributed"], totals["cancels"]), (0, 0))
        for lap, offset in enumerate((0, size+1), 1):
            hits = 0
            for i in range(size+1):
                row = rows[offset+i]
                if i:
                    spec = plan["steps"][offset+i-1]
                    step = view["steps"][offset+i-1]
                    hits += int(spec["action"] in ("click", "drag"))
                    if spec["action"] == "assert":
                        self.assertIs(step["textMatched"], True)
                    if i-1 in WAITS:
                        duration = WAITS[i-1]
                        self.assertIs(type(step["observedMs"]), int)
                        self.assertTrue(duration <= step["observedMs"] <= duration+3000)
                    else:
                        self.assertNotIn("observedMs", step)
                self.assertEqual((row["round"], row["hits"], row["stage"]),
                                 (lap, hits, stages[hits]))
                self.assertIs(row["transitioned"], hits == len(stages)-1)
                drops = int(hits >= 5) + int(hits == 8)
                self.assertEqual((row["endPicks"], row["endDrops"]), (hits-drops, drops))
                if not wash:
                    self.assertNotIn("washMs", row)
                else:
                    elapsed = row["washMs"]
                    self.assertIs(type(elapsed), int)
                    if hits == 8:
                        self.assertTrue(2500 <= elapsed <= 6500)
                        self.assertEqual(elapsed, rows[offset+19]["washMs"])
                    else:
                        self.assertEqual(elapsed, 0)
                self.assertEqual(row["pixels"], rows[i]["pixels"])

    def test_return_only_uses_the_original_adapter_and_sealed_waits(self):
        self.fixture(wash=False)
        self.assertEqual(h.sha(touch.script(self.req["touch"])), HOME_SCRIPT)
        report = self.run_fixture("observed")
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.verify_laps(view, plan, False)
            self.reject_row(view, plan, 13, dict(washMs=0))
            self.reject_waits(view, plan)

    def test_two_washes_require_fresh_pairs_and_timer_completion(self):
        self.fixture()
        report = self.run_fixture("observed")
        for value in WASH.values():
            self.assertNotIn(value.encode(), h.canonical(report))
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.verify_laps(view, plan, True)
            self.reject_waits(view, plan)
            self.assertNotEqual(view["touchFrames"][17]["pixels"],
                                view["touchFrames"][19]["pixels"])
            for i, changes in [
                (17, dict(stage=6)), (18, dict(washMs=2500, transitioned=True)),
                (19, dict(stage=6)), (19, dict(washMs=2499)), (19, dict(washMs=6501)),
                (19, dict(washMs=True)), (19, dict(washMs=2500.0)),
                (19, dict(picks=7, endPicks=7, drops=1, endDrops=1)),
                (20, dict(washMs=6500 if view["touchFrames"][19]["washMs"] != 6500 else 2500)),
                (22, dict(washMs=2500)), (41, dict(stage=5)), (43, dict(transitioned=False)),
            ]:
                self.reject_row(view, plan, i, changes)
        folder = self.store / "helmet" / "runs" / report["seal"]
        path = folder / "report.json"
        forged = json.loads(path.read_bytes())
        del forged["views"][1]["touchFrames"][41]["washMs"]
        path.write_bytes(h.canonical(forged))
        (folder / "receipt.sha256").write_bytes(h.sha(path.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, "fixture", report["seal"])

    def reject_row(self, view, plan, index, changes):
        forged = copy.deepcopy(view)
        forged["touchFrames"][index].update(changes)
        with self.subTest(frame=index, changes=changes), self.assertRaises(ValueError):
            h.check_view(forged, plan, touch=True, transition=self.req["touch"]["transition"])

    def reject_waits(self, view, plan):
        for i, value in ((3, None), (5, 3499), (7, 4001), (13, 3500.0), (14, 3500)):
            forged = copy.deepcopy(view)
            if value is None:
                del forged["steps"][i]["observedMs"]
            else:
                forged["steps"][i]["observedMs"] = value
            with self.subTest(index=i, elapsed=value), self.assertRaises(ValueError):
                h.check_view(forged, plan, touch=True, transition=self.req["touch"]["transition"])

    def test_binding_restrictions_and_approval_drift(self):
        self.fixture()
        h.validate(self.req)
        for change in [
            dict(command=WASH["finish"]), dict(place=g.PACK["packedPlace"]),
            dict(cleanPhase=g.COLLECT["initialPhase"]), dict(nextId=g.COLLECT["itemId"]),
            dict(nextId=g.HOME["targetId"]), dict(command="wash.now"), dict(place=""),
            dict(nextId="x"*65), dict(finish="constructor"), dict(cleanPhase=True),
            dict(delayMs=10),
        ]:
            req = copy.deepcopy(self.req)
            req["touch"]["transition"]["wash"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(req)
        for missing in (*WASH, "next", "collect", "pack", "home", "wash"):
            req = copy.deepcopy(self.req)
            route_spec = req["touch"]["transition"]
            del (route_spec["wash"] if missing in WASH else route_spec)[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                h.validate(req)
        with patch.object(h.browser, "observe_desktop") as browser:
            seal = self.handoff()["seal"]
            self.req["touch"]["transition"]["wash"]["finish"] = "changed"
            with self.assertRaisesRegex(ValueError, "APPROVAL"):
                self.handoff(confirm=seal)
            browser.assert_not_called()

    def test_reject_wrong_waits_shortcuts_and_mismatched_rounds_before_launch(self):
        self.fixture()
        for plan in self.req["plans"]:
            for scope in ({}, {"survey": True}, {"numeric_surface": True}):
                with self.subTest(scope=scope), self.assertRaises(ValueError):
                    h.browser.validate_plan(plan, **scope)
        for index, change in [
            (0, dict(ms=3000)), (1, dict(sceneMs=3500)), (3, dict(sceneMs=3500.0)),
            (5, dict(sceneMs=3499)), (7, dict(sceneMs=3500)), (13, dict(sceneMs=True)),
            (14, dict(sceneMs=3500)), (15, dict(visible=False)), (17, dict(textSha256=h.sha(b"6"))),
            (18, dict(x=20)), (19, dict(sceneMs=1000)), (20, dict(selector="#surface")),
        ]:
            req = copy.deepcopy(self.req)
            for offset in (0, 22):
                req["plans"][0]["steps"][index+offset].update(change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                h.validate(req)
        for mode in ("click", "short", "replay", "missing-zero", "untimed"):
            req = copy.deepcopy(self.req)
            steps = req["plans"][0]["steps"]
            for offset in (22, 0):
                drag = steps[offset+18]
                if mode == "click":
                    steps[offset+18] = steps[offset+16].copy()
                elif mode == "short":
                    drag["toX"] = drag["x"]+12
                elif mode == "replay":
                    if offset:
                        drag["toY"] += 1
                elif mode == "missing-zero":
                    del steps[offset+1]
                else:
                    del steps[offset+7]["sceneMs"]
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                h.validate(req)


if __name__ == "__main__":
    unittest.main()
