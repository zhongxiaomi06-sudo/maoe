"""Two tied leaders and a runner-up in the unmodified, offline survey host."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_survey as survey  # noqa: E402
import helmet_survey_test as deck  # noqa: E402

# Preserve the original reducer, ballots and per-option tally. Return both
# leading ranks in the stable order in which the choices were first seen.
TIED_CORE = deck.RECOUNT_CORE.replace(
    b"""    if(entries[0].count===entries[1].count)throw Error('TIE');
    return {primary:[entries[0].type],secondary:[],platter:false,"""
    b"totalVotes:answers.length,entries};",
    b"""    const tiers=[...new Set(entries.map(e=>e.count))];
    const rank=n=>entries.filter(e=>e.count===n).map(e=>e.type);
    return {primary:rank(tiers[0]),secondary:rank(tiers[1]),platter:false,
            totalVotes:answers.length,entries};""",
)


def story_deck():
    data = deck.recount_deck()
    for code in ("SUN", "MOON", "STAR"):
        item = data["results"][code]
        # Three lines per paragraph at both desktop widths. Keep the last
        # lines distinct so a local inspection can identify the visible story.
        item["description"] = (
            "推开窗的时候，花园里刚下过一阵小雨。石阶上的水正沿着细小的纹路向下流，"
            "树叶在风里轻轻地晃动。你把桌上的书翻到昨天读过的那一页，"
            "又把一枚刚捡来的叶子夹在两页之间，留作今天的记号。"
        )
        item["clarification"] = (
            "隔壁的朋友带来一只浅色的陶碗，里面装着刚从树上摘下来的果子。"
            "你们在窗边坐下，把桌上的书和杯子挪到一旁，"
            "听她慢慢讲完花园里发生的小事。你在纸上画下清早的房间，最后一笔留给了"
            + item["title"] + "。"
        )
    return data


def story_steps(width, height):
    def click(selector):
        return dict(action="click", selector=selector)

    def text(selector, label):
        return dict(action="assert", selector=selector, textSha256=h.sha(label.encode()))

    def wheel(delta):
        return dict(action="wheel", x=round(width * .7), y=round(height * .5), deltaY=delta)

    steps = []
    for choice in "A"*8 + "B"*8 + "C"*5 + "D"*3:
        steps.extend((click("#pick" + choice), click("#next")))
    return steps + [
        dict(action="assert", selector="#result", transition=True),
        text("#prompt", "追光的窗台 · 月色小灯"), text("#voteMark", "并列最高 · 各 8 票"),
        text("#count", "24 / 24"), click("#more"),
        dict(action="assert", selector="#story1", visible=True),
        wheel(360), wheel(2048), wheel(-2048), click("#more"),
        dict(action="assert", selector="#story1", visible=False), text("#count", "24 / 24"),
    ]


class Wrapping(unittest.IsolatedAsyncioTestCase):
    async def test_chinese_endings_and_first_detail(self):
        # Isolate the engine stylesheet. No game module, storage or user text.
        css = survey._PAGE.partition("<style>")[2].partition("</style>")[0]
        async with h.browser._browser() as browser:
            ctx = await browser.new_context(offline=True, service_workers="block")
            try:
                page = await ctx.new_page()
                await page.set_content("""<!doctype html><html lang="zh-CN"><style>""" + css + """
                    </style><main><aside></aside><article><section id="result">
                    <div id="stories"><details open><summary>逐项查看</summary>
                    <section><small>4 / 24 票</small><h2>清晨的窗台</h2>
                    <h3>雨后的天空有了新颜色</h3><p></p><p></p></section>
                    <section>下一项</section></details></div></section></article></main>""")
                for width, height in ((1280, 720), (1366, 768), (1440, 900), (1920, 1080)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    result = await page.evaluate("""async () => {
                      const root=document.getElementById('stories');
                      const ps=[...root.querySelectorAll('p')];
                      const seed='小院的花墙边有条石子路，雨后的叶子挂满了露珠。清晨的风吹进窗里，'
                        +'我把桌上的书翻到画着星星的那一页，慢慢想起了那天一起走过的巷子。';
                      await document.fonts.ready;
                      const range=document.createRange(),short=[];
                      for(const [i,p] of ps.entries()){
                        for(let n=25;n<=(i?44:65);n++){
                          p.textContent=seed.slice(0,n-1)+'。';
                          const lines=new Map();
                          for(let j=0;j<n;j++){
                            range.setStart(p.firstChild,j);range.setEnd(p.firstChild,j+1);
                            const y=range.getBoundingClientRect().top;
                            lines.set(y,1+(lines.get(y)||0))
                          }
                          if(lines.size>1&&[...lines.values()].at(-1)<=2)short.push([i,n])
                        }
                      }
                      range.selectNodeContents(ps[1]);
                      return {short,clearance:root.getBoundingClientRect().bottom-
                        range.getBoundingClientRect().bottom};
                    }""")
                    with self.subTest(width=width):
                        self.assertEqual(result["short"], [])
                        self.assertGreaterEqual(result["clearance"], 14)
            finally:
                await ctx.close()


class Stories(unittest.TestCase):
    def setUp(self):
        self.fixture = deck.Survey()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.assertNotEqual(TIED_CORE, deck.RECOUNT_CORE)
        self.raw = json.dumps(story_deck(), ensure_ascii=False).encode()
        self.fixture.core.write_bytes(TIED_CORE)
        self.fixture.data.write_bytes(self.raw)
        req = self.fixture.req
        req["survey"]["coreSha256"] = h.sha(TIED_CORE)
        req["data"]["sha256"] = h.sha(self.raw)
        self.plans = req["plans"]
        for plan in self.plans:
            plan["steps"] = story_steps(plan["width"], plan["height"])
            self.assertEqual(len(plan["steps"]), 60)

    def split_first_scroll(self, sizes=None):
        for i, plan in enumerate(self.plans):
            if sizes:
                plan["width"], plan["height"] = sizes[i]
                plan["steps"] = story_steps(*sizes[i])
            wheel = plan["steps"][54]
            plan["steps"][54:55] = [dict(wheel, deltaY=dy) for dy in (96, 264)]

    def test_split_rejects_drift_and_mixed_route(self):
        self.split_first_scroll()
        self.assertEqual(self.fixture.handoff()["status"], "preview")
        position = dict(ok=False, code="STORY_POSITION", failedPhase="CAPTURE",
                        failedStep=58, failedAction="wheel")
        h.check_view(position, self.plans[0], survey=True)
        with self.assertRaises(ValueError):
            h.check_view(dict(position, failedStep=59), self.plans[0], survey=True)
        for idx, change in ((54, {"deltaY": 95}), (55, {"deltaY": 265}),
                            (56, {"deltaY": 264}), (57, {"deltaY": 2048}),
                            (58, {"selector": "#next"}), (59, {"visible": True}),
                            (60, {"textSha256": "a"*64})):
            plans = copy.deepcopy(self.plans)
            for plan in plans:
                plan["steps"][idx].update(change)
            with self.assertRaises(ValueError):
                self.fixture.handoff(plans=plans)
        plans = copy.deepcopy(self.plans)
        p = plans[0]
        p["steps"] = story_steps(p["width"], p["height"])
        with self.assertRaises(ValueError):
            self.fixture.handoff(plans=plans)

    def test_first_ending_across_all_four_views(self):
        expected = self.fixture.handoff()["sha256"]
        for sizes in (None, ((1280, 720), (1440, 900))):
            self.split_first_scroll(sizes)
            preview = self.fixture.handoff()
            self.assertEqual(preview["sha256"], expected)
            result = self.fixture.handoff(confirm=preview["seal"])
            self.assertEqual(result["status"], "observed", [
                (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]
            ])
            audit = h.audit(self.fixture.store, "fixture", preview["seal"])
            self.assertTrue(audit["readOnly"] and audit["verified"])
            self.assertEqual(audit["sha256"], expected)
            for plan, view in zip(self.plans, audit["views"], strict=True):
                counts = (view["actions"], view["assertions"], view["frames"])
                self.assertEqual(counts, (54, 7, 62))
                self.assertEqual([(i, s["storyScroll"]) for i, s in enumerate(view["steps"])
                                  if "storyScroll" in s],
                                 [(54, "firstPrimary"), (55, "secondPrimary"),
                                  (56, "secondaryEnd"), (57, "start")])
                for mark in ("secondPrimary", None):
                    forged = copy.deepcopy(view)
                    if mark is None:
                        del forged["steps"][54]["storyScroll"]
                    else:
                        forged["steps"][54]["storyScroll"] = mark
                    with self.assertRaises(ValueError):
                        h.check_view(forged, plan, survey=True)

    def test_expand_read_both_lower_endings_return_and_collapse(self):
        preview = self.fixture.handoff()
        self.assertEqual((preview["scope"], preview["status"]), ("survey", "preview"))
        # The same original host must show the result with and without the scroll checks.
        plain = [dict(p, steps=p["steps"][:52]) for p in self.plans]
        self.assertEqual(self.fixture.handoff(plans=plain)["sha256"], preview["sha256"])
        seal = preview["seal"]
        result = self.fixture.handoff(confirm=seal)
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep"), v.get("failedPhase")) for v in result["views"]
        ])
        self.assertTrue(result["verified"] and result["current"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        folder = self.fixture.store / "helmet" / "runs" / seal
        blob = (folder / "game.zip").read_bytes()
        self.assertEqual(h.sha(blob), preview["sha256"])
        self.assertEqual(result["sha256"], preview["sha256"])
        self.assertEqual(set(h.archive.verify_package(blob)),
                         {"index.html", "maoe-core.js", "maoe-data.js", "maoe-deck.js"})
        receipt = folder / "receipt.sha256"
        before = receipt.read_bytes()
        with patch.object(h.browser, "observe_desktop") as browser:
            audit = h.audit(self.fixture.store, "fixture", seal)
            browser.assert_not_called()
        self.assertTrue(audit["verified"] and audit["readOnly"])
        self.assertEqual(audit["views"], result["views"])
        self.assertEqual(receipt.read_bytes(), before)
        self.assertEqual(self.fixture.core.read_bytes(), TIED_CORE)
        self.assertEqual(self.fixture.data.read_bytes(), self.raw)
        for item in story_deck()["results"].values():
            self.assertNotIn(item["title"], json.dumps(audit, ensure_ascii=False))
        for plan, view in zip(self.plans, audit["views"], strict=True):
            self.assertTrue(view["ok"] and view["subdirectory"] and view["mountSha256"])
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["actions"], view["assertions"], view["frames"]), (53, 7, 61))
            rows = view["steps"]
            self.assertEqual(len(rows), 60)
            self.assertTrue(rows[48]["transition"])
            self.assertTrue(all(rows[i]["textMatched"] for i in (49, 50, 51, 59)))
            self.assertEqual([(i, r["action"], r["storyScroll"]) for i, r in enumerate(rows)
                              if "storyScroll" in r],
                             [(54, "wheel", "secondPrimary"), (55, "wheel", "secondaryEnd"),
                              (56, "wheel", "start")])
            with self.assertRaises(ValueError):
                h.check_view(view, plan)
            for i, mark in ((53, "secondPrimary"), (54, "secondaryEnd"), (55, None), (56, True)):
                forged = copy.deepcopy(view)
                row = forged["steps"][i]
                if mark is None:
                    del row["storyScroll"]
                else:
                    row["storyScroll"] = mark
                with self.subTest(index=i, marker=mark), self.assertRaises(ValueError):
                    h.check_view(forged, plan, survey=True)

        # A fresh report checksum alone must not certify a missing return to the top.
        report = folder / "report.json"
        forged = json.loads(report.read_bytes())
        del forged["views"][1]["steps"][56]["storyScroll"]
        report.write_bytes(h.canonical(forged))
        receipt.write_bytes(h.sha(report.read_bytes()).encode())
        with self.assertRaises(ValueError):
            h.audit(self.fixture.store, "fixture", seal)
        self.assertEqual((folder / "game.zip").read_bytes(), blob)

    def test_incorrect_secondary_rank_refuses_before_scrolling_without_frames(self):
        bad = TIED_CORE.replace(b"secondary:rank(tiers[1])", b"secondary:rank(tiers[2])")
        self.assertNotEqual(bad, TIED_CORE)
        self.fixture.core.write_bytes(bad)
        self.fixture.req["survey"]["coreSha256"] = h.sha(bad)
        preview = self.fixture.handoff()
        report = self.fixture.handoff(confirm=preview["seal"])
        self.assertEqual(report["status"], "blocked")
        expected = dict(ok=False, code="STORY_TARGET", failedStep=55,
                        failedAction="wheel", failedPhase="CHECK")
        self.assertEqual(report["views"], [expected, expected])
        folder = self.fixture.store / "helmet" / "runs" / preview["seal"]
        self.assertFalse(list(folder.glob("*.png")))
        plan = self.plans[0]
        position = dict(expected, code="STORY_POSITION", failedPhase="CAPTURE", failedStep=57)
        h.check_view(position, plan, survey=True)
        for fake in (dict(expected, failedStep=54), dict(expected, failedPhase="CAPTURE"),
                     dict(expected, failedAction="click"), dict(expected, failedStep=55.0),
                     dict(position, failedStep=58), dict(position, frames=0),
                     dict(ok=False, code="STORY_TARGET")):
            with self.assertRaises(ValueError):
                h.check_view(fake, plan, survey=True)
        with self.assertRaises(ValueError):
            h.check_view(position, plan)

    def test_only_the_fixed_dual_route_is_admissible(self):
        for i, changes in (
            (0, dict(selector="#pickE")), (1, dict(selector="#prev")),
            (48, dict(transition=False)), (52, dict(selector="#reviewBtn")),
            (53, dict(visible=False)), (54, dict(deltaX=0)), (54, dict(deltaY=361)),
            (55, dict(deltaY=-2048)), (56, dict(deltaY=2048)),
            (57, dict(selector="#againStart")), (58, dict(visible=True)),
        ):
            plans = copy.deepcopy(self.plans)
            for p in plans:
                p["steps"][i].update(changes)
            with self.subTest(index=i, changes=changes), self.assertRaises(ValueError):
                self.fixture.handoff(plans=plans)
        for case in ("x", "y", "swap", "missing", "extra"):
            plans = copy.deepcopy(self.plans)
            steps = plans[1]["steps"]
            if case in ("x", "y"):
                steps[54][case] += 1
            elif case == "swap":
                steps[0], steps[16] = steps[16], steps[0]  # Same votes, different order.
            elif case == "missing":
                del steps[56]
            else:
                steps.append(steps[-1].copy())
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.fixture.handoff(plans=plans)
        self.assertFalse((self.fixture.store / "helmet" / "runs").exists())

    def test_ballots_and_totals_are_checked_before_dispatch(self):
        for case in ("single", "third-leader", "second-tie", "votes", "count", "final-count"):
            plans = copy.deepcopy(self.plans)
            for p in plans:
                steps = p["steps"]
                if case == "single":
                    steps[0]["selector"] = "#pickB"
                elif case == "third-leader":
                    for i in (42, 44, 46):
                        steps[i]["selector"] = "#pickC"
                elif case == "second-tie":
                    steps[40]["selector"] = "#pickD"
                else:
                    i = {"votes": 50, "count": 51, "final-count": 59}[case]
                    steps[i]["textSha256"] = h.sha(b"wrong")
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.fixture.handoff(plans=plans)
        # Bind the vote check to the actual projected type, not the answer letter.
        for case in ("changed-type", "SUN", "MOON", "STAR"):
            data = story_deck()
            if case == "changed-type":
                data["questions"][0]["options"][0]["type"] = "STAR"
            else:
                del data["results"][case]["clarification"]
            raw = json.dumps(data, ensure_ascii=False).encode()
            self.fixture.data.write_bytes(raw)
            with self.subTest(projection=case), self.assertRaises(ValueError):
                self.fixture.handoff(data=dict(self.fixture.req["data"], sha256=h.sha(raw)))
        self.assertFalse((self.fixture.store / "helmet" / "runs").exists())


if __name__ == "__main__":
    unittest.main()
