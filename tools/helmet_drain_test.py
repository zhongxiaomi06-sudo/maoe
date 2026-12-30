"""Two compact synthetic laps through the real post-cook select and rack drop."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_compact_test as compact  # noqa: E402
import helmet_cook_test as cook  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_touch as touch  # noqa: E402
from helmet_surface_test import reading  # noqa: E402
from helmet_wash_test import extend  # noqa: E402

DRAIN = dict(command="cookpot:coolrack", done="drained")
STAGES = cook.STAGES + (12, 13)

# Require a live pair after the independent heat clock and before the only reset.
CORE = extend(cook.CORE, [
    (b"current.potState!=='cooked'", b"current.potState!=='drained'"),
    (b"if(state===heating)", b"""
    if(state.potState==='drained')return {state,source:'portal'};
    if(state===heating)"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && !washing && !heating && current.potState==='cooked'
       && current.place==='atrium' && current.potRoom==='fryer' && current.potStart>0
       && a==='cookpot' && b==='coolrack'){
        paired='drain';
        return 'cookpot:coolrack';
    }"""),
    (b"}else throw Error('WRONG_ACTION');", b"""
    }else if(command==='cookpot:coolrack' && paired==='drain'){
        paired=false;
        current={...state,potState:'drained',potRoom:'coolrack',crop:{...crop}};
        return {progress:current,signal:null};
    }else throw Error('WRONG_ACTION');"""),
])

SCENE = extend(cook.SCENE, [
    (b"synced===10));", b"synced===10 || synced===12));"),
    (b"'fryer','cookpot'][synced]", b"'fryer','cookpot','portal'][synced]"),
    (b"if(synced>=10){", b"""
            if(synced===12){
                check(animated && state.place==='atrium' && next.place===state.place);
                check(state.potRoom==='fryer' && state.potState==='cooked');
                check(next.potRoom==='coolrack' && next.potState==='drained');
                check(next.potStart===state.potStart && next.potStart>0);
                check(next.crop!==state.crop && !Object.hasOwn(nextGuide,'target'));
                for(const c of [state.crop,next.crop]){
                    check(c.present===true && c.grade==='diced' && c.spot==='cookpot');
                }
            }else if(synced>=10){"""),
    (b"synced===10 && cleared===synced", b"(synced===10 || synced===12) && cleared===synced"),
    (b"draw('#854374');", b"draw(synced===12?'#135872':'#854374');"),
    (b"'#775993'][cleared++]", b"'#775993','#35896d'][cleared++]"),
    (b".4375][cleared]", b".4375,null,.8125][cleared]"),
    (b"if(selected && cleared===10){", b"""
            if(selected && cleared===12){
                check(start.moved && Math.abs(x-.4375)<.01);
                hooks.drop('cookpot','coolrack');
            }else if(selected && cleared===10){"""),
    (b"'pear','cookpot'][cleared]", b"'pear','cookpot',null,'cookpot'][cleared]"),
])


def drain_plan(prior):
    w, y = prior["width"], prior["height"] // 2
    x = round(w * .8125)
    steps = prior["steps"]
    middle = len(steps) // 2
    lap = steps[:middle] + [
        dict(action="click", x=x, y=y), dict(reading(16), visible=True),
        dict(action="drag", x=x, y=y, toX=round(w * .4375), toY=y, ms=200),
        dict(reading(17), visible=True),
    ]
    return dict(prior, steps=lap+[steps[middle]]+copy.deepcopy(lap))


class Drain(unittest.TestCase):
    prepare = cook.Cook.prepare
    prepare_home = cook.Cook.prepare_home
    handoff = cook.Cook.handoff
    run_fixture = cook.Cook.run_fixture

    def setUp(self):
        cook.Cook.fixture(self, CORE, SCENE)
        self.long = self.req["plans"]
        self.short = [compact.compact(p) for p in self.long]
        self.req["plans"] = [drain_plan(p) for p in self.short]
        self.t["drain"] = DRAIN.copy()

    def test_binding_and_prior_contract(self):
        h.validate(self.req)
        self.assertEqual(stage.transition_stages(self.t), STAGES)
        bad = copy.deepcopy(self.req["touch"])
        del bad["transition"]["cook"]
        with self.assertRaises(ValueError):
            touch.validate(bad)
        with self.assertRaises(ValueError):
            stage.transition_stages(bad["transition"])
        for binding in (
            None, dict(command=DRAIN["command"]), dict(done="drained"), dict(DRAIN, delay=0),
            dict(DRAIN, command="coolrack:cookpot"), dict(DRAIN, command="cookpot:fryer"),
            *(dict(DRAIN, done=s) for s in ("", "a.b", "empty", "diced", "heating", "cooked")),
        ):
            bad = copy.deepcopy(self.req["touch"])
            bad["transition"]["drain"] = binding
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                touch.validate(bad)
        legacy = copy.deepcopy(self.req["touch"])
        del legacy["transition"]["drain"]
        for plans in (self.short, self.long):
            h.validate(dict(self.req, touch=legacy, plans=plans))
        self.assertEqual(h.sha(touch.script(legacy)),
                         "c0c9bda5a099a6fbfb9df45b6b3d3d2ca6d651c768d4084ef48129196009412e")
        with self.assertRaises(ValueError):
            h.validate(dict(self.req, touch=legacy))

    def test_only_compact_cook_then_identical_pick_and_drag(self):
        h.validate(self.req)
        for plan in self.req["plans"]:
            self.assertTrue(h.browser.compact_laps(plan, self.req["touch"]))
            inline, schedule = h.browser.scene_route(plan, self.t)
            self.assertEqual(inline, {n+i: k for n in (0, 31) for i, k in compact.INLINE.items()})
            self.assertEqual(schedule, {n+i: (1+n//31, k)
                                        for n in (0, 31) for i, k in compact.WAITS.items()})
        for plans in (self.short, self.long, [drain_plan(p) for p in self.long]):
            with self.assertRaises(ValueError):
                h.validate(dict(self.req, plans=plans))
        for case in ("click", "source", "distance", "clock", "select", "commit", "replay"):
            req = copy.deepcopy(self.req)
            for plan in req["plans"]:
                steps = plan["steps"]
                for n in (0, 31):
                    drag = steps[n+28]
                    if case == "click":
                        steps[n+28] = steps[n+26].copy()
                    elif case == "source":
                        drag["x"] += 1
                    elif case == "distance":
                        drag["toX"] = drag["x"]+12
                    elif case == "clock":
                        steps[n+27]["sceneMs"] = 1000
                    elif case == "select":
                        steps[n+27]["textSha256"] = h.sha(b"15")
                    elif case == "commit":
                        steps[n+29]["textSha256"] = h.sha(b"16")
                    elif case == "replay" and n:
                        drag["toX"] += 1
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(req)

    def test_forged_commit_and_timer_rewrites(self):
        # Extend a synthetic T66 receipt in memory. Keep an independent expected
        # trace instead of deriving the new fields from the production checker.
        self.plan = self.short[0]
        prior = compact.Compact.view(self)
        rows = prior["touchFrames"]
        for n in (27, 0):
            rows[n+25]["transitioned"] = rows[n+26]["transitioned"] = False
            selected = dict(rows[n+26], presses=16, forwarded=16, hits=16, picks=11,
                            endPicks=11, changed=True)
            done = dict(selected, presses=17, forwarded=17, hits=17, drops=6, endDrops=6,
                        stage=13, transitioned=True)
            rows[n+27:n+27] = [
                selected, dict(selected, changed=False), done, dict(done, changed=False),
            ]
        steps = self.req["plans"][0]["steps"]
        stage.check_rows(rows, steps, True, transition=self.t)
        for index, change in (
            (25, dict(transitioned=True)), (27, dict(stage=13)), (27, dict(cookMs=2101)),
            (28, dict(washMs=2601)), (29, dict(endDrops=5)), (30, dict(transitioned=False)),
            (31, dict(cookMs=2100)), (58, dict(transitioned=True)), (60, dict(stage=12)),
            (61, dict(cookMs=0)), (61, dict(picks=12, endPicks=12, drops=5, endDrops=5)),
        ):
            bad = rows.copy()
            bad[index] = dict(rows[index], **change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                stage.check_rows(bad, steps, True, transition=self.t)

    def test_real_drain_and_replay_audit(self):
        report = self.run_fixture("observed")
        for value in DRAIN.values():
            self.assertNotIn(value.encode(), h.canonical(report))
        for view in report["views"]:
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (62, 35, 24))
            self.assertEqual((view["inlineAssertions"], view["textTransitions"]), (18, 18))
            self.assertEqual(len(view["lapMs"]), 2)
            self.assertTrue(all(16000 <= ms <= 180000 for ms in view["lapMs"]))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 26))
            self.assertEqual((stats["endPicks"], stats["endDrops"]), (22, 12))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for offset in (0, 31):
                lap = rows[offset:offset+31]
                self.assertEqual((lap[0]["stage"], lap[0]["washMs"], lap[0]["cookMs"]), (0, 0, 0))
                self.assertTrue(2500 <= lap[16]["washMs"] <= 6500)
                self.assertTrue(2000 <= lap[25]["cookMs"] <= 6000)
                for n, hits in enumerate((15, 15, 16, 16, 17, 17), 25):
                    row = lap[n]
                    self.assertEqual((row["hits"], row["stage"]), (hits, STAGES[hits]))
                    self.assertIs(row["transitioned"], hits == 17)
                    self.assertEqual((row["washMs"], row["cookMs"]),
                                     (lap[16]["washMs"], lap[25]["cookMs"]))
                    self.assertEqual(row["pixels"], rows[n]["pixels"])
                self.assertEqual(len({lap[i]["pixels"]["sha256"] for i in (26, 28, 30)}), 3)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)


if __name__ == "__main__":
    unittest.main()
