"""Synthetic timed vessel transfer. The existing wash must finish independently."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_touch as touch  # noqa: E402
import helmet_vessel_test as vessel  # noqa: E402

COOK = dict(command="cookpot:fryer", busy="heating", effect="potState",
            finish="finish:heat", done="cooked", nextId="coolrack")
STAGES = vessel.STAGES + (10, 12)
OLD_VESSEL = "90afbd6d4c494c0719986383d46e3254462ac91186a3f63d1473cfd79b355124"

# Use independent clocks for the epoch field in the core and the elapsed duration.
CORE = vessel.prep.wash.extend(vessel.CORE, [
    (b"let washing=null", b"let heating=null, heatStart=0, washing=null"),
    (b"if(current && current.potState!=='diced')",
     b"if(heating || current && current.potState!=='cooked')"),
    (b"if(state.crop.spot==='cookpot')", b"""
    if(state===heating)return {state,source:'fryer'};
    if(state.potState==='cooked')return {state,source:'cookpot',target:'coolrack'};
    if(state.crop.spot==='cookpot')"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && !washing && !heating && current.potState==='diced'
       && current.place==='atrium' && current.crop.spot==='cookpot'
       && a==='cookpot' && b==='fryer'){
        paired='heat';
        return 'cookpot:fryer';
    }"""),
    (b"}else throw Error('WRONG_ACTION');", b"""
    }else if(command==='cookpot:fryer' && paired==='heat'){
        paired=false;
        heatStart=performance.now();
        heating=current={...state,potState:'heating',potRoom:'fryer',potStart:Date.now(),
                         crop:{...crop}};
        return {progress:current,signal:'potState'};
    }else if(command==='finish:heat' && state===heating && state.potState==='heating'){
        if(performance.now()-heatStart<2000)throw Error('EARLY_HEAT');
        heating=null;
        current={...state,potState:'cooked',crop:{...crop}};
        return {progress:current,signal:null};
    }else throw Error('WRONG_ACTION');"""),
])

SCENE = vessel.prep.wash.extend(vessel.SCENE, [
    (b"synced===9));", b"synced===9 || synced===10));"),
    (b"'pear','cookpot'][synced]", b"'pear','cookpot','fryer','cookpot'][synced]"),
    (b"state=next;", b"""
            if(synced>=10){
                check(animated && next.place==='atrium' && next.crop!==state.crop);
                check(next.crop.present && next.crop.grade==='diced' && next.crop.spot==='cookpot');
                check(next.potRoom==='fryer' && Number.isSafeInteger(next.potStart));
                if(synced===10){
                    check(next.potState==='heating' && next.potStart>0 && !('target' in nextGuide));
                    check(state.potState==='diced'&&state.potRoom==='atrium'&&state.potStart===0);
                }else{
                    check(synced===11 && state.potState==='heating' && next.potState==='cooked');
                    check(next.potStart===state.potStart && nextGuide.target==='coolrack');
                }
            }
            state=next;"""),
    (b"if(id==='pear'){", b"""
            if(id==='cookpot'){
                check(active && animated && !selected && synced===10 && cleared===synced);
                selected=true;
                draw('#854374');
                return;
            }
            if(id==='pear'){"""),
    (b"'#1b8b94'][cleared++]", b"'#1b8b94','#208a7a','#775993'][cleared++]"),
    (b".8125,.3125][cleared]", b".8125,.3125,.4375][cleared]"),
    (b"if(selected){", b"""
            if(selected && cleared===10){
                check(start.moved && Math.abs(x-.8125)<.01);
                hooks.drop('cookpot','fryer');
            }else if(selected){"""),
    (b"'paringknife','pear'][cleared]", b"'paringknife','pear','cookpot'][cleared]"),
])


def cook_plan(prior):
    w, y = prior["width"], prior["height"] // 2
    x = round(w * .4375)
    reading = vessel.prep.wash.g.doors.reading
    lap = prior["steps"][:31] + [
        dict(action="click", x=x, y=y), dict(reading(14), visible=True),
        dict(action="drag", x=x, y=y, toX=round(w * .8125), toY=y, ms=200),
        dict(reading(15), visible=True),
    ]
    return dict(prior, steps=lap+[prior["steps"][31]]+copy.deepcopy(lap))


class Cook(unittest.TestCase):
    prepare = vessel.Vessel.prepare
    prepare_home = vessel.Vessel.prepare_home
    handoff = vessel.Vessel.handoff
    run_fixture = vessel.Vessel.run_fixture
    reject_row = vessel.Vessel.reject_row

    def fixture(self, core=CORE, scene=SCENE):
        vessel.Vessel.fixture(self, core)
        (self.modules / "scene.ts").write_bytes(scene)
        self.t["cook"] = COOK.copy()
        self.req["plans"] = [cook_plan(p) for p in self.req["plans"]]

    def test_old_vessel_hash(self):
        vessel.Vessel.fixture(self)
        h.validate(self.req)
        self.assertEqual(h.sha(touch.script(self.req["touch"])), OLD_VESSEL)

    def test_contract(self):
        self.fixture()
        h.validate(self.req)
        self.assertEqual(stage.transition_stages(self.t), STAGES)
        self.assertEqual(touch.script(self.req["touch"]).count(b"run.animate(id)"), 1)
        self.assertEqual(stage.script_issue("MAOE_STAGE_COOK_TIMEOUT", console=True),
                         "CANVAS_COOK_TIMEOUT")
        self.assertEqual(stage.script_issue("MAOE_STAGE_COOK_TIMEOUT", console=False),
                         "SCENE_EXCEPTION")
        for key in COOK:
            bad = copy.deepcopy(self.req["touch"])
            del bad["transition"]["cook"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                touch.validate(bad)
        for change in (
            dict(command="fryer:cookpot"), dict(command="pear:fryer"), dict(finish="potState"),
            dict(effect=None), dict(done="heating"), dict(busy="diced"), dict(done="empty"),
            dict(nextId="atrium"), dict(nextId="cuttingboard"), dict(nextId="cookpot"),
            dict(nextId="fryer"), dict(nextId=""), dict(nextId="a.b"), dict(timer=2000),
        ):
            bad = copy.deepcopy(self.req["touch"])
            bad["transition"]["cook"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                touch.validate(bad)
        del self.t["vessel"]
        with self.assertRaises(ValueError):
            touch.validate(self.req["touch"])
        with self.assertRaises(ValueError):
            stage.transition_stages(self.t)

    def test_no_skip_substitute_or_unbound_extension(self):
        self.fixture()
        h.validate(self.req)
        for case in ("unbound", "click", "source", "distance", "repeat", "read", "oldwait"):
            bad = copy.deepcopy(self.req)
            steps = bad["plans"][0]["steps"]
            if case == "unbound":
                del bad["touch"]["transition"]["cook"]
            for n in (0, 36):
                drag = steps[n+33]
                if case == "click":
                    steps[n+33] = steps[n+31].copy()
                elif case == "source":
                    drag["x"] += 1
                elif case == "distance":
                    drag.update(toX=drag["x"]+12, toY=drag["y"])
                elif case == "repeat" and n:
                    drag["toX"] += 1
                elif case == "read":
                    steps[n+34]["textSha256"] = h.sha(b"14")
                elif case == "oldwait":
                    steps[n+30]["observeMs"] = 3500
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(bad)

    def test_uncommitted_or_rewritten_timing_evidence(self):
        self.fixture()
        steps = self.req["plans"][0]["steps"]
        rows = []
        for n in range(72):
            lap, offset = divmod(n, 36)
            hit = offset and steps[n-1]["action"] in ("click", "drag")
            k = rows[-1]["presses"] + int(hit) if offset else 0
            drops = sum(k >= i for i in (5, 8, 10, 13, 15))
            rows.append(dict(
                round=lap+1, presses=k, hits=k, ready=True, changed=bool(hit or n == 36),
                picks=k-drops, endPicks=k-drops, drops=drops, endDrops=drops, cancels=0,
                forwarded=k, stage=STAGES[k], transitioned=k == 15,
                washMs=2600+lap if k >= 8 else 0, cookMs=2000+4000*lap if k == 15 else 0,
                pixels=dict(sha256="a"*64, colors=2, nonUniform=True),
            ))

        def check(samples):
            stage.check_rows(samples, steps, touch=True, transition=self.t)

        check(rows)
        for n, changes in (
            (31, dict(transitioned=True)), (32, dict(stage=11)), (33, dict(cookMs=2000)),
            (34, dict(cookMs=1999)), (34, dict(stage=11)), (34, dict(washMs=2601)),
            (34, dict(endDrops=4)), (35, dict(cookMs=2001)), (36, dict(cookMs=2000)),
            (36, dict(washMs=2600)), (69, dict(transitioned=True)), (70, dict(cookMs=6001)),
            (70, dict(cookMs=6000.0)), (71, dict(transitioned=False)),
        ):
            bad = copy.deepcopy(rows)
            bad[n].update(changes)
            with self.subTest(index=n), self.assertRaises(ValueError):
                check(bad)
        del rows[0]["cookMs"]
        with self.assertRaises(ValueError):
            check(rows)

    def test_real_selection_transfer_finish_and_replay(self):
        self.fixture()
        report = self.run_fixture("observed")
        for value in COOK.values():
            self.assertNotIn(value.encode(), h.canonical(report))
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (72, 31, 38))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 24))
            self.assertEqual((stats["endPicks"], stats["endDrops"]), (20, 10))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for offset in (0, 36):
                lap = rows[offset:offset+36]
                self.assertEqual((lap[0]["stage"], lap[0]["cookMs"], lap[0]["washMs"]), (0, 0, 0))
                for n, hit in ((31, 13), (32, 14), (33, 14), (34, 15), (35, 15)):
                    row = lap[n]
                    self.assertEqual((row["hits"], row["stage"]), (hit, STAGES[hit]))
                    self.assertEqual((row["endPicks"], row["endDrops"]),
                                     (min(hit-4, 10), 5 if hit == 15 else 4))
                    self.assertIs(row["transitioned"], hit == 15)
                    self.assertEqual(row["washMs"], lap[19]["washMs"])
                    self.assertEqual(row["cookMs"], lap[34]["cookMs"] if hit == 15 else 0)
                    self.assertEqual(row["pixels"], rows[n]["pixels"])
                self.assertTrue(2000 <= lap[34]["cookMs"] <= 6000)
                self.assertEqual(len({lap[n]["pixels"]["sha256"] for n in (31, 33, 35)}), 3)
                self.reject_row(view, plan, offset+32, dict(stage=12))
                self.reject_row(view, plan, offset+34, dict(cookMs=0))
                self.reject_row(view, plan, offset+35, dict(washMs=0))
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)


if __name__ == "__main__":
    unittest.main()
