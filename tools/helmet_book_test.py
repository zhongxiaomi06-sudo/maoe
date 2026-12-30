"""Full private handoff on swatches and synthetic reducers only."""

import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_book as book  # noqa: E402
from helmet_book_fixture import fixture  # noqa: E402

h = book.h


class BookHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.request = fixture()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve()
        self.online = 0

    def send(self, **changes):
        def pipe(orders, online):
            self.assertEqual(orders, [])
            self.online += int(online)
            return dict(binding="2"*64, patches=[])

        return book.handoff(self.store, "sample", "1"*40, dict(self.request, **changes),
                            lambda: None, pipe)

    def test_immutable_local_inputs(self):
        before = h.canonical(self.request)
        with patch.object(h.browser, "observe_desktop") as driver:
            result = self.send()
            self.assertFalse(result["executed"])
            self.assertEqual(result["files"], 20)
            self.assertEqual(before, h.canonical(self.request))
            self.assertEqual(list(self.store.iterdir()), [])
            spec = self.request["progress"]
            for field, value in [
                ("sha256", "0"*64), ("source", spec["source"]+" "),
                ("fields", ["x"]*5), ("fields", spec["fields"][:4]+["__proto__"]),
                ("entry", "otherEntry"), ("unchanged", spec["advanced"]), ("aliases", {}),
            ]:
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.send(progress=dict(spec, **{field: value}))
            source = spec["source"].replace("const done =", "fetch('x'); const done =")
            with self.assertRaises(ValueError):
                self.send(progress=dict(spec, source=source, sha256=h.sha(source.encode())))
            with self.assertRaisesRegex(ValueError, "SCOPE"):
                self.send(orders=[])
            with self.assertRaisesRegex(ValueError, "SCOPE"):
                self.send(confirm=result["seal"], audit=result["seal"])
            with self.assertRaisesRegex(ValueError, "CHANGED"):
                self.send(confirm="0"*64)
            driver.assert_not_called()
        self.assertEqual(self.online, 0)

    def test_art_identity_and_chapter_scope(self):
        first, second = self.request["first"], self.request["second"]
        adopted = book.join_art(first, second)
        self.assertEqual(len({row["key"] for part in (first, adopted)
                              for row in part["assets"]}), 17)
        with self.assertRaisesRegex(ValueError, "BOOK_INPUT"):
            self.send(first=dict(first, proofs=[]))
        with self.assertRaisesRegex(ValueError, "BOOK_INPUT"):
            self.send(second=dict(second, plans=[]))
        for index in (1, 8):
            changed = copy.deepcopy(second)
            changed["assets"][index]["origin"] = h.sha(b"unrelated")
            with self.subTest(index=index), self.assertRaises(ValueError):
                book.join_art(first, changed)
        changed = copy.deepcopy(second)
        changed["assets"][0]["origin"] = first["assets"][0]["origin"]
        with self.assertRaises(ValueError):
            book.join_art(first, changed)
        self.assertEqual(self.online, 0)

    def test_advance_restart_reread_and_audit(self):
        seal = self.send()["seal"]
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "observed", [
            (v.get("code"), v.get("failedStep")) for v in result["views"]])
        self.assertTrue(result["verified"] and result["current"] and result["privateOnly"])
        self.assertFalse(result["accepted"] or result["submitted"] or result["modelCalls"])
        for view in result["views"]:
            self.assertEqual([view[k] for k in ("frames", "actions", "assertions", "transitions")],
                             [59, 14, 33, 3])
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        path = self.store / "helmet" / "books" / seal
        self.assertEqual(len(list(path.glob("view-*.png"))), 118)
        self.assertEqual(len(list(path.iterdir())), 121)
        token = path / "receipt.sha256"
        token.write_bytes(b"0"*64)
        with self.assertRaisesRegex(ValueError, "CHANGED"):
            self.send(audit=seal)
        self.assertEqual(self.online, 1)


if __name__ == "__main__":
    unittest.main()
