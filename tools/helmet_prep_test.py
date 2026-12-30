"""Synthetic offline return, wash, placement and optional one-shot tool action."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_scene_wait_test as waits  # noqa: E402
import helmet_touch as touch  # noqa: E402
import helmet_wash_test as wash  # noqa: E402

PREP = dict(command="carry:board", place=wash.WASH["nextId"], toolId="paringknife")
CUT = dict(cutPhase="diced", nextId="cookpot", animate="playCut")
WASH_SCRIPT = "daf8b8ede37f0a69821b04b7e185712dd509f1f466aa6a2ca2c97216b8ac8161"

# The board drop must call combine with the actual source and target. A tool
# pick is direct, so asking combine to invent an action for it also fails.
CORE = wash.extend(wash.CORE, [
    (b"if(state.place==='atrium' && state.crop.spot==='basin')", b"""
    if(state.place==='atrium' && state.crop.spot==='cuttingboard'){
        if(state.crop.grade==='rinsed')return {state,source:'paringknife'};
        if(state.crop.grade==='diced')return {state,source:'pear',target:'cookpot'};
        throw Error('UNEXPECTED_PHASE');
    }
    if(state.place==='atrium' && state.crop.spot==='basin')"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && !washing && current.place==='atrium' && current.crop.spot==='basin'
       && current.crop.grade==='rinsed' && a==='pear' && b==='cuttingboard'){
        paired='move';
        return 'carry:board';
    }"""),
    (b"}else throw Error('WRONG_ACTION');", b"""
    }else if(command==='carry:board' && paired==='move'){
        paired=false;
        crop={...crop,spot:'cuttingboard'};
    }else if(command==='paringknife' && !paired && crop.spot==='cuttingboard'
             && crop.grade==='rinsed'){
        crop={...crop,grade:'diced'};
    }else throw Error('WRONG_ACTION');"""),
])

# Preserve the existing pointer checks, including the synthetic input trap.
# Give the cut a distinct color only in the animation callback, after the
# new state and guide have been synced and the selection has been cleared.
SCENE = wash.extend(wash.SCENE, [
    (b"let synced=0,", b"let animated=false,synced=0,"),
    (b"selected===(synced===3 || synced===5)",
     b"selected===(synced===3 || synced===5 || synced===7)"),
    (b"'sink','pear'][synced]", b"'sink','pear','paringknife','pear'][synced]"),
    (b"state=next;", b"""
            if(synced===7 || synced===8){
                check(!animated && next.place==='atrium' && next.crop!==state.crop);
                check(state.crop.present && state.crop.grade==='rinsed');
                check(state.crop.spot===(synced===7?'basin':'cuttingboard'));
                check(next.crop.present && next.crop.spot==='cuttingboard');
                check(next.crop.grade===(synced===7?'rinsed':'diced'));
                check(synced===7 ? !Object.hasOwn(nextGuide,'target') :
                      nextGuide.target==='cookpot');
            }
            state=next;"""),
    (b"(synced===3 || synced===5) && cleared===synced",
     b"(synced===3 || synced===5 || synced===7) && cleared===synced"),
    (b"draw(synced===3?'#459691':'#735ac1');",
     b"draw(synced===7?'#ad7922':synced===3?'#459691':'#735ac1');"),
    (b"'#26ab87'][cleared++]", b"'#26ab87','#b35466','#b35466'][cleared++]"),
    (b"forward(type,event){", b"""
        playCut(action){
            check(active && !animated && !selected && synced===9 && cleared===9);
            check(action==='paringknife' && state.crop.grade==='diced');
            animated=true;
            draw('#2467b2');
        },
        forward(type,event){"""),
    (b".625,.375][cleared]", b".625,.375,null,.1875,.8125][cleared]"),
    (b"cleared===5?.75:.875", b"cleared===7 ? .6875 : cleared===5 ? .75 : .875"),
    (b"cleared===5?'sink':'tray'", b"cleared===7?'cuttingboard':cleared===5?'sink':'tray'"),
    (b"'exitgate','pear'][cleared]", b"'exitgate','pear',null,'pear','paringknife'][cleared]"),
    (b"check(active && !held);", b"check(active && !held && animated===(synced===9));"),
])


def extend_plan(plan, cut):
    framed = waits.frame_plan(plan)
    width, y = framed["width"], framed["height"] // 2
    x = round(width * .1875)
    lap = framed["steps"][:21]
    reading = wash.g.doors.reading
    lap += [
        dict(action="click", x=x, y=y), dict(reading(9), visible=True),
        dict(action="drag", x=x, y=y, toX=round(width * .6875), toY=y, ms=200),
        dict(reading(10), visible=True),
    ]
    if cut:
        lap += [dict(action="click", x=round(width * .8125), y=y), dict(reading(11), visible=True)]
    return dict(framed, steps=lap+[framed["steps"][21]]+copy.deepcopy(lap))


class Prep(unittest.TestCase):
    prepare = wash.Wash.prepare
    prepare_home = wash.Wash.prepare_home
    handoff = wash.Wash.handoff
    run_fixture = wash.Wash.run_fixture
    reject_row = wash.Wash.reject_row

    def fixture(self, cut):
        self.prepare_home(SCENE, CORE)
        self.transition = self.req["touch"]["transition"]
        self.transition.update(wash=wash.WASH.copy(), prep=PREP.copy())
        if cut:
            self.transition["cut"] = CUT.copy()
        self.req["plans"] = [extend_plan(wash.route(p, True), cut) for p in self.req["plans"]]
        self.stride = 28 if cut else 26

    def test_board_drop_after_wash_and_restart(self):
        self.observe(False)

    def test_direct_tool_and_animation_after_drop_and_restart(self):
        self.observe(True)

    def observe(self, cut):
        self.fixture(cut)
        report = self.run_fixture("observed")
        self.assertEqual(h.inputs(self.store, "demo"), self.originals)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)
        for value in (*PREP.values(), *CUT.values()):
            self.assertNotIn(value.encode(), h.canonical(report))
        stages = (0, 1, 2, 3, 3, 4, 5, 5, 7, 7, 8) + ((9,) if cut else ())
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertTrue(view["ok"] and view["subdirectory"])
            self.assertEqual((view["frames"], view["actions"], view["assertions"]),
                             (56, 23, 30) if cut else (52, 21, 28))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, stages[-1]*2))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for lap, offset in enumerate((0, self.stride), 1):
                group = rows[offset:offset+self.stride]
                hits = 0
                for i, row in enumerate(group):
                    if i:
                        idx = offset+i-1
                        action, result = plan["steps"][idx]["action"], view["steps"][idx]
                        hits += int(action in ("click", "drag"))
                        if action == "assert":
                            self.assertIs(result["textMatched"], True)
                        if i-1 in waits.WAITS:
                            ms, frames = waits.WAITS[i-1]
                            self.assertTrue(ms <= result["observedMs"] <= 20000)
                            self.assertTrue(frames <= result["observedFrames"] <= 4096)
                    self.assertEqual((row["round"], row["hits"], row["stage"]),
                                     (lap, hits, stages[hits]))
                    self.assertEqual((row["presses"], row["forwarded"]), (hits, hits))
                    drops = sum(hits >= when for when in (5, 8, 10))
                    self.assertEqual((row["endPicks"], row["endDrops"]), (hits-drops, drops))
                    self.assertIs(row["transitioned"], hits == len(stages)-1)
                    self.assertIs(type(row["washMs"]), int)
                    self.assertEqual(row["washMs"], group[19]["washMs"] if hits >= 8 else 0)
                    self.assertEqual(row["pixels"], rows[i]["pixels"])
                self.assertTrue(2500 <= group[19]["washMs"] <= 6500)
                # Washed, selected, placed, and optionally animated.
                colors = {group[i]["pixels"]["sha256"] for i in range(20, self.stride, 2)}
                self.assertEqual(len(colors), 4 if cut else 3)
            self.check_tampering(view, plan, cut)
        folder = self.store / "helmet" / "runs" / report["seal"]
        path = folder / "report.json"
        forged = json.loads(path.read_bytes())
        # Even a plausible in-range time with a recomputed report checksum must
        # fail when the final sample changes the second lap's completion time.
        last = forged["views"][1]["touchFrames"][-1]
        last["washMs"] = 2500 if last["washMs"] != 2500 else 2501
        path.write_bytes(h.canonical(forged))
        (folder / "receipt.sha256").write_bytes(h.sha(path.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, "fixture", report["seal"])

    def check_tampering(self, view, plan, cut):
        rows = view["touchFrames"]
        for offset in (0, self.stride):
            for i, edits in (
                (19, dict(transitioned=True)), (22, dict(stage=8)), (22, dict(washMs=0)),
                (23, dict(washMs=2501 if rows[offset+19]["washMs"] == 2500 else 2500)),
                (24, dict(transitioned=cut)), (24, dict(stage=7)), (24, dict(washMs=True)),
                (24, dict(picks=8, endPicks=8, drops=2, endDrops=2)),
                (self.stride-1, dict(transitioned=False)),
            ):
                self.reject_row(view, plan, offset+i, edits)
            if cut:
                self.reject_row(view, plan, offset+26, dict(stage=8))
                self.reject_row(view, plan, offset+26, dict(
                    picks=7, endPicks=7, drops=4, endDrops=4,
                ))

    def test_old_return_and_wash_adapters_and_plans_remain_valid(self):
        for washing, digest in ((False, wash.HOME_SCRIPT), (True, WASH_SCRIPT)):
            wash.Wash.fixture(self, washing)
            self.assertEqual(h.sha(touch.script(self.req["touch"])), digest)
            h.validate(self.req)
            h.validate(dict(self.req, plans=[waits.frame_plan(p) for p in self.req["plans"]]))

    def test_bindings_are_complete_distinct_and_sealed(self):
        self.fixture(True)
        h.validate(self.req)
        for part, spec in (("prep", PREP), ("cut", CUT)):
            for key in spec:
                candidate = copy.deepcopy(self.req["touch"])
                del candidate["transition"][part][key]
                with self.subTest(part=part, missing=key), self.assertRaises(ValueError):
                    touch.validate(candidate)
        for part in ("wash", "prep", "home", "pack"):
            candidate = copy.deepcopy(self.req["touch"])
            del candidate["transition"][part]
            with self.subTest(missing=part), self.assertRaises(ValueError):
                touch.validate(candidate)
        for part, changes in (
            ("prep", dict(place="other")), ("prep", dict(toolId=wash.WASH["nextId"])),
            ("prep", dict(command=wash.WASH["finish"])), ("prep", dict(command=PREP["toolId"])),
            ("prep", dict(toolId=wash.g.COLLECT["itemId"])), ("prep", dict(toolId=True)),
            ("prep", dict(command="a"*65)), ("prep", dict(animate="playCut")),
            ("cut", dict(cutPhase=wash.WASH["cleanPhase"])), ("cut", dict(cutPhase="")),
            ("cut", dict(nextId=PREP["toolId"])), ("cut", dict(nextId=CUT["cutPhase"])),
            ("cut", dict(nextId=wash.g.PACK["packedPlace"])), ("cut", dict(delay=0)),
            ("cut", dict(animate="nested.play")), ("cut", dict(animate="constructor")),
            ("cut", dict(animate="refresh")), ("cut", dict(animate="choose")),
            ("cut", dict(animate="dispose")), ("cut", dict(animate="forward")),
        ):
            candidate = copy.deepcopy(self.req["touch"])
            candidate["transition"][part].update(changes)
            with self.subTest(part=part, changes=changes), self.assertRaises(ValueError):
                touch.validate(candidate)
        with patch.object(h.browser, "observe_desktop") as browser:
            preview = self.handoff()
            self.transition["cut"]["animate"] = "anotherAnimation"
            with self.assertRaisesRegex(ValueError, "APPROVAL"):
                self.handoff(confirm=preview["seal"])
            browser.assert_not_called()

    def test_no_skipped_selection_forged_reading_or_time_only_route(self):
        for cut in (False, True):
            self.fixture(cut)
            h.validate(self.req)
            plan = self.req["plans"][0]
            for scope in ({}, {"survey": True}, {"numeric_surface": True}, {"dial": True}):
                with self.subTest(scope=scope), self.assertRaises(ValueError):
                    h.browser.validate_plan(plan, **scope)
            for mode in ("no-pick", "click", "wrong-start", "short", "replay", "text",
                         "timed", "extra-hold", "early-restart", "swap-binding", "null-end"):
                req = copy.deepcopy(self.req)
                steps = req["plans"][0]["steps"]
                if mode == "swap-binding":
                    if cut:
                        del req["touch"]["transition"]["cut"]
                    else:
                        req["touch"]["transition"]["cut"] = CUT.copy()
                for offset in (self.stride, 0):
                    drag = steps[offset+23]
                    if mode == "no-pick":
                        del steps[offset+21:offset+23]
                    elif mode == "click":
                        steps[offset+23] = steps[offset+21].copy()
                    elif mode == "wrong-start":
                        drag["x"] += 1
                    elif mode == "null-end":
                        drag["toX"] = None
                    elif mode == "short":
                        drag.update(toX=drag["x"]+12, toY=drag["y"])
                    elif mode == "replay" and offset:
                        drag["toY"] += 1
                    elif mode == "text":
                        steps[offset+self.stride-2]["textSha256"] = h.sha(b"8")
                    elif mode == "timed":
                        for d in req["plans"]:
                            for spec in d["steps"]:
                                spec.pop("sceneFrames", None)
                    elif mode == "extra-hold":
                        steps[offset+22].update(sceneMs=1000, sceneFrames=12)
                    elif mode == "early-restart":
                        steps[offset+21] = dict(action="click", selector="#restart")
                with self.subTest(cut=cut, mode=mode), self.assertRaises(ValueError):
                    h.validate(req)


if __name__ == "__main__":
    unittest.main()
