"""Offline daily dial tests with a disposable schedule, JS core and local binding."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_sources  # noqa: E402

KEY = "fixture"
VIEWS = ((1366, 768), (1920, 1080))
CORE = b"""
export function plan(input){
    const invalid={ok:false,code:"INVALID"};
    if(!input||!Array.isArray(input.locks)||!Number.isInteger(input.minutes)||
       input.minutes<15||input.minutes>120||input.minutes%15!==0)return invalid;
    const locks=input.locks.slice().sort((a,b)=>a.startMin-b.startMin);
    const blocks=[];
    let cursor=0,placed=false,freeMin=0,maxGapMin=0;
    function add(kind,startMin,endMin){blocks.push({kind,startMin,endMin})}
    function gap(end){
        maxGapMin=Math.max(maxGapMin,end-cursor);
        if(!placed&&end-cursor>=input.minutes){
            add("wish",cursor,cursor+input.minutes);
            cursor+=input.minutes;
            placed=true;
        }
        if(cursor<end)add("free",cursor,end);
        freeMin+=end-cursor;
    }
    for(const {kind,startMin,endMin} of locks){
        if(!Number.isInteger(startMin)||!Number.isInteger(endMin)||
           startMin<0||endMin>1440||startMin>=endMin)return invalid;
        if(startMin<cursor)return {ok:false,code:"OVERLAP"};
        gap(startMin);
        add(kind,startMin,endMin);
        cursor=endMin;
    }
    gap(1440);
    if(!placed)return {ok:false,code:"NO_ROOM",blocks,freeMin,maxGapMin};
    return {ok:true,blocks,freeMin,maxGapMin};
}

export function review(input,actualMin,feel){
    if(!Number.isInteger(actualMin)||actualMin<0||actualMin>1440||
       !["drained","same","restored"].includes(feel))return {ok:false,code:"INVALID"};
    const deltaMin=actualMin-input.minutes;
    const nextMinutes=deltaMin<0||feel==="drained"?Math.max(15,input.minutes-15):input.minutes;
    return {ok:true,deltaMin,nextMinutes,nextEnergy:feel==="drained"?"low":input.energy};
}
"""


def schedule():
    times = (("sleep", 0, 480), ("duty", 480, 720), ("care", 765, 810),
             ("duty", 810, 1200), ("recovery", 1320, 1440))
    return dict(wish="pause", energy="steady", minutes=30,
                locks=[dict(kind=k, startMin=a, endMin=b) for k, a, b in times])


def click(name):
    return dict(action="click", selector="#" + name)


def text(name, value, *, change=False):
    step = dict(action="assert", selector="#" + name, textSha256=h.sha(str(value).encode()))
    if change:
        step["textTransition"] = True
    return step


def appeared(name):
    return dict(action="assert", selector="#" + name, transition=True)


def full_day():
    # Independent expected labels and times. Adjacent locks share a boundary.
    slots = (
        ("睡眠", "00:00 – 08:00", 480), ("工作或上课", "08:00 – 12:00", 240),
        ("我的时间", "12:00 – 12:30", 30), ("留白", "12:30 – 12:45", 15),
        ("照顾家人", "12:45 – 13:30", 45), ("工作或上课", "13:30 – 20:00", 390),
        ("留白", "20:00 – 22:00", 120), ("休整", "22:00 – 24:00", 120),
    )
    steps = [text("title", "合成一天"), text("minutes", 30), text("free", 135), text("gap", 120),
             click("start"), appeared("run")]
    for index, (label, span, duration) in enumerate(slots, 1):
        if index > 1:
            steps.append(click("next"))
        steps.extend([text("step", f"{index} / 8"), text("slotTitle", label),
                      text("span", span), text("duration", duration)])
    return steps + [
        text("next", "结束预演"), click("next"), appeared("plan"), appeared("feedback"),
        click("start"), appeared("run"), text("step", "1 / 8"), text("span", slots[0][1]),
    ]


def pair(steps):
    return [dict(width=w, height=hgt, subdirectory=True, steps=copy.deepcopy(steps))
            for w, hgt in VIEWS]


class Dial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        root = self.store / "helmet"
        self.core = root / "modules" / "sample" / "plan.js"
        self.data = root / "data" / "sample.json"
        for folder in (root, self.core.parent.parent, self.core.parent, self.data.parent):
            folder.mkdir(mode=0o700)
        h.save(self.core, CORE)
        h.save(self.data, h.canonical(schedule()))
        self.req = dict(
            dial=dict(title="合成一天", coreSha256=h.sha(CORE)),
            modules=dict(source="sample", entry="plan.js", aliases={}),
            data=dict(source="sample", sha256=h.sha(self.data.read_bytes()),
                      fields=["wish", "energy", "minutes", "locks"], images={}),
            plans=pair(full_day()),
        )

    def handoff(self, **changes):
        return h.handoff(
            self.store, KEY, "d"*40, dict(self.req, **changes),
            lambda online: dict(binding="f"*64, patches=[]), lambda: None,
        )

    def run_pair(self, steps):
        self.req["plans"] = pair(steps)
        preview = self.handoff()
        self.assertEqual((preview["status"], preview["scope"]), ("preview", "dial"))
        self.assertFalse(preview["executed"])
        seal = preview["seal"]
        result = self.handoff(confirm=seal)
        self.assertEqual(result["sha256"], preview["sha256"])
        self.assertEqual(result["status"], "observed",
                         [(v.get("code"), v.get("failedStep")) for v in result["views"]])
        self.assertEqual((result["sourceModules"], result["modelCalls"], result["orders"]),
                         (1, 0, 0))
        self.assertFalse(result["accepted"] or result["submitted"])
        self.assertTrue(result["current"] and result["verified"])
        for view, (w, height) in zip(result["views"], VIEWS, strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"] and view["mountSha256"])
            self.assertEqual(view["viewport"], dict(width=w, height=height))
            self.assertEqual(view["frames"], len(steps)+1)
            self.assertEqual(view["actions"], sum(s["action"] in {"click", "key"} for s in steps))
            self.assertEqual(view["assertions"], sum(s["action"] == "assert" for s in steps))
            self.assertEqual(sum(r.get("textMatched", False) for r in view["steps"]),
                             sum("textSha256" in s for s in steps))
        folder = self.store / "helmet" / "runs" / seal
        receipt = folder / "receipt.sha256"
        before = receipt.read_bytes()
        with patch.object(h.browser, "observe_desktop") as browser:
            audit = h.audit(self.store, KEY, seal)
            sources = helmet_sources.inventory(self.store, KEY, seal)
            browser.assert_not_called()
        self.assertEqual((sources["scope"], sources["sha256"]), ("dial", result["sha256"]))
        self.assertEqual({row["role"] for row in sources["items"]},
                         {"DIAL_HOST", "DIAL_SCRIPT", "DIAL_CORE", "DIAL_DATA"})
        self.assertEqual((sources["counts"]["PROJECTED"], sources["counts"]["GENERATED"]), (2, 2))
        self.assertFalse(sources["rightsVerified"] or sources["accepted"])
        self.assertTrue(audit["readOnly"] and audit["verified"])
        self.assertEqual(audit["views"], result["views"])
        self.assertEqual(receipt.read_bytes(), before)
        self.assertNotIn("合成一天", json.dumps(audit, ensure_ascii=False))
        self.assertEqual(h.sha(self.data.read_bytes()), self.req["data"]["sha256"])
        self.assertEqual(self.core.read_bytes(), CORE)
        return result, folder

    def test_walk_every_interval_then_restart_and_reject_forged_receipt(self):
        result, folder = self.run_pair(full_day())
        @contextmanager
        def session(*args, **kw):
            yield self.store, lambda: None, lambda *_: dict(binding="f"*64, patches=[])

        with patch.object(h, "controller_session", session):
            request = dict(sources=result["seal"])
            self.assertFalse(h.execute(KEY, "d"*40, request)["historicalRelease"])
            self.core.write_bytes(CORE+b" ")
            with self.assertRaises(ValueError):
                h.execute(KEY, "d"*40, request)
            self.assertTrue(h.execute(KEY, "a"*40, request)["historicalRelease"])
            self.core.write_bytes(CORE)
        with self.assertRaisesRegex(ValueError, "^ALREADY_STARTED$"):
            self.handoff(confirm=result["seal"])
        # Even with a fresh receipt checksum, the last assertion cannot disappear.
        report = folder / "report.json"
        changed = json.loads(report.read_bytes())
        changed["views"][1]["steps"][-1]["textMatched"] = False
        report.write_bytes(h.canonical(changed))
        (folder / "receipt.sha256").write_bytes(h.sha(report.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, KEY, result["seal"])

    def test_duration_recalculates_and_exit_preserves_the_adjustment(self):
        self.run_pair([
            text("minutes", 30), click("plus"), text("minutes", 45, change=True),
            text("free", 120, change=True), text("gap", 120), click("start"), appeared("run"),
            text("step", "1 / 7"), click("next"), click("next"),
            text("step", "3 / 7"), text("span", "12:00 – 12:45"), text("duration", 45),
            click("previous"), text("step", "2 / 7"), click("exit"), appeared("plan"),
            text("minutes", 45), click("minus"), text("minutes", 30, change=True),
            text("free", 135, change=True), click("start"), text("step", "1 / 8"),
        ])

    def test_native_keyboard_adjustments_match_focus_and_schedule(self):
        def key(name, control):
            return dict(action="key", key=name, focus="#" + control)

        result, _ = self.run_pair([
            key("Tab", "start"), key("Tab", "minus"), key("Tab", "plus"), key("Space", "plus"),
            text("minutes", 45, change=True), text("free", 120, change=True),
            key("Enter", "plus"), text("minutes", 60, change=True), text("free", 105, change=True),
        ])
        for view in result["views"]:
            self.assertEqual(sum(step.get("focusMatched", False) for step in view["steps"]), 5)
            self.assertEqual(sum(step.get("activated", False) for step in view["steps"]), 2)

    def test_overlap_draft_does_not_replace_a_valid_schedule(self):
        self.run_pair([
            click("lock1"), appeared("edit"), text("from", "08:00"),
            click("fromLess"), text("from", "07:45"), click("apply"),
            dict(action="assert", selector="#invalid"), click("discard"), appeared("plan"),
            text("free", 135), click("start"), text("step", "1 / 8"),
            click("next"), text("span", "08:00 – 12:00"),
        ])

    def test_feedback_only_changes_the_schedule_after_adoption(self):
        self.run_pair([
            click("start"), *(click("next") for _ in range(8)), appeared("feedback"),
            click("feedback"), appeared("review"), text("actual", 30), click("drained"),
            text("suggest", "建议 15 分钟 · 只想轻一点"), text("minutes", 30),
            click("adopt"), appeared("plan"), text("minutes", 15), text("free", 150),
            click("start"), click("next"), click("next"), text("duration", 15),
        ])

    def test_canvas_only_claims_minutes_with_an_actual_slot(self):
        from helmet_dial_view import DRAW

        # Observe the actual drawing calls. An intact list of time blocks does
        # not tell us whether the requested slot is present.
        program = DRAW + """
        const labels=[];
        const ctx = new Proxy({fillText:t=>labels.push(t)}, {
          get(obj,key){return obj[key]||(()=>{})}
        });
        const $=()=>({width:1440,height:1440,getContext:()=>ctx});
        for(const end of [1200,1215,1200]){
          const blocks=[{kind:"duty",startMin:0,endMin:end},
            {kind:end===1200?"wish":"free",startMin:end,endMin:1320},
            {kind:"sleep",startMin:1320,endMin:1440}];
          draw(blocks,-1,{minutes:120});
          console.log(JSON.stringify(labels.slice(-2)));
        }"""
        result = subprocess.run(["node", "-"], input=program, text=True, capture_output=True,
                                check=True, timeout=10)
        slot = ["120", "分钟，留给自己"]
        self.assertEqual([json.loads(s) for s in result.stdout.splitlines()],
                         [slot, ["—", "等待调整"], slot])

    def test_miniature_matches_each_slot_and_never_carries_into_the_plan(self):
        from helmet_dial_view import DRAW

        program = DRAW + """
        const assert=require("node:assert/strict");
        class Path2D{constructor(d){this.d=d}}
        let paths=[], labels=[], level=0;
        const ctx=new Proxy({
          save(){level++},restore(){assert.ok(--level>=0)},
          fill(p){if(p)paths.push(p.d)},stroke(p){if(p)paths.push(p.d)},
          fillText(t){labels.push(t)}
        },{get(obj,key){return obj[key]??(()=>{})}});
        const $=()=>({width:1440,height:1440,getContext:()=>ctx});
        const types=["sleep","duty","care","recovery","free","wish"];
        const blocks=types.map((kind,i)=>({kind,startMin:240*i,endMin:240*(i+1)}));
        function visit(i){
          paths=[];labels=[];
          draw(blocks,i,{minutes:30});
          assert.equal(level,0);
          if(i===-1){
            assert.deepEqual(labels.slice(-2),["30","分钟，留给自己"]);
            assert.equal(paths.length,0);
          }else{
            assert.deepEqual(labels.slice(-2),[String(i*4).padStart(2,"0")+":00","开始时刻"]);
            assert.ok(paths.length>0);
          }
          return JSON.stringify(paths);
        }
        visit(-1);
        const designs=types.map((_,i)=>visit(i));
        assert.equal(new Set(designs).size,6);
        for(const i of [4,3,2,1,0,-1,0,1,-1]){
          const p=visit(i);if(i>=0)assert.equal(p,designs[i]);
        }
        """
        subprocess.run(["node", "-"], input=program, text=True, capture_output=True,
                       check=True, timeout=10)

    def test_exact_fit_shortened_then_restored(self):
        steps = [
            *(click("plus") for _ in range(6)),
            text("minutes", 120), text("free", 45), text("gap", 120),
            click("lock3"), click("toMore"), click("apply"), appeared("error"),
            text("minutesLabel", "所需时长"), text("minutes", 120),
            text("gap", 105), text("free", 150),
            click("lock3"), click("toLess"), click("apply"),
            dict(action="assert", selector="#error", visible=False),
            text("minutesLabel", "我的时间"), text("free", 45), text("gap", 120),
            click("start"), text("step", "1 / 7"),
            *(click("next") for _ in range(5)), text("step", "6 / 7"),
            text("span", "20:00 – 22:00"), text("duration", 120),
        ]
        # Only inspect this synthetic fixture. The engine must never click a
        # disabled action to infer that the corresponding state is forbidden.
        evidence = []
        capture = h.browser._capture_png

        async def record(page, mask, surface, location, index):
            if index and steps[index-1].get("selector") == "#gap":
                evidence.append(await page.locator("#start").is_disabled())
            return await capture(page, mask, surface, location, index)

        with patch.object(h.browser, "_capture_png", record):
            self.run_pair(steps)
        self.assertEqual(evidence, [False, True, False] * 2)

    def test_total_free_time_is_not_a_contiguous_slot(self):
        # The two gaps now span 45 and 30 minutes. Neither can hold a 60-minute wish.
        data = schedule()
        data["locks"][3]["endMin"] = 1290
        self.data.write_bytes(h.canonical(data))
        self.req["data"]["sha256"] = h.sha(self.data.read_bytes())
        self.run_pair([
            text("gap", 45), click("plus"), text("free", 30), click("plus"),
            appeared("error"), text("minutes", 60), text("gap", 45), text("free", 75),
            click("minus"), dict(action="assert", selector="#error", visible=False),
            text("minutes", 45), text("free", 30), click("start"), appeared("run"),
            text("step", "1 / 7"),
        ])

    def test_wrong_totals_cannot_appear_in_a_successful_preview_run(self):
        for bad in (b"freeMin:0,maxGapMin", b"freeMin,maxGapMin:1"):
            core = CORE.replace(b"freeMin,maxGapMin};", bad+b"};")
            self.core.write_bytes(core)
            self.req["dial"]["coreSha256"] = h.sha(core)
            self.req["plans"] = pair([text("minutes", 30)])
            preview = self.handoff()
            result = self.handoff(confirm=preview["seal"])
            self.assertEqual(result["status"], "blocked")
            self.assertTrue(all(not v["ok"] and v["code"] == "SCRIPT" for v in result["views"]))

    def test_invalid_scope_bad_data_and_changed_pins_fail_before_browser(self):
        with patch.object(h.browser, "observe_desktop") as browser:
            for extra in ({"orders": []}, {"source": "sample"}, {"licenses": {}},
                          {"plans": pair(full_day())[:1]},
                          {"dial": dict(self.req["dial"], code="x")},
                          {"dial": dict(self.req["dial"], coreSha256="0"*64)},
                          {"data": dict(self.req["data"], sha256="0"*64)}):
                with self.subTest(field=list(extra)), self.assertRaises(ValueError):
                    self.handoff(**extra)
            for bad in (dict(schedule(), minutes=True), dict(schedule(), minutes=31),
                        dict(schedule(), energy="unknown")):
                raw = h.canonical(bad)
                self.data.write_bytes(raw)
                with self.subTest(value=bad["minutes"]), self.assertRaises(ValueError):
                    self.handoff(data=dict(self.req["data"], sha256=h.sha(raw)))
            self.assertFalse((self.store / "helmet" / "runs").exists())
            browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
