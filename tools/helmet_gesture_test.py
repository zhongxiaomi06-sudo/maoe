"""Two doors, then collection with or without a separate selection and drop."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_touch as touch  # noqa: E402
import helmet_transition_test as doors  # noqa: E402

COLLECT = dict(item="crop", exists="present", place="spot", phase="grade", guideTarget="target",
               pickId="pluck", itemId="pear", targetId="tray", originalPlace="branch",
               initialPhase="fresh")
PACK = dict(pair="combine", command="put:tray", packedPlace="basket", returnId="exitgate")

# Reject guessed commands, including bypassing the actual pairing function.
CORE = b"""
let rounds=0, current=null, paired=false;
export function initial(){
    if(paired)throw Error('UNUSED_PAIR');
    return current={round:++rounds,place:'atrium',crop:{present:false,spot:'branch',grade:'fresh'}};
}
export function hint(state){
    if(state!==current)throw Error('STALE');
    if(state.place==='atrium')return {state,source:'portal'};
    if(state.place==='loft')return {state,source:'archway'};
    if(!state.crop.present)return {state,source:'pluck'};
    if(state.crop.spot==='branch')return {state,source:'pear',target:'tray'};
    return {state,source:'exitgate'};
}
export function combine(a,b){
    if(paired || a!=='pear' || b!=='tray' || !current.crop.present)throw Error('WRONG_PAIR');
    paired=true;
    return 'put:tray';
}
export function advance(state,command){
    if(state!==current)throw Error('STALE');
    let {place,crop}=state;
    if(place==='atrium' && command==='go:loft')place='loft';
    else if(place==='loft' && command==='go:garden')place='garden';
    else if(place==='garden' && !crop.present && command==='pluck')crop={...crop,present:true};
    else if(paired && command==='put:tray'){
        crop={...crop,spot:'basket'};
        paired=false;
    }else throw Error('WRONG_ACTION');
    current={round:rounds,place,crop};
    return {progress:current,signal:null};
}
"""

# Keep the real pointer and coordinate checks, including the synthetic event
# trap. A selection has its own color but must not sync a new progress object.
SCENE = doors.touch.SCENE.replace(
    b"let active=true,", b"let synced=0,cleared=0,selected=false;let active=true,"
).replace(b"forward(type,event){", b"""
        refresh(next,nextGuide){
            check(active && synced===cleared && selected===(synced===3));
            check(next!==state && nextGuide.state===next && next.round===state.round);
            check(nextGuide.source===['archway','pluck','pear','exitgate'][synced]);
            state=next;
            synced++;
        },
        choose(id){
            if(id==='pear'){
                check(active && synced===3 && cleared===3 && !selected);
                selected=true;
                draw('#459691');
                return;
            }
            check(active && id===null && synced===cleared+1);
            selected=false;
            draw(['#347856','#993749','#906615','#511f81'][cleared++]);
        },
        forward(type,event){""").replace(b"""
            if(Math.abs(start.x-.5)<.01 && Math.abs(x-.5)<.01){
                draw('#347856');
                hooks.pick('item');
            }else if(Math.abs(start.x-.25)<.01 && start.moved && Math.abs(x-.75)<.01){
                draw('#993749');
                hooks.drop('item','slot');
            }""", b"""
            check(synced===cleared && Math.abs(start.x-[.5,.75,.125,.25][cleared])<.01);
            if(selected){
                check(start.moved && Math.abs(x-.875)<.01);
                hooks.drop('pear','tray');
            }else{
                check(Math.abs(start.x-x)<.01);
                hooks.pick(['portal','archway','pluck','pear'][cleared]);
            }""")


HOME = dict(command="go:atrium", targetId="sink")
HOME_CORE = CORE.replace(
    b"if(state.place==='atrium')", b"""
    if(state.place==='atrium' && state.crop.present)return {state,source:'pear',target:'sink'};
    if(state.place==='atrium')"""
).replace(b"}else throw Error('WRONG_ACTION');", b"""
    }else if(place==='garden' && command==='go:atrium' && crop.spot==='basket'){
        place='atrium';
        if(rounds===2)crop={...crop};
    }else throw Error('WRONG_ACTION');""")
HOME_SCENE = SCENE.replace(
    b"'pear','exitgate']", b"'pear','exitgate','pear']"
).replace(
    b"'#511f81']", b"'#511f81','#799154']"
).replace(
    b".125,.25]", b".125,.25,.625]"
).replace(
    b"'pluck','pear']", b"'pluck','pear','exitgate']"
).replace(
    b"state=next;", b"""
            if(synced===4){
                check(state.place==='garden' && next.place==='atrium' && nextGuide.target==='sink');
                check(next.crop.present && next.crop.spot==='basket' && next.crop.grade==='fresh');
            }
            state=next;"""
)


def plan(width, height, pack, home=False):
    y = height // 2
    actions = [dict(action="click", x=round(width * x), y=y) for x in (.5, .75, .125)]
    if pack:
        actions.extend([
            dict(action="click", x=round(width / 4), y=y),
            dict(action="drag", x=round(width / 4), y=y, toX=round(7 * width / 8), toY=y, ms=200),
        ])
    if home:
        actions.append(dict(action="click", x=round(width * .625), y=y))
    reading = doors.reading
    run = [s for n, action in enumerate(actions, 1) for s in (action, reading(n, True))]
    steps = [dict(action="wait", selector="#reading"), reading(0), *run,
             dict(action="click", selector="#restart"), reading(0, True), *copy.deepcopy(run)]
    return dict(width=width, height=height, subdirectory=True, steps=steps)


class Gesture(unittest.TestCase):
    handoff = doors.Transition.handoff
    run_fixture = doors.Transition.run_fixture

    def prepare(self, pack, scene=SCENE, core=CORE):
        doors.Transition.fixture(self, scene, core)
        route = self.req["touch"]["transition"]
        route.update(next=doors.SECOND.copy(), collect=COLLECT.copy())
        if pack:
            route["pack"] = PACK.copy()
        self.req["plans"] = [plan(w, hgt, pack) for w, hgt in ((1366, 768), (1920, 1080))]

    def prepare_home(self, scene=HOME_SCENE, core=HOME_CORE):
        self.prepare(True, scene, core)
        self.req["touch"]["transition"]["home"] = HOME.copy()
        self.req["plans"] = [plan(w, ht, True, True) for w, ht in ((1366, 768), (1920, 1080))]

    def test_real_return_after_drag_allows_reused_or_new_unchanged_item(self):
        self.prepare_home()
        result = self.run_fixture("observed")
        for value in (*HOME.values(), *PACK.values(), COLLECT["itemId"]):
            self.assertNotIn(value.encode(), h.canonical(result))
        for view in result["views"]:
            rows, summary = view["touchFrames"], view["touch"]
            self.assertEqual((view["actions"], view["textTransitions"]), (13, 13))
            self.assertEqual(len(rows), 29)
            self.assertEqual((summary["rounds"], summary["transitions"]), (2, 10))
            for key in ("hits", "presses", "forwarded"):
                self.assertEqual(summary[key], 12)
            for key in ("picks", "endPicks"):
                self.assertEqual(summary[key], 10)
            for key in ("drops", "endDrops"):
                self.assertEqual(summary[key], 2)
            for key in ("unattributed", "cancels"):
                self.assertEqual(summary[key], 0)
            for i, row in enumerate(rows):
                lap, pos = divmod(max(i - 1, 0) // 2, 7)
                self.assertEqual((row["round"], row["hits"]), (lap + 1, pos))
                self.assertEqual(row["stage"], [0, 1, 2, 3, 3, 4, 5][pos])
                self.assertIs(row["transitioned"], pos == 6)
                self.assertEqual(row["endDrops"], int(pos >= 5))
            self.assertEqual(rows[0]["pixels"], rows[15]["pixels"])
            self.assertNotEqual(rows[11]["pixels"], rows[13]["pixels"])
            self.assertEqual(rows[13]["pixels"], rows[27]["pixels"])

        self.reject_return_tampering(result["seal"])

    def reject_return_tampering(self, seal):
        folder = self.store / "helmet" / "runs" / seal
        report, receipt = folder / "report.json", folder / "receipt.sha256"
        original = report.read_bytes()
        for i, changes in (
            (11, dict(transitioned=True)), (13, dict(stage=4)), (13, dict(transitioned=False)),
            (13, dict(picks=6, endPicks=6, drops=0, endDrops=0)),
            (15, dict(stage=5)), (27, dict(stage=4)), (None, dict(transitions=12)),
        ):
            with self.subTest(row=i, changes=changes):
                obj = h.json.loads(original)
                view = obj["views"][0]
                target = view["touch"] if i is None else view["touchFrames"][i]
                target.update(changes)
                report.write_bytes(h.canonical(obj))
                receipt.write_bytes(h.sha(report.read_bytes()).encode())
                with self.assertRaises(ValueError):
                    h.audit(self.store, "fixture", seal)

    def test_return_mapping_and_repeated_real_pick_required(self):
        self.prepare_home()
        h.validate(self.req)
        for home in (
            None, {}, {"command": HOME["command"]}, dict(HOME, targetId="constructor"),
            dict(HOME, command="x.y"), dict(HOME, extra="x"), dict(HOME, targetId="pear"),
            dict(HOME, targetId="tray"), dict(HOME, command=doors.MAPPING["command"]),
            dict(HOME, command=doors.SECOND["command"]), dict(HOME, command=PACK["command"]),
            dict(HOME, command=COLLECT["pickId"]),
        ):
            req = copy.deepcopy(self.req)
            req["touch"]["transition"]["home"] = home
            with self.subTest(home=home), self.assertRaisesRegex(ValueError, "TRANSITION"):
                h.validate(req)
        for remove in ("next", "collect", "pack"):
            req = copy.deepcopy(self.req)
            del req["touch"]["transition"][remove]
            with self.subTest(remove=remove), self.assertRaises(ValueError):
                h.validate(req)
        for mode in ("omit", "drag", "restart", "diverge"):
            req = copy.deepcopy(self.req)
            steps = req["plans"][0]["steps"]
            for i in (26, 12):
                if mode == "omit":
                    del steps[i]
                elif mode == "drag":
                    steps[i] = steps[i-2].copy()
                elif mode == "restart":
                    steps[i] = dict(action="click", selector="#restart")
                elif i == 26:
                    steps[i]["x"] += 1
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "TRANSITION_PATH"):
                h.validate(req)

    def test_wrong_return_hit_and_in_place_change_stop_at_release(self):
        wrong = HOME_SCENE.replace(b"'pear','exitgate'][cleared]", b"'pear','other'][cleared]")
        stale = HOME_CORE.replace(b"place='atrium';", b"""
            place='atrium';state.crop.grade='clean';crop={...crop,grade:'fresh'};""")
        self.assertNotEqual(wrong, HOME_SCENE)
        self.assertNotEqual(stale, HOME_CORE)
        for scene, core in ((wrong, HOME_CORE), (HOME_SCENE, stale)):
            with self.subTest(stale=core == stale):
                self.prepare_home(scene, core)
                result = self.run_fixture("blocked")
                for view in result["views"]:
                    self.assertEqual((view["code"], view["failedStep"], view["failedAction"]),
                                     ("SCENE_TRANSITION", 13, "click"))
                    self.assertIn(view["failedPhase"], ("CHECK", "CAPTURE"))

    def test_legacy_adapters_are_byte_identical_to_the_pre_return_release(self):
        expected = [
            "7df05cbe5efb2f80cb1e9f85bc80f14264a4d59b4c6a8d9753821e8b6c004038",
            "13f4e0aeee95ed67542989d1809e4748ff7fc2e320595d5eb1bd9783756fbe0e",
            "7980a247ec15c811ee2836e17628c7952bf9a858ff706e3eea3962fbd7a443a1",
            "8cdfccc1d5ac112d96d2fe48009a42733a49241f48d27d6b7422088c73b53e8a",
            "275bb6cdea60962598cbd042ac0555a4d2316f3b89f4a120ca7a1b633feddcd8",
        ]
        options = doors.touch.TOUCH.copy()
        hashes = [h.sha(touch.script(options))]
        route = doors.MAPPING.copy()
        options["transition"] = route
        hashes.append(h.sha(touch.script(options)))
        for key, value in (("next", doors.SECOND), ("collect", COLLECT), ("pack", PACK)):
            route[key] = value
            hashes.append(h.sha(touch.script(options)))
        self.assertEqual(hashes, expected)

    def test_collect_then_optional_select_drop_and_repeat(self):
        for pack in (False, True):
            with self.subTest(pack=pack):
                self.prepare(pack)
                result = self.run_fixture("observed")
                stages = [0, 1, 2, 3, 3, 4] if pack else [0, 1, 2, 3]
                count = len(stages) - 1
                for view in result["views"]:
                    rows, summary = view["touchFrames"], view["touch"]
                    observed = (view["actions"], view["textTransitions"])
                    self.assertEqual(observed, (2 * count + 1,) * 2)
                    totals = (summary["rounds"], summary["transitions"])
                    self.assertEqual(totals, (2, 2 * stages[-1]))
                    self.assertEqual((summary["unattributed"], summary["cancels"]), (0, 0))
                    self.assertEqual(len(rows), 4 * len(stages) + 1)
                    colors = [rows[2*i + 1]["pixels"]["sha256"] for i in range(len(stages))]
                    self.assertEqual(len(set(colors)), len(stages))
                    for i, row in enumerate(rows):
                        lap, pos = divmod(max(i - 1, 0) // 2, len(stages))
                        self.assertEqual((row["round"], row["stage"]), (lap + 1, stages[pos]))
                        self.assertIs(row["transitioned"], pos == count)
                        self.assertEqual(row["hits"], pos)
                        callbacks = (row["endPicks"], row["endDrops"])
                        self.assertEqual(callbacks, (min(pos, 4), int(pos == 5)))
                        self.assertEqual(row["pixels"]["sha256"], colors[pos])
                self.assertEqual(h.inputs(self.store, "demo"), self.originals)
                if pack:
                    self.reject_tampered(result["seal"])

    def reject_tampered(self, seal):
        folder = self.store / "helmet" / "runs" / seal
        report, receipt = folder / "report.json", folder / "receipt.sha256"
        original = report.read_bytes()
        for i, changes in (
            (7, dict(transitioned=True)), (9, dict(stage=4, transitioned=True)),
            (11, dict(drops=0, endDrops=0, picks=5, endPicks=5)),
            (13, dict(stage=3)), (23, dict(endDrops=0)), (None, dict(transitions=10)),
        ):
            with self.subTest(row=i, changes=changes):
                obj = h.json.loads(original)
                view = obj["views"][0]
                target = view["touch"] if i is None else view["touchFrames"][i]
                target.update(changes)
                report.write_bytes(h.canonical(obj))
                receipt.write_bytes(h.sha(report.read_bytes()).encode())
                with self.assertRaises(ValueError):
                    h.audit(self.store, "fixture", seal)

    def test_mapping_replay_and_drag_are_bound_before_launch(self):
        self.prepare(True)
        h.validate(self.req)
        for part, change in (
            ("next", None), ("collect", None), ("collect", dict(phase="__proto__")),
            ("collect", dict(guideTarget="source")), ("collect", dict(itemId="tray")),
            ("collect", dict(extra=True)), ("pack", dict(pair="advance")),
            ("pack", dict(pair="core.pair")), ("pack", dict(packedPlace="branch")),
        ):
            req = copy.deepcopy(self.req)
            route = req["touch"]["transition"]
            if change is None:
                del route[part]
            else:
                route[part].update(change)
            with self.subTest(part=part, change=change), self.assertRaises(ValueError):
                h.validate(req)
        for change in ("start", "short", "replay", "click"):
            req = copy.deepcopy(self.req)
            steps = req["plans"][0]["steps"]
            if change == "replay":
                steps[18]["x"] += 1  # third pick in round two
            else:
                for i in (10, 22):
                    if change == "start":
                        steps[i]["x"] += 20
                    elif change == "short":
                        steps[i]["toX"] = steps[i]["x"] + 12
                    else:
                        steps[i] = steps[i-2].copy()
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(req)
        preview = self.handoff()
        self.req["touch"]["transition"]["pack"]["command"] = "put:other"
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.handoff(confirm=preview["seal"])
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_old_item_and_false_drop_target_fail_closed(self):
        stale = CORE.replace(b"crop={...crop,present:true};", b"crop.present=true;")
        wrong = SCENE.replace(b"hooks.drop('pear','tray');", b"hooks.drop('pear','other');")
        self.assertNotEqual(stale, CORE)
        self.assertNotEqual(wrong, SCENE)
        for pack, scene, core in [(False, SCENE, stale), (True, wrong, CORE)]:
            with self.subTest(pack=pack):
                self.prepare(pack, scene, core)
                result = self.run_fixture("blocked")
                for view in result["views"]:
                    self.assertIn(view.get("failedPhase"), ("CHECK", "CAPTURE"))
                    self.assertEqual(view, dict(
                        ok=False, code="SCENE_TRANSITION", failedStep=11 if pack else 7,
                        failedAction="drag" if pack else "click", failedPhase=view["failedPhase"],
                    ))

    def test_refusal_is_only_a_location_in_the_sealed_transition_plan(self):
        self.prepare(False)
        route = self.req["touch"]["transition"]
        sample = self.req["plans"][0]
        old = dict(ok=False, code="SCENE_TRANSITION")
        refusal = dict(old, failedStep=7, failedAction="click", failedPhase="CHECK")
        h.check_view(old, sample, touch=True, transition=route)
        h.check_view(refusal, sample, touch=True, transition=route)
        for delta in (
            dict(failedStep=True), dict(failedStep=0), dict(failedStep=50), dict(failedStep=2),
            dict(failedAction="drag"), dict(failedPhase="POST_CAPTURE"),
            dict(failedPhase="TEARDOWN"), dict(code="SCENE_HANDLE"), dict(partial=True),
            dict(code="POLICY_REQUEST"), dict(sha256=[]), dict(frames=0), dict(ok=True),
        ):
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view({**refusal, **delta}, sample, touch=True, transition=route)
        for scope in ({}, {"touch": True}, {"surface": True, "transition": route}):
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                h.check_view(refusal, sample, **scope)


if __name__ == "__main__":
    unittest.main()
