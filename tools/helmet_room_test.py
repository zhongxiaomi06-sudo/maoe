"""Synthetic swatches only, independent from file-format and model tests."""

import base64
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room as room  # noqa: E402
from helmet_collection_fixture import _png  # noqa: E402

DIM = ((16, 16),)*12


def swatches():
    data = base64.b64decode("UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAdQoHIUrv+BiOh/AAA=")
    return [data]*11 + [_png("fca970")]


class RoomSamples(unittest.TestCase):
    def test_synthetic_draw(self):
        files, _ = room.library.read_library()
        result = room._observe(files, swatches(), DIM)
        self.assertEqual(result, dict(textures=10, foregrounds=2, textureDisposals=10,
                                     bitmapsClosed=2, glDraws=10, requests=15, closed=True,
                                     workers=0, sceneLoaded=False))

    def test_wrong_dimensions(self):
        files, _ = room.library.read_library()
        with self.assertRaisesRegex(ValueError, "^ROOM_SAMPLE$"):
            room._observe(files, swatches(), DIM[:-1]+((16, 18),))

    def test_verify_before_library(self):
        with patch.object(room.library, "read_library", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "ROOM_IMAGE_INPUT"):
                room.verify(dict(origins=[], images=[], roles=[], sha256=[]))

    def test_extra_modules_or_short_list(self):
        files, _ = room.library.read_library()
        with patch.object(room.render, "_run", side_effect=AssertionError):
            for f, items in ((dict(files, extra=b"unused"), swatches()), (files, swatches()[:-1])):
                with self.assertRaisesRegex(ValueError, "^ROOM_COUNT$"):
                    room._observe(f, items, DIM)

    def test_fixed_receipt(self):
        files, _ = room.library.read_library()
        for reply in ([10, 10, 2.0], [10, 9, 2], [10, 10, 2, 0], None):
            with patch.object(room.render, "_run", return_value=reply) as probe:
                with self.assertRaisesRegex(ValueError, "^ROOM_SAMPLE$"):
                    room._observe(files, swatches(), DIM)
                entries, rows = probe.call_args.args
                self.assertEqual(probe.call_args.kwargs, {"room": True})
                self.assertEqual(len(entries), 15)
                self.assertEqual(len(rows), 12)
                self.assertFalse(any("GLTF" in key or ".glb" in key for key in entries))

    def test_digest_covers_order_roles_and_evidence(self):
        req = dict(origins=["1","2"], sha256=["3","4"], roles=["texture","foreground"])
        with (patch.object(room, "check_images", return_value=[]),
              patch.object(room, "_observe", return_value=room._SAMPLE)):
            first = room.verify(req)
            self.assertFalse(first["accepted"])
            self.assertEqual(first["imageProof"], room.h.sha(room.h.canonical(
                ["room-images", 1, req["origins"], req["sha256"], req["roles"],
                 first["libraryProof"], first["sample"]])))
            for k in req:
                other = room.verify({**req, k: req[k][::-1]})
                self.assertNotEqual(first["imageProof"], other["imageProof"])

    def test_no_untrusted_content_in_cli_output(self):
        for blob in (b'{"origins":1,"origins":"PRIVATE"}', b'{"images":["PRIVATE"]}'):
            proc = subprocess.run([sys.executable,"-IB",room.__file__], input=blob, capture_output=True,
                                  timeout=20)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, b"")
            self.assertNotIn(b"PRIVATE", proc.stdout)
            self.assertEqual(json.loads(proc.stdout)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
