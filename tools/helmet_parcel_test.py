"""Synthetic return through a second door and two pointer-driven carton transfers."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_compact_test as compact  # noqa: E402
import helmet_cook_test as cook  # noqa: E402
import helmet_drain_test as drain  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_touch as touch  # noqa: E402
from helmet_surface_test import reading  # noqa: E402
from helmet_wash_test import extend  # noqa: E402

PARCEL = dict(stop="counter", item="carton", doorId="passage", command="go:store",
              room="store", stockId="fetchcarton", load="carton:tray", unload="carton:coolrack")
STOPS = dict(gate=18, room=19, stock=20, basket=22, back=23, counter=25)
STAGES = drain.STAGES + (14, 15, 16, 16, 17, 18, 18, 19)
HOLDS = {18: (3500, 90), 19: (3500, 90), 20: (1000, 12), 23: (3500, 90)}
PRIOR = "c301fb02140e7beb02aecdbec157c07b47b8eb05cdaf3301bc826719c924017d"

# The two visits to the loft lead to different destinations. Even though both
# use the same portal, the second visit must preserve the drained vessel.
CORE = extend(drain.CORE, [
    (b"return current={potState:'empty'", b"""
    return current={carton:{present:false,spot:'store'},potState:'empty'"""),
    (b"if(state.potState==='drained')return {state,source:'portal'};", b"""
    if(state.potState==='drained'){
        const box=state.carton;
        if(state.place==='loft')return {state,source:'passage'};
        if(state.place==='store'){
            if(!box.present)return {state,source:'fetchcarton'};
            if(box.spot==='store')return {state,source:'carton',target:'tray'};
            return {state,source:'exitgate'};
        }
        if(!box.present)return {state,source:'portal'};
        if(box.spot==='basket')return {state,source:'carton',target:'coolrack'};
        return {state,source:'cookpot',target:'carton'};
    }"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(current.potState==='drained'){
        if(paired || washing || heating || a!=='carton' || !current.carton.present)
            throw Error('BAD_SOURCE');
        if(current.place==='store' && current.carton.spot==='store' && b==='tray')
            return paired='carton:tray';
        if(current.place==='atrium' && current.carton.spot==='basket' && b==='coolrack')
            return paired='carton:coolrack';
        throw Error('BAD_DESTINATION');
    }"""),
    (b"export function advance(state,command){", b"""
export function advance(state,command){
    if(state!==current || state.round!==rounds)throw Error('STALE_PARCEL');
    if(state.potState!=='drained'){
        const result=prepare(state,command);
        result.progress.carton={...state.carton};
        return result;
    }
    let place=state.place;
    const carton={...state.carton};
    if(!paired && place==='atrium' && !carton.present && command==='go:loft'){
        place='loft';
    }else if(!paired && place==='loft' && !carton.present && command==='go:store'){
        place='store';
    }else if(!paired && place==='store' && !carton.present && command==='fetchcarton'){
        carton.present=true;
    }else if(paired===command && command==='carton:tray'){
        carton.spot='basket';
        paired=false;
    }else if(!paired && place==='store' && carton.spot==='basket' && command==='go:atrium'){
        place='atrium';
    }else if(paired===command && command==='carton:coolrack'){
        carton.spot='coolrack';
        paired=false;
    }else throw Error('WRONG_PARCEL_ACTION');
    current={...state,place,carton,crop:{...state.crop}};
    return {progress:current,signal:null};
}
function prepare(state,command){"""),
])

# Keep the prior scene's trusted input probes. Reject a missing select, an
# invented drop or an incorrect guide independently of the adapter's checks.
SCENE = extend(drain.SCENE, [
    (b"synced===12));", b"synced===12 || synced===16 || synced===18));"),
    (b"'cookpot','portal'][synced]", b"""
            'cookpot','portal','passage','fetchcarton','carton','exitgate',
            'carton','cookpot'][synced]"""),
    (b"if(synced===12){", b"""
            if(synced>=13){
                const i=synced-13;
                check(animated && state.potRoom==='coolrack' && state.potState==='drained');
                check(next.potRoom===state.potRoom && next.potState===state.potState);
                check(next.potStart===state.potStart && next.potStart>0);
                check(next.crop!==state.crop && next.carton!==state.carton);
                for(const c of [state.crop,next.crop]){
                    check(c.present===true && c.grade==='diced' && c.spot==='cookpot');
                }
                check(next.place===['loft','store','store','store','atrium','atrium'][i]);
                check(next.carton.present===(i>=2));
                check(next.carton.spot===['store','store','store','basket','basket','coolrack'][i]);
                const target=[null,null,'tray',null,'coolrack','carton'][i];
                if(target)check(nextGuide.target===target);
                else check(!Object.hasOwn(nextGuide,'target'));
            }else if(synced===12){"""),
    (b"if(id==='cookpot'){", b"""
            if(id==='carton'){
                check(active && !selected && synced===cleared && (synced===16 || synced===18));
                selected=true;
                draw(synced===16?'#718f62':'#3e7097');
                return;
            }
            if(id==='cookpot'){"""),
    (b"'#35896d'][cleared++]", b"""
            '#35896d','#147f83','#37aab4','#5c776a','#a66c35','#824367','#623e73'][cleared++]"""),
    (b"null,.8125][cleared]", b"null,.8125,.5,.6875,.25,.3125,.625,.875][cleared]"),
    (b"if(selected && cleared===12){", b"""
            if(selected && (cleared===16 || cleared===18)){
                check(start.moved && Math.abs(x-(cleared===16?.875:.4375))<.01);
                hooks.drop('carton',cleared===16?'tray':'coolrack');
            }else if(selected && cleared===12){"""),
    (b"null,'cookpot'][cleared]", b"""
                    null,'cookpot','portal','passage','fetchcarton','carton','exitgate',
                    'carton'][cleared]"""),
])


def parcel_plan(prior, stop="counter"):
    w, y = prior["width"], prior["height"] // 2
    steps = prior["steps"]
    lap = steps[:30]
    starts = (.5, .6875, .25, .3125, .3125, .625, .875, .875)
    targets = {22: .875, 25: .4375}
    for n in range(18, STOPS[stop]+1):
        click = dict(action="click", x=round(w*starts[n-18]), y=y)
        if n in targets:
            click.update(action="drag", toX=round(w*targets[n]), toY=y, ms=200)
        claim = dict(reading(n), visible=True)
        if n in HOLDS:
            ms, frames = HOLDS[n]
            claim.update(sceneMs=ms, sceneFrames=frames)
        lap.extend((click, claim))
    return dict(prior, steps=lap+[steps[30]]+copy.deepcopy(lap))


class Parcel(unittest.TestCase):
    prepare = cook.Cook.prepare
    prepare_home = cook.Cook.prepare_home
    handoff = cook.Cook.handoff
    run_fixture = cook.Cook.run_fixture

    def fixture(self, core=CORE, scene=SCENE):
        cook.Cook.fixture(self, core, scene)
        self.t.update(drain=drain.DRAIN.copy(), parcel=PARCEL.copy())
        self.prior = [drain.drain_plan(compact.compact(p)) for p in self.req["plans"]]
        self.req["plans"] = [parcel_plan(p) for p in self.prior]

    def test_every_gate_and_prior_bytes(self):
        self.fixture()
        old = copy.deepcopy(self.req["touch"])
        del old["transition"]["parcel"]
        h.validate(dict(self.req, plans=self.prior, touch=old))
        self.assertEqual(h.sha(touch.script(old)), PRIOR)
        for stop, count in STOPS.items():
            self.t["parcel"]["stop"] = stop
            plans = [parcel_plan(p, stop) for p in self.prior]
            with self.subTest(stop=stop):
                h.validate(dict(self.req, plans=plans))
                self.assertEqual(stage.transition_stages(self.t), STAGES[:count+1])
                stride = 31 + 2*(count-17)
                expected = dict(compact.WAITS)
                expected.update({31+2*(k-18): k for k in HOLDS if k <= count})
                for plan, prior in zip(plans, self.prior, strict=True):
                    self.assertEqual(plan["steps"][:30], prior["steps"][:30])
                    self.assertTrue(h.browser.compact_laps(plan, self.req["touch"]))
                    inline, schedule = h.browser.scene_route(plan, self.t)
                    self.assertEqual(inline, {
                        n+i: k for n in (0, stride) for i, k in compact.INLINE.items()
                    })
                    self.assertEqual(schedule, {
                        n+i: (1+n//stride, k) for n in (0, stride) for i, k in expected.items()
                    })

    def test_reject_incomplete_or_substituted_binding(self):
        self.fixture()
        h.validate(self.req)
        for key in PARCEL:
            options = copy.deepcopy(self.req["touch"])
            del options["transition"]["parcel"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                touch.validate(options)
        for change in (
            dict(stop="select"), dict(stop=25), dict(stop=None), dict(extra=True),
            dict(item="crop"), dict(item="place"), dict(item="x.y"),
            dict(room="garden"), dict(doorId="archway"), dict(stockId="__proto__"),
            dict(load="tray:carton"), dict(unload="carton:tray"),
        ):
            options = copy.deepcopy(self.req["touch"])
            options["transition"]["parcel"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                touch.validate(options)
        del self.t["drain"]
        with self.assertRaises(ValueError):
            touch.validate(self.req["touch"])
        with self.assertRaises(ValueError):
            stage.transition_stages(self.t)

    def test_reject_skipped_inputs_waits_and_inconsistent_replay(self):
        self.fixture()
        h.validate(self.req)
        for i, patch in (
            (31, dict(sceneFrames=89)), (33, dict(sceneMs=1000)), (35, dict(sceneFrames=90)),
            (37, dict(textSha256=h.sha(b"22"))), (41, dict(sceneMs=3499)),
            (43, dict(sceneMs=1000, sceneFrames=12)), (45, dict(textSha256=h.sha(b"24"))),
        ):
            req = copy.deepcopy(self.req)
            for n in (0, 47):
                req["plans"][0]["steps"][n+i].update(patch)
            with self.subTest(i=i), self.assertRaises(ValueError):
                h.validate(req)
        for i in (38, 44):
            for case in ("click", "source", "short", "mismatch"):
                req = copy.deepcopy(self.req)
                steps = req["plans"][1]["steps"]
                for n in (0, 47):
                    drag = steps[n+i]
                    if case == "click":
                        steps[n+i] = steps[n+i-2].copy()
                    elif case == "source":
                        drag["x"] += 1
                    elif case == "short":
                        drag["toX"] = drag["x"]+12
                    elif n:
                        drag["toY"] += 1
                with self.subTest(i=i, case=case), self.assertRaises(ValueError):
                    h.validate(req)
        # A longer suffix must not increase the old input budget. The two
        # additional transfers each have a separately bounded duration.
        for indices, ms in (((38,), 1001), ((44,), 1001), ((9, 15), 6000)):
            req = copy.deepcopy(self.req)
            for offset in (0, 47):
                for i in indices:
                    req["plans"][0]["steps"][offset+i]["ms"] = ms
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                h.validate(req)
        self.req["plans"][1] = parcel_plan(self.prior[1], "back")
        with self.assertRaises(ValueError):
            h.validate(self.req)

    def test_forged_deliveries_and_cross_lap_clocks(self):
        self.fixture()
        steps = self.req["plans"][0]["steps"]
        rows = []
        for i in range(94):
            lap, offset = divmod(i, 47)
            click = offset and steps[i-1]["action"] in ("click", "drag")
            hits = rows[-1]["hits"]+int(click) if offset else 0
            drops = sum(hits >= k for k in (5, 8, 10, 13, 15, 17, 22, 25))
            rows.append(dict(
                round=lap+1, presses=hits, forwarded=hits, hits=hits,
                ready=True, changed=bool(click or i == 47), stage=STAGES[hits],
                picks=hits-drops, endPicks=hits-drops, drops=drops, endDrops=drops, cancels=0,
                transitioned=hits == 25, washMs=2501+lap if hits >= 8 else 0,
                cookMs=2001+lap if hits >= 15 else 0,
                pixels=dict(sha256="a"*64, colors=2, nonUniform=True),
            ))
        stage.check_rows(rows, steps, True, transition=self.t)
        for index, changes in (
            (30, dict(transitioned=True)), (31, dict(stage=13)), (33, dict(cookMs=2002)),
            (35, dict(washMs=2502)), (37, dict(stage=17)), (39, dict(endDrops=6)),
            (41, dict(transitioned=True)), (43, dict(stage=19)), (45, dict(transitioned=False)),
            (46, dict(picks=18, endPicks=18, drops=7, endDrops=7)), (47, dict(washMs=2501)),
            (47, dict(cookMs=2001)), (88, dict(stage=17)), (93, dict(cookMs=2001)),
        ):
            bad = rows.copy()
            bad[index] = dict(rows[index], **changes)
            with self.subTest(index=index, changes=changes), self.assertRaises(ValueError):
                stage.check_rows(bad, steps, True, transition=self.t)

    def test_real_counter_transfer_both_laps_and_audit(self):
        self.fixture()
        for step in self.req["plans"][1]["steps"]:
            if step.get("sceneFrames") == 90:
                step["sceneLimitMs"] = 30000
        self.assertEqual(h.browser.lap_marker(self.req["plans"]), [180000, 240000])
        report = self.run_fixture("observed")
        for name in ("item", "doorId", "command", "stockId", "load", "unload"):
            self.assertNotIn(PARCEL[name].encode(), h.canonical(report))
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (94, 51, 40))
            self.assertEqual((view["inlineAssertions"], view["textTransitions"]), (18, 18))
            self.assertEqual(len(view["lapMs"]), 2)
            self.assertTrue(all(27500 <= t <= h.browser.lap_budget(plan) for t in view["lapMs"]))
            rows, stats = view["touchFrames"], view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 38))
            self.assertEqual((stats["endPicks"], stats["endDrops"]), (34, 16))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for offset in (0, 47):
                lap = rows[offset:offset+47]
                self.assertEqual((lap[0]["stage"], lap[0]["washMs"], lap[0]["cookMs"]), (0, 0, 0))
                for hit in range(18, 26):
                    j = 31+2*(hit-18)
                    row, claim = lap[j:j+2]
                    self.assertTrue(row["changed"])
                    self.assertFalse(claim["changed"])
                    self.assertNotEqual(row["pixels"], lap[j-1]["pixels"])
                    for sample in (row, claim):
                        self.assertEqual((sample["hits"], sample["stage"]), (hit, STAGES[hit]))
                        self.assertIs(sample["transitioned"], hit == 25)
                        self.assertEqual((sample["washMs"], sample["cookMs"]),
                                         (lap[16]["washMs"], lap[25]["cookMs"]))
                        self.assertEqual(sample["pixels"], rows[j]["pixels"])
                    if hit in HOLDS:
                        step = view["steps"][offset+j]
                        ms, frames = HOLDS[hit]
                        self.assertGreaterEqual(step["observedMs"], ms)
                        self.assertGreaterEqual(step["observedFrames"], frames)
            expected_limit = 240000 if plan["width"] == 1920 else 180000
            self.assertEqual(h.browser.lap_budget(plan), expected_limit)
            for lap, duration in ((0, 27499), (1, expected_limit+1)):
                bad = copy.deepcopy(view)
                bad["lapMs"][lap] = duration
                with self.subTest(lap=lap), self.assertRaises(ValueError):
                    h.check_view(bad, plan, touch=True, transition=self.t, timed_laps=True)
            if plan["width"] == 1920:
                original = copy.deepcopy(plan)
                for claim in original["steps"]:
                    claim.pop("sceneLimitMs", None)
                bad = dict(view, lapMs=[180001, 180001])
                h.check_view(bad, plan, touch=True, transition=self.t, timed_laps=True)
                with self.assertRaises(ValueError):
                    h.check_view(bad, original, touch=True, transition=self.t, timed_laps=True)
            for key, index, patch in (
                ("steps", 31, dict(observedFrames=89)), ("steps", 82, dict(observedMs=999)),
                ("touchFrames", 86, dict(stage=16)), ("touchFrames", 93, dict(endDrops=7)),
            ):
                bad = copy.deepcopy(view)
                bad[key][index].update(patch)
                with self.subTest(key=key, index=index), self.assertRaises(ValueError):
                    h.check_view(bad, plan, touch=True, transition=self.t, timed_laps=True)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)


if __name__ == "__main__":
    unittest.main()
