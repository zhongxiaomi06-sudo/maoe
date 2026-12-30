"""Synthetic room badges on actual r180 spheres. Pixels are only read in memory."""

import asyncio
import copy
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_badges as badges  # noqa: E402
import helmet_room_mouse as mouse  # noqa: E402
import helmet_room_mouse_test as route  # noqa: E402
import helmet_room_view as view  # noqa: E402
import helmet_room_view_test as fixture  # noqa: E402

_SIZES = fixture._SIZES


def observe(extra=""):
    source = route.module()
    # Keep identities attached to the meshes, independent of pick and highlight.
    for anchor, change in (
            ("scene.add(object)", "object.userData.badgeKey=key"),
            ("const picker=new scope.Raycaster()", extra)):
        assert source.count(anchor) == 1
        source = source.replace(anchor, change+"\n    "+anchor)
    entries, paths, body = fixture.inputs(source)
    program = badges.program(mouse.program(body))
    with patch.object(view, "VIEWS", _SIZES):
        return asyncio.run(badges.run(entries, paths, program, route._IDS.copy(),
                                      copy.deepcopy(route._POINTS)))


def contrast(picture, centers):
    # At the fixture's smaller viewport, the sphere radius is about 9.6 px.
    # Sample only the inner disk so the background cannot produce contrast.
    with Image.open(io.BytesIO(picture)) as image:
        for x, y in centers:
            light = []
            for dx in range(-6, 7):
                for dy in range(-6, 7):
                    if dx*dx+dy*dy <= 36:
                        r, g, b = image.getpixel((x+dx, y+dy))[:3]
                        light.append((54*r+183*g+19*b)//256)
            light.sort()
            yield light[-3]-light[2]


class RoomBadgeTest(unittest.TestCase):
    def test_visible_badges_and_original_mouse_route(self):
        results = observe()
        for size, points, (sample, pictures) in zip(_SIZES, route._POINTS, results, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict)
                self.assertEqual(set(sample), {"draw", "input"})
                view.validate(sample["draw"], size)
                self.assertEqual(sample["input"], route._EXPECTED)
                self.assertIsInstance(pictures, tuple)
                self.assertEqual(len(pictures), 5)
                self.assertEqual(len({view.frame(p, size) for p in pictures}), 5)
                for frame, picture in enumerate(pictures):
                    for slot, difference in enumerate(contrast(picture, points[1:]), start=1):
                        # Highlight emission may saturate the active face.
                        if slot != frame:
                            with self.subTest(frame=frame, slot=slot):
                                self.assertGreaterEqual(difference, 16)

    def assert_refused(self, change, code):
        for size, result in zip(_SIZES, observe(change), strict=True):
            with self.subTest(size=size):
                self.assertEqual(result, (code, None))

    def test_duplicate_or_missing_identity(self):
        for change in ("spheres[1].userData.badgeKey=keys[0]",
                       "delete spheres[1].userData.badgeKey"):
            with self.subTest(change=change):
                self.assert_refused(change, "ROOM_BADGE_ID")

    def test_existing_map_or_shared_material(self):
        for change in ("spheres[1].material.map=new scope.TextureLoader().load(paths[11])",
                       "spheres[1].material.dispose();spheres[1].material=spheres[0].material"):
            with self.subTest(change=change):
                self.assert_refused(change, "ROOM_BADGE_PAINT")

    def test_nondefault_shader_hook(self):
        self.assert_refused("spheres[2].material.onBeforeCompile=()=>{}", "ROOM_BADGE_PAINT")


if __name__ == "__main__":
    unittest.main()
