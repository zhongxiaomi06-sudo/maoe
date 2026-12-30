"""Offline survey handoff with synthetic short and full-length choice decks."""

import asyncio
import copy
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402

CORE = b"""
export function init(){
    return {step:'question',question:0,answers:Array(2).fill(null),reviewPage:0,
            confirmingReset:false,revision:0,reveal:0};
}

export function act(state,action,n){
    if(n!==2 || state.revision!==action.revision)throw Error('BAD_REVISION');
    const next={...state,revision:state.revision+1};
    if(state.step==='result'){
        if(action.type==='confirm')return {...next,confirmingReset:true};
        if(action.type==='reset' && state.confirmingReset)return init();
        throw Error('RESULT_ACTION');
    }
    const i=state.question;
    if(action.type==='choose' && action.question===i && /^[A-D]$/.test(action.choice)){
        const answers=state.answers.slice();
        answers[i]=action.choice;
        return {...next,answers};
    }
    if(action.type==='prev' && i>0)return {...next,question:i-1};
    if(action.type==='next' && i<n-1 && state.answers[i])return {...next,question:i+1};
    if(action.type==='reveal' && i===n-1 && state.answers.every(Boolean)){
        return {...next,step:'result',reveal:state.reveal+1};
    }
    throw Error('QUESTION_ACTION');
}

export function count(questions,answers){
    if(questions.length!==2 || answers.length!==2 || answers[0]!=='A' || answers[1]!=='B')
        throw Error('CHOICES');
    const types=questions.map((q,i)=>q.options.find(o=>o.id===answers[i]).type);
    if(types[0]!==types[1])throw Error('SCORE');
    return {primary:[types[0]],secondary:[],platter:false,totalVotes:types.length,
            entries:[{type:types[0],count:types.length,displayPercent:100}]};
}

export function reviewPair(page){
    if(page!==0)throw Error('PAGE');
    return [2*page,2*page+1];
}
"""


def questionnaire():
    def question(key, prompt, labels, codes):
        return dict(id=key, prompt=prompt, options=[
            dict(id=letter, label=label, type=code)
            for letter, label, code in zip("ABCD", labels, codes, strict=True)
        ])

    return dict(
        questions=[
            question("q1", "从哪一扇窗看清晨？", ["东窗", "西窗", "天窗", "圆窗"],
                     ["SUN", "MOON", "STAR", "CLOUD"]),
            question("q2", "想给小屋添什么？", ["银灯", "暖帘", "挂铃", "软垫"],
                     ["MOON", "SUN", "STAR", "CLOUD"]),
        ],
        results={
            "SUN": dict(title="追光的窗台", subtitle="清晨", description="你让屋里先亮起来。"),
            "MOON": dict(title="月色小灯", subtitle="傍晚", description="你在夜里留一盏灯。"),
            "STAR": dict(title="星光挂铃", subtitle="深夜", description="你听见风的脚步。"),
            "CLOUD": dict(title="云朵靠垫", subtitle="午后", description="你喜欢柔软的角落。"),
        },
    )


def exercise(width, height):
    def click(selector):
        return dict(action="click", selector=selector)

    def prompt(value):
        return dict(action="assert", selector="#prompt", textSha256=h.sha(value.encode()))

    return dict(
        width=width, height=height, subdirectory=True,
        steps=[
            dict(action="wait", selector="#play"),
            prompt("从哪一扇窗看清晨？"),
            click("#pickA"), click("#next"),
            prompt("想给小屋添什么？"),
            click("#pickB"), click("#next"),
            dict(action="wait", selector="#result"),
            dict(action="assert", selector="#result", transition=True),
            prompt("追光的窗台"),
            click("#againStart"), click("#reset"),
            dict(action="assert", selector="#play", transition=True),
            prompt("从哪一扇窗看清晨？"),
        ],
    )


RECOUNT_CORE = b"""
export function init(){
    return {step:'question',question:0,answers:Array(24).fill(null),reviewPage:0,
            confirmingReset:false,revision:0,reveal:0};
}
export function reviewPair(page){
    if(!Number.isInteger(page)||page<0||page>=12)throw Error('PAGE');
    return [2*page,2*page+1];
}
export function act(s,a,n){
    if(n!==24||s.revision!==a.revision)throw Error('REVISION');
    const next={...s,revision:s.revision+1}, i=s.question;
    if(s.step==='result'&&a.type==='review')return {...next,step:'review',reviewPage:0};
    if(s.step==='review'){
        if(a.type==='review-next'&&s.reviewPage<11)return {...next,reviewPage:s.reviewPage+1};
        if(a.type==='edit'&&reviewPair(s.reviewPage).includes(a.question))
            return {...next,step:'question',question:a.question};
    }
    if(s.step==='question'){
        if(a.type==='choose'&&i===a.question&&'ABCD'.includes(a.choice)){
            const answers=s.answers.slice();
            answers[i]=a.choice;
            return {...s,answers};
        }
        if(a.type==='next'&&i<n-1&&s.answers[i])return {...next,question:i+1};
        if(a.type==='reveal'&&i===n-1&&s.answers.every(Boolean))
            return {...next,step:'result',reveal:s.reveal+1};
    }
    throw Error('UNEXPECTED_ACTION');
}
export function count(questions,answers){
    const votes=new Map();
    for(const [i,q] of questions.entries()){
        const code=q.options.find(o=>o.id===answers[i]).type;
        votes.set(code,(votes.get(code)||0)+1);
    }
    const entries=Array.from(votes,([type,count])=>({type,count})).sort((a,b)=>b.count-a.count);
    if(entries[0].count===entries[1].count)throw Error('TIE');
    return {primary:[entries[0].type],secondary:[],platter:false,totalVotes:answers.length,entries};
}
"""


def recount_deck():
    data = questionnaire()
    options = data["questions"][0]["options"]
    data["questions"] = [
        dict(id=f"q{i}", prompt=f"第{i}个房间，选哪扇窗？", options=copy.deepcopy(options))
        for i in range(1, 25)
    ]
    return data


def recount_steps(data):
    def click(selector):
        return dict(action="click", selector=selector)

    def visible(selector):
        return dict(action="assert", selector=selector, transition=True)

    def text(selector, value):
        return dict(action="assert", selector=selector, textSha256=h.sha(value.encode()))

    # Before the last answer SUN and MOON are tied at eight votes each.
    steps = []
    for choice in "A"*8 + "B"*8 + "C"*4 + "D"*3 + "A":
        steps.extend((click("#pick" + choice), click("#next")))
    return steps + [
        visible("#result"), text("#prompt", data["results"]["SUN"]["title"]),
        text("#count", "24 / 24"), click("#reviewBtn"), visible("#review"),
        *(click("#forward") for _ in range(11)), text("#counter", "第 12 页"),
        click("#edit1"), text("#prompt", data["questions"][23]["prompt"]),
        click("#pickB"), text("#count", "24 / 24"), click("#next"),
        visible("#result"), text("#prompt", data["results"]["MOON"]["title"]),
    ]


def keyboard_steps():
    def key(name, selector):
        return dict(action="key", key=name, focus=selector)

    def text(selector, value):
        return dict(action="assert", selector=selector, textSha256=h.sha(value.encode()))

    return [
        key("Tab", "#pickA"), key("Space", "#pickA"), text("#count", "01 / 02"),
        key("Tab", "#pickB"), key("Tab", "#pickC"), key("Tab", "#pickD"),
        key("Tab", "#next"), key("Enter", "#next"),
        text("#counter", "第 2 题"), text("#prompt", "想给小屋添什么？"),
    ]


def shortcut_plan():
    keys = "a"*9 + "b"*8 + "c"*4 + "d"*3
    steps = [dict(action="key", key=k, question=i)
             for i, letter in enumerate(keys, 1) for k in (letter, "Enter")]
    steps.append(dict(action="assert", selector="#result", transition=True))
    for selector, label in (("#prompt", "追光的窗台"), ("#voteMark", "9 / 24 票"),
                            ("#count", "24 / 24")):
        steps.append(dict(action="assert", selector=selector, textSha256=h.sha(label.encode())))
    return steps


class Survey(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        root = self.store / "helmet"
        self.core = root / "modules" / "sample" / "core.ts"
        self.data = root / "data" / "sample.json"
        for folder in (root, self.core.parent.parent, self.core.parent, self.data.parent):
            folder.mkdir(mode=0o700)
        self.raw = json.dumps(questionnaire(), ensure_ascii=False).encode()
        h.save(self.core, CORE)
        h.save(self.data, self.raw)
        self.req = dict(
            survey=dict(title="合成选择", coreSha256=h.sha(CORE), init="init", reduce="act",
                        score="count", pair="reviewPair"),
            modules=dict(source="sample", entry="core.ts", aliases={}),
            data=dict(source="sample", sha256=h.sha(self.raw),
                      fields=["questions", "results"], images={}),
            plans=[exercise(1366, 768), exercise(1920, 1080)],
        )

    def handoff(self, **changes):
        return h.handoff(
            self.store, "fixture", "d" * 40, dict(self.req, **changes),
            lambda online: dict(binding="f" * 64, patches=[]), lambda: None,
        )

    def prepare_recount(self):
        data = recount_deck()
        self.raw = json.dumps(data, ensure_ascii=False).encode()
        self.data.write_bytes(self.raw)
        self.core.write_bytes(RECOUNT_CORE)
        self.req["survey"]["coreSha256"] = h.sha(RECOUNT_CORE)
        self.req["data"]["sha256"] = h.sha(self.raw)
        for plan in self.req["plans"]:
            plan["steps"] = recount_steps(data)
            self.assertEqual(len(plan["steps"]), 72)

    def test_shortcuts_reach_a_scored_result_without_button_clicks(self):
        self.prepare_recount()
        for plan in self.req["plans"]:
            plan["steps"] = shortcut_plan()
        seal = self.handoff()["seal"]
        result = self.handoff(confirm=seal)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        audit = h.audit(self.store, "fixture", seal)
        self.assertTrue(audit["verified"] and audit["readOnly"])
        self.assertFalse(audit["accepted"] or audit["submitted"])
        for plan, view in zip(self.req["plans"], audit["views"], strict=True):
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (48, 4, 53))
            self.assertTrue(all(r["deckMatched"] and r["trusted"] for r in view["steps"][:48]))
            with self.assertRaises(ValueError):
                h.check_view(view, plan)
            for name in ("trusted", "deckMatched"):
                altered = copy.deepcopy(view)
                altered["steps"][47][name] = False
                with self.assertRaisesRegex(ValueError, "CHANGED"):
                    h.check_view(altered, plan, survey=True)

    def test_shortcuts_must_be_a_complete_pair_on_the_bound_deck_only(self):
        for plan in self.req["plans"]:
            plan["steps"] = shortcut_plan()
        with self.assertRaises(ValueError):
            self.handoff()  # only two questions
        self.prepare_recount()
        for plan in self.req["plans"]:
            plan["steps"] = shortcut_plan()
            with self.assertRaises(ValueError):
                h.browser.validate_plan(plan)
        h.validate(self.req)
        for i, change in [(0, {"question": True}), (1, {"key": "a"}), (2, {"key": "r"}),
                          (3, {"ms": 1}), (47, {"question": 1}), (48, {"transition": False}),
                          (50, {"selector": "#next"}), (51, {"textSha256": "a"*64})]:
            req = copy.deepcopy(self.req)
            for plan in req["plans"]:
                plan["steps"][i].update(change)
            with self.subTest(i=i), self.assertRaises(ValueError):
                h.validate(req)
        self.req["plans"][1]["steps"][6]["key"] = "b"
        with self.assertRaises(ValueError):
            h.validate(self.req)

    def test_reject_repeated_or_wrong_vote_entries(self):
        bad = CORE.replace(
            b"{type:types[0],count:types.length,displayPercent:100}",
            b"{type:types[0],count:1},{type:types[0],count:1}",
        )
        self.assertNotEqual(CORE, bad)
        self.core.write_bytes(bad)
        self.req["survey"]["coreSha256"] = h.sha(bad)
        for plan in self.req["plans"]:
            plan["steps"] = plan["steps"][:7]
        result = self.handoff(confirm=self.handoff()["seal"])
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(all(not v["ok"] for v in result["views"]))

    def test_reject_score_or_transition_rewriting_earlier_answers(self):
        for source, replacement, fail_at in (
            (b"const types=questions.map",
             b"answers[0]='B';answers[1]='A';const types=questions.map", 7),
            (b"return {...next,question:i+1}",
             b"{state.answers[0]='C';return {...next,question:i+1}}", 4),
        ):
            with self.subTest(step=fail_at):
                bad = CORE.replace(source, replacement)
                self.assertNotEqual(CORE, bad)
                self.core.write_bytes(bad)
                self.req["survey"]["coreSha256"] = h.sha(bad)
                for plan in self.req["plans"]:
                    plan["steps"] = plan["steps"][:7]
                result = self.handoff(confirm=self.handoff()["seal"])
                self.assertEqual(result["status"], "blocked")
                self.assertTrue(all(not v["ok"] for v in result["views"]))

    def test_pointer_focus_keeps_native_enter_and_ignores_deck_shortcuts(self):
        import helmet_survey

        html, script = helmet_survey.assets(self.req["survey"])
        fixture = CORE.decode().replace("export function", "function")
        fixture += "\nwindow.MAOECore={init,act,count,reviewPair};"
        fixture += "window.MAOEData=" + json.dumps(questionnaire()) + ";"

        async def run():
            async with h.browser._browser() as browser:
                page = await browser.new_page(offline=True, service_workers="block",
                                              viewport=dict(width=1366, height=768))
                await page.set_content(html.decode())
                await page.add_script_tag(content=fixture+script.decode())
                first, second = page.locator("#pickA"), page.locator("#pickB")
                await first.click(timeout=3000)
                for key in ("b", "Enter"):
                    await page.keyboard.press(key)
                    self.assertEqual(await first.get_attribute("aria-pressed"), "true")
                    self.assertEqual(await second.get_attribute("aria-pressed"), "false")
                    self.assertTrue(await page.locator("#pickA:focus").is_visible())
                    self.assertTrue(await page.locator("#guide .native").is_visible())
                await page.keyboard.press("Tab")
                await page.keyboard.press("Enter")
                self.assertEqual(await second.get_attribute("aria-pressed"), "true")
                await page.close()

        asyncio.run(run())

    def session(self):
        self.holds = {"2" * 64: "1" * 64}
        record = {"identity": "origin"}
        stack = self.enterContext(ExitStack())
        stack.enter_context(patch.object(h.fc, "local_git", return_value=nullcontext()))
        stack.enter_context(patch.object(h.lab, "binding",
                            return_value=("folder", "tools", self.store.parent, record)))
        for name in ("lock", "project_lock"):
            stack.enter_context(patch.object(h.lab, name, side_effect=lambda _: nullcontext()))
        for name in ("installed_release", "verified_tool", "linked"):
            stack.enter_context(patch.object(h.lab, name, return_value=True))
        private = h.lab.private
        def sandbox(folder, *args):
            if folder == self.store.parent / ".maoe-independent":
                return self.store
            return private(folder, *args)
        stack.enter_context(patch.object(h.lab, "private", side_effect=sandbox))

        def frozen(base, moving, *, preserve, survey_only=False):
            self.assertEqual((base, moving, preserve), (self.store, False, True))
            if not survey_only:
                raise ValueError("OPEN_ORDER")
            return self.holds.copy()
        stack.enter_context(patch.object(h.registry, "idle", side_effect=frozen))
        return stack.enter_context(patch.object(h, "controller_pipe",
                                   return_value=dict(binding="b" * 64, patches=[])))

    def test_frozen_signature_rechecked_on_preview_confirmation_and_survey_audit(self):
        pipe = self.session()
        def run(req):
            return h.execute("fixture", "d" * 40, req)
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            run({"audit": "a"*64})
        preview = run(self.req)
        seal = preview["seal"]
        self.assertEqual(preview["scope"], "survey")
        self.assertTrue(all(call.args[-2:] == ([], False) for call in pipe.call_args_list))
        hold = self.holds
        self.holds = {}
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            run(dict(self.req, confirm=seal))
        self.assertFalse((self.store / "helmet" / "runs").exists())
        self.holds = hold
        with patch.object(h.browser, "observe_desktop", side_effect=ValueError("LOAD")) as browser:
            outcome = run(dict(self.req, confirm=seal))
            self.assertEqual(browser.call_count, 2)
            self.assertEqual(outcome["status"], "blocked")
            audit = run(dict(surveyAudit=seal))
            self.assertTrue(audit["current"] and audit["verified"] and audit["readOnly"])
            with self.assertRaisesRegex(ValueError, "SOURCE_RECORD"):
                run(dict(surveySources=seal))
            self.holds = {}
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                run(dict(surveyAudit=seal))
            self.assertEqual(browser.call_count, 2)
        self.assertEqual(sum(c.args[-1] for c in pipe.call_args_list), 1)
        self.assertTrue(all(c.args[-2] == [] for c in pipe.call_args_list))

    def test_drift_between_views_retains_claim_and_cannot_repeat_via_assertions(self):
        self.session()
        def run(req):
            return h.execute("fixture", "d" * 40, req)
        seal = run(self.req)["seal"]
        hold = self.holds
        def drift(*args, **kwargs):
            self.holds = {}
            raise ValueError("LOAD")
        with patch.object(h.browser, "observe_desktop", side_effect=drift) as browser:
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                run(dict(self.req, confirm=seal))
            self.holds = hold
            self.assertFalse((self.store / "helmet" / "runs" / seal / "report.json").exists())
            req = copy.deepcopy(self.req)
            req["plans"][0]["steps"].pop()
            another = run(req)["seal"]
            self.assertNotEqual(seal, another)
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                run(dict(req, confirm=another))
            self.assertEqual(browser.call_count, 1)

    def test_original_choices_scoring_and_confirmed_reset_in_both_viewports(self):
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(preview["scope"], "survey")
        self.assertFalse(preview["executed"])
        self.assertEqual((preview["sourceModules"], preview["orders"]), (1, 0))
        seal = preview["seal"]
        result = self.handoff(confirm=seal)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertFalse(result["accepted"] or result["submitted"])
        self.assertEqual((result["modelCalls"], result["orders"]), (0, 0))
        self.assertEqual(result["sha256"], preview["sha256"])
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["assertions"]), (6, 6))
            self.assertEqual(view["frames"], len(plan["steps"]) + 1)
            self.assertEqual(sum(s.get("textMatched", False) for s in view["steps"]), 4)
            self.assertGreaterEqual(view["transitions"], 2)
        self.assertEqual(self.core.read_bytes(), CORE)
        self.assertEqual(self.data.read_bytes(), self.raw)
        folder = self.store / "helmet" / "runs" / seal
        self.assertEqual(h.sha((folder / "game.zip").read_bytes()), result["sha256"])
        receipt = (folder / "receipt.sha256").read_bytes()
        audit = h.audit(self.store, "fixture", seal)
        self.assertTrue(audit["verified"] and audit["readOnly"])
        self.assertFalse(audit["accepted"])
        self.assertEqual(audit["views"], result["views"])
        self.assertEqual((folder / "receipt.sha256").read_bytes(), receipt)
        for text in ("从哪一扇窗看清晨？", "想给小屋添什么？", "追光的窗台"):
            self.assertNotIn(text, json.dumps(audit, ensure_ascii=False))

        # A recomputed report checksum cannot substitute for a missing result assertion.
        report = folder / "report.json"
        changed = json.loads(report.read_bytes())
        changed["views"][0]["steps"][9]["textMatched"] = False
        report.write_bytes(h.canonical(changed))
        (folder / "receipt.sha256").write_bytes(h.sha(report.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.store, "fixture", seal)

    def test_review_last_answer_changes_scored_title_in_both_views_with_frozen_hold(self):
        self.prepare_recount()
        pipe = self.session()
        hold = self.holds.copy()

        def run(req):
            return h.execute("fixture", "d" * 40, req)

        preview = run(self.req)
        self.assertEqual((preview["status"], preview["orders"]), ("preview", 0))
        short = copy.deepcopy(self.req)
        for plan in short["plans"]:
            plan["steps"] = plan["steps"][:51]
        self.assertEqual(run(short)["sha256"], preview["sha256"])
        seal = preview["seal"]
        result = run(dict(self.req, confirm=seal))
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(result["sha256"], preview["sha256"])
        self.assertEqual((result["modelCalls"], result["orders"]), (0, 0))
        self.assertFalse(result["accepted"] or result["submitted"])
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (63, 9, 73))
            steps = view["steps"]
            self.assertTrue(all(steps[i]["transition"] for i in (48, 52, 70)))
            self.assertTrue(all(steps[i]["textMatched"] for i in (49, 50, 64, 66, 68, 71)))
        audit = run(dict(surveyAudit=seal))
        self.assertTrue(audit["verified"] and audit["readOnly"] and audit["current"])
        self.assertEqual(audit["views"], result["views"])
        report = run(dict(surveySources=seal))
        self.assertTrue(report["verified"] and report["readOnly"])
        self.assertEqual((report["files"], report["scope"]), (4, "survey"))
        self.assertFalse(report["historicalRelease"] or report["rightsVerified"]
                         or report["executed"])
        with self.assertRaisesRegex(ValueError, "OPEN_ORDER"):
            run(dict(sources=seal))
        with self.assertRaises(ValueError):
            run(dict(surveySources=seal, confirm=seal))
        self.holds = {}
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            run(dict(surveySources=seal))
        self.holds = hold
        self.assertEqual(self.holds, hold)
        self.assertEqual(sum(c.args[-1] for c in pipe.call_args_list), 1)
        self.assertTrue(all(c.args[-2] == [] for c in pipe.call_args_list))
        self.assertEqual(self.core.read_bytes(), RECOUNT_CORE)
        self.assertEqual(self.data.read_bytes(), self.raw)
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            run(dict(self.req, confirm=seal))

    def test_recount_cannot_extend_other_plans_or_change_any_action(self):
        self.prepare_recount()
        with self.assertRaises(ValueError):
            h.validate(dict(source="sample", plans=self.req["plans"]))
        for case in ("different-view", "previous-item", "same-choice", "repeated-title",
                     "extra", "skip-one", "arbitrary-click", "extra-field", "replace-with-key"):
            plans = copy.deepcopy(self.req["plans"])
            for plan in plans:
                steps = plan["steps"]
                if case == "different-view":
                    if plan["width"] == 1920:
                        steps[0], steps[16] = steps[16], steps[0]
                elif case == "previous-item":
                    steps[65]["selector"] = "#edit0"
                elif case == "same-choice":
                    steps[67]["selector"] = steps[46]["selector"]
                elif case == "repeated-title":
                    steps[-1]["textSha256"] = steps[49]["textSha256"]
                elif case == "extra":
                    steps.append(dict(action="click", selector="#againStart"))
                elif case == "skip-one":
                    steps.pop(54)
                elif case == "arbitrary-click":
                    steps[55]["selector"] = "#return"
                elif case == "extra-field":
                    steps[70]["visible"] = True
                else:
                    steps[69] = dict(action="key", key="Enter", focus="#next")
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.handoff(plans=plans)
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_recount_claims_bound_to_question_and_unique_titles_in_the_projection(self):
        self.prepare_recount()
        for case in ("wrong-question", "duplicate-title", "missing-question", "stale-answer"):
            data = recount_deck()
            if case == "wrong-question":
                data["questions"][-1]["prompt"] = "换过的题干"
            elif case == "duplicate-title":
                data["results"]["STAR"]["title"] = data["results"]["SUN"]["title"]
            elif case == "missing-question":
                del data["questions"][-2:]
            else:
                data["results"]["MOON"]["title"] = "换过的结论"
            raw = json.dumps(data, ensure_ascii=False).encode()
            self.data.write_bytes(raw)
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.handoff(data=dict(self.req["data"], sha256=h.sha(raw)))
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_keyboard_next_disables_itself_on_first_unanswered_page(self):
        for plan in self.req["plans"]:
            plan["steps"] = keyboard_steps()
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]
        ])
        self.assertTrue(result["verified"] and result["current"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        for view, plan in zip(result["views"], self.req["plans"], strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (7, 3, 11))
            steps = view["steps"]
            self.assertTrue(all(steps[i]["focusMatched"] for i in (0, 1, 3, 4, 5, 6, 7)))
            self.assertTrue(all(steps[i]["activated"] for i in (1, 7)))
            self.assertTrue(all(steps[i]["textMatched"] for i in (2, 8, 9)))
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertEqual(audit["views"], result["views"])

    def test_ordinary_page_cannot_opt_into_survey_release_by_matching_controls(self):
        # Same selectors, keys and post-click text, without a controller-bound choice deck.
        page = """<!doctype html><main><p id="counter">第 1 题</p><h1 id="prompt">第一题</h1>
        <span id="count">00 / 02</span><button id="pickA">A</button><button id="pickB">B</button>
        <button id="pickC">C</button><button id="pickD">D</button>
        <button id="next" disabled>下一题</button></main><script>
        const el=id=>document.getElementById(id);
        el("pickA").onclick=e=>{
            if(e.isTrusted){el("count").textContent="01 / 02";el("next").disabled=false}
        };
        el("next").onclick=e=>{
            if(e.isTrusted){
                el("next").disabled=true;
                el("counter").textContent="第 2 题";
                el("prompt").textContent="想给小屋添什么？";
            }
        };
        </script>"""
        plan = dict(width=1366, height=768, subdirectory=True, steps=keyboard_steps())
        view, frames = h.browser.observe_desktop({"index.html": page.encode()}, plan, evidence=True)
        self.assertFalse(view["ok"])
        self.assertEqual((view["code"], view["failedStep"], len(frames)), ("FOCUS", 8, 8))
        h.check_view(view, plan)

    def test_preview_binds_both_input_files_and_confirmation(self):
        seal = self.handoff()["seal"]
        for path in (self.core, self.data):
            original = path.read_bytes()
            with self.subTest(path=path.name):
                try:
                    path.write_bytes(original + b"\n")
                    with self.assertRaises(ValueError):
                        self.handoff()
                finally:
                    path.write_bytes(original)
        changed = dict(self.req["survey"], title="另一次选择")
        with self.assertRaises(ValueError):
            self.handoff(survey=changed, confirm=seal)
        with self.assertRaises(ValueError):
            self.handoff(survey=dict(self.req["survey"], coreSha256="0" * 64))
        with self.assertRaises(ValueError):
            self.handoff(data=dict(self.req["data"], sha256="0" * 64))
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_reject_nonlocal_handlers_patches_and_foreign_sources(self):
        for changes in (
            dict(survey=dict(self.req["survey"], init="core.init")),
            dict(survey=dict(self.req["survey"], reduce="constructor")),
            dict(survey=dict(self.req["survey"], pair="reviewPair()")),
            dict(survey=dict(self.req["survey"], extra=True)),
            dict(orders=["a" * 64]),
            dict(source="other"),
            dict(data=dict(self.req["data"], images={"a" * 64: {}})),
            dict(data=dict(self.req["data"], fields=["questions"])),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                h.validate(dict(self.req, **changes))
        with self.assertRaises(ValueError):
            h.handoff(
                self.store, "fixture", "d" * 40, self.req,
                lambda online: dict(binding="f" * 64, patches=[dict(frame="a" * 64)]),
                lambda: None,
            )
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_require_both_subdirectory_views_and_only_approved_inputs(self):
        for case in ("one", "root", "coordinate", "unbound-key"):
            req = copy.deepcopy(self.req)
            plan = req["plans"][0]
            if case == "one":
                req["plans"].pop()
            elif case == "root":
                for view in req["plans"]:
                    del view["subdirectory"]
            elif case == "coordinate":
                plan["steps"][2] = dict(action="click", x=120, y=120)
            else:
                plan["steps"][2] = dict(action="key", key="Enter")
            with self.subTest(case=case), self.assertRaises(ValueError):
                h.validate(req)

    def test_reject_invalid_questionnaire_even_with_an_updated_data_digest(self):
        original = questionnaire()
        for name in ("odd", "few", "duplicate", "missing-type", "active"):
            changed = copy.deepcopy(original)
            questions = changed["questions"]
            if name == "odd":
                questions.pop()
            elif name == "few":
                questions[0]["options"].pop()
            elif name == "duplicate":
                questions[1]["options"][1]["id"] = "A"
            elif name == "missing-type":
                del changed["results"]["SUN"]
            else:
                questions[0]["prompt"] = "<button>test</button>"
            data = json.dumps(changed, ensure_ascii=False).encode()
            self.data.write_bytes(data)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.handoff(data=dict(self.req["data"], sha256=h.sha(data)))
        self.assertFalse((self.store / "helmet" / "runs").exists())


if __name__ == "__main__":
    unittest.main()
