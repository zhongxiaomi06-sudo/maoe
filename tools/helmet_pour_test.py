"""Synthetic final drag, one delayed award and an independent second lap."""

import asyncio
import copy
import json
import subprocess
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_parcel_test as parcel  # noqa: E402
import helmet_stage as stage  # noqa: E402
import helmet_touch as touch  # noqa: E402
from helmet_surface_test import reading  # noqa: E402
from helmet_wash_test import extend  # noqa: E402

POUR = dict(collection="prizes", wearing="wearing", award="hat", nextId="levelselect",
            command="cookpot:carton", finish="seal", effect="awarded")
STAGES = parcel.STAGES + (19, 21)


def long_waits(plan):
    for step in plan["steps"]:
        if step.get("sceneFrames") == 90:
            step["sceneLimitMs"] = 30000
    return plan


def synthetic_js(script):
    subprocess.run(["node", "--input-type=commonjs", "-"], timeout=10,
                   input="const assert=require('node:assert/strict');\n" + script,
                   text=True, check=True)


# Keep an independent reference to the exact progress object pending completion.
# Restart is permitted only after one award, never on an intermediate callback.
CORE = extend(parcel.CORE, [
    (b"export function initial(){", b"""
let pouring=null, pourStart=0;
export function initial(){"""),
    (b"if(heating || current && current.potState!=='drained')", b"""
    if(heating || pouring || current && (current.potState!=='empty' ||
       current.wearing!=='hat' || current.prizes.length!==1 || current.prizes[0]!=='hat'))"""),
    (b"return current={carton:", b"return current={prizes:[],wearing:null,carton:"),
    (b"export function hint(state){", b"""
export function hint(state){
    if(state===current && state.wearing==='hat')return {state,source:'levelselect'};"""),
    (b"export function combine(a,b){", b"""
export function combine(a,b){
    if(!paired && !washing && !heating && !pouring && a==='cookpot' && b==='carton'
       && current.place==='atrium' && current.potState==='drained'
       && current.potRoom==='coolrack' && current.carton.spot==='coolrack'
       && current.carton.present && current.wearing===null && !current.prizes.length)
        return paired='cookpot:carton';"""),
    (b"if(state.potState!=='drained'){", b"""
    if(command==='cookpot:carton' && paired===command && !pouring){
        paired=false;
        pourStart=performance.now();
        pouring=current={...state,crop:{...state.crop},carton:{...state.carton},
                         prizes:[...state.prizes]};
        return {progress:current,signal:'seal'};
    }
    if(pouring){
        if(state!==pouring || paired || command!=='seal' || performance.now()-pourStart<1100)
            throw Error('INVALID_FINISH');
        pouring=null;
        current={...state,potState:'empty',crop:{...state.crop},carton:{...state.carton},
                 wearing:'hat',prizes:['hat']};
        return {progress:current,signal:'awarded'};
    }
    if(state.potState!=='drained'){"""),
    (b"result.progress.carton=",
     b"result.progress.prizes=[...state.prizes];result.progress.carton="),
    (b"current={...state,place,carton,",
     b"current={...state,place,carton,prizes:[...state.prizes],"),
])

# The carton and vessel are co-located. Only a genuine drag after the vessel
# pick reaches the pair callback. The animation must run once, before settlement.
SCENE = extend(parcel.SCENE, [
    (b"let animated=false,", b"let poured=false,animated=false,"),
    (b"synced===12 || synced===16 || synced===18));",
     b"synced===12 || synced===16 || synced===18 || synced===19));"),
    (b"'carton','cookpot'][synced]", b"'carton','cookpot','cookpot','levelselect'][synced]"),
    (b"if(synced>=13){", b"""
            if(synced>=12){
                check(next.prizes!==state.prizes && state.prizes.length===0 && \
state.wearing===null);
                if(synced<20)check(next.prizes.length===0 && next.wearing===null);
            }
            if(synced>=19){
                check(synced<=20 && animated && poured===(synced===20));
                check(next.crop!==state.crop && next.carton!==state.carton);
                check(next.potStart===state.potStart && next.potStart>0);
                for(const s of [state,next]){
                    check(s.place==='atrium' && s.potRoom==='coolrack');
                    check(s.crop.present && s.crop.grade==='diced' && s.crop.spot==='cookpot');
                    check(s.carton.present && s.carton.spot==='coolrack');
                }
                check(state.potState==='drained');
                if(synced===19){
                    check(next.potState==='drained' && nextGuide.target==='carton');
                }else{
                    check(next.potState==='empty' && !Object.hasOwn(nextGuide,'target'));
                    check(next.wearing==='hat' && next.prizes.length===1 && next.prizes[0]==='hat');
                }
            }else if(synced>=13){"""),
    (b"if(id==='cookpot'){", b"""
            if(id==='cookpot' && synced===19){
                check(active && !selected && !poured && cleared===19);
                selected=true;
                draw('#2d78a1');
                return;
            }
            if(id==='cookpot'){"""),
    (b"'#623e73'][cleared++]", b"'#623e73','#91634b','#39ac6f'][cleared++]"),
    (b"playCut(action){", b"""
        playCut(action){
            if(action==='cookpot:carton'){
                check(active && animated && !poured && !selected && synced===20 && cleared===20);
                poured=true;
                draw('#bd6832');
                return;
            }"""),
    (b".625,.875][cleared]", b".625,.875,.4375][cleared]"),
    (b"if(selected && (cleared===16", b"""
            if(selected && cleared===19){
                check(start.moved && Math.abs(x-.6)<.01);
                hooks.drop('cookpot','carton');
            }else if(selected && (cleared===16"""),
    (b"'carton'][cleared]", b"'carton','cookpot'][cleared]"),
])


def finish_plan(counter):
    steps = counter["steps"]
    w, y = counter["width"], counter["height"] // 2
    x = round(w * .4375)
    lap = steps[:46] + [
        dict(action="click", x=x, y=y), dict(reading(26), visible=True),
        dict(action="drag", x=x, y=y, toX=round(w * .6), toY=y, ms=200),
        dict(reading(27), visible=True),
    ]
    return dict(counter, steps=lap+[steps[46]]+copy.deepcopy(lap))


class Pour(unittest.TestCase):
    prepare = parcel.Parcel.prepare
    prepare_home = parcel.Parcel.prepare_home
    handoff = parcel.Parcel.handoff
    run_fixture = parcel.Parcel.run_fixture

    def setUp(self):
        parcel.Parcel.fixture(self, CORE, SCENE)
        self.counter = self.req["plans"]
        self.req["plans"] = [finish_plan(p) for p in self.counter]
        self.t["parcel"]["stop"] = "finish"
        self.t["pour"] = POUR.copy()

    def test_finish_only_with_bound_pair_and_outcome(self):
        h.validate(self.req)
        self.assertEqual(stage.transition_stages(self.t), STAGES)
        counter = copy.deepcopy(self.req["touch"])
        counter["transition"]["parcel"]["stop"] = "counter"
        del counter["transition"]["pour"]
        h.validate(dict(self.req, touch=counter, plans=self.counter))
        with self.assertRaises(ValueError):
            h.validate(dict(self.req, plans=self.counter))
        for key in POUR:
            option = copy.deepcopy(self.req["touch"])
            del option["transition"]["pour"][key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                touch.validate(option)
        for change in (
            dict(command="carton:cookpot"), dict(command="cookpot:tray"),
            dict(wearing="prizes"), dict(collection="carton"), dict(wearing="potState"),
            dict(collection="__proto__"), dict(collection="prizes.0"), dict(award=""),
            dict(finish=POUR["command"]), dict(effect=POUR["finish"]),
            dict(finish="go:store"), dict(nextId="carton"), dict(delay=1100),
        ):
            option = copy.deepcopy(self.req["touch"])
            option["transition"]["pour"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                touch.validate(option)
        for stop in (*parcel.STOPS, None, "finish"):
            option = copy.deepcopy(self.req["touch"])
            transition = option["transition"]
            if stop is None:
                del transition["parcel"]
            elif stop == "finish":
                del transition["pour"]
            else:
                transition["parcel"]["stop"] = stop
            with self.subTest(stop=stop), self.assertRaises(ValueError):
                touch.validate(option)
            with self.subTest(stop=stop), self.assertRaises(ValueError):
                stage.transition_stages(transition)

    def test_only_final_real_drop_starts_finish(self):
        for plan in self.req["plans"]:
            self.assertTrue(h.browser.compact_laps(plan, self.req["touch"]))
            inline, schedule = h.browser.scene_route(plan, self.t)
            for lap, base in enumerate((0, 51), 1):
                self.assertEqual({n-base: v for n, v in schedule.items() if base+46 <= n < base+50},
                                 {48: (lap, 27)})
                self.assertFalse(set(inline).intersection(range(base+46, base+50)))
        for case in ("click", "source", "distance", "wrong_reading", "wait", "changed_replay"):
            req = copy.deepcopy(self.req)
            for plan in req["plans"]:
                steps = plan["steps"]
                for offset in (0, 51):
                    drag = steps[offset+48]
                    if case == "click":
                        steps[offset+48] = steps[offset+46].copy()
                    elif case == "source":
                        drag["x"] += 1
                    elif case == "distance":
                        drag["toX"] = drag["x"]+12
                    elif case == "wrong_reading":
                        steps[offset+49]["textSha256"] = h.sha(b"26")
                    elif case == "wait":
                        steps[offset+49].update(sceneMs=1100, sceneFrames=12)
                    elif case == "changed_replay" and offset:
                        drag["toX"] -= 1
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(req)

    def test_new_references_survive_the_scene_callbacks(self):
        # Execute the emitted state bridge only, with a synchronous toy core.
        script = touch.script(self.req["touch"]).decode("ascii")
        setup = script[script.index("const config="):script.index("const life=")]
        bind = script[script.index("function bind("):script.index("function frame(")]
        bridge = script[script.index("function field("):script.index("function touch(")]
        synthetic_js(setup + bind + bridge + """
        const guard=ok=>{if(!ok)throw Error("TOUCH")},active=()=>true,publish=()=>{};
        let phase;
        function exercise(where,key){
          const before={place:'atrium',potRoom:'coolrack',potState:'drained',potStart:42,
            crop:{present:true,grade:'diced',spot:'cookpot'},
            carton:{present:true,spot:'coolrack'},prizes:[],wearing:null};
          const hint={source:'cookpot',target:'carton'};
          let next,animated=0;
          function swap(at){if(at===where)next[key]=before[key]}
          const run={stage:19,ready:true,chosen:true,dragged:true,cookEpoch:42,
            washMs:2500,cookMs:2000,washTimer:null,cookTimer:null,pourTimer:null,pourMs:0,
            pending:{id:'cookpot',target:'carton'},
            sync(){swap('sync')},select(){swap('select')},animate(){animated++;swap('animate')}};
          prepare(run,before,hint,()=>{swap('guide');return hint},{
            combine:()=> 'cookpot:carton',
            advance(){next=structuredClone(before);return {progress:next,signal:'seal'}}
          });
          try{run.commit()}finally{clearTimeout(run.pourTimer)}
          assert.equal(run.stage,20);
          assert.equal(animated,1);
        }
        exercise('none');
        for(const where of ['guide','sync','select','animate']){
          for(const key of ['carton','prizes']){
            assert.throws(()=>exercise(where,key),/TOUCH/,where+' '+key)
          }
        }
        """)

    def test_release_clock_and_capture_agree(self):
        # Only synthetic event records enter this isolated monitor harness.
        # Check both a late poll and a duration substituted before capture.
        synthetic_js("""
        const listeners={},addEventListener=(name,f)=>{listeners[name]=f};
        class MutationObserver{disconnect(){} takeRecords(){return []}}
        class Box{
          children=[];dataset={};closest(){return null}checkVisibility(){return true}
          getBoundingClientRect(){
            const x=this===surface?0:100;
            return {x,y:0,left:x,top:0,right:x+100,bottom:100,width:100,height:100}
          }
        }
        class HTMLCanvasElement extends Box{}
        class HTMLOutputElement extends Box{}
        const surface=new HTMLCanvasElement(),reading=new HTMLOutputElement();
        const document={getElementById:key=>({surface,reading})[key],querySelectorAll:()=>[0,1],
          elementFromPoint:x=>x<100?surface:reading};
        let now=0;
        const performance={now:()=>now},innerWidth=200,innerHeight=100;
        const stages=""" + json.dumps(STAGES) + ";\n" + stage.MONITOR + """
        const snapshot=after=>desktopSurface(after,true,stages);
        const data=surface.dataset;
        for(let n=0,drops=0;n<=27;n++){
          if(n){
            const drag=[5,8,10,13,15,17,22,25,27].includes(n);
            const event={isTrusted:true,isPrimary:true,pointerType:'mouse',pointerId:1,
              button:0,buttons:1,target:surface,clientX:10,clientY:5};
            listeners.pointerdown(event);
            if(drag){drops++;event.clientX=40;listeners.pointermove(event)}
            listeners.pointerup({...event,buttons:0});
          }
          reading.textContent=String(n);
          Object.assign(data,{round:'1',ready:'1',presses:String(n),hits:String(n),
            forwarded:String(n),stage:String(stages[n]),transitioned:n===27?'1':'0',
            drops:String(drops),endDrops:String(drops),picks:String(n-drops),
            endPicks:String(n-drops),cancels:'0',washMs:n>=8?'2500':'0',
            cookMs:n>=15?'2000':'0',pourMs:n===27?'1100':'0'});
          if([8,15,27].includes(n)){
            const [probe,key,ms]=n===8?[desktopWash,'washMs',2500]:
              n===15?[desktopCook,'cookMs',2000]:[desktopPour,'pourMs',1100];
            now+=ms+100;
            data[key]=String(ms+4000);
            assert.equal(probe(1,n===27),'invalid');
            now+=8000;
            data[key]=String(ms);
            assert.equal(probe(1,n===27),'complete');
            data[key]=String(ms+1);
            assert.equal(snapshot(false),null);
            data[key]=String(ms);
          }
          assert.ok(snapshot(false));
          assert.equal(snapshot(true),true)
        }
        """)

    def samples(self):
        steps = self.req["plans"][0]["steps"]
        rows = []
        for n in range(102):
            lap, offset = divmod(n, 51)
            hit = offset > 0 and steps[n-1]["action"] in ("click", "drag")
            k = rows[-1]["hits"] + int(hit) if offset else 0
            drops = sum(k >= at for at in (5, 8, 10, 13, 15, 17, 22, 25, 27))
            rows.append(dict(
                round=lap+1, presses=k, hits=k, ready=True, changed=hit or n == 51,
                forwarded=k, picks=k-drops, endPicks=k-drops, drops=drops, endDrops=drops,
                stage=STAGES[k], cancels=0, transitioned=k == 27,
                washMs=2500+lap if k >= 8 else 0, cookMs=2000+lap if k >= 15 else 0,
                pourMs=1100+4000*lap if k == 27 else 0,
                pixels=dict(sha256="a"*64, colors=2, nonUniform=True),
            ))

        return rows

    def test_forged_timers_selection_and_completion(self):
        steps = self.req["plans"][0]["steps"]
        rows = self.samples()

        def check(samples):
            stage.check_rows(samples, steps, touch=True, transition=self.t)

        check(rows)
        for index, change in (
            (46, dict(transitioned=True)), (47, dict(stage=20)), (48, dict(pourMs=1100)),
            (49, dict(stage=20)), (49, dict(endDrops=8)), (49, dict(pourMs=1099)),
            (49, dict(pourMs=1100.0)), (49, dict(washMs=2501)), (49, dict(cookMs=2001)),
            (50, dict(pourMs=1101)), (51, dict(pourMs=1100)), (98, dict(transitioned=True)),
            (100, dict(pourMs=5101)), (101, dict(transitioned=False)),
        ):
            altered = rows.copy()
            altered[index] = dict(rows[index], **change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                check(altered)
        del rows[49]["pourMs"]
        with self.assertRaises(ValueError):
            check(rows)

    def test_both_lap_floors_include_only_sequential_holds_and_sealed_drags(self):
        plan = copy.deepcopy(self.req["plans"][0])
        steps, rows = plan["steps"], self.samples()
        # Use a non-default drag length, with different actual timers per lap.
        steps[48]["ms"] = steps[99]["ms"] = 375
        inline, _ = h.browser.scene_route(plan, self.t)
        results = []
        for i, step in enumerate(steps):
            result = dict(action=step["action"], changed=False)
            if step["action"] == "assert":
                result.update(transition=False, textMatched=True)
                if "sceneMs" in step:
                    result.update(observedMs=step["sceneMs"]+10, observedFrames=step["sceneFrames"])
            elif i in inline:
                result.update(inlineReading=True, textMatched=True, textTransition=True)
            results.append(result)
        holds = sum(r.get("observedMs", 0) for r in results[:50])
        drags = sum(s["ms"] for s in steps[:50] if s["action"] == "drag")
        floors = [holds + drags + sum(rows[end][k] for k in ("washMs", "cookMs", "pourMs"))
                  for end in (50, 101)]
        self.assertEqual(h.browser._check_first_lap(
            steps, self.t, results[:50], [b"x"]*51, rows[:51]), floors[0])
        view = dict(ok=True, accepted=False, origin="offline-https", actions=55, assertions=44,
                    viewport={k: plan[k] for k in ("width", "height")}, transitions=0,
                    steps=results, frames=102, sha256=["a"*64]*102, inlineAssertions=18,
                    textTransitions=18, touch=stage.summary(rows, True), touchFrames=rows)
        if plan.get("subdirectory"):
            view.update(subdirectory=True, mountSha256=h.browser.mount_digest(
                view["viewport"], steps, view["sha256"]))

        def check(elapsed):
            h.check_view(dict(view, lapMs=elapsed), plan, touch=True,
                         transition=self.t, timed_laps=True)

        check(floors)
        check([180000, 180000])
        for lap in (0, 1):
            for missing in (1, drags):
                fake = [180000, 180000]
                fake[lap] = floors[lap] - missing
                with self.subTest(lap=lap, missing=missing), self.assertRaises(ValueError):
                    check(fake)

    def test_explicit_long_waits_only_for_both_large_laps(self):
        small, large = self.req["plans"]
        before = self.handoff()
        self.assertEqual(h.browser.lap_marker([small, large]), 180000)
        long_waits(large)
        after = self.handoff()
        self.assertEqual(before["sha256"], after["sha256"])
        self.assertNotEqual(before["seal"], after["seal"])
        self.assertEqual(h.browser.lap_marker([small, large]), [180000, 240000])
        with self.assertRaises(ValueError):
            h.browser.validate_plan(long_waits(copy.deepcopy(small)), touch=self.req["touch"])
        waits = [s for s in large["steps"] if "sceneLimitMs" in s]
        self.assertEqual(len(waits), 12)
        for value in (30001, None, True, 30000.0):
            with patch.dict(waits[0], sceneLimitMs=value), patch.dict(waits[6], sceneLimitMs=value):
                with self.assertRaises(ValueError):
                    h.validate(self.req)
        partial = copy.deepcopy(large)
        for i in (3, 54):
            del partial["steps"][i]["sceneLimitMs"]
        with self.assertRaises(ValueError):
            h.browser.validate_plan(partial, touch=self.req["touch"])
        for step in large["steps"]:
            if step.get("sceneFrames") == 12:
                step.update(sceneLimitMs=30000)
        with self.assertRaises(ValueError):
            h.validate(self.req)

    def test_scene_wait_limit_is_measured_without_weakening_the_frame_floor(self):
        normal = self.req["plans"][1]["steps"][3]
        longer = dict(normal, sceneLimitMs=30000)
        for step, ms, frames, valid in (
            (normal, 20000, 90, True), (normal, 20001, 90, False),
            (longer, 30000, 90, True), (longer, 30001, 91, False),
            (longer, 30000, 89, False), (longer, 3499, 100, False),
        ):
            sample = dict(elapsedMs=ms, frames=frames)
            self.assertIs(h.browser.valid_scene_wait(sample, step), valid)

    def test_failure_location_is_only_on_a_bound_wait(self):
        b = h.browser
        large = long_waits(self.req["plans"][1])
        short = dict(ok=False, code="CANVAS_SCENE_TIMEOUT")
        diagnostic = dict(short, failedStep=4, failedAction="assert", failedPhase="SCENE",
                          timeoutSource="SCENE")
        for delta in (dict(failedStep=3), dict(failedStep=True), dict(failedAction="drag"),
                      dict(timeoutSource="FRAME"), dict(frames=0), dict(failedPhase="CHECK")):
            with self.assertRaises(ValueError):
                h.check_view(dict(diagnostic, **delta), large, touch=True, transition=self.t)
        with patch.object(b, "observe_desktop", side_effect=[(short, []), (diagnostic, [])]):
            report = self.run_fixture("blocked")
        self.assertEqual(report["views"], [short, diagnostic])
        folder = self.store / "helmet" / "runs" / report["seal"]
        self.assertFalse(list(folder.glob("*.png")))
        self.assertEqual(h.lab.read(folder/"manifest.json", 16_000_000)["lapLimitMs"],
                         [180000, 240000])

    def test_context_close_uses_both_sealed_lap_budgets(self):
        async def check():
            loop = asyncio.get_running_loop()
            start = loop.time()
            for milliseconds in (180000, 240000):
                seconds = milliseconds/1000
                with patch.object(loop, "time", return_value=start) as now:
                    laps = h.browser._LapClock(milliseconds)
                    async with laps.limit:
                        now.return_value = start + seconds - 2
                        laps.split(100000)
                        now.return_value = start + 2*seconds - 5
                        self.assertAlmostEqual(laps.remaining(), 5)
                        self.assertEqual(laps.elapsed(), [milliseconds-2000, milliseconds-3000])
                        now.return_value = start + 2*seconds + 1
                        self.assertEqual(laps.remaining(), 0)
        asyncio.run(check())

    def test_timeout_attribution_survives_only_the_original_failure(self):
        b = h.browser
        large = long_waits(self.req["plans"][1])

        async def simulate(expire, later_error=None):
            @asynccontextmanager
            async def session():
                try:
                    yield None
                finally:
                    if later_error:
                        raise later_error

            async def observe(*args, **kw):
                kw["timing"][0] = "SCENE"
                laps = kw["laps"]
                self.assertEqual(laps.seconds, 240)
                try:
                    if expire:
                        laps.limit.reschedule(asyncio.get_running_loop().time())
                        await asyncio.sleep(1)
                    raise b._RefusalError("CANVAS_SCENE_TIMEOUT")
                except (Exception, asyncio.CancelledError) as exc:
                    kw["location"]["_scene"] = (4, exc)
                    raise

            with patch.object(b, "_browser", session), patch.object(b, "_observe", observe):
                return await b._run({}, dict(width=1920, height=1080), large["steps"],
                                    evidence=True, surface=self.req["touch"])

        for expired in (False, True):
            report, images = asyncio.run(simulate(expired))
            self.assertEqual(images, [])
            self.assertEqual(report["timeoutSource"], "VIEW" if expired else "SCENE")
            h.check_view(report, large, touch=True, transition=self.t)
            with self.assertRaisesRegex(ValueError, "^BROWSER$"):
                asyncio.run(simulate(expired, TimeoutError()))

    def test_real_finish_and_replay(self):
        long_waits(self.req["plans"][1])
        report = self.run_fixture("observed")
        for view, plan in zip(report["views"], self.req["plans"], strict=True):
            self.assertEqual((view["frames"], view["actions"], view["assertions"]), (102, 55, 44))
            self.assertEqual((view["textTransitions"], view["inlineAssertions"]), (18, 18))
            stats = view["touch"]
            self.assertEqual((stats["rounds"], stats["transitions"]), (2, 42))
            self.assertEqual((stats["endPicks"], stats["endDrops"]), (36, 18))
            self.assertEqual((stats["unattributed"], stats["cancels"]), (0, 0))
            for offset in (0, 51):
                lap = view["touchFrames"][offset:offset+51]
                self.assertEqual((lap[0]["stage"], lap[0]["washMs"], lap[0]["cookMs"],
                                  lap[0]["pourMs"]), (0, 0, 0, 0))
                self.assertTrue(1100 <= lap[49]["pourMs"] <= 5100)
                for n, count in enumerate((25, 26, 26, 27, 27), 46):
                    row = lap[n]
                    self.assertEqual((row["hits"], row["stage"]), (count, STAGES[count]))
                    self.assertIs(row["transitioned"], count == 27)
                    self.assertEqual((row["washMs"], row["cookMs"]),
                                     (lap[16]["washMs"], lap[25]["cookMs"]))
                    self.assertEqual(row["pourMs"], lap[49]["pourMs"] if count == 27 else 0)
                    self.assertEqual(row["pixels"], view["touchFrames"][n]["pixels"])
                self.assertEqual(len({lap[n]["pixels"]["sha256"] for n in (46, 48, 50)}), 3)
                elapsed = sum(s.get("observedMs", 0) for s in view["steps"][offset:offset+50])
                elapsed += sum(lap[50][k] for k in ("washMs", "cookMs", "pourMs"))
                forged = copy.deepcopy(view)
                forged["lapMs"][offset//51] = elapsed
                with self.assertRaises(ValueError):
                    h.check_view(forged, plan, touch=True, transition=self.t, timed_laps=True)
        self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)


if __name__ == "__main__":
    unittest.main()
