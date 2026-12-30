"""Static shell and synthetic type budgets, independent of any game or renderer."""

import math
import re
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_folio as folio  # noqa: E402


class FolioTest(unittest.TestCase):
    def setUp(self):
        self.html = folio.page().decode()
        self.style = self.html.split("<style>")[1].split("</style>")[0]
        body = self.html.split("<body>")[1].split("</body>")[0]
        self.main = ElementTree.fromstring(body.replace(" hidden>", ' hidden="">'))
        self.by_id = {node.get("id"): node for node in self.main.iter() if "id" in node.attrib}

    def test_stable_single_page_and_empty_mount_points(self):
        self.assertEqual(self.html.encode(), folio.page())
        self.assertEqual(self.html.count('<meta charset="utf-8">'), 1)
        expected = {
            "story": "section", "title": "h1", "copy": "p", "stage": "div",
            "instruction": "p", "count": "output", "finished": "p", "restart": "button",
        }
        self.assertEqual({key: node.tag for key, node in self.by_id.items()}, expected)
        self.assertEqual(len(self.main.findall(".//*[@id]")), len(expected))
        self.assertEqual(list(self.main.iter("button")), [self.by_id["restart"]])
        self.assertEqual(self.by_id["restart"].get("type"), "button")
        self.assertEqual("".join(self.main.itertext()).strip(), "重新开始")
        self.assertIn("hidden", self.by_id["finished"].attrib)
        for key in expected.keys() - {"story", "restart"}:
            self.assertEqual(len(self.by_id[key]), 0)
            self.assertIsNone(self.by_id[key].text)
        self.assertIs(self.main.find("./section/h1"), self.by_id["title"])
        self.assertIs(self.main.find("./section/p"), self.by_id["copy"])
        for key in ("instruction", "count", "restart", "finished"):
            self.assertIn(self.by_id[key], list(self.main.find("./aside")))

    def test_self_contained_and_passive(self):
        self.assertNotRegex(self.html.lower(), r"data:|https?:|@import|@font-face|url\s*\(")
        self.assertNotRegex(self.html.lower(), r"<(?:link|script|base|iframe|form|canvas|img)\b")
        for node in self.main.iter():
            self.assertIn(node.tag, {
                "main", "section", "h1", "p", "aside", "button", "output", "div",
                "svg", "path", "circle", "g",
            })
            for name in node.attrib:
                self.assertNotRegex(name.lower(), r"^on|href|src|tabindex|style")
        drawings = list(self.main.iter("svg"))
        self.assertEqual(len(drawings), 6)
        for drawing in drawings:
            self.assertEqual(drawing.get("aria-hidden"), "true")
            self.assertEqual(drawing.get("focusable"), "false")
            self.assertIsNotNone(drawing.find(".//path"))
        self.assertIn("#restart:focus-visible", self.style)

    def test_unchanged_pointer_coordinates(self):
        self.assertIs(self.main.find("./div[@class='binding']/div"), self.by_id["stage"])
        self.assertNotRegex(self.style, r"transform|\bscale\b|\bzoom\b|perspective")
        mount = self.style.split("#stage{")[1].split("}")[0]
        self.assertIn("position:relative", mount)
        self.assertIn("touch-action:none", mount)
        self.assertNotRegex(mount, r"padding|border|margin|pointer-events")
        self.assertIn("grid-template-columns:minmax(0,1fr) max-content minmax(0,1fr)", self.style)
        self.assertIn("place-items:center", self.style)
        self.assertIn("height:var(--leaf-height)", mount)
        self.assertIn("width:calc(var(--leaf-height) * 768 / 1376)", mount)
        self.assertIn("aspect-ratio:768 / 1376", mount)

    def test_synthetic_full_em_budget(self):
        # One em per Chinese character plus tracking. Real line breaks, fonts,
        # overlap and pointer interaction still need a mounted browser check.
        self.assertIn("calc(100vh - clamp(64px,8vh,88px))", self.style)
        self.assertIn("width:min(74%,420px)", self.style)
        sizes = re.findall(r"font(?:-size)?:[\w ]*clamp\(([\d.]+)px,([\d.]+)vh,([\d.]+)px\)",
                           self.style)
        self.assertEqual(len(sizes), 6)
        for width, height in [(1280, 720), (1366, 768), (1440, 900), (1920, 1080)]:
            with self.subTest(view=(width, height)):
                vh = height / 100
                stage_h = height - min(88, max(64, 8 * vh))
                stage_w = stage_h * 768 / 1376
                wing = (width - stage_w) / 2
                column = min(420, .74 * wing)
                self.assertGreater((wing - column) / 2, 50)
                self.assertGreater((height - stage_h) / 2, 15 + 11)
                title, copy, count, instruction, restart, finished = (
                    min(float(hi), max(float(lo), float(part) * vh)) for lo, part, hi in sizes
                )
                self.assertLess(10 * title * 1.1, column)
                self.assertLess(10 * finished * 1.12, column)
                self.assertLess(5 * count * 1.085, column)
                self.assertLess(10 * restart + 18, column)
                lines = math.ceil(102 / math.floor(column / (copy * 1.055)))
                story = 1.5 * title + 34 + 4.4 * vh + lines * copy * 1.95
                self.assertLess(story, .55 * height)
                lines = math.ceil(45 / math.floor(min(17, column / instruction) / 1.06))
                controls = (10.5 * vh + 1.4 * count + 6.6 * vh
                            + lines * instruction * 1.85 + 3 * restart)
                self.assertLess(controls, .55 * height)
                self.assertLess(controls / 2 + 3.4 * vh + finished * 1.6, .35 * height)


if __name__ == "__main__":
    unittest.main()
