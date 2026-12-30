"""Only dummy bindings, locks and frozen records. No project data or subprocesses."""

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_world_ready as world  # noqa: E402


class Guard(unittest.TestCase):
    def invoke(self, change=None, orders=None, patch_set=None):
        observed = {}
        held = {"1"*64: "2"*64, "3"*64: "4"*64}

        def idle(store, moving, *, preserve):
            self.assertEqual(store, "local")
            self.assertIs(moving, False)
            self.assertIs(preserve, True)
            return held.copy()

        @contextmanager
        def session(k, version):
            self.assertEqual((k, version), ("demo", "c"*40))
            observed["entered"] = True

            def bind(items, online):
                self.assertEqual(items, [])
                observed["online"] = online
                if change == "during":
                    held.clear()
                return dict(binding="b"*64, patches=patch_set or [])

            try:
                yield "local", lambda: None, bind
            finally:
                observed["closed"] = True

        def handoff(store, key, rev, req, stable, bind):
            self.assertEqual(req, {"host": "sample"})
            stable()
            if change == "before":
                held["1"*64] = "f"*64
            receipt = bind(orders or [], False)
            if change == "after":
                held.clear()
            stable()
            return receipt

        with (patch.object(world.h, "controller_session", session),
              patch.object(world.h.registry, "idle", idle),
              patch.object(world, "handoff", handoff)):
            try:
                result = world.execute("demo", "c"*40, {"host": "sample"})
            finally:
                self.assertTrue(observed.get("entered") and observed.get("closed"))
                self.assertFalse(observed.get("online"))
        return result, held

    def test_unchanged_frozen_records_are_part_of_the_private_seal(self):
        result, held = self.invoke()
        self.assertEqual(len(held), 2)
        digest = world.h.sha(world.h.canonical(["world-load-v1", "b"*64, held]))
        self.assertEqual(result, {"binding": digest, "patches": []})

    def test_no_change_before_during_or_after_binding(self):
        for phase in ("before", "during", "after"):
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "^CHANGED$"):
                self.invoke(change=phase)

    def test_no_orders_or_patch_authority(self):
        with self.assertRaisesRegex(ValueError, "^SCOPE$"):
            self.invoke(orders=["a"*64])
        with self.assertRaisesRegex(ValueError, "^BINDING$"):
            self.invoke(patch_set=[{}])


if __name__ == "__main__":
    unittest.main()
