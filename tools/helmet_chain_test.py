"""Synthetic desktop handoff. The order reader is a double, Chrome and TS are real."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
from helmet_data_test import PNG  # noqa: E402

KEY, RELEASE = "sample", "a" * 40
PAGE = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="./style.css"></head><body>
<button id="help">Help</button><p id="rules" hidden>Count once. Press R to reset.</p>
<button id="play" hidden>Count</button><output></output>
<script src="./game.js"></script></body></html>"""

# Both scripts consume their inputs immediately, before DOMContentLoaded.
CORE = """const initial = globalThis.MAOEData.tiles.length;
export function total(values: number[]): number {
  return values.reduce((a, b) => a + b, initial);
}"""
SCRIPT = """function score(tiles, total) {
  return total(tiles.map(t => t.weight));
}
if (typeof module !== 'undefined') module.exports = {score};
if (typeof document !== 'undefined') {
  const rules = document.querySelector('#rules');
  document.querySelector('#help').addEventListener('click', () => { rules.hidden = !rules.hidden });
  if (globalThis.MAOEData && globalThis.MAOECore) mount(globalThis.MAOEData, globalThis.MAOECore);
}
function mount({tiles}, {total}) {
  const play = document.querySelector('#play'), result = document.querySelector('output');
  const images = tiles.map(row => {
    const img = new Image();
    img.src = row.art;
    document.body.append(img);
    return img;
  });
  Promise.all(images.map(img => img.decode())).then(() => {
    if (images.every(img => img.naturalWidth === 1 && img.naturalHeight === 1) &&
        new Set(images.map(img => img.currentSrc)).size === 12) play.hidden = false;
  });
  play.addEventListener('click', () => {
    const n = score(tiles, total);
    result.textContent = String(n);
    result.id = 'sum';
    play.hidden = true;
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'r' && result.id) {
      result.removeAttribute('id');
      result.textContent = '';
      play.hidden = false;
    }
  });
}"""
FILES = {"index.html": PAGE, "game.js": SCRIPT, "style.css": "output{font-size:2rem}"}


def exercise(width, height):
    # 12 tiles, plus weights 1 through 12. Check the actual rendered score.
    computed = dict(action="assert", selector="#sum", transition=True, textSha256=h.sha(b"90"))
    return dict(
        width=width,
        height=height,
        steps=[
            dict(action="wait", selector="#play"),
            dict(action="click", selector="#play"),
            computed,
            dict(action="key", key="r"),
            dict(action="assert", selector="#play", transition=True),
            dict(action="assert", selector="#sum", visible=False, transition=True),
            dict(action="click", selector="#play"),
            computed.copy(),
        ],
    )


class DesktopChain(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve()
        root = self.store / "helmet"
        self.art = root / "incoming" / "assets"
        core = root / "modules" / "logic"
        data = root / "data"
        for folder in (root, self.art.parent, self.art, core.parent, core, data):
            folder.mkdir(mode=0o700)
        h.save(core / "count.ts", CORE.encode())
        tiles, images = [], {}
        for i in range(1, 13):
            url = f"https://cdn.example/{i}.png"
            name = f"item {i}.png"
            h.save(self.art / name, PNG)
            tiles.append(dict(art=url, weight=i))
            images[h.sha(url.encode())] = dict(path=name, sha256=h.sha(PNG))
        self.raw = json.dumps(dict(tiles=tiles, omit="outside-projection")).encode()
        self.source = data / "items.json"
        h.save(self.source, self.raw)
        self.request = dict(
            source="assets",
            orders=["b" * 64],
            early=True,
            modules=dict(source="logic", entry="count.ts", aliases={}),
            data=dict(source="items", fields=["tiles"], images=images, sha256=h.sha(self.raw)),
            plans=[exercise(1366, 768), exercise(1920, 1080)],
        )
        self.calls = []

    def bind(self, online):
        # The companion 030 tests in web/engineering-loop.test.mjs exercise
        # desktopPatch before and after acceptance with isolated orders.
        self.calls.append(online)
        patch = dict(frame=h.sha(h.canonical(FILES)), files=FILES)
        return dict(binding="c" * 64, patches=[patch])

    def handoff(self, **changes):
        req = dict(self.request, **changes)
        return h.handoff(self.store, KEY, RELEASE, req, self.bind, lambda: None)

    def test_standalone_guide_before_local_inputs(self):
        # The pre-handoff UI gets only the three anonymous files. No data,
        # core, replacement globals or network resources are provided.
        files = {"src/desktop/" + name: content for name, content in FILES.items()}
        ui = dict(
            entry="src/desktop/index.html",
            steps=[
                dict(action="click", selector="#help"),
                dict(action="visible", selector="#rules"),
            ],
        )
        worker = Path(__file__).resolve().with_name("engineering_ui.py")
        result = subprocess.run(
            [sys.executable, "-IB", str(worker)],
            input=h.canonical(dict(files=files, ui=ui)),
            cwd=self.store,
            env={"PATH": "/usr/bin:/bin", "HOME": str(self.store), "TMPDIR": str(self.store)},
            capture_output=True,
            check=True,
            timeout=90,
        )
        observed = json.loads(result.stdout)
        self.assertEqual(observed["code"], "OK")
        self.assertEqual(observed["changes"], {"desktop": [2], "mobile": [2]})

    def test_complete_page_uses_projected_images_and_core_before_first_script(self):
        preview = self.handoff()
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["executed"])
        self.assertEqual(self.calls, [False])
        seal = preview["seal"]
        result = self.handoff(confirm=seal)
        self.assertEqual(result["status"], "observed", [v.get("code") for v in result["views"]])
        self.assertEqual(self.calls.count(True), 1)
        self.assertEqual(result["next"], "REVIEW_GAMEPLAY_ART_RIGHTS")
        self.assertFalse(result["accepted"] or result["submitted"] or result["rightsVerified"])
        self.assertEqual(result["modelCalls"], 0)
        self.assertEqual(result["sha256"], preview["sha256"])
        audited = h.audit(self.store, KEY, seal)
        self.assertTrue(audited["verified"] and audited["readOnly"])
        self.assertEqual(audited["views"], result["views"])
        self.assertEqual(len(audited["views"]), 2)
        for view, plan in zip(audited["views"], self.request["plans"], strict=True):
            self.assertEqual(view["origin"], "offline-https")
            self.assertEqual(view["viewport"], {k: plan[k] for k in ("width", "height")})
            self.assertEqual((view["frames"], view["actions"], view["transitions"]), (9, 3, 4))
            self.assertTrue(all(view["steps"][i]["textMatched"] for i in (2, 7)))
        blob = (self.store / "helmet" / "runs" / seal / "game.zip").read_bytes()
        files = h.archive.verify_package(blob)
        expected = {"index.html", "game.js", "style.css", "maoe-data.js", "maoe-core.js"}
        self.assertEqual(set(files), expected | {f"item {i}.png" for i in range(1, 13)})
        self.assertEqual(files["game.js"], SCRIPT.encode())
        self.assertNotIn(b"outside-projection", files["maoe-data.js"])
        self.assertNotIn(b"https:", files["maoe-data.js"])
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_missing_mapping_stops_before_confirmation(self):
        self.request["data"]["images"].popitem()
        with self.assertRaisesRegex(ValueError, "^DATA_UNBOUND$"):
            self.handoff()
        self.assertEqual(self.calls, [False])

    def test_changed_image_invalidates_preview_before_observation(self):
        preview = self.handoff()
        (self.art / "item 12.png").write_bytes(PNG + b"changed")
        with self.assertRaisesRegex(ValueError, "^DATA_HASH$"):
            self.handoff(confirm=preview["seal"])
        self.assertNotIn(True, self.calls)
        self.assertFalse((self.store / "helmet" / "runs").exists())


if __name__ == "__main__":
    unittest.main()
