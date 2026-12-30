"""Synthetic placement in a vessel after cutting. Stop before any cooking action."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_prep_test as prep  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_touch as touch  # noqa: E402

VESSEL = dict(status="potState", location="potRoom", started="potStart",
              idle="empty", nextId="fryer", command="pear:cookpot")
STAGES = (0, 1, 2, 3, 3, 4, 5, 5, 7, 7, 8, 9, 9, 10)
OLD_PREP = "c6c557eab9f73c2f3eef98f1618b088fc71e58313a698aca129d8fada327cb29"
OLD_CUT = "15e2c3824ceb2b45c47e33a0974a6a9fe41a8837979fd8000d9e4ddc78fc618b"

# A new state and item are mandatory. The command alone cannot substitute for
# pairing the two identifiers observed on release.
CORE = prep.wash.extend(prep.CORE, [
    (b"return current={round:++rounds,", b"""
    if(current && current.potState!=='diced')throw Error('EARLY_RESET');
    return current={potState:'empty',potRoom:'atrium',potStart:0,round:++rounds,"""),
    (b"if(state.place==='atrium' && state.crop.spot==='cuttingboard')", b"""
    if(state.crop.spot==='cookpot')return {state,source:'cookpot',target:'fryer'};
    if(state.place==='atrium' && state.crop.spot==='cuttingboard')"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && !washing && current.place==='atrium' && current.crop.spot==='cuttingboard'
       && current.crop.grade==='diced' && current.potState==='empty'
       && a==='pear' && b==='cookpot'){
        paired='load';
        return 'pear:cookpot';
    }"""),
    (b"}else throw Error('WRONG_ACTION');", b"""
    }else if(command==='pear:cookpot' && paired==='load'){
        paired=false;
        current={...state,potState:'diced',crop:{...crop,spot:'cookpot'}};
        return {progress:current,signal:null};
    }else throw Error('WRONG_ACTION');"""),
    (b"current={round:rounds,place,crop}", b"current={...state,round:rounds,place,crop}"),
])

SCENE = prep.wash.extend(prep.SCENE, [
    (b"selected===(synced===3 || synced===5 || synced===7)",
     b"selected===(synced===3 || synced===5 || synced===7 || synced===9)"),
    (b"'paringknife','pear'][synced]", b"'paringknife','pear','cookpot'][synced]"),
    (b"state=next;", b"""
            if(synced===9){
                check(animated && next.place==='atrium' && next.crop!==state.crop);
                check(state.crop.spot==='cuttingboard' && state.potState==='empty');
                check(next.crop.present && next.crop.grade==='diced' && next.crop.spot==='cookpot');
                check(next.potState==='diced' && next.potRoom==='atrium' && next.potStart===0);
                check(nextGuide.target==='fryer');
            }
            state=next;"""),
    (b"synced===7) && cleared===synced", b"synced===7 || synced===9) && cleared===synced"),
    (b"selected=true;", b"if(synced===9)check(animated); selected=true;"),
    (b"draw(synced===7?", b"draw(synced===9?'#be5468':synced===7?"),
    (b"'#b35466'][cleared++]", b"'#b35466','#1b8b94'][cleared++]"),
    (b"null,.1875,.8125][cleared]", b"null,.1875,.8125,.3125][cleared]"),
    (b"cleared===7 ? .6875", b"cleared===9 ? .9375 : cleared===7 ? .6875"),
    (b"cleared===7?'cuttingboard'", b"cleared===9?'cookpot':cleared===7?'cuttingboard'"),
    (b"'pear','paringknife'][cleared]", b"'pear','paringknife','pear'][cleared]"),
    (b"animated===(synced===9)", b"animated===(synced>=9)"),
])


def vessel_plan(plan):
    prior = prep.extend_plan(prep.wash.route(plan, True), True)
    w, y = prior["width"], prior["height"] // 2
    x = round(w * .3125)
    reading = prep.wash.g.doors.reading
    lap = prior["steps"][:27] + [
        dict(action="click", x=x, y=y), dict(reading(12), visible=True),
        dict(action="drag", x=x, y=y, toX=round(w * .9375), toY=y, ms=200),
        dict(reading(13), visible=True),
    ]
    return dict(prior, steps=lap+[prior["steps"][27]]+copy.deepcopy(lap))


class Vessel(unittest.TestCase):
    prepare = prep.Prep.prepare
    prepare_home = prep.Prep.prepare_home
    handoff = prep.Prep.handoff
    run_fixture = prep.Prep.run_fixture
    reject_row = prep.Prep.reject_row

    def fixture(self, core=CORE):
        self.prepare_home(SCENE, core)
        self.t = self.req["touch"]["transition"]
        self.t.update(wash=prep.wash.WASH.copy(), prep=prep.PREP.copy(), cut=prep.CUT.copy(),
                      vessel=VESSEL.copy())
        self.req["plans"] = [vessel_plan(p) for p in self.req["plans"]]

    def test_previous_adapter_bytes(self):
        for cut, expected in ((False, OLD_PREP), (True, OLD_CUT)):
            prep.Prep.fixture(self, cut)
            self.assertEqual(h.sha(touch.script(self.req["touch"])), expected)
            h.validate(self.req)

    def test_contract(self):
        self.fixture()
        h.validate(self.req)
        self.assertEqual(stage.transition_stages(self.t), STAGES)
        self.assertEqual(touch.script(self.req["touch"]).count(b"run.animate(id)"), 1)
        for key in VESSEL:
            bad = copy.deepcopy(self.req["touch"])
            del bad["transition"]["vessel"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                touch.validate(bad)
        for change in (
            dict(status="potRoom"), dict(location="crop"), dict(started="place"),
            dict(location="x.y"), dict(status="constructor"), dict(status=None),
            dict(idle=prep.CUT["cutPhase"]), dict(nextId=prep.CUT["nextId"]),
            dict(nextId="pear"), dict(nextId=prep.PREP["toolId"]), dict(nextId=""),
            dict(command="pear:tray"), dict(command="cookpot:pear"), dict(timer=2000),
        ):
            bad = copy.deepcopy(self.req["touch"])
            bad["transition"]["vessel"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                touch.validate(bad)
        bad = copy.deepcopy(self.req["touch"])
        del bad["transition"]["cut"]
        with self.assertRaises(ValueError):
            touch.validate(bad)
        with self.assertRaises(ValueError):
            stage.transition_stages(bad["transition"])

    def test_cannot_skip_replay_or_replace_actual_drops(self):
        self.fixture()
        h.validate(self.req)
        for case in ("select", "click", "target", "distance", "replay", "read", "timer", "old"):
            req = copy.deepcopy(self.req)
            steps = req["plans"][0]["steps"]
            if case == "old":
                del req["touch"]["transition"]["vessel"]
            for i in (32, 0):
                drag = steps[i+29]
                if case == "select":
                    del steps[i+27:i+29]
                elif case == "click":
                    steps[i+29] = steps[i+27].copy()
                elif case == "target":
                    drag["x"] += 1
                elif case == "distance":
                    drag.update(toX=drag["x"]+12, toY=drag["y"])
                elif case == "replay" and i:
                    drag["toX"] += 1
                elif case == "read":
                    steps[i+30]["textSha256"] = h.sha(b"12")
                elif case == "timer":
                    steps[i+28]["sceneMs"] = 1000
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(req)

    def test_rows_require_attributed_release_and_continuous_wash_time(self):
        self.fixture()
        steps = self.req["plans"][0]["steps"]
        rows = []
        for n in range(64):
            lap, offset = divmod(n, 32)
            hit = offset and steps[n-1]["action"] in ("click", "drag")
            k = rows[-1]["presses"] + int(hit) if offset else 0
            drops = sum(k >= i for i in (5, 8, 10, 13))
            rows.append(dict(
                round=lap+1, presses=k, hits=k, ready=True, changed=bool(hit or n == 32),
                picks=k-drops, endPicks=k-drops, drops=drops, endDrops=drops, cancels=0,
                forwarded=k, stage=STAGES[k], transitioned=k == 13,
                washMs=2600+lap if k >= 8 else 0,
                pixels=dict(sha256="a"*64, colors=2, nonUniform=True),
            ))

        def check(samples):
            stage.check_rows(samples, steps, touch=True, transition=self.t)

        check(rows)
        for n, changed in ((28, dict(stage=10)), (29, dict(transitioned=True)),
                           (30, dict(endDrops=3)), (31, dict(washMs=2601)),
                           (32, dict(stage=10)), (60, dict(drops=4, endDrops=4)),
                           (62, dict(picks=10, endPicks=10, drops=3, endDrops=3)),
                           (63, dict(transitioned=False))):
            bad = copy.deepcopy(rows)
            bad[n].update(changed)
            with self.subTest(index=n), self.assertRaises(ValueError):
                check(bad)

    def test_real_drag_replay_and_no_second_animation(self):
        self.fixture()
        report = self.run_fixture("observed")
        for value in VESSEL.values():
            self.assertNotIn(value.encode(), h.canonical(report))
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (64, 27, 34))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 20))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for offset in (0, 32):
                group = rows[offset:offset+32]
                self.assertEqual((group[0]["hits"], group[0]["stage"]), (0, 0))
                for n, count in ((27, 11), (28, 12), (29, 12), (30, 13), (31, 13)):
                    row = group[n]
                    self.assertEqual((row["stage"], row["hits"]), (STAGES[count], count))
                    self.assertEqual((row["endPicks"], row["endDrops"]),
                                     (min(count-3, 9), 4 if count == 13 else 3))
                    self.assertIs(row["transitioned"], count == 13)
                    self.assertEqual(row["washMs"], group[19]["washMs"])
                    self.assertEqual(row["pixels"], rows[n]["pixels"])
                self.assertEqual(len({group[n]["pixels"]["sha256"] for n in (27, 29, 31)}), 3)
                self.reject_row(view, plan, offset+29, dict(stage=10))
                self.reject_row(view, plan, offset+31, dict(transitioned=False))
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)


if __name__ == "__main__":
    unittest.main()
