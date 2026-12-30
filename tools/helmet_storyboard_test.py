"""Validate the passive portrait shell without a renderer or an asset directory."""

import re
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_storyboard as board  # noqa: E402


class StoryboardTest(unittest.TestCase):
    def setUp(self):
        self.html = board.page(375).decode("utf-8")
        self.css = self.html.split("<style>")[1].split("</style>")[0]
        main = self.html.split("<body>")[1].split("</body>")[0]
        self.main = ElementTree.fromstring(main.replace(" hidden>", ' hidden="">'))
        self.ids = {n.get("id"): n for n in self.main.iter() if "id" in n.attrib}

    def rule(self, selector):
        return re.search(r"(?m)^" + re.escape(selector) + r"\{([^}]+)\}", self.css)[1]

    def test_threshold_is_plain_text(self):
        self.assertEqual(self.html.encode(), board.page(375))
        self.assertEqual(self.html.replace("375", "701"), board.page(701).decode())
        self.assertIn("按住至少 <b>375</b> 毫秒算长按", self.html)
        for bad in (None, False, True, 0, -1, 1000000, "375", 2.5, "</style>"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                board.page(bad)

    def test_passive_document_and_single_local_layer(self):
        self.assertEqual(self.main.tag, "main")
        self.assertEqual(self.html.count('<meta charset="utf-8">'), 1)
        self.assertNotRegex(self.html.lower(), r"@import|url\s*\(|://|<script|<link|<iframe|<object|data:|javascript:|\son\w+\s*=")
        self.assertNotRegex(self.css, r"animation|transition|filter\s*:|@keyframes|\bhidden\b")
        self.assertEqual(re.findall(r'(?:src|href|srcset)="([^"]*)"', self.html), ["./art/21.png"])
        self.assertEqual(len(self.main.findall(".//img")), 1)
        self.assertEqual(len(self.main.findall(".//canvas")), 1)
        self.assertEqual(self.ids["sky"].get("draggable"), "false")
        for svg in self.main.iter("svg"):
            self.assertEqual(svg.get("aria-hidden"), "true")
            for child in svg.iter():
                self.assertIn(child.tag, {"svg", "path", "circle", "ellipse", "rect", "g"})

    def test_external_controls_and_status(self):
        tags = {"play": "canvas", "sky": "img", "phase": "span", "level": "b", "pressure": "span",
                "round": "b", "ready": "span", "landed": "span", "restart": "button",
                "cleared": "b", "next": "button",
                **dict.fromkeys(("jumpHint", "airHold", "chargeWait", "releaseNow"), "span"),
                **dict.fromkeys(("jump", "short", "long", "returned"), "dd"),
                **{f"level{i}": "button" for i in range(1, 9)}}
        self.assertEqual({key: node.tag for key, node in self.ids.items()}, tags)
        self.assertEqual(len(self.main.findall(".//*[@id]")), len(tags))
        self.assertEqual(len(self.main.findall(".//button")), 10)
        self.assertEqual(self.ids["cleared"].text, "0")
        self.assertNotIn("display", self.rule("#next"))
        self.assertEqual("".join(self.main.find(".//h1").itertext()), "饭团弹走了")
        for item in ("鼠标左键", "空格", "松开起跳", "Esc", "取消"):
            self.assertIn(item, "".join(self.main.find("section").itertext()))
        self.assertEqual(self.ids["play"].get("tabindex"), "0")
        self.assertIn("hidden", self.ids["pressure"].attrib)
        self.assertEqual(self.ids["pressure"].get("aria-live"), "polite")
        for i in range(1, 9):
            self.assertEqual(self.ids[f"level{i}"].get("aria-pressed"), str(i == 1).lower())
        for key in ("level", "round"):
            self.assertEqual(self.ids[key].text, "1")
        for key in ("jump", "short", "long", "returned"):
            self.assertEqual(self.ids[key].text, "0")
        hidden = {n.get("id") for n in self.main.findall(".//*[@hidden]")}
        self.assertEqual(hidden, {"ready", "landed", "pressure", "next",
                                  "airHold", "chargeWait", "releaseNow"})
        self.assertEqual(self.ids["jumpHint"].text, "松开起跳")
        self.assertIn("继续按住", self.ids["airHold"].text)
        self.assertIn("蓄满", self.ids["chargeWait"].text)
        self.assertIn("松开", self.ids["releaseNow"].text)
        for key in ("ready", "landed"):
            self.assertIsNone(self.ids[key].text)
        signal = self.rule("#ready,#landed")
        self.assertNotIn("display", signal)
        self.assertIn("width:1rem;height:1rem", signal)
        self.assertIn("button:focus-visible", self.css)
        self.assertIn("#play:focus-visible", self.css)

    def test_playfield_geometry_and_two_desktop_budgets(self):
        frame = self.main.find('./div[@class="frame"]')
        self.assertEqual(len(frame), 1)
        self.assertEqual(list(frame[0]), [self.ids["sky"], self.ids["play"]])
        canvas = self.ids["play"]
        self.assertEqual((int(canvas.get("width")), int(canvas.get("height"))), (780, 1030))
        self.assertIn("position:absolute;inset:0;width:100%;height:100%", self.rule("#play,#sky"))
        self.assertIn("object-fit:cover;pointer-events:none;z-index:0", self.rule("#sky"))
        self.assertIn("z-index:1;touch-action:none", self.rule("#play"))
        field = self.rule(".field")
        self.assertNotRegex(field, r"border|padding|transform")
        dimensions = re.search(r"width:([.\d]+)rem;height:([.\d]+)rem", field)
        width, height = map(float, dimensions.groups())
        self.assertAlmostEqual(width * 515, height * 390)
        self.assertIn("min(1.25vh,.72vw)", self.rule("html"))
        self.assertIn("minmax(0,1fr) auto minmax(0,1fr)", self.rule("main"))
        self.assertIn("padding:1rem;border:2px", self.rule(".frame"))
        self.assertIn("width:29.6rem", self.rule(".intro,.ledger"))
        self.assertIn("3.4rem 1fr 3.4rem", self.rule(".status"))
        self.assertGreater(29.6 - 2 * 3.4, 6 * 2.2 * 1.13)
        for w, h in ((1366, 768), (1920, 1080)):
            rem = min(w * .0072, h * .0125)
            side = (w - (width + 2) * rem - 4) / 2
            self.assertGreaterEqual(height * rem, h * .9)
            self.assertLess((height + 2 + 2 * 1.35 + .4) * rem + 4, h)
            self.assertGreater(side, (29.6 + 2 * 4) * rem)
            self.assertGreater(5.9 * rem, 44)


if __name__ == "__main__":
    unittest.main()
