"""Reject three synthetic room traces even when their final poses look valid."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions_test as route  # noqa: E402

actions, fixture, source = route.actions, route.fixture, route.source


class Travel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler, _ = route.link(route.example())

    def reject(self, before, after, expected):
        body = source.module()
        self.assertEqual(body.count(before), 1)
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            entries, paths, base = fixture.inputs(body.replace(before, after))
            original = actions.badges.program(actions.mouse.program(base))
            driver = actions.program(original, self.handler)
            results = asyncio.run(actions.run(entries, paths, driver, source.route._IDS,
                                              source.route._POINTS))
        for size, (code, pictures) in zip(fixture._SIZES, results, strict=True):
            with self.subTest(size=size):
                self.assertEqual(code, expected)
                self.assertIsNone(pictures)

    def test_one_frame_arrival_without_travel(self):
        self.reject("const duration=12", "const duration=1", "ROOM_USE_TRAVEL_A")

    def test_original_empty_catch_cannot_hide_a_failed_restore(self):
        self.reject("o.scale.setScalar(1)", "throw Error('RESTORE')", "ROOM_USE_RESTORE_A")

    def test_visible_key_moved_offscreen(self):
        self.reject("spheres[1].visible=false", "spheres[1].position.x=1000",
                    "ROOM_USE_REMOVE_D")

    def test_second_pick_changes_kind_but_keeps_id(self):
        self.reject("if(hit)return {type:'hit',key:",
                    "if(hit)return {type:hit.object===selected('sky')?'other':'hit',key:",
                    "ROOM_USE_PICK_B")


if __name__ == "__main__":
    unittest.main()
