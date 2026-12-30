"""Synthetic original-core transition checks in the offline touch observer."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_touch_test as touch  # noqa: E402
from helmet_surface_test import reading  # noqa: E402

MAPPING = dict(
    act="advance", sync="refresh", select="choose", result="progress", effect="signal",
    position="place", guideSource="source", origin="atrium", pickId="portal",
    command="go:loft", destination="loft",
)

CORE = b"""
let rounds=0, applied=0;
export function initial(){return {round:++rounds,place:'atrium'}}
export function hint(state){
    return {state,source:state.place==='atrium'?'portal':'lamp'};
}
export function advance(state,command){
    if(state.round!==rounds || ++applied!==rounds || state.place!=='atrium' ||
       command!=='go:loft') throw Error('WRONG_ACTION');
    return {progress:{round:state.round,place:'loft'},signal:null};
}
"""

# Draw the new color only after the handle has observed the updated guide
# and subsequently cleared the selection. Keep the original pointer probes.
SCENE = touch.SCENE.replace(
    b"draw('#347856');", b""
).replace(
    b"hooks.pick('item');", b"hooks.pick('portal');"
).replace(
    b"let active=true,", b"let synced=false, cleared=false; let active=true,"
).replace(
    b"forward(type,event){", b"""
        refresh(next, nextGuide){
            check(active && !synced && next!==state && state.place==='atrium');
            check(next.round===state.round && next.place==='loft');
            check(nextGuide.state===next && nextGuide.source==='lamp');
            synced=true;
        },
        choose(id){
            check(active && synced && !cleared && id===null);
            cleared=true;
            draw('#347856');
        },
        forward(type,event){"""
)

SECOND = dict(pickId="archway", command="go:garden", destination="garden")
PAIRED_CORE = b"""
let rounds=0, current=null;
export function initial(){
    if(current && current.place!=='garden')throw Error('EARLY_RESET');
    return current={round:++rounds, place:'atrium'};
}
export function hint(state){
    if(state!==current)throw Error('STALE');
    return {state,source:state.place==='atrium'?'portal':state.place==='loft'?'archway':'lamp'};
}
export function advance(state,command){
    const first=state.place==='atrium';
    if(state!==current || state.round!==rounds || (!first && state.place!=='loft') ||
       command!==(first?'go:loft':'go:garden'))throw Error('WRONG_ACTION');
    current={round:rounds,place:first?'loft':'garden'};
    return {progress:current,signal:null};
}
"""

# A genuine second hit requires the first sync and deselection, at a new position.
# The late callback from the disposed instance must not count in the second round.
PAIRED_SCENE = touch.SCENE.replace(
    b"let active=true,", b"let synced=0, cleared=0; let active=true,"
).replace(
    b"forward(type,event){", b"""
        refresh(next, nextGuide){
            check(active && synced===cleared && synced<2 && next!==state);
            check(state.place===(synced===0?'atrium':'loft'));
            check(next.round===state.round && next.place===(synced===0?'loft':'garden'));
            check(nextGuide.state===next && nextGuide.source===(synced===0?'archway':'lamp'));
            state=next;
            synced++;
        },
        choose(id){
            check(active && synced===cleared+1 && id===null);
            cleared++;
            draw(cleared===1?'#347856':'#993749');
        },
        forward(type,event){"""
).replace(
    b"if(Math.abs(start.x-.5)<.01 && Math.abs(x-.5)<.01){", b"""
            const target=cleared===0 ? 0.5 : 0.75;
            if(Math.abs(start.x-target)<.01 && Math.abs(x-target)<.01){"""
).replace(
    b"draw('#347856');", b""
).replace(
    b"hooks.pick('item');", b"if(cleared===0)hooks.pick('portal');else hooks.pick('archway');"
).replace(
    b"viewer.dispose();", b"viewer.dispose();setTimeout(()=>hooks.pick('portal'),20);"
)


def plan(width, height, repeat=True):
    point = dict(action="click", x=width // 2, y=height // 2)
    steps = [
        dict(action="wait", selector="#reading"), reading(0),
        point, reading(1, True),
        dict(action="click", selector="#restart"), reading(0, True),
    ]
    if repeat:
        steps.extend([point.copy(), reading(1, True)])
    return dict(width=width, height=height, subdirectory=True, steps=steps)


def paired_plan(width, height):
    first = dict(action="click", x=width // 2, y=height // 2)
    second = dict(action="click", x=round(3 * width / 4), y=height // 2)
    steps = [
        dict(action="wait", selector="#reading"), reading(0),
        first, reading(1, True), second, reading(2, True),
        dict(action="click", selector="#restart"), reading(0, True),
        first.copy(), reading(1, True), second.copy(), reading(2, True),
    ]
    return dict(width=width, height=height, subdirectory=True, steps=steps)


class Transition(unittest.TestCase):
    handoff = touch.Touch.handoff

    def test_frame_timeout_drops_all_images_even_after_real_pick(self):
        from unittest.mock import patch

        from playwright.async_api import Page
        from playwright.async_api import TimeoutError as FrameTimeout

        self.fixture()
        screenshot = Page.screenshot
        attempts = {1366: 0, 1920: 0}

        async def expire(page, **kwargs):
            width = page.viewport_size["width"]
            attempts[width] += 1
            if width == 1920 or attempts[width] >= 4:
                raise FrameTimeout("confidential")
            return await screenshot(page, **kwargs)

        with patch.object(Page, "screenshot", expire):
            result = self.run_fixture("blocked")
        self.assertEqual(attempts, {1366: 4, 1920: 1})
        self.assertEqual(result["next"], "CHECK_HOST")
        self.assertEqual(result["views"], [
            dict(ok=False, code="CANVAS_CAPTURE_TIMEOUT", timeoutSource="FRAME",
                 failedPhase="CAPTURE", failedStep=i, failedAction=a)
            for i, a in ((3, "click"), (0, "initial"))
        ])
        folder = self.store / "helmet" / "runs" / result["seal"]
        self.assertFalse(list(folder.glob("*.png")))
        self.assertNotIn(b"confidential", (folder / "report.json").read_bytes())

    def fixture(self, scene=SCENE, core=CORE, *, repeat=True):
        touch.Touch.fixture(self, scene)
        (self.modules / "core.ts").write_bytes(core)
        self.req["touch"]["transition"] = MAPPING.copy()
        self.req["plans"] = [plan(w, h, repeat) for w, h in ((1366, 768), (1920, 1080))]

    def paired_fixture(self, scene=PAIRED_SCENE, core=PAIRED_CORE):
        self.fixture(scene, core)
        self.req["touch"]["transition"]["next"] = SECOND.copy()
        self.req["plans"] = [paired_plan(w, h) for w, h in ((1366, 768), (1920, 1080))]

    def run_fixture(self, expected):
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        result = self.handoff(confirm=preview["seal"])
        self.assertEqual(result["status"], expected, [v.get("code") for v in result["views"]])
        self.assertEqual((result["modelCalls"], result["orders"]), (0, 0))
        self.assertFalse(result["accepted"])
        self.assertEqual(len(result["views"]), 2)
        audit = h.audit(self.store, "fixture", preview["seal"])
        self.assertTrue(audit["verified"] and audit["readOnly"])
        self.assertEqual(audit["views"], result["views"])
        self.assertFalse(audit["accepted"])
        for value in ("atrium", "portal", "loft", "go:loft", "lamp", *SECOND.values()):
            self.assertNotIn(value.encode(), h.canonical(audit))
        return result

    def test_two_picks_commit_in_order_and_restart_repeats_both(self):
        self.paired_fixture()
        result = self.run_fixture("observed")
        expected = [0, 0, 0, 1, 1, 2, 2, 0, 0, 1, 1, 2, 2]
        for view in result["views"]:
            summary, rows = view["touch"], view["touchFrames"]
            self.assertEqual((view["actions"], view["textTransitions"]), (5, 5))
            self.assertEqual((summary["rounds"], len(rows)), (2, len(expected)))
            for key in ("presses", "forwarded", "picks", "endPicks", "hits", "transitions"):
                self.assertEqual(summary[key], 4)
            for key in ("drops", "endDrops", "cancels", "unattributed"):
                self.assertEqual(summary[key], 0)
            pixels = [rows[i]["pixels"]["sha256"] for i in (0, 3, 5)]
            self.assertEqual(len(set(pixels)), 3)
            for i, (row, stage) in enumerate(zip(rows, expected, strict=True)):
                self.assertIs(type(row["stage"]), int)
                self.assertIs(row["transitioned"], stage == 2)
                self.assertEqual(row["round"], 1 if i < 7 else 2)
                for key in ("stage", "presses", "forwarded", "picks", "endPicks", "hits"):
                    self.assertEqual(row[key], stage)
                self.assertTrue(row["ready"] and row["pixels"]["nonUniform"])
                self.assertEqual(row["pixels"]["sha256"], pixels[stage])
        self.assertEqual(h.inputs(self.store, "demo"), self.originals)
        self.assertEqual((self.modules / "core.ts").read_bytes(), PAIRED_CORE)
        self.assertEqual((self.modules / "scene.ts").read_bytes(), PAIRED_SCENE)
        self.reject_paired_tampering(result["seal"])

    def reject_paired_tampering(self, seal):
        folder = self.store / "helmet" / "runs" / seal
        report, receipt = folder / "report.json", folder / "receipt.sha256"
        original = report.read_bytes()
        for index, fields in (
            (3, dict(stage=True)), (3, dict(transitioned=True)), (4, dict(stage=2)),
            (5, dict(endPicks=1)), (7, dict(stage=1)), (9, dict(round=1)),
            (11, dict(stage=1, transitioned=False)), (12, dict(stage=2.0)),
            (None, dict(transitions=2)), (None, None),
        ):
            with self.subTest(index=index, fields=fields):
                obj = h.json.loads(original)
                view = obj["views"][1]
                if fields is None:
                    for row in view["touchFrames"]:
                        del row["stage"]
                elif index is None:
                    view["touch"].update(fields)
                else:
                    view["touchFrames"][index].update(fields)
                report.write_bytes(h.canonical(obj))
                receipt.write_bytes(h.sha(report.read_bytes()).encode())
                with self.assertRaises(ValueError):
                    h.audit(self.store, "fixture", seal)

    def test_two_pick_mapping_and_path_are_sealed(self):
        self.paired_fixture()
        h.validate(self.req)
        for second in (
            None, {}, dict(SECOND, origin="loft"), dict(SECOND, next=SECOND),
            dict(SECOND, destination="atrium"), dict(SECOND, command="bad.action"),
            dict(SECOND, pickId="constructor"), dict(SECOND, destination=False),
            *(dict(SECOND, **{key: MAPPING[key]}) for key in SECOND),
        ):
            req = copy.deepcopy(self.req)
            req["touch"]["transition"]["next"] = second
            with self.subTest(second=second), self.assertRaises(ValueError):
                h.validate(req)
        for indices in (
            [2, 6, 8], [2, 4, 6, 8], [2, 6, 4, 8, 10], [2, 4, 6, 10, 8],
            [2, 4, 6, 8, 10, 10], [2, 4, 2, 8, 10],
        ):
            req = copy.deepcopy(self.req)
            steps = req["plans"][1]["steps"]
            req["plans"][1]["steps"] = [steps[i] for i in indices]
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                h.validate(req)
        for substitute in (
            dict(action="click", selector="#surface"), dict(action="key", key="Enter"),
        ):
            req = copy.deepcopy(self.req)
            steps = req["plans"][0]["steps"]
            steps[4] = steps[10] = substitute
            with self.subTest(substitute=substitute), self.assertRaises(ValueError):
                h.validate(req)
        preview = self.handoff()
        self.req["touch"]["transition"]["next"]["command"] = "go:other"
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.handoff(confirm=preview["seal"])
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_wrong_missing_duplicate_or_late_second_pick_cannot_commit(self):
        pick = b"hooks.pick('archway');"
        for label, replacement in (
            ("first-again", b"hooks.pick('portal');"),
            ("missing", b"{}"),
            ("duplicate", b"{" + pick + pick + b"}"),
            ("late", b"setTimeout(()=>hooks.pick('archway'),0);"),
        ):
            with self.subTest(case=label):
                scene = PAIRED_SCENE.replace(pick, replacement)
                self.assertNotEqual(scene, PAIRED_SCENE)
                self.paired_fixture(scene)
                result = self.run_fixture("blocked")
                self.assertTrue(all(not v["ok"] for v in result["views"]))

    def test_second_action_needs_exact_guide_state_effect_and_sync(self):
        for original, replacement in (
            (b"?'archway':'lamp'", b"?'other':'lamp'"),
            (b"place:first?'loft':'garden'", b"place:first?'loft':'atrium'"),
            (b"signal:null", b"signal:first?null:'delayed'"),
            (b"synced++;", b"if(++synced===2)throw Error('SYNC');"),
        ):
            with self.subTest(case=original):
                core = PAIRED_CORE.replace(original, replacement)
                scene = PAIRED_SCENE.replace(original, replacement)
                self.assertNotEqual((core, scene), (PAIRED_CORE, PAIRED_SCENE))
                self.paired_fixture(scene, core)
                result = self.run_fixture("blocked")
                self.assertTrue(all(not v["ok"] for v in result["views"]))

    def test_real_pick_restart_and_repeated_pick_reach_the_original_handle(self):
        for repeat in (False, True):
            with self.subTest(repeat=repeat):
                self.fixture(repeat=repeat)
                result = self.run_fixture("observed")
                for view in result["views"]:
                    total = 2 if repeat else 1
                    summary, rows = view["touch"], view["touchFrames"]
                    self.assertEqual(summary["rounds"], 2)
                    for key in ("presses", "forwarded", "picks", "endPicks", "transitions"):
                        self.assertEqual(summary[key], total)
                    for key in ("unattributed", "drops", "cancels"):
                        self.assertEqual(summary[key], 0)
                    self.assertEqual(view["textTransitions"], total + 1)
                    expected = [False, False, False, True, True, False, False]
                    if repeat:
                        expected += [True, True]
                    self.assertEqual(len(rows), len(expected))
                    for i, (row, reached) in enumerate(zip(rows, expected, strict=True)):
                        self.assertNotIn("stage", row)
                        self.assertIs(row["transitioned"], reached)
                        self.assertEqual((row["round"], row["hits"]), (1 + (i >= 5), int(reached)))
                        self.assertTrue(row["pixels"]["nonUniform"])
                        digest = rows[3 if reached else 0]["pixels"]["sha256"]
                        self.assertEqual(row["pixels"]["sha256"], digest)
                    self.assertNotEqual(rows[0]["pixels"]["sha256"], rows[3]["pixels"]["sha256"])
                self.assertEqual(h.inputs(self.store, "demo"), self.originals)
                self.assertEqual((self.modules / "scene.ts").read_bytes(), SCENE)
                self.assertEqual((self.modules / "core.ts").read_bytes(), CORE)
                self.reject_rewritten_evidence(result["seal"])

    def reject_rewritten_evidence(self, seal):
        folder = self.store / "helmet" / "runs" / seal
        report, receipt = folder / "report.json", folder / "receipt.sha256"
        original = report.read_bytes()
        for mode in ("removed", "early", "restart", "summary"):
            with self.subTest(change=mode):
                obj = h.json.loads(original)
                view = obj["views"][0]
                rows = view["touchFrames"]
                if mode == "removed":
                    del view["touch"]["transitions"]
                    for row in rows:
                        del row["transitioned"]
                elif mode == "summary":
                    view["touch"]["transitions"] += 1
                else:
                    rows[2 if mode == "early" else 5]["transitioned"] = True
                report.write_bytes(h.canonical(obj))
                receipt.write_bytes(h.sha(report.read_bytes()).encode())
                with self.assertRaises(ValueError):
                    h.audit(self.store, "fixture", seal)

    def test_preflight_rejects_ambiguous_bindings_and_unrelated_or_unpaired_input(self):
        self.fixture()
        for key in MAPPING:
            changed = MAPPING.copy()
            del changed[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                h.validate(dict(self.req, touch=dict(touch.TOUCH, transition=changed)))
        for fields in (
            dict(sync="other.call"), dict(act="constructor"), dict(position="__proto__"),
            dict(result=""), dict(guideSource=1), dict(extra=True), dict(pickId=None),
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                changed = dict(MAPPING, **fields)
                h.validate(dict(self.req, touch=dict(touch.TOUCH, transition=changed)))
        for index, step in (
            (2, dict(action="click", selector="#surface")),
            (4, dict(action="click", selector="#reading")),
            (6, dict(action="click", x=123, y=123)),
            (6, dict(action="key", key="Enter")),
        ):
            req = copy.deepcopy(self.req)
            req["plans"][0]["steps"][index] = step
            with self.subTest(index=index, step=step), self.assertRaises(ValueError):
                h.validate(req)
        preview = self.handoff()
        self.req["touch"]["transition"]["pickId"] = "other"
        with self.assertRaisesRegex(ValueError, "APPROVAL"):
            self.handoff(confirm=preview["seal"])
        self.assertFalse((self.store / "helmet" / "runs").exists())

    def test_only_a_single_matching_pick_during_synchronous_release_can_advance(self):
        pick = b"hooks.pick('portal');"
        for label, replacement in (
            ("wrong", b"hooks.pick('other');"),
            ("missing", b""),
            ("drop", b"hooks.drop('portal','slot');"),
            ("double", pick + pick),
            ("early", b""),
            ("late", b"setTimeout(()=>hooks.pick('portal'),0);"),
        ):
            with self.subTest(case=label):
                scene = SCENE.replace(pick, replacement)
                if label == "early":
                    scene = scene.replace(b"check(!held);", b"check(!held);" + pick)
                self.assertNotEqual(SCENE, scene)
                self.fixture(scene, repeat=False)
                result = self.run_fixture("blocked")
                self.assertTrue(all(not v["ok"] for v in result["views"]))

    def test_invalid_core_or_scene_result_cannot_be_counted_as_a_transition(self):
        for original, replacement in (
            (b"place:'loft'", b"place:'elsewhere'"),
            (b"signal:null", b"signal:'delayed'"),
            (b":'lamp'", b":'portal'"),
            (b"return {progress:", b"throw Error('ACTION'); return {progress:"),
            (b"synced=true;", b"throw Error('SYNC');"),
        ):
            with self.subTest(case=original):
                core = CORE.replace(original, replacement)
                scene = SCENE.replace(original, replacement)
                self.assertNotEqual((core, scene), (CORE, SCENE))
                self.fixture(scene, core, repeat=False)
                result = self.run_fixture("blocked")
                self.assertTrue(all(not v["ok"] for v in result["views"]))


if __name__ == "__main__":
    unittest.main()
